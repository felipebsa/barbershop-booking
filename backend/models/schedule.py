from datetime import date, time

from sqlalchemy.orm import Mapped, mapped_column

from database import Base


class Schedule(Base):
    """Ajustes da agenda. A tabela tem uma linha só, criada na migração."""

    __tablename__ = "schedule"

    id: Mapped[int] = mapped_column(primary_key=True)
    slot_minutes: Mapped[int]
    weeks_visible: Mapped[int]  # quantas semanas à frente o cliente vê
    reminded_on: Mapped[date | None]  # último dia em que o dono foi avisado dos lembretes


class WorkDay(Base):
    """A semana padrão."""

    __tablename__ = "work_days"

    weekday: Mapped[int] = mapped_column(primary_key=True, autoincrement=False)  # 0 = segunda
    works: Mapped[bool]
    opens: Mapped[time]
    closes: Mapped[time]
    lunch_start: Mapped[time | None]
    lunch_end: Mapped[time | None]


class DayHours(Base):
    """Horário que vale só em uma data, no lugar da semana padrão."""

    __tablename__ = "day_hours"

    day: Mapped[date] = mapped_column(primary_key=True)
    opens: Mapped[time]
    closes: Mapped[time]
    lunch_start: Mapped[time | None]
    lunch_end: Mapped[time | None]


class DayOff(Base):
    __tablename__ = "days_off"

    id: Mapped[int] = mapped_column(primary_key=True)
    start_date: Mapped[date]
    end_date: Mapped[date]
