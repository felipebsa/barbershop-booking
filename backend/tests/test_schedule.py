"""Ajustes da agenda: os horários aparecem sozinhos e quem já reservou nunca perde o lugar."""
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, time, timedelta

import pytest
from sqlalchemy import func, select

import schedule
from config import settings
from models.reservation import Reservation, Status
from models.service import Service
from models.slot import Slot

from tests.test_agenda import starts
from tests.test_booking import PHONE, hold, hold_and_pix

MONDAY = schedule.monday(schedule.today()) + timedelta(days=7)


@pytest.fixture
def hours(db):
    """A agenda padrão, com todos os horários criados."""
    db.add_all([Service(name="Corte", price_cents=4000), Service(name="Luzes", price_cents=9000, slots=2)])
    db.commit()
    schedule.sync(db)


def at(day, clock):
    return datetime.combine(day, time.fromisoformat(clock), settings.tz).isoformat()


def times(client, day):
    return [s[11:] for s in starts(client, day) if s[:10] == str(day)]


def save(client, hours=None, **changes):
    """Muda só o que foi pedido. `hours`: {dia da semana: campos}."""
    data = client.get("/api/admin/schedule").json()
    data.pop("days_off")
    for day in data["days"]:
        day.update((hours or {}).get(day["weekday"], {}))
    return client.put("/api/admin/schedule", json={**data, **changes})


def day_off(client, first, last=None):
    body = {"start_date": str(first), "end_date": str(last or first)}
    return client.post("/api/admin/days-off", json=body)


def booked(client, start, service_id=1, nickname="Zé"):
    code = hold_and_pix(client, start, service_id, nickname)
    client.post(f"/api/simulator/{code}/pay")
    return code


def test_default_hours_are_ready(owner, hours):
    expected = ["08:00", "08:45", "09:30", "10:15", "11:00", "11:45", "12:30"]
    expected += ["14:00", "14:45", "15:30", "16:15", "17:00", "17:45", "18:30", "19:15"]
    assert times(owner, MONDAY) == expected
    assert times(owner, MONDAY + timedelta(days=5)) == expected
    assert times(owner, MONDAY + timedelta(days=6)) == []


def test_changing_interval_hours_and_lunch(owner, hours):
    reply = save(
        owner,
        {5: {"opens": "09:00", "closes": "13:00"}, 6: {"works": True, "opens": "10:00", "closes": "12:00"}, 0: {"works": False}},
        slot_minutes=60, lunch_start="12:00", lunch_end="13:30",
    )
    assert reply.status_code == 200 and reply.json() == []
    assert times(owner, MONDAY) == []
    tuesday = times(owner, MONDAY + timedelta(days=1))
    assert tuesday == ["08:00", "09:00", "10:00", "11:00", "13:30", "14:30", "15:30", "16:30", "17:30", "18:30"]
    assert times(owner, MONDAY + timedelta(days=5)) == ["09:00", "10:00", "11:00"]
    assert times(owner, MONDAY + timedelta(days=6)) == ["10:00", "11:00"]


def test_lunch_can_be_turned_off(owner, hours):
    save(owner, slot_minutes=60, lunch_start=None, lunch_end=None)
    assert len(times(owner, MONDAY)) == 12


def test_booking_survives_a_new_interval(client, owner, hours):
    code = booked(client, at(MONDAY, "08:45"))
    assert save(owner, slot_minutes=60).json() == []  # continua dentro do expediente
    # 8h e 9h bateriam na reserva das 8h45 às 9h30.
    assert times(owner, MONDAY)[:3] == ["08:45", "10:00", "11:00"]
    assert client.get(f"/api/reservations/{code}").json()["status"] == "confirmed"

    # Cancelada, o horário antigo some e os de 1 hora ocupam o lugar.
    owner.post(f"/api/admin/reservations/{code}/cancel", json={})
    assert times(owner, MONDAY)[:3] == ["08:00", "09:00", "10:00"]


def test_owner_is_told_who_is_outside_the_new_hours(client, owner, hours):
    booked(client, at(MONDAY, "08:00"), nickname="Cedo")
    booked(client, at(MONDAY, "10:15"), nickname="Meio")
    outside = save(owner, {0: {"opens": "10:00"}}).json()
    assert [(o["nickname"], o["start"]) for o in outside] == [("Cedo", at(MONDAY, "08:00"))]
    assert "08:00" in times(owner, MONDAY)
    assert save(owner, weeks_visible=2).json() == []  # não repete o aviso antigo


