from datetime import datetime
from enum import StrEnum

from sqlalchemy import DateTime, ForeignKey, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


class Status(StrEnum):
    HELD = "held"  # clicou no horário e está digitando o apelido
    AWAITING_PIX = "awaiting_pix"  # QR Code na tela
    CONFIRMED = "confirmed"
    EXPIRED = "expired"
    CANCELED = "canceled"  # cancelada pelo dono, sem devolução
    REFUND_PENDING = "refund_pending"
    REFUNDED = "refunded"


class User(Base):
    """Quem entra no painel."""

    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(40), unique=True)
    password_hash: Mapped[str] = mapped_column(String(100))
    # Vai dentro do token. Aumenta quando a senha muda, e os tokens antigos param de valer.
    token_version: Mapped[int] = mapped_column(default=1)


class Service(Base):
    __tablename__ = "services"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(60))
    price_cents: Mapped[int]
    slots: Mapped[int] = mapped_column(default=1)  # quantos horários seguidos ocupa
    active: Mapped[bool] = mapped_column(default=True)


class Reservation(Base):
    __tablename__ = "reservations"

    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(32), unique=True)
    status: Mapped[str] = mapped_column(String(20), index=True)
    nickname: Mapped[str | None] = mapped_column(String(40))

    # Cópia do serviço: mudar o preço depois não altera reserva antiga.
    service_name: Mapped[str] = mapped_column(String(60))
    price_cents: Mapped[int]
    start_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    end_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))

    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    client_hash: Mapped[str | None] = mapped_column(String(32))

    charge_id: Mapped[str | None] = mapped_column(String(80), unique=True)
    pix_code: Mapped[str | None] = mapped_column(Text)
    # Verdadeiro enquanto ainda existe chance de alguém pagar esta cobrança.
    charge_open: Mapped[bool] = mapped_column(default=False)
    checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    paid_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Slot(Base):
    """Um horário aberto. Se a linha não existe, o horário está fechado."""

    __tablename__ = "slots"

    id: Mapped[int] = mapped_column(primary_key=True)
    start_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), unique=True)
    end_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    reservation_id: Mapped[int | None] = mapped_column(
        ForeignKey("reservations.id", ondelete="SET NULL"), index=True
    )
