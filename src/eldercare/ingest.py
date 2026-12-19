"""Command line entry point: validate a GeoJSON file and load it into PostGIS.

Example:
    python -m eldercare.ingest --file data/eldercare-services.geojson --init-db
"""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

import psycopg

from eldercare.config import database_url
from eldercare.load import apply_schema, finish_run, load_facilities, start_run
from eldercare.validate import FileFormatError, load_geojson

log = logging.getLogger("eldercare.ingest")


class IngestError(RuntimeError):
    """The file was readable but failed the quality checks."""


def run(
    conn: psycopg.Connection,
    file: Path,
    source_name: str,
    max_reject_ratio: float,
) -> int:
    """Validate and load one file. Every run, good or bad, is logged in ingest_run."""
    run_id = start_run(conn, source_name, file.name)
    rows_read = rows_rejected = 0
    try:
        result = load_geojson(file)
        rows_read, rows_rejected = result.rows_read, len(result.rejects)
        for index, reason in result.rejects:
            log.warning("rejected feature %s: %s", index, reason)
        if not result.facilities:
            raise IngestError("no valid facilities in the file")
        if result.reject_ratio > max_reject_ratio:
            raise IngestError(
                f"{result.reject_ratio:.0%} of features were rejected "
                f"(limit {max_reject_ratio:.0%}); check the file or the field names"
            )
        loaded = load_facilities(conn, run_id, result.facilities)
    except Exception as error:
        conn.rollback()
        finish_run(conn, run_id, "failed", rows_read, None, rows_rejected, str(error))
        raise
    finish_run(conn, run_id, "succeeded", rows_read, loaded, rows_rejected)
    log.info("run %s: read %s, loaded %s, rejected %s", run_id, rows_read, loaded, rows_rejected)
    return run_id


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Load eldercare facilities into PostGIS.")
    parser.add_argument("--file", type=Path, required=True, help="GeoJSON file to load")
    parser.add_argument("--source-name", default="MOH Eldercare Services (data.gov.sg)")
    parser.add_argument(
        "--max-reject-ratio",
        type=float,
        default=0.2,
        help="fail the run if more than this share of features are rejected (default 0.2)",
    )
    parser.add_argument("--init-db", action="store_true", help="create tables first if missing")
    args = parser.parse_args(argv)

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    try:
        with psycopg.connect(database_url()) as conn:
            if args.init_db:
                apply_schema(conn)
            run(conn, args.file, args.source_name, args.max_reject_ratio)
    except (IngestError, FileFormatError, FileNotFoundError) as error:
        log.error("ingest failed: %s", error)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
