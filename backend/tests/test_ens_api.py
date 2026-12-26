"""Pruebas de la API del ENS: catálogo, importación del marco, sistemas de
información, Declaración de Aplicabilidad, exclusiones y exportación CSV."""

import csv
import io

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.models.audit_log import AuditLog
from app.models.control import Control, ControlFrequency, ControlStatus
from app.models.ens import EnsApplicabilityStatement
from app.models.framework import Framework, FrameworkStatus, Requirement
from app.models.organization import Organization
from app.models.user import User

from .conftest import auth_headers

BASE = "/api/v1/ens"


def _sistema(client: TestClient, usuario: User, **cambios) -> dict:
    cuerpo = {
        "code": "SIS-001",
        "name": "Sede electrónica",
        "owner": "Responsable del sistema",
        "confidentiality_level": "medium",
        "integrity_level": "medium",
        "availability_level": "low",
        **cambios,
    }
    respuesta = client.post(f"{BASE}/systems", json=cuerpo, headers=auth_headers(usuario))
    assert respuesta.status_code == 201, respuesta.text
    return respuesta.json()


def _dda(client: TestClient, usuario: User, sistema_id: str) -> dict:
    respuesta = client.get(f"{BASE}/systems/{sistema_id}/applicability", headers=auth_headers(usuario))
    assert respuesta.status_code == 200, respuesta.text
    return respuesta.json()


def _medida(dda: dict, codigo: str) -> dict:
    return next(m for m in dda["measures"] if m["code"] == codigo)


def _acciones(db_session: Session, accion: str) -> int:
    return db_session.query(AuditLog).filter(AuditLog.action == accion).count()


# ---------------------------------------------------------------- catálogo


def test_el_catalogo_es_legible_por_todos_los_roles_autenticados(
    client: TestClient, admin_org_a: User, grc_manager_org_a: User, analyst_org_a: User, viewer_org_a: User
):
    for usuario in (admin_org_a, grc_manager_org_a, analyst_org_a, viewer_org_a):
        respuesta = client.get(f"{BASE}/catalog", headers=auth_headers(usuario))
        assert respuesta.status_code == 200
        cuerpo = respuesta.json()
        assert len(cuerpo["measures"]) == 73
        assert cuerpo["source"]["id"] == "BOE-A-2022-7191"
        assert "requirements" not in cuerpo["measures"][0]


def test_el_catalogo_exige_autenticacion(client: TestClient):
    assert client.get(f"{BASE}/catalog").status_code == 401
    assert client.get(f"{BASE}/catalog/org.1").status_code == 401


def test_detalle_de_una_medida_con_requisitos_y_refuerzos(client: TestClient, viewer_org_a: User):
    respuesta = client.get(f"{BASE}/catalog/op.acc.5", headers=auth_headers(viewer_org_a))
    assert respuesta.status_code == 200
    cuerpo = respuesta.json()
    assert cuerpo["name"] == "Mecanismo de autenticación (usuarios externos)"
    assert len(cuerpo["requirements"]) == 9
    assert {r["code"] for r in cuerpo["reinforcements"]} >= {"R1", "R2", "R5"}


def test_medida_inexistente_da_404(client: TestClient, viewer_org_a: User):
    assert client.get(f"{BASE}/catalog/op.xx.9", headers=auth_headers(viewer_org_a)).status_code == 404


# ---------------------------------------------------------------- importación del marco


