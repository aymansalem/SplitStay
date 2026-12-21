
import os
import logging
import secrets
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

import httpx
from fastapi import FastAPI, HTTPException, Query, Body
from fastapi.middleware.cors import CORSMiddleware
from pydantic import (
    BaseModel,
    Field,
    EmailStr,
    model_validator,
    ConfigDict,
)


# Support both local project imports and Railway's /backend working directory.
try:
    from backend.qloapps import (
        search_availability,
        get_qloapps_hotels,
        get_qloapps_room_types,
        create_qloapps_booking,
        verify_qloapps_booking,
    )
except ImportError:
    from qloapps import (
        search_availability,
        get_qloapps_hotels,
        get_qloapps_room_types,
        create_qloapps_booking,
        verify_qloapps_booking,
    )


# --------------------------------------------------
# Logging
# --------------------------------------------------

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


# --------------------------------------------------
# Application
# --------------------------------------------------

app = FastAPI(title="SplitStay API")


# --------------------------------------------------
# Frontend access
# --------------------------------------------------

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "https://aymansalem.github.io",
        "http://localhost:5500",
        "http://127.0.0.1:5500",
    ],
    allow_credentials=False,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["*"],
)


# --------------------------------------------------
# Supabase configuration
# --------------------------------------------------

def get_supabase_config():
    url = os.getenv("SUPABASE_URL")
    key = os.getenv("SUPABASE_SECRET_KEY")

    if not url or not key:
        raise HTTPException(
            status_code=503,
            detail="Supabase connection is not configured."
        )

    return url.rstrip("/"), key


# --------------------------------------------------
# Supabase GET
# --------------------------------------------------

def supabase_get(table: str, params: dict):
    url, key = get_supabase_config()

    try:
        response = httpx.get(
            f"{url}/rest/v1/{table}",
            headers={
                "apikey": key,
                "Authorization": f"Bearer {key}",
            },
            params=params,
            timeout=20.0,
        )

        response.raise_for_status()
        return response.json()

    except httpx.HTTPStatusError as error:
        logger.error(
            "Supabase GET failed: HTTP %s",
            error.response.status_code,
        )

        raise HTTPException(
            status_code=502,
            detail="Database request failed."
        ) from error

    except httpx.RequestError as error:
        logger.exception("Supabase connection failed")

        raise HTTPException(
            status_code=502,
            detail="Could not connect to the database."
        ) from error


# --------------------------------------------------
# Supabase RPC
# --------------------------------------------------

# --------------------------------------------------
# Supabase RPC
# --------------------------------------------------

def supabase_rpc(function_name: str, payload: dict):
    url, key = get_supabase_config()

    try:
        response = httpx.post(
            f"{url}/rest/v1/rpc/{function_name}",
            headers={
                "apikey": key,
                "Authorization": f"Bearer {key}",
                "Content-Type": "application/json",
            },
            json=payload,
            timeout=30.0,
        )
        response.raise_for_status()
        return response.json()

    except httpx.HTTPStatusError as error:
        logger.error(
            "Supabase RPC failed: %s",
            error.response.text,
        )
        raise HTTPException(
            status_code=502,
            detail="Database request failed.",
        ) from error

    except httpx.RequestError as error:
        logger.exception("Supabase connection failed")
        raise HTTPException(
            status_code=502,
            detail="Could not connect to the database.",
        ) from error


# --------------------------------------------------
# Update guest request status
# --------------------------------------------------

def supabase_update_request_status(reference: str, status: str):
    url, key = get_supabase_config()

    try:
        response = httpx.patch(
            f"{url}/rest/v1/guest_requests",
            headers={
                "apikey": key,
                "Authorization": f"Bearer {key}",
                "Content-Type": "application/json",
                "Prefer": "return=representation",
            },
            params={
                "reference": f"eq.{reference}",
                "status": "eq.PENDING",
            },
            json={"status": status},
            timeout=20.0,
        )

        response.raise_for_status()
        updated = response.json()

        if not updated:
            raise HTTPException(
                status_code=409,
                detail="Could not update the guest request status.",
            )

        return updated[0]

    except HTTPException:
        raise

    except Exception as error:
        logger.exception("Guest request status update failed")
        raise HTTPException(
            status_code=502,
            detail=(
                "The PMS booking may already exist, but "
                "the guest request status could not be updated."
            ),
        ) from error


