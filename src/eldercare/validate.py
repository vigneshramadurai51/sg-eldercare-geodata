"""Read an eldercare GeoJSON file and check every feature before it reaches the database.

Bad features are rejected with a reason instead of being silently fixed or loaded.
"""

from __future__ import annotations

import hashlib
import html
import json
import math
import re
from dataclasses import dataclass, field
from pathlib import Path

# Rough bounding box around Singapore in WGS84. It catches swapped lon/lat and stray points.
SG_LON_RANGE = (103.5, 104.2)
SG_LAT_RANGE = (1.1, 1.5)

# Best-guess property names. Open the real downloaded file and adjust these if they differ.
NAME_KEYS = ("NAME", "Name", "name", "SERVICE_NAME")
ADDRESS_KEYS = ("ADDRESS", "Address", "address", "ADDRESSSTREETNAME")


class FileFormatError(ValueError):
    """The whole file is unusable (not JSON, not a FeatureCollection, wrong coordinate system)."""


@dataclass(frozen=True)
class Facility:
    key: str
    name: str
    address: str | None
    lon: float
    lat: float


@dataclass
class ParseResult:
    facilities: list[Facility] = field(default_factory=list)
    rejects: list[tuple[int, str]] = field(default_factory=list)  # (feature index, reason)
    rows_read: int = 0

    @property
    def reject_ratio(self) -> float:
        return len(self.rejects) / self.rows_read if self.rows_read else 0.0


def make_key(name: str, lon: float, lat: float) -> str:
    """Stable ID so re-loading the same facility updates it instead of duplicating it."""
    raw = f"{name.strip().casefold()}|{lon:.6f}|{lat:.6f}"
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:16]


def _html_field(description: str, field_name: str) -> str | None:
    """Pull a value out of the HTML table some government GeoJSON files keep in 'Description'."""
    pattern = rf"<th[^>]*>\s*{re.escape(field_name)}\s*</th>\s*<td[^>]*>(.*?)</td>"
    match = re.search(pattern, description, flags=re.IGNORECASE | re.DOTALL)
    if not match:
        return None
    text = html.unescape(re.sub(r"<[^>]+>", "", match.group(1))).strip()
    return text or None


def _find_text(properties: dict, keys: tuple[str, ...]) -> str | None:
    for key in keys:
        value = properties.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    description = properties.get("Description") or properties.get("description")
    if isinstance(description, str):
        for key in keys:
            value = _html_field(description, key)
            if value:
                return value
    return None


def parse_feature(feature: object) -> Facility:
    """Turn one GeoJSON feature into a Facility, or raise ValueError with the reason."""
    if not isinstance(feature, dict):
        raise ValueError("feature is not an object")

    geometry = feature.get("geometry")
    if not isinstance(geometry, dict) or geometry.get("type") != "Point":
        found = geometry.get("type") if isinstance(geometry, dict) else None
        raise ValueError(f"geometry is {found!r}, expected 'Point'")

    coords = geometry.get("coordinates")
    if not isinstance(coords, (list, tuple)) or len(coords) < 2:
        raise ValueError("coordinates missing or too short")
    lon, lat = coords[0], coords[1]  # a third value (height) is ignored
    for value in (lon, lat):
        if (
            isinstance(value, bool)
            or not isinstance(value, (int, float))
            or not math.isfinite(value)
        ):
            raise ValueError("coordinates are not finite numbers")
    if not (
        SG_LON_RANGE[0] <= lon <= SG_LON_RANGE[1] and SG_LAT_RANGE[0] <= lat <= SG_LAT_RANGE[1]
    ):
        raise ValueError(f"point ({lon}, {lat}) is outside Singapore (swapped lon/lat?)")

    properties = feature.get("properties")
    if not isinstance(properties, dict):
        properties = {}
    name = _find_text(properties, NAME_KEYS)
    if not name:
        raise ValueError("missing name")
    address = _find_text(properties, ADDRESS_KEYS)

    return Facility(key=make_key(name, lon, lat), name=name, address=address, lon=lon, lat=lat)


def parse_geojson(data: object) -> ParseResult:
    """Validate a parsed GeoJSON document and split it into good facilities and rejects."""
    if not isinstance(data, dict) or data.get("type") != "FeatureCollection":
        raise FileFormatError("expected a GeoJSON FeatureCollection")
    features = data.get("features")
    if not isinstance(features, list):
        raise FileFormatError("FeatureCollection has no 'features' list")

    crs = data.get("crs")
    if crs:  # Older files may declare a CRS. GeoJSON should be WGS84 (EPSG:4326 / CRS84).
        crs_name = str(crs.get("properties", {}).get("name", "")) if isinstance(crs, dict) else ""
        if "4326" not in crs_name and "CRS84" not in crs_name.upper():
            raise FileFormatError(f"unsupported coordinate system {crs_name!r}; expected WGS84")

    result = ParseResult(rows_read=len(features))
    seen: set[str] = set()
    for index, feature in enumerate(features):
        try:
            facility = parse_feature(feature)
        except ValueError as error:
            result.rejects.append((index, str(error)))
            continue
        if facility.key in seen:
            result.rejects.append((index, "duplicate of an earlier feature"))
            continue
        seen.add(facility.key)
        result.facilities.append(facility)
    return result


def load_geojson(path: str | Path) -> ParseResult:
    """Read a GeoJSON file from disk and validate it."""
    try:
        with open(path, encoding="utf-8") as handle:
            data = json.load(handle)
    except json.JSONDecodeError as error:
        raise FileFormatError(f"file is not valid JSON: {error}") from error
    return parse_geojson(data)
