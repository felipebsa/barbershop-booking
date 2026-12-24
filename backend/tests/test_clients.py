"""Procurar e corrigir clientes, desfazer cancelamento e o resumo do dono."""
from datetime import timedelta

import booking
from models.reservation import Status
from tests.test_booking import PHONE, free, hold, rewind
from tests.test_no_payment import confirm, no_payment  # noqa: F401
from tests.test_practical import hours  # noqa: F401


def book(owner, start, nickname, **extra):
    body = {"service_id": 1, "start": start, "nickname": nickname, **extra}
    assert owner.post("/api/admin/reservations", json=body).status_code == 200


def week(owner, start):
    return owner.get("/api/admin/week", params={"start": start[:10]}).json()


def booked(owner, start):
    return next(s["reservation"] for s in week(owner, start)["slots"] if s["start"] == start)


def found(owner, text):
    return [r["nickname"] for r in owner.get("/api/admin/clients", params={"q": text}).json()]


def test_search_ignores_accents_and_case(owner, agenda):
    book(owner, agenda[0], "Zé Antônio", phone=PHONE)
    book(owner, agenda[1], "Bia")
    assert found(owner, "ze anto") == ["Zé Antônio"]
    assert found(owner, "ANTÔNIO") == ["Zé Antônio"]
    assert found(owner, "91234-5678") == ["Zé Antônio"]
    assert found(owner, "%%") == found(owner, "__") == found(owner, "a\0b") == []
    assert owner.get("/api/admin/clients?q=z").status_code == 422


def test_search_shows_upcoming_first_and_not_canceled(owner, db, agenda):
    for start in agenda[:3]:
        book(owner, start, "Dudu")
    codes = [booked(owner, start)["code"] for start in agenda[:3]]
    rewind(db, codes[0], start_at=booking.now() - timedelta(days=2), end_at=booking.now() - timedelta(days=2), status=Status.NO_SHOW)
    owner.post(f"/api/admin/reservations/{codes[1]}/cancel", json={})
    rows = owner.get("/api/admin/clients?q=dudu").json()
    assert [(r["code"], r["past"], r["missed"]) for r in rows] == [(codes[2], False, False), (codes[0], True, True)]


def test_correct_name_and_phone(owner, agenda):
    book(owner, agenda[0], "Duda", phone=PHONE)
    code = booked(owner, agenda[0])["code"]
    owner.post(f"/api/admin/reservations/{code}/reminded")
    path = f"/api/admin/reservations/{code}/client"
    assert owner.put(path, json={"nickname": "Dudu", "phone": "11987654321"}).status_code == 204
    fixed = booked(owner, agenda[0])
    assert (fixed["nickname"], fixed["phone"]) == ("Dudu", "5511987654321")
    assert owner.put(path, json={"nickname": "Dudu", "phone": "123"}).status_code == 422
    assert owner.put(path, json={"nickname": "Dudu"}).status_code == 204
    assert booked(owner, agenda[0])["phone"] is None


def test_correcting_a_regular_reaches_the_next_dates(owner, hours):  # noqa: F811
    slots = [s for s in owner.get("/api/week").json()["slots"] if s["free"]]
    book(owner, slots[-1]["start"], "Leo", every_weeks=1)
    code = booked(owner, slots[-1]["start"])["code"]
    owner.put(f"/api/admin/reservations/{code}/client", json={"nickname": "Léo", "phone": PHONE})
    assert set(found(owner, "leo")) == {"Léo"}
    assert owner.get("/api/admin/regulars").json()[0]["nickname"] == "Léo"


def test_undo_cancellation(owner, agenda):
    book(owner, agenda[0], "Dudu", service_id=2)
    code = booked(owner, agenda[0])["code"]
    restore = f"/api/admin/reservations/{code}/restore"
    owner.post(f"/api/admin/reservations/{code}/cancel", json={})
    assert free(owner, agenda[0]) == [True] * 4
    assert owner.post(restore).status_code == 204
    assert owner.post(restore).status_code == 204
    assert free(owner, agenda[0]) == [False, False, True, True]

    owner.post(f"/api/admin/reservations/{code}/cancel", json={})
    book(owner, agenda[1], "Bia")
    assert owner.post(restore).status_code == 409
    assert free(owner, agenda[0]) == [True, False, True, True]


def test_undo_when_the_slot_left_the_schedule(owner, hours):  # noqa: F811
    start = [s for s in owner.get("/api/week").json()["slots"] if s["free"]][-1]["start"]
    book(owner, start, "Dudu")
    code = booked(owner, start)["code"]
    owner.put(f"/api/admin/days/{start[:10]}", json={"mode": "off"})
    owner.post(f"/api/admin/reservations/{code}/cancel", json={})
    assert start not in [s["start"] for s in week(owner, start)["slots"]]
    assert owner.post(f"/api/admin/reservations/{code}/restore").status_code == 204
    assert booked(owner, start)["code"] == code


def test_client_cancellation_shows_in_the_panel_and_stays(client, owner, no_payment, agenda):  # noqa: F811
    code = hold(client, agenda[0]).json()["code"]
    confirm(client, code)
    assert week(owner, agenda[0])["canceled_by_client"] == []
    client.post(f"/api/reservations/{code}/cancel")
    assert week(owner, agenda[0])["canceled_by_client"][0]["nickname"] == "Zé"
    assert owner.post(f"/api/admin/reservations/{code}/restore").status_code == 409


def test_missed_visits_and_money(owner, db, agenda):
    for start in agenda[:3]:
        book(owner, start, "Dudu", phone=PHONE)
    first, second, _ = [booked(owner, start)["code"] for start in agenda[:3]]
    done = {"start_at": booking.now() - timedelta(hours=1), "end_at": booking.now() - timedelta(minutes=1)}
    rewind(db, first, **done, status=Status.NO_SHOW)
    rewind(db, second, **done)
    assert booked(owner, agenda[2])["missed"] == 1
    summary = owner.get("/api/admin/services/done").json()
    assert (summary["total"], summary["total_cents"]) == (1, 4000)
