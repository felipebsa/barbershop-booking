from datetime import datetime
from enum import StrEnum

from sqlalchemy import DateTime, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column

from database import Base


class Kind(StrEnum):
    RULE = "rule"  # criado pelos ajustes da agenda
    EXTRA = "extra"  # aberto à mão, fora dos ajustes
    CLOSED = "closed"  # fechado à mão: ocupa o lugar para os ajustes não abrirem de novo


class Slot(Base):
    __tablename__ = "slots"

    id: Mapped[int] = mapped_column(primary_key=True)
    start_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), unique=True)
    end_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    kind: Mapped[str] = mapped_column(String(10), default=Kind.RULE)
    reservation_id: Mapped[int | None] = mapped_column(
        ForeignKey("reservations.id", ondelete="SET NULL"), index=True
    )
