"""Autenticación del transporte HTTP: SDK MCP real y su aplicación HTTP real,
con la API de GRCPlatform simulada (ver ``api_simulada.py``). El aislamiento
entre organizaciones en la API real se prueba en ``backend/tests``."""

import json
import logging
import os
import socket
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import httpx
import pytest
from starlette.testclient import TestClient

from client import GRCApiClient
from config import McpSettings
from construccion import construir_servidor, crear_app_http
from http_auth import ExigirBearer, hash_token, token_admitido
from tests.api_simulada import RIESGOS, TOKEN_A, TOKEN_B, ApiSimulada

_MCP_DIR = Path(__file__).resolve().parents[1]
_CABECERAS = {"Accept": "application/json, text/event-stream", "Content-Type": "application/json"}


def _settings(*tokens: str) -> McpSettings:
    return McpSettings(
        api_base_url="http://api.test",
        api_token="",
        transport="streamable-http",
        http_port=8001,
        http_token_hashes=tuple(hash_token(t) for t in tokens),
    )


@pytest.fixture()
def api() -> ApiSimulada:
    return ApiSimulada()


@pytest.fixture()
def servidor(api: ApiSimulada):
    settings = _settings(TOKEN_A, TOKEN_B)
    cliente_api = GRCApiClient(settings, transport=httpx.MockTransport(api))
    app = crear_app_http(construir_servidor(cliente_api), settings)
    with TestClient(app, base_url="http://127.0.0.1:8001") as cliente:
        yield cliente


def _rpc(cliente: TestClient, metodo: str, parametros: dict | None = None, *, token: str | None = None):
    cabeceras = dict(_CABECERAS)
    if token is not None:
        cabeceras["Authorization"] = f"Bearer {token}"
    cuerpo = {"jsonrpc": "2.0", "id": 1, "method": metodo, "params": parametros or {}}
    return cliente.post("/mcp", headers=cabeceras, json=cuerpo)


def _resultado(respuesta: httpx.Response) -> dict[str, Any]:
    assert respuesta.status_code == 200, respuesta.text
    texto = respuesta.text
    if respuesta.headers["content-type"].startswith("text/event-stream"):
        texto = [linea[len("data:") :] for linea in texto.splitlines() if linea.startswith("data:")][-1]
    cuerpo = json.loads(texto)
    assert "result" in cuerpo, cuerpo
    return cuerpo["result"]


def _tool(cliente: TestClient, nombre: str, argumentos: dict, *, token: str) -> dict[str, Any]:
    return _resultado(_rpc(cliente, "tools/call", {"name": nombre, "arguments": argumentos}, token=token))


def test_sin_token_es_401_y_no_llega_a_la_api(servidor: TestClient, api: ApiSimulada):
    respuesta = _rpc(servidor, "tools/call", {"name": "list_risks", "arguments": {}})
    assert respuesta.status_code == 401
    assert respuesta.headers["www-authenticate"] == "Bearer"
    assert api.claves_recibidas == []


@pytest.mark.parametrize(
    "cabecera",
    ["Bearer grc_token_inventado", "Bearer ", "Basic dXN1YXJpbzpjbGF2ZQ==", TOKEN_A, f"Bearer {hash_token(TOKEN_A)}"],
)
def test_token_invalido_es_401(servidor: TestClient, api: ApiSimulada, cabecera: str):
    respuesta = servidor.post(
        "/mcp", headers=_CABECERAS | {"Authorization": cabecera}, json={"jsonrpc": "2.0", "id": 1, "method": "ping"}
    )
    assert respuesta.status_code == 401
    assert api.claves_recibidas == []


def test_dos_cabeceras_de_autorizacion_es_401(servidor: TestClient):
    cabeceras = [*_CABECERAS.items(), ("Authorization", f"Bearer {TOKEN_A}"), ("Authorization", "Bearer otro")]
    respuesta = servidor.post("/mcp", headers=cabeceras, json={"jsonrpc": "2.0", "id": 1, "method": "ping"})
    assert respuesta.status_code == 401


def test_con_token_admitido_se_listan_las_herramientas(servidor: TestClient):
    herramientas = _resultado(_rpc(servidor, "tools/list", token=TOKEN_A))["tools"]
    assert len(herramientas) == 14


def test_cada_peticion_usa_el_token_de_quien_la_hace(servidor: TestClient, api: ApiSimulada):
    for token in (TOKEN_A, TOKEN_B, TOKEN_A):
        resultado = _tool(servidor, "list_risks", {}, token=token)
        assert [r["title"] for r in resultado["structuredContent"]["items"]] == [RIESGOS[token]["title"]]
    assert set(api.claves_recibidas) == {TOKEN_A, TOKEN_B}


def test_el_token_de_una_organizacion_no_accede_a_datos_de_otra(servidor: TestClient):
    resultado = _tool(servidor, "get_risk", {"risk_id": RIESGOS[TOKEN_A]["id"]}, token=TOKEN_B)
    assert resultado["structuredContent"]["error"] is True
    assert resultado["structuredContent"]["status_code"] == 404
    assert "Riesgo de A" not in json.dumps(resultado)


def test_en_http_la_auditoria_se_atribuye_a_quien_hace_la_llamada(servidor: TestClient, api: ApiSimulada):
    _tool(servidor, "list_risks", {}, token=TOKEN_B)
    _tool(servidor, "list_risks", {}, token=TOKEN_A)
    assert [(a["clave"], a["tool"], a["outcome"]) for a in api.auditorias] == [
        (TOKEN_B, "list_risks", "ok"),
        (TOKEN_A, "list_risks", "ok"),
    ]


