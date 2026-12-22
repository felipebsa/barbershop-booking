from datetime import date, datetime, time
from typing import Annotated

from pydantic import AwareDatetime, BaseModel, Field, StringConstraints

Nickname = Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=40)]


class HoldIn(BaseModel):
    service_id: int
    start: AwareDatetime


class PixIn(BaseModel):
    nickname: Nickname


class LoginIn(BaseModel):
    password: str = Field(max_length=200)


class ServiceIn(BaseModel):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=60)]
    price_cents: int = Field(ge=100, le=1_000_000)
    slots: int = Field(default=1, ge=1, le=8)
    active: bool = True


class ServiceOut(ServiceIn):
    id: int
    model_config = {"from_attributes": True}


Minutes = Annotated[int, Field(ge=10, le=240)]


class OwnerBookingIn(BaseModel):
    service_id: int
    start: AwareDatetime
    nickname: Nickname
    weeks: int = Field(default=1, ge=1, le=12)


class MoveIn(BaseModel):
    start: AwareDatetime


class SlotIn(BaseModel):
    start: AwareDatetime
    open: bool
    minutes: Minutes = 45


class CancelIn(BaseModel):
    refund: bool = True


class FillIn(BaseModel):
    """Troca os horários livres dos dias escolhidos (0 = segunda)."""

    week: date
    weekdays: list[Annotated[int, Field(ge=0, le=6)]] = Field(min_length=1)
    start: time
    end: time
    minutes: Minutes
    break_start: time | None = None
    break_end: time | None = None


class CopyIn(BaseModel):
    week: date
    weeks: int = Field(ge=1, le=12)


class ReservationOut(BaseModel):
    code: str
    status: str
    nickname: str | None
    service_name: str
    price_cents: int
    start: datetime
    end: datetime
    seconds_left: int | None
    pix_code: str | None
    pix_qr: str | None
