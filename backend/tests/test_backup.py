"""A cópia só vale se der para restaurar: salva, restaura em outro banco e compara tudo."""
import os
import subprocess
import sys
from pathlib import Path

import pytest
from sqlalchemy import create_engine, text

import backup
from database import Base, engine

from tests.test_booking import hold_and_pix

HERE = Path(__file__).resolve().parents[1]


@pytest.fixture
def other_db():
    url = engine.url.set(database=f"{engine.url.database}_copia")
    with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as connection:
        connection.execute(text(f'DROP DATABASE IF EXISTS "{url.database}"'))
        connection.execute(text(f'CREATE DATABASE "{url.database}"'))
    other = create_engine(url)
    yield other
    other.dispose()
    with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as connection:
        connection.execute(text(f'DROP DATABASE "{url.database}"'))


def restore(other, path):
    env = {**os.environ, "DATABASE_URL": other.url.render_as_string(hide_password=False)}
    return subprocess.run(
        [sys.executable, "backup.py", "restore", str(path)], cwd=HERE, env=env, capture_output=True, text=True
    )


def rows(source):
    with source.connect() as connection:
        return {
            t.name: sorted(map(repr, connection.execute(t.select()).all())) for t in Base.metadata.sorted_tables
        }


def test_restored_copy_is_identical(client, owner, agenda, other_db, tmp_path):
    code = hold_and_pix(client, agenda[0], nickname='Zé, o "Rápido"\nda esquina')
    client.post(f"/api/simulator/{code}/pay")
    owner.post("/api/admin/days-off", json={"start_date": "2090-01-01", "end_date": "2090-01-02"})
    before = rows(engine)
    path = backup.save(tmp_path)
    result = restore(other_db, path)
    assert result.returncode == 0, result.stderr
    assert rows(other_db) == before and before["reservations"] and before["users"]
    with other_db.begin() as connection:  # o próximo cadastro não repete número
        connection.execute(
            text("INSERT INTO services (name, price_cents, slots, active) VALUES ('Novo', 1000, 1, true)")
        )
    # Banco em uso: recusa e não mexe em nada.
    again = restore(other_db, path)
    assert again.returncode != 0 and "banco novo" in again.stderr
    assert len(rows(other_db)["services"]) == 3
