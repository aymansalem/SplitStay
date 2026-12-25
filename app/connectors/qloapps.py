"""Connector for the QloApps webservice.

It asks QloApps which rooms are free, night by night (POST /api/hotel_ari), and turns the answer into
the hotels and rooms the combination engine already understands. Bookings are only created when the
connector is started with can_book=True.
"""

import time
from datetime import date, datetime, timedelta
from typing import Any
from xml.sax.saxutils import escape

import httpx

from app.config.qloapps_settings import NEARBY
from app.models.hotel import Hotel
from app.models.room import Room
from app.schemas.stays import BookingRequest, HotelSummary, StayPart, StaySearch
from app.services.availability_engine import InventoryError, PartialBookingError, UnknownHotelError

TIMEOUT_SECONDS = 20
HOTEL_LIST_SECONDS = 60
UNREADABLE = "The hotel system sent an answer we could not read."
BOOKING_NEW, PAYMENT_AWAITING = 1, 3  # QloApps codes: new booking, payment awaiting


class Snapshot:
    """The hotels and nights one search needs, as the combination engine expects them."""

    def __init__(self, hotels: dict[int, Hotel]) -> None:
        self._hotels = hotels

    def get_hotel(self, hotel_id: int) -> Hotel | None:
        return self._hotels.get(hotel_id)


def availability_xml(hotel_id: int, first: date, last: date, adults: int) -> str:
    return (
        "<qloapps><hotel_ari>"
        f"<id_hotel>{hotel_id}</id_hotel><date_from>{first}</date_from><date_to>{last}</date_to>"
        "<get_available_rooms>1</get_available_rooms><get_booked_rooms>1</get_booked_rooms>"
        "<get_partial_available_rooms>1</get_partial_available_rooms>"
        "<get_unavailable_rooms>1</get_unavailable_rooms><date_wise_breakdown>1</date_wise_breakdown>"
        "<associations><room_occupancies><room_occupancy>"
        f"<adults>{adults}</adults><children>0</children>"
        "</room_occupancy></room_occupancies></associations>"
        "</hotel_ari></qloapps>"
    )


def booking_xml(hotel_id: int, request: BookingRequest, entries: list[tuple[int, int, StayPart]]) -> str:
    """One QloApps booking holding one or more stays (type id, room id, part) at the same hotel."""
    full_name = request.guest_name.strip()
    first_name, sep, last_name = full_name.rpartition(" ")
    if not sep:
        first_name = last_name = full_name

    total_usd = f"{sum(part.price_usd for _, _, part in entries):.2f}"
    booking_date = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    rooms = "".join(
        f"<room_type><id_room_type>{type_id}</id_room_type>"
        f"<checkin_date>{part.check_in}</checkin_date><checkout_date>{part.check_out}</checkout_date>"
        "<number_of_rooms>1</number_of_rooms>"
        f"<rooms><room><id_room>{room_id}</id_room><adults>{request.guests}</adults>"
        "<child>0</child><child_ages></child_ages></room></rooms>"
        "</room_type>"
        for type_id, room_id, part in entries
    )
    remark = f"Split-stay request {request.reference}"
    return (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<qloapps xmlns:xlink="http://www.w3.org/1999/xlink"><booking>'
        f"<id_property>{hotel_id}</id_property>"
        f"<id_hotel>{hotel_id}</id_hotel>"
        "<currency>USD</currency>"
        f"<booking_status>{BOOKING_NEW}</booking_status>"
        f"<payment_status>{PAYMENT_AWAITING}</payment_status>"
        "<source>SplitStay</source>"
        f"<booking_date>{booking_date}</booking_date>"
        f"<remark>{escape(remark)}</remark>"
        "<id_language>1</id_language>"
        "<associations>"
        "<customer_detail>"
        f"<firstname>{escape(first_name)}</firstname>"
        f"<lastname>{escape(last_name)}</lastname>"
        f"<email>{escape(request.guest_email)}</email>"
        f"<phone>{escape(request.guest_phone)}</phone>"
        "</customer_detail>"
        "<price_details>"
        f"<total_paid>{total_usd}</total_paid>"
        f"<total_price_with_tax>{total_usd}</total_price_with_tax>"
        "</price_details>"
        "<payment_detail>"
        "<payment_type>online</payment_type>"
        "<payment_method>SplitStay</payment_method>"
        f"<transaction_id>{escape(request.reference)}</transaction_id>"
        "</payment_detail>"
        f"<room_types>{rooms}</room_types>"
        "</associations>"
        "</booking></qloapps>"
    )


