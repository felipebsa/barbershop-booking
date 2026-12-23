from sqlalchemy import String
from sqlalchemy.orm import Mapped, mapped_column

from database import Base


class User(Base):
    """Quem entra no painel."""

    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(40), unique=True)
    pass_hash: Mapped[str] = mapped_column(String(100))
    # Vai dentro do token. Aumenta quando a senha muda, e os tokens antigos param de valer.
    token_version: Mapped[int] = mapped_column(default=1)
