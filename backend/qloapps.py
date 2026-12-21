import os
import logging
import time
import threading
import copy
import httpx
import xml.etree.ElementTree as ET

from datetime import date
from fastapi import HTTPException


logger = logging.getLogger(__name__)
# ==================================================
# ROOM TYPE CACHE
# ==================================================

ROOM_TYPES_CACHE_TTL = 600  # 10 minutes

_room_types_cache = {}
_room_types_cache_lock = threading.Lock()

# ==================================================
# QLOAPPS CONFIGURATION
# ==================================================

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


# ==================================================
# XML HELPERS
# ==================================================

def get_text(element, path, default=None):

    if element is None:
        return default

    node = element.find(path)

    if node is None or node.text is None:
        return default

    return node.text.strip()


def get_language_text(element, field, default=""):

    if element is None:
        return default

    node = element.find(f"{field}/language")

    if node is None or node.text is None:
        return default

    return node.text.strip()


def get_number(element, field, default=0):

    value = get_text(element, field)

    if value is None or value == "":
        return default

    try:
        return float(value)
    except (ValueError, TypeError):
        return default


def get_integer(element, field, default=0):

    value = get_text(element, field)

    if value is None or value == "":
        return default

    try:
        return int(float(value))
    except (ValueError, TypeError):
        return default


def get_image_url(base_url, resource, item_id, image_id):

    if not image_id:
        return None

    return (
        f"{base_url}/images/"
        f"{resource}/{item_id}/{image_id}"
    )


def get_http_client():

    base_url, api_key = get_qloapps_config()

    return base_url, httpx.Client(
        auth=(api_key, ""),
        headers={"Accept": "application/xml"},
        timeout=30.0
    )


# ==================================================
# RETRIEVE ALL ACTIVE QLOAPPS HOTELS
# ==================================================

def get_qloapps_hotels():

    base_url, client = get_http_client()

    try:

        response = client.get(
            f"{base_url}/hotels",
            params={"display": "full"}
        )

        response.raise_for_status()

        root = ET.fromstring(response.text)

        hotels = []

        for hotel in root.findall(".//hotel"):

            hotel_id = get_integer(hotel, "id")

            if not hotel_id:
                continue

            active = get_integer(
                hotel,
                "active",
                1
            )

            if active != 1:
                continue

            name = get_language_text(
                hotel,
                "hotel_name",
                f"Hotel {hotel_id}"
            )

            description = get_language_text(
                hotel,
                "description",
                ""
            )

            short_description = get_language_text(
                hotel,
                "short_description",
                ""
            )

            address = get_text(
                hotel,
                "address",
                ""
            )

            city = get_text(
                hotel,
                "city",
                ""
            )

            country = get_text(
                hotel,
                "country",
                ""
            )

            latitude = get_number(
                hotel,
                "latitude",
                None
            )

            longitude = get_number(
                hotel,
                "longitude",
                None
            )

            image_id = get_text(
                hotel,
                "id_default_image"
            )

            image_url = get_image_url(
                base_url,
                "hotels",
                hotel_id,
                image_id
            )

            location_parts = [
                part for part in [
                    address,
                    city,
                    country
                ]
                if part
            ]

            location = ", ".join(location_parts)

            hotels.append({

                "id": hotel_id,

                "name": name,

                "description": description,

                "short_description": short_description,

                "location": location,

                "address": address,

                "city": city,

                "country": country,

                "latitude": latitude,

                "longitude": longitude,

                "phone": get_text(
                    hotel,
                    "phone",
                    ""
                ),

                "email": get_text(
                    hotel,
                    "email",
                    ""
                ),

                "image_url": image_url,

                "active": True
            })

        return {
            "hotels": hotels,
            "total": len(hotels)
        }

    except httpx.HTTPStatusError as error:

        logger.error(
            "QloApps hotels returned HTTP %s",
            error.response.status_code
        )

        raise HTTPException(
            status_code=502,
            detail="QloApps hotels request failed."
        ) from error

    except httpx.RequestError as error:

        logger.exception(
            "Could not connect to QloApps hotels API"
        )

        raise HTTPException(
            status_code=502,
            detail="Could not connect to QloApps."
        ) from error

    except ET.ParseError as error:

        logger.exception(
            "Invalid QloApps hotels XML"
        )

        raise HTTPException(
            status_code=502,
            detail="QloApps returned invalid hotels XML."
        ) from error

    finally:
        client.close()


