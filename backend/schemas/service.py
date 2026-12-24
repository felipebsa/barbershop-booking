from typing import Annotated

from pydantic import BaseModel, Field, StringConstraints


class SchemaService(BaseModel):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=60, pattern=r"^[^\x00]*$")]
    price_cents: int = Field(ge=100, le=1_000_000)
    slots: int = Field(default=1, ge=1, le=8)
    active: bool = True


class SchemaServiceResponse(SchemaService):
    id: int
    model_config = {"from_attributes": True}


class SchemaServiceCount(BaseModel):
    name: str
    count: int


class SchemaDone(BaseModel):
    """Serviços feitos: reservas confirmadas que já terminaram, sem contar as faltas."""

    today: int
    week: int
    month: int
    total: int
    today_cents: int
    week_cents: int
    month_cents: int
    total_cents: int
    month_by_service: list[SchemaServiceCount]
