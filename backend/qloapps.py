import os
import logging
import httpx
import xml.etree.ElementTree as ET

from datetime import date
from fastapi import HTTPException


logger = logging.getLogger(__name__)


# --------------------------------------------------
# QloApps Configuration
# --------------------------------------------------

def get_qloapps_config():
    base_url = os.getenv(
        "QLOAPPS_BASE_URL",
        "http://localhost/qloapps/api"
    ).rstrip("/")

    api_key = os.getenv("QLOAPPS_API_KEY")

    if not api_key:
        raise HTTPException(
            status_code=503,
            detail="QloApps API key is not configured."
        )

    return base_url, api_key


# --------------------------------------------------
# XML Helpers
# --------------------------------------------------

def get_text(element, path, default=None):
    node = element.find(path)

    if node is None or node.text is None:
        return default

    return node.text.strip()


def get_language_text(element, field, default=""):
    """
    Read multilingual QloApps fields such as:
    <name>
        <language id="1">Standard Room</language>
    </name>
    """

    node = element.find(f"{field}/language")

    if node is None or node.text is None:
        return default

    return node.text.strip()


# --------------------------------------------------
# Live Availability Search
# --------------------------------------------------

def search_availability(
    hotel_id: int,
    check_in: date,
    check_out: date,
    adults: int = 1,
    children: int = 0,
):

    if check_out <= check_in:
        raise HTTPException(
            status_code=400,
            detail="Check-out must be after check-in."
        )

    if adults < 1 or children < 0:
        raise HTTPException(
            status_code=400,
            detail="Invalid guest occupancy."
        )

    base_url, api_key = get_qloapps_config()

    request_xml = f"""<?xml version="1.0" encoding="UTF-8"?>
<qloapps>
    <hotel_ari>
        <id_hotel>{hotel_id}</id_hotel>
        <date_from>{check_in.isoformat()}</date_from>
        <date_to>{check_out.isoformat()}</date_to>
        <get_available_rooms>1</get_available_rooms>
        <get_booked_rooms>0</get_booked_rooms>
        <get_partial_available_rooms>0</get_partial_available_rooms>
        <get_unavailable_rooms>0</get_unavailable_rooms>
        <date_wise_breakdown>1</date_wise_breakdown>
        <associations>
            <room_occupancies>
                <room_occupancy>
                    <adults>{adults}</adults>
                    <children>{children}</children>
                </room_occupancy>
            </room_occupancies>
        </associations>
    </hotel_ari>
</qloapps>
"""

    try:
        response = httpx.post(
            f"{base_url}/hotel_ari",
            auth=(api_key, ""),
            content=request_xml,
            headers={
                "Content-Type": "application/xml",
                "Accept": "application/xml",
            },
            timeout=30.0,
        )

        response.raise_for_status()

        root = ET.fromstring(response.text)

        errors = root.findall(".//error")

        if errors:
            message = get_text(
                errors[0],
                "message",
                "QloApps returned an error."
            )

            raise HTTPException(
                status_code=502,
                detail=message
            )

        daily_results = []

        for daily in root.findall(".//hotel_ari"):

            room_types = []

            for room in daily.findall(".//room_type"):

                room_types.append({
                    "room_type_id": get_text(
                        room, "id_room_type"
                    ),
                    "name": get_language_text(
                        room, "name"
                    ),
                    "base_price": float(
                        get_text(room, "base_price", "0")
                    ),
                    "price_with_tax": float(
                        get_text(
                            room,
                            "base_price_with_tax",
                            "0"
                        )
                    ),
                    "available_rooms": len(
                        room.findall(
                            "./rooms/available/room"
                        )
                    ),
                })

            daily_results.append({
                "date_from": get_text(
                    daily, "date_from"
                ),
                "date_to": get_text(
                    daily, "date_to"
                ),
                "currency": get_text(
                    daily, "currency"
                ),
                "total_rooms": int(
                    get_text(daily, "total_rooms", "0")
                ),
                "total_available_rooms": int(
                    get_text(
                        daily,
                        "total_available_rooms",
                        "0"
                    )
                ),
                "room_types": room_types,
            })

        return {
            "hotel_id": hotel_id,
            "check_in": check_in.isoformat(),
            "check_out": check_out.isoformat(),
            "adults": adults,
            "children": children,
            "daily_availability": daily_results,
        }

    except HTTPException:
        raise

    except httpx.HTTPStatusError as error:

        logger.error(
            "QloApps returned HTTP %s",
            error.response.status_code,
        )

        raise HTTPException(
            status_code=502,
            detail="QloApps availability request failed."
        ) from error

    except httpx.RequestError as error:

        logger.exception(
            "QloApps connection failed"
        )

        raise HTTPException(
            status_code=502,
            detail="Could not connect to QloApps."
        ) from error

    except ET.ParseError as error:

        logger.exception(
            "Invalid QloApps XML response"
        )

        raise HTTPException(
            status_code=502,
            detail="QloApps returned invalid XML."
        ) from error


# --------------------------------------------------
# Retrieve QloApps Room Types
# --------------------------------------------------

def get_qloapps_room_types(hotel_id: int):

    base_url, api_key = get_qloapps_config()

    try:
        response = httpx.get(
            f"{base_url}/hotel_room_types",
            params={
                "display": "full",
                "filter[id_hotel]": f"[{hotel_id}]",
            },
            auth=(api_key, ""),
            headers={"Accept": "application/xml"},
            timeout=30.0,
        )

        response.raise_for_status()

        root = ET.fromstring(response.text)

        room_types = []

        for item in root.findall(".//hotel_room_type"):

            product_id = get_text(item, "id_product")
            record_id = get_text(item, "id")

            max_guests = int(
                get_text(item, "max_guests", "1")
            )

            if not product_id:
                continue

            product_response = httpx.get(
                f"{base_url}/room_types/{product_id}",
                auth=(api_key, ""),
                headers={"Accept": "application/xml"},
                timeout=30.0,
            )

            product_response.raise_for_status()

            product_root = ET.fromstring(
                product_response.text
            )

            # QloApps returns:
            # <qloapps>
            #     <room_type>
            #         ...
            #     </room_type>
            # </qloapps>

            product = product_root.find("room_type")

            if product is None:
                continue

            name = get_language_text(
                product,
                "name",
                "Room"
            )

            description = get_language_text(
                product,
                "description",
                ""
            )

            price = float(
                get_text(product, "price", "0")
            )

            room_types.append({
                "id": int(product_id),
                "hotel_id": hotel_id,
                "hotel_room_type_id": int(record_id),
                "name": name,
                "description": description,
                "image_url": None,
                "max_guests": max_guests,
                "price": price,
            })

        return {"room_types": room_types}

    except HTTPException:
        raise

    except httpx.HTTPStatusError as error:

        logger.error(
            "QloApps room types request returned HTTP %s",
            error.response.status_code,
        )

        raise HTTPException(
            status_code=502,
            detail="QloApps room types request failed.",
        ) from error

    except httpx.RequestError as error:

        logger.exception(
            "QloApps room types connection failed"
        )

        raise HTTPException(
            status_code=502,
            detail="Could not connect to QloApps.",
        ) from error

    except ET.ParseError as error:

        logger.exception(
            "Invalid QloApps room types XML"
        )

        raise HTTPException(
            status_code=502,
            detail="QloApps returned invalid room types XML."
        ) from error
