from datetime import date, datetime, time
from typing import Annotated, Literal, Self

from pydantic import AwareDatetime, BaseModel, Field, model_validator


class SchemaWorkDay(BaseModel):
    weekday: Annotated[int, Field(ge=0, le=6)]  # 0 = segunda
    works: bool
    opens: time
    closes: time
    model_config = {"from_attributes": True}


class SchemaSchedule(BaseModel):
    slot_minutes: Literal[30, 45, 60]
    weeks_visible: Annotated[int, Field(ge=1, le=4)]
    lunch_start: time | None
    lunch_end: time | None
    days: list[SchemaWorkDay]


class SchemaDayOff(BaseModel):
    start_date: date
    end_date: date

    @model_validator(mode="after")
    def check_order(self) -> Self:
        if self.end_date < self.start_date:
            raise ValueError("O último dia da folga precisa ser depois do primeiro.")
        return self


class SchemaDayOffResponse(SchemaDayOff):
    id: int
    model_config = {"from_attributes": True}


class SchemaScheduleResponse(SchemaSchedule):
    days_off: list[SchemaDayOffResponse]


class SchemaOutside(BaseModel):
    """Reserva que continua valendo mesmo fora dos novos horários."""

    nickname: str
    phone: str | None
    start: datetime


class SchemaSlot(BaseModel):
    start: AwareDatetime
    open: bool
