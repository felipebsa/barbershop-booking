from datetime import date, time

from sqlalchemy import ARRAY, Date, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column

from database import Base


class Regular(Base):
    """Cliente fixo: volta no mesmo dia e hora até o dono parar."""

    __tablename__ = "regulars"

    id: Mapped[int] = mapped_column(primary_key=True)
    nickname: Mapped[str] = mapped_column(String(40))
    phone: Mapped[str | None] = mapped_column(String(13))
    service_id: Mapped[int] = mapped_column(ForeignKey("services.id"))
    starts: Mapped[time]
    every_weeks: Mapped[int]
    next_day: Mapped[date]  # a próxima data que ainda falta marcar
    skipped: Mapped[list[date]] = mapped_column(ARRAY(Date), default=list)  # datas sem vaga
