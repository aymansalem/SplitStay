"""Test-mode email: messages are saved as .eml files and never sent."""

from email.message import EmailMessage
from pathlib import Path
from uuid import uuid4

from app.schemas.stays import BookingRequest

HOTEL_ADDRESS = "reservations@example.com"


class Outbox:
    def __init__(self, folder: Path) -> None:
        self._folder = folder

    def save(self, to: str, subject: str, body: str) -> None:
        message = EmailMessage()
        message["From"] = "splitstay@example.com"
        message["To"] = to
        message["Subject"] = f"[TEST] {subject}"
        message.set_content(body)
        self._folder.mkdir(parents=True, exist_ok=True)
        (self._folder / f"{uuid4().hex}.eml").write_bytes(bytes(message))


def get_outbox() -> Outbox:
    return Outbox(Path("outbox"))


def describe_stay(request: BookingRequest) -> str:
    lines = [
        f"{number}. {part.check_in:%d %b %Y} to {part.check_out:%d %b %Y} ({part.nights} nights): "
        f"{part.room_type}, {part.hotel}, USD {part.price_usd}"
        for number, part in enumerate(request.option.parts, start=1)
    ]
    return "\n".join([*lines, f"Total: USD {request.option.total_usd} for {request.guests} guest(s)"])