# ==================================================
# LIVE AVAILABILITY SEARCH
# ==================================================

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
                        room,
                        "id_room_type"
                    ),

                    "name": get_language_text(
                        room,
                        "name"
                    ),

                    "base_price": get_number(
                        room,
                        "base_price"
                    ),

                    "price_with_tax": get_number(
                        room,
                        "base_price_with_tax"
                    ),

                    "available_rooms": len(
                        room.findall(
                            "./rooms/available/room"
                        )
                    )
                })

            daily_results.append({

                "date_from": get_text(
                    daily,
                    "date_from"
                ),

                "date_to": get_text(
                    daily,
                    "date_to"
                ),

                "currency": get_text(
                    daily,
                    "currency"
                ),

                "total_rooms": get_integer(
                    daily,
                    "total_rooms"
                ),

                "total_available_rooms": get_integer(
                    daily,
                    "total_available_rooms"
                ),

                "room_types": room_types
            })

        return {

            "hotel_id": hotel_id,

            "check_in": check_in.isoformat(),

            "check_out": check_out.isoformat(),

            "adults": adults,

            "children": children,

            "daily_availability": daily_results
        }

    except HTTPException:
        raise

    except httpx.HTTPStatusError as error:

        logger.error(
            "QloApps availability returned HTTP %s",
            error.response.status_code
        )

        raise HTTPException(
            status_code=502,
            detail="QloApps availability request failed."
        ) from error

    except httpx.RequestError as error:

        logger.exception(
            "QloApps availability connection failed"
        )

        raise HTTPException(
            status_code=502,
            detail="Could not connect to QloApps."
        ) from error

    except ET.ParseError as error:

        logger.exception(
            "Invalid QloApps availability XML"
        )

        raise HTTPException(
            status_code=502,
            detail="QloApps returned invalid availability XML."
        ) from error

# ==================================================
# RETRIEVE ROOM TYPES FOR ANY HOTEL
# ==================================================

