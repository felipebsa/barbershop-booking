"""Regras da reserva.

Ordem dos bloqueios no banco, sempre a mesma para não travar: primeiro a reserva, depois os
horários. `hold` só bloqueia horários, porque a reserva dele ainda está nascendo.
"""
import logging
import secrets
from datetime import datetime, timedelta

from sqlalchemy import and_, delete, func, or_, select, update
from sqlalchemy.orm import Session

import pix
import schedule
from config import settings
from database import SessionLocal
from models.reservation import Reservation, Status
from models.service import Service
from models.slot import Kind, Slot
from schedule import now

log = logging.getLogger("booking")

MAX_OPEN_PER_CLIENT = 5  # vários celulares podem dividir o mesmo IP da operadora
# Sem pagamento, nada impediria alguém de encher a agenda. O limite da conexão é maior porque os
# clientes no Wi-Fi da barbearia dividem o mesmo endereço.
MAX_UNPAID_PER_PHONE = 3
MAX_UNPAID_PER_CONNECTION = 10
CANCEL_RETRY = timedelta(minutes=2)
CHARGE_LIFETIME = timedelta(minutes=35)  # 30 do Mercado Pago e uma folga


class BookingError(Exception):
    def __init__(self, message: str, status_code: int = 409):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def _lock_free(db: Session, query, start: datetime) -> list[Slot] | None:
    """Bloqueia os horários da consulta. Devolve None se algum não estiver livre ou houver um vão."""
    slots = db.scalars(
        query.order_by(Slot.start_at).with_for_update().execution_options(populate_existing=True)
    ).all()
    cursor = start
    for slot in slots:
        if slot.start_at != cursor or slot.reservation_id is not None or slot.kind == Kind.CLOSED:
            return None
        cursor = slot.end_at
    return list(slots) or None


def lock_free_slots(db: Session, start: datetime, count: int) -> list[Slot] | None:
    """Os `count` horários seguidos a partir de `start`. A duração de cada um pode variar."""
    slots = _lock_free(db, select(Slot).where(Slot.start_at >= start).limit(count), start)
    return slots if slots and len(slots) == count else None


def release_abandoned_holds(db: Session) -> None:
    released = db.execute(
        delete(Reservation).where(
            Reservation.status == Status.HELD, Reservation.expires_at <= now()
        )
    ).rowcount
    db.commit()
    if released:
        schedule.sync(db)


def hold(db: Session, service_id: int, start: datetime, client_hash: str) -> Reservation:
    release_abandoned_holds(db)
    service = db.get(Service, service_id)
    if not service or not service.active:
        raise BookingError("Esse serviço não está mais disponível.", 404)
    if start < now() + timedelta(minutes=settings.lead_minutes):
        raise BookingError("Esse horário está muito em cima. Escolha outro.")
    if start >= schedule.visible_until(db):
        raise BookingError("A agenda ainda não abriu para esse dia.")

    open_count = db.scalar(
        select(func.count()).where(
            Reservation.client_hash == client_hash,
            Reservation.status.in_([Status.HELD, Status.AWAITING_PIX]),
        )
    )
    if open_count >= MAX_OPEN_PER_CLIENT:
        raise BookingError("Há reservas demais em aberto nesta conexão. Tente em alguns minutos.", 429)
    if settings.payment_provider == "none":
        _check_unpaid_limit(db, client_hash)

    slots = lock_free_slots(db, start, service.slots)
    if not slots:
        raise BookingError("Alguém acabou de pegar esse horário. Escolha outro.")
    return _attach(
        db,
        slots,
        status=Status.HELD,
        service_name=service.name,
        price_cents=service.price_cents,
        expires_at=now() + timedelta(minutes=settings.hold_minutes),
        client_hash=client_hash,
    )


def book_by_owner(
    db: Session, service_id: int, start: datetime, nickname: str, phone: str | None = None
) -> Reservation:
    """Marca sem Pix quem combinou no WhatsApp ou chegou na hora."""
    release_abandoned_holds(db)
    service = db.get(Service, service_id)
    if not service:
        raise BookingError("Serviço não encontrado.", 404)
    slots = lock_free_slots(db, start, service.slots)
    if not slots:
        raise BookingError("Não há horários livres seguidos suficientes para esse serviço.")
    return _attach(
        db,
        slots,
        status=Status.CONFIRMED,
        nickname=nickname,
        phone=phone,
        service_name=service.name,
        price_cents=service.price_cents,
    )