def load_active_hotels():
    result = get_qloapps_hotels()

    hotels = result.get("hotels", [])

    return [
        hotel for hotel in hotels
        if hotel.get("active", True)
    ]


def load_active_room_types(hotel_id: int):
    result = get_qloapps_room_types(hotel_id)

    room_types = result.get("room_types", [])

    return [
        room for room in room_types
        if room.get("active", True)
    ]


def find_hotel_by_id(hotels, hotel_id):
    for hotel in hotels:
        if int(hotel.get("id", 0)) == hotel_id:
            return hotel

    return None


def find_room_type_by_id(room_types, room_type_id):
    for room in room_types:
        if int(room.get("id", 0)) == room_type_id:
            return room

    return None


# --------------------------------------------------
# Request models
# --------------------------------------------------

class StrictInputModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class SearchDetails(StrictInputModel):
    hotel_id: int = Field(gt=0)
    check_in: date
    check_out: date

    guests: int | None = Field(default=None, ge=1, le=20)
    adults: int | None = Field(default=None, ge=1, le=20)
    children: int = Field(default=0, ge=0, le=20)

    @model_validator(mode="after")
    def validate_guest_counts(self):

        if self.adults is None:
            if self.guests is None:
                raise ValueError(
                    "A guest count or adult count is required."
                )

            self.adults = self.guests

        calculated_total = self.adults + self.children

        if calculated_total > 20:
            raise ValueError(
                "The maximum supported number of guests is 20."
            )

        if self.guests is not None:
            if self.guests != calculated_total:
                raise ValueError(
                    "Guests must equal adults plus children."
                )

        self.guests = calculated_total

        return self


class StayPart(StrictInputModel):
    hotel_id: int = Field(gt=0)
    room_type_id: int = Field(gt=0)

    hotel: str = Field(min_length=1, max_length=200)
    room_type: str = Field(min_length=1, max_length=200)

    check_in: date
    check_out: date
    nights: int = Field(gt=0)


class GuestRequestInput(StrictInputModel):
    search: SearchDetails
    parts: list[StayPart] = Field(min_length=1, max_length=2)

    guest_first_name: str = Field(min_length=1, max_length=80)
    guest_last_name: str = Field(min_length=1, max_length=80)
    guest_email: EmailStr
    guest_phone: str = Field(min_length=3, max_length=30)


# --------------------------------------------------
# Root endpoint
# --------------------------------------------------

@app.get("/")
def home():
    return {
        "message": "SplitStay API is running."
    }


# --------------------------------------------------
# Health check
# --------------------------------------------------

@app.get("/health")
def health():
    return {
        "status": "healthy",
        "service": "SplitStay API"
    }


# --------------------------------------------------
# Retrieve hotels from QloApps
# --------------------------------------------------

@app.get("/hotels")
def get_hotels():
    try:
        hotels = load_active_hotels()

        return {
            "hotels": hotels,
            "total": len(hotels),
        }

    except HTTPException:
        raise

    except Exception as error:
        logger.exception("Hotels retrieval failed")

        raise HTTPException(
            status_code=502,
            detail="Could not retrieve hotels from QloApps."
        ) from error


# --------------------------------------------------
# Retrieve room types from QloApps
# --------------------------------------------------

@app.get("/room-types")
def get_room_types(
    hotel_id: int = Query(..., gt=0)
):
    try:
        room_types = load_active_room_types(hotel_id)

        return {
            "hotel_id": hotel_id,
            "room_types": room_types,
            "total": len(room_types),
        }

    except HTTPException:
        raise

    except Exception as error:
        logger.exception(
            "Room types retrieval failed for hotel %s",
            hotel_id,
        )

        raise HTTPException(
            status_code=502,
            detail="Could not retrieve room types from QloApps."
        ) from error


# --------------------------------------------------
# Verify room availability and calculate its price
# --------------------------------------------------