def get_qloapps_room_types(hotel_id: int):

    # --------------------------------------
    # CHECK ROOM TYPE CACHE
    # --------------------------------------

    cache_key = int(hotel_id)
    current_time = time.monotonic()

    with _room_types_cache_lock:

        cached = _room_types_cache.get(cache_key)

        if cached:

            if current_time < cached["expires_at"]:

                logger.debug(
                    "Using cached QloApps room types for hotel %s",
                    hotel_id
                )

                return copy.deepcopy(cached["data"])

            else:

                _room_types_cache.pop(
                    cache_key,
                    None
                )

    # --------------------------------------
    # CACHE MISS — FETCH FROM QLOAPPS
    # --------------------------------------

    base_url, client = get_http_client()



    try:

        response = client.get(
            f"{base_url}/hotel_room_types",
            params={
                "display": "full",
                "filter[id_hotel]": f"[{hotel_id}]"
            }
        )

        response.raise_for_status()

        root = ET.fromstring(response.text)

        room_types = []

        for item in root.findall(".//hotel_room_type"):

            product_id = get_text(
                item,
                "id_product"
            )

            record_id = get_text(
                item,
                "id"
            )

            if not product_id:
                continue

            product_response = client.get(
                f"{base_url}/room_types/{product_id}"
            )

            product_response.raise_for_status()

            product_root = ET.fromstring(
                product_response.text
            )

            product = product_root.find("room_type")

            if product is None:
                continue

            # --------------------------------------
            # ROOM TYPE INFORMATION
            # --------------------------------------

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

            short_description = get_language_text(
                product,
                "description_short",
                ""
            )

            price = get_number(
                product,
                "price"
            )

            # --------------------------------------
            # OCCUPANCY — READ FROM QLOAPPS
            # HOTEL ROOM TYPE RESOURCE
            # --------------------------------------

            base_adults = get_integer(
                item,
                "adults",
                1
            )

            base_children = get_integer(
                item,
                "children",
                0
            )

            max_adults = get_integer(
                item,
                "max_adults",
                base_adults
            )

            max_children = get_integer(
                item,
                "max_children",
                base_children
            )

            max_occupancy = get_integer(
                item,
                "max_guests",
                max_adults + max_children
            )

            # --------------------------------------
            # ROOM IMAGES
            # --------------------------------------

            image_ids = []

            default_image = get_text(
                product,
                "id_default_image"
            )

            if default_image:
                image_ids.append(default_image)

            for image in product.findall(
                "./associations/images/image"
            ):

                image_id = get_text(
                    image,
                    "id"
                )

                if image_id and image_id not in image_ids:
                    image_ids.append(image_id)

            image_urls = [

                get_image_url(
                    base_url,
                    "room_types",
                    product_id,
                    image_id
                )

                for image_id in image_ids
            ]

            image_url = (
                image_urls[0]
                if image_urls
                else None
            )

            # --------------------------------------
            # ROOM TYPE RESPONSE
            # --------------------------------------

            room_types.append({

                "id": int(product_id),

                "hotel_id": hotel_id,

                "hotel_room_type_id": (
                    int(record_id)
                    if record_id
                    else None
                ),

                "name": name,

                "description": description,

                "short_description": short_description,

                "image_url": image_url,

                "images": image_urls,

                # Occupancy
                "base_adults": base_adults,

                "base_children": base_children,

                "max_adults": max_adults,

                "max_children": max_children,

                "max_occupancy": max_occupancy,

                # Backward compatibility
                "adults": base_adults,

                "children": base_children,

                "max_guests": max_occupancy,

                # Pricing
                "price": price,

                "base_price": price,

                # Status
                "active": (
                    get_integer(
                        product,
                        "active",
                        1
                    ) == 1
                )
            })


        result = {
            "hotel_id": hotel_id,
            "room_types": room_types,
            "total": len(room_types)
        }

        with _room_types_cache_lock:

            _room_types_cache[cache_key] = {
                "expires_at": (
                    time.monotonic()
                    + ROOM_TYPES_CACHE_TTL
                ),
                "data": copy.deepcopy(result)
            }

        logger.debug(
            "Cached QloApps room types for hotel %s",
            hotel_id
        )

        return copy.deepcopy(result)

    except httpx.HTTPStatusError as error:

        logger.error(
            "QloApps room types returned HTTP %s",
            error.response.status_code
        )

        raise HTTPException(
            status_code=502,
            detail="QloApps room types request failed."
        ) from error

    except httpx.RequestError as error:

        logger.exception(
            "QloApps room types connection failed"
        )

        raise HTTPException(
            status_code=502,
            detail="Could not connect to QloApps."
        ) from error

    except ET.ParseError as error:

        logger.exception(
            "Invalid QloApps room types XML"
        )

        raise HTTPException(
            status_code=502,
            detail="QloApps returned invalid room types XML."
        ) from error

    finally:
        client.close()
        # ==================================================
# CREATE QLOAPPS BOOKING
# ==================================================

