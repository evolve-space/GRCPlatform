"""Montaje del servidor MCP y de su aplicación HTTP, separado de ``server.py``
para poder probarlo sin leer variables de entorno al importar."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from mcp.server import MCPServer
from starlette.types import ASGIApp

from auditoria import crear_auditoria
from client import GRCApiClient
from config import McpSettings
from http_auth import ExigirBearer, propagar_token
from tools import register_all_tools


def construir_servidor(client: GRCApiClient) -> MCPServer:
    @asynccontextmanager
    async def _lifespan(_server: MCPServer) -> AsyncIterator[None]:
        try:
            yield None
        finally:
            await client.aclose()

    mcp = MCPServer(
        name="grcplatform",
        description=(
            "Acceso de solo lectura (y creacion de riesgos) a GRCPlatform: riesgos, "
            "controles, evidencias, hallazgos, acciones de remediacion, proveedores "
            "(TPRM), dashboard y Compliance Score. Toda operacion pasa por la REST "
            "API de GRCPlatform con autenticacion por API key y aislamiento "
            "multi-tenant; nunca accede directamente a PostgreSQL."
        ),
        lifespan=_lifespan,
        # El orden importa: primero se fija el token y con él se audita.
        middleware=[propagar_token, crear_auditoria(client)],
    )
    register_all_tools(mcp, client)
    return mcp


def crear_app_http(mcp: MCPServer, settings: McpSettings) -> ASGIApp:
    """Sin sesiones: cada petición se autentica y se atiende por separado, así
    una sesión abierta con un token no puede reutilizarse con otro."""
    app = mcp.streamable_http_app(host=settings.http_host, stateless_http=True)
    return ExigirBearer(app, settings.http_token_hashes)
