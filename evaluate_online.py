import argparse
import json
from pathlib import Path
import re
import time

from ask_sebi import INSUFFICIENT_EVIDENCE, QuestionError
from search_sebi_web import ask_online

ROOT = Path(__file__).resolve().parent


def score_case(case):
    result = {"id": case["id"], "retrieval": None, "citation": None, "answer": False}
    try:
        answer, passages = ask_online(case["question"])
    except QuestionError as error:
        return dict(result, output=str(error))

    result["output"] = answer
    if case["source"] is None:
        result["answer"] = not answer or answer == INSUFFICIENT_EVIDENCE
        return result

    result["retrieval"] = any(p.url == case["source"] for p in passages)
    body, _, citations = (answer or "").partition("\n\nSources:\n")
    cited_labels = set(citations.splitlines())
    urls_by_label = {}
    for passage in passages:
        label = f"- {passage.title}, page {passage.page}"
        urls_by_label.setdefault(label, set()).add(passage.url)
    result["citation"] = any(
        p.url == case["source"] and p.page == case["page"]
        and f"- {p.title}, page {p.page}" in cited_labels
        and urls_by_label[f"- {p.title}, page {p.page}"] == {case["source"]}
        for p in passages
    )
    normalized = re.sub(r"(?<=\d)[,\s](?=\d)", "", body.lower())
    normalized = " ".join(normalized.replace(",", " ").split())
    result["answer"] = all(re.search(pattern, normalized) for pattern in case["patterns"])
    return result


def main():
    parser = argparse.ArgumentParser(description="Run live evidence and answer checks across SEBI topics.")
    parser.add_argument("--limit", type=int, help="Run only the first N questions")
    parser.add_argument("--output", type=Path, help="Save JSON results to this path")
    args = parser.parse_args()
    cases = json.loads((ROOT / "online_evaluation_cases.json").read_text(encoding="utf-8"))
    results = []
    for case in cases[:args.limit]:
        result = score_case(case)
        if "HTTP 429" in (result["output"] or ""):
            time.sleep(12)
            result = score_case(case)
        results.append(result)
        print(json.dumps(result, ensure_ascii=False), flush=True)
        if args.output:
            args.output.write_text(json.dumps(results, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
