-- TimescaleDB Continuous Aggregates for Bioprocess Analytics Engine
--
-- Creates materialised views that pre-compute hourly averages on the
-- process_data hypertable.  These aggregates dramatically speed up
-- queries that need averaged data over longer time windows (e.g. batch
-- comparison, golden-batch scoring, SPC chart generation).
--
-- Prerequisites:
--   1. TimescaleDB extension is enabled.
--   2. process_data has been converted to a hypertable:
--        SELECT create_hypertable('process_data', 'time');
--
-- Usage:
--   psql -d bioprosense_db -f continuous_aggregates.sql

-- -----------------------------------------------------------------------
-- 1. Hourly averages per batch and parameter
-- -----------------------------------------------------------------------
CREATE MATERIALIZED VIEW IF NOT EXISTS process_data_hourly
WITH (timescaledb.continuous) AS
SELECT
    time_bucket('1 hour', "time") AS bucket,
    batch_id,
    parameter_name,
    AVG(parameter_value)   AS avg_value,
    MIN(parameter_value)   AS min_value,
    MAX(parameter_value)   AS max_value,
    COUNT(*)               AS sample_count
FROM process_data
GROUP BY bucket, batch_id, parameter_name
WITH NO DATA;

-- Refresh policy: materialise the last 2 hours every 30 minutes.
SELECT add_continuous_aggregate_policy('process_data_hourly',
    start_offset  => INTERVAL '2 hours',
    end_offset    => INTERVAL '30 minutes',
    schedule_interval => INTERVAL '30 minutes',
    if_not_exists => true
);

-- -----------------------------------------------------------------------
-- 2. Daily averages (useful for long-running trend analysis)
-- -----------------------------------------------------------------------
CREATE MATERIALIZED VIEW IF NOT EXISTS process_data_daily
WITH (timescaledb.continuous) AS
SELECT
    time_bucket('1 day', "time") AS bucket,
    batch_id,
    parameter_name,
    AVG(parameter_value)   AS avg_value,
    MIN(parameter_value)   AS min_value,
    MAX(parameter_value)   AS max_value,
    COUNT(*)               AS sample_count
FROM process_data
GROUP BY bucket, batch_id, parameter_name
WITH NO DATA;

SELECT add_continuous_aggregate_policy('process_data_daily',
    start_offset  => INTERVAL '2 days',
    end_offset    => INTERVAL '1 hour',
    schedule_interval => INTERVAL '1 hour',
    if_not_exists => true
);