def test_importar_el_marco_crea_el_framework_y_las_73_medidas(
    client: TestClient, db_session: Session, admin_org_a: User, organizacion_a: Organization
):
    respuesta = client.post(f"{BASE}/framework/import", headers=auth_headers(admin_org_a))
    assert respuesta.status_code == 200
    cuerpo = respuesta.json()
    assert cuerpo["framework_created"] is True
    assert cuerpo["requirements_created"] == 73
    assert cuerpo["requirements_existing"] == 0

    marco = db_session.get(Framework, cuerpo["framework_id"])
    assert marco is not None
    assert marco.short_name == "ENS" and marco.organization_id == organizacion_a.id
    requisitos = db_session.query(Requirement).filter_by(framework_id=marco.id).all()
    assert len(requisitos) == 73
    assert all(r.organization_id == organizacion_a.id for r in requisitos)
    org1 = next(r for r in requisitos if r.code == "org.1")
    assert org1.category == "Marco organizativo"
    assert "[org.1.1]" in (org1.description or "")
    assert _acciones(db_session, "ens_framework_imported") == 1


def test_importar_dos_veces_no_duplica_nada(client: TestClient, db_session: Session, admin_org_a: User):
    client.post(f"{BASE}/framework/import", headers=auth_headers(admin_org_a))
    segunda = client.post(f"{BASE}/framework/import", headers=auth_headers(admin_org_a)).json()
    assert segunda["framework_created"] is False
    assert segunda["requirements_created"] == 0
    assert segunda["requirements_existing"] == 73
    assert db_session.query(Requirement).count() == 73


def test_importar_completa_un_marco_ens_existente_sin_pisar_lo_que_ya_hay(
    client: TestClient, db_session: Session, admin_org_a: User, organizacion_a: Organization
):
    marco = Framework(
        organization_id=organizacion_a.id, name="ENS manual", short_name="ENS", version="x", status=FrameworkStatus.ACTIVE
    )
    db_session.add(marco)
    db_session.flush()
    db_session.add(
        Requirement(organization_id=organizacion_a.id, framework_id=marco.id, code="org.1", name="Mía", description="Texto propio")
    )
    db_session.commit()

    cuerpo = client.post(f"{BASE}/framework/import", headers=auth_headers(admin_org_a)).json()
    assert cuerpo["framework_created"] is False
    assert cuerpo["requirements_created"] == 72
    propio = db_session.query(Requirement).filter_by(framework_id=marco.id, code="org.1").one()
    assert propio.name == "Mía" and propio.description == "Texto propio"


def test_solo_admin_y_grc_manager_pueden_importar_el_marco(
    client: TestClient, grc_manager_org_a: User, analyst_org_a: User, viewer_org_a: User
):
    assert client.post(f"{BASE}/framework/import", headers=auth_headers(analyst_org_a)).status_code == 403
    assert client.post(f"{BASE}/framework/import", headers=auth_headers(viewer_org_a)).status_code == 403
    assert client.post(f"{BASE}/framework/import", headers=auth_headers(grc_manager_org_a)).status_code == 200


def test_cada_organizacion_importa_su_propio_marco(
    client: TestClient, db_session: Session, admin_org_a: User, admin_org_b: User
):
    a = client.post(f"{BASE}/framework/import", headers=auth_headers(admin_org_a)).json()
    b = client.post(f"{BASE}/framework/import", headers=auth_headers(admin_org_b)).json()
    assert a["framework_id"] != b["framework_id"]
    assert b["framework_created"] is True and b["requirements_created"] == 73
    assert db_session.query(Requirement).count() == 146


# ---------------------------------------------------------------- sistemas


def test_crear_un_sistema_deriva_la_categoria_en_el_servidor(client: TestClient, analyst_org_a: User):
    sistema = _sistema(client, analyst_org_a, confidentiality_level="low", integrity_level="high")
    assert sistema["category"] == "high"
    assert sistema["code"] == "SIS-001"


def test_la_categoria_enviada_por_el_cliente_se_ignora(client: TestClient, analyst_org_a: User):
    sistema = _sistema(client, analyst_org_a, confidentiality_level="low", integrity_level=None, availability_level=None, category="high")
    assert sistema["category"] == "basic"


def test_un_sistema_sin_ninguna_dimension_es_rechazado(client: TestClient, analyst_org_a: User):
    cuerpo = {"code": "SIS-X", "name": "Sin niveles", "owner": "Alguien"}
    respuesta = client.post(f"{BASE}/systems", json=cuerpo, headers=auth_headers(analyst_org_a))
    assert respuesta.status_code == 422


