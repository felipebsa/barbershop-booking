"""A semana do dono: quem vem, horários avulsos e reservas feitas por ele."""
from datetime import date, timedelta

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import delete, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

import booking
from database import get_db
from models.reservation import Reservation, Status
from models.schedule import DayOff
from models.slot import Kind, Slot
from routes.auth import get_current_user
from schedule import get_schedule, local, monday, now, sync, week_bounds
from schemas.reservation import SchemaAttendance, SchemaCancel, SchemaMove, SchemaOwnerBooking
from schemas.schedule import SchemaDayOffResponse, SchemaSlot

router = APIRouter(prefix="/api/admin", dependencies=[Depends(get_current_user)])


@router.get("/week")
def week(start: date | None = None, db: Session = Depends(get_db)):
    start = start or local(now()).date()
    begin, end = week_bounds(start)
    rows = db.execute(
        select(Slot, Reservation)
        .outerjoin(Reservation, Slot.reservation_id == Reservation.id)
        .where(Slot.start_at >= begin, Slot.start_at < end)
        .order_by(Slot.start_at)
    ).all()
    first = monday(start)
    days_off = db.scalars(
        select(DayOff).where(DayOff.start_date <= first + timedelta(days=6), DayOff.end_date >= first)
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
                    "price_cents": r.price_cents,
                    "start": local(r.start_at),
                    "end": local(r.end_at),
                    "paid": r.paid_at is not None,
                },
            }
            for slot, r in rows
        ],
        "days_off": [SchemaDayOffResponse.model_validate(d) for d in days_off],
        "refunds_pending": [
            {"nickname": r.nickname, "price_cents": r.price_cents, "start": local(r.start_at)}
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
    failed = booking.book_by_owner(db, data.service_id, data.start, data.nickname, data.weeks, data.phone)
    return {"failed": failed}


@router.post("/reservations/{code}/move", status_code=204)
def move(code: str, data: SchemaMove, db: Session = Depends(get_db)) -> None:
    booking.move_by_owner(db, code, data.start)


@router.post("/reservations/{code}/cancel")
def cancel(code: str, data: SchemaCancel, db: Session = Depends(get_db)):
    return {"status": booking.cancel_by_owner(db, code, data.refund).status}


@router.post("/reservations/{code}/attendance", status_code=204)
def attendance(code: str, data: SchemaAttendance, db: Session = Depends(get_db)) -> None:
    booking.mark_attendance(db, code, data.came)