def _first_id(data: Any) -> int | None:
    if isinstance(data, dict):
        if isinstance(data.get("id"), int):
            return data["id"]
        data = list(data.values())
    if isinstance(data, list):
        return next((found for item in data if (found := _first_id(item)) is not None), None)
    return None


def _common_rooms(nights: list[dict[str, Any]], room_type: str) -> tuple[int, set[int]]:
    """The room type's id, and the rooms of that type free on every night."""
    type_id: int | None = None
    common: set[int] | None = None
    try:
        for night in nights:
            free: set[int] = set()
            for candidate in night["room_types"]:
                if candidate["name"] == room_type:
                    type_id = int(candidate["id_room_type"])
                    available = candidate["rooms"]["available"]  # an object, or [] when none is free
                    free = {int(room["id_room"]) for room in (available.values() if isinstance(available, dict) else available)}
            common = free if common is None else common & free
    except (KeyError, TypeError, ValueError) as error:
        raise InventoryError(UNREADABLE) from error
    if type_id is None or not common:
        raise InventoryError("A room is no longer free in the hotel system.")
    return type_id, common


class QloAppsInventory:
    source_name = "QloApps"

    def __init__(
        self,
        url: str,
        key: str,
        nearby: dict[int, tuple[int, ...]] | None = None,
        transport: httpx.BaseTransport | None = None,
        can_book: bool = False,
    ) -> None:
        self._url = url.rstrip("/")
        self._key = key
        self._nearby = NEARBY if nearby is None else nearby
        self._transport = transport
        self.creates_bookings = can_book
        self._names: dict[int, str] = {}
        self._names_read_at = 0.0

    def _send(
        self, method: str, path: str, params: dict[str, str] | None = None, xml: str | None = None, explain: bool = False
    ) -> Any:
        headers = {"Output-Format": "JSON"}
        if xml is not None:
            headers["Content-Type"] = "text/xml; charset=utf-8"
        try:
            with httpx.Client(auth=(self._key, ""), timeout=TIMEOUT_SECONDS, transport=self._transport) as client:
                response = client.request(
                    method,
                    f"{self._url}{path}",
                    params={"output_format": "JSON", **(params or {})},
                    headers=headers,
                    content=xml.encode() if xml is not None else None,
                )
        except httpx.HTTPError as error:
            raise InventoryError("The hotel system could not be reached. Is QloApps running?") from error
        if response.status_code in (401, 403):
            raise InventoryError("The hotel system refused the access key.")
        if response.status_code not in (200, 201):
            detail = f" QloApps said: {' '.join(response.text.split())[:300]}" if explain else ""
            raise InventoryError(f"The hotel system returned an error ({response.status_code}).{detail}")
        try:
            return response.json()
        except ValueError as error:
            raise InventoryError(UNREADABLE) from error

    def _hotel_names(self) -> dict[int, str]:
        if not self._names or time.monotonic() - self._names_read_at > HOTEL_LIST_SECONDS:
            data = self._send("GET", "/api/hotels", {"display": "[id,hotel_name]"})
            try:
                self._names = {int(hotel["id"]): str(hotel["hotel_name"]) for hotel in data["hotels"]}
            except (KeyError, TypeError, ValueError) as error:
                raise InventoryError(UNREADABLE) from error
            self._names_read_at = time.monotonic()
        return self._names

    def hotel_summaries(self) -> list[HotelSummary]:
        return [HotelSummary(id=hotel_id, name=name) for hotel_id, name in self._hotel_names().items()]

    def _nights(self, hotel_id: int, first: date, last: date, adults: int) -> list[dict[str, Any]]:
        data = self._send("POST", "/api/hotel_ari", xml=availability_xml(hotel_id, first, last, adults))
        nights = data.get("hotel_aris") if isinstance(data, dict) else None
        if not isinstance(nights, list):
            raise InventoryError(UNREADABLE)
        return nights

    def _hotel(self, hotel_id: int, name: str, first: date, last: date, adults: int) -> Hotel:
        free: dict[str, dict[date, int]] = {}
        rates: dict[str, dict[date, int]] = {}
        try:
            for entry in self._nights(hotel_id, first, last, adults):
                if entry["currency"] != "USD":
                    raise InventoryError(f"The hotel system uses {entry['currency']}; only USD is supported so far.")
                night = date.fromisoformat(entry["date_from"])
                for room_type in entry["room_types"]:
                    available = room_type["rooms"]["available"]  # an object, or [] when no room is free
                    type_name = str(room_type["name"])
                    free.setdefault(type_name, {})[night] = len(available)
                    rates.setdefault(type_name, {})[night] = round(room_type["base_price_with_tax"])
        except (KeyError, TypeError, ValueError) as error:
            raise InventoryError(UNREADABLE) from error

        rooms = tuple(
            Room(
                room_type=type_name,
                max_guests=adults,  # QloApps already left out rooms that cannot take this many guests
                free_units=free[type_name],
                nightly_rate_usd=next(iter(rates[type_name].values()), 0),
                rates=rates[type_name],
            )
            for type_name in free
        )
        return Hotel(hotel_id, name, rooms, self._nearby.get(hotel_id, ()))

    def for_search(self, search: StaySearch) -> Snapshot:
        names = self._hotel_names()
        if search.hotel_id not in names:
            raise UnknownHotelError(f"unknown hotel id: {search.hotel_id}")
        wanted = [search.hotel_id, *(n for n in self._nearby.get(search.hotel_id, ()) if n in names)]
        return Snapshot(
            {
                hotel_id: self._hotel(hotel_id, names[hotel_id], search.check_in, search.check_out, search.guests)
                for hotel_id in wanted
            }
        )

    def hold(self, stays: list[tuple[int, str, list[date]]]) -> bool:
        """Ask QloApps again just before accepting. Nothing is reserved here."""
        names = self._hotel_names()
        for hotel_id, room_type, nights in stays:
            hotel = self._hotel(hotel_id, names.get(hotel_id, str(hotel_id)), nights[0], nights[-1] + timedelta(days=1), 1)
            room = next((r for r in hotel.rooms if r.room_type == room_type), None)
            if room is None or any(room.free_units.get(night, 0) < 1 for night in nights):
                return False
        return True

    def create_bookings(self, request: BookingRequest) -> list[str]:
        """Create the accepted stay in QloApps: one booking per hotel, so a move inside a hotel is all-or-nothing."""
        if not self.creates_bookings:
            return []
        names = self._hotel_names()
        by_hotel: dict[int, list[StayPart]] = {}
        for part in request.option.parts:
            by_hotel.setdefault(part.hotel_id, []).append(part)

        created: list[str] = []
        try:
            for hotel_id, parts in by_hotel.items():
                entries = []
                for part in parts:
                    nights = self._nights(hotel_id, part.check_in, part.check_out, request.guests)
                    type_id, rooms = _common_rooms(nights, part.room_type)
                    entries.append((type_id, min(rooms), part))
                data = self._send("POST", "/api/bookings", xml=booking_xml(hotel_id, request, entries), explain=True)
                number = _first_id(data)
                label = f"#{number}" if number is not None else "(number not shown)"
                created.append(f"{names.get(hotel_id, hotel_id)} booking {label}")
        except InventoryError as error:
            if created:
                raise PartialBookingError(str(error), created) from error
            raise
        return created