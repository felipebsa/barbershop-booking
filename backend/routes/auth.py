import ipaddress
import threading
import time
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.security import OAuth2PasswordBearer, OAuth2PasswordRequestForm
from jose import JWTError, jwt
from passlib.context import CryptContext
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from config import settings
from database import get_db
from models.device import Device
from models.user import User
from schemas.user import SchemaToken, SchemaUserResponse

router = APIRouter(prefix="/api/auth")

MAX_FAILURES = 8
WINDOW_SECONDS = 15 * 60
failures: dict[str, list[float]] = {}
login_lock = threading.Lock()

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
    if "\0" in username + password:  # nem o banco nem o bcrypt aceitam esse caractere
        username = password = ""
    user = db.scalar(select(User).where(User.username == username))
    if not user:
        pwd_context.dummy_verify()  # mesma demora, para não revelar que o usuário não existe
        return None
    return user if pwd_context.verify(password, user.pass_hash) else None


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
                pass_hash=pwd_context.hash(settings.admin_password),
            )
        )
    elif not pwd_context.verify(settings.admin_password, user.pass_hash):
        user.pass_hash = pwd_context.hash(settings.admin_password)
        user.token_version += 1
        db.execute(delete(Device))  # quem perdeu o acesso também para de receber avisos
    db.commit()


def client_ip(request: Request) -> str:
    ip = request.headers.get("x-real-ip") or (request.client.host if request.client else "")
    try:
        address = ipaddress.ip_address(ip)
    except ValueError:
        return ip[:45]
    if address.version == 4:
        return ip
    if address.ipv4_mapped:
        return str(address.ipv4_mapped)
    # No IPv6 cada aparelho troca de endereço à vontade dentro da própria rede: conta a rede.
    return str(ipaddress.ip_network((address, 64), strict=False))


def recent_failures(ip: str) -> list[float]:
    """Tentativas erradas que ainda contam. Aproveita para esquecer as antigas de todo mundo."""
    limit = time.monotonic() - WINDOW_SECONDS
    for key, times in list(failures.items()):
        if times[-1] <= limit:
            failures.pop(key, None)
    return [t for t in failures.get(ip, []) if t > limit]


@router.post("/login")
def login(
    request: Request,
    form: OAuth2PasswordRequestForm = Depends(),
    db: Session = Depends(get_db),
) -> SchemaToken:
    ip = client_ip(request)
    with login_lock:
        recent = recent_failures(ip)
        if len(recent) >= MAX_FAILURES:
            raise HTTPException(429, "Muitas tentativas. Espere 15 minutos.")
        # Conta antes de conferir a senha: muitas tentativas ao mesmo tempo não furam o limite.
        failures[ip] = [*recent, time.monotonic()]
    user = authenticate(db, form.username.strip(), form.password)
    if not user:
        raise HTTPException(401, "Usuário ou senha incorretos.")
    failures.pop(ip, None)
    return SchemaToken(access_token=create_access_token(user))


@router.get("/me")
def me(user: User = Depends(get_current_user)) -> SchemaUserResponse:
    return user
