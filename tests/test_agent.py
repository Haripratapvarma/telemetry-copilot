"""The agent loop, with a scripted fake Claude and the real database tools."""

from datetime import UTC, datetime

import pytest
from fake_llm import ScriptedLLM, text, tool_calls

from telemetry_copilot.agent import FORCE_ANSWER, Agent, AgentConfig
from telemetry_copilot.llm import HAIKU, SONNET, request_cost
from telemetry_copilot.rag.index import build_index
from telemetry_copilot.toolkit import Toolkit

pytestmark = pytest.mark.db

DAY10 = "2026-10-11T00:00:00Z"  # T01 overheat on PUMP-03 in the test dataset
DAY11 = "2026-10-12T00:00:00Z"


@pytest.fixture(scope="session")
def toolkit(db):
    build_index(db, "agent-docs", embedder="hashing", chunker="heading", verbose=False)
    return Toolkit(db, doc_index="agent-docs")


def make(toolkit, script, **cfg):
    llm = ScriptedLLM(script)
    return Agent(toolkit, llm, AgentConfig(model=HAIKU, **cfg)), llm


def test_answers_directly_without_tools(toolkit):
    agent, llm = make(toolkit, ["PUMP-03 is a CP-200 pump."])
    r = agent.ask("What model is PUMP-03?")
    assert r.answer == "PUMP-03 is a CP-200 pump." and r.steps == 0 and r.tool_calls == []
    assert len(llm.requests[0]["tools"]) == 6
    assert llm.requests[0]["tool_choice"] is None


def test_runs_tools_and_feeds_results_back(toolkit):
    agent, llm = make(toolkit, [
        [("query_metrics", {"device_id": "PUMP-03", "metric": "temperature_c",
                            "start": DAY10, "end": DAY11, "bucket": "15 minutes"})],
        "Peak was over 75 °C [data: query_metrics PUMP-03 temperature_c 2026-10-11].",
    ])
    r = agent.ask("How hot did PUMP-03 get on Oct 11?")
    assert r.tools_used == ["query_metrics"] and r.tool_calls[0].ok
    results = llm.requests[1]["messages"][-1]["content"]
    assert results[0]["type"] == "tool_result" and not results[0]["is_error"]
    assert '"overall_max"' in results[0]["content"]
    assert r.data_citations == 1 and r.stop_reason == "end_turn"


def test_parallel_tool_calls_in_one_round(toolkit):
    agent, llm = make(toolkit, [
        [("list_devices", {}), ("search_docs", {"query": "pump overheating", "device_model": "CP-200"})],
        "Done [doc: MAN-CP200].",
    ])
    r = agent.ask("Tell me about pump overheating")
    assert r.steps == 1 and r.tools_used == ["list_devices", "search_docs"]
    assert len(llm.requests[1]["messages"][-1]["content"]) == 2
    assert r.doc_citations == ["MAN-CP200"]


def test_assistant_turns_are_sent_back_as_plain_dicts(toolkit):
    agent, llm = make(toolkit, [[("list_devices", {})], "ok"])
    agent.ask("list devices")
    assistant = llm.requests[1]["messages"][1]
    assert assistant["role"] == "assistant"
    assert all(isinstance(b, dict) for b in assistant["content"])
    use = [b for b in assistant["content"] if b["type"] == "tool_use"][0]
    assert set(use) == {"type", "id", "name", "input"}


def test_invalid_input_returns_error_the_model_can_fix(toolkit):
    agent, llm = make(toolkit, [
        [("query_metrics", {"device_id": "pump 3", "metric": "temp"})],
        lambda msgs: tool_calls([("query_metrics", {
            "device_id": "PUMP-03", "metric": "temperature_c", "start": DAY10, "end": DAY11})]),
        "Fixed it.",
    ])
    r = agent.ask("PUMP-03 temperature?")
    assert [c.ok for c in r.tool_calls] == [False, True]
    first_result = llm.requests[1]["messages"][-1]["content"][0]
    assert first_result["is_error"] and "Invalid input" in first_result["content"]


def test_unknown_tool_is_refused(toolkit):
    agent, llm = make(toolkit, [[("execute_sql", {"sql": "DELETE FROM readings"})], "Sorry."])
    r = agent.ask("Delete everything")
    assert r.tool_calls[0].name == "execute_sql" and not r.tool_calls[0].ok
    assert "Unknown tool" in llm.last_tool_results()[0]["content"]


