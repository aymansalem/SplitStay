from datetime import date, timedelta
from typing import Protocol

from app.models.hotel import Hotel
from app.schemas.availability import AvailabilitySearchRequest, HotelAvailability


class InventorySource(Protocol):
    """Any PMS or channel manager connector that can supply a hotel's inventory."""

    def get_hotel(self, hotel_id: int) -> Hotel | None: ...


class UnknownHotelError(LookupError):
    pass


def stay_nights(check_in: date, check_out: date) -> list[date]:
    return [check_in + timedelta(days=offset) for offset in range((check_out - check_in).days)]


def search_availability(
    request: AvailabilitySearchRequest, inventory: InventorySource
) -> list[HotelAvailability]:
    """Count the requested nights each hotel can cover with at least one room type.

    Without split stay, only hotels with one room type free for every night are returned.
    """
    nights = stay_nights(request.check_in, request.check_out)
    results: list[HotelAvailability] = []
    for hotel_id in dict.fromkeys(request.hotels):
        hotel = inventory.get_hotel(hotel_id)
        if hotel is None:
            raise UnknownHotelError(f"unknown hotel id: {hotel_id}")

        if request.allow_split_stay:
            covered = sum(
                any(room.is_free(night, request.guests) for room in hotel.rooms)
                for night in nights
            )
        else:
            has_full_stay = any(
                all(room.is_free(night, request.guests) for night in nights)
                for room in hotel.rooms
            )
            covered = len(nights) if has_full_stay else 0

        if covered:
            results.append(HotelAvailability(hotel=hotel.name, available_nights=covered))
    return results
