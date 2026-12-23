"""Liga e desliga os avisos de reserva nova em cada aparelho do dono."""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import delete
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

import alerts
from database import get_db
from models.device import Device
from routes.auth import get_current_user
from schemas.device import SchemaAlertKey, SchemaDevice, SchemaDeviceRemove

router = APIRouter(prefix="/api/admin/devices", dependencies=[Depends(get_current_user)])


@router.get("/key")
def key() -> SchemaAlertKey:
    return SchemaAlertKey(public_key=alerts.public_key())


@router.post("", status_code=204)
def add(data: SchemaDevice, db: Session = Depends(get_db)) -> None:
    """Guarda o aparelho e já manda um aviso de teste para ele."""
    keys = data.keys.model_dump()
    device = Device(endpoint=data.endpoint, **keys)
    try:
        sent = alerts.send(device, "Avisos ligados", "Você vai saber aqui quando alguém marcar um horário.")
    except LookupError:
        sent = False
    if not sent:
        raise HTTPException(502, "Não deu para mandar o aviso de teste. Tente de novo.")
    db.execute(
        insert(Device)
        .values(endpoint=data.endpoint, **keys)
        .on_conflict_do_update(index_elements=[Device.endpoint], set_=keys)
    )
    db.commit()


@router.delete("", status_code=204)
def remove(data: SchemaDeviceRemove, db: Session = Depends(get_db)) -> None:
    db.execute(delete(Device).where(Device.endpoint == data.endpoint))
    db.commit()
