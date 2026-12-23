from datetime import datetime, timedelta, timezone

from fastapi import Depends, HTTPException
from fastapi.security import OAuth2PasswordBearer
from jose import JWTError, jwt
from passlib.context import CryptContext
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.models import User

ALGORITHM = "HS256"

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/auth/login")


def create_access_token(user: User) -> str:
    payload = {
        "sub": str(user.id),
        "ver": user.token_version,
        "exp": datetime.now(timezone.utc) + timedelta(days=settings.token_expire_days),
    }
    return jwt.encode(payload, settings.secret_key, algorithm=ALGORITHM)


def authenticate(db: Session, username: str, password: str) -> User | None:
    user = db.scalar(select(User).where(User.username == username))
    if not user:
        pwd_context.dummy_verify()  # mesma demora, para não revelar que o usuário não existe
        return None
    return user if pwd_context.verify(password, user.password_hash) else None


def get_current_user(token: str = Depends(oauth2_scheme), db: Session = Depends(get_db)) -> User:
    invalid = HTTPException(
        401, "Entre de novo no painel.", headers={"WWW-Authenticate": "Bearer"}
    )
    try:
        payload = jwt.decode(token, settings.secret_key, algorithms=[ALGORITHM])
        user = db.get(User, int(payload["sub"]))
    except (JWTError, KeyError, ValueError):
        raise invalid from None
    if not user or payload.get("ver") != user.token_version:
        raise invalid
    return user


def ensure_owner(db: Session) -> None:
    """Deixa a conta do dono igual às variáveis ADMIN_USERNAME e ADMIN_PASSWORD."""
    user = db.scalar(select(User).where(User.username == settings.admin_username))
    if not user:
        db.add(
            User(
                username=settings.admin_username,
                password_hash=pwd_context.hash(settings.admin_password),
            )
        )
    elif not pwd_context.verify(settings.admin_password, user.password_hash):
        user.password_hash = pwd_context.hash(settings.admin_password)
        user.token_version += 1
    db.commit()
