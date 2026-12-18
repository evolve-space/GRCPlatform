"""Pruebas de la API de MFA (TOTP): alta, login en dos pasos, códigos de
recuperación, desactivación y restablecimiento por un administrador."""

import uuid
from datetime import timedelta

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.security import create_access_token, create_typed_token
from app.models.audit_log import AuditLog
from app.models.user import MfaRecoveryCode, User

from .conftest import PASSWORD_DE_PRUEBA, Reloj as _Reloj, activar_mfa, auth_headers

PASSWORD = PASSWORD_DE_PRUEBA


_activar_mfa = activar_mfa


def _login(client: TestClient, usuario: User):
    return client.post("/api/v1/auth/login", data={"username": usuario.email, "password": PASSWORD})


def _acciones_auditadas(db_session: Session, accion: str) -> int:
    return db_session.query(AuditLog).filter(AuditLog.action == accion).count()


# ---------------------------------------------------------------- alta


def test_estado_inicial_sin_mfa(client: TestClient, viewer_org_a: User):
    respuesta = client.get("/api/v1/auth/mfa/status", headers=auth_headers(viewer_org_a))
    assert respuesta.status_code == 200
    assert respuesta.json() == {"enabled": False, "recovery_codes_remaining": 0}


def test_los_endpoints_de_mfa_exigen_autenticacion(client: TestClient):
    assert client.get("/api/v1/auth/mfa/status").status_code == 401
    assert client.post("/api/v1/auth/mfa/setup").status_code == 401
    assert client.post("/api/v1/auth/mfa/enable", json={"code": "123456"}).status_code == 401
    assert client.post("/api/v1/auth/mfa/disable", json={"password": "x", "code": "123456"}).status_code == 401


def test_setup_devuelve_secreto_y_uri_y_lo_guarda_cifrado(
    client: TestClient, db_session: Session, viewer_org_a: User
):
    respuesta = client.post("/api/v1/auth/mfa/setup", json={"password": PASSWORD}, headers=auth_headers(viewer_org_a))
    assert respuesta.status_code == 200
    cuerpo = respuesta.json()
    assert len(cuerpo["secret"]) == 32
    assert cuerpo["otpauth_uri"].startswith("otpauth://totp/")
    assert cuerpo["secret"] in cuerpo["otpauth_uri"]

    db_session.refresh(viewer_org_a)
    assert viewer_org_a.mfa_enabled is False
    assert viewer_org_a.mfa_secret_encrypted is not None
    assert cuerpo["secret"] not in viewer_org_a.mfa_secret_encrypted


def test_setup_repetido_antes_de_confirmar_sustituye_el_secreto(client: TestClient, viewer_org_a: User):
    primero = client.post("/api/v1/auth/mfa/setup", json={"password": PASSWORD}, headers=auth_headers(viewer_org_a)).json()["secret"]
    segundo = client.post("/api/v1/auth/mfa/setup", json={"password": PASSWORD}, headers=auth_headers(viewer_org_a)).json()["secret"]
    assert primero != segundo


def test_enable_sin_setup_previo_da_409(client: TestClient, viewer_org_a: User):
    respuesta = client.post("/api/v1/auth/mfa/enable", json={"code": "123456"}, headers=auth_headers(viewer_org_a))
    assert respuesta.status_code == 409


def test_enable_con_codigo_incorrecto_da_400_y_no_activa_el_mfa(
    client: TestClient, db_session: Session, viewer_org_a: User, reloj: _Reloj
):
    headers = auth_headers(viewer_org_a)
    secreto = client.post("/api/v1/auth/mfa/setup", json={"password": PASSWORD}, headers=headers).json()["secret"]
    incorrecto = reloj.codigo(secreto, desfase=5)
    respuesta = client.post("/api/v1/auth/mfa/enable", json={"code": incorrecto}, headers=headers)
    assert respuesta.status_code == 400
    db_session.refresh(viewer_org_a)
    assert viewer_org_a.mfa_enabled is False


def test_enable_correcto_activa_el_mfa_y_entrega_10_codigos_de_recuperacion(
    client: TestClient, db_session: Session, viewer_org_a: User, reloj: _Reloj
):
    _, codigos = _activar_mfa(client, viewer_org_a, reloj)
    assert len(codigos) == 10 and len(set(codigos)) == 10

    estado = client.get("/api/v1/auth/mfa/status", headers=auth_headers(viewer_org_a)).json()
    assert estado == {"enabled": True, "recovery_codes_remaining": 10}
    assert client.get("/api/v1/auth/me", headers=auth_headers(viewer_org_a)).json()["mfa_enabled"] is True
    assert _acciones_auditadas(db_session, "mfa_enabled") == 1