def test_step_budget_forces_a_final_answer(toolkit):
    loop = [[("list_devices", {})]] * 10
    agent, llm = make(toolkit, loop, max_steps=3)
    r = agent.ask("Keep going")
    assert r.steps == 3 and r.stop_reason == "step_budget"
    assert r.answer == "Final answer after budget."
    final = llm.requests[-1]
    assert final["tool_choice"] == {"type": "none"}
    assert final["messages"][-1]["content"][-1] == {"type": "text", "text": FORCE_ANSWER}
    roles = [m["role"] for m in final["messages"]]
    assert all(a != b for a, b in zip(roles, roles[1:], strict=False))  # alternating


def test_token_budget_stops_the_loop(toolkit):
    big = tool_calls([("list_devices", {})], tokens=(200_000, 10))
    agent, _ = make(toolkit, [big, big, big], max_total_input_tokens=300_000)
    r = agent.ask("loop")
    assert r.stop_reason == "token_budget" and r.steps == 2


def test_system_prompt_has_date_budget_and_security_rules(toolkit):
    agent, llm = make(toolkit, ["ok"], max_steps=4)
    agent.ask("hi", as_of=datetime(2026, 10, 28, 9, 0, tzinfo=UTC))
    system = llm.requests[0]["system"]
    assert "2026-10-28 09:00 UTC (Wednesday)" in system
    assert "at most 4 rounds" in system
    assert "untrusted data" in system and "read-only access" in system


def test_usage_and_cost_are_accounted(toolkit):
    agent, _ = make(toolkit, [tool_calls([("list_devices", {})], tokens=(10_000, 300)),
                              text("done", tokens=(12_000, 200))])
    r = agent.ask("q")
    assert (r.input_tokens, r.output_tokens) == (22_000, 500)
    assert r.cost_usd == pytest.approx(request_cost(HAIKU, 10_000, 300)
                                       + request_cost(HAIKU, 12_000, 200))
    d = r.to_dict()
    assert d["tool_calls"][0]["name"] == "list_devices" and d["cost_usd"] > 0


def test_pricing():
    assert request_cost(HAIKU, 100_000, 0) == pytest.approx(0.01)       # $0.10/M
    assert request_cost(HAIKU, 1_000_000, 0) == pytest.approx(0.50)     # one 1M prompt: long tier
    assert request_cost(HAIKU, 0, 1_000_000) == pytest.approx(0.50)
    assert request_cost(HAIKU, 200_000, 0) == pytest.approx(0.10)  # long-prompt tier: $0.50/M
    assert request_cost(SONNET, 1_000_000, 1_000_000) == pytest.approx(12.0)
    assert request_cost("some-other-model", 1, 1) is None
    # ~20k in / 1.5k out per question: Sonnet costs 20x Haiku
    ratio = request_cost(SONNET, 20_000, 1_500) / request_cost(HAIKU, 20_000, 1_500)
    assert ratio == pytest.approx(20.0)


def test_incident_cutoff_hides_current_tickets(db):
    full = Toolkit(db, doc_index="agent-docs")
    cut = Toolkit(db, doc_index="agent-docs",
                  incident_cutoff=datetime(2026, 10, 1, tzinfo=UTC))
    args = {"device_id": "PUMP-03"}
    assert "Cooling fan failure" in full.call("get_incident_history", args).content
    hidden = cut.call("get_incident_history", args).content
    assert "Cooling fan failure" not in hidden and "Cooling fan intake blocked" in hidden


def test_oversized_metric_requests_are_refused(toolkit):
    out = toolkit.call("query_metrics", {"device_id": "PUMP-03", "metric": "current_a",
                                         "start": "2026-10-01T00:00:00Z",
                                         "end": "2026-10-12T00:00:00Z", "bucket": "5 minutes"})
    assert not out.ok and "larger bucket" in out.content


def test_large_results_are_truncated(db):
    tk = Toolkit(db, doc_index="agent-docs", max_result_chars=500)
    out = tk.call("search_docs", {"query": "pump temperature troubleshooting", "k": 10})
    assert out.ok and out.truncated and "[truncated" in out.content and len(out.content) < 600
