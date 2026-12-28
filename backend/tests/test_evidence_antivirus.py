"""Antivirus en la subida de evidencias (EVD-02). El antivirus se sustituye por
un `clamd` simulado que habla el mismo protocolo; la prueba con ClamAV real se
hace aparte, contra el contenedor."""

import socket
import struct
import threading
from collections.abc import Generator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.evidence import Evidence
from app.models.user import User

from .test_evidence import _subir


# --- Antivirus ---


class _ClamdSimulado:
    """Lee el protocolo INSTREAM completo y responde lo que se le indique."""

    def __init__(self) -> None:
        self.respuesta = b"stream: OK\0"
        self.recibido = b""
        self._socket = socket.create_server(("127.0.0.1", 0))
        self.puerto = self._socket.getsockname()[1]
        threading.Thread(target=self._servir, daemon=True).start()

    def _servir(self) -> None:
        while True:
            try:
                conexion, _ = self._socket.accept()
            except OSError:
                return
            with conexion, conexion.makefile("rb") as entrada:
                assert entrada.read(10) == b"zINSTREAM\0"
                datos = b""
                while (longitud := struct.unpack(">I", entrada.read(4))[0]) > 0:
                    datos += entrada.read(longitud)
                self.recibido = datos
                conexion.sendall(self.respuesta)

    def cerrar(self) -> None:
        self._socket.close()


@pytest.fixture()
def clamd(monkeypatch) -> Generator[_ClamdSimulado, None, None]:
    servidor = _ClamdSimulado()
    monkeypatch.setattr(settings, "CLAMAV_HOST", "127.0.0.1")
    monkeypatch.setattr(settings, "CLAMAV_PORT", servidor.puerto)
    monkeypatch.setattr(settings, "CLAMAV_TIMEOUT_SECONDS", 5)
    yield servidor
    servidor.cerrar()


def _total_de_evidencias(db_session: Session) -> int:
    return len(db_session.execute(select(Evidence)).scalars().all())


def test_fichero_limpio_se_analiza_entero_y_se_guarda(client: TestClient, admin_org_a: User, clamd: _ClamdSimulado):
    contenido = b"texto limpio " * 20_000  # varios trozos
    assert _subir(client, admin_org_a, contenido=contenido).status_code == 201
    assert clamd.recibido == contenido


def test_fichero_detectado_no_se_guarda(
    client: TestClient, admin_org_a: User, db_session: Session, clamd: _ClamdSimulado
):
    clamd.respuesta = b"stream: Firma-De-Prueba FOUND\0"
    respuesta = _subir(client, admin_org_a)
    assert respuesta.status_code == 422
    assert "amenaza" in respuesta.json()["detail"]["message"]
    assert _total_de_evidencias(db_session) == 0


@pytest.mark.parametrize("respuesta_clamd", [b"INSTREAM size limit exceeded. ERROR\0", b""])
def test_si_el_antivirus_falla_no_se_admite(
    client: TestClient, admin_org_a: User, db_session: Session, clamd: _ClamdSimulado, respuesta_clamd: bytes
):
    clamd.respuesta = respuesta_clamd
    assert _subir(client, admin_org_a).status_code == 503
    assert _total_de_evidencias(db_session) == 0


def test_antivirus_inalcanzable_no_admite(
    client: TestClient, admin_org_a: User, db_session: Session, monkeypatch
):
    with socket.create_server(("127.0.0.1", 0)) as libre:
        puerto = libre.getsockname()[1]
    monkeypatch.setattr(settings, "CLAMAV_HOST", "127.0.0.1")
    monkeypatch.setattr(settings, "CLAMAV_PORT", puerto)
    assert _subir(client, admin_org_a).status_code == 503
    assert _total_de_evidencias(db_session) == 0


def test_antivirus_obligatorio_sin_configurar_desactiva_la_subida(
    client: TestClient, admin_org_a: User, db_session: Session, monkeypatch
):
    monkeypatch.setattr(settings, "EVIDENCE_REQUIRE_ANTIVIRUS", True)
    monkeypatch.setattr(settings, "CLAMAV_HOST", "")
    respuesta = _subir(client, admin_org_a)
    assert respuesta.status_code == 503
    assert "desactivada" in respuesta.json()["detail"]["message"]
    assert _total_de_evidencias(db_session) == 0


def test_en_produccion_el_antivirus_es_obligatorio_por_defecto(monkeypatch):
    monkeypatch.setattr(settings, "EVIDENCE_REQUIRE_ANTIVIRUS", None)
    monkeypatch.setattr(settings, "ENVIRONMENT", "production")
    assert settings.antivirus_obligatorio
    monkeypatch.setattr(settings, "ENVIRONMENT", "development")
    assert not settings.antivirus_obligatorio
