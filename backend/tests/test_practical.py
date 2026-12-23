"""O dia a dia do dono: mexer em uma data só, trocar o serviço na hora, cliente fixo e lembretes."""
from datetime import datetime, timedelta

import pytest
from sqlalchemy import select

import alerts
import regulars
import schedule
from config import settings
from models.regular import Regular
from models.reservation import Reservation
from models.service import Service

from tests.test_alerts import phone  # noqa: F401
from tests.test_booking import hold
from tests.test_schedule import MONDAY, at, booked, day_off, hours, save, times  # noqa: F401

NORMAL = 15


def change(client, day, mode, hours=None, **extra):
    return client.put(f"/api/admin/days/{day}", json={"mode": mode, "hours": hours, **extra})


def undo(client, day, reply):
    return client.put(f"/api/admin/days/{day}", json=reply.json()["before"])


def mode(client, day):
    days = client.get("/api/admin/week", params={"start": str(day)}).json()["days"]
    return next(d["mode"] for d in days if d["day"] == str(day))


def cells(client, day):
    slots = client.get("/api/admin/week", params={"start": str(day)}).json()["slots"]
    return [s for s in slots if s["start"][:10] == str(day)]


def reservation(client, start):
    return next(s["reservation"] for s in cells(client, start[:10]) if s["start"] == start)


def book(client, start, **fields):
    body = {"service_id": 1, "start": start, "nickname": "Fixo", **fields}
    return client.post("/api/admin/reservations", json=body)


# Uma data só


def test_one_day_off_and_undo(client, owner, hours):
    booked(client, at(MONDAY, "10:15"), nickname="Avisar")
    owner.put("/api/admin/slots", json={"start": at(MONDAY, "20:00"), "open": True})
    owner.put("/api/admin/slots", json={"start": at(MONDAY, "08:00"), "open": False})
    before = cells(owner, MONDAY)

    reply = change(owner, MONDAY, "off")
    assert [o["nickname"] for o in reply.json()["outside"]] == ["Avisar"]
    assert times(owner, MONDAY) == ["10:15"] and mode(owner, MONDAY) == "off"
    assert len(times(owner, MONDAY + timedelta(days=1))) == NORMAL  # o resto da semana não muda
    assert len(times(owner, MONDAY + timedelta(days=7))) == NORMAL

    assert undo(owner, MONDAY, reply).status_code == 200
    assert cells(owner, MONDAY) == before and mode(owner, MONDAY) == "usual"


def test_other_hours_on_one_day(client, owner, hours):
    booked(client, at(MONDAY, "17:00"), nickname="Tarde")
    short = {"opens": "10:00", "closes": "15:00", "lunch_start": "12:15", "lunch_end": "13:00"}
    reply = change(owner, MONDAY, "hours", short)
    assert [o["nickname"] for o in reply.json()["outside"]] == ["Tarde"]
    expected = ["10:00", "10:45", "11:30", "13:00", "13:45", "17:00"]
    assert times(owner, MONDAY) == expected and mode(owner, MONDAY) == "hours"
    # Mudar a semana padrão não apaga o que foi combinado para a data.
    save(owner, {0: {"opens": "09:00"}})
    assert times(owner, MONDAY) == expected
    assert change(owner, MONDAY, "usual").status_code == 200
    assert times(owner, MONDAY)[0] == "09:00"


def test_undo_back_to_other_hours(owner, hours):
    change(owner, MONDAY, "hours", {"opens": "10:00", "closes": "12:15"})
    reply = change(owner, MONDAY, "off")
    undo(owner, MONDAY, reply)
    assert times(owner, MONDAY) == ["10:00", "10:45", "11:30"]


def test_working_on_a_sunday_once(client, owner, hours):
    sunday = MONDAY + timedelta(days=6)
    change(owner, sunday, "hours", {"opens": "09:00", "closes": "10:30"})
    assert times(owner, sunday) == ["09:00", "09:45"]
    assert hold(client, at(sunday, "09:00")).status_code == 201
    assert times(owner, sunday + timedelta(days=7)) == []


def test_opening_one_day_inside_a_vacation(owner, hours):
    day_off(owner, MONDAY, MONDAY + timedelta(days=4))
    change(owner, MONDAY + timedelta(days=2), "usual")
    assert [len(times(owner, MONDAY + timedelta(days=d))) for d in range(6)] == [0, 0, NORMAL, 0, 0, NORMAL]
    assert len(owner.get("/api/admin/schedule").json()["days_off"]) == 2


