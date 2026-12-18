import os
import logging
import secrets
from datetime import date
from decimal import Decimal

import httpx
from fastapi import FastAPI, HTTPException, Query, Body
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field, EmailStr

from backend.qloapps import (
    search_availability,
    get_qloapps_room_types,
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
            "Supabase RPC failed: HTTP %s - %s",
            error.response.status_code,
            error.response.text,
        )

        raise HTTPException(
            status_code=502,
            detail="Could not save the guest request."
        ) from error

    except httpx.RequestError as error:
        logger.exception("Supabase RPC connection failed")

        raise HTTPException(
            status_code=502,
            detail="Could not connect to the database."
        ) from error


# --------------------------------------------------
# Request models
# --------------------------------------------------

class SearchDetails(BaseModel):
    hotel_id: int
    check_in: date
    check_out: date
    guests: int = Field(ge=1, le=20)


class StayPart(BaseModel):
    hotel: str
    room_type: str
    check_in: date
    check_out: date
    nights: int = Field(gt=0)
    price_usd: Decimal = Field(ge=0)


class GuestRequestInput(BaseModel):
    search: SearchDetails
    parts: list[StayPart] = Field(min_length=1, max_length=2)
    guest_name: str = Field(min_length=2, max_length=150)
    guest_email: EmailStr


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
# Retrieve active hotels
# --------------------------------------------------

@app.get("/hotels")
def get_hotels():
    try:
        hotels = supabase_get(
            "hotels",
            {
                "select": "id,name,location,description,image_url",
                "active": "eq.true",
            }
        )

        # Add the QloApps demonstration hotel.
        qloapps_hotel = {
            "id": 2,
            "name": "SplitStay Grand Hotel",
            "location": "228 Park Ave S",
            "description": (
                "A demonstration hotel powered by QloApps."
            ),
            "image_url": None,
        }

        hotels.append(qloapps_hotel)

        return {"hotels": hotels}

    except HTTPException:
        raise

    except Exception as error:
        logger.exception("Hotels retrieval failed")

        raise HTTPException(
            status_code=500,
            detail="Could not retrieve hotels."
        ) from error


# --------------------------------------------------
# Retrieve active room types
# --------------------------------------------------

@app.get("/room-types")
def get_room_types(
    hotel_id: int = Query(..., gt=0)
):

    # QloApps hotel
    if hotel_id == 2:
        return get_qloapps_room_types(hotel_id)

    # Existing Supabase hotels
    try:
        room_types = supabase_get(
            "room_types",
            {
                "select": "id,hotel_id,name,description,image_url,max_guests",
                "hotel_id": f"eq.{hotel_id}",
                "active": "eq.true",
            }
        )

        return {"room_types": room_types}

    except HTTPException:
        raise

    except Exception as error:
        logger.exception("Room types retrieval failed")

        raise HTTPException(
            status_code=500,
            detail="Could not retrieve room types."
        ) from error


# --------------------------------------------------
# Save guest request and stay segments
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

        hotels = supabase_get(
            "hotels",
            {
                "select": "id,name",
                "active": "eq.true",
            }
        )

        hotel_lookup = {
            hotel["name"]: hotel
            for hotel in hotels
        }

        segments = []
        total = Decimal("0")

        for index, part in enumerate(data.parts, start=1):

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

            hotel = hotel_lookup.get(part.hotel)

            if not hotel:
                raise HTTPException(
                    status_code=400,
                    detail="A selected hotel is unavailable."
                )

            room_types = supabase_get(
                "room_types",
                {
                    "select": "id,name",
                    "hotel_id": f"eq.{hotel['id']}",
                    "name": f"eq.{part.room_type}",
                    "active": "eq.true",
                }
            )

            if not room_types:
                raise HTTPException(
                    status_code=400,
                    detail="A selected room type is unavailable."
                )

            total += part.price_usd

            segments.append({
                "hotel_id": hotel["id"],
                "room_type_id": room_types[0]["id"],
                "hotel_name": hotel["name"],
                "room_type_name": room_types[0]["name"],
                "check_in": part.check_in.isoformat(),
                "check_out": part.check_out.isoformat(),
                "nights": part.nights,
                "price": str(part.price_usd),
                "segment_order": index,
            })

        if data.parts[0].check_in != search.check_in:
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

        for index in range(1, len(data.parts)):
            if (
                data.parts[index - 1].check_out
                != data.parts[index].check_in
            ):
                raise HTTPException(
                    status_code=400,
                    detail="Stay segments must be consecutive."
                )

        reference = (
            "SS-" + secrets.token_hex(5).upper()
        )

        result = supabase_rpc(
            "create_guest_request",
            {
                "p_reference": reference,
                "p_guest_name": data.guest_name.strip(),
                "p_guest_email": str(data.guest_email),
                "p_check_in": search.check_in.isoformat(),
                "p_check_out": search.check_out.isoformat(),
                "p_guests": search.guests,
                "p_estimated_total": str(total),
                "p_segments": segments,
            }
        )

        return {
            "message": (
                "Your guest request has been saved successfully."
            ),
            "request": result,
            "estimated_total": str(total),
            "booking_confirmed": False,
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
                    "in.(" + ",".join(request_ids) + ")"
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
    hotel_id: int = Query(2, gt=0),
    check_in: date = Query(...),
    check_out: date = Query(...),
    adults: int = Query(1, ge=1),
    children: int = Query(0, ge=0),
):
    return search_availability(
        hotel_id=hotel_id,
        check_in=check_in,
        check_out=check_out,
        adults=adults,
        children=children,
    )