def test_booking_beside_lunch_change_is_reported(client, owner, hours):
    booked(client, at(MONDAY, "11:45"), service_id=2, nickname="Luzes")  # até 13h15
    assert [o["nickname"] for o in save(owner, lunch_start="12:30", lunch_end="13:30").json()] == ["Luzes"]


def test_customer_mid_checkout_keeps_the_slot(client, owner, hours):
    code = hold(client, at(MONDAY, "08:45")).json()["code"]
    save(owner, {0: {"works": False}})
    reply = client.post(f"/api/reservations/{code}/pix", json={"nickname": "Zé", "phone": PHONE})
    assert reply.json()["status"] == "awaiting_pix"
    client.delete(f"/api/reservations/{code}")  # desistiu: o horário não volta para a agenda
    assert times(owner, MONDAY) == []


@pytest.mark.parametrize(
    "days, changes",
    [
        ({0: {"opens": "18:00", "closes": "09:00"}}, {}),
        ({0: {"opens": "08:00", "closes": "08:30"}}, {}),
        ({}, {"lunch_start": "14:00", "lunch_end": "13:00"}),
        ({}, {"lunch_start": None}),
        ({}, {"slot_minutes": 7}),
        ({}, {"weeks_visible": 5}),
        ({}, {"days": []}),
    ],
)
def test_bad_settings_change_nothing(owner, hours, days, changes):
    before = owner.get("/api/admin/schedule").json()
    assert save(owner, days, **changes).status_code == 422
    assert owner.get("/api/admin/schedule").json() == before
    assert len(times(owner, MONDAY)) == 15


@pytest.mark.parametrize("weeks", [1, 2, 4])
def test_customer_sees_only_the_chosen_weeks(client, owner, hours, weeks):
    save(owner, {d: {"works": True} for d in range(7)}, weeks_visible=weeks)
    last = schedule.today() + timedelta(days=7 * weeks - 1)

    def public(day):
        slots = client.get("/api/week", params={"start": str(day)}).json()["slots"]
        return [s for s in slots if s["start"][:10] == str(day)]

    assert public(last) and not public(last + timedelta(days=1))
    assert client.get("/api/week").json()["last_week"] == str(schedule.monday(last))
    assert hold(client, at(last, "10:15")).status_code == 201
    assert hold(client, at(last + timedelta(days=1), "10:15")).status_code == 409
    # O dono enxerga além, para marcar cliente fixo.
    assert times(owner, last + timedelta(days=1))


def test_day_off_keeps_bookings_and_can_be_undone(client, owner, hours):
    booked(client, at(MONDAY, "10:15"), nickname="Avisar")
    owner.put("/api/admin/slots", json={"start": at(MONDAY, "20:00"), "open": True})
    reply = day_off(owner, MONDAY, MONDAY + timedelta(days=2))
    assert [o["nickname"] for o in reply.json()] == ["Avisar"]
    assert times(owner, MONDAY) == ["10:15"]
    assert times(owner, MONDAY + timedelta(days=2)) == [] and times(owner, MONDAY + timedelta(days=3))
    assert day_off(owner, MONDAY + timedelta(days=2)).status_code == 409  # já está de folga

    week = owner.get("/api/admin/week", params={"start": str(MONDAY)}).json()
    assert owner.delete(f"/api/admin/days-off/{week['days_off'][0]['id']}").status_code == 204
    assert len(times(owner, MONDAY)) == 15


def test_day_off_validation(owner, hours):
    assert day_off(owner, MONDAY, MONDAY - timedelta(days=1)).status_code == 422
    assert day_off(owner, date(2020, 1, 1)).status_code == 422
    assert owner.delete("/api/admin/days-off/99").status_code == 404


def test_slot_closed_by_hand_stays_closed(client, owner, db, hours):
    start = at(MONDAY, "09:30")
    assert owner.put("/api/admin/slots", json={"start": start, "open": False}).status_code == 204
    schedule.sync(db)
    save(owner, weeks_visible=3)
    assert "09:30" not in times(owner, MONDAY)
    assert hold(client, start).status_code == 409
    public = client.get("/api/week", params={"start": str(MONDAY)}).json()["slots"]
    assert start not in [s["start"] for s in public]
    owner.put("/api/admin/slots", json={"start": start, "open": True})
    assert len(times(owner, MONDAY)) == 15


