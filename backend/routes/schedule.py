"""Ajustes que o dono faz: dias, horários, almoço, intervalo, folgas e semanas visíveis."""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from database import get_db
from models.schedule import DayOff, WorkDay
from routes.auth import get_current_user
from schedule import bookings_outside, clear_free, day_periods, get_schedule, local, sync, today
from schemas.schedule import (
    SchemaDayOff,
    SchemaDayOffResponse,
    SchemaOutside,
    SchemaSchedule,
    SchemaScheduleResponse,
)

router = APIRouter(prefix="/api/admin", dependencies=[Depends(get_current_user)])

WEEKDAYS = ["Segunda", "Terça", "Quarta", "Quinta", "Sexta", "Sábado", "Domingo"]


def new_outside(db: Session, before: set[str]) -> list[SchemaOutside]:
    """Só o que esta mudança deixou de fora, para o dono saber quem avisar."""
    return [
        SchemaOutside(nickname=r.nickname, phone=r.phone, start=local(r.start_at))
        for r in bookings_outside(db)
        if r.code not in before
    ]


@router.get("/schedule")
def show(db: Session = Depends(get_db)) -> SchemaScheduleResponse:
    schedule = get_schedule(db)
    return SchemaScheduleResponse(
        slot_minutes=schedule.slot_minutes,
        weeks_visible=schedule.weeks_visible,
        lunch_start=schedule.lunch_start,
        lunch_end=schedule.lunch_end,
        days=db.scalars(select(WorkDay).order_by(WorkDay.weekday)).all(),
        days_off=db.scalars(
            select(DayOff).where(DayOff.end_date >= today()).order_by(DayOff.start_date)
        ).all(),
    )


@router.put("/schedule")
def update(data: SchemaSchedule, db: Session = Depends(get_db)) -> list[SchemaOutside]:
    if [day.weekday for day in sorted(data.days, key=lambda d: d.weekday)] != list(range(7)):
        raise HTTPException(422, "Envie os sete dias da semana.")
    if (data.lunch_start is None) != (data.lunch_end is None):
        raise HTTPException(422, "Preencha o começo e o fim do almoço.")
    if data.lunch_start and data.lunch_end <= data.lunch_start:
        raise HTTPException(422, "O almoço precisa terminar depois de começar.")

    before = {r.code for r in bookings_outside(db)}
    schedule = get_schedule(db)
    schedule.slot_minutes = data.slot_minutes
    schedule.weeks_visible = data.weeks_visible
    schedule.lunch_start = data.lunch_start
    schedule.lunch_end = data.lunch_end
    for day in data.days:
        name = WEEKDAYS[day.weekday]
        if day.closes <= day.opens:
            raise HTTPException(422, f"{name}: o fim precisa ser depois do começo.")
        row = db.get_one(WorkDay, day.weekday)
        row.works, row.opens, row.closes = day.works, day.opens, day.closes
        if day.works and not day_periods(today(), row, schedule):
            raise HTTPException(422, f"{name}: não cabe nenhum horário. Confira o começo, o fim e o almoço.")
    db.commit()
    sync(db)
    return new_outside(db, before)


@router.post("/days-off", status_code=201)
def add_day_off(data: SchemaDayOff, db: Session = Depends(get_db)) -> list[SchemaOutside]:
    if data.end_date < today():
        raise HTTPException(422, "Esse dia já passou.")
    clash = select(DayOff).where(
        DayOff.start_date <= data.end_date, DayOff.end_date >= data.start_date
    )
    if db.scalar(clash.limit(1)):
        raise HTTPException(409, "Já existe uma folga nesses dias.")
    before = {r.code for r in bookings_outside(db)}
    db.add(DayOff(start_date=data.start_date, end_date=data.end_date))
    clear_free(db, data.start_date, data.end_date)
    db.commit()
    sync(db)
    return new_outside(db, before)


@router.delete("/days-off/{day_off_id}", status_code=204)
def remove_day_off(day_off_id: int, db: Session = Depends(get_db)) -> None:
    day_off = db.get(DayOff, day_off_id)
    if not day_off:
        raise HTTPException(404, "Folga não encontrada.")
    db.delete(day_off)
    db.commit()
    sync(db)