def verify_segment_availability(
    hotel_id: int,
    room_type_id: int,
    check_in: date,
    check_out: date,
    adults: int,
    children: int,
):
    try:
        availability = search_availability(
            hotel_id=hotel_id,
            check_in=check_in,
            check_out=check_out,
            adults=adults,
            children=children,
        )

    except HTTPException:
        raise

    except Exception as error:
        logger.exception(
            "QloApps availability request failed for hotel %s",
            hotel_id,
        )

        raise HTTPException(
            status_code=502,
            detail="Could not verify live availability with QloApps."
        ) from error

    daily_records = availability.get("daily_availability", [])

    if not isinstance(daily_records, list) or not daily_records:
        raise HTTPException(
            status_code=409,
            detail="QloApps returned no availability for this stay."
        )

    total = Decimal("0.00")
    currency = None
    verified_nights = 0

    current_date = check_in

    while current_date < check_out:

        matching_records = []

        for record in daily_records:
            try:
                record_start = date.fromisoformat(
                    str(record["date_from"])[:10]
                )

                record_end = date.fromisoformat(
                    str(record["date_to"])[:10]
                )

            except (KeyError, ValueError, TypeError):
                continue

            if record_start <= current_date < record_end:
                matching_records.append(record)

        if len(matching_records) != 1:
            raise HTTPException(
                status_code=409,
                detail=(
                    f"QloApps availability data is incomplete or "
                    f"ambiguous for {current_date.isoformat()}."
                )
            )

        record = matching_records[0]

        room_record = next(
            (
                room
                for room in record.get("room_types", [])
                if str(room.get("room_type_id")) == str(room_type_id)
            ),
            None,
        )

        if not room_record:
            raise HTTPException(
                status_code=409,
                detail=(
                    f"The selected room type is not available "
                    f"on {current_date.isoformat()}."
                )
            )

        try:
            available_rooms = int(
                room_record.get("available_rooms", 0)
            )

        except (ValueError, TypeError):
            available_rooms = 0

        if available_rooms < 1:
            raise HTTPException(
                status_code=409,
                detail=(
                    f"No rooms are available for the selected "
                    f"room type on {current_date.isoformat()}."
                )
            )

        record_currency = str(
            record.get("currency", "")
        ).upper()

        if not record_currency:
            raise HTTPException(
                status_code=502,
                detail="QloApps did not return a pricing currency."
            )

        if currency is None:
            currency = record_currency

        elif currency != record_currency:
            raise HTTPException(
                status_code=502,
                detail="QloApps returned inconsistent currencies."
            )

        try:
            nightly_price = Decimal(
                str(room_record["price_with_tax"])
            )

        except (
            KeyError,
            InvalidOperation,
            ValueError,
            TypeError,
        ):
            raise HTTPException(
                status_code=502,
                detail=(
                    "QloApps did not return a valid "
                    "tax-inclusive room price."
                )
            )

        if not nightly_price.is_finite() or nightly_price < 0:
            raise HTTPException(
                status_code=502,
                detail="QloApps returned an invalid room price."
            )

        total += nightly_price
        verified_nights += 1
        current_date += timedelta(days=1)

    if verified_nights != (check_out - check_in).days:
        raise HTTPException(
            status_code=409,
            detail="Not all nights could be verified."
        )

    return {
        "total": total.quantize(
            Decimal("0.01"),
            rounding=ROUND_HALF_UP,
        ),
        "currency": currency,
        "verified_nights": verified_nights,
    }

# --------------------------------------------------
# PMS booking orchestration
# --------------------------------------------------

