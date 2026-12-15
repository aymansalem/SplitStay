from datetime import date, datetime
from typing import Literal, Self

from pydantic import BaseModel, Field, model_validator

from app.schemas.availability import MAX_STAY_NIGHTS


class StayDates(BaseModel):
    check_in: date
    check_out: date

    @model_validator(mode="after")
    def check_dates(self) -> Self:
        if not 1 <= (self.check_out - self.check_in).days <= MAX_STAY_NIGHTS:
            raise ValueError(f"stay must be between 1 and {MAX_STAY_NIGHTS} nights")
        return self


class StaySearch(StayDates):
    hotel_id: int
    guests: int = Field(ge=1, le=20)


class StayPart(StayDates):
    hotel_id: int
    hotel: str
    room_type: str
    nights: int
    price_usd: int


class StayOption(BaseModel):
    kind: Literal["full", "same_hotel", "nearby_hotel"]
    total_usd: int
    parts: list[StayPart]


class HotelSummary(BaseModel):
    id: int
    name: str


class BookingRequestIn(BaseModel):
    search: StaySearch
    parts: list[StayPart] = Field(min_length=1, max_length=2)
    guest_name: str = Field(min_length=2, max_length=80, pattern=r"^[^\r\n]+$")
    guest_email: str = Field(max_length=120, pattern=r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$")
    accepts_move: bool = False


class BookingRequest(BaseModel):
    reference: str
    status: Literal["pending", "accepted", "declined"]
    guest_name: str
    guest_email: str
    guests: int
    option: StayOption
    reply_by: datetime


class Decision(BaseModel):
    decision: Literal["accept", "decline"]
