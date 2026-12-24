import re
from datetime import datetime
from typing import Annotated, Literal

from pydantic import AfterValidator, AwareDatetime, BaseModel, Field, StringConstraints

Nickname = Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=40, pattern=r"^[^\x00]*$")]


def whatsapp(text: str) -> str:
    """Aceita o número como a pessoa digitar e guarda no formato do WhatsApp: 5511912345678."""
    digits = re.sub(r"\D", "", text).lstrip("0")
    if len(digits) in (12, 13) and digits.startswith("55"):
        digits = digits[2:]
    if not re.fullmatch(r"[1-9]{2}(9\d{8}|[2-5]\d{7})", digits):
        raise ValueError("Confira o WhatsApp: precisa do DDD e do número.")
    return f"55{digits}"


Phone = Annotated[str, StringConstraints(max_length=30), AfterValidator(whatsapp)]


class SchemaHold(BaseModel):
    service_id: int
    start: AwareDatetime


class SchemaCustomer(BaseModel):
    nickname: Nickname
    phone: Phone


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
    can_cancel: bool


class SchemaOwnerBooking(BaseModel):
    service_id: int
    start: AwareDatetime
    nickname: Nickname
    phone: Phone | None = None
    every_weeks: Literal[0, 1, 2] = 0  # 0: só desta vez


class SchemaClient(BaseModel):
    nickname: Nickname
    phone: Phone | None = None


class SchemaClientFound(BaseModel):
    code: str
    nickname: str
    phone: str | None
    service_name: str
    start: datetime
    past: bool
    missed: bool


class SchemaMove(BaseModel):
    start: AwareDatetime


class SchemaChangeServices(BaseModel):
    service_ids: Annotated[list[int], Field(min_length=1, max_length=10)]


class SchemaCancel(BaseModel):
    refund: bool = True


class SchemaAttendance(BaseModel):
    came: bool


class SchemaReminder(BaseModel):
    code: str
    nickname: str
    phone: str | None
    service_name: str
    start: datetime
    sent: bool