def create_and_verify_pms_bookings(
    first_name: str,
    last_name: str,
    email: str,
    phone: str,
    adults: int,
    children: int,
    segments: list,
):
    """
    Group itinerary segments by hotel.
    Create one PMS booking per hotel.
    Verify every booking before returning confirmation.
    """

    # Preserve hotel order from the selected itinerary.
    hotel_groups = {}

    for segment in segments:
        hotel_id = int(segment["hotel_id"])

        if hotel_id not in hotel_groups:
            hotel_groups[hotel_id] = []

        hotel_groups[hotel_id].append(segment)

    created_bookings = []

    for hotel_id, hotel_segments in hotel_groups.items():

        try:
            # Create one booking containing all segments
            # belonging to this hotel.
            booking = create_qloapps_booking(
                hotel_id=hotel_id,
                first_name=first_name,
                last_name=last_name,
                email=email,
                phone=phone,
                adults=adults,
                children=children,
                segments=hotel_segments,
            )

            booking_id = booking["booking_id"]

            # Retrieve the booking and verify room allocation.
            verification = verify_qloapps_booking(
                booking_id=booking_id,
                hotel_id=hotel_id,
                segments=hotel_segments,
            )

            if not verification.get("verified"):
                raise HTTPException(
                    status_code=502,
                    detail="QloApps booking allocation was not verified."
                )

            created_bookings.append({
                "booking_id": booking_id,
                "hotel_id": hotel_id,
                "hotel_name": hotel_segments[0]["hotel_name"],
                "status": "VERIFIED",
                "payment_status": "AWAITING",
                "allocated_rooms": verification["allocated_rooms"],
            })

        except Exception as error:

            logger.exception(
                "PMS booking failed for hotel ID %s",
                hotel_id,
            )

            raise HTTPException(
                status_code=502,
                detail={
                    "message": (
                        "The complete SplitStay itinerary could not "
                        "be confirmed. Check QloApps before retrying."
                    ),
                    "failed_hotel_id": hotel_id,
                    "error": str(error),
                    "previously_verified_bookings": created_bookings,
                    "reconciliation_required": True,
                },
            ) from error

    return {
        "verified": True,
        "bookings": created_bookings,
    }
# --------------------------------------------------
# Save guest request using verified QloApps prices
# --------------------------------------------------

