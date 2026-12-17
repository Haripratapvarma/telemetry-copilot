"""REST API with FastAPI's TestClient; /ask uses the scripted fake model."""

import pytest
from fake_llm import ScriptedLLM
from fastapi.testclient import TestClient

from telemetry_copilot import api
from telemetry_copilot.agent import Agent, AgentConfig
from telemetry_copilot.rag.index import build_index
from telemetry_copilot.toolkit import Toolkit

pytestmark = pytest.mark.db


@pytest.fixture(scope="module")
def client(db):
    build_index(db, "api-docs", embedder="hashing", verbose=False)
    tk = Toolkit(db, doc_index="api-docs")
    api.app.dependency_overrides[api.get_toolkit] = lambda: tk

    def factory():
        def make(model):
            llm = ScriptedLLM([[("list_devices", {})], "There are 4 devices [data: list_devices]."])
            return Agent(tk, llm, AgentConfig(model=model))
        return make

    api.app.dependency_overrides[api.get_agent_factory] = factory
    yield TestClient(api.app)
    api.app.dependency_overrides.clear()


def test_health(client):
    assert client.get("/health").json() == {"status": "ok", "devices": 4}


def test_tools_listing(client):
    tools = client.get("/tools").json()
    assert len(tools) == 6 and all({"name", "description", "input_schema"} <= t.keys() for t in tools)


def test_run_tool(client):
    r = client.post("/tools/query_metrics", json={
        "device_id": "PUMP-03", "metric": "temperature_c",
        "start": "2026-10-11T00:00:00Z", "end": "2026-10-12T00:00:00Z"})
    assert r.status_code == 200 and r.json()["overall_max"] > 75


def test_run_tool_errors(client):
    assert client.post("/tools/drop_everything", json={}).status_code == 404
    r = client.post("/tools/query_metrics", json={"device_id": "PUMP-03"})
    assert r.status_code == 422 and "Invalid input" in r.json()["detail"]


def test_ask(client):
    r = client.post("/ask", json={"question": "How many devices are there?"})
    body = r.json()
    assert r.status_code == 200 and body["answer"].startswith("There are 4 devices")
    assert body["tool_calls"][0]["name"] == "list_devices" and body["data_citations"] == 1


def test_ask_rejects_unknown_models(client):
    r = client.post("/ask", json={"question": "hi there", "model": "gpt-5"})
    assert r.status_code == 422


def test_ask_without_api_key_is_a_clear_503(db, monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.setattr("telemetry_copilot.config._load_dotenv", lambda *a, **k: None)
    saved = dict(api.app.dependency_overrides)  # the module fixture installs a fake agent
    api.app.dependency_overrides.clear()
    api.app.dependency_overrides[api.get_toolkit] = lambda: Toolkit(db, doc_index="api-docs")
    try:
        r = TestClient(api.app).post("/ask", json={"question": "hello there"})
    finally:
        api.app.dependency_overrides.clear()
        api.app.dependency_overrides.update(saved)
    assert r.status_code == 503 and "ANTHROPIC_API_KEY" in r.json()["detail"]