def test_un_nivel_invalido_es_rechazado(client: TestClient, analyst_org_a: User):
    cuerpo = {"code": "SIS-X", "name": "Nivel malo", "owner": "Alguien", "confidentiality_level": "critical"}
    assert client.post(f"{BASE}/systems", json=cuerpo, headers=auth_headers(analyst_org_a)).status_code == 422


def test_el_codigo_del_sistema_es_unico_por_organizacion(
    client: TestClient, analyst_org_a: User, admin_org_b: User
):
    _sistema(client, analyst_org_a)
    duplicado = client.post(
        f"{BASE}/systems",
        json={"code": "SIS-001", "name": "Otro", "owner": "X", "confidentiality_level": "low"},
        headers=auth_headers(analyst_org_a),
    )
    assert duplicado.status_code == 409
    assert _sistema(client, admin_org_b)["code"] == "SIS-001"


def test_el_visor_puede_leer_pero_no_escribir(client: TestClient, analyst_org_a: User, viewer_org_a: User):
    sistema = _sistema(client, analyst_org_a)
    assert client.get(f"{BASE}/systems", headers=auth_headers(viewer_org_a)).status_code == 200
    assert client.get(f"{BASE}/systems/{sistema['id']}", headers=auth_headers(viewer_org_a)).status_code == 200
    escritura = client.post(
        f"{BASE}/systems", json={"code": "S", "name": "n", "owner": "o", "confidentiality_level": "low"},
        headers=auth_headers(viewer_org_a),
    )
    assert escritura.status_code == 403
    assert client.patch(f"{BASE}/systems/{sistema['id']}", json={"name": "x"}, headers=auth_headers(viewer_org_a)).status_code == 403


def test_actualizar_los_niveles_recalcula_la_categoria(client: TestClient, analyst_org_a: User, db_session: Session):
    sistema = _sistema(client, analyst_org_a, confidentiality_level="low", integrity_level="low", availability_level="low")
    assert sistema["category"] == "basic"
    respuesta = client.patch(
        f"{BASE}/systems/{sistema['id']}", json={"availability_level": "high"}, headers=auth_headers(analyst_org_a)
    )
    assert respuesta.status_code == 200
    assert respuesta.json()["category"] == "high"
    evento = db_session.query(AuditLog).filter_by(action="ens_system_updated").one()
    assert evento.details["category_before"] == "basic" and evento.details["category_after"] == "high"


def test_no_se_puede_dejar_un_sistema_sin_ninguna_dimension(client: TestClient, analyst_org_a: User):
    sistema = _sistema(
        client, analyst_org_a, confidentiality_level="low", integrity_level=None, availability_level=None
    )
    respuesta = client.patch(
        f"{BASE}/systems/{sistema['id']}", json={"confidentiality_level": None}, headers=auth_headers(analyst_org_a)
    )
    assert respuesta.status_code == 422
    conservado = client.get(f"{BASE}/systems/{sistema['id']}", headers=auth_headers(analyst_org_a)).json()
    assert conservado["confidentiality_level"] == "low"


def test_cambiar_el_codigo_a_uno_ya_usado_da_409(client: TestClient, analyst_org_a: User):
    _sistema(client, analyst_org_a, code="SIS-001")
    otro = _sistema(client, analyst_org_a, code="SIS-002")
    respuesta = client.patch(f"{BASE}/systems/{otro['id']}", json={"code": "SIS-001"}, headers=auth_headers(analyst_org_a))
    assert respuesta.status_code == 409