@pytest.mark.parametrize(
    "day, body",
    [
        (MONDAY, {"mode": "hours"}),
        (MONDAY, {"mode": "off", "hours": {"opens": "08:00", "closes": "09:00"}}),
        (MONDAY, {"mode": "hours", "hours": {"opens": "12:00", "closes": "09:00"}}),
        (MONDAY, {"mode": "hours", "hours": {"opens": "12:00", "closes": "12:10"}}),
        (MONDAY, {"mode": "hours", "hours": {"opens": "08:00", "closes": "12:00", "lunch_start": "10:00"}}),
        (schedule.today() - timedelta(days=1), {"mode": "off"}),
        (schedule.today() + timedelta(weeks=schedule.HORIZON), {"mode": "off"}),
    ],
)
def test_bad_day_changes_nothing(owner, hours, day, body):
    assert owner.put(f"/api/admin/days/{day}", json=body).status_code == 422
    assert len(times(owner, MONDAY)) == NORMAL


def test_lunch_differs_by_weekday(owner, hours):
    save(owner, {5: {"lunch_start": None, "lunch_end": None}})
    assert "13:15" in times(owner, MONDAY + timedelta(days=5))
    assert "13:15" not in times(owner, MONDAY)


# Trocar o serviço na hora


def test_paid_cut_becomes_cut_and_beard(client, owner, db, hours):
    db.add(Service(name="Corte e barba", price_cents=6000))
    db.commit()
    code = booked(client, at(MONDAY, "09:30"))
    assert reservation(owner, at(MONDAY, "09:30"))["due_cents"] == 0
    reply = owner.post(f"/api/admin/reservations/{code}/services", json={"service_ids": [3]})
    assert reply.json() == {"fits": True}
    changed = reservation(owner, at(MONDAY, "09:30"))
    assert (changed["service_name"], changed["price_cents"], changed["due_cents"]) == ("Corte e barba", 6000, 2000)
    assert changed["paid"]
    # Cancelar devolve só o que entrou no Pix, e a troca não cria cobrança nova.
    assert owner.post(f"/api/admin/reservations/{code}/cancel", json={}).json()["status"] == "refunded"


def test_longer_service_takes_the_next_slot_when_free(client, owner, hours):
    code = booked(client, at(MONDAY, "09:30"))
    url = f"/api/admin/reservations/{code}/services"
    assert owner.post(url, json={"service_ids": [2]}).json() == {"fits": True}
    assert reservation(owner, at(MONDAY, "10:15"))["code"] == code
    assert owner.post(url, json={"service_ids": [1]}).json() == {"fits": True}
    assert reservation(owner, at(MONDAY, "10:15")) is None

    booked(client, at(MONDAY, "10:15"), nickname="Outro")
    assert owner.post(url, json={"service_ids": [2]}).json() == {"fits": False}
    assert reservation(owner, at(MONDAY, "10:15"))["nickname"] == "Outro"
    assert reservation(owner, at(MONDAY, "09:30"))["service_name"] == "Luzes"


def test_adding_a_service_sums_the_price_and_counts_both(owner, db, hours):
    db.add(Service(name="Barba", price_cents=2500))
    db.commit()
    book(owner, at(MONDAY, "09:30"))
    code = reservation(owner, at(MONDAY, "09:30"))["code"]
    url = f"/api/admin/reservations/{code}/services"
    assert owner.post(url, json={"service_ids": [1, 3]}).json() == {"fits": True}
    changed = reservation(owner, at(MONDAY, "09:30"))
    assert (changed["service_name"], changed["due_cents"], changed["paid"]) == ("Corte + Barba", 6500, False)
    assert reservation(owner, at(MONDAY, "10:15")) is None  # não ocupa o horário do próximo
    assert owner.post(url, json={"service_ids": []}).status_code == 422
    assert owner.post(url, json={"service_ids": [1, 99]}).status_code == 404

    row = db.scalar(select(Reservation))
    row.start_at, row.end_at = schedule.now() - timedelta(minutes=5), schedule.now()
    db.commit()
    done = owner.get("/api/admin/services/done").json()
    assert done["total"] == 1
    assert {s["name"] for s in done["month_by_service"]} == {"Corte", "Barba"}


# Cliente fixo


