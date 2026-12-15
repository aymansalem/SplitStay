from dataclasses import dataclass

from app.models.room import Room


@dataclass(frozen=True)
class Hotel:
    id: int
    name: str
    rooms: tuple[Room, ...]
    nearby: tuple[int, ...] = ()
