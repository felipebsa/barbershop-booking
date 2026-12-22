from typing import Literal
from zoneinfo import ZoneInfo

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str
    admin_password: str = Field(min_length=8)
    session_secret: str = Field(min_length=32)

    # Sem valor padrão de propósito: esquecer esta variável não pode liberar reserva de graça.
    payment_provider: Literal["simulated", "mercadopago"]
    mp_access_token: str = ""
    mp_webhook_secret: str = ""
    mp_payer_email: str = ""
    mp_test: bool = False

    hold_minutes: int = Field(default=2, ge=1, le=15)
    pix_minutes: int = Field(default=5, ge=2, le=25)
    lead_minutes: int = Field(default=30, ge=0)
    timezone: str = "America/Sao_Paulo"

    @model_validator(mode="after")
    def check_mercadopago(self):
        if self.payment_provider == "mercadopago":
            missing = [
                name.upper()
                for name in ("mp_access_token", "mp_webhook_secret", "mp_payer_email")
                if not getattr(self, name)
            ]
            if missing:
                raise ValueError(f"Faltam variáveis do Mercado Pago: {', '.join(missing)}")
        return self

    @property
    def tz(self) -> ZoneInfo:
        return ZoneInfo(self.timezone)


settings = Settings()
