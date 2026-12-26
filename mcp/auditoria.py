"""Auditoría de cada llamada a una herramienta.

El servidor MCP no toca la base de datos: comunica cada ejecución a la API
(``POST /api/v1/mcp/tool-executions``) con el token de quien la pidió, y la API
la atribuye a su usuario y organización y depura los parámetros.

Si no se puede registrar una consulta que ha devuelto datos, los datos no se
entregan. Una escritura ya hecha no se oculta (ocultarla invitaría a repetirla);
la propia API la audita además por su cuenta.
"""

from __future__ import annotations

import logging
import re
from typing import Any

import httpx

from client import GRCApiClient, GRCApiError

logger = logging.getLogger("grcplatform.mcp.auditoria")

HERRAMIENTAS_DE_ESCRITURA = frozenset({"create_risk"})
_NOMBRE_DE_HERRAMIENTA = re.compile(r"[a-z0-9_]{1,64}")
_AVISO_SIN_AUDITORIA = (
    "No se ha podido registrar la llamada en el registro de auditoría, así que no se "
    "devuelven datos. Inténtalo de nuevo más tarde."
)


def _desenlace(resultado: dict[str, Any]) -> tuple[str, int | None]:
    if resultado.get("isError"):
        return "error", None
    contenido = resultado.get("structuredContent")
    if isinstance(contenido, dict) and contenido.get("error") is True:
        codigo = contenido.get("status_code")
        return ("denied" if codigo in (401, 403) else "error"), codigo
    return "ok", None


def crear_auditoria(client: GRCApiClient) -> Any:
    """Middleware del SDK que audita ``tools/call`` en cualquier transporte."""

    async def _registrar(nombre: str, argumentos: Any, desenlace: str, codigo: int | None) -> bool:
        try:
            await client.record_tool_execution(
                tool=nombre,
                parameters=argumentos if isinstance(argumentos, dict) else {},
                outcome=desenlace,
                status_code=codigo,
            )
        except (GRCApiError, httpx.HTTPError) as exc:
            # Sin parámetros ni credenciales en el log: solo qué herramienta y qué fallo.
            logger.error("No se pudo auditar la herramienta %s (%s).", nombre, type(exc).__name__)
            return False
        return True

    async def auditar(ctx: Any, call_next: Any) -> Any:
        if ctx.method != "tools/call":
            return await call_next(ctx)

        parametros = ctx.params or {}
        nombre = parametros.get("name")
        if not isinstance(nombre, str) or not _NOMBRE_DE_HERRAMIENTA.fullmatch(nombre):
            nombre = "desconocida"
        argumentos = parametros.get("arguments")

        try:
            resultado = await call_next(ctx)
        except Exception:
            await _registrar(nombre, argumentos, "error", None)
            raise

        desenlace, codigo = _desenlace(resultado)
        registrado = await _registrar(nombre, argumentos, desenlace, codigo)
        if not registrado and desenlace == "ok" and nombre not in HERRAMIENTAS_DE_ESCRITURA:
            sobre = {k: v for k, v in resultado.items() if k != "structuredContent"}
            return sobre | {"content": [{"type": "text", "text": _AVISO_SIN_AUDITORIA}], "isError": True}
        return resultado

    return auditar