def test_regular_goes_on_without_end(owner, db, hours, monkeypatch):
    assert book(owner, at(MONDAY, "09:30"), every_weeks=1).json() == {"failed": []}
    count = lambda: len(db.scalars(select(Reservation.id)).all())  # noqa: E731
    first = count()
    assert first >= schedule.HORIZON - 1
    regulars.extend(db)
    assert count() == first

    real = schedule.now
    for module in ("schedule", "regulars", "booking"):
        monkeypatch.setattr(f"{module}.now", lambda: real() + timedelta(weeks=3))
    schedule.sync(db)
    regulars.extend(db)
    assert count() == first + 3


def test_every_two_weeks_and_skipped_dates(owner, hours):
    day_off(owner, MONDAY + timedelta(weeks=2))
    assert book(owner, at(MONDAY, "08:00"), every_weeks=2).json()["failed"] == [str(MONDAY + timedelta(weeks=2))]
    assert reservation(owner, at(MONDAY + timedelta(weeks=1), "08:00")) is None
    assert reservation(owner, at(MONDAY + timedelta(weeks=4), "08:00"))
    [regular] = owner.get("/api/admin/regulars").json()
    assert regular["weekday"] == 0 and regular["skipped"] == [str(MONDAY + timedelta(weeks=2))]


def test_regular_needs_the_first_date(client, owner, db, hours):
    booked(client, at(MONDAY, "08:00"))
    assert book(owner, at(MONDAY, "08:00"), every_weeks=1).status_code == 409
    assert db.scalars(select(Regular)).all() == []


def test_regular_on_a_time_that_exists_only_once(owner, db, hours):
    owner.put("/api/admin/slots", json={"start": at(MONDAY, "20:00"), "open": True})
    reply = book(owner, at(MONDAY, "20:00"), every_weeks=1)
    assert reply.status_code == 409 and "não se repete" in reply.json()["detail"]
    assert db.scalars(select(Regular)).all() == []
    assert book(owner, at(MONDAY, "20:00")).status_code == 200


def test_cancel_one_date_or_stop(owner, hours):
    book(owner, at(MONDAY, "08:00"), every_weeks=1)
    first = reservation(owner, at(MONDAY, "08:00"))
    owner.post(f"/api/admin/reservations/{first['code']}/cancel", json={})
    assert reservation(owner, at(MONDAY, "08:00")) is None
    assert reservation(owner, at(MONDAY + timedelta(weeks=1), "08:00"))
    assert owner.delete(f"/api/admin/regulars/{first['regular_id']}").status_code == 204
    assert reservation(owner, at(MONDAY + timedelta(weeks=1), "08:00")) is None
    assert owner.get("/api/admin/regulars").json() == []
    assert owner.delete(f"/api/admin/regulars/{first['regular_id']}").status_code == 404


# Lembretes


@pytest.fixture
def evening(monkeypatch):
    """Domingo, 18h30, na véspera da segunda usada nos testes."""
    moment = datetime.combine(MONDAY - timedelta(days=1), datetime.min.time(), settings.tz).replace(hour=18, minute=30)
    monkeypatch.setattr(schedule, "now", lambda: moment)
    monkeypatch.setattr(alerts, "now", lambda: moment)


def test_reminder_list(client, owner, hours, evening):
    code = booked(client, at(MONDAY, "08:00"))
    booked(client, at(MONDAY + timedelta(days=1), "08:00"), nickname="Depois")
    [row] = owner.get("/api/admin/reminders").json()
    assert (row["nickname"], row["sent"], row["phone"]) == ("Zé", False, "5511912345678")
    owner.post(f"/api/admin/reservations/{code}/reminded")
    assert owner.get("/api/admin/reminders").json()[0]["sent"]
    # Mudou de horário: precisa lembrar de novo.
    owner.post(f"/api/admin/reservations/{code}/move", json={"start": at(MONDAY, "08:45")})
    assert not owner.get("/api/admin/reminders").json()[0]["sent"]


def test_owner_is_reminded_once_in_the_evening(client, owner, phone, hours, evening):  # noqa: F811
    booked(client, at(MONDAY, "08:00"))
    alerts.remind_owner()
    alerts.remind_owner()
    assert [r["title"] for r in phone.received] == ["Amanhã você tem 1 cliente marcado"]


def test_no_reminder_without_clients(phone, hours, evening):  # noqa: F811
    alerts.remind_owner()
    assert phone.received == []


def test_new_routes_need_login(client, hours):
    for method, path in [("GET", "reminders"), ("GET", "regulars"), ("PUT", f"days/{MONDAY}"), ("DELETE", "regulars/1")]:
        assert client.request(method, f"/api/admin/{path}").status_code == 401
