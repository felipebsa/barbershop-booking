"""O cliente desmarca sozinho pelo site."""
from datetime import timedelta

import alerts
import booking
import pix
from tests.test_alerts import phone  # noqa: F401
from tests.test_booking import charge_of, free, hold, hold_and_pix, rewind, status
from tests.test_no_payment import confirm, no_payment  # noqa: F401


def cancel(client, code):
    return client.post(f"/api/reservations/{code}/cancel")


def test_unpaid_booking_is_canceled_and_owner_is_told(client, no_payment, phone, agenda):  # noqa: F811
    code = hold(client, agenda[0]).json()["code"]
    assert confirm(client, code).json()["can_cancel"] is True
    alerts.send_pending()
    assert cancel(client, code).json()["status"] == "canceled"
    assert cancel(client, code).status_code == 200  # toque duplo
    assert free(client, agenda[0])[0]
    alerts.send_pending()
    alerts.send_pending()
    titles = [message["title"] for message in phone.received]
    assert len(titles) == 2 and titles[1].startswith("Zé desmarcou ")


def test_paid_booking_is_refunded(client, agenda, db):
    code = hold_and_pix(client, agenda[0])
    client.post(f"/api/simulator/{code}/pay")
    assert cancel(client, code).json()["status"] == "refunded"
    assert pix.provider.fetch(charge_of(db, code)).status == "refunded"
    assert free(client, agenda[0])[0]


def test_paid_booking_close_to_the_time_is_kept(client, agenda, db):
    code = hold_and_pix(client, agenda[0])
    client.post(f"/api/simulator/{code}/pay")
    rewind(db, code, start_at=booking.now() + timedelta(hours=5))
    assert client.get(f"/api/reservations/{code}").json()["can_cancel"] is False
    assert cancel(client, code).status_code == 409
    assert status(client, code) == "confirmed"


def test_past_unfinished_and_unknown_bookings_are_refused(client, no_payment, agenda, db):  # noqa: F811
    code = hold(client, agenda[0]).json()["code"]
    assert cancel(client, code).status_code == 409
    confirm(client, code)
    rewind(db, code, start_at=booking.now() - timedelta(minutes=1))
    assert cancel(client, code).status_code == 409
    assert cancel(client, "nao-existe").status_code == 404


def test_owner_cancellation_does_not_announce(client, owner, no_payment, phone, agenda):  # noqa: F811
    code = hold(client, agenda[0]).json()["code"]
    confirm(client, code)
    alerts.send_pending()
    owner.post(f"/api/admin/reservations/{code}/cancel", json={})
    alerts.send_pending()
    assert len(phone.received) == 1
