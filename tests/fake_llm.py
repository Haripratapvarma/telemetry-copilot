"""A scripted stand-in for Claude, returning real Anthropic SDK response objects.

Each script step is either a final text answer or a list of tool calls. The fake records
every request so tests can check what the agent sent (messages, tools, tool_choice).
"""

from __future__ import annotations

import copy
import itertools
from collections.abc import Callable
from typing import Any

from anthropic.types import Message, TextBlock, ToolUseBlock, Usage

Step = str | list[tuple[str, dict[str, Any]]] | Callable[[list[dict[str, Any]]], Any]
_ids = itertools.count(1)


def text(answer: str, tokens: tuple[int, int] = (1000, 200)) -> Message:
    return Message(id=f"msg_{next(_ids)}", type="message", role="assistant",
                   model="fake", stop_reason="end_turn", stop_sequence=None,
                   content=[TextBlock(type="text", text=answer)],
                   usage=Usage(input_tokens=tokens[0], output_tokens=tokens[1]))


def tool_calls(calls: list[tuple[str, dict[str, Any]]],
               tokens: tuple[int, int] = (1000, 100)) -> Message:
    blocks = [ToolUseBlock(type="tool_use", id=f"toolu_{next(_ids)}", name=n, input=a)
              for n, a in calls]
    return Message(id=f"msg_{next(_ids)}", type="message", role="assistant",
                   model="fake", stop_reason="tool_use", stop_sequence=None,
                   content=[TextBlock(type="text", text="Checking.")] + blocks,
                   usage=Usage(input_tokens=tokens[0], output_tokens=tokens[1]))


class ScriptedLLM:
    def __init__(self, script: list[Step]) -> None:
        self.script = list(script)
        self.requests: list[dict[str, Any]] = []

    def create(self, *, model, system, messages, tools, max_tokens, tool_choice=None):
        self.requests.append(dict(model=model, system=system, tools=tools,
                                  messages=copy.deepcopy(messages), tool_choice=tool_choice))
        if tool_choice == {"type": "none"}:
            return text("Final answer after budget.")
        step = self.script.pop(0) if self.script else "Done."
        if callable(step):
            step = step(messages)
        if isinstance(step, str):
            return text(step)
        if isinstance(step, Message):
            return step
        return tool_calls(step)

    def last_tool_results(self) -> list[dict[str, Any]]:
        """The tool_result blocks the agent sent in its most recent request."""
        content = self.requests[-1]["messages"][-1]["content"]
        return [b for b in content if isinstance(b, dict) and b.get("type") == "tool_result"]
