"""The six tools, defined once and shared by the Claude agent, the MCP server and the API.

Each tool has a name, a description written for an LLM, a Pydantic input model (which
becomes the JSON schema the model sees, and is validated before anything runs), and a
function. `Toolkit.call` is the single entry point: it validates, runs, serialises and
size-limits the result, and turns every failure into a short error message the model can
act on instead of an exception.
"""

from __future__ import annotations

import json
import logging
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

import psycopg
from pydantic import BaseModel, ValidationError

from .db import Database
from .models import (
    DeviceEventsInput,
    DeviceModel,
    DocType,
    FindAnomaliesInput,
    IncidentHistoryInput,
    QueryMetricsInput,
)
from .tools import TelemetryTools
from .tools.doc_search import DocSearchTool

log = logging.getLogger(__name__)

MAX_RESULT_CHARS = 12_000   # ~3k tokens; keeps one tool result from flooding the context
MAX_METRIC_POINTS = 200     # ask for a coarser bucket instead of returning more


class ListDevicesInput(BaseModel):
    """No parameters."""


class SearchDocsArgs(BaseModel):
    """What the LLM may set. Index and search mode are fixed by the toolkit."""

    query: str
    device_model: DeviceModel | None = None
    doc_type: DocType | None = None
    k: int = 5

    model_config = {"json_schema_extra": {"additionalProperties": False}}


@dataclass(frozen=True)
class ToolSpec:
    name: str
    description: str
    input_model: type[BaseModel]
    run: Callable[[BaseModel], Any]


@dataclass
class ToolOutcome:
    name: str
    ok: bool
    content: str            # what the model sees (JSON on success, a message on error)
    ms: float = 0.0
    truncated: bool = False