def test_eliminar_exige_admin_o_grc_manager(
    client: TestClient, analyst_org_a: User, grc_manager_org_a: User
):
    sistema = _sistema(client, analyst_org_a)
    assert client.delete(f"{BASE}/systems/{sistema['id']}", headers=auth_headers(analyst_org_a)).status_code == 403
    assert client.delete(f"{BASE}/systems/{sistema['id']}", headers=auth_headers(grc_manager_org_a)).status_code == 204
    assert client.get(f"{BASE}/systems/{sistema['id']}", headers=auth_headers(grc_manager_org_a)).status_code == 404


def test_un_sistema_de_otra_organizacion_responde_404_en_todas_las_operaciones(
    client: TestClient, admin_org_a: User, admin_org_b: User
):
    sistema = _sistema(client, admin_org_a)
    ruta = f"{BASE}/systems/{sistema['id']}"
    headers = auth_headers(admin_org_b)
    assert client.get(ruta, headers=headers).status_code == 404
    assert client.patch(ruta, json={"name": "x"}, headers=headers).status_code == 404
    assert client.delete(ruta, headers=headers).status_code == 404
    assert client.get(f"{ruta}/applicability", headers=headers).status_code == 404
    assert client.get(f"{ruta}/applicability.csv", headers=headers).status_code == 404
    assert client.put(f"{ruta}/exclusions/org.1", json={"justification": "x" * 20}, headers=headers).status_code == 404
    assert client.delete(f"{ruta}/exclusions/org.1", headers=headers).status_code == 404
    assert client.get(f"{BASE}/systems", headers=headers).json() == []


def test_se_audita_el_ciclo_de_vida_del_sistema(
    client: TestClient, db_session: Session, admin_org_a: User
):
    sistema = _sistema(client, admin_org_a)
    client.patch(f"{BASE}/systems/{sistema['id']}", json={"name": "Nuevo nombre"}, headers=auth_headers(admin_org_a))
    client.delete(f"{BASE}/systems/{sistema['id']}", headers=auth_headers(admin_org_a))
    for accion in ("ens_system_created", "ens_system_updated", "ens_system_deleted"):
        assert _acciones(db_session, accion) == 1, accion


# ------------------------------------------------- Declaración de Aplicabilidad


def test_la_declaracion_incluye_las_73_medidas_con_su_aplicabilidad(client: TestClient, analyst_org_a: User):
    sistema = _sistema(client, analyst_org_a)  # C medio, I medio, D bajo -> categoría media
    dda = _dda(client, analyst_org_a, sistema["id"])
    assert dda["category"] == "medium"
    assert len(dda["measures"]) == 73
    resumen = dda["summary"]
    assert resumen["total_measures"] == 73
    assert resumen["applicable"] + resumen["not_applicable"] + resumen["excluded"] == 73
    assert dda["framework_imported"] is False
    assert _medida(dda, "org.1")["status"] == "applicable"
    assert _medida(dda, "op.pl.1")["reinforcements"] == ["R1"]


def test_las_medidas_de_dimensiones_no_relevantes_no_aplican(client: TestClient, analyst_org_a: User):
    sistema = _sistema(
        client, analyst_org_a, confidentiality_level="high", integrity_level=None, availability_level=None
    )
    dda = _dda(client, analyst_org_a, sistema["id"])
    medida = _medida(dda, "op.cont.1")
    assert medida["status"] == "not_applicable" and medida["reason"] == "dimension_not_relevant"
    assert _medida(dda, "mp.com.2")["status"] == "applicable"


def test_sin_marco_importado_no_hay_cobertura(client: TestClient, analyst_org_a: User):
    dda = _dda(client, analyst_org_a, _sistema(client, analyst_org_a)["id"])
    assert all(m["coverage"] is None for m in dda["measures"])
    assert dda["summary"]["with_controls"] == 0


def _vincular_control(
    db_session: Session, organizacion: Organization, codigo_medida: str, estado: ControlStatus, control_id: str
) -> None:
    marco = db_session.query(Framework).filter_by(organization_id=organizacion.id, short_name="ENS").one()
    requisito = db_session.query(Requirement).filter_by(framework_id=marco.id, code=codigo_medida).one()
    control = Control(
        organization_id=organizacion.id,
        control_id=control_id,
        name=f"Control {control_id}",
        category="Pruebas",
        owner="Responsable",
        status=estado,
        frequency=ControlFrequency.ANNUAL,
    )
    control.requirements.append(requisito)
    db_session.add(control)
    db_session.commit()