def move_by_owner(db: Session, code: str, start: datetime) -> Reservation:
    """Remarca mantendo o pagamento. Ocupa a mesma quantidade de horários no novo lugar."""
    reservation = get_locked(db, code)
    if reservation.status != Status.CONFIRMED:
        raise BookingError("Só dá para remarcar uma reserva confirmada.")
    count = db.scalar(select(func.count()).where(Slot.reservation_id == reservation.id))
    # Solta antes, para poder andar só um horário para a frente ou para trás.
    release_slots(db, reservation)
    slots = lock_free_slots(db, start, max(count, 1))
    if not slots:
        db.rollback()
        raise BookingError("O novo horário não está livre ou não tem tempo suficiente.")
    for slot in slots:
        slot.reservation_id = reservation.id
    reservation.reminded_at = None  # mudou: o lembrete antigo ficou errado
    reservation.start_at = slots[0].start_at
    reservation.end_at = slots[-1].end_at
    db.commit()
    schedule.sync(db)
    return reservation


def mark_attendance(db: Session, code: str, came: bool) -> None:
    """Quem não veio sai da contagem de serviços feitos."""
    reservation = get_locked(db, code)
    if reservation.status not in (Status.CONFIRMED, Status.NO_SHOW) or reservation.start_at > now():
        raise BookingError("Só dá para marcar falta depois do horário.")
    reservation.status = Status.CONFIRMED if came else Status.NO_SHOW
    db.commit()


def change_services(db: Session, code: str, service_ids: list[int]) -> bool:
    """O cliente fez outra coisa na hora, como somar a barba ao corte. O que já foi pago continua valendo como parte do preço.

    Ocupa ou solta horários conforme o serviço mais longo. Devolve False se ele pede mais tempo e o
    horário seguinte não está livre: a troca vale do mesmo jeito, só o tempo fica apertado.
    """
    reservation = get_locked(db, code)
    if reservation.status != Status.CONFIRMED:
        raise BookingError("Só dá para trocar o serviço de uma reserva confirmada.")
    services = db.scalars(
        select(Service).where(Service.id.in_(service_ids)).order_by(Service.price_cents.desc(), Service.id)
    ).all()
    if len(services) != len(set(service_ids)):
        raise BookingError("Serviço não encontrado.", 404)
    reservation.services = [service.name for service in services]
    reservation.service_name = " + ".join(reservation.services)
    reservation.price_cents = sum(service.price_cents for service in services)
    slots = max(service.slots for service in services)

    taken = db.scalars(
        select(Slot).where(Slot.reservation_id == reservation.id).order_by(Slot.start_at).with_for_update()
    ).all()
    missing = slots - len(taken)
    fits = True
    if taken and missing > 0:
        extra = lock_free_slots(db, reservation.end_at, missing)
        fits = bool(extra)
        for slot in extra or []:
            slot.reservation_id = reservation.id
            reservation.end_at = slot.end_at
    elif taken and missing < 0:
        for slot in taken[slots:]:
            slot.reservation_id = None
        reservation.end_at = taken[slots - 1].end_at
    db.commit()
    schedule.sync(db)
    return fits


def attach(db: Session, slots: list[Slot], **fields) -> Reservation:
    """Cria a reserva nos horários já bloqueados. Quem chama grava."""
    reservation = Reservation(
        code=secrets.token_urlsafe(18),
        start_at=slots[0].start_at,
        end_at=slots[-1].end_at,
        charge_open=False,
        **fields,
    )
    db.add(reservation)
    db.flush()
    for slot in slots:
        slot.reservation_id = reservation.id
    return reservation


def _attach(db: Session, slots: list[Slot], **fields) -> Reservation:
    reservation = attach(db, slots, **fields)
    db.commit()
    return reservation


def get_locked(db: Session, code: str) -> Reservation:
    reservation = db.scalar(select(Reservation).where(Reservation.code == code).with_for_update())
    if not reservation:
        raise BookingError("O tempo para concluir acabou e o horário foi liberado.", 404)
    return reservation


def _check_unpaid_limit(db: Session, client_hash: str, phone: str | None = None) -> None:
    limits = [(Reservation.client_hash == client_hash, MAX_UNPAID_PER_CONNECTION, "nesta conexão")]
    if phone:
        limits.append((Reservation.phone == phone, MAX_UNPAID_PER_PHONE, "com este WhatsApp"))
    for same_person, limit, where in limits:
        upcoming = db.scalar(
            select(func.count()).where(
                same_person,
                Reservation.status == Status.CONFIRMED,
                Reservation.paid_at.is_(None),
                Reservation.start_at > now(),
            )
        )
        if upcoming >= limit:
            raise BookingError(
                f"Já há {upcoming} horários marcados {where}. Fale com a barbearia para marcar mais.", 429
            )


