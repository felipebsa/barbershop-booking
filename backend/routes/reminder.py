"""Lembretes: quem vem amanhã, para o dono mandar a mensagem pronta no WhatsApp."""
from datetime import timedelta

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

import booking
from database import get_db
from models.reservation import Reservation, Status
from routes.auth import get_current_user
from schedule import local, midnight, now, today
from schemas.reservation import SchemaReminder

router = APIRouter(prefix="/api/admin", dependencies=[Depends(get_current_user)])


@router.get("/reminders")
def tomorrow(db: Session = Depends(get_db)) -> list[SchemaReminder]:
    day = today() + timedelta(days=1)
    rows = db.scalars(
        select(Reservation)
        .where(
            Reservation.status == Status.CONFIRMED,
            Reservation.start_at >= midnight(day),
            Reservation.start_at < midnight(day + timedelta(days=1)),
        )
        .order_by(Reservation.start_at)
    )
    return [
        SchemaReminder(
            code=r.code,
            nickname=r.nickname,
            phone=r.phone,
            service_name=r.service_name,
            start=local(r.start_at),
            sent=r.reminded_at is not None,
        )
        for r in rows
    ]


@router.post("/reservations/{code}/reminded", status_code=204)
def mark_sent(code: str, db: Session = Depends(get_db)) -> None:
    booking.get_locked(db, code).reminded_at = now()
    db.commit()
