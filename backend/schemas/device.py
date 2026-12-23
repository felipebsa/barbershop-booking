from pydantic import BaseModel, Field


class SchemaDeviceKeys(BaseModel):
    p256dh: str = Field(pattern=r"^[\w-]{80,100}=*$")
    auth: str = Field(pattern=r"^[\w-]{16,30}=*$")


class SchemaDevice(BaseModel):
    """O que o navegador devolve em PushSubscription.toJSON()."""

    endpoint: str = Field(pattern=r"^https://", max_length=1000)
    keys: SchemaDeviceKeys


class SchemaDeviceRemove(BaseModel):
    endpoint: str


class SchemaAlertKey(BaseModel):
    public_key: str
