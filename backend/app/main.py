import logging
import threading
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text

from app.booking import BookingError, settle_due
from app.database import SessionLocal, engine
from app.routes import admin, auth, public
from app.security import ensure_owner

logging.basicConfig(level=logging.INFO)
STATIC = Path(__file__).resolve().parents[1] / "static"  # site pronto do Astro


def clock(stop: threading.Event) -> None:
    while not stop.wait(3):
        try:
            settle_due()
        except Exception:
            logging.getLogger("clock").exception("Falha na rotina de reservas")


@asynccontextmanager
async def lifespan(app: FastAPI):
    with SessionLocal() as db:
        ensure_owner(db)
    stop = threading.Event()
    thread = threading.Thread(target=clock, args=(stop,), daemon=True)
    thread.start()
    yield
    stop.set()


app = FastAPI(title="Agenda da barbearia", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)


@app.exception_handler(BookingError)
def booking_error(request: Request, error: BookingError):
    return JSONResponse({"detail": error.message}, error.status_code)


@app.get("/api/health")
def health():
    with engine.connect() as connection:
        connection.execute(text("SELECT 1"))
    return {"ok": True}


app.include_router(public.router)
app.include_router(auth.router)
app.include_router(admin.router)

if STATIC.is_dir():
    app.mount("/", StaticFiles(directory=STATIC, html=True))
