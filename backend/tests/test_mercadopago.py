"""Confere o formato das chamadas contra a documentação, sem acessar o Mercado Pago."""
import hashlib
import hmac
import json

import httpx
import pytest
from sqlalchemy import select

from app import pix
from app.config import settings
from app.models import Reservation

from tests.test_booking import hold_and_pix


class FakeMercadoPago:
    def __init__(self):
        self.requests = []
        self.status = "action_required"
        self.total = None

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if request.url.path == "/v1/orders":
            self.total = json.loads(request.content)["total_amount"]
        elif request.url.path.endswith("/cancel"):
            if self.status != "action_required":
                return httpx.Response(409, json={"errors": [{"code": "cannot_cancel_order"}]})
            self.status = "canceled"
        elif request.url.path.endswith("/refund"):
            self.status = "refunded"
        payment = {"payment_method": {"id": "pix", "qr_code": "00020126BR.GOV.BCB.PIX"}}
        return httpx.Response(
            200,
            json={
                "id": "ORD01ABC", "status": self.status, "total_amount": self.total,
                "transactions": {"payments": [payment]},
            },
        )


@pytest.fixture
def mp(monkeypatch):
    fake = FakeMercadoPago()
    monkeypatch.setattr(settings, "payment_provider", "mercadopago")
    monkeypatch.setattr(pix, "provider", pix.MercadoPagoPix(httpx.MockTransport(fake)))
    return fake


def notify(client, secret="segredo"):
    manifest = "id:ord01abc;request-id:req-1;ts:1700000000;"
    signature = hmac.new(secret.encode(), manifest.encode(), hashlib.sha256).hexdigest()
    return client.post(
        "/api/webhooks/mercadopago?data.id=ORD01ABC&type=order",
        headers={"x-signature": f"ts=1700000000,v1={signature}", "x-request-id": "req-1"},
        json={"action": "order.processed"},
    )


def test_order_payload(client, mp, agenda):
    code = hold_and_pix(client, agenda[0])
    request = mp.requests[0]
    body = json.loads(request.content)
    assert request.headers["x-idempotency-key"] == f"pix-{code}"
    assert body["total_amount"] == "40.00"
    assert body["external_reference"] == code
    assert body["transactions"]["payments"][0]["payment_method"] == {"id": "pix", "type": "bank_transfer"}


def test_webhook_confirms_only_what_the_api_says(client, mp, agenda):
    code = hold_and_pix(client, agenda[0])
    assert notify(client).status_code == 200  # assinado, mas a order ainda não foi paga
    assert client.get(f"/api/reservations/{code}").json()["status"] == "awaiting_pix"
    mp.status = "processed"
    notify(client)
    notify(client)  # aviso repetido
    assert client.get(f"/api/reservations/{code}").json()["status"] == "confirmed"


def test_forged_webhook_is_refused(client, mp, agenda):
    hold_and_pix(client, agenda[0])
    calls = len(mp.requests)
    assert notify(client, secret="errado").status_code == 401
    assert client.post("/api/webhooks/mercadopago?data.id=ORD01ABC").status_code == 401
    assert len(mp.requests) == calls


def test_wrong_amount_is_refunded(client, mp, db, agenda):
    code = hold_and_pix(client, agenda[0])
    mp.status, mp.total = "processed", "1.00"
    notify(client)
    assert client.get(f"/api/reservations/{code}").json()["status"] == "refunded"
    assert db.scalar(select(Reservation.paid_at).where(Reservation.code == code))


def test_giving_up_cancels_the_order(client, mp, agenda):
    code = hold_and_pix(client, agenda[0])
    assert client.delete(f"/api/reservations/{code}").status_code == 204
    assert mp.status == "canceled"
    assert client.get(f"/api/reservations/{code}").json()["status"] == "expired"
