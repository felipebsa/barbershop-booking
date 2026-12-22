from datetime import date, timedelta

from app import pix

from tests.test_booking import hold_and_pix


def starts(client, day):
    week = client.get("/api/admin/week", params={"start": day}).json()
    return [s["start"][:16] for s in week["slots"]]


def test_panel_requires_login(client):
    assert client.get("/api/admin/week").status_code == 401
    assert client.put("/api/admin/slots", json={}).status_code == 401
    client.cookies.set("painel", "forjado")
    assert client.get("/api/admin/week").status_code == 401


def test_login_blocks_guessing(client):
    headers = {"x-real-ip": "10.0.0.9"}
    codes = [
        client.post("/api/admin/login", json={"password": f"errada{i}"}, headers=headers).status_code
        for i in range(9)
    ]
    assert codes == [401] * 8 + [429]


def test_fill_and_copy_weeks(owner):
    monday = date.today() + timedelta(days=7 - date.today().weekday())
    owner.post(
        "/api/admin/week/fill",
        json={
            "week": str(monday), "weekdays": [0, 5], "start": "08:00", "end": "20:00",
            "break_start": "13:15", "break_end": "14:00", "minutes": 45,
        },
    )
    source = starts(owner, monday)
    assert len(source) == 30
    times = [s[11:] for s in source[:15]]
    assert times[6:8] == ["12:30", "14:00"] and times[-1] == "19:15"

    # A semana de destino tinha um horário a mais: ele sai, porque está livre.
    extra = monday + timedelta(days=16)
    owner.put("/api/admin/slots", json={"start": f"{extra}T20:00:00-03:00", "open": True})
    assert owner.post("/api/admin/week/copy", json={"week": str(monday), "weeks": 4}).status_code == 204
    for offset in range(1, 5):
        target = monday + timedelta(weeks=offset)
        assert len(starts(owner, target)) == 30
        assert f"{target}T08:45" in starts(owner, target)


def test_copy_keeps_reserved_slots(client, owner, agenda):
    day = date.fromisoformat(agenda[0][:10])
    code = hold_and_pix(client, agenda[0])
    client.post(f"/api/simulator/{code}/pay")
    owner.post("/api/admin/week/copy", json={"week": str(day - timedelta(days=7)), "weeks": 1})
    assert starts(owner, day) == [agenda[0][:16]]


def test_reserved_slot_cannot_be_closed(client, owner, agenda):
    hold_and_pix(client, agenda[0])
    body = {"start": agenda[0], "open": False}
    assert owner.put("/api/admin/slots", json=body).status_code == 409
    assert owner.put("/api/admin/slots", json={**body, "start": agenda[1]}).status_code == 204
    owner.delete(f"/api/admin/days/{agenda[0][:10]}")
    assert starts(owner, agenda[0][:10]) == [agenda[0][:16]]


def test_overlapping_slot_is_ignored(owner, agenda):
    odd = agenda[0].replace("T09:00", "T09:10")
    owner.put("/api/admin/slots", json={"start": odd, "open": True})
    assert len(starts(owner, agenda[0][:10])) == 4


def test_owner_books_and_cancels_without_pix(client, owner, agenda):
    body = {"service_id": 2, "start": agenda[0], "nickname": "Do zap"}
    assert owner.post("/api/admin/reservations", json=body).json() == {"failed": []}
    slot = owner.get("/api/admin/week", params={"start": agenda[0][:10]}).json()["slots"][1]
    assert slot["reservation"]["nickname"] == "Do zap" and not slot["reservation"]["paid"]
    code = slot["reservation"]["code"]
    assert owner.post(f"/api/admin/reservations/{code}/cancel", json={}).json()["status"] == "canceled"
    assert not pix.provider.charges


def test_price_change_keeps_old_reservation(client, owner, agenda):
    code = hold_and_pix(client, agenda[0])
    owner.put("/api/admin/services/1", json={"name": "Corte", "price_cents": 9900})
    assert client.post(f"/api/simulator/{code}/pay").json()["status"] == "confirmed"
    assert client.get(f"/api/reservations/{code}").json()["price_cents"] == 4000


def test_changing_duration_replaces_free_slots(client, owner, agenda):
    day = date.fromisoformat(agenda[0][:10])
    hold_and_pix(client, agenda[0])
    body = {"week": str(day), "weekdays": [day.weekday()], "start": "09:00", "end": "12:00", "minutes": 45}
    assert owner.post("/api/admin/week/fill", json=body).status_code == 204
    # 9h segue com a reserva de 30 minutos e o de 9h-9h45 não entra por cima dela.
    assert [s[11:] for s in starts(owner, day)] == ["09:00", "09:45", "10:30", "11:15"]


def test_fixed_client_repeats_and_reports_failures(owner, agenda):
    owner.post("/api/admin/week/copy", json={"week": agenda[0][:10], "weeks": 2})
    body = {"service_id": 1, "start": agenda[0], "nickname": "Fixo", "weeks": 4}
    failed = owner.post("/api/admin/reservations", json=body).json()["failed"]
    expected = [str(date.fromisoformat(agenda[0][:10]) + timedelta(weeks=w)) for w in (3,)]
    assert [f[:10] for f in failed] == expected


def test_move_keeps_payment(client, owner, agenda):
    code = hold_and_pix(client, agenda[0], service_id=2)
    client.post(f"/api/simulator/{code}/pay")
    # Anda um horário: o segundo já era dele mesmo.
    assert owner.post(f"/api/admin/reservations/{code}/move", json={"start": agenda[1]}).status_code == 204
    week = owner.get("/api/admin/week", params={"start": agenda[0][:10]}).json()["slots"]
    assert [bool(s["reservation"]) for s in week] == [False, True, True, False]
    assert week[1]["reservation"]["paid"]
    # O último não comporta dois horários, e a reserva fica onde estava.
    assert owner.post(f"/api/admin/reservations/{code}/move", json={"start": agenda[3]}).status_code == 409
    again = owner.get("/api/admin/week", params={"start": agenda[0][:10]}).json()["slots"]
    assert again == week


def test_cancel_without_refund_frees_the_slot(client, owner, agenda):
    code = hold_and_pix(client, agenda[0])
    client.post(f"/api/simulator/{code}/pay")
    reply = owner.post(f"/api/admin/reservations/{code}/cancel", json={"refund": False})
    assert reply.json()["status"] == "canceled"
    assert [c.status for c in pix.provider.charges.values()] == ["paid"]
    assert client.get("/api/week", params={"start": agenda[0][:10]}).json()["slots"][0]["free"]
