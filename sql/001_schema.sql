-- Schema for the eldercare pipeline. Safe to run more than once.
-- Docker applies this file the first time the database starts;
-- `python -m eldercare.ingest --init-db` can apply it again at any time.

CREATE EXTENSION IF NOT EXISTS postgis;
CREATE SCHEMA IF NOT EXISTS staging;

-- One row per pipeline run: what was loaded, when, and whether it worked.
CREATE TABLE IF NOT EXISTS ingest_run (
    run_id        bigserial PRIMARY KEY,
    source_name   text        NOT NULL,
    source_file   text,
    started_at    timestamptz NOT NULL DEFAULT now(),
    finished_at   timestamptz,
    status        text        NOT NULL DEFAULT 'running'
                  CHECK (status IN ('running', 'succeeded', 'failed')),
    rows_read     integer,
    rows_loaded   integer,
    rows_rejected integer,
    error_message text
);

-- Staging holds the latest file exactly as validated. It is emptied on every run.
CREATE TABLE IF NOT EXISTS staging.eldercare_facility (
    facility_key text PRIMARY KEY,
    name         text NOT NULL,
    address      text,
    geom         geometry(Point, 4326) NOT NULL
);

-- Core is the table the API reads. Rows are updated in place, never duplicated.
CREATE TABLE IF NOT EXISTS eldercare_facility (
    facility_key   text PRIMARY KEY,
    name           text NOT NULL,
    address        text,
    geom           geometry(Point, 4326) NOT NULL,
    first_seen_run bigint REFERENCES ingest_run (run_id),
    last_seen_run  bigint REFERENCES ingest_run (run_id),
    updated_at     timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS eldercare_facility_geom_gix
    ON eldercare_facility USING gist (geom);
