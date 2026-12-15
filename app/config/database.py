"""In-memory sample inventory for SplitStay testing.

All hotels, availability and prices are invented.
No real hotel inventory or payments are connected.
"""

from copy import deepcopy
from datetime import date, timedelta

from app.models.hotel import Hotel
from app.models.room import Room


def _nights(first: date, count: int) -> dict[date, int]:
    return {
        first + timedelta(days=offset): 1
        for offset in range(count)
    }


SAMPLE_HOTELS: dict[int, Hotel] = {
    hotel.id: hotel
    for hotel in (
        Hotel(
            101,
            "Hotel A",
            (
                Room(
                    "Pool Bungalow",
                    2,
                    _nights(date(2027, 1, 10), 2),
                    120,
                ),
            ),
            (102,),
        ),
        Hotel(
            102,
            "Hotel B",
            (
                Room(
                    "Sea View Room",
                    2,
                    _nights(date(2027, 1, 12), 3),
                    140,
                ),
            ),
            (101,),
        ),
        Hotel(
            201,
            "Nur Beach (demo)",
            (
                Room(
                    "Pool Bungalow",
                    2,
                    _nights(date(2027, 1, 1), 7),
                    150,
                ),
                Room(
                    "Garden Room",
                    2,
                    _nights(date(2027, 1, 8), 4),
                    110,
                ),
            ),
            (202,),
        ),
        Hotel(
            202,
            "Mwezi (demo)",
            (
                Room(
                    "Moon Bungalow",
                    3,
                    _nights(date(2027, 1, 5), 20),
                    165,
                ),
            ),
            (201,),
        ),
        Hotel(
            203,
            "FUN Beach (demo)",
            (
                Room(
                    "Sea View Suite",
                    4,
                    _nights(date(2027, 1, 1), 31),
                    180,
                ),
            ),
        ),
    )
}


class InMemoryInventory:
    def __init__(self, hotels: dict[int, Hotel]) -> None:
        self._hotels = deepcopy(hotels)

    def get_hotel(self, hotel_id: int) -> Hotel | None:
        return self._hotels.get(hotel_id)

    def all_hotels(self) -> list[Hotel]:
        return list(self._hotels.values())

    def hold(
        self,
        stays: list[tuple[int, str, list[date]]],
    ) -> bool:
        """Reserve one unit for every requested room-night, or nothing."""

        units = []

        for hotel_id, room_type, nights in stays:
            room = next(
                (
                    room
                    for room in self._hotels[hotel_id].rooms
                    if room.room_type == room_type
                ),
                None,
            )

            if room is None:
                return False

            units.extend((room, night) for night in nights)

        if any(
            room.free_units.get(night, 0) < 1
            for room, night in units
        ):
            return False

        for room, night in units:
            room.free_units[night] -= 1

        return True


_inventory = InMemoryInventory(SAMPLE_HOTELS)


def get_inventory() -> InMemoryInventory:
    return _inventory