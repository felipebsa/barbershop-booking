"""Cliente fixo: as reservas dele são criadas sozinhas conforme a agenda avança."""
from datetime import date, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

import booking
from booking import BookingError
from config import settings
from models.regular import Regular
from models.reservation import Reservation, Status
from models.service import Service
from schedule import HORIZON, local, now, sync, today


def add(
    db: Session, service_id: int, start: datetime, nickname: str, phone: str | None, every_weeks: int
) -> list[date]:
    """Marca todas as datas que já existem na agenda. Devolve as que ficaram sem vaga."""
    first = local(start)
    if start <= now():
        raise BookingError("Escolha um horário que ainda não passou.")
    booking.release_abandoned_holds(db)
    if not db.get(Service, service_id):
        raise BookingError("Serviço não encontrado.", 404)
    regular = Regular(
        nickname=nickname,
        phone=phone,
        service_id=service_id,
        starts=first.time(),
        every_weeks=every_weeks,
        next_day=first.date(),
        skipped=[],
    )
    db.add(regular)
    db.flush()
    _fill(db, regular)
    if first.date() in regular.skipped:
        db.rollback()
        raise BookingError("Não há horários livres seguidos suficientes para esse serviço.")
    booked = db.scalar(select(func.count()).where(Reservation.regular_id == regular.id))
    if booked == 1 and regular.skipped:
        # Aberto só naquele dia: repetir marcaria uma vez e falharia em todas as outras.
        db.rollback()
        raise BookingError("Esse horário não se repete na sua agenda. Marque só desta vez ou escolha outro.")
    db.commit()
    return regular.skipped


def extend(db: Session) -> None:
    """Uma volta do relógio: marca as datas que acabaram de entrar na agenda."""
    limit = _limit()
    due = db.scalars(select(Regular.id).where(Regular.next_day <= limit)).all()
    db.rollback()
    for regular_id in due:
        regular = db.scalar(select(Regular).where(Regular.id == regular_id).with_for_update())
        if regular:
            _fill(db, regular)
        db.commit()


def stop(db: Session, regular_id: int) -> None:
    """Para de repetir e solta as datas futuras."""
    regular = db.scalar(select(Regular).where(Regular.id == regular_id).with_for_update())
    if not regular:
        raise BookingError("Esse cliente fixo não existe mais.", 404)
    upcoming = db.scalars(
        select(Reservation)
        .where(
            Reservation.regular_id == regular_id,
            Reservation.status == Status.CONFIRMED,
            Reservation.start_at > now(),
        )
        .order_by(Reservation.id)
        .with_for_update()
    ).all()
    for reservation in upcoming:
        booking.release_slots(db, reservation)
        reservation.status = Status.CANCELED
    db.flush()
    db.delete(regular)
    db.commit()
    sync(db)


def _limit() -> date:
    return today() + timedelta(days=HORIZON * 7 - 1)


def _fill(db: Session, regular: Regular) -> None:
    service = db.get_one(Service, regular.service_id)
    skipped = []
    while regular.next_day <= _limit():
        day = regular.next_day
        # A hora do relógio, para o horário não andar se voltar o horário de verão.
        start = datetime.combine(day, regular.starts, settings.tz)
        slots = booking.lock_free_slots(db, start, service.slots) if start > now() else None
        if slots:
            booking.attach(
                db,
                slots,
                status=Status.CONFIRMED,
                nickname=regular.nickname,
                phone=regular.phone,
                service_name=service.name,
                price_cents=service.price_cents,
                regular_id=regular.id,
            )
        else:
            skipped.append(day)
        regular.next_day = day + timedelta(weeks=regular.every_weeks)
    if skipped:
        regular.skipped = [d for d in regular.skipped if d >= today()] + skipped
