from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta

from sqlalchemy import select, update

import booking
import pix
from models.reservation import Reservation, Status
from models.slot import Slot

PHONE = "(11) 91234-5678"


def hold(client, start, service_id=1):
    return client.post("/api/reservations", json={"service_id": service_id, "start": start})


def hold_and_pix(client, start, service_id=1, nickname="Zé"):
    code = hold(client, start, service_id).json()["code"]
    response = client.post(f"/api/reservations/{code}/pix", json={"nickname": nickname, "phone": PHONE})
    assert response.status_code == 200, response.text
    return code


def free(client, start):
    slots = client.get("/api/week", params={"start": start[:10]}).json()["slots"]
    return [s["free"] for s in slots]


def status(client, code):
    return client.get(f"/api/reservations/{code}").json().get("status")


def rewind(db, code, **fields):
    db.execute(update(Reservation).where(Reservation.code == code).values(**fields))
    db.commit()


def expire(db, code):
    rewind(db, code, expires_at=booking.now() - timedelta(seconds=1))


def charge_of(db, code):
    return db.scalar(select(Reservation.charge_id).where(Reservation.code == code))


def test_paid_reservation_is_confirmed(client, agenda):
    code = hold_and_pix(client, agenda[0])
    assert free(client, agenda[0]) == [False, True, True, True]
    assert client.post(f"/api/simulator/{code}/pay").json()["status"] == "confirmed"


def test_simultaneous_clicks_have_one_winner(client, agenda):
    with ThreadPoolExecutor(12) as pool:
        codes = list(pool.map(lambda _: hold(client, agenda[0]).status_code, range(12)))
    assert sorted(set(codes)) == [201, 409] and codes.count(201) == 1


def test_overlapping_services_do_not_share_a_slot(client, agenda):
    """Corte e barba às 9h e às 9h30 disputam o horário das 9h30."""
    for _ in range(5):
        with ThreadPoolExecutor(2) as pool:
            results = list(pool.map(lambda s: hold(client, s, 2), agenda[:2]))
        winners = [r for r in results if r.status_code == 201]
        assert len(winners) == 1
        client.delete(f"/api/reservations/{winners[0].json()['code']}")


def test_long_service_needs_consecutive_slots(client, agenda):
    assert hold(client, agenda[3], 2).status_code == 409
    assert hold(client, agenda[0], 2).status_code == 201
    assert free(client, agenda[0]) == [False, False, True, True]


def test_abandoned_hold_is_released(client, db, agenda):
    code = hold(client, agenda[0]).json()["code"]
    expire(db, code)
    late = client.post(f"/api/reservations/{code}/pix", json={"nickname": "Zé", "phone": PHONE})
    assert late.status_code == 410
    assert hold(client, agenda[0]).status_code == 201


def test_unpaid_pix_expires_and_charge_is_canceled(client, db, agenda):
    code = hold_and_pix(client, agenda[0])
    expire(db, code)
    booking.settle_due()
    assert status(client, code) == "expired"
    assert free(client, agenda[0])[0]
    assert pix.provider.fetch(charge_of(db, code)).status == "closed"


def test_payment_at_the_last_second_wins(client, db, agenda):
    code = hold_and_pix(client, agenda[0])
    pix.provider.pay(charge_of(db, code))  # pagou, mas o aviso não chegou
    expire(db, code)
    booking.settle_due()
    assert status(client, code) == "confirmed"


def test_lost_notification_is_recovered(client, db, agenda):
    code = hold_and_pix(client, agenda[0])
    pix.provider.pay(charge_of(db, code))
    rewind(db, code, checked_at=booking.now() - timedelta(seconds=11))
    booking.settle_due()
    assert status(client, code) == "confirmed"


def expired_with_open_charge(client, db, monkeypatch, start):
    """O provedor ficou fora do ar na hora de cancelar, então a cobrança continua pagável."""

    def down(charge_id):
        raise pix.PixError("fora do ar")

    code = hold_and_pix(client, start)
    monkeypatch.setattr(pix.provider, "cancel", down)
    expire(db, code)
    booking.settle_due()
    assert status(client, code) == "awaiting_pix"  # ainda segura
    rewind(db, code, expires_at=booking.now() - timedelta(minutes=3))
    booking.settle_due()
    assert status(client, code) == "expired"
    pix.provider.pay(charge_of(db, code))
    rewind(db, code, checked_at=booking.now() - timedelta(minutes=2))
    return code


def test_late_payment_recovers_a_free_slot(client, db, monkeypatch, agenda):
    code = expired_with_open_charge(client, db, monkeypatch, agenda[0])
    booking.settle_due()
    assert status(client, code) == "confirmed"
    assert not free(client, agenda[0])[0]


def test_late_payment_is_refunded_when_slot_was_taken(client, db, monkeypatch, agenda):
    code = expired_with_open_charge(client, db, monkeypatch, agenda[0])
    other = hold(client, agenda[0]).json()["code"]
    booking.settle_due()
    assert status(client, code) == "refunded"
    assert pix.provider.fetch(charge_of(db, code)).status == "refunded"
    assert status(client, other) == "held"


def test_failed_refund_is_retried(client, owner, db, monkeypatch, agenda):
    code = hold_and_pix(client, agenda[0])
    client.post(f"/api/simulator/{code}/pay")
    refund = pix.provider.refund

    def down(charge_id):
        raise pix.PixError("fora do ar")

    monkeypatch.setattr(pix.provider, "refund", down)
    assert owner.post(f"/api/admin/reservations/{code}/cancel", json={}).json()["status"] == "refund_pending"
    monkeypatch.setattr(pix.provider, "refund", refund)
    rewind(db, code, checked_at=booking.now() - timedelta(minutes=2))
    booking.settle_due()
    assert status(client, code) == "refunded"


def test_double_tap_creates_one_charge(client, agenda):
    code = hold(client, agenda[0]).json()["code"]
    with ThreadPoolExecutor(4) as pool:
        replies = list(
            pool.map(
                lambda _: client.post(f"/api/reservations/{code}/pix", json={"nickname": "Zé", "phone": PHONE}).json(),
                range(4),
            )
        )
    assert len({r["pix_code"] for r in replies}) == 1 and len(pix.provider.charges) == 1


def test_one_client_cannot_hold_everything(client, db, agenda):
    codes = []
    for i in range(6):
        response = hold(client, agenda[i % 4])
        codes.append(response.status_code)
        db.execute(update(Reservation).values(status=Status.HELD))
        db.execute(update(Slot).values(reservation_id=None))
        db.commit()
    assert codes == [201] * 5 + [429]


def test_public_week_never_shows_names(client, agenda):
    code = hold_and_pix(client, agenda[0], nickname="Segredo")
    client.post(f"/api/simulator/{code}/pay")
    assert "Segredo" not in client.get("/api/week", params={"start": agenda[0][:10]}).text
