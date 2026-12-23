from pydantic import BaseModel


class SchemaToken(BaseModel):
    access_token: str
    token_type: str = "bearer"


class SchemaUserResponse(BaseModel):
    id: int
    username: str
    model_config = {"from_attributes": True}
