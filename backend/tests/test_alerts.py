"""Avisos no celular, contra um serviço de push de mentira que decifra o que recebe."""
import base64
import json
import os
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import http_ece
import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from jose import jwt
from sqlalchemy import func, select

import alerts
from config import settings
from models.device import Device
from models.reservation import Reservation
from routes.auth import ensure_owner

from tests.test_booking import PHONE, hold, hold_and_pix


def b64(raw):
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


class Phone:
    """Faz o papel do navegador e do serviço de push."""

    def __init__(self):
        self.key = ec.generate_private_key(ec.SECP256R1())
        self.auth = os.urandom(16)
        self.received, self.status, self.headers = [], 201, {}
        phone = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                body = self.rfile.read(int(self.headers["Content-Length"]))
                phone.headers = self.headers
                if phone.status == 201:
                    text = http_ece.decrypt(body, private_key=phone.key, auth_secret=phone.auth)
                    phone.received.append(json.loads(text))
                self.send_response(phone.status)
                self.end_headers()

            def log_message(self, *_):
                pass

        self.server = HTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.endpoint = f"http://127.0.0.1:{self.server.server_port}/push"
        point = self.key.public_key().public_bytes(Encoding.X962, PublicFormat.UncompressedPoint)
        self.keys = {"p256dh": b64(point), "auth": b64(self.auth)}


@pytest.fixture
def phone(db):
    phone = Phone()
    db.add(Device(endpoint=phone.endpoint, **phone.keys))
    db.commit()
    yield phone
    phone.server.shutdown()


def devices(db):
    return db.scalar(select(func.count()).select_from(Device))


def test_new_booking_is_announced_once(client, phone, agenda):
    code = hold_and_pix(client, agenda[0], nickname="Dudu")
    alerts.send_pending()
    assert phone.received == []  # ainda não pagou
    client.post(f"/api/simulator/{code}/pay")
    alerts.send_pending()
    alerts.send_pending()
    assert len(phone.received) == 1
    assert phone.received[0]["title"].startswith("Dudu marcou ") and "às 09:00" in phone.received[0]["title"]
    assert phone.received[0]["body"] == "Corte. Pago no Pix."


def test_message_is_signed_with_the_key_the_browser_got(client, owner, phone, agenda):
    client.post(f"/api/simulator/{hold_and_pix(client, agenda[0])}/pay")
    alerts.send_pending()
    public = owner.get("/api/admin/devices/key").json()["public_key"]
    assert f"k={public}" in phone.headers["Authorization"]
    token = phone.headers["Authorization"].split("t=")[1].split(",")[0]
    pem = alerts._private_key().public_key().public_bytes(Encoding.PEM, PublicFormat.SubjectPublicKeyInfo)
    claims = jwt.decode(token, pem.decode(), algorithms=["ES256"], audience=phone.endpoint.removesuffix("/push"))
    assert claims["sub"] == settings.contact


def test_owner_bookings_are_not_announced(owner, phone, agenda):
    owner.post("/api/admin/reservations", json={"service_id": 1, "start": agenda[0], "nickname": "Fixo"})
    alerts.send_pending()
    assert phone.received == []


def test_failed_alert_is_retried_and_dead_device_is_dropped(client, db, phone, agenda):
    client.post(f"/api/simulator/{hold_and_pix(client, agenda[0])}/pay")
    phone.status = 500
    alerts.send_pending()
    phone.status = 201
    alerts.send_pending()
    assert len(phone.received) == 1

    client.post(f"/api/simulator/{hold_and_pix(client, agenda[1])}/pay")
    phone.status = 410
    alerts.send_pending()
    assert devices(db) == 0


def test_booking_works_without_any_device(client, db, agenda):
    client.post(f"/api/simulator/{hold_and_pix(client, agenda[0])}/pay")
    alerts.send_pending()
    assert db.scalar(select(Reservation.notified_at)) is not None


def test_turning_alerts_on_and_off(owner, db, monkeypatch):
    sent = []
    monkeypatch.setattr(alerts, "send", lambda device, *text: sent.append(text) or True)
    fake = Phone()
    body = {"endpoint": "https://push.example.com/abc", "keys": fake.keys, "expirationTime": None}
    assert owner.post("/api/admin/devices", json=body).status_code == 204
    assert owner.post("/api/admin/devices", json=body).status_code == 204  # ligar de novo não duplica
    assert len(sent) == 2 and devices(db) == 1
    owner.request("DELETE", "/api/admin/devices", json={"endpoint": body["endpoint"]})
    assert devices(db) == 0
    assert owner.post("/api/admin/devices", json={**body, "endpoint": "http://interno"}).status_code == 422
    monkeypatch.setattr(alerts, "send", lambda *_: False)
    assert owner.post("/api/admin/devices", json=body).status_code == 502
    assert devices(db) == 0


def test_new_password_drops_devices(db, phone, monkeypatch):
    monkeypatch.setattr(settings, "admin_password", "senha-nova-123")
    ensure_owner(db)
    assert devices(db) == 0


@pytest.mark.parametrize(
    "typed, saved",
    [
        (PHONE, "5511912345678"),
        ("+55 11 91234-5678", "5511912345678"),
        ("011912345678", "5511912345678"),
        ("55912345678", "5555912345678"),  # DDD 55, no Rio Grande do Sul
        ("1145678901", "551145678901"),
        ("912345678", None),
        ("11 81234-5678", None),
        ("", None),
    ],
)
def test_phone_formats(client, owner, agenda, typed, saved):
    code = hold(client, agenda[0]).json()["code"]
    reply = client.post(f"/api/reservations/{code}/pix", json={"nickname": "Zé", "phone": typed})
    assert reply.status_code == (200 if saved else 422)
    if saved:
        week = owner.get("/api/admin/week", params={"start": agenda[0][:10]}).json()
        assert week["slots"][0]["reservation"]["phone"] == saved
        public = client.get(f"/api/reservations/{code}").text + client.get("/api/week").text
        assert saved not in public  # só o dono vê