def test_extra_slot_survives_new_settings(owner, hours):
    sunday = MONDAY + timedelta(days=6)
    owner.put("/api/admin/slots", json={"start": at(sunday, "09:00"), "open": True})
    save(owner, slot_minutes=60)
    assert times(owner, sunday) == ["09:00"]
    owner.put("/api/admin/slots", json={"start": at(sunday, "09:00"), "open": False})
    assert times(owner, sunday) == []


def test_saving_while_customers_book(client, owner, db, hours):
    """Mudança de ajustes e reservas ao mesmo tempo: ninguém perde o lugar, nada se sobrepõe."""

    def customer(i):
        start = at(MONDAY + timedelta(days=i % 5), ["08:00", "09:30", "14:00"][i % 3])
        reply = client.post(
            "/api/reservations", json={"service_id": 1, "start": start}, headers={"x-real-ip": f"10.0.0.{i}"}
        )
        if reply.status_code == 201 and i % 4 == 0:
            client.delete(f"/api/reservations/{reply.json()['code']}")
        return reply.status_code

    def settings_change(i):
        return save(owner, slot_minutes=[60, 45][i % 2]).status_code

    with ThreadPoolExecutor(10) as pool:
        saves = [pool.submit(settings_change, i) for i in range(8)]
        customers = [pool.submit(customer, i) for i in range(40)]
    assert {s.result() for s in saves} == {200}
    assert {c.result() for c in customers} <= {201, 409}
    held = db.scalars(select(Reservation)).all()
    linked = db.scalars(select(Slot).where(Slot.reservation_id.is_not(None))).all()
    assert held and {s.reservation_id for s in linked} == {r.id for r in held}


def test_sync_is_stable(db, hours):
    ids = lambda: db.scalars(select(Slot.id).order_by(Slot.id)).all()  # noqa: E731
    before = ids()
    schedule.sync(db)
    assert before and ids() == before


def test_fixed_client_repeats_and_reports_failures(owner, hours):
    day_off(owner, MONDAY + timedelta(weeks=3))
    body = {"service_id": 1, "start": at(MONDAY, "08:00"), "nickname": "Fixo", "weeks": 11}
    failed = owner.post("/api/admin/reservations", json=body).json()["failed"]
    assert [f[:10] for f in failed] == [str(MONDAY + timedelta(weeks=3))]


def finished(db, ago, service="Corte", status=Status.CONFIRMED):
    end = schedule.now() - ago
    code = f"c{db.scalar(select(func.count()).select_from(Reservation))}"
    db.add(
        Reservation(
            code=code, status=status, nickname="Zé", service_name=service, price_cents=4000,
            start_at=end - timedelta(minutes=45), end_at=end,
        )
    )
    db.commit()
    return code


def test_done_counter(client, owner, db, monkeypatch):
    # Meio-dia de uma quinta, 17 de dezembro de 2026.
    noon = datetime(2026, 12, 17, 12, tzinfo=settings.tz)
    monkeypatch.setattr(schedule, "now", lambda: noon)
    monkeypatch.setattr("routes.service.now", lambda: noon)
    monkeypatch.setattr("booking.now", lambda: noon)
    code = finished(db, timedelta(hours=1))
    finished(db, timedelta(hours=2), "Luzes")
    finished(db, timedelta(days=2))
    finished(db, timedelta(days=10))
    finished(db, timedelta(days=40))
    finished(db, timedelta(hours=-3))  # ainda vai acontecer
    finished(db, timedelta(hours=3), status=Status.CANCELED)

    done = owner.get("/api/admin/services/done").json()
    assert [done[k] for k in ("today", "week", "month", "total")] == [2, 3, 4, 5]
    assert done["month_by_service"] == [{"name": "Corte", "count": 3}, {"name": "Luzes", "count": 1}]

    url = f"/api/admin/reservations/{code}/attendance"
    assert owner.post(url, json={"came": False}).status_code == 204
    assert owner.get("/api/admin/services/done").json()["total"] == 4
    assert client.get(f"/api/reservations/{code}").json()["status"] == "confirmed"
    owner.post(url, json={"came": True})
    assert owner.get("/api/admin/services/done").json()["total"] == 5


def test_no_show_only_after_the_time(client, owner, hours):
    code = booked(client, at(MONDAY, "08:00"))
    reply = owner.post(f"/api/admin/reservations/{code}/attendance", json={"came": False})
    assert reply.status_code == 409
