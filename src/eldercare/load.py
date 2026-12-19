"""Database steps: create the schema, record each run, and load facilities (staging, then core)."""

from __future__ import annotations

from pathlib import Path

import psycopg

from eldercare.validate import Facility

# src/eldercare/load.py -> repository root is three levels up from this file.
SCHEMA_PATH = Path(__file__).resolve().parents[2] / "sql" / "001_schema.sql"


def apply_schema(conn: psycopg.Connection) -> None:
    conn.execute(SCHEMA_PATH.read_text(encoding="utf-8"))
    conn.commit()


def start_run(conn: psycopg.Connection, source_name: str, source_file: str | None) -> int:
    """Record that a run began. Committed straight away so a later failure can still be logged."""
    row = conn.execute(
        "INSERT INTO ingest_run (source_name, source_file) VALUES (%s, %s) RETURNING run_id",
        (source_name, source_file),
    ).fetchone()
    conn.commit()
    return row[0]


def finish_run(
    conn: psycopg.Connection,
    run_id: int,
    status: str,
    rows_read: int | None = None,
    rows_loaded: int | None = None,
    rows_rejected: int | None = None,
    error_message: str | None = None,
) -> None:
    conn.execute(
        """
        UPDATE ingest_run
           SET finished_at = now(), status = %s, rows_read = %s, rows_loaded = %s,
               rows_rejected = %s, error_message = %s
         WHERE run_id = %s
        """,
        (status, rows_read, rows_loaded, rows_rejected, error_message, run_id),
    )
    conn.commit()


def load_facilities(conn: psycopg.Connection, run_id: int, facilities: list[Facility]) -> int:
    """Load validated facilities into staging, then upsert them into the core table.

    Running it twice with the same file leaves the same rows in place. Facilities missing from a
    later file are not deleted; their last_seen_run simply stops advancing.
    """
    with conn.cursor() as cur:
        cur.execute("TRUNCATE staging.eldercare_facility")
        cur.executemany(
            """
            INSERT INTO staging.eldercare_facility (facility_key, name, address, geom)
            VALUES (%s, %s, %s, ST_SetSRID(ST_MakePoint(%s, %s), 4326))
            """,
            [(f.key, f.name, f.address, f.lon, f.lat) for f in facilities],
        )
        cur.execute(
            """
            INSERT INTO eldercare_facility
                   (facility_key, name, address, geom, first_seen_run, last_seen_run)
            SELECT facility_key, name, address, geom, %s, %s
              FROM staging.eldercare_facility
            ON CONFLICT (facility_key) DO UPDATE
               SET name = EXCLUDED.name,
                   address = EXCLUDED.address,
                   geom = EXCLUDED.geom,
                   last_seen_run = EXCLUDED.last_seen_run,
                   updated_at = now()
            """,
            (run_id, run_id),
        )
        loaded = cur.rowcount
    conn.commit()
    return loaded
