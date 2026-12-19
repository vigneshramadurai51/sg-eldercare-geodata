from pathlib import Path

import pytest

from eldercare.validate import (
    FileFormatError,
    load_geojson,
    make_key,
    parse_feature,
    parse_geojson,
)

FIXTURE = Path(__file__).parent / "fixtures" / "eldercare_sample.geojson"


def point(name="Test Centre", coords=(103.8, 1.3), **extra):
    return {
        "type": "Feature",
        "properties": {"NAME": name, **extra},
        "geometry": {"type": "Point", "coordinates": list(coords)},
    }


def test_valid_feature_is_parsed():
    facility = parse_feature(point("Centre One", (103.85, 1.30), ADDRESS="1 Test Road"))
    assert facility.name == "Centre One"
    assert facility.address == "1 Test Road"
    assert (facility.lon, facility.lat) == (103.85, 1.30)


def test_height_value_in_coordinates_is_ignored():
    facility = parse_feature(point(coords=(103.85, 1.30, 12.5)))
    assert (facility.lon, facility.lat) == (103.85, 1.30)


def test_name_and_address_can_come_from_html_description():
    feature = {
        "type": "Feature",
        "properties": {
            "Description": "<table><tr><th>NAME</th><td>Centre &amp; Co</td></tr>"
            "<tr><th>ADDRESSSTREETNAME</th><td>TEST AVENUE 2</td></tr></table>"
        },
        "geometry": {"type": "Point", "coordinates": [103.85, 1.30]},
    }
    facility = parse_feature(feature)
    assert facility.name == "Centre & Co"
    assert facility.address == "TEST AVENUE 2"


@pytest.mark.parametrize(
    ("feature", "reason"),
    [
        ("not an object", "not an object"),
        ({"geometry": None, "properties": {"NAME": "x"}}, "expected 'Point'"),
        (
            {
                "geometry": {"type": "Polygon", "coordinates": []},
                "properties": {"NAME": "x"},
            },
            "expected 'Point'",
        ),
        (point(coords=(103.8,)), "too short"),
        (point(coords=("103.8", "1.3")), "not finite numbers"),
        (point(coords=(float("nan"), 1.3)), "not finite numbers"),
        (point(coords=(1.35, 103.8)), "outside Singapore"),
        (point(name="   "), "missing name"),
    ],
)
def test_bad_features_are_rejected_with_a_reason(feature, reason):
    with pytest.raises(ValueError, match=reason):
        parse_feature(feature)


def test_key_ignores_case_and_surrounding_spaces():
    assert make_key("  Centre One ", 103.8, 1.3) == make_key("centre one", 103.8, 1.3)
    assert make_key("Centre One", 103.8, 1.3) != make_key("Centre One", 103.8, 1.31)


def test_sample_file_splits_into_good_and_rejected():
    result = load_geojson(FIXTURE)
    assert result.rows_read == 7
    assert [f.name for f in result.facilities] == [
        "SYNTHETIC CENTRE A",
        "SYNTHETIC CENTRE B",
        "Synthetic Centre C",
    ]
    reasons = dict(result.rejects)
    assert "missing name" in reasons[3]
    assert "outside Singapore" in reasons[4]
    assert "expected 'Point'" in reasons[5]
    assert "duplicate" in reasons[6]
    assert result.reject_ratio == pytest.approx(4 / 7)


@pytest.mark.parametrize("data", [[], {"type": "Feature"}, {"type": "FeatureCollection"}])
def test_file_that_is_not_a_feature_collection_is_an_error(data):
    with pytest.raises(FileFormatError):
        parse_geojson(data)


def test_unsupported_coordinate_system_is_an_error():
    data = {
        "type": "FeatureCollection",
        "crs": {"type": "name", "properties": {"name": "urn:ogc:def:crs:EPSG::3414"}},
        "features": [],
    }
    with pytest.raises(FileFormatError, match="coordinate system"):
        parse_geojson(data)


def test_wgs84_crs_declaration_is_accepted():
    data = {
        "type": "FeatureCollection",
        "crs": {"type": "name", "properties": {"name": "urn:ogc:def:crs:OGC:1.3:CRS84"}},
        "features": [point()],
    }
    assert len(parse_geojson(data).facilities) == 1


def test_file_with_invalid_json_is_an_error(tmp_path):
    bad = tmp_path / "bad.geojson"
    bad.write_text("{not json", encoding="utf-8")
    with pytest.raises(FileFormatError, match="not valid JSON"):
        load_geojson(bad)


def data_gov_feature(name, street, block="", counter="kml_1"):
    """A feature shaped like the real data.gov.sg file, with invented values."""
    description = (
        "<center><table><tr><th colspan='2' align='center'><em>Attributes</em></th></tr>"
        f'<tr bgcolor="#E3E3F3"> <th>ADDRESSBLOCKHOUSENUMBER</th> <td>{block}</td> </tr>'
        '<tr bgcolor=""> <th>ADDRESSPOSTALCODE</th> <td>000000</td> </tr>'
        f'<tr bgcolor="#E3E3F3"> <th>ADDRESSSTREETNAME</th> <td>{street}</td> </tr>'
        f'<tr bgcolor=""> <th>NAME</th> <td>{name}</td> </tr></table></center>'
    )
    return {
        "type": "Feature",
        "properties": {"Name": counter, "Description": description},
        "geometry": {"type": "Point", "coordinates": [103.8, 1.3, 0.0]},
    }


def test_real_file_shape_uses_the_name_in_the_table_not_the_kml_counter():
    facility = parse_feature(data_gov_feature("Synthetic Senior Activity Centre", "1 Test Road"))
    assert facility.name == "Synthetic Senior Activity Centre"
    assert facility.address == "1 Test Road"


def test_block_number_and_street_are_joined_when_both_exist():
    facility = parse_feature(data_gov_feature("Centre", "Test Avenue 2 #01-01", block="Blk 12"))
    assert facility.address == "Blk 12 Test Avenue 2 #01-01"


def test_the_kml_counter_alone_is_not_accepted_as_a_name():
    feature = data_gov_feature("", "1 Test Road")  # empty NAME cell, only "kml_1" is left
    with pytest.raises(ValueError, match="missing name"):
        parse_feature(feature)