def test_la_cobertura_sale_de_los_controles_vinculados_a_cada_medida(
    client: TestClient, db_session: Session, admin_org_a: User, organizacion_a: Organization
):
    client.post(f"{BASE}/framework/import", headers=auth_headers(admin_org_a))
    sistema = _sistema(client, admin_org_a)
    _vincular_control(db_session, organizacion_a, "org.1", ControlStatus.IMPLEMENTED, "C-1")
    _vincular_control(db_session, organizacion_a, "org.2", ControlStatus.IMPLEMENTED, "C-2")
    _vincular_control(db_session, organizacion_a, "org.2", ControlStatus.PARTIALLY_IMPLEMENTED, "C-3")
    _vincular_control(db_session, organizacion_a, "org.3", ControlStatus.NOT_IMPLEMENTED, "C-4")
    _vincular_control(db_session, organizacion_a, "org.4", ControlStatus.NOT_APPLICABLE, "C-5")

    dda = _dda(client, admin_org_a, sistema["id"])
    assert dda["framework_imported"] is True
    assert _medida(dda, "org.1")["coverage"] == {"controls": 1, "status": "implemented"}
    assert _medida(dda, "org.2")["coverage"] == {"controls": 2, "status": "partially_implemented"}
    assert _medida(dda, "org.3")["coverage"] == {"controls": 1, "status": "not_implemented"}
    assert _medida(dda, "org.4")["coverage"] == {"controls": 0, "status": "without_control"}
    assert _medida(dda, "op.pl.1")["coverage"] == {"controls": 0, "status": "without_control"}

    resumen = dda["summary"]
    assert resumen["implemented"] == 1 and resumen["partially_implemented"] == 1 and resumen["not_implemented"] == 1
    assert resumen["with_controls"] == 3
    assert resumen["without_control"] == resumen["applicable"] - 3


def test_la_cobertura_no_cuenta_controles_de_otra_organizacion(
    client: TestClient, db_session: Session, admin_org_a: User, admin_org_b: User,
    organizacion_a: Organization, organizacion_b: Organization,
):
    client.post(f"{BASE}/framework/import", headers=auth_headers(admin_org_a))
    client.post(f"{BASE}/framework/import", headers=auth_headers(admin_org_b))
    _vincular_control(db_session, organizacion_b, "org.1", ControlStatus.IMPLEMENTED, "C-B")
    sistema = _sistema(client, admin_org_a)
    assert _medida(_dda(client, admin_org_a, sistema["id"]), "org.1")["coverage"]["status"] == "without_control"


# ---------------------------------------------------------------- exclusiones


def test_excluir_una_medida_aplicable_exige_justificacion_y_queda_en_la_declaracion(
    client: TestClient, db_session: Session, grc_manager_org_a: User
):
    sistema = _sistema(client, grc_manager_org_a)
    justificacion = "El sistema no dispone de desarrollo propio: se adquiere como producto cerrado."
    respuesta = client.put(
        f"{BASE}/systems/{sistema['id']}/exclusions/mp.sw.1",
        json={"justification": justificacion},
        headers=auth_headers(grc_manager_org_a),
    )
    assert respuesta.status_code == 200
    assert respuesta.json()["justification"] == justificacion

    dda = _dda(client, grc_manager_org_a, sistema["id"])
    medida = _medida(dda, "mp.sw.1")
    assert medida["status"] == "excluded"
    assert medida["exclusion"]["justification"] == justificacion
    assert medida["coverage"] is None
    assert dda["summary"]["excluded"] == 1
    assert _acciones(db_session, "ens_measure_exclusion_set") == 1


