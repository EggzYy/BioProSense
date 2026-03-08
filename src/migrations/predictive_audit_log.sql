-- Predictive Audit Log for GMP Compliance (21 CFR Part 11)
--
-- Append-only table for recording all prediction events, model promotions,
-- and related actions from the Predictive Models module (M1.3).
-- Separate from the generic audit_log table to capture ML-specific fields
-- (model_name, model_version, prediction_result, raw_input_features).
--
-- Prerequisites:
--   1. PostgreSQL 15+ with JSONB support.
--
-- Usage:
--   psql -d bioprosense_db -f predictive_audit_log.sql

-- -----------------------------------------------------------------------
-- 1. Create the predictive_audit_log table
-- -----------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS predictive_audit_log (
    id              BIGSERIAL       PRIMARY KEY,
    user_id         VARCHAR(100)    NOT NULL,
    batch_id        VARCHAR(50)     NOT NULL,
    model_name      VARCHAR(100)    NOT NULL,
    model_version   VARCHAR(30)     NOT NULL,
    prediction_result   JSONB       NOT NULL,
    raw_input_features  JSONB       NOT NULL,
    timestamp       TIMESTAMPTZ     NOT NULL DEFAULT NOW(),
    ip_address      VARCHAR(45),
    event_type      VARCHAR(50)     NOT NULL,
    reason          TEXT
);

-- -----------------------------------------------------------------------
-- 2. Indexes for common query patterns
-- -----------------------------------------------------------------------
CREATE INDEX IF NOT EXISTS ix_pred_audit_batch_id
    ON predictive_audit_log (batch_id);

CREATE INDEX IF NOT EXISTS ix_pred_audit_model_name
    ON predictive_audit_log (model_name);

CREATE INDEX IF NOT EXISTS ix_pred_audit_timestamp
    ON predictive_audit_log (timestamp);

CREATE INDEX IF NOT EXISTS ix_pred_audit_event_type
    ON predictive_audit_log (event_type);

CREATE INDEX IF NOT EXISTS ix_pred_audit_user_id
    ON predictive_audit_log (user_id);

-- -----------------------------------------------------------------------
-- 3. Enforce append-only constraint (no UPDATE or DELETE)
-- -----------------------------------------------------------------------
CREATE OR REPLACE RULE predictive_audit_log_no_update AS
    ON UPDATE TO predictive_audit_log
    DO INSTEAD NOTHING;

CREATE OR REPLACE RULE predictive_audit_log_no_delete AS
    ON DELETE TO predictive_audit_log
    DO INSTEAD NOTHING;
