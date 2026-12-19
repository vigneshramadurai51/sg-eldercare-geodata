"""Small read-only API over the loaded facilities.

Run locally:  uvicorn eldercare.api:app --reload
Then open http://127.0.0.1:8000/docs
"""

from __future__ import annotations

from collections.abc import Iterator

import psycopg
from fastapi import Depends, FastAPI, Query

from eldercare.config import database_url

app = FastAPI(title="Eldercare facilities API", version="0.1.0")


class FacilityRepository:
    """All SQL the API needs lives here, so tests can swap it for a fake."""

    def __init__(self, conn: psycopg.Connection) -> None:
        self._conn = conn

    def list_facilities(self, limit: int, offset: int) -> list[dict]:
        rows = self._conn.execute(
            """
            SELECT facility_key, name, address, ST_X(geom), ST_Y(geom)
              FROM eldercare_facility
             ORDER BY facility_key
             LIMIT %s OFFSET %s
            """,
            (limit, offset),
        ).fetchall()
        return [
            {"key": key, "name": name, "address": address, "lon": lon, "lat": lat}
            for key, name, address, lon, lat in rows
        ]


def get_repository() -> Iterator[FacilityRepository]:
    with psycopg.connect(database_url()) as conn:
        yield FacilityRepository(conn)


@app.get("/health")
def health() -> dict:
    return {"status": "ok"}


@app.get("/facilities")
def facilities(
    limit: int = Query(100, ge=1, le=1000),
    offset: int = Query(0, ge=0),
    repo: FacilityRepository = Depends(get_repository),
) -> dict:
    """Eldercare facilities as a GeoJSON FeatureCollection (WGS84)."""
    rows = repo.list_facilities(limit, offset)
    return {
        "type": "FeatureCollection",
        "features": [
            {
                "type": "Feature",
                "id": row["key"],
                "geometry": {"type": "Point", "coordinates": [row["lon"], row["lat"]]},
                "properties": {"name": row["name"], "address": row["address"]},
            }
            for row in rows
        ],
    }
