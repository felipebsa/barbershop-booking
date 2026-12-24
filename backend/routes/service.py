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

    cents = func.coalesce(func.sum(Reservation.price_cents), 0)
    columns = []
    for start in (midnight(today()), midnight(monday(today())), month_start):
        period = (Reservation.start_at >= start, Reservation.start_at < tomorrow)
        columns += [
            func.count().filter(*period),
            func.coalesce(func.sum(Reservation.price_cents).filter(*period), 0),
        ]
    day, day_cents, week, week_cents, month, month_cents, total, total_cents = db.execute(
        select(*columns, func.count(), cents).select_from(Reservation).where(*finished)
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
        today_cents=day_cents,
        week_cents=week_cents,
        month_cents=month_cents,
        total_cents=total_cents,
        month_by_service=[SchemaServiceCount(name=name, count=count) for name, count in by_service],
    )
