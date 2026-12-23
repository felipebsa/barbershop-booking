import pix

from tests.test_booking import hold_and_pix


def starts(client, day):
    """Horários da semana de `day`, sem os fechados à mão."""
    week = client.get("/api/admin/week", params={"start": day}).json()
    return [s["start"][:16] for s in week["slots"] if not s["closed"]]


def test_reserved_slot_cannot_be_closed(client, owner, agenda):
    hold_and_pix(client, agenda[0])
    body = {"start": agenda[0], "open": False}
    assert owner.put("/api/admin/slots", json=body).status_code == 409
    assert owner.put("/api/admin/slots", json={**body, "start": agenda[1]}).status_code == 204
    assert starts(owner, agenda[0][:10]) == [agenda[0][:16], agenda[2][:16], agenda[3][:16]]


def test_overlapping_slot_is_refused(owner, agenda):
    odd = agenda[0].replace("T09:00", "T09:10")
    assert owner.put("/api/admin/slots", json={"start": odd, "open": True}).status_code == 409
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
