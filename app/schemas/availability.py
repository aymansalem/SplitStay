from datetime import date
from typing import Literal, Self

from pydantic import BaseModel, Field, model_validator

MAX_STAY_NIGHTS = 60


class AvailabilitySearchRequest(BaseModel):
    check_in: date
    check_out: date
    guests: int = Field(ge=1, le=20)
    hotels: list[int] = Field(min_length=1, max_length=50)
    allow_split_stay: bool = False

    @model_validator(mode="after")
    def check_dates(self) -> Self:
        nights = (self.check_out - self.check_in).days
        if not 1 <= nights <= MAX_STAY_NIGHTS:
            raise ValueError(f"stay must be between 1 and {MAX_STAY_NIGHTS} nights")
        return self


class HotelAvailability(BaseModel):
    hotel: str
    available_nights: int


class AvailabilitySearchResponse(BaseModel):
    status: Literal["success"] = "success"
    results: list[HotelAvailability]
