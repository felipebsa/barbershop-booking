from sqlalchemy import String
from sqlalchemy.orm import Mapped, mapped_column

from database import Base


class Service(Base):
    __tablename__ = "services"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(60))
    price_cents: Mapped[int]
    slots: Mapped[int] = mapped_column(default=1)  # quantos horários seguidos ocupa
    active: Mapped[bool] = mapped_column(default=True)
