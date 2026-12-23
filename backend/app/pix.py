"""Provedores de Pix. O resto do sistema só conhece a interface PixProvider."""
import hashlib
import hmac
import secrets
from dataclasses import dataclass
from typing import Literal, Protocol

import httpx

from app.config import settings

ChargeStatus = Literal["pending", "paid", "closed", "refunded"]


class PixError(Exception):
    pass


@dataclass
class Charge:
    id: str
    status: ChargeStatus
    amount_cents: int
    pix_code: str = ""


class PixProvider(Protocol):
    def create(self, code: str, amount_cents: int, description: str) -> Charge: ...
    def fetch(self, charge_id: str) -> Charge: ...
    def cancel(self, charge_id: str) -> None: ...
    def refund(self, charge_id: str) -> None: ...


class SimulatedPix:
    """Pix de mentira, em memória. O cliente "paga" por um botão na tela."""

    def __init__(self):
        self.charges: dict[str, Charge] = {}

    def create(self, code, amount_cents, description):
        charge_id = f"sim_{code}"
        if charge_id not in self.charges:
            text = f"PIX-DE-TESTE-SEM-VALOR-{secrets.token_hex(12)}"
            self.charges[charge_id] = Charge(charge_id, "pending", amount_cents, text)
        return self.charges[charge_id]

    def fetch(self, charge_id):
        # Depois de reiniciar o servidor a memória some: a cobrança de teste deixa de existir.
        return self.charges.get(charge_id) or Charge(charge_id, "closed", 0)

    def pay(self, charge_id):
        charge = self.charges.get(charge_id)
        if charge and charge.status == "pending":
            charge.status = "paid"

    def cancel(self, charge_id):
        charge = self.fetch(charge_id)
        if charge.status == "paid":
            raise PixError("cobrança já paga")
        charge.status = "closed"

    def refund(self, charge_id):
        self.fetch(charge_id).status = "refunded"


class DisabledPix:
    """Sem Pix. Só é chamado se sobrou cobrança de quando havia: ela fica pendente."""

    def _off(self, *_):
        raise PixError("o Pix está desligado")

    create = fetch = cancel = refund = _off


class MercadoPagoPix:
    """API Orders do Mercado Pago.

    A cobrança vale no mínimo 30 minutos lá. Como o nosso prazo é menor, o sistema
    cancela a order assim que o prazo daqui termina.
    """

    STATUSES: dict[str, ChargeStatus] = {
        "processed": "paid",
        "refunded": "refunded",
        "canceled": "closed",
        "expired": "closed",
        "failed": "closed",
    }

    def __init__(self, transport: httpx.BaseTransport | None = None):
        self.http = httpx.Client(
            base_url="https://api.mercadopago.com",
            headers={"Authorization": f"Bearer {settings.mp_access_token}"},
            timeout=8,
            transport=transport,
        )

    def _call(self, method: str, path: str, key: str | None = None, body: dict | None = None):
        headers = {"X-Idempotency-Key": key} if key else {}
        try:
            response = self.http.request(method, path, headers=headers, json=body)
            response.raise_for_status()
            return response.json()
        except httpx.HTTPStatusError as error:
            raise PixError(
                f"Mercado Pago {error.response.status_code}: {error.response.text[:300]}"
            ) from error
        except (httpx.HTTPError, ValueError) as error:
            raise PixError(f"Mercado Pago sem resposta: {error}") from error

    def _charge(self, order: dict) -> Charge:
        payments = order.get("transactions", {}).get("payments") or [{}]
        return Charge(
            id=order["id"],
            status=self.STATUSES.get(order["status"], "pending"),
            amount_cents=round(float(order["total_amount"]) * 100),
            pix_code=payments[0].get("payment_method", {}).get("qr_code", ""),
        )

    def create(self, code, amount_cents, description):
        amount = f"{amount_cents / 100:.2f}"
        payer = {"email": settings.mp_payer_email}
        if settings.mp_test:
            # Com este nome o ambiente de teste aprova o Pix sozinho.
            payer["first_name"] = "APRO"
        order = self._call(
            "POST",
            "/v1/orders",
            key=f"pix-{code}",
            body={
                "type": "online",
                "processing_mode": "automatic",
                "external_reference": code,
                "description": description,
                "total_amount": amount,
                "payer": payer,
                "transactions": {
                    "payments": [
                        {
                            "amount": amount,
                            "payment_method": {"id": "pix", "type": "bank_transfer"},
                            "expiration_time": "PT30M",
                        }
                    ]
                },
            },
        )
        charge = self._charge(order)
        if not charge.pix_code:
            raise PixError("Mercado Pago não devolveu o código Pix")
        return charge

    def fetch(self, charge_id):
        return self._charge(self._call("GET", f"/v1/orders/{charge_id}"))

    def cancel(self, charge_id):
        self._call("POST", f"/v1/orders/{charge_id}/cancel", key=f"cancel-{charge_id}")

    def refund(self, charge_id):
        self._call("POST", f"/v1/orders/{charge_id}/refund", key=f"refund-{charge_id}")


def valid_mp_signature(signature: str, request_id: str, data_id: str) -> bool:
    parts = dict(p.strip().split("=", 1) for p in signature.split(",") if "=" in p)
    received = parts.get("v1", "")
    # O id da order vem em maiúsculas, e o Mercado Pago pode assinar em minúsculas.
    for candidate in {data_id, data_id.lower()}:
        manifest = f"id:{candidate};request-id:{request_id};ts:{parts.get('ts', '')};"
        expected = hmac.new(
            settings.mp_webhook_secret.encode(), manifest.encode(), hashlib.sha256
        ).hexdigest()
        if hmac.compare_digest(expected.encode(), received.encode()):
            return True
    return False


def build_provider() -> PixProvider:
    if settings.payment_provider == "simulated":
        return SimulatedPix()
    # Com o Pix desligado, as credenciais ainda servem para terminar devoluções pendentes.
    if settings.mp_access_token:
        return MercadoPagoPix()
    return DisabledPix()


provider: PixProvider = build_provider()
