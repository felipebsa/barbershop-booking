import os

os.environ["DATABASE_URL"] = os.environ.get(
    "TEST_DATABASE_URL", "postgresql://postgres:postgres@localhost:5432/barbearia_test"
)
os.environ["ADMIN_PASSWORD"] = "senha-de-teste"
os.environ["ADMIN_USERNAME"] = "dono"
os.environ["SECRET_KEY"] = "x" * 32
os.environ["PAYMENT_PROVIDER"] = "simulated"
os.environ["MP_WEBHOOK_SECRET"] = "segredo"

from datetime import datetime, time, timedelta

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import text

from app import pix
from app.config import settings
from app.database import SessionLocal, engine
from app.main import app
from app.models import Service, Slot
from app.routes import auth
from app.security import ensure_owner, pwd_context

pwd_context.update(bcrypt__rounds=4)  # hash barato, só nos testes


@pytest.fixture(scope="session", autouse=True)
def schema():
    with engine.begin() as connection:
        connection.execute(text("DROP SCHEMA public CASCADE; CREATE SCHEMA public"))
    command.upgrade(Config("alembic.ini"), "head")


@pytest.fixture(autouse=True)
def clean(schema, monkeypatch):
    with engine.begin() as connection:
        connection.execute(text("TRUNCATE slots, reservations, services, users RESTART IDENTITY CASCADE"))
    auth.failures.clear()
    with SessionLocal() as session:
        ensure_owner(session)
    monkeypatch.setattr(pix, "provider", pix.SimulatedPix())


@pytest.fixture
def db():
    with SessionLocal() as session:
        yield session


@pytest.fixture
def client():
    # Sem "with": o relógio não roda sozinho, os testes chamam settle_due quando querem.
    return TestClient(app)


@pytest.fixture
def owner(client):
    form = {"username": "dono", "password": "senha-de-teste"}
    token = client.post("/api/auth/login", data=form).json()["access_token"]
    client.headers["Authorization"] = f"Bearer {token}"
    return client


@pytest.fixture
def agenda(db):
    """Dois serviços e quatro horários seguidos daqui a sete dias, às 9h."""
    day = datetime.now(settings.tz).date() + timedelta(days=7)
    first = datetime.combine(day, time(9), settings.tz)
    step = timedelta(minutes=30)
    starts = [first + step * i for i in range(4)]
    db.add_all([Slot(start_at=s, end_at=s + step) for s in starts])
    db.add_all(
        [Service(name="Corte", price_cents=4000), Service(name="Corte e barba", price_cents=6000, slots=2)]
    )
    db.commit()
    return [s.isoformat() for s in starts]
