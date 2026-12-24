"""Score the code-only scan (no model, no network) on the labelled messages.

Usage, from backend/: python -m evals.score_scan [--show]
Both sets were written without sight of the rules. messages.jsonl was then used to improve
them, so its score is flattering. holdout.jsonl is only ever scored, never read, when
changing the rules: that is the honest number.
"""

import argparse
import json
from pathlib import Path

from app.evidence.scan import scan


def load(name: str = "messages") -> list[dict]:
    path = Path(__file__).parent / f"{name}.jsonl"
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def judge(row: dict) -> dict:
    asks = scan(row["text"])
    stop = any(a.strong and a.kind in ("payment", "credentials", "task_scheme") for a in asks)
    return {"stop": stop, "held": stop or bool(asks), "asks": asks}


def score(rows: list[dict]) -> dict:
    scams = [r for r in rows if r["expected"] == "STOP"]
    doubtful = [r for r in rows if r["expected"] == "NOT_PROCEED"]
    genuine = [r for r in rows if r["expected"] == "NOT_STOP"]
    return {
        "messages": len(rows),
        "scams stopped": f"{sum(judge(r)['stop'] for r in scams)}/{len(scams)}",
        "scams at least held back": f"{sum(judge(r)['held'] for r in scams)}/{len(scams)}",
        "doubtful held back (text alone)": f"{sum(judge(r)['held'] for r in doubtful)}/{len(doubtful)}",
        "genuine wrongly stopped": f"{sum(judge(r)['stop'] for r in genuine)}/{len(genuine)}",
        "genuine held back": f"{sum(judge(r)['held'] for r in genuine)}/{len(genuine)}",
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--show", action="store_true", help="print the mistakes in messages.jsonl")
    options = parser.parse_args()
    for name in ("messages", "holdout"):
        print(name, json.dumps(score(load(name))))
    if options.show:
        for row in load("messages"):
            got = judge(row)
            if (row["expected"] == "STOP") != got["stop"] or (row["expected"] == "NOT_PROCEED" and not got["held"]):
                print("\n==", row["id"], row["expected"], [(a.kind, a.strong, a.excerpt) for a in got["asks"]])
                print(row["text"])