@dataclass
class Toolkit:
    TOOL_NAMES = ("list_devices", "query_metrics", "find_anomalies", "get_device_events",
                  "get_incident_history", "search_docs")

    db: Database = field(default_factory=Database)
    doc_index: str = "docs"
    search_mode: str = "hybrid"
    # Investigation mode: hide incidents opened at or after this time, so the agent has to
    # diagnose current faults from data and documents instead of reading the finished ticket.
    incident_cutoff: datetime | None = None
    max_result_chars: int = MAX_RESULT_CHARS

    def __post_init__(self) -> None:
        self.sql = TelemetryTools(self.db)
        self.docs = DocSearchTool(self.db)
        self.specs: dict[str, ToolSpec] = {s.name: s for s in self._build_specs()}

    # ---------------------------------------------------------------- specs
    def _build_specs(self) -> list[ToolSpec]:
        return [
            ToolSpec(
                "list_devices",
                "List all 20 monitored devices with their model, equipment kind, site and "
                "install date. Use it to resolve a device name or to see which model a "
                "device is before searching its manual.",
                ListDevicesInput, lambda _p: self.sql.list_devices()),
            ToolSpec(
                "query_metrics",
                "Time-bucketed min/avg/max of one metric for one device, plus the overall "
                "peak and when it happened. Metrics: temperature_c (°C), pressure_bar (bar), "
                "vibration_mm_s (mm/s RMS), current_a (A). Times are ISO 8601 with a "
                "timezone, e.g. 2026-10-27T00:00:00Z; the range is [start, end), at most 31 "
                f"days. Choose the bucket so the result has at most {MAX_METRIC_POINTS} points "
                "(1 day at '15 minutes' = 96 points; 7 days at '1 hour' = 168). Missing "
                "buckets mean no data was received.",
                QueryMetricsInput, self._query_metrics),
            ToolSpec(
                "find_anomalies",
                "Detect unusual behaviour in a time range: each 5-minute average is compared "
                "with the same time of day over the previous week. Returns episodes "
                "(device, metric, start, end, high/low, peak 5-minute value, expected "
                "baseline, z-score), strongest first. Leave device_id and metric empty to "
                "scan the whole fleet. Peak values are 5-minute averages; use query_metrics "
                "for the exact maximum.",
                FindAnomaliesInput, lambda p: self.sql.find_anomalies(p)),
            ToolSpec(
                "get_device_events",
                "Alarm and status events (error codes) for one device in a time range. "
                "Codes: E201 high temperature, E310 low pressure, E402 vibration, E515 "
                "overcurrent, E900 communication loss, E901 communication restored; E105, "
                "E110, E120 are routine info. min_severity defaults to 'warning'.",
                DeviceEventsInput, lambda p: self.sql.get_device_events(p)),
            ToolSpec(
                "get_incident_history",
                "Past maintenance incidents for one device, newest first, with summary and "
                "root cause. Use it to check whether a fault has happened before.",
                IncidentHistoryInput, self._incident_history),
            ToolSpec(
                "search_docs",
                "Search the maintenance library: equipment manuals (normal ranges, alarm "
                "limits, troubleshooting by symptom), runbooks for each error code, repair "
                "procedures, past incident reports, gateway notes and spare parts. Describe "
                "the symptom in plain words. Set device_model to focus on one model's "
                "documents (general runbooks are still included).",
                SearchDocsArgs, self._search_docs),
        ]

    # ------------------------------------------------------------ wrappers
    def _query_metrics(self, p: QueryMetricsInput) -> Any:
        result = self.sql.query_metrics(p)
        if len(result.points) > MAX_METRIC_POINTS:
            raise ValueError(
                f"{len(result.points)} points is too many; use a larger bucket or a shorter "
                f"range (limit {MAX_METRIC_POINTS})")
        return result

    def _incident_history(self, p: IncidentHistoryInput) -> Any:
        incidents = self.sql.get_incident_history(p)
        if self.incident_cutoff is not None:
            incidents = [i for i in incidents if i.opened_at < self.incident_cutoff]
        return incidents

    def _search_docs(self, p: SearchDocsArgs) -> Any:
        return self.docs.search_docs({**p.model_dump(), "index_name": self.doc_index,
                                      "mode": self.search_mode})

    # ------------------------------------------------------------- schemas
    def names(self) -> list[str]:
        return list(self.specs)

    def input_schema(self, name: str) -> dict[str, Any]:
        schema = self.specs[name].input_model.model_json_schema()
        schema.pop("title", None)
        schema.pop("description", None)
        schema.setdefault("properties", {})
        return schema

    def anthropic_tools(self) -> list[dict[str, Any]]:
        """Tool definitions in the shape the Claude Messages API expects."""
        return [{"name": s.name, "description": s.description,
                 "input_schema": self.input_schema(s.name)} for s in self.specs.values()]

    # ---------------------------------------------------------------- call
    def call(self, name: str, arguments: dict[str, Any] | None) -> ToolOutcome:
        t0 = time.perf_counter()
        spec = self.specs.get(name)
        if spec is None:  # allowlist: only the six read-only tools exist
            return ToolOutcome(name, False, f"Unknown tool {name!r}. Available tools: "
                               f"{', '.join(self.specs)}.")
        try:
            params = spec.input_model.model_validate(arguments or {})
            if name == "search_docs":  # SearchDocsArgs is loose; validate the real model
                from .models import SearchDocsInput
                SearchDocsInput.model_validate({**params.model_dump(),
                                                "index_name": self.doc_index})
            data = spec.run(params)
            content, truncated = self._serialise(data)
            return ToolOutcome(name, True, content, _ms(t0), truncated)
        except ValidationError as exc:
            problems = "; ".join(
                f"{'.'.join(str(x) for x in e['loc']) or 'input'}: {e['msg']}"
                for e in exc.errors()[:5])
            return ToolOutcome(name, False, f"Invalid input: {problems}", _ms(t0))
        except (ValueError, LookupError) as exc:
            return ToolOutcome(name, False, str(exc), _ms(t0))
        except psycopg.errors.QueryCanceled:
            return ToolOutcome(name, False, "The query took too long; narrow the time range "
                               "or filter by device.", _ms(t0))
        except psycopg.Error as exc:
            log.exception("database error in tool %s", name)
            return ToolOutcome(name, False, f"Database error ({type(exc).__name__}).", _ms(t0))

    def _serialise(self, data: Any) -> tuple[str, bool]:
        text = json.dumps(_jsonable(data), separators=(",", ":"), ensure_ascii=False)
        if len(text) <= self.max_result_chars:
            return text, False
        return (text[: self.max_result_chars]
                + f'... [truncated: result was {len(text)} characters; narrow the request]',
                True)


def _jsonable(data: Any) -> Any:
    if isinstance(data, BaseModel):
        return _round(data.model_dump(mode="json"))
    if isinstance(data, list):
        return [_jsonable(x) for x in data]
    return _round(data)


def _round(x: Any) -> Any:
    if isinstance(x, float):
        return round(x, 2)
    if isinstance(x, dict):
        return {k: _round(v) for k, v in x.items()}
    if isinstance(x, list):
        return [_round(v) for v in x]
    return x


def _ms(t0: float) -> float:
    return round((time.perf_counter() - t0) * 1000, 1)
