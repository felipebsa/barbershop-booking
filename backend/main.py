import logging
import threading
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text

import regulars
import schedule
from alerts import remind_owner, send_pending
from booking import BookingError, settle_due
from database import SessionLocal, engine
from routes.agenda import router as agenda_router
from routes.auth import ensure_owner
from routes.auth import router as auth_router
from routes.booking import router as booking_router
from routes.client import router as client_router
from routes.device import router as device_router
from routes.reminder import router as reminder_router
from routes.schedule import router as schedule_router
from routes.service import router as service_router
from security import Protection

logging.basicConfig(level=logging.INFO)
STATIC = Path(__file__).resolve().parent / "static"  # site pronto do Astro


def alert_clock(stop: threading.Event) -> None:
    """Separado do outro relógio: um aviso lento não pode atrasar a conferência do Pix."""
    while not stop.wait(3):
        try:
            send_pending()
            remind_owner()
        except Exception:
            logging.getLogger("alerts").exception("Falha nos avisos")


def clock(stop: threading.Event) -> None:
    turns = 0
    while not stop.wait(3):
        turns += 1
        try:
            settle_due()
            if turns % 20 == 0:  # a cada minuto; à meia-noite, abre o dia novo no fim da agenda
                with SessionLocal() as db:
                    schedule.sync(db)
                    regulars.extend(db)
        except Exception:
            logging.getLogger("clock").exception("Falha na rotina de reservas")


@asynccontextmanager
async def lifespan(app: FastAPI):
    with SessionLocal() as db:
        ensure_owner(db)
        schedule.sync(db)
    stop = threading.Event()
    for target in (clock, alert_clock):
        threading.Thread(target=target, args=(stop,), daemon=True).start()
    yield
    stop.set()


app = FastAPI(title="Agenda da barbearia", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
app.add_middleware(Protection)


@app.exception_handler(BookingError)
def booking_error(request: Request, error: BookingError):
    return JSONResponse({"detail": error.message}, error.status_code)


@app.get("/api/health")
def health():
    with engine.connect() as connection:
        connection.execute(text("SELECT 1"))
    return {"ok": True}


app.include_router(auth_router)
app.include_router(booking_router)
app.include_router(agenda_router)
app.include_router(client_router)
app.include_router(schedule_router)
app.include_router(service_router)
app.include_router(reminder_router)
app.include_router(device_router)

if STATIC.is_dir():
    app.mount("/", StaticFiles(directory=STATIC, html=True))
