import secrets
from datetime import datetime, time, timedelta, timezone

from app.schemas.stays import BookingRequest, BookingRequestIn, Decision
from app.services.availability_engine import PartialBookingError, StayInventory, stay_nights
from app.services.combination_engine import find_stays
from app.services.outbox import HOTEL_ADDRESS, Outbox, describe_stay

HOTEL_TIME = timezone(timedelta(hours=3), "EAT")
OPENS, CLOSES = time(6), time(23)
REPLY_WINDOW = timedelta(hours=2)


class RequestError(Exception):
    def __init__(self, status_code: int, message: str) -> None:
        super().__init__(message)
        self.status_code = status_code


def reply_deadline(sent_at: datetime) -> datetime:
    """Two hours of reservation team time, counted only while the team is working."""
    clock = sent_at.astimezone(HOTEL_TIME)
    remaining = REPLY_WINDOW
    while True:
        opens = datetime.combine(clock.date(), OPENS, HOTEL_TIME)
        closes = datetime.combine(clock.date(), CLOSES, HOTEL_TIME)
        start = max(clock, opens)
        if start + remaining <= closes:
            return start + remaining
        remaining -= max(closes - start, timedelta())
        clock = opens + timedelta(days=1)


class RequestBook:
    def __init__(self) -> None:
        self._requests: dict[str, BookingRequest] = {}

    def all(self) -> list[BookingRequest]:
        return list(reversed(self._requests.values()))

    def create(
        self, incoming: BookingRequestIn, inventory: StayInventory, outbox: Outbox
    ) -> BookingRequest:
        option = next(
            (o for o in find_stays(incoming.search, inventory.for_search(incoming.search)) if o.parts == incoming.parts), None
        )
        if option is None:
            raise RequestError(409, "That option is no longer available. Please search again.")
        if len(option.parts) > 1 and not incoming.accepts_move:
            raise RequestError(422, "Please tick the box to accept the room move.")

        request = BookingRequest(
            reference=f"SS-{secrets.token_hex(3).upper()}",
            status="pending",
            guest_name=incoming.guest_name,
            guest_phone=incoming.guest_phone,
            guest_email=incoming.guest_email,
            guests=incoming.search.guests,
            option=option,
            reply_by=reply_deadline(datetime.now(HOTEL_TIME)),
        )
        self._requests[request.reference] = request
        outbox.save(
            HOTEL_ADDRESS,
            f"New split-stay request {request.reference}",
            f"Guest: {request.guest_name} <{request.guest_email}>, {request.guest_phone}\n\n{describe_stay(request)}\n\n"
            f"Please answer by {request.reply_by:%d %b %H:%M} Zanzibar time on the staff page.",
        )
        outbox.save(
            request.guest_email,
            f"We have your request {request.reference}",
            f"Dear {request.guest_name},\n\nThis is not yet a confirmed booking. You will get an "
            f"answer by {request.reply_by:%d %b %H:%M} Zanzibar time.\n\n{describe_stay(request)}",
        )
        if inventory.creates_bookings:
            return self.decide(request.reference, Decision(decision="accept"), inventory, outbox)
        return request

    def decide(
        self, reference: str, decision: Decision, inventory: StayInventory, outbox: Outbox
    ) -> BookingRequest:
        request = self._requests.get(reference)
        if request is None:
            raise RequestError(404, "Request not found.")
        if request.status != "pending":
            raise RequestError(409, f"This request is already {request.status}.")

        if decision.decision == "accept":
            stays = [
                (part.hotel_id, part.room_type, stay_nights(part.check_in, part.check_out))
                for part in request.option.parts
            ]
            if not inventory.hold(stays):
                raise RequestError(409, "A room has been taken. Decline this request.")
            try:
                created = inventory.create_bookings(request)
            except PartialBookingError as error:
                request.status = "attention"
                request.note = (
                    f"{error} Already created: {'; '.join(error.created)}. "
                    f"Cancel those in {inventory.source_name} and contact the guest."
                )
                return request
            request.status = "accepted"
            if created:
                request.note = f"Created in {inventory.source_name}: {'; '.join(created)}."
            news = "Your stay is available. TEST MODE: your payment link would appear here."
        else:
            request.status = "declined"
            news = "Sorry, we cannot offer this stay. You have not been charged."

        outbox.save(
            request.guest_email,
            f"Request {reference} {request.status}",
            f"Dear {request.guest_name},\n\n{news}\n\n{describe_stay(request)}",
        )
        return request


_book = RequestBook()


def get_request_book() -> RequestBook:
    return _book