"""REST API over the same tools and agent.

    uvicorn telemetry_copilot.api:app --reload        # docs at http://localhost:8000/docs

GET  /health             database reachable?
GET  /tools              tool names, descriptions and JSON input schemas
POST /tools/{name}       run one tool with a JSON body (same validation as the agent)
POST /ask                ask the Claude agent a question (needs ANTHROPIC_API_KEY)
"""

from __future__ import annotations

import json
from collections.abc import Callable
from functools import lru_cache
from typing import Annotated, Any

from fastapi import Body, Depends, FastAPI, HTTPException
from pydantic import BaseModel, Field

from .agent import Agent, AgentConfig
from .llm import DEFAULT_MODEL, HAIKU, SONNET
from .toolkit import Toolkit

app = FastAPI(
    title="Telemetry Copilot",
    description="Read-only telemetry tools and a Claude agent for equipment diagnostics.",
    version="0.3.0",
)


@lru_cache
def get_toolkit() -> Toolkit:
    return Toolkit()


def get_agent_factory():
    def make(model: str) -> Agent:
        return Agent(toolkit=get_toolkit(), config=AgentConfig(model=model))
    return make


class AskRequest(BaseModel):
    question: str = Field(min_length=3, max_length=2000)
    model: str = Field(default=DEFAULT_MODEL, pattern=f"^({HAIKU}|{SONNET})$")


@app.get("/health")
def health(tk: Annotated[Toolkit, Depends(get_toolkit)]) -> dict[str, Any]:
    outcome = tk.call("list_devices", {})
    if not outcome.ok:
        raise HTTPException(503, outcome.content)
    return {"status": "ok", "devices": len(json.loads(outcome.content))}


@app.get("/tools")
def list_tools(tk: Annotated[Toolkit, Depends(get_toolkit)]) -> list[dict[str, Any]]:
    return tk.anthropic_tools()


@app.post("/tools/{name}")
def run_tool(name: str, tk: Annotated[Toolkit, Depends(get_toolkit)],
             arguments: Annotated[dict[str, Any] | None, Body()] = None) -> Any:
    if name not in tk.specs:
        raise HTTPException(404, f"Unknown tool {name!r}")
    outcome = tk.call(name, arguments or {})
    if not outcome.ok:
        raise HTTPException(422, outcome.content)
    return json.loads(outcome.content)


@app.post("/ask")
def ask(req: AskRequest,
        make_agent: Annotated[Callable[[str], Agent], Depends(get_agent_factory)]
        ) -> dict[str, Any]:
    try:
        agent = make_agent(req.model)
    except RuntimeError as exc:  # missing API key or optional dependency
        raise HTTPException(503, str(exc)) from exc
    return agent.ask(req.question).to_dict()
