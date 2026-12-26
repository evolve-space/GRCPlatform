"""Punto de entrada del servidor MCP de GRCPlatform.

Arquitectura obligatoria (ver docs/MCP.md y docs/ARCHITECTURE.md):

    Claude / cliente MCP -> este servidor MCP -> HTTP (httpx) -> REST API
    FastAPI -> autorizacion/RBAC -> multi-tenancy -> AuditLog -> PostgreSQL

Este proceso NUNCA importa ``sqlalchemy`` ni ``app.models``, y no recibe
``DATABASE_URL`` ni ninguna credencial de PostgreSQL: todo el acceso a datos
pasa por ``client.GRCApiClient``, que habla exclusivamente HTTP con la REST
API de GRCPlatform usando una credencial de integracion (API key).

Transporte: ``stdio`` por defecto (Claude Desktop u otro cliente MCP lanzando
este script como subproceso). ``streamable-http`` solo si se pide con
``MCP_TRANSPORT``, y entonces con autenticacion obligatoria (ver
``http_auth.py`` y docs/MCP.md).
"""

from __future__ import annotations

import uvicorn

from client import GRCApiClient
from config import cargar_configuracion
from construccion import construir_servidor, crear_app_http

settings = cargar_configuracion()
mcp = construir_servidor(GRCApiClient(settings))


if __name__ == "__main__":
    if settings.transport == "stdio":
        mcp.run(transport="stdio")
    else:
        uvicorn.run(crear_app_http(mcp, settings), host=settings.http_host, port=settings.http_port)