def test_token_de_otra_organizacion_no_admitido_es_401(api: ApiSimulada):
    settings = _settings(TOKEN_A)
    cliente_api = GRCApiClient(settings, transport=httpx.MockTransport(api))
    app = crear_app_http(construir_servidor(cliente_api), settings)
    with TestClient(app, base_url="http://127.0.0.1:8001") as cliente:
        assert _rpc(cliente, "tools/list", token=TOKEN_B).status_code == 401
    assert api.claves_recibidas == []


@pytest.mark.parametrize(
    ("base_url", "cabeceras", "estado"),
    [("http://atacante.example", {}, 421), ("http://127.0.0.1:8001", {"Origin": "http://atacante.example"}, 403)],
)
def test_escuchando_en_local_se_rechazan_host_y_origin_ajenos(
    api: ApiSimulada, base_url: str, cabeceras: dict, estado: int
):
    settings = _settings(TOKEN_A)
    app = crear_app_http(
        construir_servidor(GRCApiClient(settings, transport=httpx.MockTransport(api))), settings
    )
    with TestClient(app, base_url=base_url) as cliente:
        respuesta = cliente.post(
            "/mcp",
            headers=_CABECERAS | {"Authorization": f"Bearer {TOKEN_A}"} | cabeceras,
            json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
        )
    assert respuesta.status_code == estado


def test_no_se_puede_publicar_sin_hashes():
    with pytest.raises(ValueError):
        ExigirBearer(lambda scope, receive, send: None, ())  # type: ignore[arg-type,return-value]


def test_comparacion_contra_varios_hashes():
    hashes = (hash_token(TOKEN_A), hash_token(TOKEN_B))
    assert token_admitido(TOKEN_A, hashes)
    assert token_admitido(TOKEN_B, hashes)
    assert not token_admitido(TOKEN_A + "x", hashes)


def test_el_token_no_aparece_en_los_logs(servidor: TestClient, caplog, capfd):
    caplog.set_level(logging.DEBUG)
    logging.getLogger("mcp").setLevel(logging.DEBUG)
    _tool(servidor, "list_risks", {}, token=TOKEN_A)
    _tool(servidor, "get_risk", {"risk_id": "no-existe"}, token=TOKEN_A)
    _rpc(servidor, "tools/list", token="grc_token_rechazado_en_logs")

    salida = caplog.text + "".join(capfd.readouterr())
    assert "Petición HTTP rechazada" in salida
    for secreto in (TOKEN_A, "grc_token_rechazado_en_logs"):
        assert secreto not in salida


# --- Arranque real como proceso ---


def _entorno(**variables: str) -> dict[str, str]:
    limpio = {k: v for k, v in os.environ.items() if not k.startswith(("MCP_", "GRC_"))}
    return limpio | {"PYTHONUNBUFFERED": "1"} | variables


@pytest.mark.parametrize("hashes", ["", "grc_token_pegado_sin_hashear"])
def test_el_proceso_no_arranca_en_http_sin_un_hash_valido(hashes: str):
    proceso = subprocess.run(
        [sys.executable, "server.py"],
        cwd=_MCP_DIR,
        env=_entorno(MCP_TRANSPORT="streamable-http", MCP_HTTP_TOKEN_SHA256=hashes, GRC_MCP_TOKEN="grc_x"),
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert proceso.returncode != 0
    assert "MCP_HTTP_TOKEN_SHA256" in proceso.stderr
    assert "grc_token_pegado_sin_hashear" not in proceso.stdout + proceso.stderr


def _puerto_libre() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


class _ApiMinima(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        self._responder(200, b'{"items": [], "total": 0, "page": 1, "page_size": 20}')

    def do_POST(self) -> None:
        self.rfile.read(int(self.headers.get("content-length", 0)))
        self._responder(204, b"")

    def _responder(self, estado: int, cuerpo: bytes) -> None:
        self.send_response(estado)
        self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(cuerpo)))
        self.end_headers()
        self.wfile.write(cuerpo)

    def log_message(self, *_args: Any) -> None:
        pass


def test_proceso_http_real_autentica_y_no_registra_el_token():
    api = ThreadingHTTPServer(("127.0.0.1", 0), _ApiMinima)
    threading.Thread(target=api.serve_forever, daemon=True).start()
    puerto = _puerto_libre()
    proceso = subprocess.Popen(
        [sys.executable, "server.py"],
        cwd=_MCP_DIR,
        env=_entorno(
            MCP_TRANSPORT="streamable-http",
            MCP_HTTP_TOKEN_SHA256=hash_token(TOKEN_A),
            MCP_HTTP_PORT=str(puerto),
            GRC_API_BASE_URL=f"http://127.0.0.1:{api.server_address[1]}",
        ),
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    url = f"http://127.0.0.1:{puerto}/mcp"
    llamada = {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "list_risks", "arguments": {}}}
    try:
        for _intento in range(100):
            try:
                sin_token = httpx.post(url, headers=_CABECERAS, json=llamada, trust_env=False)
                break
            except httpx.ConnectError:
                time.sleep(0.2)
        else:
            pytest.fail("El servidor no llegó a escuchar.")
        con_token = httpx.post(
            url, headers=_CABECERAS | {"Authorization": f"Bearer {TOKEN_A}"}, json=llamada, trust_env=False
        )
    finally:
        proceso.terminate()
        salida, _ = proceso.communicate(timeout=30)
        api.shutdown()

    assert sin_token.status_code == 401
    assert con_token.status_code == 200
    assert f"http://127.0.0.1:{puerto}" in salida  # escucha solo en la máquina local
    assert TOKEN_A not in salida
