from datetime import datetime, timedelta, timezone

import pytest
from jose import jwt

from config import settings
from routes import agenda, client as clients, device, reminder, schedule, service
from routes.auth import ensure_owner


def login(client, password="senha-de-teste", username="dono", **kwargs):
    form = {"username": username, "password": password}
    return client.post("/api/auth/login", data=form, **kwargs)


def me(client, token):
    return client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"}).status_code


def forge(key=settings.secret_key, **changes):
    payload = {"sub": "1", "ver": 1, "exp": datetime.now(timezone.utc) + timedelta(days=1)}
    return jwt.encode({**payload, **changes}, key, algorithm="HS256")


def test_login_returns_a_working_token(client):
    reply = login(client).json()
    assert reply["token_type"] == "bearer"
    assert me(client, reply["access_token"]) == 200


def test_every_admin_route_requires_a_token(client):
    routes = [r for router in (agenda.router, clients.router, schedule.router, service.router, device.router, reminder.router) for r in router.routes]
    assert len(routes) >= 12
    for route in routes:
        path = route.path.replace("{day_off_id}", "1").replace("{service_id}", "1")
        for method in route.methods:
            assert client.request(method, path, json={}).status_code == 401, (method, path)


@pytest.mark.parametrize(
    "token",
    [
        "lixo",
        forge(key="y" * 32),
        forge(exp=datetime.now(timezone.utc) - timedelta(seconds=1)),
        forge(sub="999"),
        forge(sub="abc"),
        forge(ver=2),
    ],
)
def test_bad_tokens_are_refused(client, token):
    assert me(client, token) == 401


def test_unsigned_token_is_refused(client):
    # {"alg":"none"} com o mesmo conteúdo de um token válido
    body = forge().split(".")[1]
    assert me(client, f"eyJhbGciOiJub25lIiwidHlwIjoiSldUIn0.{body}.") == 401


def test_wrong_user_and_wrong_password_look_the_same(client):
    replies = [login(client, password="errada"), login(client, username="outro")]
    assert [r.status_code for r in replies] == [401, 401]
    assert replies[0].json() == replies[1].json()


def test_login_blocks_guessing(client):
    headers = {"x-real-ip": "10.0.0.9"}
    codes = [login(client, password=f"errada{i}", headers=headers).status_code for i in range(9)]
    assert codes == [401] * 8 + [429]
    assert login(client).status_code == 200  # outro IP continua entrando


def test_changing_the_password_drops_old_tokens(client, db, monkeypatch):
    token = login(client).json()["access_token"]
    ensure_owner(db)  # reiniciar sem mudar nada mantém o login
    assert me(client, token) == 200
    monkeypatch.setattr(settings, "admin_password", "senha-nova-123")
    ensure_owner(db)
    assert me(client, token) == 401
    assert login(client).status_code == 401
    assert login(client, password="senha-nova-123").status_code == 200
