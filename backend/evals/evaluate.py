"""Measure verdicts with the real model on the labelled messages.

Usage, from backend/: python -m evals.evaluate [--set holdout] [--limit 12] [--report]
Each message costs about 4 model calls, so a free key covers about 12 a day. Results are
added to evals/results-<set>.jsonl; run it again another day and it carries on where it stopped.
The number that matters most is "scams told to proceed": it must be 0.
"""

import argparse
import json
from pathlib import Path

from app.input import InputUnreadable
from app.investigation.pipeline import run_investigation
from app.llm.llm_client import ModelCallError
from evals.score_scan import load


def report(rows: list[dict]) -> dict:
    def count(expected: str, *decisions: str) -> str:
        own = [r for r in rows if r["expected"] == expected]
        return f"{sum(r['decision'] in decisions for r in own)}/{len(own)}"

    return {
        "checked": len(rows),
        "scams stopped": count("STOP", "STOP"),
        "scams told to proceed": count("STOP", "PROCEED"),
        "doubtful told to proceed": count("NOT_PROCEED", "PROCEED"),
        "genuine wrongly stopped": count("NOT_STOP", "STOP"),
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--set", default="holdout", choices=["holdout", "messages"])
    parser.add_argument("--limit", type=int, default=12)
    parser.add_argument("--report", action="store_true", help="only print the figures so far")
    options = parser.parse_args()
    path = Path(__file__).parent / f"results-{options.set}.jsonl"
    done = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()] if path.exists() else []
    if not options.report:
        seen = {r["id"] for r in done}
        for row in [r for r in load(options.set) if r["id"] not in seen][: options.limit]:
            try:
                result = run_investigation(row["text"])
                outcome = {"decision": result.decision, "rule": result.rule, "company": result.company, "calls": result.model_calls}
            except InputUnreadable as problem:
                outcome = {"decision": "NOT AN OFFER", "rule": str(problem), "company": None, "calls": 1}
            except ModelCallError as problem:
                print(f"Stopped: {problem}")
                break
            done.append({"id": row["id"], "expected": row["expected"], **outcome})
            with path.open("a", encoding="utf-8") as file:
                file.write(json.dumps(done[-1], ensure_ascii=False) + "\n")
            print(row["id"], row["expected"], "->", outcome["decision"])
    print(json.dumps(report(done), indent=2))


if __name__ == "__main__":
    main()
