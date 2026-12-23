"""Transforma os ajustes da agenda em horários.

Os horários ficam gravados até HORIZON semanas à frente, mais do que o cliente vê, para o dono
poder marcar cliente fixo com antecedência. Quem já reservou nunca perde o lugar: mudar os
ajustes só mexe em horário livre.
"""
from datetime import date, datetime, time, timedelta, timezone

from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from config import settings
from models.reservation import Reservation, Status
from models.schedule import DayHours, DayOff, Schedule, WorkDay
from models.slot import Kind, Slot

HORIZON = 13
SYNC_LOCK = 7201  # número qualquer, só para duas atualizações não rodarem juntas

Period = tuple[datetime, datetime]


def now() -> datetime:
    return datetime.now(timezone.utc)


def local(moment: datetime) -> datetime:
    return moment.astimezone(settings.tz)


def today() -> date:
    return local(now()).date()


def monday(day: date) -> date:
    return day - timedelta(days=day.weekday())


def midnight(day: date) -> datetime:
    return datetime.combine(day, time(), settings.tz)


def week_bounds(day: date) -> Period:
    return midnight(monday(day)), midnight(monday(day) + timedelta(days=7))


def get_schedule(db: Session) -> Schedule:
    return db.get_one(Schedule, 1)


def visible_until(db: Session) -> datetime:
    return midnight(today() + timedelta(weeks=get_schedule(db).weeks_visible))


def day_periods(day: date, hours: WorkDay | DayHours, slot_minutes: int) -> list[Period]:
    """Os horários de um dia. O que bateria no almoço passa para depois dele."""

    def at(clock: time) -> datetime:
        return datetime.combine(day, clock, settings.tz)

    step = timedelta(minutes=slot_minutes)
    lunch = (at(hours.lunch_start), at(hours.lunch_end)) if hours.lunch_start else None
    periods = []
    cursor = at(hours.opens)
    while cursor + step <= at(hours.closes):
        if lunch and cursor < lunch[1] and cursor + step > lunch[0]:
            cursor = lunch[1]
            continue
        periods.append((cursor, cursor + step))
        cursor += step
    return periods


def hours_between(db: Session, first: date, last: date) -> dict[date, WorkDay | DayHours | None]:
    """O horário que vale em cada dia. Folga vence tudo, e o ajuste de uma data vence a semana padrão."""
    week = {row.weekday: row for row in db.scalars(select(WorkDay))}
    special = {row.day: row for row in db.scalars(select(DayHours).where(DayHours.day.between(first, last)))}
    days_off = db.scalars(
        select(DayOff).where(DayOff.start_date <= last, DayOff.end_date >= first)
    ).all()
    result = {}
    for offset in range((last - first).days + 1):
        day = first + timedelta(days=offset)
        usual = week[day.weekday()]
        if any(d.start_date <= day <= d.end_date for d in days_off):
            result[day] = None
        else:
            result[day] = special.get(day) or (usual if usual.works else None)
    return result


def planned_periods(db: Session) -> set[Period]:
    """Todos os horários que os ajustes pedem, de agora até o fim do horizonte."""
    slot_minutes = get_schedule(db).slot_minutes
    days = hours_between(db, today(), today() + timedelta(days=HORIZON * 7 - 1))
    return {
        period
        for day, hours in days.items()
        if hours
        for period in day_periods(day, hours, slot_minutes)
        if period[0] > now()
    }


def sync(db: Session) -> None:
    """Deixa os horários livres iguais aos ajustes. Pode rodar quantas vezes for preciso.

    Grava sozinha, em uma transação curta: quem chama já precisa ter dado commit.
    """
    db.execute(select(func.pg_advisory_xact_lock(SYNC_LOCK)))
    planned = planned_periods(db)
    # Pula o que alguém está reservando neste instante.
    free = db.execute(
        select(Slot.id, Slot.start_at, Slot.end_at)
        .where(Slot.kind == Kind.RULE, Slot.reservation_id.is_(None), Slot.start_at > now())
        .order_by(Slot.start_at)
        .with_for_update(skip_locked=True)
    ).all()
    leftover = [row.id for row in free if (row.start_at, row.end_at) not in planned]
    if leftover:
        db.execute(delete(Slot).where(Slot.id.in_(leftover)))
    existing = set(db.execute(select(Slot.start_at, Slot.end_at).where(Slot.start_at > now())).tuples())
    missing = sorted(planned - existing)
    if missing:
        # O que se sobrepõe a uma reserva ou a um horário fechado à mão fica de fora.
        db.execute(
            insert(Slot)
            .values([{"start_at": start, "end_at": end, "kind": Kind.RULE} for start, end in missing])
            .on_conflict_do_nothing()
        )
    db.commit()


def clear_free(db: Session, first: date, last: date) -> None:
    """Tira tudo que não tem reserva nesses dias, até o que foi aberto ou fechado à mão."""
    db.execute(
        delete(Slot).where(
            Slot.start_at > now(),
            Slot.start_at >= midnight(first),
            Slot.start_at < midnight(last + timedelta(days=1)),
            Slot.reservation_id.is_(None),
        )
    )


def bookings_outside(db: Session) -> list[Reservation]:
    """Reservas que continuam valendo, mas caíram fora dos ajustes: o dono precisa avisar."""
    planned = sorted(planned_periods(db))
    upcoming = db.scalars(
        select(Reservation)
        .where(Reservation.status == Status.CONFIRMED, Reservation.start_at > now())
        .order_by(Reservation.start_at)
    )
    limit = midnight(today() + timedelta(weeks=HORIZON))
    return [
        r
        for r in upcoming
        if r.start_at < limit and not _covered(r.start_at, r.end_at, planned)
    ]


def _covered(start: datetime, end: datetime, planned: list[Period]) -> bool:
    """Se os horários da agenda cobrem a reserva inteira, mesmo com outro intervalo."""
    for first, last in planned:
        if first <= start < last:
            start = last
        if start >= end:
            return True
    return False
