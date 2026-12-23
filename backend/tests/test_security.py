"""Pedidos malformados ou exagerados: recusar sem erro 500 e sem dar pista."""
from concurrent.futures import ThreadPoolExecutor

import pytest

from routes.auth import MAX_FAILURES, failures
from security import MAX_BODY


def try_login(client, username="dono", password="errada12", ip="198.51.100.1"):
    form = {"username": username, "password": password}
    return client.post("/api/auth/login", data=form, headers={"X-Real-IP": ip})


def test_pages_and_api_have_protection_headers(client):
    headers = client.get("/api/health").headers
    assert "frame-ancestors 'none'" in headers["content-security-policy"]
    assert headers["x-content-type-options"] == "nosniff"
    assert headers["cache-control"] == "no-store"


def test_big_request_is_refused_with_and_without_declared_size(client):
    big = b"x" * (MAX_BODY + 1)
    assert client.post("/api/reservations", content=big).status_code == 413
    assert client.post("/api/reservations", content=iter([big])).status_code in (400, 413)


@pytest.mark.parametrize("username", ["dono", "ninguem"])
def test_null_character_does_not_reveal_who_exists(client, username):
    assert try_login(client, username, "a\0b").status_code == 401
    assert try_login(client, username + "\0", "abc").status_code == 401


def test_parallel_logins_do_not_pass_the_limit(client):
    with ThreadPoolExecutor(20) as pool:
        codes = list(pool.map(lambda _: try_login(client).status_code, range(20)))
    assert codes.count(401) == MAX_FAILURES
    assert codes.count(429) == 20 - MAX_FAILURES


def test_one_address_does_not_lock_another(client):
    for _ in range(MAX_FAILURES + 1):
        blocked = try_login(client)
    assert blocked.status_code == 429
    assert try_login(client, password="senha-de-teste", ip="198.51.100.2").status_code == 200


def test_ipv6_counts_the_whole_network(client):
    for i in range(MAX_FAILURES):
        try_login(client, ip=f"2001:db8:1:1::{i + 1:x}")
    assert try_login(client, ip="2001:db8:1:1:ffff::9").status_code == 429
    assert try_login(client, ip="2001:db8:1:2::1").status_code == 401


def test_old_failures_are_forgotten(client):
    failures["203.0.113.9"] = [-1e9]
    try_login(client)
    assert "203.0.113.9" not in failures


def test_impossible_dates_and_characters_are_refused(owner):
    assert owner.get("/api/week?start=9999-12-31").status_code == 422
    assert owner.get("/api/admin/week?start=0001-01-01").status_code == 422
    assert owner.get("/api/reservations/a%00b").status_code == 400
    off = {"start_date": "2026-01-01", "end_date": "9999-12-31"}
    assert owner.post("/api/admin/days-off", json=off).status_code == 422
    service = {"name": "Cor\0te", "price_cents": 3000}
    assert owner.post("/api/admin/services", json=service).status_code == 422


def test_null_in_the_nickname_is_refused(client, agenda):
    held = client.post("/api/reservations", json={"service_id": 1, "start": agenda[0]}).json()
    data = {"nickname": "a\0bc", "phone": "11987654321"}
    assert client.post(f"/api/reservations/{held['code']}/pix", json=data).status_code == 422
