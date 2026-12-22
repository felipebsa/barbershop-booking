import hmac
import time
from collections import defaultdict
from datetime import date, timedelta

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from itsdangerous import BadSignature, URLSafeTimedSerializer
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app import booking
from app.calendar import (
    bounds,
    close_free,
    copy_week,
    current_minutes,
    day_bounds,
    fill_week,
    local,
    monday,
    open_slots,
)
from app.config import settings
from app.database import get_db
from app.models import Reservation, Service, Slot, Status
from app.routes.public import client_ip
from app.schemas import (
    CancelIn,
    CopyIn,
    FillIn,
    LoginIn,
    MoveIn,
    OwnerBookingIn,
    ServiceIn,
    ServiceOut,
    SlotIn,
)

COOKIE = "painel"
MAX_AGE = 60 * 60 * 24 * 30
# A senha entra no segredo: trocar a senha derruba os logins antigos.
signer = URLSafeTimedSerializer(settings.session_secret + settings.admin_password, salt="painel")
failures: dict[str, list[float]] = defaultdict(list)


def require_owner(request: Request) -> None:
    try:
        signer.loads(request.cookies.get(COOKIE, ""), max_age=MAX_AGE)
    except BadSignature:
        raise HTTPException(401, "Entre com a senha do painel.") from None


auth = APIRouter(prefix="/api/admin")
router = APIRouter(prefix="/api/admin", dependencies=[Depends(require_owner)])


@auth.post("/login", status_code=204)
def login(data: LoginIn, request: Request, response: Response) -> None:
    ip = client_ip(request)
    recent = [t for t in failures[ip] if t > time.monotonic() - 900]
    failures[ip] = recent
    if len(recent) >= 8:
        raise HTTPException(429, "Muitas tentativas. Espere 15 minutos.")
    if not hmac.compare_digest(data.password.encode(), settings.admin_password.encode()):
        recent.append(time.monotonic())
        raise HTTPException(401, "Senha incorreta.")
    failures.pop(ip, None)
    response.set_cookie(
        COOKIE,
        signer.dumps("owner"),
        max_age=MAX_AGE,
        httponly=True,
        samesite="strict",
        secure=request.url.scheme == "https",
    )


@auth.post("/logout", status_code=204)
def logout(response: Response) -> None:
    response.delete_cookie(COOKIE)


@router.get("/week")
def week(start: date | None = None, db: Session = Depends(get_db)):
    start = start or local(booking.now()).date()
    begin, end = bounds(start)
    rows = db.execute(
        select(Slot, Reservation)
        .outerjoin(Reservation, Slot.reservation_id == Reservation.id)
        .where(Slot.start_at >= begin, Slot.start_at < end)
        .order_by(Slot.start_at)
    ).all()
    refunds = db.scalars(select(Reservation).where(Reservation.status == Status.REFUND_PENDING))
    return {
        "week": monday(start),
        "now": local(booking.now()),
        "slot_minutes": current_minutes(db),
        "slots": [
            {
                "start": local(slot.start_at),
                "end": local(slot.end_at),
                "reservation": r
                and {
                    "code": r.code,
                    "status": r.status,
                    "nickname": r.nickname,
                    "service_name": r.service_name,
                    "price_cents": r.price_cents,
                    "start": local(r.start_at),
                    "end": local(r.end_at),
                    "paid": r.paid_at is not None,
                },
            }
            for slot, r in rows
        ],
        "refunds_pending": [
            {"nickname": r.nickname, "price_cents": r.price_cents, "start": local(r.start_at)}
            for r in refunds
        ],
    }


@router.put("/slots", status_code=204)
def set_slot(data: SlotIn, db: Session = Depends(get_db)) -> None:
    if data.open:
        if data.start <= booking.now():
            raise HTTPException(409, "Esse horário já passou.")
        open_slots(db, [(data.start, data.start + timedelta(minutes=data.minutes))])
    else:
        removed = db.execute(
            delete(Slot).where(Slot.start_at == data.start, Slot.reservation_id.is_(None))
        ).rowcount
        if not removed:
            raise HTTPException(409, "Esse horário tem reserva. Cancele a reserva antes de fechar.")
    db.commit()


@router.delete("/days/{day}", status_code=204)
def close_day(day: date, db: Session = Depends(get_db)) -> None:
    """Fecha o que ainda está livre no dia. As reservas continuam."""
    close_free(db, *day_bounds(day))
    db.commit()


@router.post("/week/fill", status_code=204)
def fill(data: FillIn, db: Session = Depends(get_db)) -> None:
    if data.end <= data.start:
        raise HTTPException(422, "O fim precisa ser depois do início.")
    fill_week(db, data)


@router.post("/week/copy", status_code=204)
def copy(data: CopyIn, db: Session = Depends(get_db)) -> None:
    copy_week(db, data.week, data.weeks)


@router.post("/reservations")
def book(data: OwnerBookingIn, db: Session = Depends(get_db)):
    failed = booking.book_by_owner(db, data.service_id, data.start, data.nickname, data.weeks)
    return {"failed": failed}


@router.post("/reservations/{code}/move", status_code=204)
def move(code: str, data: MoveIn, db: Session = Depends(get_db)) -> None:
    booking.move_by_owner(db, code, data.start)


@router.post("/reservations/{code}/cancel")
def cancel(code: str, data: CancelIn, db: Session = Depends(get_db)):
    return {"status": booking.cancel_by_owner(db, code, data.refund).status}


@router.get("/services")
def services(db: Session = Depends(get_db)) -> list[ServiceOut]:
    return db.scalars(select(Service).order_by(Service.price_cents, Service.id)).all()


@router.post("/services", status_code=201)
def add_service(data: ServiceIn, db: Session = Depends(get_db)) -> ServiceOut:
    service = Service(**data.model_dump())
    db.add(service)
    db.commit()
    return service


@router.put("/services/{service_id}")
def edit_service(service_id: int, data: ServiceIn, db: Session = Depends(get_db)) -> ServiceOut:
    service = db.get(Service, service_id)
    if not service:
        raise HTTPException(404, "Serviço não encontrado.")
    for field, value in data.model_dump().items():
        setattr(service, field, value)
    db.commit()
    return service
