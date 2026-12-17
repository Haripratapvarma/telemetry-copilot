"""The MCP server, exercised through a real MCP client connected in-process."""

import asyncio
import json

import pytest
from mcp import Client

from telemetry_copilot.mcp_server import build_server
from telemetry_copilot.rag.index import build_index
from telemetry_copilot.toolkit import Toolkit

pytestmark = pytest.mark.db

EXPECTED_TOOLS = {"list_devices", "query_metrics", "find_anomalies", "get_device_events",
                  "get_incident_history", "search_docs"}


@pytest.fixture(scope="module")
def server(db):
    build_index(db, "mcp-docs", embedder="hashing", verbose=False)
    return build_server(Toolkit(db, doc_index="mcp-docs"))


def run(server, fn):
    async def go():
        async with Client(server) as client:
            return await fn(client)
    return asyncio.run(go())


def test_lists_six_read_only_tools(server):
    tools = run(server, lambda c: c.list_tools()).tools
    assert {t.name for t in tools} == EXPECTED_TOOLS
    for t in tools:
        assert t.annotations.read_only_hint is True and t.annotations.destructive_hint is False
        assert t.description


def test_tool_schemas_mark_required_arguments(server):
    tools = {t.name: t for t in run(server, lambda c: c.list_tools()).tools}
    assert tools["query_metrics"].input_schema["required"] == ["device_id", "metric", "start", "end"]
    metric = tools["query_metrics"].input_schema["properties"]["metric"]
    assert set(metric["enum"]) == {"temperature_c", "pressure_bar", "vibration_mm_s", "current_a"}


def test_query_metrics_returns_data(server):
    r = run(server, lambda c: c.call_tool("query_metrics", {
        "device_id": "PUMP-03", "metric": "temperature_c",
        "start": "2026-10-11T00:00:00Z", "end": "2026-10-12T00:00:00Z"}))
    assert not r.is_error
    data = json.loads(r.content[0].text)
    assert data["overall_max"] > 75 and len(data["points"]) == 24


@pytest.mark.parametrize("args", [
    {"device_id": "PUMP-03", "metric": "temperature_c",
     "start": "2026-10-11T00:00:00", "end": "2026-10-12T00:00:00Z"},     # no timezone
    {"device_id": "PUMP-03'; DROP TABLE readings; --", "metric": "temperature_c",
     "start": "2026-10-11T00:00:00Z", "end": "2026-10-12T00:00:00Z"},
])
def test_bad_input_is_a_tool_error_not_a_crash(server, args):
    r = run(server, lambda c: c.call_tool("query_metrics", args))
    assert r.is_error and "Invalid input" in r.content[0].text


def test_search_docs_and_list_devices(server):
    hits = json.loads(run(server, lambda c: c.call_tool(
        "search_docs", {"query": "mechanical seal leak", "device_model": "CP-200"})).content[0].text)
    assert hits and hits[0]["doc_id"] in {"MAN-CP200", "PROC-SEAL", "INC-1003", "RB-E310"}
    devices = json.loads(run(server, lambda c: c.call_tool("list_devices", {})).content[0].text)
    assert {d["device_id"] for d in devices} == {"COMP-02", "CONV-02", "PUMP-01", "PUMP-03"}


def test_documents_are_resources(server):
    async def go(c):
        index = await c.read_resource("telemetry://docs")
        doc = await c.read_resource("telemetry://docs/RB-E201")
        templates = await c.list_resource_templates()
        return index, doc, templates
    index, doc, templates = run(server, go)
    assert len(json.loads(index.contents[0].text)) == 25
    assert doc.contents[0].text.startswith("# Runbook E201")
    assert [t.uri_template for t in templates.resource_templates] == ["telemetry://docs/{doc_id}"]


def test_investigate_prompt(server):
    p = run(server, lambda c: c.get_prompt("investigate", {"device_id": "PUMP-03"}))
    assert "PUMP-03" in p.messages[0].content.text