@app.post("/guest-requests", status_code=201)
def create_guest_request(data: GuestRequestInput):

    try:
        search = data.search

        if search.check_out <= search.check_in:
            raise HTTPException(
                status_code=400,
                detail="Check-out must be after check-in."
            )

        if search.hotel_id <= 0:
            raise HTTPException(
                status_code=400,
                detail="Invalid hotel selection."
            )

        hotels = load_active_hotels()

        selected_search_hotel = find_hotel_by_id(
            hotels,
            search.hotel_id,
        )

        if not selected_search_hotel:
            raise HTTPException(
                status_code=400,
                detail="The selected search hotel is unavailable."
            )

        # The first segment must begin at the selected search hotel.
        first_part = data.parts[0]

        if first_part.hotel_id != search.hotel_id:
            raise HTTPException(
                status_code=400,
                detail=(
                    "The first stay segment must use "
                    "the selected search hotel."
                )
            )

        # Validate the complete sequence of stay segments.
        if first_part.check_in != search.check_in:
            raise HTTPException(
                status_code=400,
                detail=(
                    "The first segment must start "
                    "on the requested check-in date."
                )
            )

        if data.parts[-1].check_out != search.check_out:
            raise HTTPException(
                status_code=400,
                detail=(
                    "The last segment must end "
                    "on the requested check-out date."
                )
            )

        for index, part in enumerate(data.parts):

            if part.check_out <= part.check_in:
                raise HTTPException(
                    status_code=400,
                    detail="A stay segment has invalid dates."
                )

            actual_nights = (
                part.check_out - part.check_in
            ).days

            if part.nights != actual_nights:
                raise HTTPException(
                    status_code=400,
                    detail="A stay segment has an incorrect night count."
                )

            if index > 0:
                previous_part = data.parts[index - 1]

                if previous_part.check_out != part.check_in:
                    raise HTTPException(
                        status_code=400,
                        detail="Stay segments must be consecutive."
                    )

        total_search_nights = (
            search.check_out - search.check_in
        ).days

        total_segment_nights = sum(
            part.nights for part in data.parts
        )

        if total_segment_nights != total_search_nights:
            raise HTTPException(
                status_code=400,
                detail="Stay segments do not cover the complete stay."
            )

        segments = []
        total = Decimal("0.00")
        request_currency = None

        # Verify each segment against QloApps.
        for index, part in enumerate(data.parts, start=1):

            hotel = find_hotel_by_id(
                hotels,
                part.hotel_id,
            )

            if not hotel:
                raise HTTPException(
                    status_code=400,
                    detail=(
                        f"Hotel ID {part.hotel_id} "
                        f"is unavailable."
                    )
                )

            room_types = load_active_room_types(
                part.hotel_id
            )

            room = find_room_type_by_id(
                room_types,
                part.room_type_id,
            )

            if not room:
                raise HTTPException(
                    status_code=400,
                    detail=(
                        f"Room type ID {part.room_type_id} "
                        f"is unavailable at {hotel['name']}."
                    )
                )

            # Validate occupancy using QloApps room configuration.
            adults = search.adults
            children = search.children
            total_guests = search.guests

            max_adults = room.get("max_adults")
            max_children = room.get("max_children")
            max_occupancy = room.get(
                "max_occupancy",
                room.get("max_guests"),
            )

            if max_adults is not None and adults > int(max_adults):
                raise HTTPException(
                    status_code=400,
                    detail=(
                        f"{room['name']} accommodates a maximum "
                        f"of {max_adults} adults."
                    )
                )

            if max_children is not None and children > int(max_children):
                raise HTTPException(
                    status_code=400,
                    detail=(
                        f"{room['name']} accommodates a maximum "
                        f"of {max_children} children."
                    )
                )

            if (
                max_occupancy is not None
                and total_guests > int(max_occupancy)
            ):
                raise HTTPException(
                    status_code=400,
                    detail=(
                        f"{room['name']} accommodates a maximum "
                        f"of {max_occupancy} guests in total."
                    )
                )

            # Query actual QloApps daily availability and rates.
            verified = verify_segment_availability(
                hotel_id=part.hotel_id,
                room_type_id=part.room_type_id,
                check_in=part.check_in,
                check_out=part.check_out,
                adults=adults,
                children=children,
            )

            if request_currency is None:
                request_currency = verified["currency"]

            elif request_currency != verified["currency"]:
                raise HTTPException(
                    status_code=409,
                    detail=(
                        "All stay segments must use "
                        "the same pricing currency."
                    )
                )

            segment_total = verified["total"]
            total += segment_total

            # Use authoritative QloApps names, IDs and prices.
            segments.append({
                "hotel_id": hotel["id"],
                "room_type_id": room["id"],
                "hotel_name": hotel["name"],
                "room_type_name": room["name"],
                "check_in": part.check_in.isoformat(),
                "check_out": part.check_out.isoformat(),
                "nights": verified["verified_nights"],
                "price": str(segment_total),
                "segment_order": index,
            })

        total = total.quantize(
            Decimal("0.01"),
            rounding=ROUND_HALF_UP,
        )

        # Generate request reference.
        reference = (
            "SS-" + secrets.token_hex(5).upper()
        )

        # Preserve the existing Supabase RPC contract.
        result = supabase_rpc(
            "create_guest_request",
            {
                "p_reference": reference,
                "p_guest_name": (
                    f"{data.guest_first_name.strip()} "
                    f"{data.guest_last_name.strip()}"
                ),
                "p_guest_email": str(data.guest_email),
                "p_check_in": search.check_in.isoformat(),
                "p_check_out": search.check_out.isoformat(),
                "p_guests": search.guests,
                "p_estimated_total": str(total),
                "p_segments": segments,
            }
        )

        # Create and verify the actual PMS booking(s).
        pms_result = create_and_verify_pms_bookings(
            first_name=data.guest_first_name.strip(),
            last_name=data.guest_last_name.strip(),
            email=str(data.guest_email),
            phone=data.guest_phone.strip(),
            adults=search.adults,
            children=search.children,
            segments=segments,
        )

        # Only mark the request accepted after every PMS booking
        # has been successfully verified.
        try:
            updated_request = supabase_update_request_status(
                reference,
                "ACCEPTED",
            )
        except HTTPException as error:
            raise HTTPException(
                status_code=502,
                detail={
                    "message": (
                        "The PMS booking was created and verified, "
                        "but the guest request status could not be updated. "
                        "Do not submit another booking."
                    ),
                    "reference": reference,
                    "bookings": pms_result["bookings"],
                    "reconciliation_required": True,
                    "error": error.detail,
                },
            ) from error

        return {
            "message": (
                "Your booking has been confirmed by the hotel PMS."
            ),
            "request": updated_request,
            "estimated_total": str(total),
            "currency": request_currency,
            "booking_confirmed": True,
            "bookings": pms_result["bookings"],
        }

    except HTTPException:
        raise

    except Exception as error:
        logger.exception("Guest request creation failed")

        raise HTTPException(
            status_code=500,
            detail="Could not save your guest request."
        ) from error


