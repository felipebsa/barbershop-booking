from datetime import datetime
from typing import Annotated

from pydantic import AwareDatetime, BaseModel, Field, StringConstraints

Nickname = Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=40)]


class SchemaHold(BaseModel):
    service_id: int
    start: AwareDatetime


class SchemaNickname(BaseModel):
    nickname: Nickname


class SchemaReservationResponse(BaseModel):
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


class SchemaOwnerBooking(BaseModel):
    service_id: int
    start: AwareDatetime
    nickname: Nickname
    weeks: int = Field(default=1, ge=1, le=12)


class SchemaMove(BaseModel):
    start: AwareDatetime


class SchemaCancel(BaseModel):
    refund: bool = True


class SchemaAttendance(BaseModel):
    came: bool
