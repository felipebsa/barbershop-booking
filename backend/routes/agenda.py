"""A semana do dono: quem vem, horários avulsos e reservas feitas por ele."""
from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import delete, func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

import booking
import regulars
from database import get_db
from models.regular import Regular
from models.reservation import Reservation, Status
from models.schedule import DayHours, DayOff
from models.slot import Kind, Slot
from routes.auth import get_current_user
from schedule import get_schedule, hours_between, local, monday, now, sync, today, week_bounds
from schemas.reservation import (
    SchemaAttendance,
    SchemaCancel,
    SchemaChangeServices,
    SchemaMove,
    SchemaOwnerBooking,
)
from schemas.schedule import Day, SchemaHours, SchemaSlot

router = APIRouter(prefix="/api/admin", dependencies=[Depends(get_current_user)])


@router.get("/week")
def week(start: Day | None = None, db: Session = Depends(get_db)):
    start = start or local(now()).date()
    begin, end = week_bounds(start)
    rows = db.execute(
        select(Slot, Reservation)
        .outerjoin(Reservation, Slot.reservation_id == Reservation.id)
        .where(Slot.start_at >= begin, Slot.start_at < end)
        .order_by(Slot.start_at)
    ).all()
    first = monday(start)
    last = first + timedelta(days=6)
    days_off = db.scalars(
        select(DayOff).where(DayOff.start_date <= last, DayOff.end_date >= first)
    ).all()
    phones = {r.phone for _, r in rows if r and r.phone}
    missed = dict(
        db.execute(
            select(Reservation.phone, func.count())
            .where(Reservation.phone.in_(phones), Reservation.status == Status.NO_SHOW)
            .group_by(Reservation.phone)
        )
        .tuples()
        .all()
    )
    canceled = db.scalars(
        select(Reservation)
        .where(Reservation.client_canceled_at.is_not(None), Reservation.start_at > now())
        .order_by(Reservation.client_canceled_at.desc())
        .limit(20)
    )
    refunds = db.scalars(select(Reservation).where(Reservation.status == Status.REFUND_PENDING))
    return {
        "week": first,
        "now": local(now()),
        "slot_minutes": get_schedule(db).slot_minutes,
        "slots": [
            {
                "start": local(slot.start_at),
                "end": local(slot.end_at),
                "closed": slot.kind == Kind.CLOSED,
                "reservation": r
                and {
                    "code": r.code,
                    "status": r.status,
                    "nickname": r.nickname,
                    "phone": r.phone,
                    "service_name": r.service_name,
                    "services": r.services,
                    "price_cents": r.price_cents,
                    "start": local(r.start_at),
                    "end": local(r.end_at),
                    "paid": r.paid_at is not None,
                    "due_cents": r.price_cents - r.paid_cents,  # negativo: troco para o cliente
                    "regular_id": r.regular_id,
                    "missed": missed.get(r.phone, 0),
                },
            }
            for slot, r in rows
        ],
        "days": [
            {
                "day": day,
                "mode": "off" if any(d.start_date <= day <= d.end_date for d in days_off)
                else "hours" if isinstance(hours, DayHours)
                else "usual",
                "hours": hours and SchemaHours.model_validate(hours),
            }
            for day, hours in hours_between(db, first, last).items()
        ],
        "canceled_by_client": [
            {"nickname": r.nickname, "start": local(r.start_at), "at": r.client_canceled_at}
            for r in canceled
        ],
        "refunds_pending": [
            {"nickname": r.nickname, "price_cents": r.paid_cents, "start": local(r.start_at)}
            for r in refunds
        ],
    }


@router.put("/slots", status_code=204)
def set_slot(data: SchemaSlot, db: Session = Depends(get_db)) -> None:
    """Abre ou fecha um horário só, sem mexer nos ajustes."""
    if data.start <= now():
        raise HTTPException(409, "Esse horário já passou.")
    if data.open:
        open_slot(db, data)
    else:
        close_slot(db, data)
    db.commit()
    sync(db)


def open_slot(db: Session, data: SchemaSlot) -> None:
    closed = db.execute(delete(Slot).where(Slot.start_at == data.start, Slot.kind == Kind.CLOSED))
    if closed.rowcount:
        return  # se faz parte dos ajustes, a atualização abre de novo
    end = data.start + timedelta(minutes=get_schedule(db).slot_minutes)
    opened = db.execute(
        insert(Slot)
        .values(start_at=data.start, end_at=end, kind=Kind.EXTRA)
        .on_conflict_do_nothing()
    )
    if not opened.rowcount:
        raise HTTPException(409, "Já existe outro horário nesse intervalo.")


def close_slot(db: Session, data: SchemaSlot) -> None:
    free = (Slot.start_at == data.start, Slot.reservation_id.is_(None))
    removed = db.execute(delete(Slot).where(*free, Slot.kind == Kind.EXTRA)).rowcount
    closed = db.execute(update(Slot).where(*free, Slot.kind == Kind.RULE).values(kind=Kind.CLOSED)).rowcount
    if not removed and not closed:
        raise HTTPException(409, "Esse horário tem reserva. Cancele a reserva antes de fechar.")


@router.post("/reservations")
def book(data: SchemaOwnerBooking, db: Session = Depends(get_db)):
    """Marca à mão. Repetindo, devolve as datas que ficaram sem vaga."""
    if data.every_weeks:
        failed = regulars.add(
            db, data.service_id, data.start, data.nickname, data.phone, data.every_weeks
        )
        return {"failed": failed}
    booking.book_by_owner(db, data.service_id, data.start, data.nickname, data.phone)
    return {"failed": []}


@router.get("/regulars")
def list_regulars(db: Session = Depends(get_db)):
    rows = db.scalars(select(Regular).order_by(Regular.nickname))
    return [
        {
            "id": r.id,
            "nickname": r.nickname,
            "weekday": r.next_day.weekday(),
            "starts": r.starts,
            "every_weeks": r.every_weeks,
            "skipped": [d for d in r.skipped if d >= today()],
        }
        for r in rows
    ]


@router.delete("/regulars/{regular_id}", status_code=204)
def stop_regular(regular_id: int, db: Session = Depends(get_db)) -> None:
    regulars.stop(db, regular_id)


@router.post("/reservations/{code}/move", status_code=204)
def move(code: str, data: SchemaMove, db: Session = Depends(get_db)) -> None:
    booking.move_by_owner(db, code, data.start)


@router.post("/reservations/{code}/services")
def change_services(code: str, data: SchemaChangeServices, db: Session = Depends(get_db)):
    return {"fits": booking.change_services(db, code, data.service_ids)}


@router.post("/reservations/{code}/cancel")
def cancel(code: str, data: SchemaCancel, db: Session = Depends(get_db)):
    return {"status": booking.cancel_by_owner(db, code, data.refund).status}


@router.post("/reservations/{code}/restore", status_code=204)
def restore(code: str, db: Session = Depends(get_db)) -> None:
    """Desfaz o cancelamento, se ninguém pegou o horário nesse meio-tempo."""
    booking.restore_by_owner(db, code)


@router.post("/reservations/{code}/attendance", status_code=204)
def attendance(code: str, data: SchemaAttendance, db: Session = Depends(get_db)) -> None:
    booking.mark_attendance(db, code, data.came)
