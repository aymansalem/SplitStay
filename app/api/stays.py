from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException

from app.config.database import InMemoryInventory, get_inventory
from app.schemas.stays import (
    BookingRequest,
    BookingRequestIn,
    Decision,
    HotelSummary,
    StayOption,
    StaySearch,
)
from app.services.availability_engine import UnknownHotelError
from app.services.combination_engine import find_stays
from app.services.outbox import Outbox, get_outbox
from app.services.request_service import RequestBook, RequestError, get_request_book

router = APIRouter(prefix="/api/v1")

Inventory = Annotated[InMemoryInventory, Depends(get_inventory)]
Book = Annotated[RequestBook, Depends(get_request_book)]
Mail = Annotated[Outbox, Depends(get_outbox)]


@router.get("/hotels")
def hotels(inventory: Inventory) -> list[HotelSummary]:
    return [HotelSummary(id=hotel.id, name=hotel.name) for hotel in inventory.all_hotels()]


@router.post("/stays/search")
def search(query: StaySearch, inventory: Inventory) -> list[StayOption]:
    try:
        return find_stays(query, inventory)
    except UnknownHotelError as error:
        raise HTTPException(404, str(error)) from error


@router.post("/requests", status_code=201)
def create_request(
    incoming: BookingRequestIn, inventory: Inventory, book: Book, outbox: Mail
) -> BookingRequest:
    try:
        return book.create(incoming, inventory, outbox)
    except UnknownHotelError as error:
        raise HTTPException(404, str(error)) from error
    except RequestError as error:
        raise HTTPException(error.status_code, str(error)) from error


@router.get("/requests")
def list_requests(book: Book) -> list[BookingRequest]:
    return book.all()


@router.post("/requests/{reference}/decision")
def decide(
    reference: str, decision: Decision, inventory: Inventory, book: Book, outbox: Mail
) -> BookingRequest:
    try:
        return book.decide(reference, decision, inventory, outbox)
    except RequestError as error:
        raise HTTPException(error.status_code, str(error)) from error
