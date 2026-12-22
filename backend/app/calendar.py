from datetime import date, datetime, time, timedelta

from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.booking import now
from app.config import settings
from app.models import Slot

DEFAULT_MINUTES = 45


def local(moment: datetime) -> datetime:
    return moment.astimezone(settings.tz)


def monday(day: date) -> date:
    return day - timedelta(days=day.weekday())


def bounds(week: date) -> tuple[datetime, datetime]:
    start = datetime.combine(monday(week), time(), settings.tz)
    end = datetime.combine(monday(week) + timedelta(days=7), time(), settings.tz)
    return start, end


def current_minutes(db: Session) -> int:
    """Duração que o dono usou por último ao abrir horários."""
    last = db.scalar(select(Slot).order_by(Slot.id.desc()).limit(1))
    return round((last.end_at - last.start_at).total_seconds() / 60) if last else DEFAULT_MINUTES


def open_slots(db: Session, periods: list[tuple[datetime, datetime]]) -> None:
    """Abre horários. O que já existe ou se sobrepõe a outro fica como está."""
    for start, end in periods:
        db.execute(insert(Slot).values(start_at=start, end_at=end).on_conflict_do_nothing())


def close_free(db: Session, start: datetime, end: datetime) -> None:
    db.execute(
        delete(Slot).where(
            Slot.start_at >= max(start, now()),
            Slot.start_at < end,
            Slot.reservation_id.is_(None),
        )
    )


def day_bounds(day: date) -> tuple[datetime, datetime]:
    return (
        datetime.combine(day, time(), settings.tz),
        datetime.combine(day + timedelta(days=1), time(), settings.tz),
    )


def fill_week(db: Session, data) -> None:
    step = timedelta(minutes=data.minutes)
    for weekday in sorted(set(data.weekdays)):
        day = monday(data.week) + timedelta(days=weekday)
        at = lambda clock: datetime.combine(day, clock, settings.tz)  # noqa: E731
        pause = (at(data.break_start), at(data.break_end)) if data.break_start and data.break_end else None
        periods = []
        cursor = at(data.start)
        while cursor + step <= at(data.end):
            if pause and cursor < pause[1] and cursor + step > pause[0]:
                cursor = pause[1]  # a tarde recomeça no fim do almoço
                continue
            if cursor > now():
                periods.append((cursor, cursor + step))
            cursor += step
        close_free(db, *day_bounds(day))
        open_slots(db, periods)
    db.commit()


def copy_week(db: Session, week: date, weeks: int) -> None:
    """Deixa as próximas semanas iguais a esta. Horário já reservado nunca é removido."""
    start, end = bounds(week)
    source = db.scalars(select(Slot).where(Slot.start_at >= start, Slot.start_at < end)).all()
    for offset in range(1, weeks + 1):
        # Soma no relógio local, para o horário não andar se voltar o horário de verão.
        shift = timedelta(weeks=offset)
        periods = [(local(s.start_at) + shift, local(s.end_at) + shift) for s in source]
        close_free(db, *bounds(week + shift))
        open_slots(db, [p for p in periods if p[0] > now()])
    db.commit()
