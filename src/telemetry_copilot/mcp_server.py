"""MCP server: the six Telemetry Copilot tools for any MCP client (Claude Desktop, Claude Code).

Run over stdio (what Claude Desktop and Claude Code launch):
    python -m telemetry_copilot.mcp_server
Or over HTTP:
    python -m telemetry_copilot.mcp_server --http      # http://localhost:8765/mcp

Every tool goes through the same Toolkit as the agent, so MCP clients get the same input
validation, read-only database access, size limits and error messages. All tools are
marked read-only in their MCP annotations.
"""

from __future__ import annotations

import argparse
from typing import Annotated, Any

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ResourceError, ToolError
from mcp.types import ToolAnnotations
from pydantic import Field

from .models import Bucket, DeviceModel, DocType, Metric, Severity
from .rag.corpus import load_corpus
from .toolkit import Toolkit

READ_ONLY = ToolAnnotations(readOnlyHint=True, destructiveHint=False, idempotentHint=True,
                            openWorldHint=False)

DeviceId = Annotated[str, Field(description="Device name, e.g. PUMP-03")]
Start = Annotated[str, Field(description="Range start, ISO 8601 with timezone, "
                                         "e.g. 2026-10-27T00:00:00Z")]
End = Annotated[str, Field(description="Range end (exclusive), ISO 8601 with timezone")]


def build_server(toolkit: Toolkit | None = None) -> MCPServer:
    tk = toolkit or Toolkit()
    server = MCPServer(
        "telemetry-copilot",
        instructions=(
            "Read-only access to industrial telemetry for 20 devices (October 2026, UTC), "
            "alarm events, incident history and a maintenance-document library. Use "
            "find_anomalies to locate unusual behaviour, query_metrics for exact values, "
            "and search_docs to explain causes from the manuals and runbooks."),
    )
    desc = {name: spec.description for name, spec in tk.specs.items()}

    def run(name: str, args: dict[str, Any]) -> str:
        outcome = tk.call(name, {k: v for k, v in args.items() if v is not None})
        if not outcome.ok:
            raise ToolError(outcome.content)
        return outcome.content

    @server.tool(description=desc["list_devices"], annotations=READ_ONLY)
    def list_devices() -> str:
        return run("list_devices", {})

    @server.tool(description=desc["query_metrics"], annotations=READ_ONLY)
    def query_metrics(device_id: DeviceId, metric: Metric, start: Start, end: End,
                      bucket: Bucket = "1 hour") -> str:
        return run("query_metrics", dict(device_id=device_id, metric=metric, start=start,
                                         end=end, bucket=bucket))

    @server.tool(description=desc["find_anomalies"], annotations=READ_ONLY)
    def find_anomalies(start: Start, end: End, device_id: DeviceId | None = None,
                       metric: Metric | None = None,
                       z_threshold: Annotated[float, Field(ge=2, le=20)] = 5.0,
                       limit: Annotated[int, Field(ge=1, le=100)] = 20) -> str:
        return run("find_anomalies", dict(start=start, end=end, device_id=device_id,
                                          metric=metric, z_threshold=z_threshold, limit=limit))

    @server.tool(description=desc["get_device_events"], annotations=READ_ONLY)
    def get_device_events(device_id: DeviceId, start: Start, end: End,
                          min_severity: Severity = "warning",
                          limit: Annotated[int, Field(ge=1, le=500)] = 50) -> str:
        return run("get_device_events", dict(device_id=device_id, start=start, end=end,
                                             min_severity=min_severity, limit=limit))

    @server.tool(description=desc["get_incident_history"], annotations=READ_ONLY)
    def get_incident_history(device_id: DeviceId,
                             limit: Annotated[int, Field(ge=1, le=50)] = 10) -> str:
        return run("get_incident_history", dict(device_id=device_id, limit=limit))

    @server.tool(description=desc["search_docs"], annotations=READ_ONLY)
    def search_docs(query: Annotated[str, Field(min_length=3, max_length=500)],
                    device_model: DeviceModel | None = None, doc_type: DocType | None = None,
                    k: Annotated[int, Field(ge=1, le=10)] = 5) -> str:
        return run("search_docs", dict(query=query, device_model=device_model,
                                       doc_type=doc_type, k=k))

    docs = {d.doc_id: d for d in load_corpus()}

    @server.resource("telemetry://docs/{doc_id}", mime_type="text/markdown",
                     description="Full text of one maintenance document, e.g. MAN-CP200")
    def document(doc_id: str) -> str:
        doc = docs.get(doc_id)
        if doc is None:
            raise ResourceError(f"No document {doc_id!r}. Known: {', '.join(sorted(docs))}")
        return doc.body

    @server.resource("telemetry://docs", mime_type="application/json",
                     description="Index of all maintenance documents")
    def document_index() -> list[dict[str, Any]]:
        return [{"doc_id": d.doc_id, "title": d.title, "doc_type": d.doc_type,
                 "device_model": d.device_model} for d in docs.values()]

    @server.prompt(description="Investigate one device's behaviour over a time window")
    def investigate(device_id: str, window: str = "October 2026") -> str:
        return (f"Investigate {device_id} over {window}. Find anomalies, check the exact "
                "readings and alarm events around them, look up the likely cause in the "
                "manual and runbooks, and say what to check next. Cite data and documents.")

    return server


def main() -> None:
    ap = argparse.ArgumentParser(description="Telemetry Copilot MCP server")
    ap.add_argument("--http", action="store_true", help="serve streamable HTTP, not stdio")
    ap.add_argument("--port", type=int, default=8765)
    args = ap.parse_args()
    server = build_server()
    if args.http:
        server.run("streamable-http", port=args.port)
    else:
        server.run("stdio")


if __name__ == "__main__":
    main()
