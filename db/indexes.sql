-- Indexes matching the tools' access patterns.
-- Every readings query filters on device + metric + a time range, so a composite
-- B-tree in that column order lets Postgres jump straight to the slice it needs.
CREATE INDEX IF NOT EXISTS readings_device_metric_ts ON readings (device_id, metric, ts);
-- find_anomalies over the whole fleet scans a time window across all devices.
CREATE INDEX IF NOT EXISTS readings_ts_brin ON readings USING brin (ts);
CREATE INDEX IF NOT EXISTS device_events_device_ts ON device_events (device_id, ts);
CREATE INDEX IF NOT EXISTS incidents_device_opened ON incidents (device_id, opened_at DESC);