# --------------------------------------------------
# Retrieve guest requests for staff dashboard
# --------------------------------------------------

@app.get("/requests")
def get_requests():
    try:
        requests = supabase_get(
            "guest_requests",
            {
                "select": (
                    "id,reference,guest_name,guest_email,"
                    "check_in,check_out,guests,estimated_total,"
                    "status,created_at"
                ),
                "order": "created_at.desc",
            }
        )

        if not requests:
            return []

        request_ids = [
            request["id"]
            for request in requests
        ]

        segments = supabase_get(
            "request_segments",
            {
                "select": (
                    "request_id,hotel_name,room_type_name,"
                    "check_in,check_out,nights,price,segment_order"
                ),
                "request_id": (
                    "in.(" + ",".join(map(str, request_ids)) + ")"
                ),
                "order": "segment_order.asc",
            }
        )

        segments_by_request = {}

        for segment in segments:
            request_id = segment["request_id"]

            segments_by_request.setdefault(
                request_id, []
            ).append({
                "hotel": segment["hotel_name"],
                "room_type": segment["room_type_name"],
                "check_in": segment["check_in"],
                "check_out": segment["check_out"],
                "nights": segment["nights"],
                "price_usd": segment["price"],
            })

        for request in requests:
            request["parts"] = segments_by_request.get(
                request["id"], []
            )

        return requests

    except HTTPException:
        raise

    except Exception as error:
        logger.exception("Staff requests retrieval failed")

        raise HTTPException(
            status_code=500,
            detail="Could not retrieve guest requests."
        ) from error


# --------------------------------------------------
# Accept or decline a guest request
# --------------------------------------------------

@app.post("/requests/{reference}/decision")
def decide_request(
    reference: str,
    data: dict = Body(...)
):

    decision = str(
        data.get("decision", "")
    ).lower()

    if decision not in ("accept", "decline"):
        raise HTTPException(
            status_code=400,
            detail="Decision must be accept or decline."
        )

    url, key = get_supabase_config()

    new_status = (
        "ACCEPTED"
        if decision == "accept"
        else "REJECTED"
    )

    try:
        response = httpx.patch(
            f"{url}/rest/v1/guest_requests",
            headers={
                "apikey": key,
                "Authorization": f"Bearer {key}",
                "Content-Type": "application/json",
                "Prefer": "return=representation",
            },
            params={
                "reference": f"eq.{reference}",
                "status": "eq.PENDING",
            },
            json={
                "status": new_status
            },
            timeout=20.0,
        )

        response.raise_for_status()

        updated = response.json()

        if not updated:
            raise HTTPException(
                status_code=404,
                detail="Request not found or already decided."
            )

        return {
            "message": (
                f"Request {new_status.lower()} successfully."
            ),
            "reference": reference,
            "status": new_status,
        }

    except HTTPException:
        raise

    except httpx.HTTPStatusError as error:
        logger.error(
            "Request decision failed: HTTP %s - %s",
            error.response.status_code,
            error.response.text,
        )

        raise HTTPException(
            status_code=502,
            detail="Could not update the request."
        ) from error

    except httpx.RequestError as error:
        logger.exception(
            "Request decision connection failed"
        )

        raise HTTPException(
            status_code=502,
            detail="Could not connect to the database."
        ) from error


# --------------------------------------------------
# QloApps live availability
# --------------------------------------------------

@app.get("/qloapps/availability")
def qloapps_availability(
    hotel_id: int = Query(..., gt=0),
    check_in: date = Query(...),
    check_out: date = Query(...),
    adults: int = Query(1, ge=1),
    children: int = Query(0, ge=0),
):

    if check_out <= check_in:
        raise HTTPException(
            status_code=400,
            detail="Check-out must be after check-in."
        )

    return search_availability(
        hotel_id=hotel_id,
        check_in=check_in,
        check_out=check_out,
        adults=adults,
        children=children,
    )

