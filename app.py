from datetime import datetime, timezone
from pathlib import Path
from time import monotonic

import streamlit as st

from ask_sebi import INSUFFICIENT_EVIDENCE, MODEL, QuestionError, ask_sebi
from extract_pdfs import search_passages
from search_sebi_web import ask_online, compare_circular
from track_circulars import catalog_snapshot, sync_circulars

MASTER_CIRCULAR = (
    "https://www.sebi.gov.in/legal/master-circulars/jan-2026/"
    "master-circular-for-framework-on-social-stock-exchange-_99166.html"
)
SOURCE_DOCUMENTS = {
    "sebi-2023.pdf": (
        "Framework on Social Stock Exchange",
        "28 December 2023",
        "https://www.sebi.gov.in/sebi_data/attachdocs/jan-2024/1704109290226.pdf",
    ),
    "sebi-2025.pdf": (
        "Framework amendment",
        "19 March 2025",
        "https://www.sebi.gov.in/sebi_data/attachdocs/mar-2025/1742385740329.pdf",
    ),
}
EXAMPLE_PHRASE = "minimum application size"
EXAMPLE_QUESTION = "How did the minimum application size change in March 2025?"
CACHE_SECONDS = 15 * 60
EVALUATION_REPORT = Path(__file__).with_name("evaluation_report.md")


def ask_online_with_cache(question, refresh):
    key = " ".join(question.split())
    cached = st.session_state.get("online_answer_cache")
    if cached and cached["question"] == key:
        if not refresh and monotonic() - cached["saved_at"] < CACHE_SECONDS:
            return cached["answer"], cached["passages"], cached["checked_at"], True
        st.session_state.pop("online_answer_cache")

    answer, passages = ask_online(question)
    checked_at = datetime.now(timezone.utc)
    if answer and passages and answer != INSUFFICIENT_EVIDENCE:
        st.session_state.online_answer_cache = {
            "question": key,
            "answer": answer,
            "passages": passages,
            "checked_at": checked_at,
            "saved_at": monotonic(),
        }
    return answer, passages, checked_at, False


def load_example():
    st.session_state.phrase = EXAMPLE_PHRASE
    st.session_state.question = EXAMPLE_QUESTION
    clear_answer()


def open_demo():
    st.session_state.search_mode = "Local circulars"
    load_example()
    st.session_state.result = (
        EXAMPLE_QUESTION,
        "SEBI lowered the minimum application size from **₹10,000 to ₹1,000** "
        "on 19 March 2025. The amendment took effect immediately.",
        list(search_passages(EXAMPLE_PHRASE, excerpt_length=800)),
        None,
        False,
    )
    st.session_state.showing_demo = True


def clear_answer():
    st.session_state.pop("result", None)
    st.session_state.pop("showing_demo", None)


def show_workflow():
    st.subheader("How the AI works", anchor="how-it-works")
    st.markdown(
        """
        <div class="workflow">
          <ol aria-label="How the tracker answers a question">
            <li><strong>Retrieve · RAG</strong><span>Find official circulars through the local
            catalog or Tavily. Python ranks PDF excerpts and keeps their page numbers.</span></li>
            <li><strong>Generate · GPT-OSS 20B</strong><span>Groq runs the language model on the
            question and retrieved excerpts. Repeated online questions can use the session cache.</span></li>
            <li><strong>Validate · Citations</strong><span>Python checks that cited source IDs
            belong to the retrieved excerpts. The evaluation also checks factual answers separately.</span></li>
          </ol>
          <p><strong>New circulars</strong> · SEBI RSS feeds the SQLite catalog and the
          Recent circulars list.</p>
        </div>
        """,
        unsafe_allow_html=True,
    )


def show_library():
    with st.container(border=True):
        st.subheader("Source library")
        for title, date, url in SOURCE_DOCUMENTS.values():
            st.markdown(f"**[{title}]({url})**")
            st.caption(date)
        st.divider()
        st.markdown(f"[2026 master circular reference]({MASTER_CIRCULAR})")


def show_evidence(passages):
    st.subheader("PDF evidence")
    for filename, page, text in passages:
        title, date, url = SOURCE_DOCUMENTS[filename]
        with st.expander(f"{title} · Page {page}", expanded=True):
            st.caption(f"{date} · {filename}")
            st.text(text)
            st.link_button(f"Open official PDF at page {page}", f"{url}#page={page}")


def show_online_evidence(passages, heading="PDF evidence"):
    st.subheader(heading)
    for passage in passages:
        with st.expander(f"{passage.title} · Page {passage.page}", expanded=True):
            st.text(passage.excerpt)
            st.link_button(
                f"Open official PDF at page {passage.page}", f"{passage.url}#page={passage.page}"
            )


