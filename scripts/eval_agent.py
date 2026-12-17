"""Run the 30-question agent eval against Claude and grade the answers.

Needs ANTHROPIC_API_KEY (in .env) and the "docs" index
(python -m telemetry_copilot.rag.index). Cost: about $0.10 for Haiku, about $2 for Sonnet.

Usage:
    python scripts/eval_agent.py                         # Haiku, all 30 questions
    python scripts/eval_agent.py --models claude-haiku-5-5,claude-sonnet-5-5
    python scripts/eval_agent.py --ids a01,d01           # a few questions while debugging

The agent runs in investigation mode: incident tickets opened in October are hidden, so it
has to diagnose October faults from sensor data and documents rather than read the answer
from the finished ticket.
"""

from __future__ import annotations

import argparse
import json
import statistics
import time
from collections import defaultdict
from datetime import UTC, datetime
from pathlib import Path

import anthropic

from telemetry_copilot.agent import Agent, AgentConfig
from telemetry_copilot.agent_eval import grade, load_questions
from telemetry_copilot.config import get_settings
from telemetry_copilot.llm import HAIKU, AnthropicLLM
from telemetry_copilot.toolkit import Toolkit

INVESTIGATION_CUTOFF = datetime(2026, 10, 1, tzinfo=UTC)


def run_model(model: str, questions, toolkit: Toolkit, llm: AnthropicLLM, out_dir: Path) -> dict:
    agent = Agent(toolkit, llm, AgentConfig(model=model))
    rows = []
    print(f"\n=== {model}: {len(questions)} questions ===")
    for q in questions:
        try:
            r = agent.ask(q.question)
        except (anthropic.AuthenticationError, anthropic.PermissionDeniedError) as exc:
            raise SystemExit(
                f"\nThe API rejected the key ({type(exc).__name__}). Check ANTHROPIC_API_KEY in "
                ".env: it must be the full key, copied with the console's copy button.") from None
        except Exception as exc:  # an API error counts as a wrong answer, and is reported
            print(f"  {q.qid}  ERROR {type(exc).__name__}: {exc}")
            rows.append(dict(id=q.qid, category=q.category, question=q.question, correct=False,
                             tool_selection=False, error=f"{type(exc).__name__}: {exc}"))
            continue
        g = grade(q, r.answer, r.tools_used)
        rows.append(dict(id=q.qid, category=q.category, correct=g.correct,
                         tool_selection=g.tool_selection, failed_checks=g.failed_checks,
                         **r.to_dict()))
        mark = "PASS" if g.correct else "FAIL"
        print(f"  {q.qid}  {mark}  tools={','.join(r.tools_used) or '-':40.40} "
              f"steps={r.steps} ${r.cost_usd or 0:.4f} {r.latency_s:5.1f}s"
              + ("" if g.correct else f"   missing: {'; '.join(g.failed_checks)}"))
    ok = [r for r in rows if "error" not in r]
    by_cat = defaultdict(list)
    for r in rows:
        by_cat[r["category"]].append(r["correct"])
    summary = dict(
        model=model,
        n=len(rows),
        correct=sum(r["correct"] for r in rows),
        accuracy=round(sum(r["correct"] for r in rows) / len(rows), 3),
        tool_selection=round(sum(r["tool_selection"] for r in rows) / len(rows), 3),
        by_category={c: f"{sum(v)}/{len(v)}" for c, v in by_cat.items()},
        errors=len(rows) - len(ok),
        total_cost_usd=round(sum(r["cost_usd"] or 0 for r in ok), 4),
        cost_per_question_usd=round(statistics.mean(r["cost_usd"] or 0 for r in ok), 5) if ok else None,
        median_latency_s=round(statistics.median(r["latency_s"] for r in ok), 1) if ok else None,
        avg_tool_calls=round(statistics.mean(len(r["tool_calls"]) for r in ok), 1) if ok else None,
        avg_input_tokens=round(statistics.mean(r["input_tokens"] for r in ok)) if ok else None,
        avg_output_tokens=round(statistics.mean(r["output_tokens"] for r in ok)) if ok else None,
        answers_with_citations=round(
            sum(bool(r["doc_citations"] or r["data_citations"]) for r in ok) / len(ok), 3) if ok else None,
        measured_at=datetime.now(UTC).isoformat(timespec="seconds"),
    )
    out = out_dir / f"agent_eval_{model}.json"
    out.write_text(json.dumps({"summary": summary, "questions": rows}, indent=2))
    print(f"  -> {summary['correct']}/{summary['n']} correct ({summary['accuracy']:.0%}), "
          f"tool selection {summary['tool_selection']:.0%}, "
          f"${summary['total_cost_usd']:.3f} total, median {summary['median_latency_s']}s; "
          f"wrote {out}")
    return summary


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--models", default=HAIKU)
    ap.add_argument("--ids", default="", help="comma-separated question ids (default: all)")
    ap.add_argument("--out-dir", type=Path, default=Path("results"))
    args = ap.parse_args()

    get_settings()  # loads .env, including ANTHROPIC_API_KEY
    questions = load_questions()
    if args.ids:
        wanted = set(args.ids.split(","))
        questions = [q for q in questions if q.qid in wanted]
    toolkit = Toolkit(incident_cutoff=INVESTIGATION_CUTOFF)
    llm = AnthropicLLM()
    args.out_dir.mkdir(parents=True, exist_ok=True)

    t0 = time.perf_counter()
    summaries = [run_model(m.strip(), questions, toolkit, llm, args.out_dir)
                 for m in args.models.split(",")]
    print(f"\n{'model':22} {'correct':>8} {'accuracy':>9} {'tools':>6} {'$/question':>11} "
          f"{'median s':>9}")
    for s in summaries:
        median = "-" if s["median_latency_s"] is None else s["median_latency_s"]
        print(f"{s['model']:22} {s['correct']:>5}/{s['n']:<2} {s['accuracy']:>9.0%} "
              f"{s['tool_selection']:>6.0%} {s['cost_per_question_usd'] or 0:>11.5f} "
              f"{median:>9}")
    if len(summaries) > 1 and all(s["cost_per_question_usd"] for s in summaries):
        base = summaries[0]["cost_per_question_usd"]
        for s in summaries[1:]:
            print(f"{s['model']} costs {s['cost_per_question_usd'] / base:.1f}x "
                  f"{summaries[0]['model']} per question")
    if len(summaries) > 1:
        (args.out_dir / "agent_eval_summary.json").write_text(json.dumps(summaries, indent=2))
    print(f"done in {time.perf_counter() - t0:.0f}s")


if __name__ == "__main__":
    main()
