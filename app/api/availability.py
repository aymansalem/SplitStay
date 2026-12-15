from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException

from app.config.database import get_inventory
from app.schemas.availability import (
    AvailabilitySearchRequest,
    AvailabilitySearchResponse,
)
from app.services.availability_engine import (
    InventorySource,
    UnknownHotelError,
    search_availability,
)

router = APIRouter(prefix="/api/v1/availability")


@router.post(
    "/search",
    response_model=AvailabilitySearchResponse,
)
def search(
    request: AvailabilitySearchRequest,
    inventory: Annotated[InventorySource, Depends(get_inventory)],
) -> AvailabilitySearchResponse:
    try:
        results = search_availability(request, inventory)

    except UnknownHotelError as error:
        raise HTTPException(404, str(error)) from error

    return AvailabilitySearchResponse(results=results)