import time
from collections import defaultdict

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import User
from app.routes.public import client_ip
from app.schemas import TokenOut, UserOut
from app.security import authenticate, create_access_token, get_current_user

router = APIRouter(prefix="/api/auth")

MAX_FAILURES = 8
WINDOW_SECONDS = 15 * 60
failures: dict[str, list[float]] = defaultdict(list)


@router.post("/login")
def login(
    request: Request,
    form: OAuth2PasswordRequestForm = Depends(),
    db: Session = Depends(get_db),
) -> TokenOut:
    ip = client_ip(request)
    recent = [t for t in failures[ip] if t > time.monotonic() - WINDOW_SECONDS]
    failures[ip] = recent
    if len(recent) >= MAX_FAILURES:
        raise HTTPException(429, "Muitas tentativas. Espere 15 minutos.")
    user = authenticate(db, form.username.strip(), form.password)
    if not user:
        recent.append(time.monotonic())
        raise HTTPException(401, "Usuário ou senha incorretos.")
    failures.pop(ip, None)
    return TokenOut(access_token=create_access_token(user))


@router.get("/me")
def me(user: User = Depends(get_current_user)) -> UserOut:
    return user
