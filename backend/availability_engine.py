from datetime import date, timedelta
from decimal import Decimal, InvalidOperation


def parse_date(value):
    """Convert a QloApps date value into a Python date."""
    if isinstance(value, date):
        return value

    return date.fromisoformat(str(value)[:10])


def normalize_availability(
    availability,
    hotel,
    room_types,
    check_in,
    check_out,
    adults,
    children,
):
    """
    Convert QloApps date intervals into individual nightly records.

    Each night contains the available room types, inventory,
    occupancy limits, tax-inclusive prices and currency.
    """

    check_in = parse_date(check_in)
    check_out = parse_date(check_out)

    if check_out <= check_in:
        raise ValueError("Check-out must be after check-in.")

    daily_records = availability.get("daily_availability")

    if not isinstance(daily_records, list) or not daily_records:
        raise ValueError(
            f"QloApps returned no availability for hotel {hotel['id']}."
        )

    room_lookup = {}

    for room in room_types:
        if not room.get("active", True):
            continue

        room_id = int(room["id"])

        max_adults = room.get("max_adults")
        max_children = room.get("max_children")
        max_occupancy = room.get(
            "max_occupancy",
            room.get("max_guests"),
        )

        suitable = True

        if max_adults is not None and adults > int(max_adults):
            suitable = False

        if max_children is not None and children > int(max_children):
            suitable = False

        if (
            max_occupancy is not None
            and adults + children > int(max_occupancy)
        ):
            suitable = False

        room_lookup[str(room_id)] = {
            "room_type_id": room_id,
            "room_type_name": room["name"],
            "hotel_id": int(hotel["id"]),
            "hotel_name": hotel["name"],
            "image_url": room.get("image_url"),
            "max_adults": max_adults,
            "max_children": max_children,
            "max_occupancy": max_occupancy,
            "suitable_for_guests": suitable,
        }

    normalized_nights = []
    current_date = check_in

    while current_date < check_out:

        matching_records = []

        for record in daily_records:
            try:
                record_start = parse_date(record["date_from"])
                record_end = parse_date(record["date_to"])
            except (KeyError, ValueError, TypeError):
                continue

            # QloApps intervals use an exclusive end date.
            if record_start <= current_date < record_end:
                matching_records.append(record)

        if len(matching_records) != 1:
            raise ValueError(
                "QloApps availability is incomplete or ambiguous "
                f"for hotel {hotel['id']} on {current_date}."
            )

        record = matching_records[0]

        currency = str(record.get("currency") or "").upper()

        if not currency:
            raise ValueError(
                f"Missing currency for hotel {hotel['id']} "
                f"on {current_date}."
            )

        available_by_room = {}

        for item in record.get("room_types", []):
            room_id = str(item.get("room_type_id"))

            if room_id not in room_lookup:
                continue

            try:
                available_rooms = int(item.get("available_rooms", 0))
            except (ValueError, TypeError):
                available_rooms = 0

            if available_rooms < 0:
                available_rooms = 0

            raw_price = item.get("price_with_tax")
            nightly_price = None

            if raw_price is not None:
                try:
                    nightly_price = Decimal(str(raw_price))
                except (InvalidOperation, ValueError, TypeError):
                    nightly_price = None

                if (
                    nightly_price is not None
                    and (
                        not nightly_price.is_finite()
                        or nightly_price < 0
                    )
                ):
                    nightly_price = None

            available_by_room[room_id] = {
                **room_lookup[room_id],
                "available_rooms": available_rooms,
                "nightly_price": nightly_price,
                "currency": currency,
                "available": (
                    available_rooms >= 1
                    and room_lookup[room_id]["suitable_for_guests"]
                    and nightly_price is not None
                ),
            }

        # Include every active room type, even when QloApps
        # reports no available inventory for that room type.
        night_rooms = []

        for room_id, room in room_lookup.items():
            night_rooms.append(
                available_by_room.get(
                    room_id,
                    {
                        **room,
                        "available_rooms": 0,
                        "nightly_price": None,
                        "currency": currency,
                        "available": False,
                    },
                )
            )

        normalized_nights.append({
            "date": current_date.isoformat(),
            "hotel_id": int(hotel["id"]),
            "hotel_name": hotel["name"],
            "currency": currency,
            "rooms": night_rooms,
        })

        current_date += timedelta(days=1)

    currencies = {
        night["currency"]
        for night in normalized_nights
    }

    if len(currencies) != 1:
        raise ValueError(
            f"Hotel {hotel['id']} returned inconsistent currencies."
        )

    return {
        "hotel_id": int(hotel["id"]),
        "hotel_name": hotel["name"],
        "check_in": check_in.isoformat(),
        "check_out": check_out.isoformat(),
        "adults": adults,
        "children": children,
        "nights": len(normalized_nights),
        "currency": next(iter(currencies)),
        "daily_availability": normalized_nights,
    }


