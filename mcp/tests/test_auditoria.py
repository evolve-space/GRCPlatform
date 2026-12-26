"""Cada llamada a una herramienta queda registrada (SDK MCP real, API simulada).
Se usa el cliente en memoria del SDK, que recorre el mismo middleware que stdio,
y la aplicación HTTP para comprobar la atribución por token."""

import httpx
import pytest
from mcp import Client

from client import GRCApiClient
from config import McpSettings
from construccion import construir_servidor
from tests.api_simulada import RIESGOS, TOKEN_A, ApiSimulada


@pytest.fixture()
def api() -> ApiSimulada:
    return ApiSimulada()


async def _llamar(api: ApiSimulada, nombre: str, argumentos: dict):
    """Como en stdio: la credencial es la configurada en el servidor."""
    settings = McpSettings(api_base_url="http://api.test", api_token=TOKEN_A, transport="stdio", http_port=8001)
    servidor = construir_servidor(GRCApiClient(settings, transport=httpx.MockTransport(api)))
    async with Client(servidor) as cliente:
        return await cliente.call_tool(nombre, argumentos)


async def test_una_consulta_se_registra_con_herramienta_parametros_y_resultado(api: ApiSimulada):
    resultado = await _llamar(api, "list_risks", {"level": "critico"})

    assert not resultado.is_error
    assert api.auditorias == [
        {
            "clave": TOKEN_A,
            "tool": "list_risks",
            "parameters": {"level": "critico"},
            "outcome": "ok",
            "status_code": None,
        }
    ]


async def test_un_error_de_la_api_se_registra_con_su_codigo(api: ApiSimulada):
    await _llamar(api, "get_risk", {"risk_id": "33333333-3333-4333-8333-333333333333"})
    assert [(a["outcome"], a["status_code"]) for a in api.auditorias] == [("error", 404)]


@pytest.mark.parametrize(
    ("nombre", "argumentos"),
    [("herramienta_inexistente", {}), ("list_risks", {"level": "inventado"})],
)
async def test_tambien_se_registran_las_llamadas_que_no_llegan_a_ejecutarse(
    api: ApiSimulada, nombre: str, argumentos: dict
):
    resultado = await _llamar(api, nombre, argumentos)
    assert resultado.is_error
    assert [(a["tool"], a["outcome"]) for a in api.auditorias] == [(nombre, "error")]


async def test_listar_herramientas_no_es_una_llamada_a_herramienta(api: ApiSimulada):
    settings = McpSettings(api_base_url="http://api.test", api_token=TOKEN_A, transport="stdio", http_port=8001)
    servidor = construir_servidor(GRCApiClient(settings, transport=httpx.MockTransport(api)))
    async with Client(servidor) as cliente:
        await cliente.list_tools()
    assert api.auditorias == []


async def test_sin_auditoria_no_se_entregan_datos(api: ApiSimulada):
    api.auditoria_disponible = False
    resultado = await _llamar(api, "list_risks", {})

    assert resultado.is_error
    assert resultado.structured_content is None
    assert RIESGOS[TOKEN_A]["title"] not in str(resultado)


async def test_sin_auditoria_una_escritura_hecha_no_se_oculta(api: ApiSimulada):
    api.auditoria_disponible = False
    argumentos = {
        "title": "Riesgo",
        "category": "Ciberseguridad",
        "threat": "Amenaza",
        "vulnerability": "Vulnerabilidad",
        "likelihood": 2,
        "impact": 2,
        "treatment": "mitigate",
        "owner": "Responsable",
        "review_date": "2027-06-30",
    }
    resultado = await _llamar(api, "create_risk", argumentos)
    assert not resultado.is_error