def test_setup_con_mfa_ya_activo_da_409(client: TestClient, viewer_org_a: User, reloj: _Reloj):
    _activar_mfa(client, viewer_org_a, reloj)
    assert client.post("/api/v1/auth/mfa/setup", json={"password": PASSWORD}, headers=auth_headers(viewer_org_a)).status_code == 409
    assert client.post("/api/v1/auth/mfa/enable", json={"code": "123456"}, headers=auth_headers(viewer_org_a)).status_code == 409


def test_la_respuesta_de_me_no_expone_datos_secretos_de_mfa(client: TestClient, viewer_org_a: User, reloj: _Reloj):
    _activar_mfa(client, viewer_org_a, reloj)
    cuerpo = client.get("/api/v1/auth/me", headers=auth_headers(viewer_org_a)).json()
    assert not any(clave.startswith("mfa_secret") for clave in cuerpo)
    assert "mfa_last_used_step" not in cuerpo


# ---------------------------------------------------------------- login


def test_login_sin_mfa_no_cambia(client: TestClient, viewer_org_a: User):
    cuerpo = _login(client, viewer_org_a).json()
    assert "access_token" in cuerpo
    assert "mfa_required" not in cuerpo


def test_login_con_mfa_devuelve_un_desafio_y_no_un_token_de_acceso(
    client: TestClient, viewer_org_a: User, reloj: _Reloj
):
    _activar_mfa(client, viewer_org_a, reloj)
    respuesta = _login(client, viewer_org_a)
    assert respuesta.status_code == 200
    cuerpo = respuesta.json()
    assert cuerpo["mfa_required"] is True
    assert cuerpo["mfa_token"]
    assert "access_token" not in cuerpo


def test_login_con_mfa_y_contrasena_incorrecta_sigue_dando_401(client: TestClient, viewer_org_a: User, reloj: _Reloj):
    _activar_mfa(client, viewer_org_a, reloj)
    respuesta = client.post("/api/v1/auth/login", data={"username": viewer_org_a.email, "password": "mala"})
    assert respuesta.status_code == 401


def test_el_token_de_desafio_no_sirve_como_token_de_acceso(client: TestClient, viewer_org_a: User, reloj: _Reloj):
    _activar_mfa(client, viewer_org_a, reloj)
    mfa_token = _login(client, viewer_org_a).json()["mfa_token"]
    respuesta = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {mfa_token}"})
    assert respuesta.status_code == 401


def test_verify_con_codigo_valido_entrega_un_token_de_acceso_funcional(
    client: TestClient, viewer_org_a: User, reloj: _Reloj
):
    secreto, _ = _activar_mfa(client, viewer_org_a, reloj)
    mfa_token = _login(client, viewer_org_a).json()["mfa_token"]
    respuesta = client.post("/api/v1/auth/mfa/verify", json={"mfa_token": mfa_token, "code": reloj.codigo(secreto)})
    assert respuesta.status_code == 200
    token = respuesta.json()["access_token"]
    me = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert me.status_code == 200
    assert me.json()["email"] == viewer_org_a.email


def test_verify_con_codigo_incorrecto_da_401_y_lo_audita(
    client: TestClient, db_session: Session, viewer_org_a: User, reloj: _Reloj
):
    secreto, _ = _activar_mfa(client, viewer_org_a, reloj)
    mfa_token = _login(client, viewer_org_a).json()["mfa_token"]
    respuesta = client.post(
        "/api/v1/auth/mfa/verify", json={"mfa_token": mfa_token, "code": reloj.codigo(secreto, desfase=7)}
    )
    assert respuesta.status_code == 401
    assert _acciones_auditadas(db_session, "mfa_verify_failed") == 1


def test_verify_no_acepta_reutilizar_un_codigo_ya_consumido(client: TestClient, viewer_org_a: User, reloj: _Reloj):
    secreto, _ = _activar_mfa(client, viewer_org_a, reloj)
    codigo = reloj.codigo(secreto)
    mfa_token = _login(client, viewer_org_a).json()["mfa_token"]
    assert client.post("/api/v1/auth/mfa/verify", json={"mfa_token": mfa_token, "code": codigo}).status_code == 200
    assert client.post("/api/v1/auth/mfa/verify", json={"mfa_token": mfa_token, "code": codigo}).status_code == 401


def test_el_codigo_usado_al_activar_no_sirve_para_el_primer_login(client: TestClient, viewer_org_a: User, reloj: _Reloj):
    headers = auth_headers(viewer_org_a)
    secreto = client.post("/api/v1/auth/mfa/setup", json={"password": PASSWORD}, headers=headers).json()["secret"]
    codigo = reloj.codigo(secreto)
    assert client.post("/api/v1/auth/mfa/enable", json={"code": codigo}, headers=headers).status_code == 200
    mfa_token = _login(client, viewer_org_a).json()["mfa_token"]
    assert client.post("/api/v1/auth/mfa/verify", json={"mfa_token": mfa_token, "code": codigo}).status_code == 401


