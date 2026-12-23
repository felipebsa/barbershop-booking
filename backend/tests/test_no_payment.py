"""Modo sem Pix: a reserva vale na hora e o cliente paga na barbearia."""
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta

import pytest
from sqlalchemy import update

import booking
import pix
from config import settings
from models.reservation import Reservation

from tests.test_booking import PHONE, expire, free, hold, hold_and_pix, status


@pytest.fixture
def no_payment(monkeypatch):
    monkeypatch.setattr(settings, "payment_provider", "none")
    monkeypatch.setattr(pix, "provider", pix.DisabledPix())


def confirm(client, code, nickname="Zé"):
    return client.post(f"/api/reservations/{code}/confirm", json={"nickname": nickname, "phone": PHONE})


def test_booking_is_confirmed_without_pix(client, owner, no_payment, agenda):
    assert client.get("/api/config").json()["payment"] == "none"
    code = hold(client, agenda[0]).json()["code"]
    reply = confirm(client, code).json()
    assert reply["status"] == "confirmed" and reply["pix_code"] is None
    booking.settle_due()
    assert free(client, agenda[0]) == [False, True, True, True]
    week = owner.get("/api/admin/week", params={"start": agenda[0][:10]}).json()
    assert week["slots"][0]["reservation"]["paid"] is False
    assert owner.post(f"/api/admin/reservations/{code}/cancel", json={}).json()["status"] == "canceled"
    assert free(client, agenda[0])[0]


def test_expired_hold_cannot_be_confirmed(client, db, no_payment, agenda):
    code = hold(client, agenda[0]).json()["code"]
    expire(db, code)
    assert confirm(client, code).status_code == 410
    assert hold(client, agenda[0]).status_code == 201


def test_simultaneous_clicks_have_one_winner(client, no_payment, agenda):
    with ThreadPoolExecutor(8) as pool:
        codes = list(pool.map(lambda _: hold(client, agenda[0]).status_code, range(8)))
    assert codes.count(201) == 1


def test_one_client_cannot_fill_the_schedule(client, no_payment, agenda):
    held = [hold(client, start).json()["code"] for start in agenda]  # segura os quatro de uma vez
    assert [confirm(client, code).status_code for code in held] == [200, 200, 200, 429]
    client.delete(f"/api/reservations/{held[3]}")
    assert hold(client, agenda[3]).status_code == 429


def test_free_confirmation_is_refused_when_pix_is_on(client, agenda):
    code = hold(client, agenda[0]).json()["code"]
    assert confirm(client, code).status_code == 409
    assert status(client, code) == "held"


def test_pix_is_refused_when_payment_is_off(client, no_payment, agenda):
    code = hold(client, agenda[0]).json()["code"]
    reply = client.post(f"/api/reservations/{code}/pix", json={"nickname": "Zé", "phone": PHONE})
    assert reply.status_code == 409


def test_turning_pix_off_releases_unpaid_charge(client, db, monkeypatch, agenda):
    code = hold_and_pix(client, agenda[0])
    monkeypatch.setattr(settings, "payment_provider", "none")
    monkeypatch.setattr(pix, "provider", pix.DisabledPix())
    past = booking.now() - timedelta(minutes=3)
    db.execute(update(Reservation).where(Reservation.code == code).values(expires_at=past))
    db.commit()
    booking.settle_due()
    assert status(client, code) == "expired"
    assert free(client, agenda[0])[0]
