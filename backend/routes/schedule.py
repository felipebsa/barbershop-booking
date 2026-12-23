"""Ajustes que o dono faz: a semana padrão, uma data só, folgas e semanas visíveis."""
from datetime import date, timedelta

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from database import get_db
from models.schedule import DayHours, DayOff, WorkDay
from models.slot import Kind, Slot
from routes.agenda import close_slot, open_slot
from routes.auth import get_current_user
from schedule import (
    HORIZON,
    bookings_outside,
    clear_free,
    day_periods,
    get_schedule,
    local,
    midnight,
    now,
    sync,
    today,
)
from schemas.schedule import (
    SchemaDay,
    SchemaDayChange,
    SchemaDayOff,
    SchemaHours,
    SchemaOutside,
    SchemaSchedule,
    SchemaScheduleResponse,
    SchemaSlot,
)

router = APIRouter(prefix="/api/admin", dependencies=[Depends(get_current_user)])

WEEKDAYS = ["Segunda", "Terça", "Quarta", "Quinta", "Sexta", "Sábado", "Domingo"]


def new_outside(db: Session, before: set[str]) -> list[SchemaOutside]:
    """Só o que esta mudança deixou de fora, para o dono saber quem avisar."""
    return [
        SchemaOutside(code=r.code, nickname=r.nickname, phone=r.phone, start=local(r.start_at))
        for r in bookings_outside(db)
        if r.code not in before
    ]


def check_hours(hours: SchemaHours, slot_minutes: int, prefix: str = "") -> None:
    if hours.closes <= hours.opens:
        raise HTTPException(422, f"{prefix}O fim precisa ser depois do começo.")
    if (hours.lunch_start is None) != (hours.lunch_end is None):
        raise HTTPException(422, f"{prefix}Preencha o começo e o fim do almoço.")
    if hours.lunch_start and hours.lunch_end <= hours.lunch_start:
        raise HTTPException(422, f"{prefix}O almoço precisa terminar depois de começar.")
    if not day_periods(today(), hours, slot_minutes):
        raise HTTPException(422, f"{prefix}Não cabe nenhum horário. Confira o começo, o fim e o almoço.")


@router.get("/schedule")
def show(db: Session = Depends(get_db)) -> SchemaScheduleResponse:
    schedule = get_schedule(db)
    return SchemaScheduleResponse(
        slot_minutes=schedule.slot_minutes,
        weeks_visible=schedule.weeks_visible,
        days=db.scalars(select(WorkDay).order_by(WorkDay.weekday)).all(),
        days_off=db.scalars(
            select(DayOff).where(DayOff.end_date >= today()).order_by(DayOff.start_date)
        ).all(),
    )


@router.put("/schedule")
def update(data: SchemaSchedule, db: Session = Depends(get_db)) -> list[SchemaOutside]:
    if sorted(day.weekday for day in data.days) != list(range(7)):
        raise HTTPException(422, "Envie os sete dias da semana.")
    for day in data.days:
        if day.works:
            check_hours(day, data.slot_minutes, f"{WEEKDAYS[day.weekday]}: ")

    before = {r.code for r in bookings_outside(db)}
    schedule = get_schedule(db)
    schedule.slot_minutes = data.slot_minutes
    schedule.weeks_visible = data.weeks_visible
    for day in data.days:
        row = db.get_one(WorkDay, day.weekday)
        row.works = day.works
        if day.works:  # em dia fechado, guarda o horário antigo para quando ele voltar
            for field, value in day.model_dump(exclude={"weekday", "works"}).items():
                setattr(row, field, value)
    db.commit()
    sync(db)
    return new_outside(db, before)


@router.put("/days/{day}")
def change_day(day: date, data: SchemaDay, db: Session = Depends(get_db)) -> SchemaDayChange:
    """Muda uma data só, sem mexer na semana padrão. A resposta traz como desfazer."""
    if day < today():
        raise HTTPException(422, "Esse dia já passou.")
    if day >= today() + timedelta(weeks=HORIZON):
        raise HTTPException(422, "Esse dia ainda está longe demais. Para férias, use Folgas.")
    if data.hours:
        check_hours(data.hours, get_schedule(db).slot_minutes)

    outside = {r.code for r in bookings_outside(db)}
    before = describe_day(db, day)
    remove_from_days_off(db, day, day)
    db.execute(delete(DayHours).where(DayHours.day == day))
    if data.mode == "off":
        db.add(DayOff(start_date=day, end_date=day))
    elif data.hours:
        db.add(DayHours(day=day, **data.hours.model_dump()))
    clear_free(db, day, day)
    db.commit()
    sync(db)
    restore_by_hand(db, [slot for slot in data.by_hand if local(slot.start).date() == day])
    return SchemaDayChange(before=before, outside=new_outside(db, outside))


def describe_day(db: Session, day: date) -> SchemaDay:
    by_hand = db.scalars(
        select(Slot).where(
            Slot.kind != Kind.RULE,
            Slot.reservation_id.is_(None),
            Slot.start_at > now(),
            Slot.start_at >= midnight(day),
            Slot.start_at < midnight(day + timedelta(days=1)),
        )
    )
    slots = [SchemaSlot(start=local(s.start_at), open=s.kind == Kind.EXTRA) for s in by_hand]
    if db.scalar(select(DayOff.id).where(DayOff.start_date <= day, DayOff.end_date >= day).limit(1)):
        return SchemaDay(mode="off", by_hand=slots)
    special = db.get(DayHours, day)
    if special:
        return SchemaDay(mode="hours", hours=SchemaHours.model_validate(special), by_hand=slots)
    return SchemaDay(mode="usual", by_hand=slots)


def restore_by_hand(db: Session, slots: list[SchemaSlot]) -> None:
    for slot in slots:
        if slot.start <= now():
            continue
        try:
            open_slot(db, slot) if slot.open else close_slot(db, slot)
        except HTTPException:
            pass  # alguém reservou nesse meio-tempo, e a reserva vale mais
    db.commit()


def remove_from_days_off(db: Session, first: date, last: date) -> None:
    """Tira os dias de dentro das folgas. Férias de 1 a 10 sem o dia 5 viram 1 a 4 e 6 a 10."""
    one = timedelta(days=1)
    clash = db.scalars(select(DayOff).where(DayOff.start_date <= last, DayOff.end_date >= first)).all()
    for off in clash:
        if off.start_date < first:
            db.add(DayOff(start_date=off.start_date, end_date=first - one))
        if off.end_date > last:
            db.add(DayOff(start_date=last + one, end_date=off.end_date))
        db.delete(off)
    db.flush()


@router.post("/days-off", status_code=201)
def add_day_off(data: SchemaDayOff, db: Session = Depends(get_db)) -> list[SchemaOutside]:
    if data.end_date < today():
        raise HTTPException(422, "Esse dia já passou.")
    before = {r.code for r in bookings_outside(db)}
    remove_from_days_off(db, data.start_date, data.end_date)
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