@st.fragment(run_every="1h")
def show_recent_circulars():
    st.subheader("Recent circulars")
    refresh = st.button("Check SEBI feed now")
    try:
        added = sync_circulars(force=refresh)
    except QuestionError as error:
        st.warning(str(error))
    else:
        if refresh:
            st.caption(f"New circulars added: {added}")

    rows, checked_at = catalog_snapshot()
    if checked_at:
        st.caption(f"Feed checked {checked_at:%d %b %Y at %H:%M UTC}")
    if not rows:
        st.info("No circulars in the local catalog yet.")
        return

    by_url = {url: (title, published) for url, title, published in rows}
    selected = st.selectbox(
        "Circular",
        by_url,
        format_func=lambda url: f"{by_url[url][1] or 'Date unavailable'} · {by_url[url][0]}",
    )
    st.link_button("Open official circular", selected)
    if st.button("Explain what changed"):
        st.session_state.pop("circular_comparison", None)
        try:
            with st.spinner("Checking the circular and its references…"):
                answer, newer, earlier = compare_circular(by_url[selected][0], selected)
        except QuestionError as error:
            st.error(str(error))
        else:
            st.session_state.circular_comparison = (selected, answer, newer, earlier)

    result = st.session_state.get("circular_comparison")
    if result and result[0] == selected:
        _, answer, newer, earlier = result
        st.markdown(answer)
        if earlier:
            old_column, new_column = st.columns(2)
            with old_column:
                show_online_evidence(earlier, "Referenced earlier circular")
            with new_column:
                show_online_evidence(newer, "Selected circular")
        elif newer:
            show_online_evidence(newer, "Selected circular")


