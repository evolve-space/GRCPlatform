"""Tests unitarios de `config.py`: lectura de variables de entorno, valores
por defecto y el error explícito cuando falta la credencial obligatoria."""

import pytest

from config import cargar_configuracion


def test_falta_grc_mcp_token_lanza_error_claro(monkeypatch):
    monkeypatch.delenv("GRC_MCP_TOKEN", raising=False)
    with pytest.raises(RuntimeError, match="GRC_MCP_TOKEN"):
        cargar_configuracion()


def test_valores_por_defecto(monkeypatch):
    monkeypatch.setenv("GRC_MCP_TOKEN", "grc_secreto_de_prueba")
    monkeypatch.delenv("GRC_API_BASE_URL", raising=False)
    monkeypatch.delenv("MCP_TRANSPORT", raising=False)
    monkeypatch.delenv("MCP_HTTP_PORT", raising=False)
    monkeypatch.delenv("MCP_HTTP_HOST", raising=False)

    settings = cargar_configuracion()

    assert settings.api_base_url == "http://localhost:8000"
    assert settings.api_token == "grc_secreto_de_prueba"
    assert settings.transport == "stdio"
    assert settings.http_port == 8001
    assert settings.http_host == "127.0.0.1"
    assert settings.http_token_hashes == ()


def test_variables_explicitas_se_respetan(monkeypatch):
    monkeypatch.setenv("GRC_MCP_TOKEN", "grc_otro_secreto")
    monkeypatch.setenv("GRC_API_BASE_URL", "http://backend:8000/")
    monkeypatch.setenv("MCP_TRANSPORT", "streamable-http")
    monkeypatch.setenv("MCP_HTTP_PORT", "9000")
    monkeypatch.setenv("MCP_HTTP_TOKEN_SHA256", f"{'a' * 64}, {'B' * 64}")

    settings = cargar_configuracion()

    assert settings.api_base_url == "http://backend:8000"  # sin barra final
    assert settings.transport == "streamable-http"
    assert settings.http_port == 9000
    assert settings.http_token_hashes == ("a" * 64, "b" * 64)


def test_http_sin_hash_de_token_no_arranca(monkeypatch):
    monkeypatch.setenv("MCP_TRANSPORT", "streamable-http")
    monkeypatch.setenv("GRC_MCP_TOKEN", "grc_la_credencial_de_stdio_no_sirve_para_http")
    monkeypatch.delenv("MCP_HTTP_TOKEN_SHA256", raising=False)
    with pytest.raises(RuntimeError, match="MCP_HTTP_TOKEN_SHA256"):
        cargar_configuracion()


def test_un_token_en_claro_en_lugar_del_hash_se_rechaza_sin_repetirlo(monkeypatch):
    monkeypatch.setenv("MCP_TRANSPORT", "streamable-http")
    monkeypatch.setenv("MCP_HTTP_TOKEN_SHA256", "grc_token_pegado_por_error")
    with pytest.raises(RuntimeError) as error:
        cargar_configuracion()
    assert "grc_token_pegado_por_error" not in str(error.value)


def test_en_http_no_se_usa_ninguna_credencial_del_servidor(monkeypatch):
    monkeypatch.setenv("MCP_TRANSPORT", "streamable-http")
    monkeypatch.setenv("MCP_HTTP_TOKEN_SHA256", "a" * 64)
    monkeypatch.setenv("GRC_MCP_TOKEN", "grc_no_debe_usarse")
    assert cargar_configuracion().api_token == ""


def test_transporte_desconocido_no_activa_http(monkeypatch):
    monkeypatch.setenv("MCP_TRANSPORT", "htpp")
    with pytest.raises(RuntimeError, match="MCP_TRANSPORT"):
        cargar_configuracion()


def test_la_representacion_de_la_configuracion_no_incluye_el_token(monkeypatch):
    monkeypatch.delenv("MCP_TRANSPORT", raising=False)
    monkeypatch.setenv("GRC_MCP_TOKEN", "grc_secreto_que_no_debe_verse")
    assert "grc_secreto_que_no_debe_verse" not in repr(cargar_configuracion())
