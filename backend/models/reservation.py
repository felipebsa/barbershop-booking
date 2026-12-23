from datetime import datetime
from enum import StrEnum

from sqlalchemy import ARRAY, DateTime, ForeignKey, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from database import Base


class Status(StrEnum):
    HELD = "held"  # clicou no horário e está digitando o apelido
    AWAITING_PIX = "awaiting_pix"  # QR Code na tela
    CONFIRMED = "confirmed"
    NO_SHOW = "no_show"  # o cliente não veio, então não conta como serviço feito
    EXPIRED = "expired"
    CANCELED = "canceled"  # cancelada pelo dono, sem devolução
    REFUND_PENDING = "refund_pending"
    REFUNDED = "refunded"


class Reservation(Base):
    __tablename__ = "reservations"

    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(32), unique=True)
    status: Mapped[str] = mapped_column(String(20), index=True)
    nickname: Mapped[str | None] = mapped_column(String(40))

    phone: Mapped[str | None] = mapped_column(String(13))  # 55, DDD e número

    # Cópia do serviço: mudar o preço depois não altera reserva antiga.
    service_name: Mapped[str] = mapped_column(Text)
    # Cada serviço em separado, para a contagem de serviços feitos.
    services: Mapped[list[str]] = mapped_column(
        ARRAY(Text), default=lambda context: [context.get_current_parameters()["service_name"]]
    )
    price_cents: Mapped[int]
    start_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    end_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))

    # Diferente do preço quando o dono troca o serviço na hora: a diferença é acertada no local.
    paid_cents: Mapped[int] = mapped_column(default=0)
    regular_id: Mapped[int | None] = mapped_column(
        ForeignKey("regulars.id", ondelete="SET NULL"), index=True
    )

    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    client_hash: Mapped[str | None] = mapped_column(String(32))

    charge_id: Mapped[str | None] = mapped_column(String(80), unique=True)
    pix_code: Mapped[str | None] = mapped_column(Text)
    # Verdadeiro enquanto ainda existe chance de alguém pagar esta cobrança.
    charge_open: Mapped[bool] = mapped_column(default=False)
    checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    paid_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    notified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    reminded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))  # lembrete enviado
    client_canceled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
