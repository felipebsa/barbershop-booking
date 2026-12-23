"""Cópia do banco em um arquivo só, para guardar fora do Railway.

    python backup.py save
    python backup.py restore agenda-2026-12-23.zip

Usa a DATABASE_URL do ambiente ou do .env. O arquivo tem nome e WhatsApp de clientes: guarde em
lugar seguro. A restauração só aceita banco vazio, para nunca apagar uma agenda em uso.
"""
import sys
import zipfile
from datetime import datetime
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import text

from config import settings
from database import Base, engine
from models import device, regular, reservation, schedule, service, slot, user  # noqa: F401

VERSION_FILE = "version.txt"
CONFIG = Path(__file__).with_name("alembic.ini")


def save(folder: Path = Path(".")) -> Path:
    path = folder / f"agenda-{datetime.now(settings.tz):%Y-%m-%d-%H%M%S}.zip"
    with engine.connect().execution_options(isolation_level="REPEATABLE READ") as connection:
        cursor = connection.connection.cursor()
        version = connection.scalar(text("SELECT version_num FROM alembic_version"))
        with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
            archive.writestr(VERSION_FILE, version)
            for table in Base.metadata.sorted_tables:
                columns = ", ".join(c.name for c in table.columns)
                with archive.open(f"{table.name}.csv", "w") as file:
                    cursor.copy_expert(f"COPY {table.name} ({columns}) TO STDOUT WITH CSV HEADER", file)
    return path


def restore(path: Path) -> None:
    with zipfile.ZipFile(path) as archive:
        config = Config(CONFIG)
        config.set_main_option("script_location", str(CONFIG.with_name("alembic")))
        with engine.connect() as connection:
            if connection.scalar(text("SELECT to_regclass('reservations')")):
                used = connection.scalar(
                    text("SELECT EXISTS (SELECT 1 FROM reservations) OR EXISTS (SELECT 1 FROM services)")
                )
                if used:
                    raise SystemExit("Este banco já tem reservas ou serviços. Restaure em um banco novo.")
        command.upgrade(config, archive.read(VERSION_FILE).decode())
        names = [n.removesuffix(".csv") for n in archive.namelist() if n != VERSION_FILE]
        known = {table.name: table for table in Base.metadata.sorted_tables}
        with engine.begin() as connection:
            cursor = connection.connection.cursor()
            connection.execute(text(f"TRUNCATE {', '.join(n for n in names if n in known)} CASCADE"))
            for name in names:
                if name not in known:
                    raise SystemExit(f"Arquivo desconhecido na cópia: {name}")
                with archive.open(f"{name}.csv") as file:
                    columns = file.readline().decode().strip()
                    cursor.copy_expert(f"COPY {name} ({columns}) FROM STDIN WITH CSV", file)
                key = columns.split(",")[0]
                sequence = connection.scalar(text(f"SELECT pg_get_serial_sequence('{name}', '{key}')"))
                if sequence:
                    connection.execute(
                        text(f"SELECT setval('{sequence}', COALESCE(max({key}), 0) + 1, false) FROM {name}")
                    )
        command.upgrade(config, "head")


if __name__ == "__main__":
    match sys.argv[1:]:
        case ["save"]:
            print(f"Cópia salva em {save()}")
        case ["restore", file]:
            restore(Path(file))
            print("Cópia restaurada.")
        case _:
            raise SystemExit(__doc__)
