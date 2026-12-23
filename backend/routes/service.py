from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from database import get_db
from models.reservation import Reservation, Status
from models.service import Service
from routes.auth import get_current_user
from schedule import midnight, monday, now, today
from schemas.service import SchemaDone, SchemaService, SchemaServiceCount, SchemaServiceResponse

router = APIRouter(prefix="/api/admin/services", dependencies=[Depends(get_current_user)])


@router.get("")
def get_all(db: Session = Depends(get_db)) -> list[SchemaServiceResponse]:
    return db.scalars(select(Service).order_by(Service.price_cents, Service.id)).all()


@router.post("", status_code=201)
def create(data: SchemaService, db: Session = Depends(get_db)) -> SchemaServiceResponse:
    service = Service(**data.model_dump())
    db.add(service)
    db.commit()
    return service


@router.put("/{service_id}")
def update(service_id: int, data: SchemaService, db: Session = Depends(get_db)) -> SchemaServiceResponse:
    service = db.get(Service, service_id)
    if not service:
        raise HTTPException(404, "Serviço não encontrado.")
    for field, value in data.model_dump().items():
        setattr(service, field, value)
    db.commit()
    return service


@router.get("/done")
def done(db: Session = Depends(get_db)) -> SchemaDone:
    finished = (Reservation.status == Status.CONFIRMED, Reservation.end_at <= now())
    tomorrow = midnight(today() + timedelta(days=1))
    month_start = midnight(today().replace(day=1))

    def since(start):
        return func.count().filter(Reservation.start_at >= start, Reservation.start_at < tomorrow)

    day, week, month, total = db.execute(
        select(since(midnight(today())), since(midnight(monday(today()))), since(month_start), func.count())
        .select_from(Reservation)
        .where(*finished)
    ).one()
    service_name = func.unnest(Reservation.services).label("service")
    by_service = db.execute(
        select(service_name, func.count())
        .where(*finished, Reservation.start_at >= month_start)
        .group_by(service_name)
        .order_by(func.count().desc(), service_name)
    )
    return SchemaDone(
        today=day,
        week=week,
        month=month,
        total=total,
        month_by_service=[SchemaServiceCount(name=name, count=count) for name, count in by_service],
    )