def test_la_justificacion_de_una_exclusion_no_puede_ser_vacia_ni_trivial(client: TestClient, grc_manager_org_a: User):
    sistema = _sistema(client, grc_manager_org_a)
    for corta in ("", "no", "corta"):
        respuesta = client.put(
            f"{BASE}/systems/{sistema['id']}/exclusions/mp.sw.1", json={"justification": corta},
            headers=auth_headers(grc_manager_org_a),
        )
        assert respuesta.status_code == 422


def test_no_se_puede_excluir_una_medida_que_ya_no_aplica(client: TestClient, grc_manager_org_a: User):
    sistema = _sistema(client, grc_manager_org_a, availability_level=None, integrity_level="low", confidentiality_level="low")
    respuesta = client.put(
        f"{BASE}/systems/{sistema['id']}/exclusions/op.cont.1", json={"justification": "x" * 20},
        headers=auth_headers(grc_manager_org_a),
    )
    assert respuesta.status_code == 409


def test_excluir_una_medida_inexistente_da_404(client: TestClient, grc_manager_org_a: User):
    sistema = _sistema(client, grc_manager_org_a)
    respuesta = client.put(
        f"{BASE}/systems/{sistema['id']}/exclusions/op.zz.9", json={"justification": "x" * 20},
        headers=auth_headers(grc_manager_org_a),
    )
    assert respuesta.status_code == 404


def test_volver_a_excluir_sustituye_la_justificacion(client: TestClient, grc_manager_org_a: User):
    sistema = _sistema(client, grc_manager_org_a)
    ruta = f"{BASE}/systems/{sistema['id']}/exclusions/mp.sw.1"
    client.put(ruta, json={"justification": "Primera justificación válida."}, headers=auth_headers(grc_manager_org_a))
    client.put(ruta, json={"justification": "Segunda justificación válida."}, headers=auth_headers(grc_manager_org_a))
    dda = _dda(client, grc_manager_org_a, sistema["id"])
    assert _medida(dda, "mp.sw.1")["exclusion"]["justification"] == "Segunda justificación válida."
    assert dda["summary"]["excluded"] == 1


def test_quitar_una_exclusion_devuelve_la_medida_a_aplicable(client: TestClient, db_session: Session, grc_manager_org_a: User):
    sistema = _sistema(client, grc_manager_org_a)
    ruta = f"{BASE}/systems/{sistema['id']}/exclusions/mp.sw.1"
    client.put(ruta, json={"justification": "Justificación suficiente."}, headers=auth_headers(grc_manager_org_a))
    assert client.delete(ruta, headers=auth_headers(grc_manager_org_a)).status_code == 204
    assert _medida(_dda(client, grc_manager_org_a, sistema["id"]), "mp.sw.1")["status"] == "applicable"
    assert client.delete(ruta, headers=auth_headers(grc_manager_org_a)).status_code == 404
    assert _acciones(db_session, "ens_measure_exclusion_removed") == 1


def test_solo_admin_y_grc_manager_gestionan_exclusiones(
    client: TestClient, grc_manager_org_a: User, analyst_org_a: User, viewer_org_a: User
):
    sistema = _sistema(client, grc_manager_org_a)
    ruta = f"{BASE}/systems/{sistema['id']}/exclusions/mp.sw.1"
    for usuario in (analyst_org_a, viewer_org_a):
        assert client.put(ruta, json={"justification": "x" * 20}, headers=auth_headers(usuario)).status_code == 403
        assert client.delete(ruta, headers=auth_headers(usuario)).status_code == 403