def create_qloapps_booking(
    hotel_id: int,
    first_name: str,
    last_name: str,
    email: str,
    phone: str,
    adults: int,
    children: int,
    segments: list,
):
    """
    Create one QloApps booking containing one or more
    consecutive room-type segments for the same hotel.

    QloApps allocates the physical rooms.
    """

    if not segments:
        raise HTTPException(
            status_code=400,
            detail="At least one booking segment is required."
        )

    # A single QloApps booking belongs to one property.
    for segment in segments:
        if int(segment["hotel_id"]) != int(hotel_id):
            raise HTTPException(
                status_code=400,
                detail="All segments must belong to the same hotel."
            )

    base_url, client = get_http_client()

    try:

        root = ET.Element("qloapps")
        booking = ET.SubElement(root, "booking")

        ET.SubElement(
            booking, "id_property"
        ).text = str(hotel_id)

        # NEW booking, payment still awaiting.
        ET.SubElement(
            booking, "booking_status"
        ).text = "1"

        ET.SubElement(
            booking, "payment_status"
        ).text = "3"

        ET.SubElement(
            booking, "source"
        ).text = "SplitStay"

        associations = ET.SubElement(
            booking, "associations"
        )

        # Guest information.
        customer = ET.SubElement(
            associations, "customer_detail"
        )

        ET.SubElement(
            customer, "firstname"
        ).text = first_name.strip()

        ET.SubElement(
            customer, "lastname"
        ).text = last_name.strip()

        ET.SubElement(
            customer, "email"
        ).text = email.strip()

        ET.SubElement(
            customer, "phone"
        ).text = phone.strip()

        # Unpaid booking.
        price_details = ET.SubElement(
            associations, "price_details"
        )

        ET.SubElement(
            price_details, "total_paid"
        ).text = "0"

        # All stay segments.
        room_types = ET.SubElement(
            associations, "room_types"
        )

        for segment in segments:

            room_type = ET.SubElement(
                room_types, "room_type"
            )

            ET.SubElement(
                room_type, "id_room_type"
            ).text = str(segment["room_type_id"])

            ET.SubElement(
                room_type, "checkin_date"
            ).text = str(segment["check_in"])

            ET.SubElement(
                room_type, "checkout_date"
            ).text = str(segment["check_out"])
            ET.SubElement(
                room_type, "number_of_rooms"
            ).text = "1"

            rooms = ET.SubElement(
                room_type, "rooms"
            )

            room = ET.SubElement(
                rooms, "room"
            )

            ET.SubElement(
                room, "adults"
            ).text = str(adults)

            ET.SubElement(
                room, "child"
            ).text = str(children)

        request_xml = ET.tostring(
            root,
            encoding="utf-8",
            xml_declaration=True,
        )

        response = client.post(
            f"{base_url}/bookings",
            content=request_xml,
            headers={
                "Content-Type": "application/xml",
                "Accept": "application/xml",
            },
        )

        response.raise_for_status()

        response_root = ET.fromstring(
            response.content
        )

        errors = response_root.findall(".//error")

        if errors:
            message = get_text(
                errors[0],
                "message",
                "QloApps rejected the booking."
            )

            raise HTTPException(
                status_code=502,
                detail=message,
            )

        booking_id = get_text(
            response_root,
            ".//booking/id",
        )

        if not booking_id:
            booking_id = get_text(
                response_root,
                ".//id",
            )

        if not booking_id:
            raise HTTPException(
                status_code=502,
                detail=(
                    "QloApps returned a response without "
                    "a booking ID. Check QloApps before retrying."
                ),
            )

        return {
            "booking_id": int(booking_id),
            "hotel_id": hotel_id,
            "status": "CREATED",
            "payment_status": "AWAITING",
        }

    except HTTPException:
        raise

    except httpx.RequestError as error:

        logger.exception(
            "QloApps booking request failed."
        )

        raise HTTPException(
            status_code=502,
            detail=(
                "QloApps connection failed. The booking outcome "
                "may be uncertain. Check QloApps before retrying."
            ),
        ) from error

    except httpx.HTTPStatusError as error:

        logger.error(
            "QloApps booking returned HTTP %s: %s",
            error.response.status_code,
            error.response.text[:1000],
        )

        raise HTTPException(
            status_code=502,
            detail="QloApps rejected the booking request.",
        ) from error

    except ET.ParseError as error:

        logger.exception(
            "Invalid XML returned by QloApps booking endpoint."
        )

        raise HTTPException(
            status_code=502,
            detail="QloApps returned an invalid booking response.",
        ) from error

    finally:
        client.close()
