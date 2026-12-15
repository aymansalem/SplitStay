from dataclasses import dataclass
from datetime import date


@dataclass(frozen=True)
class Room:
    room_type: str
    max_guests: int
    free_units: dict[date, int]
    nightly_rate_usd: int = 0

    def is_free(self, night: date, guests: int) -> bool:
        return guests <= self.max_guests and self.free_units.get(night, 0) > 0
