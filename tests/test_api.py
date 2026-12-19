import pytest
from fastapi.testclient import TestClient

from eldercare.api import app, get_repository


class FakeRepository:
    def __init__(self):
        self.calls = []

    def list_facilities(self, limit, offset):
        self.calls.append((limit, offset))
        return [
            {
                "key": "abc123",
                "name": "Centre One",
                "address": "1 Test Road",
                "lon": 103.8,
                "lat": 1.3,
            }
        ]


@pytest.fixture
def repo():
    fake = FakeRepository()
    app.dependency_overrides[get_repository] = lambda: fake
    yield fake
    app.dependency_overrides.clear()


@pytest.fixture
def client(repo):
    return TestClient(app)


def test_health(client):
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_facilities_returns_a_geojson_feature_collection(client, repo):
    response = client.get("/facilities")
    assert response.status_code == 200
    body = response.json()
    assert body["type"] == "FeatureCollection"
    assert body["features"] == [
        {
            "type": "Feature",
            "id": "abc123",
            "geometry": {"type": "Point", "coordinates": [103.8, 1.3]},
            "properties": {"name": "Centre One", "address": "1 Test Road"},
        }
    ]
    assert repo.calls == [(100, 0)]


def test_paging_parameters_are_passed_through(client, repo):
    client.get("/facilities?limit=5&offset=10")
    assert repo.calls == [(5, 10)]


@pytest.mark.parametrize("query", ["limit=0", "limit=1001", "offset=-1", "limit=abc"])
def test_bad_paging_parameters_are_rejected(client, query):
    assert client.get(f"/facilities?{query}").status_code == 422