def test_verify_rechaza_tokens_de_desafio_invalidos(client: TestClient, viewer_org_a: User, reloj: _Reloj):
    secreto, _ = _activar_mfa(client, viewer_org_a, reloj)
    codigo = reloj.codigo(secreto)

    caducado = create_typed_token(
        str(viewer_org_a.id), "mfa_challenge", str(uuid.uuid4()), timedelta(minutes=-1)
    )
    token_de_acceso = create_access_token(str(viewer_org_a.id))
    for malo in (caducado, token_de_acceso, "no-es-un-jwt"):
        respuesta = client.post("/api/v1/auth/mfa/verify", json={"mfa_token": malo, "code": codigo})
        assert respuesta.status_code == 401


def test_verify_exige_exactamente_un_segundo_factor(client: TestClient, viewer_org_a: User, reloj: _Reloj):
    _activar_mfa(client, viewer_org_a, reloj)
    mfa_token = _login(client, viewer_org_a).json()["mfa_token"]
    assert client.post("/api/v1/auth/mfa/verify", json={"mfa_token": mfa_token}).status_code == 422
    ambos = {"mfa_token": mfa_token, "code": "123456", "recovery_code": "AAAAA-BBBBB"}
    assert client.post("/api/v1/auth/mfa/verify", json=ambos).status_code == 422


def test_verify_de_un_usuario_desactivado_da_401(
    client: TestClient, db_session: Session, viewer_org_a: User, reloj: _Reloj
):
    secreto, _ = _activar_mfa(client, viewer_org_a, reloj)
    mfa_token = _login(client, viewer_org_a).json()["mfa_token"]
    viewer_org_a.is_active = False
    db_session.commit()
    respuesta = client.post("/api/v1/auth/mfa/verify", json={"mfa_token": mfa_token, "code": reloj.codigo(secreto)})
    assert respuesta.status_code == 401




# ---------------------------------------------------------------- recuperación


def test_un_codigo_de_recuperacion_permite_entrar_una_sola_vez(
    client: TestClient, db_session: Session, viewer_org_a: User, reloj: _Reloj
):
    _, codigos = _activar_mfa(client, viewer_org_a, reloj)
    mfa_token = _login(client, viewer_org_a).json()["mfa_token"]

    primero = client.post("/api/v1/auth/mfa/verify", json={"mfa_token": mfa_token, "recovery_code": codigos[0]})
    assert primero.status_code == 200
    segundo = client.post("/api/v1/auth/mfa/verify", json={"mfa_token": mfa_token, "recovery_code": codigos[0]})
    assert segundo.status_code == 401

    token = primero.json()["access_token"]
    estado = client.get("/api/v1/auth/mfa/status", headers={"Authorization": f"Bearer {token}"}).json()
    assert estado["recovery_codes_remaining"] == 9
    assert _acciones_auditadas(db_session, "mfa_recovery_code_used") == 1


def test_el_codigo_de_recuperacion_admite_minusculas_y_sin_guion(client: TestClient, viewer_org_a: User, reloj: _Reloj):
    _, codigos = _activar_mfa(client, viewer_org_a, reloj)
    mfa_token = _login(client, viewer_org_a).json()["mfa_token"]
    variante = codigos[3].lower().replace("-", "")
    respuesta = client.post("/api/v1/auth/mfa/verify", json={"mfa_token": mfa_token, "recovery_code": variante})
    assert respuesta.status_code == 200


def test_un_codigo_de_recuperacion_ajeno_no_funciona(
    client: TestClient, viewer_org_a: User, analyst_org_a: User, reloj: _Reloj
):
    _activar_mfa(client, viewer_org_a, reloj)
    _, codigos_analista = _activar_mfa(client, analyst_org_a, reloj)
    mfa_token = _login(client, viewer_org_a).json()["mfa_token"]
    respuesta = client.post(
        "/api/v1/auth/mfa/verify", json={"mfa_token": mfa_token, "recovery_code": codigos_analista[0]}
    )
    assert respuesta.status_code == 401


def test_si_el_secreto_no_se_puede_descifrar_el_codigo_de_recuperacion_sigue_funcionando(
    client: TestClient, db_session: Session, viewer_org_a: User, reloj: _Reloj
):
    secreto, codigos = _activar_mfa(client, viewer_org_a, reloj)
    viewer_org_a.mfa_secret_encrypted = "valor-cifrado-con-otra-clave"
    db_session.commit()
    mfa_token = _login(client, viewer_org_a).json()["mfa_token"]

    con_totp = client.post("/api/v1/auth/mfa/verify", json={"mfa_token": mfa_token, "code": reloj.codigo(secreto)})
    assert con_totp.status_code == 401
    con_recuperacion = client.post("/api/v1/auth/mfa/verify", json={"mfa_token": mfa_token, "recovery_code": codigos[0]})
    assert con_recuperacion.status_code == 200