def confirm_without_payment(db: Session, code: str, nickname: str, phone: str) -> Reservation:
    """Modo sem Pix: a reserva vale na hora e o cliente paga na barbearia."""
    if settings.payment_provider != "none":
        raise BookingError("Este horário só é confirmado com o pagamento.")
    reservation = get_locked(db, code)
    if reservation.status == Status.CONFIRMED:
        return reservation  # toque duplo no botão
    if reservation.status != Status.HELD or reservation.expires_at <= now():
        raise BookingError("O tempo para concluir acabou e o horário foi liberado.", 410)
    _check_unpaid_limit(db, reservation.client_hash, phone)
    reservation.nickname = nickname
    reservation.phone = phone
    reservation.status = Status.CONFIRMED
    reservation.expires_at = None
    db.commit()
    return reservation


def start_pix(db: Session, code: str, nickname: str, phone: str) -> Reservation:
    if settings.payment_provider == "none":
        raise BookingError("O pagamento pelo site está desligado.")
    reservation = get_locked(db, code)
    if reservation.status == Status.AWAITING_PIX:
        return reservation  # toque duplo no botão
    if reservation.status != Status.HELD or reservation.expires_at <= now():
        raise BookingError("O tempo para concluir acabou e o horário foi liberado.", 410)
    try:
        charge = pix.provider.create(
            code, reservation.price_cents, f"{reservation.service_name} - {nickname}"
        )
    except pix.PixError as error:
        log.error("Falha ao criar Pix: %s", error)
        raise BookingError("Não conseguimos gerar o Pix agora. Tente de novo.", 502) from error
    reservation.nickname = nickname
    reservation.phone = phone
    reservation.status = Status.AWAITING_PIX
    reservation.charge_id = charge.id
    reservation.pix_code = charge.pix_code
    reservation.charge_open = True
    reservation.checked_at = now()
    reservation.expires_at = now() + timedelta(minutes=settings.pix_minutes)
    db.commit()
    return reservation


def give_up(db: Session, code: str) -> None:
    """O cliente fechou a janela."""
    reservation = get_locked(db, code)
    if reservation.status == Status.HELD:
        db.delete(reservation)
        db.commit()
        schedule.sync(db)
    elif reservation.status == Status.AWAITING_PIX:
        reservation.expires_at = now()
        settle(db, reservation)


def cancel_by_owner(db: Session, code: str, refund: bool) -> Reservation:
    reservation = get_locked(db, code)
    if reservation.status != Status.CONFIRMED:
        raise BookingError("Só dá para cancelar uma reserva confirmada.")
    release_slots(db, reservation)
    if reservation.paid_at and refund:
        _refund(reservation)
    else:
        reservation.status = Status.CANCELED
    db.commit()
    schedule.sync(db)
    return reservation


def restore_by_owner(db: Session, code: str) -> None:
    reservation = get_locked(db, code)
    if reservation.status == Status.CONFIRMED:
        return  # toque duplo no botão
    if reservation.status != Status.CANCELED or reservation.client_canceled_at:
        raise BookingError("Este cancelamento não dá para desfazer. Marque o cliente de novo.")
    start, end = reservation.start_at, reservation.end_at
    inside = select(Slot).where(Slot.start_at < end, Slot.end_at > start)
    if db.scalar(inside.limit(1)):
        slots = _lock_free(db, inside, start)
        if not slots or slots[-1].end_at != end:
            raise BookingError("Esse horário já foi ocupado. Marque o cliente em outro.")
    else:
        # Fora dos ajustes, o horário sumiu da agenda quando a reserva foi cancelada.
        slots = [Slot(start_at=start, end_at=end, kind=Kind.EXTRA)]
        db.add_all(slots)
    for slot in slots:
        slot.reservation_id = reservation.id
    reservation.status = Status.CONFIRMED
    db.commit()


def client_can_cancel(reservation: Reservation) -> bool:
    """Sem pagamento, até a hora marcada: horário vago avisado em cima ainda é melhor que falta."""
    if reservation.status != Status.CONFIRMED:
        return False
    notice = timedelta(hours=settings.cancel_hours) if reservation.paid_at else timedelta()
    return reservation.start_at - now() > notice


def cancel_by_client(db: Session, code: str) -> Reservation:
    reservation = get_locked(db, code)
    if reservation.client_canceled_at:
        return reservation  # toque duplo no botão
    if not client_can_cancel(reservation):
        raise BookingError("Não dá mais para desmarcar por aqui. Fale com a barbearia.")
    release_slots(db, reservation)
    if reservation.paid_at:
        _refund(reservation)
    else:
        reservation.status = Status.CANCELED
    reservation.client_canceled_at = now()
    reservation.notified_at = None  # o dono recebe um aviso novo
    db.commit()
    schedule.sync(db)
    return reservation


