from datetime import date, time

from sqlalchemy.orm import Mapped, mapped_column

from database import Base


class Schedule(Base):
    """Ajustes da agenda. A tabela tem uma linha só, criada na migração."""

    __tablename__ = "schedule"

    id: Mapped[int] = mapped_column(primary_key=True)
    slot_minutes: Mapped[int]
    weeks_visible: Mapped[int]  # quantas semanas à frente o cliente vê
    lunch_start: Mapped[time | None]
    lunch_end: Mapped[time | None]


class WorkDay(Base):
    __tablename__ = "work_days"

    weekday: Mapped[int] = mapped_column(primary_key=True, autoincrement=False)  # 0 = segunda
    works: Mapped[bool]
    opens: Mapped[time]
    closes: Mapped[time]


class DayOff(Base):
    __tablename__ = "days_off"

    id: Mapped[int] = mapped_column(primary_key=True)
    start_date: Mapped[date]
    end_date: Mapped[date]
