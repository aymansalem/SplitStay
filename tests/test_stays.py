from collections.abc import Iterator
from datetime import datetime
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.config.database import SAMPLE_HOTELS, InMemoryInventory, get_inventory
from app.main import app
from app.services.outbox import Outbox, get_outbox
from app.services.request_service import HOTEL_TIME, RequestBook, get_request_book, reply_deadline

NUR: dict[str, Any] = {"hotel_id": 201, "check_in": "2027-01-01", "check_out": "2027-01-12", "guests": 2}


@pytest.fixture
def client(tmp_path: Path) -> Iterator[TestClient]:
    inventory, book = InMemoryInventory(SAMPLE_HOTELS), RequestBook()
    app.dependency_overrides = {
        get_inventory: lambda: inventory,
        get_request_book: lambda: book,
        get_outbox: lambda: Outbox(tmp_path),
    }
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides = {}


def search(client: TestClient, **changes: Any) -> list[dict[str, Any]]:
    return client.post("/api/v1/stays/search", json=NUR | changes).json()


def send(client: TestClient, **changes: Any) -> Any:
    body = {
        "search": NUR,
        "parts": search(client)[0]["parts"],
        "guest_name": "Test Guest",
        "guest_email": "guest@example.com",
        "accepts_move": True,
    }
    return client.post("/api/v1/requests", json=body | changes)


def decide(client: TestClient, reference: str, decision: str = "accept") -> Any:
    return client.post(f"/api/v1/requests/{reference}/decision", json={"decision": decision})


def test_same_hotel_move_is_offered_first(client: TestClient) -> None:
    option = search(client)[0]

    assert option["kind"] == "same_hotel"
    assert [(p["room_type"], p["nights"]) for p in option["parts"]] == [("Pool Bungalow", 7), ("Garden Room", 4)]
    assert option["total_usd"] == 7 * 150 + 4 * 110


def test_nearby_hotel_is_used_when_hotel_has_no_split(client: TestClient) -> None:
    option = search(client, hotel_id=101, check_in="2027-01-10", check_out="2027-01-15")[0]

    assert option["kind"] == "nearby_hotel"
    assert [(p["hotel"], p["nights"]) for p in option["parts"]] == [("Hotel A", 2), ("Hotel B", 3)]


def test_full_stay_wins_over_split(client: TestClient) -> None:
    assert [o["kind"] for o in search(client, check_out="2027-01-05")] == ["full"]


def test_no_part_is_shorter_than_two_nights(client: TestClient) -> None:
    assert search(client, hotel_id=101, check_in="2027-01-11", check_out="2027-01-14") == []


def test_request_saves_two_test_emails(client: TestClient, tmp_path: Path) -> None:
    response = send(client)

    assert response.status_code == 201
    assert response.json()["status"] == "pending"
    assert len(list(tmp_path.glob("*.eml"))) == 2


def test_move_must_be_accepted(client: TestClient) -> None:
    assert send(client, accepts_move=False).status_code == 422


def test_altered_price_is_refused(client: TestClient) -> None:
    parts = search(client)[0]["parts"]
    parts[0]["price_usd"] = 1

    assert send(client, parts=parts).status_code == 409


def test_second_request_for_same_rooms_cannot_be_accepted(client: TestClient) -> None:
    first, second = send(client).json(), send(client).json()

    assert decide(client, first["reference"]).json()["status"] == "accepted"
    assert decide(client, second["reference"]).status_code == 409
    assert decide(client, first["reference"]).status_code == 409
    assert decide(client, second["reference"], "decline").json()["status"] == "declined"


@pytest.mark.parametrize(
    ("sent", "expected"),
    [("10:00", "15T12:00"), ("02:00", "15T08:00"), ("22:30", "16T07:30"), ("23:30", "16T08:00")],
)
def test_reply_deadline_counts_working_hours(sent: str, expected: str) -> None:
    sent_at = datetime.fromisoformat(f"2026-12-15T{sent}").replace(tzinfo=HOTEL_TIME)

    assert reply_deadline(sent_at).strftime("%dT%H:%M") == expected
