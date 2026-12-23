import hashlib
from datetime import timedelta

import segno
from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import func, select
from sqlalchemy.orm import Session

import booking
import pix
from config import settings
from database import get_db
from models.reservation import Reservation, Status
from models.service import Service
from models.slot import Kind, Slot
from routes.auth import client_ip
from schedule import get_schedule, local, monday, visible_until, week_bounds
from schemas.reservation import SchemaCustomer, SchemaHold, SchemaReservationResponse
from schemas.schedule import Day
from schemas.service import SchemaServiceResponse

router = APIRouter(prefix="/api")


def present(reservation: Reservation) -> SchemaReservationResponse:
    left = None
    waiting = reservation.status in (Status.HELD, Status.AWAITING_PIX)
    if waiting:
        left = max(0, int((reservation.expires_at - booking.now()).total_seconds()))
    show_pix = reservation.status == Status.AWAITING_PIX
    return SchemaReservationResponse(
        code=reservation.code,
        # A falta é anotação do dono, o cliente não precisa ver.
        status=Status.CONFIRMED if reservation.status == Status.NO_SHOW else reservation.status,
        nickname=reservation.nickname,
        service_name=reservation.service_name,
        price_cents=reservation.price_cents,
        start=local(reservation.start_at),
        end=local(reservation.end_at),
        seconds_left=left,
        pix_code=reservation.pix_code if show_pix else None,
        pix_qr=segno.make(reservation.pix_code, error="m").svg_data_uri(border=2, scale=4)
        if show_pix
        else None,
        can_cancel=booking.client_can_cancel(reservation),
    )


@router.get("/config")
def config(db: Session = Depends(get_db)):
    services = db.scalars(
        select(Service).where(Service.active).order_by(Service.price_cents, Service.id)
    )
    return {
        "services": [SchemaServiceResponse.model_validate(s) for s in services],
        "slot_minutes": get_schedule(db).slot_minutes,
        "hold_minutes": settings.hold_minutes,
        "pix_minutes": settings.pix_minutes,
        "payment": settings.payment_provider,
    }


@router.get("/week")
def week(start: Day | None = None, db: Session = Depends(get_db)):
    """Horários da semana. Só diz se está livre, nunca quem reservou."""
    first_allowed = booking.now() + timedelta(minutes=settings.lead_minutes)
    visible = (
        Slot.start_at >= first_allowed,
        Slot.start_at < visible_until(db),
        Slot.kind != Kind.CLOSED,
    )
    upcoming = select(Slot).where(*visible)
    next_free = db.scalar(
        upcoming.where(Slot.reservation_id.is_(None)).order_by(Slot.start_at).limit(1)
    )
    last = db.scalar(select(func.max(Slot.start_at)).where(*visible))
    if start is None:
        # Domingo à noite a semana atual já acabou: abre na primeira que tem vaga.
        start = local(next_free.start_at if next_free else booking.now()).date()
    begin, end = week_bounds(start)
    slots = db.scalars(
        upcoming.where(Slot.start_at >= begin, Slot.start_at < end).order_by(Slot.start_at)
    )
    return {
        "week": monday(start),
        "today": local(booking.now()).date(),
        "last_week": monday(local(last).date()) if last else None,
        "next_free": local(next_free.start_at) if next_free else None,
        "slots": [
            {"start": local(s.start_at), "end": local(s.end_at), "free": s.reservation_id is None}
            for s in slots
        ],
    }


@router.post("/reservations", status_code=201)
def create(data: SchemaHold, request: Request, db: Session = Depends(get_db)) -> SchemaReservationResponse:
    # O IP em si não é guardado, só um resumo para limitar abuso.
    raw = f"{settings.secret_key}:{client_ip(request)}"
    client_hash = hashlib.sha256(raw.encode()).hexdigest()[:32]
    return present(booking.hold(db, data.service_id, data.start, client_hash))


@router.post("/reservations/{code}/pix")
def pay(code: str, data: SchemaCustomer, db: Session = Depends(get_db)) -> SchemaReservationResponse:
    return present(booking.start_pix(db, code, data.nickname, data.phone))


@router.post("/reservations/{code}/confirm")
def confirm(code: str, data: SchemaCustomer, db: Session = Depends(get_db)) -> SchemaReservationResponse:
    return present(booking.confirm_without_payment(db, code, data.nickname, data.phone))


@router.get("/reservations/{code}")
def show(code: str, db: Session = Depends(get_db)) -> SchemaReservationResponse:
    reservation = db.scalar(select(Reservation).where(Reservation.code == code))
    if not reservation:
        raise HTTPException(404, "Reserva não encontrada.")
    return present(reservation)


@router.post("/reservations/{code}/cancel")
def cancel(code: str, db: Session = Depends(get_db)) -> SchemaReservationResponse:
    """O cliente desmarca. O código secreto da reserva só existe no aparelho dele."""
    return present(booking.cancel_by_client(db, code))


@router.delete("/reservations/{code}", status_code=204)
def abandon(code: str, db: Session = Depends(get_db)) -> None:
    booking.give_up(db, code)


@router.post("/webhooks/mercadopago")
def mercadopago_webhook(request: Request, db: Session = Depends(get_db)):
    if not isinstance(pix.provider, pix.MercadoPagoPix) or not settings.mp_webhook_secret:
        raise HTTPException(404)
    charge_id = request.query_params.get("data.id", "")
    if not pix.valid_mp_signature(
        request.headers.get("x-signature", ""), request.headers.get("x-request-id", ""), charge_id
    ):
        raise HTTPException(401)
    reservation = db.scalar(
        select(Reservation)
        .where(func.lower(Reservation.charge_id) == charge_id.lower())
        .with_for_update()
    )
    if reservation:
        booking.settle(db, reservation)
    return {"ok": True}


if isinstance(pix.provider, pix.SimulatedPix):

    @router.post("/simulator/{code}/pay")
    def simulate_payment(code: str, db: Session = Depends(get_db)) -> SchemaReservationResponse:
        reservation = booking.get_locked(db, code)
        if reservation.charge_id:
            pix.provider.pay(reservation.charge_id)
            booking.settle(db, reservation)
        return present(reservation)