def test_una_exclusion_obsoleta_no_se_muestra_si_la_medida_deja_de_aplicar(client: TestClient, grc_manager_org_a: User):
    sistema = _sistema(client, grc_manager_org_a, confidentiality_level="medium", integrity_level="medium", availability_level="medium")
    client.put(
        f"{BASE}/systems/{sistema['id']}/exclusions/op.cont.1", json={"justification": "Justificación suficiente."},
        headers=auth_headers(grc_manager_org_a),
    )
    client.patch(f"{BASE}/systems/{sistema['id']}", json={"availability_level": None}, headers=auth_headers(grc_manager_org_a))
    medida = _medida(_dda(client, grc_manager_org_a, sistema["id"]), "op.cont.1")
    assert medida["status"] == "not_applicable" and medida["exclusion"] is None


# ---------------------------------------------------------------- CSV


def _leer_csv(respuesta) -> list[list[str]]:
    assert respuesta.content.startswith("﻿".encode("utf-8"))
    texto = respuesta.content.decode("utf-8-sig")
    return list(csv.reader(io.StringIO(texto), delimiter=";"))


def test_exportar_la_declaracion_en_csv(client: TestClient, db_session: Session, grc_manager_org_a: User):
    sistema = _sistema(client, grc_manager_org_a)
    client.put(
        f"{BASE}/systems/{sistema['id']}/exclusions/mp.sw.1", json={"justification": "Producto cerrado sin desarrollo."},
        headers=auth_headers(grc_manager_org_a),
    )
    respuesta = client.get(f"{BASE}/systems/{sistema['id']}/applicability.csv", headers=auth_headers(grc_manager_org_a))
    assert respuesta.status_code == 200
    assert respuesta.headers["content-type"].startswith("text/csv")
    assert 'filename="declaracion-aplicabilidad-SIS-001.csv"' in respuesta.headers["content-disposition"]

    filas = _leer_csv(respuesta)
    assert filas[0][:4] == ["Código", "Medida", "Grupo", "Aplicabilidad"]
    assert len(filas) == 74
    por_codigo = {f[0]: f for f in filas[1:]}
    assert por_codigo["org.1"][3] == "Aplica"
    assert por_codigo["mp.sw.1"][3] == "Excluida" and por_codigo["mp.sw.1"][5] == "Producto cerrado sin desarrollo."
    assert por_codigo["op.pl.5"][3] == "Aplica"  # categoría media
    assert por_codigo["op.cont.2"][3] == "No aplica" and "Anexo II" in por_codigo["op.cont.2"][5]
    assert _acciones(db_session, "ens_applicability_exported") == 1


def test_el_csv_neutraliza_formulas_en_los_textos_del_usuario(client: TestClient, grc_manager_org_a: User):
    sistema = _sistema(client, grc_manager_org_a)
    client.put(
        f"{BASE}/systems/{sistema['id']}/exclusions/mp.sw.1", json={"justification": "=HYPERLINK(\"http://x\";\"y\")"},
        headers=auth_headers(grc_manager_org_a),
    )
    respuesta = client.get(f"{BASE}/systems/{sistema['id']}/applicability.csv", headers=auth_headers(grc_manager_org_a))
    fila = next(f for f in _leer_csv(respuesta)[1:] if f[0] == "mp.sw.1")
    assert fila[5].startswith("'=")


def test_el_csv_muestra_los_refuerzos_a_elegir(client: TestClient, grc_manager_org_a: User):
    sistema = _sistema(client, grc_manager_org_a)
    respuesta = client.get(f"{BASE}/systems/{sistema['id']}/applicability.csv", headers=auth_headers(grc_manager_org_a))
    fila = next(f for f in _leer_csv(respuesta)[1:] if f[0] == "op.acc.5")
    assert "R5" in fila[4] and "R2 o R3 o R4 (a elegir)" in fila[4]


def test_el_csv_exige_autenticacion(client: TestClient, grc_manager_org_a: User):
    sistema = _sistema(client, grc_manager_org_a)
    assert client.get(f"{BASE}/systems/{sistema['id']}/applicability.csv").status_code == 401


# ---------------------------------------------------------------- versión del catálogo (B4)


