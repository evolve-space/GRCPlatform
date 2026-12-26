"""Registro de auditoría de las ejecuciones de herramientas MCP
(`POST /api/v1/mcp/tool-executions`) y depuración de sus parámetros."""

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.mcp_audit import depurar_parametros
from app.models.audit_log import AuditLog
from app.models.organization import Organization
from app.models.user import User

from .conftest import _crear_integration_token, auth_headers

_URL = "/api/v1/mcp/tool-executions"


def _headers(token: str) -> dict:
    return {"X-API-Key": token}


def _eventos(db_session: Session) -> list[AuditLog]:
    consulta = select(AuditLog).where(AuditLog.action == "mcp_tool_execution")
    return list(db_session.execute(consulta).scalars().all())


def test_registra_usuario_credencial_herramienta_parametros_y_resultado(
    db_session: Session, client: TestClient, admin_org_a: User, organizacion_a: Organization
):
    secreto, token = _crear_integration_token(
        db_session, organizacion_a, scopes=["risks:read"], usuario=admin_org_a
    )
    cuerpo = {
        "tool": "list_risks",
        "parameters": {"level": "critico", "search": "nóminas de Ana Pérez", "page": 1, "status": None},
        "outcome": "ok",
    }

    assert client.post(_URL, headers=_headers(secreto), json=cuerpo).status_code == 204

    (evento,) = _eventos(db_session)
    assert evento.user_id == admin_org_a.id
    assert evento.integration_token_id == token.id
    assert evento.organization_id == organizacion_a.id
    assert evento.details == {
        "tool": "list_risks",
        "parameters": {"level": "critico", "search": "[omitido: 20 caracteres]", "page": 1},
        "outcome": "ok",
        "status_code": None,
    }


def test_sin_api_key_o_con_jwt_es_401(client: TestClient, admin_org_a: User):
    cuerpo = {"tool": "list_risks", "outcome": "ok"}
    assert client.post(_URL, json=cuerpo).status_code == 401
    assert client.post(_URL, headers=auth_headers(admin_org_a), json=cuerpo).status_code == 401


def test_no_se_puede_elegir_organizacion_ni_usuario(
    db_session: Session, client: TestClient, organizacion_a: Organization, organizacion_b: Organization
):
    secreto, _ = _crear_integration_token(db_session, organizacion_a, scopes=["risks:read"])
    cuerpo = {"tool": "list_risks", "outcome": "ok", "organization_id": str(organizacion_b.id)}

    assert client.post(_URL, headers=_headers(secreto), json=cuerpo).status_code == 422
    assert _eventos(db_session) == []


def test_el_evento_no_se_ve_desde_otra_organizacion(
    db_session: Session, client: TestClient, admin_org_b: User, organizacion_a: Organization
):
    secreto, _ = _crear_integration_token(db_session, organizacion_a, scopes=["risks:read"])
    client.post(_URL, headers=_headers(secreto), json={"tool": "list_risks", "outcome": "ok"})

    respuesta = client.get("/api/v1/audit-logs?action=mcp_tool_execution", headers=auth_headers(admin_org_b))
    assert respuesta.json()["total"] == 0


def test_auditar_no_consume_el_cupo_por_ip_de_las_consultas(
    db_session: Session, client: TestClient, organizacion_a: Organization
):
    secreto, _ = _crear_integration_token(db_session, organizacion_a, scopes=["risks:read"])
    cuerpo = {"tool": "list_risks", "outcome": "ok"}
    for _indice in range(30):
        assert client.post(_URL, headers=_headers(secreto), json=cuerpo).status_code == 204

    assert client.get("/api/v1/risks", headers=_headers(secreto)).status_code == 200


def test_depuracion_conserva_identificadores_y_oculta_texto_libre():
    identificador = "0b6f1c1e-6b1a-4a55-9a2e-2f0d9b7f7c11"
    depurados = depurar_parametros(
        {
            "risk_id": identificador,
            "owner": "Ana Pérez",
            "title": "Contraseña del servidor: hola",
            "likelihood": 4,
            "overdue": True,
            "review_date": "2027-06-30",
            "status": "texto libre disfrazado",
            "extra": {"anidado": "valor"},
            "Nombre raro": "x",
        }
    )

    assert depurados == {
        "risk_id": identificador,
        "owner": "[omitido: 9 caracteres]",
        "title": "[omitido: 29 caracteres]",
        "likelihood": 4,
        "overdue": True,
        "review_date": "2027-06-30",
        "status": "[omitido: 22 caracteres]",
        "extra": "[omitido]",
    }
