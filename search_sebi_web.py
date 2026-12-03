from __future__ import annotations


import argparse
from dataclasses import dataclass
from html.parser import HTMLParser
from io import BytesIO
import re
from urllib.parse import parse_qs, urljoin, urlsplit

import httpx
from dotenv import dotenv_values
from pypdf import PdfReader
from pypdf.errors import PdfReadError

from ask_sebi import ENV_FILE, INSUFFICIENT_EVIDENCE, QuestionError, answer_from_passages

TAVILY_ENDPOINT = "https://api.tavily.com/search"
SEBI_HOSTS = {"www.sebi.gov.in", "sebi.gov.in"}
MAX_PDF_BYTES = 15 * 1024 * 1024
MAX_HTML_BYTES = 2 * 1024 * 1024
MAX_PAGES = 150
STOP_WORDS = set(
    "a an and are at did do does for from how in is it of on sebi that the to was were what when which with "
    "circular change changed take takes effective effect date".split()
)
DATE_YEAR = re.compile(
    r"\b(?:January|February|March|April|May|June|July|August|September|"
    r"October|November|December)\s+\d{1,2},?\s+(20\d{2})\b", re.IGNORECASE
)
EFFECTIVE_DATE = re.compile(
    r"come\s+into\s+(?:effect|force)|takes?\s+effect|with\s+effect\s+from",
    re.IGNORECASE,
)
AMENDMENT_WORDING = re.compile(
    r"(?:shall be|is hereby)\s+(?:replaced|substituted|amended)|shall\s+(?:read|be read)\s+as",
    re.IGNORECASE,
)
BASELINE_CIRCULARS = (
    ("Framework on Social Stock Exchange", "2023-12-28",
     "https://www.sebi.gov.in/sebi_data/attachdocs/jan-2024/1704109290226.pdf"),
    ("Framework on Social Stock Exchange amendment", "2025-03-19",
     "https://www.sebi.gov.in/sebi_data/attachdocs/mar-2025/1742385740329.pdf"),
    ("Modified Norms for Nomination in Demat Accounts and Mutual Fund Folios", "2026-05-29",
     "https://www.sebi.gov.in/sebi_data/attachdocs/jun-2026/1780397706130.pdf"),
)
BASELINE_TOPICS = "minimum application size zero coupon zero principal instruments"
CIRCULAR_ID = re.compile(
    r"(?:SEBI|HO)(?:/[A-Z0-9()-]+){2,}/(?:20\d{2}/\d+|\d+/20\d{2})\b",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class WebPassage:
    title: str
    page: int
    excerpt: str
    url: str
    year: int | None


def is_sebi_url(url):
    try:
        parts = urlsplit(url)
        return (
            parts.scheme == "https"
            and parts.hostname in SEBI_HOSTS
            and parts.username is None
            and parts.password is None
            and parts.port in (None, 443)
        )
    except ValueError:
        return False


def search_words(text):
    return [word for word in re.findall(r"[a-z0-9]+", text.lower()) if word not in STOP_WORDS]


def rank_catalog(question, catalog):
    terms = set(search_words(question))
    ranked = []
    for title, published, url in catalog:
        title_terms = set(search_words(title))
        overlap = terms & title_terms
        topic_overlap = (
            terms.intersection(search_words(BASELINE_TOPICS))
            if title.startswith("Framework on Social Stock Exchange") else set()
        )
        year_bonus = int(bool(published and published[:4] in terms))
        title_match = len(overlap) >= 2 and len(overlap) * 2 >= len(title_terms)
        dated_title_match = year_bonus and len(overlap) >= 3
        if not title_match and not dated_title_match and len(topic_overlap) < 3:
            continue
        ranked.append((len(overlap | topic_overlap) + year_bonus, title, url))
    ranked.sort(key=lambda item: item[0], reverse=True)
    return [(title, url) for _, title, url in ranked[:3]]


def search_links(question):
    key = (dotenv_values(ENV_FILE).get("TAVILY_API_KEY") or "").strip()
    if not key or key == "paste_your_key_here":
        raise QuestionError("Set TAVILY_API_KEY in the project's .env file to search online.")

    try:
        response = httpx.post(
            TAVILY_ENDPOINT,
            json={
                "query": question,
                "include_domains": ["sebi.gov.in"],
                "search_depth": "basic",
                "max_results": 10,
            },
            headers={"Authorization": f"Bearer {key}", "Accept": "application/json"},
            timeout=10,
        )
        response.raise_for_status()
        results = response.json().get("results", [])
    except httpx.HTTPStatusError as error:
        raise QuestionError(f"Tavily Search returned HTTP {error.response.status_code}.") from None
    except httpx.RequestError:
        raise QuestionError("Could not reach Tavily Search. Try again shortly.") from None
    except (ValueError, AttributeError):
        raise QuestionError("Tavily Search returned an unreadable response.") from None

    links = []
    for result in results:
        url = result.get("url", "")
        path = urlsplit(url).path.lower() if is_sebi_url(url) else ""
        title = result.get("title") or path.rsplit("/", 1)[-1]
        circular_page = path.startswith(("/legal/circulars/", "/legal/master-circulars/"))
        attached_pdf = path.startswith("/sebi_data/attachdocs/") and path.endswith(".pdf")
        ancillary = any(
            phrase in title.lower() for phrase in ("prospectus", "bulletin", "consultation paper")
        )
        if (circular_page or attached_pdf) and not ancillary:
            links.append((title, url))
    terms = set(search_words(question))

    def rank(link):
        title, url = link
        path = urlsplit(url).path.lower()
        official_listing = path.startswith(("/legal/circulars/", "/legal/master-circulars/"))
        return len(terms.intersection(search_words(title))) + 4 * official_listing

    return sorted(links, key=rank, reverse=True)[:4]


def fetch_sebi(client, url, limit):
    for _ in range(5):
        if not is_sebi_url(url):
            raise QuestionError("SEBI source redirected to an unsupported address.")
        with client.stream("GET", url, follow_redirects=False) as response:
            if response.is_redirect and "location" in response.headers:
                url = urljoin(url, response.headers["location"])
                continue
            response.raise_for_status()
            data = bytearray()
            for chunk in response.iter_bytes(chunk_size=65536):
                data.extend(chunk)
                if len(data) > limit:
                    raise QuestionError("A SEBI document exceeded the download limit.")
            return url, bytes(data)
    raise QuestionError("A SEBI source redirected too many times.")


class PdfLinks(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links = []

    def handle_starttag(self, tag, attrs):
        attribute = {"iframe": "src", "a": "href"}.get(tag)
        if attribute:
            link = dict(attrs).get(attribute)
            if link:
                self.links.append(link)


def resolve_pdf(client, url):
    if urlsplit(url).path.lower().endswith(".pdf"):
        return fetch_sebi(client, url, MAX_PDF_BYTES)

    page_url, html = fetch_sebi(client, url, MAX_HTML_BYTES)
    parser = PdfLinks()
    parser.feed(html.decode("utf-8", errors="replace"))
    for link in parser.links:
        target = urljoin(page_url, link)
        embedded = parse_qs(urlsplit(target).query).get("file", [])
        pdf_url = urljoin(target, embedded[0]) if embedded else target
        if is_sebi_url(pdf_url) and urlsplit(pdf_url).path.lower().endswith(".pdf"):
            return fetch_sebi(client, pdf_url, MAX_PDF_BYTES)

    raise QuestionError("The SEBI page did not contain a supported PDF link.")


def relevant_passages(question, links, expected_id=None, referenced_ids=None, reference_text=""):
    terms = set(search_words(question))
    if not terms:
        return []

    wants_effective_date = bool(re.search(r"\beffective\b|\beffect\b", question, re.IGNORECASE))
    reference_words = re.findall(r"[a-z0-9]+", reference_text.lower())
    reference_phrases = set(zip(reference_words, reference_words[1:], reference_words[2:]))
    passages = []
    seen = set()
    unavailable = 0
    with httpx.Client(timeout=10) as client:
        for title, link in links:
            try:
                url, content = resolve_pdf(client, link)
                if url in seen:
                    continue
                seen.add(url)
                if not content.startswith(b"%PDF-"):
                    raise QuestionError("The SEBI document was not a PDF.")
                reader = PdfReader(BytesIO(content))
                first_page = " ".join((reader.pages[0].extract_text() or "").split())
                if not re.search(r"\bcircular\b", first_page[:650], re.IGNORECASE):
                    continue
                ids = CIRCULAR_ID.findall(re.sub(r"\s*/\s*", "/", first_page))
                if expected_id and (not ids or ids[0].casefold() != expected_id.casefold()):
                    continue
                if referenced_ids is not None:
                    referenced_ids.extend(dict.fromkeys(ids[1:]))
                date = DATE_YEAR.search(first_page[:700])
                year = int(date[1]) if date else None

                matches = []
                effective_passage = None
                for index, page in enumerate(reader.pages):
                    if index >= MAX_PAGES:
                        break
                    text = first_page if index == 0 else " ".join((page.extract_text() or "").split())
                    if referenced_ids is not None:
                        effective = EFFECTIVE_DATE.search(text)
                        if effective:
                            effective_passage = WebPassage(
                                title, index + 1,
                                text[max(0, effective.start() - 100):effective.end() + 120],
                                url, year,
                            )
                    for start in range(0, len(text), 1000):
                        excerpt = text[max(0, start - 200) : start + 1200]
                        words = re.findall(r"[a-z0-9]+", excerpt.lower())
                        score = len(terms.intersection(words))
                        if reference_phrases:
                            phrases = set(zip(words, words[1:], words[2:]))
                            score += len(reference_phrases.intersection(phrases))
                        if score >= min(2, len(terms)):
                            if wants_effective_date and EFFECTIVE_DATE.search(excerpt):
                                score += len(terms)
                            if referenced_ids is not None and AMENDMENT_WORDING.search(excerpt):
                                score += len(terms)
                            evidence = text[:4200] if referenced_ids is not None else excerpt
                            matches.append((score, WebPassage(title, index + 1, evidence, url, year)))
                matches.sort(key=lambda match: match[0], reverse=True)
                selected = list(dict.fromkeys(passage for _, passage in matches))
                passages.extend(selected[:2])
                if effective_passage:
                    passages.append(effective_passage)
            except (httpx.HTTPError, PdfReadError, QuestionError, IndexError):
                unavailable += 1

    if links and unavailable == len(links):
        raise QuestionError("The official SEBI PDFs could not be read. Try again shortly.")
    return passages


def compare_circular(title, url):
    from track_circulars import save_reference, saved_references

    question = (
        "Explain what this circular changed compared with its referenced earlier circular. "
        "Identify the old and new provisions and any stated effective date. "
        "The evidence lists the selected circular before the referenced circulars. "
        "Read the full replacement clause, including provisos. Start with the specific "
        "language that was added or removed and quote the decisive new sentence. "
        "If both documents already state an exception, that exception is not a new change. "
        "Distinguish exemptions limited to a client group from exemptions for a communication method. "
        "Attribute the previous rule only "
        "to an earlier excerpt that explicitly contains the previous wording. "
        "Lead with the specific group affected by the change and distinguish changed "
        "obligations from obligations that remain. Do not infer publication dates. "
        "Do not claim the whole earlier circular was replaced if only a clause was amended. "
        "Discuss only provisions explicitly changed by the selected circular. "
        "Use the explicit commencement clause if supplied."
    )
    references = []
    passages = relevant_passages(title, [(title, url)], referenced_ids=references)
    older_passages = []
    replacement_text = [
        passage.excerpt[max(0, match.start() - 250):match.end() + 650]
        for passage in passages
        for match in AMENDMENT_WORDING.finditer(passage.excerpt)
    ]
    reference_text = " ".join(replacement_text or [passage.excerpt for passage in passages])
    catalog = saved_references(url)
    for circular_id in references[:2]:
        if circular_id in catalog:
            links = [catalog[circular_id]]
        else:
            links = search_links(f'SEBI circular "{circular_id}"')
        # Rank the earlier text using the selected circular and the user's subject.
        related = relevant_passages(
            title, links, expected_id=circular_id, reference_text=reference_text
        )
        if related:
            older_passages.extend(related)
            save_reference(url, circular_id, related[0].title, related[0].url)

    if not passages or not older_passages:
        return (
            "The referenced earlier provision could not be verified. "
            "Open the official circular to review its references.",
            passages,
            [],
        )

    comparison = passages + older_passages
    answer = answer_from_passages(
        question,
        [(passage.title, passage.page, passage.excerpt) for passage in comparison],
        [passage.year for passage in comparison if passage.year is not None],
        comparison_boundary=len(passages),
    )
    return answer, passages, older_passages


def ask_online(question):
    question = question.strip()
    if not question or len(question) > 350:
        raise QuestionError("Enter a question between 1 and 350 characters.")
    # Import here because the feed tracker also uses the SEBI download helper.
    from track_circulars import catalog_entries

    known = rank_catalog(question, [*BASELINE_CIRCULARS, *catalog_entries()])
    passages = []
    if known:
        try:
            passages = relevant_passages(question, known)
        except QuestionError:
            pass
    answer = answer_online_passages(question, passages)
    if answer and answer != INSUFFICIENT_EVIDENCE:
        return answer, passages

    query = "SEBI circular " + " ".join(search_words(question))
    official_links = [link for link in search_links(query) if link[1] not in {url for _, url in known}]
    new_passages = relevant_passages(question, official_links)
    known_pages = {(passage.url, passage.page) for passage in passages}
    passages.extend(p for p in new_passages if (p.url, p.page) not in known_pages)
    return answer_online_passages(question, passages), passages


def answer_online_passages(question, passages):
    answer = answer_from_passages(
        question,
        [(passage.title, passage.page, passage.excerpt) for passage in passages],
        [passage.year for passage in passages if passage.year is not None],
    )
    return answer


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Find official SEBI circulars via Tavily.")
    parser.add_argument("question")
    args = parser.parse_args()
    try:
        links = search_links(args.question)
    except QuestionError as error:
        parser.exit(1, f"{error}\n")
    for title, url in links:
        print(f"{title}\n{url}\n")
    if not links:
        print("No official SEBI circulars found.")