# ==================================================
# SPLITSTAY LIVE COMBINATION SEARCH
# ==================================================

@app.get("/search-stays")
def search_stays(
    hotel_id: int = Query(..., gt=0),
    check_in: date = Query(...),
    check_out: date = Query(...),
    adults: int = Query(1, ge=1, le=20),
    children: int = Query(0, ge=0, le=20),
    max_segments: int = Query(7, ge=1, le=14),
    max_options: int = Query(100, ge=1, le=500),
):
    try:
        from backend.availability_engine import (
            normalize_availability,
            build_nightly_candidates,
            find_stay_combinations,
        )
    except ImportError:
        from availability_engine import (
            normalize_availability,
            build_nightly_candidates,
            find_stay_combinations,
        )
    except ImportError:
        from availability_engine import (
            normalize_availability,
            build_nightly_candidates,
            find_stay_combinations,
        )

    if check_out <= check_in:
        raise HTTPException(
            status_code=400,
            detail="Check-out must be after check-in."
        )

    if adults + children > 20:
        raise HTTPException(
            status_code=400,
            detail="Maximum occupancy is 20 guests."
        )

    try:
        hotels = load_active_hotels()

        selected_hotel = find_hotel_by_id(
            hotels,
            hotel_id,
        )

        if not selected_hotel:
            raise HTTPException(
                status_code=404,
                detail="Selected hotel was not found."
            )
        # ==========================================
        # CONCURRENT LIVE HOTEL AVAILABILITY
        # ==========================================

        from concurrent.futures import ThreadPoolExecutor

        def retrieve_hotel_availability(hotel):

            current_hotel_id = int(hotel["id"])

            # Retrieve QloApps room types.
            room_types = load_active_room_types(
                current_hotel_id
            )

            if not room_types:
                return None

            # Retrieve live availability.
            availability = search_availability(
                hotel_id=current_hotel_id,
                check_in=check_in,
                check_out=check_out,
                adults=adults,
                children=children,
            )

            # Normalize the hotel's availability.
            return normalize_availability(
                availability=availability,
                hotel=hotel,
                room_types=room_types,
                check_in=check_in,
                check_out=check_out,
                adults=adults,
                children=children,
            )

        normalized_hotels = []

        # Process independent hotels concurrently.
        max_workers = min(len(hotels), 5)

        with ThreadPoolExecutor(
            max_workers=max_workers
        ) as executor:

            futures = [
                executor.submit(
                    retrieve_hotel_availability,
                    hotel
                )
                for hotel in hotels
            ]

            for future in futures:

                normalized = future.result()

                if normalized is not None:
                    normalized_hotels.append(normalized)

        candidates = build_nightly_candidates(
            normalized_hotels
        )

        # The first segment must begin at the selected hotel.
        first_date = check_in.isoformat()

        candidates[first_date] = [
            candidate
            for candidate in candidates.get(first_date, [])
            if candidate["hotel_id"] == hotel_id
        ]

        combinations = find_stay_combinations(
            candidates_by_date=candidates,
            check_in=check_in,
            check_out=check_out,
            max_segments=max_segments,
            max_options=max_options,
        )

        # Convert Decimal prices into JSON-safe strings.
        results = []

        for option in combinations:

            segments = []

            for segment in option["segments"]:

                segments.append({
                    **segment,
                    "price": str(segment["price"]),
                })

            results.append({
                "combination_type": option["combination_type"],
                "check_in": option["check_in"],
                "check_out": option["check_out"],
                "nights": option["nights"],
                "segment_count": option["segment_count"],
                "currency": option["currency"],
                "total_price": str(option["total_price"]),
                "segments": segments,
            })

        return {
            "search": {
                "hotel_id": hotel_id,
                "hotel_name": selected_hotel["name"],
                "check_in": check_in.isoformat(),
                "check_out": check_out.isoformat(),
                "adults": adults,
                "children": children,
            },
            "total_options": len(results),
            "options": results,
        }

    except HTTPException:
        raise

    except Exception as error:
        logger.exception("SplitStay combination search failed")

        raise HTTPException(
            status_code=502,
            detail="Could not complete the live availability search."
        ) from error

