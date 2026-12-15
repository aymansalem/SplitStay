"""Finds a full stay first, then one move in the same hotel, then one move to a nearby hotel."""

from datetime import date
from itertools import permutations
from typing import Literal

from app.models.hotel import Hotel
from app.models.room import Room
from app.schemas.stays import StayOption, StayPart, StaySearch
from app.services.availability_engine import InventorySource, UnknownHotelError, stay_nights

MIN_NIGHTS_PER_PART = 2
MAX_OPTIONS = 3

Choice = tuple[Hotel, Room]


def _part(choice: Choice, check_in: date, check_out: date) -> StayPart:
    hotel, room = choice
    nights = (check_out - check_in).days
    return StayPart(
        hotel_id=hotel.id,
        hotel=hotel.name,
        room_type=room.room_type,
        check_in=check_in,
        check_out=check_out,
        nights=nights,
        price_usd=nights * room.nightly_rate_usd,
    )


def _option(kind: Literal["full", "same_hotel", "nearby_hotel"], parts: list[StayPart]) -> StayOption:
    return StayOption(kind=kind, total_usd=sum(part.price_usd for part in parts), parts=parts)


def _free(choice: Choice, nights: list[date], guests: int) -> bool:
    return all(choice[1].is_free(night, guests) for night in nights)


def _best_split(first: Choice, second: Choice, search: StaySearch) -> StayOption | None:
    """Return the move date that keeps the most nights at the chosen hotel."""
    nights = stay_nights(search.check_in, search.check_out)
    moves = [
        move
        for move in range(MIN_NIGHTS_PER_PART, len(nights) - MIN_NIGHTS_PER_PART + 1)
        if _free(first, nights[:move], search.guests) and _free(second, nights[move:], search.guests)
    ]
    if not moves:
        return None
    move = max(moves) if first[0].id == search.hotel_id else min(moves)
    kind: Literal["same_hotel", "nearby_hotel"] = (
        "same_hotel" if first[0].id == second[0].id else "nearby_hotel"
    )
    return _option(
        kind,
        [
            _part(first, search.check_in, nights[move]),
            _part(second, nights[move], search.check_out),
        ],
    )


def _ranked(pairs: list[tuple[Choice, Choice]], search: StaySearch) -> list[StayOption]:
    options = [option for pair in pairs if (option := _best_split(*pair, search))]

    def rank(option: StayOption) -> tuple[int, int]:
        at_chosen = sum(part.nights for part in option.parts if part.hotel_id == search.hotel_id)
        return -at_chosen, option.total_usd

    return sorted(options, key=rank)[:MAX_OPTIONS]


def find_stays(search: StaySearch, inventory: InventorySource) -> list[StayOption]:
    hotel = inventory.get_hotel(search.hotel_id)
    if hotel is None:
        raise UnknownHotelError(f"unknown hotel id: {search.hotel_id}")

    nights = stay_nights(search.check_in, search.check_out)
    own = [(hotel, room) for room in hotel.rooms]
    full = [
        _option("full", [_part(choice, search.check_in, search.check_out)])
        for choice in own
        if _free(choice, nights, search.guests)
    ]
    if full:
        return sorted(full, key=lambda option: option.total_usd)[:MAX_OPTIONS]

    same_hotel = _ranked(list(permutations(own, 2)), search)
    if same_hotel:
        return same_hotel

    neighbours = [
        (neighbour, room)
        for neighbour_id in hotel.nearby
        if (neighbour := inventory.get_hotel(neighbour_id))
        for room in neighbour.rooms
    ]
    return _ranked(
        [pair for mine in own for other in neighbours for pair in ((mine, other), (other, mine))],
        search,
    )
