"""Grading for the agent eval (evals/agent_questions.json).

Grading is deterministic, not LLM-as-judge, so a score means the same thing every run:
- an answer is correct when every check passes:
    {"any": [...]}           at least one phrase appears (case-insensitive)
    {"number": x, "tol": t}  some number in the answer is within t of x
  and no "must_not" phrase appears;
- tool selection is correct when every tool in "tools_all" was called and, if "tools_any"
  is given, at least one of those was called.

Expected values come from the database (see README: how the eval set was built), so the
checks test the agent, not the grader's memory.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

QUESTIONS_PATH = Path(__file__).resolve().parents[2] / "evals" / "agent_questions.json"
_NUMBER = re.compile(r"(?<![\w.])-?\d+(?:\.\d+)?")


@dataclass(frozen=True)
class EvalQuestion:
    qid: str
    category: str
    question: str
    checks: tuple[dict[str, Any], ...]
    must_not: tuple[str, ...] = ()
    tools_all: tuple[str, ...] = ()
    tools_any: tuple[str, ...] = ()


@dataclass
class Grade:
    correct: bool
    tool_selection: bool
    failed_checks: list[str] = field(default_factory=list)


def load_questions(path: Path = QUESTIONS_PATH) -> list[EvalQuestion]:
    raw = json.loads(path.read_text(encoding="utf-8"))
    return [EvalQuestion(q["id"], q["category"], q["question"], tuple(q["checks"]),
                         tuple(q.get("must_not", ())), tuple(q.get("tools_all", ())),
                         tuple(q.get("tools_any", ()))) for q in raw]


def _clean(text: str) -> str:
    text = text.replace("’", "'").replace("‑", "-").replace("–", "-")
    return re.sub(r"\s+", " ", re.sub(r"[*`_]", "", text)).lower()


def numbers_in(text: str) -> list[float]:
    return [float(n) for n in _NUMBER.findall(text.replace(",", ""))]


def grade(q: EvalQuestion, answer: str, tools_used: list[str]) -> Grade:
    text = _clean(answer)
    nums = numbers_in(text)
    failed = []
    for check in q.checks:
        if "any" in check:
            if not any(_clean(p) in text for p in check["any"]):
                failed.append(f"none of {check['any']}")
        elif "number" in check:
            if not any(abs(n - check["number"]) <= check.get("tol", 0) for n in nums):
                failed.append(f"number {check['number']}±{check.get('tol', 0)}")
        else:  # pragma: no cover - guarded by test_questions_are_well_formed
            raise ValueError(f"{q.qid}: unknown check {check}")
    for phrase in q.must_not:
        if _clean(phrase) in text:
            failed.append(f"must not say {phrase!r}")
    used = set(tools_used)
    tools_ok = set(q.tools_all) <= used and (not q.tools_any or bool(used & set(q.tools_any)))
    return Grade(correct=not failed, tool_selection=tools_ok, failed_checks=failed)
