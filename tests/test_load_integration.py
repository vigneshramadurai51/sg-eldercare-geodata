"""Database tests. They need PostGIS and only run when TEST_DATABASE_URL is set.

They empty the eldercare tables, so point TEST_DATABASE_URL at a throwaway database.
GitHub Actions sets it automatically (see .github/workflows/ci.yml).
"""

import os
from pathlib import Path

import psycopg
import pytest

from eldercare.ingest import IngestError, run
from eldercare.load import apply_schema

FIXTURE = Path(__file__).parent / "fixtures" / "eldercare_sample.geojson"
TEST_DATABASE_URL = os.environ.get("TEST_DATABASE_URL")

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(not TEST_DATABASE_URL, reason="TEST_DATABASE_URL is not set"),
]


@pytest.fixture
def conn():
    with psycopg.connect(TEST_DATABASE_URL) as connection:
        apply_schema(connection)
        connection.execute(
            "TRUNCATE staging.eldercare_facility, eldercare_facility, ingest_run "
            "RESTART IDENTITY CASCADE"
        )
        connection.commit()
        yield connection


def count(conn, table):
    return conn.execute(f"SELECT count(*) FROM {table}").fetchone()[0]


def test_good_run_loads_rows_and_is_logged(conn):
    run_id = run(conn, FIXTURE, "fixture", max_reject_ratio=0.8)

    assert count(conn, "eldercare_facility") == 3
    status, read, loaded, rejected = conn.execute(
        "SELECT status, rows_read, rows_loaded, rows_rejected FROM ingest_run WHERE run_id = %s",
        (run_id,),
    ).fetchone()
    assert (status, read, loaded, rejected) == ("succeeded", 7, 3, 4)


def test_points_are_stored_as_wgs84(conn):
    run(conn, FIXTURE, "fixture", max_reject_ratio=0.8)
    srids = conn.execute("SELECT DISTINCT ST_SRID(geom) FROM eldercare_facility").fetchall()
    assert srids == [(4326,)]


def test_running_the_same_file_twice_does_not_duplicate_rows(conn):
    first = run(conn, FIXTURE, "fixture", max_reject_ratio=0.8)
    second = run(conn, FIXTURE, "fixture", max_reject_ratio=0.8)

    assert count(conn, "eldercare_facility") == 3
    first_seen, last_seen = conn.execute(
        "SELECT min(first_seen_run), max(last_seen_run) FROM eldercare_facility"
    ).fetchone()
    assert (first_seen, last_seen) == (first, second)


def test_too_many_rejects_fails_the_run_and_loads_nothing(conn):
    with pytest.raises(IngestError):
        run(conn, FIXTURE, "fixture", max_reject_ratio=0.2)

    assert count(conn, "eldercare_facility") == 0
    status, message = conn.execute("SELECT status, error_message FROM ingest_run").fetchone()
    assert status == "failed"
    assert "rejected" in message
