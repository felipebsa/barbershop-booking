from datetime import date, datetime, time
from typing import Annotated, Literal, Self

from pydantic import AwareDatetime, BaseModel, Field, model_validator


# Bem folgado para a agenda, e longe dos extremos em que a conta de datas estoura.
Day = Annotated[date, Field(ge=date(2020, 1, 1), le=date(2100, 1, 1))]


class SchemaHours(BaseModel):
    opens: time
    closes: time
    lunch_start: time | None = None
    lunch_end: time | None = None
    model_config = {"from_attributes": True}


class SchemaWorkDay(SchemaHours):
    weekday: Annotated[int, Field(ge=0, le=6)]  # 0 = segunda
    works: bool


class SchemaSchedule(BaseModel):
    slot_minutes: Literal[30, 45, 60]
    weeks_visible: Annotated[int, Field(ge=1, le=4)]
    days: list[SchemaWorkDay]


class SchemaDayOff(BaseModel):
    start_date: Day
    end_date: Day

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

    code: str
    nickname: str
    phone: str | None
    start: datetime


class SchemaSlot(BaseModel):
    start: AwareDatetime
    open: bool


class SchemaDay(BaseModel):
    """Como fica uma data só. `usual` volta para a semana padrão."""

    mode: Literal["usual", "off", "hours"]
    hours: SchemaHours | None = None
    # O que foi aberto ou fechado à mão no dia. Só é enviado ao desfazer.
    by_hand: Annotated[list[SchemaSlot], Field(max_length=100)] = []

    @model_validator(mode="after")
    def check_hours(self) -> Self:
        if (self.mode == "hours") != (self.hours is not None):
            raise ValueError("Preencha o começo e o fim do dia.")
        return self


class SchemaDayChange(BaseModel):
    before: SchemaDay  # basta mandar de volta para desfazer
    outside: list[SchemaOutside]
