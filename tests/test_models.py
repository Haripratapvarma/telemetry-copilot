"""Input validation: the first guardrail, checked before any SQL runs."""

from datetime import UTC, datetime

import pytest
from pydantic import ValidationError

from telemetry_copilot.models import FindAnomaliesInput, QueryMetricsInput

S = datetime(2026, 10, 1, tzinfo=UTC)
E = datetime(2026, 10, 2, tzinfo=UTC)


def qm(**kw):
    base = dict(device_id="PUMP-01", metric="temperature_c", start=S, end=E)
    return QueryMetricsInput.model_validate({**base, **kw})


def test_valid_input_and_defaults():
    p = qm()
    assert p.bucket == "1 hour"
    assert FindAnomaliesInput(start=S, end=E).z_threshold == 5.0


def test_iso_strings_with_zone_are_accepted():
    p = qm(start="2026-10-01T00:00:00Z", end="2026-10-01T06:00:00-05:00")
    assert p.end.utcoffset().total_seconds() == -5 * 3600


@pytest.mark.parametrize("start", [datetime(2026, 10, 1), "2026-10-01T00:00:00"])
def test_naive_datetimes_are_rejected(start):
    with pytest.raises(ValidationError):
        qm(start=start)


def test_end_must_follow_start():
    with pytest.raises(ValidationError, match="end must be after start"):
        qm(start=E, end=S)


def test_range_is_capped_at_31_days():
    with pytest.raises(ValidationError, match="31 days"):
        qm(end=datetime(2026, 12, 1, tzinfo=UTC))


def test_unknown_metric_is_rejected():
    with pytest.raises(ValidationError):
        qm(metric="humidity")


def test_bucket_must_be_allowlisted():
    with pytest.raises(ValidationError):
        qm(bucket="1 second")


@pytest.mark.parametrize(
    "device_id",
    ["PUMP-01'; DROP TABLE readings;--", "pump-01", "PUMP-1", "", "PUMP-01 OR 1=1"],
)
def test_malformed_device_ids_never_reach_sql(device_id):
    with pytest.raises(ValidationError):
        qm(device_id=device_id)


@pytest.mark.parametrize("z", [1.0, 25.0])
def test_z_threshold_bounds(z):
    with pytest.raises(ValidationError):
        FindAnomaliesInput(start=S, end=E, z_threshold=z)
