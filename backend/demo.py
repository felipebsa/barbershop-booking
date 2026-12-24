"""Preenche um banco vazio com serviços e clientes inventados, para testar no computador.

    docker compose exec site python demo.py
"""
import random
from datetime import timedelta

from sqlalchemy import select, text

import booking
import regulars
import schedule
from database import SessionLocal
from models.reservation import Status
from models.service import Service
from models.slot import Slot

SERVICES = [("Corte", 3500, 1), ("Barba", 2500, 1), ("Corte com luzes", 9000, 2)]
NAMES = ["Dudu", "Marcão", "Rafa", "Neto", "Juninho", "Caio", "Beto", "Tico", "Seu Zé", "Bia"]


def fill() -> None:
    pick = random.Random(5)
    with SessionLocal() as db:
        if db.scalar(text("SELECT EXISTS (SELECT 1 FROM reservations) OR EXISTS (SELECT 1 FROM services)")):
            raise SystemExit("Este banco já tem dados. Nada foi mudado.")
        db.add_all(Service(name=name, price_cents=price, slots=slots) for name, price, slots in SERVICES)
        db.commit()
        cut, beard, _ = services = db.scalars(select(Service).order_by(Service.id)).all()
        schedule.sync(db)

        # O que já passou, para a agenda dos últimos dias e a contagem de serviços feitos.
        first = schedule.today() - timedelta(days=14)
        past = schedule.hours_between(db, first, schedule.today())
        for day, hours in past.items():
            for start, end in schedule.day_periods(day, hours, 45) if hours else []:
                if start >= schedule.now():
                    continue
                slot = Slot(start_at=start, end_at=end)
                db.add(slot)
                if pick.random() < 0.45:
                    service = pick.choice([cut, cut, beard])
                    booking.attach(
                        db,
                        [slot],
                        status=Status.NO_SHOW if pick.random() < 0.05 else Status.CONFIRMED,
                        nickname=pick.choice(NAMES),
                        service_name=service.name,
                        price_cents=service.price_cents,
                    )
        db.commit()

        starts = db.scalars(select(Slot.start_at).order_by(Slot.start_at)).all()
        now = schedule.now()
        regulars.add(db, cut.id, next(s for s in starts if s > now + timedelta(days=1)), "Léo", None, 1)
        for start in starts:
            days = (start - now) / timedelta(days=1)
            chance = 0.5 if days < 2 else 0.3 if days < 7 else 0.1 if days < 21 else 0
            if pick.random() >= chance:
                continue
            try:
                # Sem WhatsApp: número inventado pode ser de alguém. Para testar, marque com o seu.
                booking.book_by_owner(db, pick.choice(services[:2] + services).id, start, pick.choice(NAMES))
            except booking.BookingError:
                db.rollback()
    print("Pronto. Abra http://localhost:4000/painel e entre com dono e navalha123.")


if __name__ == "__main__":
    fill()
