"""Proteções que valem para todas as rotas: tamanho do pedido e cabeçalhos do navegador."""
from starlette.datastructures import MutableHeaders
from starlette.responses import JSONResponse

MAX_BODY = 64 * 1024  # o maior pedido do painel tem poucos KB

HEADERS = {
    # Só código do próprio site roda, e ninguém põe o painel dentro de outra página.
    "Content-Security-Policy": (
        "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
        "img-src 'self' data:; font-src 'self' data:; object-src 'none'; base-uri 'none'; "
        "form-action 'self'; frame-ancestors 'none'"
    ),
    "X-Frame-Options": "DENY",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "strict-origin-when-cross-origin",
}


class BodyTooLarge(Exception):
    pass


class Protection:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)

        started = False
        read = 0

        async def send_protected(message):
            nonlocal started
            if message["type"] == "http.response.start":
                started = True
                headers = MutableHeaders(scope=message)
                for name, value in HEADERS.items():
                    headers.setdefault(name, value)
                if scope["path"].startswith("/api/"):
                    headers.setdefault("Cache-Control", "no-store")
            await send(message)

        async def receive_limited():
            nonlocal read
            message = await receive()
            read += len(message.get("body", b""))
            if read > MAX_BODY:
                raise BodyTooLarge
            return message

        async def refuse(detail: str, status: int):
            await JSONResponse({"detail": detail}, status)(scope, receive, send_protected)

        if "\0" in scope["path"]:  # o PostgreSQL não aceita esse caractere
            return await refuse("Endereço inválido.", 400)
        length = dict(scope["headers"]).get(b"content-length", b"")
        if length.isdigit() and int(length) > MAX_BODY:
            return await refuse("Pedido grande demais.", 413)
        try:
            await self.app(scope, receive_limited, send_protected)
        except BodyTooLarge:
            if not started:
                await refuse("Pedido grande demais.", 413)
