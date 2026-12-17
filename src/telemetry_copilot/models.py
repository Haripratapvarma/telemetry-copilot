"""Pydantic models for tool inputs and outputs.

Inputs are validated before any SQL runs. That is the first guardrail: the LLM can
only ask for known metrics, well-formed device IDs, timezone-aware time ranges of
bounded length, and allowlisted bucket sizes.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Literal, get_args

from pydantic import AwareDatetime, BaseModel, Field, model_validator

Metric = Literal["temperature_c", "pressure_bar", "vibration_mm_s", "current_a"]
METRICS_LIST: list[str] = list(get_args(Metric))
Bucket = Literal["5 minutes", "15 minutes", "1 hour", "6 hours", "1 day"]
Severity = Literal["info", "warning", "critical"]

DEVICE_ID_PATTERN = r"^[A-Z]{3,5}-\d{2}$"
MAX_RANGE = timedelta(days=31)


class TimeRange(BaseModel):
    # AwareDatetime rejects naive datetimes: "2026-10-27 14:00" with no zone is ambiguous.
    start: AwareDatetime
    end: AwareDatetime

    @model_validator(mode="after")
    def _check(self) -> TimeRange:
        if self.end <= self.start:
            raise ValueError("end must be after start")
        if self.end - self.start > MAX_RANGE:
            raise ValueError(f"time range may not exceed {MAX_RANGE.days} days")
        return self


class QueryMetricsInput(TimeRange):
    device_id: str = Field(pattern=DEVICE_ID_PATTERN)
    metric: Metric
    bucket: Bucket = "1 hour"


class FindAnomaliesInput(TimeRange):
    device_id: str | None = Field(default=None, pattern=DEVICE_ID_PATTERN)
    metric: Metric | None = None
    # Default chosen by scripts/eval_anomalies.py (best F1 for the seasonal detector).
    z_threshold: float = Field(default=5.0, ge=2.0, le=20.0)
    min_duration_minutes: int = Field(default=10, ge=5, le=1440)
    limit: int = Field(default=20, ge=1, le=100)


class DeviceEventsInput(TimeRange):
    device_id: str = Field(pattern=DEVICE_ID_PATTERN)
    min_severity: Severity = "warning"
    limit: int = Field(default=50, ge=1, le=500)


class IncidentHistoryInput(BaseModel):
    device_id: str = Field(pattern=DEVICE_ID_PATTERN)
    limit: int = Field(default=10, ge=1, le=50)


DeviceModel = Literal["CP-200", "AC-500", "CH-300", "CM-100"]
DocType = Literal["manual", "runbook", "procedure", "incident_report", "reference", "review"]
SearchMode = Literal["hybrid", "vector", "keyword"]


class SearchDocsInput(BaseModel):
    query: str = Field(min_length=3, max_length=500)
    # Filters keep documents for this model plus general documents (no model).
    device_model: DeviceModel | None = None
    doc_type: DocType | None = None
    k: int = Field(default=5, ge=1, le=10)
    mode: SearchMode = "hybrid"
    index_name: str = Field(default="docs", pattern=r"^[a-z0-9_-]{1,40}$")


# ----------------------------------------------------------------- outputs
class DocHit(BaseModel):
    chunk_id: str
    doc_id: str
    title: str
    section: str
    doc_type: str
    device_model: str | None
    device_id: str | None
    content: str
    score: float


class DeviceInfo(BaseModel):
    device_id: str
    model: str
    kind: str
    site: str
    installed_on: str


class MetricPoint(BaseModel):
    bucket_start: datetime
    min: float
    avg: float
    max: float
    samples: int


class MetricsResult(BaseModel):
    device_id: str
    metric: Metric
    bucket: Bucket
    points: list[MetricPoint]
    overall_min: float | None
    overall_max: float | None
    overall_avg: float | None
    peak_at: datetime | None


class AnomalyEpisode(BaseModel):
    device_id: str
    metric: Metric
    start: datetime
    end: datetime
    duration_minutes: int
    direction: Literal["high", "low"]
    peak_value: float
    baseline: float
    max_abs_z: float


class AnomaliesResult(BaseModel):
    z_threshold: float
    episodes: list[AnomalyEpisode]


class DeviceEvent(BaseModel):
    ts: datetime
    code: str
    severity: Severity
    message: str


class Incident(BaseModel):
    incident_id: str
    device_id: str
    opened_at: datetime
    closed_at: datetime | None
    summary: str
    root_cause: str | None