def settle(db: Session, reservation: Reservation) -> None:
    """Pergunta ao provedor o que houve com a cobrança e acerta a reserva.

    A reserva precisa chegar bloqueada (FOR UPDATE). O aviso do provedor nunca é aceito
    sozinho: o estado da cobrança é sempre buscado na API.
    """
    if reservation.status == Status.REFUND_PENDING:
        _refund(reservation)
        db.commit()
        return
    if not reservation.charge_open:
        db.rollback()
        return

    reservation.checked_at = now()
    try:
        charge = pix.provider.fetch(reservation.charge_id)
        due = reservation.expires_at <= now()
        if charge.status == "pending" and due and reservation.status == Status.AWAITING_PIX:
            pix.provider.cancel(reservation.charge_id)
            charge.status = "closed"
    except pix.PixError as error:
        # Talvez o Pix tenha caído neste instante: segura o horário e tenta de novo. Se o
        # provedor continuar fora, libera, e um pagamento tardio cai em _confirm_late.
        log.warning("Cobrança %s sem conferência: %s", reservation.charge_id, error)
        if (
            reservation.status == Status.AWAITING_PIX
            and reservation.expires_at + CANCEL_RETRY <= now()
        ):
            release_slots(db, reservation)
            reservation.status = Status.EXPIRED
        db.commit()
        schedule.sync(db)
        return

    if charge.status == "paid":
        reservation.charge_open = False
        reservation.paid_at = now()
        reservation.paid_cents = charge.amount_cents
        if charge.amount_cents != reservation.price_cents:
            log.error("Valor divergente na cobrança %s", charge.id)
            release_slots(db, reservation)
            _refund(reservation)
        elif reservation.status == Status.AWAITING_PIX:
            reservation.status = Status.CONFIRMED
        else:
            _confirm_late(db, reservation)
    elif charge.status == "refunded":
        reservation.charge_open = False
        release_slots(db, reservation)
        reservation.status = Status.REFUNDED
    elif charge.status == "closed":
        reservation.charge_open = False
        release_slots(db, reservation)
        reservation.status = Status.EXPIRED
    elif reservation.created_at + CHARGE_LIFETIME <= now():
        reservation.charge_open = False
    db.commit()
    if reservation.status not in (Status.AWAITING_PIX, Status.CONFIRMED):
        schedule.sync(db)  # o horário solto pode não existir mais nos ajustes


def _confirm_late(db: Session, reservation: Reservation) -> None:
    """O Pix caiu depois de o horário ser liberado: recupera se der, senão devolve."""
    slots = None
    if reservation.start_at > now():
        slots = _lock_free(
            db,
            select(Slot).where(
                Slot.start_at >= reservation.start_at, Slot.start_at < reservation.end_at
            ),
            reservation.start_at,
        )
    if slots and slots[-1].end_at == reservation.end_at:
        for slot in slots:
            slot.reservation_id = reservation.id
        reservation.status = Status.CONFIRMED
    else:
        _refund(reservation)


def _refund(reservation: Reservation) -> None:
    reservation.status = Status.REFUND_PENDING
    reservation.checked_at = now()
    try:
        pix.provider.refund(reservation.charge_id)
        reservation.status = Status.REFUNDED
    except pix.PixError as error:
        log.error("Devolução pendente da cobrança %s: %s", reservation.charge_id, error)


def release_slots(db: Session, reservation: Reservation) -> None:
    db.execute(
        update(Slot).where(Slot.reservation_id == reservation.id).values(reservation_id=None)
    )


def settle_due() -> None:
    """Uma volta do relógio: solta reservas abandonadas e confere cobranças em aberto."""
    with SessionLocal() as db:
        release_abandoned_holds(db)
        t = now()
        stale = Reservation.checked_at <= t - timedelta(minutes=1)
        ids = db.scalars(
            select(Reservation.id).where(
                or_(
                    and_(
                        Reservation.status == Status.AWAITING_PIX,
                        or_(
                            Reservation.expires_at <= t,
                            # Rede de segurança para aviso perdido.
                            Reservation.checked_at <= t - timedelta(seconds=10),
                        ),
                    ),
                    and_(Reservation.status == Status.EXPIRED, Reservation.charge_open, stale),
                    and_(Reservation.status == Status.REFUND_PENDING, stale),
                )
            )
        ).all()
        db.rollback()
    for reservation_id in ids:
        try:
            with SessionLocal() as db:
                reservation = db.scalar(
                    select(Reservation)
                    .where(Reservation.id == reservation_id)
                    .with_for_update(skip_locked=True)
                )
                if reservation:
                    settle(db, reservation)
        except Exception:
            log.exception("Falha ao conferir a reserva %s", reservation_id)