def build_nightly_candidates(normalized_hotels):
    """
    Build a date-indexed inventory of suitable available rooms
    across all hotels.
    """

    candidates_by_date = {}

    for hotel_data in normalized_hotels:

        for night in hotel_data["daily_availability"]:

            night_date = night["date"]

            candidates_by_date.setdefault(
                night_date, []
            )

            for room in night["rooms"]:

                if not room["available"]:
                    continue

                candidates_by_date[night_date].append({
                    "date": night_date,
                    "hotel_id": room["hotel_id"],
                    "hotel_name": room["hotel_name"],
                    "room_type_id": room["room_type_id"],
                    "room_type_name": room["room_type_name"],
                    "image_url": room["image_url"],
                    "available_rooms": room["available_rooms"],
                    "nightly_price": room["nightly_price"],
                    "currency": room["currency"],
                    "max_adults": room["max_adults"],
                    "max_children": room["max_children"],
                    "max_occupancy": room["max_occupancy"],
                })

    for night_date in candidates_by_date:
        candidates_by_date[night_date].sort(
            key=lambda item: (
                item["nightly_price"],
                item["hotel_id"],
                item["room_type_id"],
            )
        )

    return candidates_by_date


def find_stay_combinations(
    candidates_by_date,
    check_in,
    check_out,
    max_segments=None,
    max_options=500,
):
    """
    Find complete consecutive stays using dynamic programming.

    Supports:
      - One room type for the entire stay.
      - Multiple room types within one hotel.
      - Combinations across different hotels.

    Prioritization:
      1. Fewer room changes.
      2. Same-hotel combinations before cross-hotel combinations.
      3. Lowest total price.

    Each segment represents one hotel and one room type.
    """

    check_in = parse_date(check_in)
    check_out = parse_date(check_out)

    if check_out <= check_in:
        raise ValueError("Check-out must be after check-in.")

    dates = []
    current = check_in

    while current < check_out:
        dates.append(current.isoformat())
        current += timedelta(days=1)

    total_nights = len(dates)

    if max_segments is None:
        max_segments = total_nights

    if max_segments < 1:
        raise ValueError("max_segments must be at least 1.")

    if max_options < 1:
        raise ValueError("max_options must be at least 1.")

    # Index nightly candidates by hotel and room type.
    nightly_lookup = {}

    for night_date in dates:

        nightly_lookup[night_date] = {}

        for candidate in candidates_by_date.get(night_date, []):

            key = (
                int(candidate["hotel_id"]),
                int(candidate["room_type_id"]),
            )

            nightly_lookup[night_date][key] = candidate

    # Dynamic programming:
    # dp[position] contains the best partial paths reaching
    # that position, grouped by equivalent future search states.
    #
    # Each state retains up to max_options paths. Paths sharing
    # a state have identical future possibilities, so retaining
    # the cheapest paths is sufficient for the requested ranking.

    dp = [
        {}
        for _ in range(total_nights + 1)
    ]

    # State:
    # (last_room_key, currency, hotel_ids, segment_count)
    #
    # Path:
    # (segments, total_price)

    dp[0][(None, None, tuple(), 0)] = [
        ([], Decimal("0.00"))
    ]

    def insert_path(position, state, segments, total_price):

        paths = dp[position].setdefault(state, [])

        paths.append((segments, total_price))

        paths.sort(
            key=lambda item: (
                item[1],
                len(item[0]),
            )
        )

        if len(paths) > max_options:
            del paths[max_options:]

    for position in range(total_nights):

        if not dp[position]:
            continue

        current_date = dates[position]

        candidates = list(
            nightly_lookup[current_date].values()
        )

        candidates.sort(
            key=lambda item: (
                item["nightly_price"],
                item["hotel_id"],
                item["room_type_id"],
            )
        )

        for state, paths in list(dp[position].items()):

            previous_key, currency, hotel_ids, segment_count = state

            if segment_count >= max_segments:
                continue

            for candidate in candidates:

                key = (
                    int(candidate["hotel_id"]),
                    int(candidate["room_type_id"]),
                )

                # The same room type must be merged into
                # the previous segment, not duplicated.
                if key == previous_key:
                    continue

                candidate_currency = candidate["currency"]

                if (
                    currency is not None
                    and candidate_currency != currency
                ):
                    continue

                # Extend this room type across consecutive
                # nights while it remains genuinely available.
                segment_price = Decimal("0.00")

                segment_end = position

                while segment_end < total_nights:

                    night_date = dates[segment_end]

                    available_candidate = nightly_lookup[
                        night_date
                    ].get(key)

                    if available_candidate is None:
                        break

                    if (
                        available_candidate["currency"]
                        != candidate_currency
                    ):
                        break

                    nightly_price = available_candidate.get(
                        "nightly_price"
                    )

                    if nightly_price is None:
                        break

                    nightly_price = Decimal(str(nightly_price))

                    if (
                        not nightly_price.is_finite()
                        or nightly_price < 0
                    ):
                        break

                    segment_price += nightly_price

                    segment_end += 1

                    segment = {
                        "hotel_id": int(candidate["hotel_id"]),
                        "hotel_name": candidate["hotel_name"],
                        "room_type_id": int(candidate["room_type_id"]),
                        "room_type_name": candidate["room_type_name"],
                        "image_url": candidate.get("image_url"),
                        "check_in": current_date,
                        "check_out": (
                            parse_date(dates[segment_end - 1])
                            + timedelta(days=1)
                        ).isoformat(),
                        "nights": segment_end - position,
                        "price": segment_price.quantize(
                            Decimal("0.01")
                        ),
                        "currency": candidate_currency,
                    }

                    updated_hotel_ids = tuple(
                        sorted(
                            set(hotel_ids)
                            | {int(candidate["hotel_id"])}
                        )
                    )

                    updated_segment_count = segment_count + 1

                    new_state = (
                        key,
                        candidate_currency,
                        updated_hotel_ids,
                        updated_segment_count,
                    )

                    for previous_segments, previous_price in paths:

                        new_segments = (
                            previous_segments + [segment]
                        )

                        new_total = (
                            previous_price + segment_price
                        ).quantize(Decimal("0.01"))

                        insert_path(
                            segment_end,
                            new_state,
                            new_segments,
                            new_total,
                        )

    # Collect all complete stays.
    combinations = []

    for state, paths in dp[total_nights].items():

        _, currency, hotel_ids, segment_count = state

        combination_type = (
            "same_hotel"
            if len(hotel_ids) == 1
            else "cross_hotel"
        )

        for segments, total_price in paths:

            combinations.append({
                "combination_type": combination_type,
                "check_in": check_in.isoformat(),
                "check_out": check_out.isoformat(),
                "nights": total_nights,
                "segments": segments,
                "segment_count": segment_count,
                "currency": currency,
                "total_price": total_price.quantize(
                    Decimal("0.01")
                ),
            })

    # Fewer changes first, then same-hotel options,
    # then price.
    combinations.sort(
        key=lambda option: (
            option["segment_count"],
            0 if option["combination_type"] == "same_hotel" else 1,
            option["total_price"],
        )
    )

    return combinations[:max_options]

