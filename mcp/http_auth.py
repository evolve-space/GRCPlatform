"""Autenticación del transporte HTTP del servidor MCP.

Cada petición debe traer ``Authorization: Bearer <token>``. El token es una
credencial de integración de GRCPlatform (ligada a una organización y a un
usuario). Aquí se comprueba, en tiempo constante, que su hash está entre los
admitidos, y después se reenvía a la API como ``X-API-Key``: la organización,
los scopes, el rol del usuario y la revocación los decide siempre la API.

El token no se escribe nunca en un log ni en un mensaje de error.

Ejecutado como script, pide un token sin mostrarlo e imprime su hash, que es lo
que se configura en ``MCP_HTTP_TOKEN_SHA256``.
"""

from __future__ import annotations

import hashlib
import hmac
import logging
from getpass import getpass
from typing import Any

from starlette.types import ASGIApp, Receive, Scope, Send

from client import token_de_la_peticion

logger = logging.getLogger("grcplatform.mcp.auth")


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def token_admitido(token: str, hashes: tuple[str, ...]) -> bool:
    """Compara contra todos los hashes sin cortar en la primera coincidencia."""
    calculado = hash_token(token)
    admitido = False
    for esperado in hashes:
        admitido |= hmac.compare_digest(calculado, esperado)
    return admitido


def extraer_bearer(cabecera: str | None) -> str | None:
    esquema, _, token = (cabecera or "").partition(" ")
    token = token.strip()
    if esquema.lower() != "bearer" or not token:
        return None
    return token


class ExigirBearer:
    """Middleware ASGI: ninguna petición HTTP llega al servidor MCP sin un token admitido."""

    def __init__(self, app: ASGIApp, hashes: tuple[str, ...]):
        if not hashes:
            raise ValueError("No se puede publicar el transporte HTTP sin tokens admitidos.")
        self._app = app
        self._hashes = hashes

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "lifespan":
            await self._app(scope, receive, send)
            return
        if scope["type"] != "http":
            await send({"type": "websocket.close", "code": 1008})
            return

        cabeceras = [v for k, v in scope["headers"] if k == b"authorization"]
        token = extraer_bearer(cabeceras[0].decode("latin-1")) if len(cabeceras) == 1 else None
        if token is None or not token_admitido(token, self._hashes):
            logger.warning("Petición HTTP rechazada: credencial ausente o no admitida.")
            await _responder_401(send)
            return
        await self._app(scope, receive, send)


async def _responder_401(send: Send) -> None:
    await send(
        {
            "type": "http.response.start",
            "status": 401,
            "headers": [(b"content-type", b"application/json"), (b"www-authenticate", b"Bearer")],
        }
    )
    await send({"type": "http.response.body", "body": b'{"error": "unauthorized"}'})


async def propagar_token(ctx: Any, call_next: Any) -> Any:
    """Middleware del SDK: las llamadas a la API que genere este mensaje usan el
    token de su propia petición HTTP (en stdio no hay petición y no cambia nada)."""
    if ctx.request is None:
        return await call_next(ctx)
    marca = token_de_la_peticion.set(extraer_bearer(ctx.request.headers.get("authorization")))
    try:
        return await call_next(ctx)
    finally:
        token_de_la_peticion.reset(marca)


if __name__ == "__main__":
    print(hash_token(getpass("Token (no se muestra): ").strip()))
