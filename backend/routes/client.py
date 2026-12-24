"""Clientes do dono: procurar pelo nome ou WhatsApp e corrigir os dados de uma reserva."""
import re
import unicodedata

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, or_, select, update
from sqlalchemy.orm import Session

import booking
from database import get_db
from models.regular import Regular
from models.reservation import Reservation, Status
from routes.auth import get_current_user
from schedule import local, now
from schemas.reservation import SchemaClient, SchemaClientFound

router = APIRouter(prefix="/api/admin", dependencies=[Depends(get_current_user)])

ACCENTS = "áàâãäéèêëíìîïóòôõöúùûüç"
PLAIN = "aaaaaeeeeiiiiooooouuuuc"
UPCOMING, PAST = 10, 20


def plain(text: str) -> str:
    """Sem acento e em minúsculas: procurar "ze" acha "Zé"."""
    return "".join(c for c in unicodedata.normalize("NFD", text.lower()) if not unicodedata.combining(c))


@router.get("/clients")
def search(q: str = Query(min_length=2, max_length=40), db: Session = Depends(get_db)) -> list[SchemaClientFound]:
    """Os próximos horários primeiro, depois os que já passaram, do mais novo para o mais antigo."""
    name = func.translate(func.lower(Reservation.nickname), ACCENTS, PLAIN)
    found = [name.contains(plain(q.replace("\0", "").strip()), autoescape=True)]
    digits = re.sub(r"\D", "", q)
    if len(digits) >= 4:
        found.append(Reservation.phone.contains(digits))
    rows = select(Reservation).where(or_(*found), Reservation.status.in_([Status.CONFIRMED, Status.NO_SHOW]))
    upcoming = db.scalars(
        rows.where(Reservation.end_at > now()).order_by(Reservation.start_at).limit(UPCOMING)
    ).all()
    past = db.scalars(
        rows.where(Reservation.end_at <= now()).order_by(Reservation.start_at.desc()).limit(PAST)
    ).all()
    return [
        SchemaClientFound(
            code=r.code,
            nickname=r.nickname,
            phone=r.phone,
            service_name=r.service_name,
            start=local(r.start_at),
            past=r in past,
            missed=r.status == Status.NO_SHOW,
        )
        for r in [*upcoming, *past]
    ]


@router.put("/reservations/{code}/client", status_code=204)
def correct(code: str, data: SchemaClient, db: Session = Depends(get_db)) -> None:
    """Conserta nome ou WhatsApp digitado errado. No cliente fixo, vale também para as próximas datas."""
    reservation = booking.get_locked(db, code)
    fields = {"nickname": data.nickname, "phone": data.phone}
    if data.phone != reservation.phone:
        reservation.reminded_at = None  # o lembrete pode ter ido para outra pessoa
    reservation.nickname, reservation.phone = data.nickname, data.phone
    if reservation.regular_id:
        db.execute(update(Regular).where(Regular.id == reservation.regular_id).values(**fields))
        db.execute(
            update(Reservation)
            .where(
                Reservation.regular_id == reservation.regular_id,
                Reservation.status == Status.CONFIRMED,
                Reservation.start_at > now(),
            )
            .values(**fields)
        )
    db.commit()
