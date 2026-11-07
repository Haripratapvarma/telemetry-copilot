-- Telemetry Copilot schema (PostgreSQL 16 + pgvector).
-- All timestamps are timestamptz and stored in UTC.

CREATE EXTENSION IF NOT EXISTS vector;

DROP TABLE IF EXISTS readings, device_events, incidents, injected_anomalies, devices CASCADE;

CREATE TABLE devices (
    device_id    text PRIMARY KEY,
    model        text NOT NULL,
    kind         text NOT NULL,
    site         text NOT NULL,
    installed_on date NOT NULL
);

-- Raw sensor readings in long format: one row per device, metric, and minute.
-- Indexes are created separately in indexes.sql so the benchmark can measure
-- query latency with and without them.
CREATE TABLE readings (
    device_id text             NOT NULL REFERENCES devices (device_id),
    ts        timestamptz      NOT NULL,
    metric    text             NOT NULL,
    value     double precision NOT NULL
);

CREATE TABLE device_events (
    event_id  bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    device_id text        NOT NULL REFERENCES devices (device_id),
    ts        timestamptz NOT NULL,
    code      text        NOT NULL,
    severity  text        NOT NULL CHECK (severity IN ('info', 'warning', 'critical')),
    message   text        NOT NULL
);

CREATE TABLE incidents (
    incident_id text PRIMARY KEY,
    device_id   text        NOT NULL REFERENCES devices (device_id),
    opened_at   timestamptz NOT NULL,
    closed_at   timestamptz,
    summary     text        NOT NULL,
    root_cause  text,
    anomaly_id  text
);

-- Ground truth for evaluation only. The LLM-facing tools never read this table.
CREATE TABLE injected_anomalies (
    anomaly_id       text PRIMARY KEY,
    device_id        text        NOT NULL REFERENCES devices (device_id),
    kind             text        NOT NULL,
    start_ts         timestamptz NOT NULL,
    end_ts           timestamptz NOT NULL,
    magnitude        double precision NOT NULL,
    affected_metrics text[]      NOT NULL,
    root_cause       text        NOT NULL
);
