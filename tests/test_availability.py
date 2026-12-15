from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.main import app

URL = "/api/v1/availability/search"
REQUEST: dict[str, Any] = {
    "check_in": "2027-01-10",
    "check_out": "2027-01-15",
    "guests": 2,
    "hotels": [101, 102],
    "allow_split_stay": True,
}


@pytest.fixture
def client() -> Iterator[TestClient]:
    with TestClient(app) as test_client:
        yield test_client


def test_split_stay_matches_expected_response(client: TestClient) -> None:
    response = client.post(URL, json=REQUEST)

    assert response.status_code == 200
    assert response.json() == {
        "status": "success",
        "results": [
            {"hotel": "Hotel A", "available_nights": 2},
            {"hotel": "Hotel B", "available_nights": 3},
        ],
    }


def test_partial_hotels_are_hidden_without_split_stay(client: TestClient) -> None:
    response = client.post(URL, json=REQUEST | {"allow_split_stay": False})

    assert response.json()["results"] == []


def test_full_stay_is_returned_without_split_stay(client: TestClient) -> None:
    body = REQUEST | {"check_in": "2027-01-12", "allow_split_stay": False}

    response = client.post(URL, json=body)

    assert response.json()["results"] == [{"hotel": "Hotel B", "available_nights": 3}]


def test_too_many_guests_finds_nothing(client: TestClient) -> None:
    assert client.post(URL, json=REQUEST | {"guests": 3}).json()["results"] == []


@pytest.mark.parametrize(
    "change",
    [{"check_out": "2027-01-10"}, {"check_out": "2027-06-01"}, {"guests": 0}, {"hotels": []}],
)
def test_invalid_requests_are_rejected(client: TestClient, change: dict[str, Any]) -> None:
    assert client.post(URL, json=REQUEST | change).status_code == 422


def test_unknown_hotel(client: TestClient) -> None:
    assert client.post(URL, json=REQUEST | {"hotels": [999]}).status_code == 404