def test_la_declaracion_indica_la_version_del_catalogo(client: TestClient, grc_manager_org_a: User):
    sistema = _sistema(client, grc_manager_org_a)
    dda = _dda(client, grc_manager_org_a, sistema["id"])
    catalogo = client.get(f"{BASE}/catalog", headers=auth_headers(grc_manager_org_a)).json()
    assert dda["catalog"]["version"] == catalogo["catalog_version"] == "1.0.0"
    assert dda["catalog"]["source"] == "boe"
    assert dda["catalog"]["xml_sha256"] == catalogo["source"]["xml_sha256"]
    assert len(dda["catalog"]["xml_sha256"]) == 64


def test_exportar_deja_constancia_con_la_version_del_catalogo(
    client: TestClient, db_session: Session, grc_manager_org_a: User
):
    sistema = _sistema(client, grc_manager_org_a)
    respuesta = client.get(f"{BASE}/systems/{sistema['id']}/applicability.csv", headers=auth_headers(grc_manager_org_a))
    filas = _leer_csv(respuesta)
    assert filas[0][-1] == "Versión del catálogo"
    assert {f[-1] for f in filas[1:]} == {"1.0.0"}

    constancia = db_session.query(EnsApplicabilityStatement).one()
    assert constancia.organization_id == grc_manager_org_a.organization_id
    assert constancia.generated_by_id == grc_manager_org_a.id
    assert str(constancia.system_id) == sistema["id"]
    assert (constancia.system_code, constancia.format, constancia.category) == ("SIS-001", "csv", "medium")
    assert constancia.levels == {"C": "medium", "I": "medium", "T": None, "A": None, "D": "low"}
    assert constancia.catalog_version == "1.0.0"
    assert len(constancia.catalog_xml_sha256) == 64


def test_consultar_la_declaracion_en_pantalla_no_deja_constancia(
    client: TestClient, db_session: Session, grc_manager_org_a: User
):
    sistema = _sistema(client, grc_manager_org_a)
    _dda(client, grc_manager_org_a, sistema["id"])
    assert db_session.query(EnsApplicabilityStatement).count() == 0


def test_la_constancia_sobrevive_al_borrado_del_sistema(
    client: TestClient, db_session: Session, grc_manager_org_a: User
):
    sistema = _sistema(client, grc_manager_org_a)
    headers = auth_headers(grc_manager_org_a)
    client.get(f"{BASE}/systems/{sistema['id']}/applicability.csv", headers=headers)
    assert client.delete(f"{BASE}/systems/{sistema['id']}", headers=headers).status_code == 204
    db_session.expire_all()
    constancia = db_session.query(EnsApplicabilityStatement).one()
    assert constancia.system_id is None and constancia.system_code == "SIS-001"


# ---------------------------------------------------------------- criterios propios (B3)


def test_la_declaracion_marca_los_criterios_propios_que_usa(client: TestClient, grc_manager_org_a: User):
    sistema = _sistema(client, grc_manager_org_a)  # C medio, I medio, D bajo; T y A sin valorar
    client.put(
        f"{BASE}/systems/{sistema['id']}/exclusions/mp.sw.1",
        json={"justification": "Producto cerrado sin desarrollo."},
        headers=auth_headers(grc_manager_org_a),
    )
    dda = _dda(client, grc_manager_org_a, sistema["id"])
    assert _medida(dda, "org.1")["interpretations"] == []  # por categoría: sale directa del BOE
    assert "INT-04" in _medida(dda, "mp.sw.1")["interpretations"]
    usados = {i["id"] for i in dda["interpretations"]}
    assert usados == {i for m in dda["measures"] for i in m["interpretations"]}  # sin marco no hay INT-03
    assert all(i["source"] == "interpretacion" and i["pendiente_validar_ccn_stic"] for i in dda["interpretations"])

    client.post(f"{BASE}/framework/import", headers=auth_headers(grc_manager_org_a))
    assert "INT-03" in {i["id"] for i in _dda(client, grc_manager_org_a, sistema["id"])["interpretations"]}
