-- 5-minute rollup of raw readings. Fleet-wide anomaly scans read this instead of
-- the raw minute table (5x fewer rows, pre-aggregated).
-- In production this would be refreshed incrementally as new data arrives;
-- here the loader rebuilds it after each load.
DROP TABLE IF EXISTS readings_5min;

CREATE TABLE readings_5min AS
SELECT device_id, metric,
       date_bin('5 minutes', ts, TIMESTAMPTZ '2000-01-01 00:00:00+00') AS bucket,
       avg(value) AS v_avg, min(value) AS v_min, max(value) AS v_max, count(*) AS n
FROM readings
GROUP BY 1, 2, 3;

ALTER TABLE readings_5min ADD PRIMARY KEY (device_id, metric, bucket);
CREATE INDEX readings_5min_bucket ON readings_5min (bucket);
