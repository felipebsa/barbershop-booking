from typing import Literal
from zoneinfo import ZoneInfo

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str
    admin_username: str = Field(default="dono", min_length=3, max_length=40)
    admin_password: str = Field(min_length=8, max_length=72)  # 72 é o limite do bcrypt
    secret_key: str = Field(min_length=32)
    token_expire_days: int = Field(default=30, ge=1, le=90)

    # Sem valor padrão de propósito: esquecer esta variável não pode liberar reserva de graça.
    # none: sem pagamento pelo site, o cliente paga na barbearia.
    payment_provider: Literal["none", "simulated", "mercadopago"]
    mp_access_token: str = ""
    mp_webhook_secret: str = ""
    mp_payer_email: str = ""
    mp_test: bool = False

    hold_minutes: int = Field(default=2, ge=1, le=15)
    pix_minutes: int = Field(default=5, ge=2, le=25)
    lead_minutes: int = Field(default=30, ge=0)
    # Com Pix, até quantas horas antes o cliente desmarca sozinho e recebe de volta.
    # Use o mesmo número de horasParaCancelar em frontend/src/barbearia.ts.
    cancel_hours: int = Field(default=6, ge=0, le=72)
    railway_public_domain: str = ""  # o Railway preenche sozinho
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
    def contact(self) -> str:
        """Quem manda os avisos. O serviço de push exige um endereço ou e-mail de contato."""
        if self.railway_public_domain:
            return f"https://{self.railway_public_domain}"
        return "mailto:contato@example.com"

    @property
    def tz(self) -> ZoneInfo:
        return ZoneInfo(self.timezone)


settings = Settings()