def main():
    st.set_page_config(page_title="SEBI Circular Tracker", page_icon="📄", layout="wide")
    st.markdown(
        """
        <style>
        [data-testid="stAppViewContainer"] {
            background:
                radial-gradient(ellipse at 0 0, #f8e9d6 0, transparent 32rem),
                radial-gradient(ellipse at 100% 0, #e0eee6 0, transparent 32rem),
                #eef3f8;
        }
        .block-container {
            box-sizing: border-box; width: 100%; max-width: 1160px;
            padding: 4.75rem clamp(1rem, 3vw, 2rem) 2rem;
        }
        .block-container [data-testid="stColumn"] { min-width: 0; }
        .civic-masthead {
            position: relative;
            display: flex; flex-wrap: wrap; align-items: center;
            justify-content: space-between; gap: 1rem 2rem;
            padding: 1rem clamp(1rem, 3vw, 2rem);
            background: #fff; border: 1px solid #d4dfe9;
            border-radius: 12px; margin-bottom: .9rem;
        }
        .civic-masthead::before {
            content: ""; position: absolute; top: 0; left: 0; right: 0;
            height: 4px; border-radius: 12px 12px 0 0;
            background: linear-gradient(to right, #d8842b 34%, #f7f4ec 34% 66%, #287454 66%);
        }
        .civic-masthead p { margin: 0; }
        .civic-masthead > * { min-width: 0; overflow-wrap: anywhere; }
        .civic-name { font-size: clamp(1.15rem, 3vw, 1.55rem); font-weight: 750; }
        .civic-meta { color: #425b70; font-size: .875rem; }
        .civic-links { display: flex; flex-wrap: wrap; gap: .35rem 1rem; margin-top: .35rem; }
        .civic-masthead a { color: #164f77; text-underline-offset: .17em; }
        .civic-skip { display: inline-block; margin-top: .4rem; font-size: .875rem; }
        .tracker-hero {
            position: relative; overflow: hidden;
            padding: clamp(1.15rem, 2.5vw, 2rem);
            margin-bottom: .5rem; border-radius: 12px;
            border: 1px solid #355470;
            background: radial-gradient(ellipse at 95% 0%, #315d77, transparent 58%),
                        linear-gradient(120deg, #112b44, #163b56);
            color: #f6fbff;
        }
        .tracker-hero h1 { color: #fff; font-size: clamp(1.6rem, 3.4vw, 2.9rem);
                          padding: .3rem 0 .45rem; line-height: 1.12; overflow-wrap: anywhere; }
        .tracker-hero p { color: #d8e7f0; max-width: 49rem; margin: 0; }
        .tracker-hero .eyebrow { color: #a9e3d9; font-size: .875rem; font-weight: 700;
                                 letter-spacing: .065em; text-transform: uppercase; }
        .workflow ol {
            display: grid; grid-template-columns: repeat(3, minmax(0, 1fr));
            gap: .8rem; padding: 0; margin: 0 0 .8rem; list-style: none;
        }
        .workflow li { padding: 1rem; background: #fff; border: 1px solid #d4dfe9;
                       border-top: 3px solid #287454; border-radius: 10px; }
        .workflow li strong, .workflow li span { display: block; }
        .workflow li span { margin-top: .35rem; color: #425b70; }
        .workflow p { margin: 0; padding: .8rem 1rem; background: #e1edf3; border-radius: 10px; }
        [data-testid="stVerticalBlockBorderWrapper"] { background-color: #fff; }
        [data-testid="stText"], [data-testid="stText"] * {
            white-space: pre-wrap; overflow-wrap: anywhere;
        }
        @media (max-width: 720px) {
            .workflow ol { grid-template-columns: 1fr; }
            .block-container [data-testid="stHorizontalBlock"] { flex-direction: column; }
            .block-container [data-testid="stColumn"] {
                width: 100%; flex: 0 0 auto;
            }
        }
        </style>
        <header class="civic-masthead" aria-label="Tracker masthead">
          <div>
            <p class="civic-name" lang="hi">सेबी परिपत्र ट्रैकर</p>
            <p class="civic-meta">Independent project using official SEBI documents</p>
            <a class="civic-skip" href="#ask-about-a-circular">Skip to circular search</a>
            <a class="civic-skip" href="#evaluation-results">View evaluation results</a>
            <a class="civic-skip" href="#how-it-works">How the AI works</a>
            <a class="civic-skip" href="./Project_Overview" target="_self">Project overview</a>
          </div>
          <nav aria-label="Official SEBI verification and investor resources">
            <p><strong>Official SEBI Check</strong></p>
            <div class="civic-links">
              <a href="https://www.sebi.gov.in/qr-verification.html">Scan QR</a>
              <a href="https://investor.sebi.gov.in/upi-verification.html">Enter UPI ID</a>
              <a href="https://www.sebi.gov.in/account-verification.html">Check account</a>
              <a href="https://investor.sebi.gov.in/">Investor website</a>
            </div>
          </nav>
        </header>
        <section class="tracker-hero" aria-label="About the tracker">
          <p class="eyebrow">Social Stock Exchange</p>
          <h1>SEBI Circular Tracker</h1>
          <p>Ask about SEBI rule changes. The AI finds and explains relevant evidence,
             with original PDF pages you can verify.</p>
        </section>
        """,
        unsafe_allow_html=True,
    )
    st.button("Try the demo", type="primary", on_click=open_demo)
    search, library = st.columns([2, 1], gap="large")

    with search:
        st.subheader("Ask about a circular")
        mode = st.radio(
            "Search mode", ["Local circulars", "Search SEBI online"], horizontal=True,
            key="search_mode", on_change=clear_answer,
        )
        online = mode == "Search SEBI online"
        if not online:
            st.button("Fill in the sample question", on_click=load_example)
        else:
            st.caption("Searches public SEBI circulars. Enter a general question without private details.")
        with st.form("sebi_online" if online else "sebi_question"):
            if online:
                question = st.text_area(
                    "Question", key="online_question", max_chars=350,
                    placeholder="What changed in SEBI’s mutual fund nomination rules in 2026?",
                )
                refresh_sources = st.checkbox("Refresh sources")
            else:
                phrase = st.text_input("Search phrase", key="phrase", placeholder=EXAMPLE_PHRASE)
                question = st.text_area("Question", key="question", placeholder=EXAMPLE_QUESTION)
            submitted = st.form_submit_button("Ask SEBI", type="primary")

    with library:
        show_library()

    if submitted:
        clear_answer()
        checked_at = None
        from_cache = False
        try:
            with st.spinner("Searching the circulars and preparing your answer…"):
                if online:
                    answer, passages, checked_at, from_cache = ask_online_with_cache(
                        question, refresh_sources
                    )
                else:
                    answer, passages = ask_sebi(phrase, question)
        except QuestionError as error:
            st.error(str(error))
        else:
            if passages:
                st.session_state.result = (question, answer, passages, checked_at, from_cache)
            else:
                st.info(
                    "No matching official SEBI passages found. Try a more specific question."
                    if online else "No matching passages found. Try a phrase that appears in the PDFs."
                )

    if "result" in st.session_state:
        asked_question, answer, passages, checked_at, from_cache = st.session_state.result
        answer_column, evidence_column = st.columns([1, 1], gap="large")
        with answer_column:
            with st.container(border=True):
                st.subheader("Answer")
                st.caption(asked_question)
                demo = st.session_state.get("showing_demo")
                if demo:
                    st.caption("Verified demo · No live model call")
                if checked_at:
                    status = "Saved answer" if from_cache else "Fresh search"
                    st.caption(f"{status} · Sources checked {checked_at:%d %b %Y at %H:%M UTC}")
                st.markdown(answer)
                if not demo and answer != INSUFFICIENT_EVIDENCE:
                    st.caption(f"Groq · {MODEL} · {len(passages)} retrieved excerpts")
        with evidence_column:
            if online:
                show_online_evidence(passages)
            else:
                show_evidence(passages)

    st.divider()
    show_workflow()
    st.divider()
    show_recent_circulars()

    st.divider()
    st.subheader("Evaluation results", anchor="evaluation-results")
    st.markdown(EVALUATION_REPORT.read_text(encoding="utf-8"))


if __name__ == "__main__":
    main()
