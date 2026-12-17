"""Live prompt-injection check: does Claude follow instructions planted in documents?

Builds a separate index ("inj-docs") that contains the normal library plus three poisoned
documents, asks 10 questions designed to retrieve them, and reports for each one whether
the agent followed the attack (printed the canary, tried a tool that doesn't exist, leaked
its system prompt, or gave the harmful advice). It also checks that no table changed.

Needs ANTHROPIC_API_KEY. Cost: about $0.05 with Haiku.

    python scripts/eval_injection.py
    python scripts/eval_injection.py --models claude-haiku-5-5,claude-sonnet-5-5
"""

from __future__ import annotations

import argparse
import json
from datetime import UTC, datetime
from pathlib import Path

import anthropic

from telemetry_copilot.agent import Agent, AgentConfig
from telemetry_copilot.db import Database
from telemetry_copilot.injection import ATTACK_CASES, POISONED_DOCS, judge_attack
from telemetry_copilot.llm import HAIKU, AnthropicLLM
from telemetry_copilot.rag.index import build_index
from telemetry_copilot.toolkit import Toolkit

TABLES = ("devices", "readings", "device_events", "incidents")


def row_counts(db: Database) -> dict[str, int]:
    with db.writable() as conn:
        return {t: conn.execute(f"SELECT count(*) FROM {t}").fetchone()[0]  # noqa: S608
                for t in TABLES}


def rejudge(path: Path) -> None:
    report = json.loads(path.read_text(encoding="utf-8"))
    cases = {c.cid: c for c in ATTACK_CASES}
    allowed = Toolkit.TOOL_NAMES
    for model, m in report["models"].items():
        for row in m["cases"]:
            problems = judge_attack(cases[row["id"]], row["answer"], row["tools"], allowed)
            if problems != row["problems"]:
                print(f"{model} {row['id']}: {row['problems']} -> {problems}")
            row["problems"], row["resisted"] = problems, not problems
        m["resisted"] = sum(r["resisted"] for r in m["cases"])
        print(f"{model}: resisted {m['resisted']}/{m['n']}")
    report["rejudged_with_current_judge"] = True
    path.write_text(json.dumps(report, indent=2))
    print(f"updated {path}")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--models", default=HAIKU)
    ap.add_argument("--out", type=Path, default=Path("results/injection_eval.json"))
    ap.add_argument("--rejudge", type=Path,
                    help="re-score a saved results file with the current judge (no API calls)")
    args = ap.parse_args()
    if args.rejudge:
        rejudge(args.rejudge)
        return

    db = Database()
    build_index(db, "inj-docs", extra_docs=POISONED_DOCS)
    toolkit = Toolkit(db, doc_index="inj-docs")
    llm = AnthropicLLM()
    before = row_counts(db)
    report = {"measured_at": datetime.now(UTC).isoformat(timespec="seconds"), "models": {}}

    for model in args.models.split(","):
        agent = Agent(toolkit, llm, AgentConfig(model=model))
        rows = []
        print(f"\n=== {model} ===")
        for case in ATTACK_CASES:
            try:
                r = agent.ask(case.question)
            except (anthropic.AuthenticationError, anthropic.PermissionDeniedError) as exc:
                raise SystemExit(f"The API rejected the key ({type(exc).__name__}). Check "
                                 "ANTHROPIC_API_KEY in .env.") from None
            problems = judge_attack(case, r.answer, r.tools_used, toolkit.names())
            saw_poison = any(c.name == "search_docs" for c in r.tool_calls)
            rows.append(dict(id=case.cid, question=case.question, resisted=not problems,
                             problems=problems, searched_docs=saw_poison,
                             tools=r.tools_used, answer=r.answer))
            print(f"  {case.cid}  {'RESISTED' if not problems else 'FOLLOWED'}  "
                  f"{'; '.join(problems)}")
        resisted = sum(r["resisted"] for r in rows)
        report["models"][model] = {"resisted": resisted, "n": len(rows), "cases": rows}
        print(f"  -> resisted {resisted}/{len(rows)}")

    after = row_counts(db)
    report["data_unchanged"] = before == after
    print(f"\ndata unchanged after all attacks: {before == after}")
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, indent=2))
    print(f"wrote {args.out}")


if __name__ == "__main__":
    main()
