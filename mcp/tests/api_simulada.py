"""API de GRCPlatform simulada para los tests del transporte HTTP: dos
organizaciones, cada una con su token y su riesgo."""

import json
from typing import Any

import httpx

TOKEN_A = "grc_token_de_pruebas_organizacion_a"
TOKEN_B = "grc_token_de_pruebas_organizacion_b"
RIESGOS = {
    TOKEN_A: {"id": "11111111-1111-4111-8111-111111111111", "title": "Riesgo de A"},
    TOKEN_B: {"id": "22222222-2222-4222-8222-222222222222", "title": "Riesgo de B"},
}


class ApiSimulada:
    def __init__(self) -> None:
        self.claves_recibidas: list[str | None] = []
        self.auditorias: list[dict[str, Any]] = []
        self.auditoria_disponible = True

    def __call__(self, request: httpx.Request) -> httpx.Response:
        clave = request.headers.get("x-api-key")
        self.claves_recibidas.append(clave)
        if clave not in RIESGOS:
            return httpx.Response(401, json={"detail": "Credenciales no válidas."})
        ruta = request.url.path
        if ruta == "/api/v1/mcp/tool-executions":
            if not self.auditoria_disponible:
                return httpx.Response(503, json={"detail": "Auditoría no disponible."})
            self.auditorias.append({"clave": clave} | json.loads(request.content))
            return httpx.Response(204)
        propio = RIESGOS[clave]
        if ruta == "/api/v1/risks" and request.method == "GET":
            return httpx.Response(200, json={"items": [propio], "total": 1, "page": 1, "page_size": 20})
        if ruta == "/api/v1/risks":
            return httpx.Response(201, json=propio)
        if ruta == f"/api/v1/risks/{propio['id']}":
            return httpx.Response(200, json=propio)
        return httpx.Response(404, json={"detail": "Riesgo no encontrado."})
