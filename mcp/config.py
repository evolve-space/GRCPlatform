"""Configuración del servidor MCP, leída exclusivamente de variables de
entorno. Nunca hardcodear aquí una URL, un token ni ningún secreto: el
servidor MCP se comporta como un cliente externo de GRCPlatform, igual que
cualquier otra integración.

Dos modos, con credenciales distintas:

* ``stdio`` (por defecto): el propio servidor usa ``GRC_MCP_TOKEN``.
* ``streamable-http`` (hay que pedirlo): cada cliente presenta su token en
  ``Authorization: Bearer``; el servidor solo conoce los hashes admitidos
  (``MCP_HTTP_TOKEN_SHA256``) y no guarda ningún secreto en claro.
"""

import os
import re
from dataclasses import dataclass, field

_TRANSPORTES = ("stdio", "streamable-http")
_SHA256_HEX = re.compile(r"[0-9a-f]{64}")


@dataclass(frozen=True)
class McpSettings:
    api_base_url: str
    api_token: str = field(repr=False)
    transport: str
    http_port: int
    http_host: str = "127.0.0.1"
    http_token_hashes: tuple[str, ...] = ()


def _requerido(nombre: str) -> str:
    valor = os.environ.get(nombre)
    if not valor:
        raise RuntimeError(
            f"Falta la variable de entorno obligatoria {nombre}. "
            "El servidor MCP no puede arrancar sin credenciales de integración; "
            "ver docs/MCP.md."
        )
    return valor


def _hashes_admitidos() -> tuple[str, ...]:
    """Hashes SHA-256 de los tokens que pueden usar el transporte HTTP. Sin
    ninguno válido el servidor no arranca. El mensaje de error nunca repite el
    valor recibido: podría ser un token pegado por error."""
    valores = [v.strip().lower() for v in os.environ.get("MCP_HTTP_TOKEN_SHA256", "").split(",")]
    hashes = tuple(v for v in valores if v)
    if not hashes:
        raise RuntimeError(
            "El transporte HTTP exige autenticación: define MCP_HTTP_TOKEN_SHA256 con el hash "
            "SHA-256 del token (python http_auth.py). El servidor no arranca sin él; ver docs/MCP.md."
        )
    if not all(_SHA256_HEX.fullmatch(h) for h in hashes):
        raise RuntimeError(
            "MCP_HTTP_TOKEN_SHA256 debe contener hashes SHA-256 en hexadecimal (64 caracteres), "
            "separados por comas, nunca el token en claro."
        )
    return hashes


def cargar_configuracion() -> McpSettings:
    transporte = os.environ.get("MCP_TRANSPORT") or "stdio"
    if transporte not in _TRANSPORTES:
        raise RuntimeError(f"MCP_TRANSPORT debe ser uno de: {', '.join(_TRANSPORTES)}.")
    es_http = transporte == "streamable-http"
    return McpSettings(
        api_base_url=os.environ.get("GRC_API_BASE_URL", "http://localhost:8000").rstrip("/"),
        # En HTTP no hay credencial del servidor: cada petición usa la del cliente.
        api_token="" if es_http else _requerido("GRC_MCP_TOKEN"),
        transport=transporte,
        http_port=int(os.environ.get("MCP_HTTP_PORT", "8001")),
        http_host=os.environ.get("MCP_HTTP_HOST") or "127.0.0.1",
        http_token_hashes=_hashes_admitidos() if es_http else (),
    )