def verify_qloapps_booking(
    booking_id: int,
    hotel_id: int,
    segments: list,
):
    """
    Retrieve a QloApps booking and verify every requested
    room-type/date segment and its actual room allocation.
    """

    base_url, client = get_http_client()

    try:
        response = client.get(
            f"{base_url}/bookings/{booking_id}",
            params={"display": "full"},
        )

        response.raise_for_status()

        root = ET.fromstring(response.content)

        returned_id = (
            get_text(root, ".//booking/id")
            or get_text(root, ".//id")
        )

        if not returned_id or int(returned_id) != int(booking_id):
            raise HTTPException(
                status_code=502,
                detail="QloApps booking ID verification failed.",
            )

        returned_hotel = (
            get_text(root, ".//id_property")
            or get_text(root, ".//id_hotel")
        )

        if not returned_hotel:
            raise HTTPException(
                status_code=502,
                detail="QloApps booking property could not be verified.",
            )

        if int(returned_hotel) != int(hotel_id):
            raise HTTPException(
                status_code=502,
                detail="QloApps returned a different hotel.",
            )

        room_type_records = root.findall(".//room_type")

        if not room_type_records:
            raise HTTPException(
                status_code=502,
                detail="QloApps booking contains no room-type records.",
            )

        allocated_rooms = []
        verified_segments = []

        for segment in segments:

            expected_type = str(segment["room_type_id"])
            expected_checkin = str(segment["check_in"])[:10]
            expected_checkout = str(segment["check_out"])[:10]

            matching_records = []

            for record in room_type_records:

                record_type = (
                    get_text(record, "id_room_type")
                    or get_text(record, "id_product")
                )

                record_checkin = (
                    get_text(record, "checkin_date")
                    or get_text(record, "date_from")
                )

                record_checkout = (
                    get_text(record, "checkout_date")
                    or get_text(record, "date_to")
                )

                if (
                    record_type == expected_type
                    and record_checkin
                    and record_checkout
                    and record_checkin[:10] == expected_checkin
                    and record_checkout[:10] == expected_checkout
                ):
                    matching_records.append(record)

            if len(matching_records) != 1:
                raise HTTPException(
                    status_code=502,
                    detail=(
                        "QloApps booking does not contain exactly "
                        "one matching record for room type "
                        f"{expected_type}, {expected_checkin} "
                        f"to {expected_checkout}."
                    ),
                )

            matching_record = matching_records[0]

            room_records = matching_record.findall(".//room")

            if len(room_records) != 1:
                raise HTTPException(
                    status_code=502,
                    detail=(
                        "QloApps did not allocate exactly one room "
                        "for the requested stay segment."
                    ),
                )

            room = room_records[0]

            room_id = (
                get_text(room, "id_room")
                or get_text(room, "room_id")
            )

            back_order = get_text(
                room,
                "is_back_order",
            )

            try:
                room_id_value = int(room_id)
            except (TypeError, ValueError):
                room_id_value = 0

            if room_id_value <= 0:
                raise HTTPException(
                    status_code=502,
                    detail="QloApps returned a room without an actual room ID.",
                )

            if back_order != "0":
                raise HTTPException(
                    status_code=502,
                    detail=(
                        "QloApps room allocation is not confirmed. "
                        "The room is marked as back order or its "
                        "allocation status is missing."
                    ),
                )

            allocated_room = {
                "room_id": room_id_value,
                "room_type_id": int(expected_type),
                "check_in": expected_checkin,
                "check_out": expected_checkout,
                "is_back_order": 0,
            }

            allocated_rooms.append(allocated_room)

            verified_segments.append({
                "room_type_id": int(expected_type),
                "check_in": expected_checkin,
                "check_out": expected_checkout,
                "verified": True,
            })

        return {
            "verified": True,
            "booking_id": int(booking_id),
            "hotel_id": int(hotel_id),
            "allocated_rooms": allocated_rooms,
            "verified_segments": verified_segments,
        }

    except HTTPException:
        raise

    except (
        httpx.RequestError,
        httpx.HTTPStatusError,
        ET.ParseError,
        ValueError,
    ) as error:

        logger.exception(
            "Could not verify QloApps booking %s",
            booking_id,
        )

        raise HTTPException(
            status_code=502,
            detail=(
                "QloApps booking allocation could not be verified. "
                "Check QloApps before retrying."
            ),
        ) from error

    finally:
        client.close()