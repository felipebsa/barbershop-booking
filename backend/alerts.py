"""Avisos de reserva nova no celular do dono (Web Push, sem custo e sem aplicativo)."""
import base64
import hashlib
import json
import logging
from datetime import timedelta

from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from py_vapid import Vapid
from pywebpush import WebPushException, webpush
from requests import RequestException
from sqlalchemy import func, or_, select, update

from config import settings
from database import SessionLocal
from models.device import Device
from models.reservation import Reservation, Status
from schedule import get_schedule, local, midnight, now, today

log = logging.getLogger("alerts")

CURVE_ORDER = 0xFFFFFFFF00000000FFFFFFFFFFFFFFFFBCE6FAADA7179E84F3B9CAC2FC632551
GIVE_UP = timedelta(minutes=30)
REMIND_AT = 18  # hora em que o dono é avisado de mandar os lembretes de amanhã
WEEKDAYS = ["segunda", "terça", "quarta", "quinta", "sexta", "sábado", "domingo"]


def _private_key() -> ec.EllipticCurvePrivateKey:
    """Sai da SECRET_KEY, para não precisar de mais uma variável. Se ela mudar, é só religar os avisos."""
    digest = hashlib.sha512(f"vapid:{settings.secret_key}".encode()).digest()
    return ec.derive_private_key(int.from_bytes(digest) % (CURVE_ORDER - 1) + 1, ec.SECP256R1())


def public_key() -> str:
    raw = _private_key().public_key().public_bytes(Encoding.X962, PublicFormat.UncompressedPoint)
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


def send(device: Device, title: str, body: str) -> bool:
    """Devolve False se vale a pena tentar de novo. Levanta LookupError se o aparelho não existe mais."""
    try:
        webpush(
            {"endpoint": device.endpoint, "keys": {"p256dh": device.p256dh, "auth": device.auth}},
            json.dumps({"title": title, "body": body}),
            vapid_private_key=Vapid(_private_key()),
            vapid_claims={"sub": settings.contact},
            ttl=24 * 3600,
            timeout=5,
            headers={"Urgency": "high"},
        )
    except WebPushException as error:
        code = error.response.status_code if error.response is not None else 0
        if code in (404, 410):
            raise LookupError from error
        log.warning("Aviso recusado (%s): %s", code, error)
        return False
    except (RequestException, ValueError) as error:
        log.warning("Aviso não saiu: %s", error)
        return False
    return True


def describe(reservation: Reservation) -> tuple[str, str]:
    start = local(reservation.start_at)
    when = f"{WEEKDAYS[start.weekday()]}, {start:%d/%m} às {start:%H:%M}"
    if reservation.client_canceled_at:
        refund = " O Pix volta para o cliente." if reservation.paid_at else ""
        return f"{reservation.nickname} desmarcou {when}", f"O horário está livre de novo.{refund}"
    paid = " Pago no Pix." if reservation.paid_at else ""
    return f"{reservation.nickname} marcou {when}", f"{reservation.service_name}.{paid}"


def send_pending() -> None:
    """Avisa uma vez cada reserva feita ou desmarcada pelo site. As que o próprio dono marca não avisam."""
    with SessionLocal() as db:
        # Marca antes de enviar, para não segurar a reserva enquanto a internet responde.
        pending = db.scalars(
            update(Reservation)
            .where(
                or_(Reservation.status == Status.CONFIRMED, Reservation.client_canceled_at.is_not(None)),
                Reservation.notified_at.is_(None),
                Reservation.client_hash.is_not(None),
            )
            .values(notified_at=now())
            .returning(Reservation)
        ).all()
        db.commit()
        if not pending:
            return
        for reservation in sorted(pending, key=lambda r: r.start_at):
            delivered = []
            for device in db.scalars(select(Device)).all():
                try:
                    delivered.append(send(device, *describe(reservation)))
                except LookupError:
                    db.delete(device)
            since = reservation.client_canceled_at or reservation.created_at
            if delivered and not any(delivered) and since > now() - GIVE_UP:
                reservation.notified_at = None
            db.commit()


def remind_owner() -> None:
    """Uma vez por dia, no fim da tarde: há clientes de amanhã esperando o lembrete."""
    if local(now()).hour < REMIND_AT:
        return
    with SessionLocal() as db:
        schedule = get_schedule(db)
        if schedule.reminded_on == today():
            return
        schedule.reminded_on = today()
        first = midnight(today() + timedelta(days=1))
        count = db.scalar(
            select(func.count())
            .select_from(Reservation)
            .where(
                Reservation.status == Status.CONFIRMED,
                Reservation.phone.is_not(None),
                Reservation.reminded_at.is_(None),
                Reservation.start_at >= first,
                Reservation.start_at < midnight(today() + timedelta(days=2)),
            )
        )
        devices = db.scalars(select(Device)).all() if count else []
        db.commit()
        clients = "1 cliente marcado" if count == 1 else f"{count} clientes marcados"
        for device in devices:
            try:
                send(device, f"Amanhã você tem {clients}", "Toque para mandar os lembretes no WhatsApp.")
            except LookupError:
                db.delete(device)
        db.commit()