def test_regenerar_codigos_invalida_los_anteriores(client: TestClient, viewer_org_a: User, reloj: _Reloj):
    secreto, antiguos = _activar_mfa(client, viewer_org_a, reloj)
    headers = auth_headers(viewer_org_a)

    respuesta = client.post("/api/v1/auth/mfa/recovery-codes", json={"code": reloj.codigo(secreto)}, headers=headers)
    assert respuesta.status_code == 200
    nuevos = respuesta.json()["recovery_codes"]
    assert len(nuevos) == 10 and not set(nuevos) & set(antiguos)

    mfa_token = _login(client, viewer_org_a).json()["mfa_token"]
    con_antiguo = client.post("/api/v1/auth/mfa/verify", json={"mfa_token": mfa_token, "recovery_code": antiguos[0]})
    assert con_antiguo.status_code == 401
    con_nuevo = client.post("/api/v1/auth/mfa/verify", json={"mfa_token": mfa_token, "recovery_code": nuevos[0]})
    assert con_nuevo.status_code == 200


def test_regenerar_codigos_exige_un_codigo_totp_valido(client: TestClient, viewer_org_a: User, reloj: _Reloj):
    _activar_mfa(client, viewer_org_a, reloj)
    respuesta = client.post(
        "/api/v1/auth/mfa/recovery-codes", json={"code": "000000"}, headers=auth_headers(viewer_org_a)
    )
    assert respuesta.status_code == 400


# ---------------------------------------------------------------- desactivar


def test_desactivar_exige_la_contrasena_correcta(client: TestClient, viewer_org_a: User, reloj: _Reloj):
    secreto, _ = _activar_mfa(client, viewer_org_a, reloj)
    respuesta = client.post(
        "/api/v1/auth/mfa/disable",
        json={"password": "incorrecta", "code": reloj.codigo(secreto)},
        headers=auth_headers(viewer_org_a),
    )
    assert respuesta.status_code == 400
    assert client.get("/api/v1/auth/mfa/status", headers=auth_headers(viewer_org_a)).json()["enabled"] is True


def test_desactivar_exige_un_segundo_factor_valido(client: TestClient, viewer_org_a: User, reloj: _Reloj):
    _activar_mfa(client, viewer_org_a, reloj)
    respuesta = client.post(
        "/api/v1/auth/mfa/disable",
        json={"password": PASSWORD, "code": "000000"},
        headers=auth_headers(viewer_org_a),
    )
    assert respuesta.status_code == 400
    assert client.get("/api/v1/auth/mfa/status", headers=auth_headers(viewer_org_a)).json()["enabled"] is True


def test_desactivar_correctamente_limpia_todo_y_permite_el_login_normal(
    client: TestClient, db_session: Session, viewer_org_a: User, reloj: _Reloj
):
    secreto, _ = _activar_mfa(client, viewer_org_a, reloj)
    respuesta = client.post(
        "/api/v1/auth/mfa/disable",
        json={"password": PASSWORD, "code": reloj.codigo(secreto)},
        headers=auth_headers(viewer_org_a),
    )
    assert respuesta.status_code == 200

    db_session.refresh(viewer_org_a)
    assert viewer_org_a.mfa_enabled is False
    assert viewer_org_a.mfa_secret_encrypted is None
    assert db_session.query(MfaRecoveryCode).filter_by(user_id=viewer_org_a.id).count() == 0
    assert "access_token" in _login(client, viewer_org_a).json()
    assert _acciones_auditadas(db_session, "mfa_disabled") == 1


def test_desactivar_con_un_codigo_de_recuperacion(client: TestClient, viewer_org_a: User, reloj: _Reloj):
    _, codigos = _activar_mfa(client, viewer_org_a, reloj)
    respuesta = client.post(
        "/api/v1/auth/mfa/disable",
        json={"password": PASSWORD, "recovery_code": codigos[0]},
        headers=auth_headers(viewer_org_a),
    )
    assert respuesta.status_code == 200


def test_desactivar_sin_mfa_activo_da_409(client: TestClient, viewer_org_a: User):
    respuesta = client.post(
        "/api/v1/auth/mfa/disable",
        json={"password": PASSWORD, "code": "123456"},
        headers=auth_headers(viewer_org_a),
    )
    assert respuesta.status_code == 409


# ---------------------------------------------------------------- administración





