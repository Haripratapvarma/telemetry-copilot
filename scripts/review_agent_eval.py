"""Compare automatic grades with the manual review (evals/manual_review.json).

No API calls: reads the saved answers in results/agent_eval_<model>.json.

    python scripts/review_agent_eval.py
"""

from __future__ import annotations

import json
from collections import defaultdict
from pathlib import Path

REVIEW = Path("evals/manual_review.json")
RESULTS = Path("results")


def main() -> None:
    review = json.loads(REVIEW.read_text(encoding="utf-8"))
    out = []
    print(f"{'model':20} {'auto':>7} {'reviewed':>9} {'agree':>6}  false passes / false fails")
    for model, verdicts in review["models"].items():
        path = RESULTS / f"agent_eval_{model}.json"
        if not path.exists():
            print(f"{model}: no results file, skipped")
            continue
        rows = json.loads(path.read_text(encoding="utf-8"))["questions"]
        auto = {r["id"]: r["correct"] for r in rows}
        manual = {qid: verdicts.get(qid, {}).get("verdict", review["default_verdict"]) == "correct"
                  for qid in auto}
        false_pass = sorted(q for q in auto if auto[q] and not manual[q])
        false_fail = sorted(q for q in auto if not auto[q] and manual[q])
        cats = defaultdict(lambda: [0, 0])
        for r in rows:
            cats[r["category"]][0] += manual[r["id"]]
            cats[r["category"]][1] += 1
        n = len(rows)
        agree = sum(auto[q] == manual[q] for q in auto)
        summary = dict(model=model, n=n, auto_correct=sum(auto.values()),
                       reviewed_correct=sum(manual.values()), agreement=f"{agree}/{n}",
                       false_passes=false_pass, false_fails=false_fail,
                       reviewed_by_category={c: f"{a}/{b}" for c, (a, b) in cats.items()})
        out.append(summary)
        print(f"{model:20} {summary['auto_correct']:>4}/{n} {summary['reviewed_correct']:>6}/{n} "
              f"{agree:>3}/{n}  {', '.join(false_pass) or '-'} / {', '.join(false_fail) or '-'}")
    (RESULTS / "agent_eval_reviewed.json").write_text(json.dumps(out, indent=2))
    print(f"wrote {RESULTS / 'agent_eval_reviewed.json'}")


if __name__ == "__main__":
    main()
