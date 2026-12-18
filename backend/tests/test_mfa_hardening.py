"""Pruebas de regresión del endurecimiento del MFA (Fase 1).

Cada prueba corresponde a un hallazgo de ``docs/security/mfa-threat-model.md``
y está escrita para FALLAR contra el código anterior al arreglo."""

import re
import threading
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

import jwt
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core import mfa as mfa_core
from app.core.config import settings
from app.core.mfa import codigo_totp
from app.core.rate_limit import limitador_login, limitador_mfa
from app.models.audit_log import AuditLog
from app.models.organization import Organization
from app.models.user import MfaRecoveryCode, User

from .conftest import (
    PASSWORD_DE_PRUEBA,
    Reloj,
    activar_mfa,
    auth_headers,
    forzar_solapamiento,
)

AUTH = "/api/v1/auth"
MFA = "/api/v1/auth/mfa"


def _login(client: TestClient, usuario: User, password: str = PASSWORD_DE_PRUEBA):
    return client.post(f"{AUTH}/login", data={"username": usuario.email, "password": password})


def _verificar(client: TestClient, mfa_token: str, **segundo_factor):
    return client.post(f"{MFA}/verify", json={"mfa_token": mfa_token, **segundo_factor})


def _sesion_con_mfa(client: TestClient, usuario: User, secreto: str, reloj: Reloj) -> str:
    """Inicia sesión completa (contraseña y código) y devuelve el token de acceso."""
    desafio = _login(client, usuario).json()["mfa_token"]
    respuesta = _verificar(client, desafio, code=reloj.codigo(secreto))
    assert respuesta.status_code == 200, respuesta.text
    reloj.avanzar()
    return respuesta.json()["access_token"]


def _bearer(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def _auditoria(db_session: Session, accion: str) -> list[AuditLog]:
    return db_session.query(AuditLog).filter(AuditLog.action == accion).all()


# ============================================================ H1: carrera en TOTP


def test_dos_verificaciones_simultaneas_con_el_mismo_codigo_totp_solo_una_tiene_exito(
    cliente_bd_real: Callable[[], TestClient],
    usuario_bd_real: Callable[[str], tuple[Organization, User]],
    reloj: Reloj,
    monkeypatch: pytest.MonkeyPatch,
):
    _, usuario = usuario_bd_real("carrera.totp@example.com")
    cliente = cliente_bd_real()
    headers = _bearer(_login(cliente, usuario).json()["access_token"])
    secreto = cliente.post(f"{MFA}/setup", json={"password": PASSWORD_DE_PRUEBA}, headers=headers).json()["secret"]
    assert cliente.post(f"{MFA}/enable", json={"code": reloj.codigo(secreto)}, headers=headers).status_code == 200
    reloj.avanzar()

    desafios = [_login(cliente, usuario).json()["mfa_token"] for _ in range(2)]
    codigo = reloj.codigo(secreto)

    def _enviar(desafio: str) -> int:
        return _verificar(cliente_bd_real(), desafio, code=codigo).status_code

    # Las dos peticiones comprueban el código y SOLO ENTONCES intentan consumirlo:
    # fuerza el peor orden posible de la carrera.
    barrera = threading.Barrier(2, timeout=10)
    original = mfa_core.consumir_paso_totp

    def _consumir_en_paralelo(*args, **kwargs):
        try:
            barrera.wait()
        except threading.BrokenBarrierError:
            pass
        return original(*args, **kwargs)

    monkeypatch.setattr(mfa_core, "consumir_paso_totp", _consumir_en_paralelo)
    with ThreadPoolExecutor(max_workers=2) as pool:
        estados = sorted(pool.map(_enviar, desafios))

    assert estados == [200, 401]


def test_dos_verificaciones_simultaneas_con_el_mismo_codigo_de_recuperacion_solo_una_tiene_exito(
    cliente_bd_real: Callable[[], TestClient],
    usuario_bd_real: Callable[[str], tuple[Organization, User]],
    reloj: Reloj,
):
    _, usuario = usuario_bd_real("carrera.recuperacion@example.com")
    cliente = cliente_bd_real()
    headers = _bearer(_login(cliente, usuario).json()["access_token"])
    secreto = cliente.post(f"{MFA}/setup", json={"password": PASSWORD_DE_PRUEBA}, headers=headers).json()["secret"]
    codigos = cliente.post(f"{MFA}/enable", json={"code": reloj.codigo(secreto)}, headers=headers).json()["recovery_codes"]

    desafios = [_login(cliente, usuario).json()["mfa_token"] for _ in range(2)]

    def _enviar(desafio: str) -> int:
        return _verificar(cliente_bd_real(), desafio, recovery_code=codigos[0]).status_code

    with forzar_solapamiento("mfa_recovery_codes"), ThreadPoolExecutor(max_workers=2) as pool:
        estados = sorted(pool.map(_enviar, desafios))

    assert estados == [200, 401]


# ============================================================ H2: revocación de sesiones


def test_token_emitido_antes_de_desactivar_el_mfa_es_rechazado_despues(
    client: TestClient, db_session: Session, viewer_org_a: User, reloj: Reloj
):
    secreto, _ = activar_mfa(client, viewer_org_a, reloj)
    token_antiguo = _sesion_con_mfa(client, viewer_org_a, secreto, reloj)
    assert client.get(f"{AUTH}/me", headers=_bearer(token_antiguo)).status_code == 200

    desactivar = client.post(
        f"{MFA}/disable",
        json={"password": PASSWORD_DE_PRUEBA, "code": reloj.codigo(secreto)},
        headers=_bearer(token_antiguo),
    )
    assert desactivar.status_code in (200, 204)

    assert client.get(f"{AUTH}/me", headers=_bearer(token_antiguo)).status_code == 401


def test_al_desactivar_el_mfa_la_sesion_que_lo_hizo_recibe_un_token_nuevo_valido(
    client: TestClient, viewer_org_a: User, reloj: Reloj
):
    secreto, _ = activar_mfa(client, viewer_org_a, reloj)
    token = _sesion_con_mfa(client, viewer_org_a, secreto, reloj)
    respuesta = client.post(
        f"{MFA}/disable",
        json={"password": PASSWORD_DE_PRUEBA, "code": reloj.codigo(secreto)},
        headers=_bearer(token),
    )
    assert respuesta.status_code == 200
    assert client.get(f"{AUTH}/me", headers=_bearer(respuesta.json()["access_token"])).status_code == 200


def test_un_token_sin_la_version_correcta_es_rechazado(client: TestClient, db_session: Session, viewer_org_a: User):
    viejo = jwt.encode(
        {"sub": str(viewer_org_a.id), "exp": datetime.now(timezone.utc) + timedelta(minutes=5), "tv": 0},
        settings.SECRET_KEY,
        algorithm=settings.JWT_ALGORITHM,
    )
    assert client.get(f"{AUTH}/me", headers=_bearer(viejo)).status_code == 200
    viewer_org_a.token_version = 1
    db_session.commit()
    assert client.get(f"{AUTH}/me", headers=_bearer(viejo)).status_code == 401


# ============================================================ cambio de contraseña


def test_cambiar_la_contrasena_revoca_las_sesiones_anteriores(client: TestClient, viewer_org_a: User):
    token_antiguo = _login(client, viewer_org_a).json()["access_token"]
    respuesta = client.post(
        f"{AUTH}/change-password",
        json={"current_password": PASSWORD_DE_PRUEBA, "new_password": "OtraClave456!"},
        headers=_bearer(token_antiguo),
    )
    assert respuesta.status_code == 200
    assert client.get(f"{AUTH}/me", headers=_bearer(token_antiguo)).status_code == 401
    assert client.get(f"{AUTH}/me", headers=_bearer(respuesta.json()["access_token"])).status_code == 200
    assert _login(client, viewer_org_a, "OtraClave456!").status_code == 200
    assert _login(client, viewer_org_a).status_code == 401


def test_cambiar_la_contrasena_exige_la_actual_y_una_nueva_distinta(client: TestClient, viewer_org_a: User):
    headers = auth_headers(viewer_org_a)
    mala = client.post(
        f"{AUTH}/change-password", json={"current_password": "equivocada", "new_password": "OtraClave456!"}, headers=headers
    )
    assert mala.status_code == 400
    igual = client.post(
        f"{AUTH}/change-password",
        json={"current_password": PASSWORD_DE_PRUEBA, "new_password": PASSWORD_DE_PRUEBA},
        headers=headers,
    )
    assert igual.status_code == 400
    corta = client.post(
        f"{AUTH}/change-password", json={"current_password": PASSWORD_DE_PRUEBA, "new_password": "corta"}, headers=headers
    )
    assert corta.status_code == 422


def test_con_mfa_activo_cambiar_la_contrasena_exige_un_codigo_valido(
    client: TestClient, viewer_org_a: User, reloj: Reloj
):
    secreto, _ = activar_mfa(client, viewer_org_a, reloj)
    token = _sesion_con_mfa(client, viewer_org_a, secreto, reloj)
    cuerpo = {"current_password": PASSWORD_DE_PRUEBA, "new_password": "OtraClave456!"}
    sin_codigo = client.post(f"{AUTH}/change-password", json=cuerpo, headers=_bearer(token))
    assert sin_codigo.status_code == 400
    con_codigo = client.post(
        f"{AUTH}/change-password", json={**cuerpo, "code": reloj.codigo(secreto)}, headers=_bearer(token)
    )
    assert con_codigo.status_code == 200


def test_el_cambio_de_contrasena_queda_auditado(client: TestClient, db_session: Session, viewer_org_a: User):
    client.post(
        f"{AUTH}/change-password",
        json={"current_password": PASSWORD_DE_PRUEBA, "new_password": "OtraClave456!"},
        headers=auth_headers(viewer_org_a),
    )
    assert len(_auditoria(db_session, "password_changed")) == 1


# ============================================================ H3: step-up y reset administrativo


def _step_up(client: TestClient, admin: User, secreto: str, reloj: Reloj) -> str:
    respuesta = client.post(f"{MFA}/step-up", json={"code": reloj.codigo(secreto)}, headers=auth_headers(admin))
    assert respuesta.status_code == 200, respuesta.text
    reloj.avanzar()
    return respuesta.json()["step_up_token"]


def _reset(client: TestClient, admin: User, objetivo: User, **cuerpo):
    return client.post(f"{'/api/v1/users'}/{objetivo.id}/mfa/reset", json=cuerpo, headers=auth_headers(admin))


MOTIVO = "El usuario perdió el dispositivo y los códigos de recuperación."


def test_reset_administrativo_sin_step_up_da_403(client: TestClient, admin_org_a: User, viewer_org_a: User, reloj: Reloj):
    activar_mfa(client, viewer_org_a, reloj)
    assert _reset(client, admin_org_a, viewer_org_a, reason=MOTIVO).status_code == 403
    assert _reset(client, admin_org_a, viewer_org_a, reason=MOTIVO, step_up_token="no-es-un-token").status_code == 403
    assert client.get(f"{MFA}/status", headers=auth_headers(viewer_org_a)).json()["enabled"] is True


def test_un_admin_sin_mfa_no_puede_hacer_step_up(client: TestClient, admin_org_a: User):
    respuesta = client.post(f"{MFA}/step-up", json={"code": "123456"}, headers=auth_headers(admin_org_a))
    assert respuesta.status_code == 403


def test_reset_con_step_up_restablece_audita_y_revoca_las_sesiones(
    client: TestClient, db_session: Session, admin_org_a: User, viewer_org_a: User, reloj: Reloj
):
    secreto_admin, _ = activar_mfa(client, admin_org_a, reloj)
    secreto_viewer, _ = activar_mfa(client, viewer_org_a, reloj)
    sesion_del_viewer = _sesion_con_mfa(client, viewer_org_a, secreto_viewer, reloj)
    token = _step_up(client, admin_org_a, secreto_admin, reloj)

    respuesta = _reset(client, admin_org_a, viewer_org_a, reason=MOTIVO, step_up_token=token)
    assert respuesta.status_code == 204

    db_session.refresh(viewer_org_a)
    assert viewer_org_a.mfa_enabled is False
    assert client.get(f"{AUTH}/me", headers=_bearer(sesion_del_viewer)).status_code == 401
    eventos = _auditoria(db_session, "mfa_reset_by_admin")
    assert len(eventos) == 1
    assert eventos[0].user_id == admin_org_a.id
    assert eventos[0].entity_id == viewer_org_a.id
    assert eventos[0].details["reason"] == MOTIVO
    assert eventos[0].details["target_user_id"] == str(viewer_org_a.id)
    assert eventos[0].ip_address is not None


def test_el_token_de_step_up_es_de_un_solo_uso(
    client: TestClient, admin_org_a: User, viewer_org_a: User, analyst_org_a: User, reloj: Reloj
):
    secreto_admin, _ = activar_mfa(client, admin_org_a, reloj)
    activar_mfa(client, viewer_org_a, reloj)
    activar_mfa(client, analyst_org_a, reloj)
    token = _step_up(client, admin_org_a, secreto_admin, reloj)
    assert _reset(client, admin_org_a, viewer_org_a, reason=MOTIVO, step_up_token=token).status_code == 204
    assert _reset(client, admin_org_a, analyst_org_a, reason=MOTIVO, step_up_token=token).status_code == 403


def test_un_step_up_de_otro_administrador_no_sirve(
    client: TestClient, db_session: Session, admin_org_a: User, grc_manager_org_a: User, viewer_org_a: User, reloj: Reloj
):
    from app.models.user import UserRole

    grc_manager_org_a.role = UserRole.ADMIN
    db_session.commit()
    secreto_otro, _ = activar_mfa(client, grc_manager_org_a, reloj)
    activar_mfa(client, admin_org_a, reloj)
    activar_mfa(client, viewer_org_a, reloj)
    token_ajeno = _step_up(client, grc_manager_org_a, secreto_otro, reloj)
    assert _reset(client, admin_org_a, viewer_org_a, reason=MOTIVO, step_up_token=token_ajeno).status_code == 403


def test_un_token_de_acceso_no_vale_como_step_up(client: TestClient, admin_org_a: User, viewer_org_a: User, reloj: Reloj):
    activar_mfa(client, admin_org_a, reloj)
    activar_mfa(client, viewer_org_a, reloj)
    falso = auth_headers(admin_org_a)["Authorization"].split()[1]
    assert _reset(client, admin_org_a, viewer_org_a, reason=MOTIVO, step_up_token=falso).status_code == 403


def test_el_motivo_del_reset_es_obligatorio(client: TestClient, admin_org_a: User, viewer_org_a: User, reloj: Reloj):
    secreto_admin, _ = activar_mfa(client, admin_org_a, reloj)
    activar_mfa(client, viewer_org_a, reloj)
    token = _step_up(client, admin_org_a, secreto_admin, reloj)
    assert _reset(client, admin_org_a, viewer_org_a, step_up_token=token).status_code == 422
    assert _reset(client, admin_org_a, viewer_org_a, reason="corto", step_up_token=token).status_code == 422


def test_un_admin_no_puede_restablecer_su_propio_mfa_por_esta_via(client: TestClient, admin_org_a: User, reloj: Reloj):
    secreto, _ = activar_mfa(client, admin_org_a, reloj)
    token = _step_up(client, admin_org_a, secreto, reloj)
    assert _reset(client, admin_org_a, admin_org_a, reason=MOTIVO, step_up_token=token).status_code == 403
    assert client.get(f"{MFA}/status", headers=auth_headers(admin_org_a)).json()["enabled"] is True


def test_solo_un_admin_puede_restablecer_y_nunca_entre_organizaciones(
    client: TestClient, admin_org_a: User, admin_org_b: User, viewer_org_a: User, analyst_org_a: User, reloj: Reloj
):
    secreto_b, _ = activar_mfa(client, admin_org_b, reloj)
    activar_mfa(client, viewer_org_a, reloj)
    assert _reset(client, analyst_org_a, viewer_org_a, reason=MOTIVO, step_up_token="x").status_code == 403
    token = _step_up(client, admin_org_b, secreto_b, reloj)
    assert _reset(client, admin_org_b, viewer_org_a, reason=MOTIVO, step_up_token=token).status_code == 404


def test_el_endpoint_antiguo_de_reset_sin_step_up_ya_no_existe(client: TestClient, admin_org_a: User, viewer_org_a: User):
    respuesta = client.delete(f"/api/v1/users/{viewer_org_a.id}/mfa", headers=auth_headers(admin_org_a))
    assert respuesta.status_code in (404, 405)


# ============================================================ H3b: reset de emergencia (CLI)


def test_el_reset_de_emergencia_limpia_el_mfa_revoca_sesiones_y_audita(
    client: TestClient, db_session: Session, viewer_org_a: User, reloj: Reloj
):
    from app.cli import reset_mfa

    secreto, _ = activar_mfa(client, viewer_org_a, reloj)
    sesion = _sesion_con_mfa(client, viewer_org_a, secreto, reloj)

    reset_mfa(db_session, viewer_org_a.email, "Pérdida de dispositivo verificada por teléfono.")

    db_session.refresh(viewer_org_a)
    assert viewer_org_a.mfa_enabled is False
    assert client.get(f"{AUTH}/me", headers=_bearer(sesion)).status_code == 401
    eventos = _auditoria(db_session, "mfa_reset_by_cli")
    assert len(eventos) == 1 and eventos[0].user_id is None
    assert eventos[0].details["reason"] == "Pérdida de dispositivo verificada por teléfono."


def test_el_reset_de_emergencia_exige_usuario_existente_y_motivo(db_session: Session, viewer_org_a: User):
    import pytest

    from app.cli import reset_mfa

    with pytest.raises(ValueError):
        reset_mfa(db_session, "no-existe@example.com", "Motivo suficientemente largo.")
    with pytest.raises(ValueError):
        reset_mfa(db_session, viewer_org_a.email, "corto")


# ============================================================ H4: códigos de recuperación


FORMATO_CODIGO = re.compile(r"^[A-Z0-9]{4}(-[A-Z0-9]{6}){3}$")


def test_los_codigos_de_recuperacion_tienen_al_menos_80_bits_y_formato_legible(
    client: TestClient, viewer_org_a: User, reloj: Reloj
):
    import math

    _, codigos = activar_mfa(client, viewer_org_a, reloj)
    assert len(codigos) == 10 and len(set(codigos)) == 10
    for codigo in codigos:
        assert FORMATO_CODIGO.match(codigo), codigo
        secreto = codigo.replace("-", "")[4:]
        assert len(secreto) * math.log2(30) >= 80


def test_los_codigos_de_recuperacion_se_guardan_con_un_hash_lento_y_nunca_en_claro(
    client: TestClient, db_session: Session, viewer_org_a: User, reloj: Reloj
):
    _, codigos = activar_mfa(client, viewer_org_a, reloj)
    filas = db_session.query(MfaRecoveryCode).filter_by(user_id=viewer_org_a.id).all()
    assert len(filas) == 10
    for fila in filas:
        assert fila.code_hash.startswith("$2"), "se esperaba un hash bcrypt"
        assert not any(c.replace("-", "") in fila.code_hash for c in codigos)
    assert {f.code_id for f in filas} == {c.split("-")[0] for c in codigos}


def test_un_codigo_de_recuperacion_usado_se_rechaza_la_segunda_vez(client: TestClient, viewer_org_a: User, reloj: Reloj):
    _, codigos = activar_mfa(client, viewer_org_a, reloj)
    primero = _verificar(client, _login(client, viewer_org_a).json()["mfa_token"], recovery_code=codigos[0])
    segundo = _verificar(client, _login(client, viewer_org_a).json()["mfa_token"], recovery_code=codigos[0])
    assert (primero.status_code, segundo.status_code) == (200, 401)


def test_regenerar_codigos_invalida_todos_los_anteriores(client: TestClient, viewer_org_a: User, reloj: Reloj):
    secreto, antiguos = activar_mfa(client, viewer_org_a, reloj)
    nuevos = client.post(
        f"{MFA}/recovery-codes", json={"code": reloj.codigo(secreto)}, headers=auth_headers(viewer_org_a)
    ).json()["recovery_codes"]
    assert not set(nuevos) & set(antiguos)
    con_antiguo = _verificar(client, _login(client, viewer_org_a).json()["mfa_token"], recovery_code=antiguos[0])
    assert con_antiguo.status_code == 401


# ============================================================ H4b: bloqueo persistente


def _fallar(client: TestClient, usuario: User, veces: int) -> list[int]:
    estados = []
    for _ in range(veces):
        desafio = _login(client, usuario).json()["mfa_token"]
        estados.append(_verificar(client, desafio, code="000000").status_code)
    return estados


def test_tras_5_fallos_la_cuenta_se_bloquea_y_el_bloqueo_sobrevive_a_un_reinicio(
    client: TestClient, db_session: Session, viewer_org_a: User, reloj: Reloj
):
    secreto, _ = activar_mfa(client, viewer_org_a, reloj)
    assert _fallar(client, viewer_org_a, 5) == [401] * 5

    # "Reinicio del servidor": se pierde todo el estado en memoria.
    limitador_mfa.reiniciar()
    limitador_login.reiniciar()

    desafio = _login(client, viewer_org_a).json()["mfa_token"]
    bloqueado = _verificar(client, desafio, code=reloj.codigo(secreto))
    assert bloqueado.status_code == 429
    assert "Retry-After" in bloqueado.headers

    db_session.refresh(viewer_org_a)
    assert viewer_org_a.mfa_locked_until is not None
    assert viewer_org_a.mfa_locked_until > datetime.now(timezone.utc)


def test_el_bloqueo_caduca_y_un_acierto_reinicia_el_contador(
    client: TestClient, db_session: Session, viewer_org_a: User, reloj: Reloj
):
    secreto, _ = activar_mfa(client, viewer_org_a, reloj)
    _fallar(client, viewer_org_a, 5)
    viewer_org_a.mfa_locked_until = datetime.now(timezone.utc) - timedelta(seconds=1)
    db_session.commit()

    desafio = _login(client, viewer_org_a).json()["mfa_token"]
    assert _verificar(client, desafio, code=reloj.codigo(secreto)).status_code == 200
    db_session.refresh(viewer_org_a)
    assert viewer_org_a.mfa_failed_attempts == 0
    assert viewer_org_a.mfa_locked_until is None


def test_un_bloqueo_activo_tambien_impide_desactivar_el_mfa(
    client: TestClient, db_session: Session, viewer_org_a: User, reloj: Reloj
):
    secreto, _ = activar_mfa(client, viewer_org_a, reloj)
    viewer_org_a.mfa_locked_until = datetime.now(timezone.utc) + timedelta(minutes=10)
    db_session.commit()
    respuesta = client.post(
        f"{MFA}/disable",
        json={"password": PASSWORD_DE_PRUEBA, "code": reloj.codigo(secreto)},
        headers=auth_headers(viewer_org_a),
    )
    assert respuesta.status_code == 429


# ============================================================ H5: desafío de un solo uso


def test_el_desafio_no_puede_reutilizarse_tras_un_login_correcto(client: TestClient, viewer_org_a: User, reloj: Reloj):
    secreto, _ = activar_mfa(client, viewer_org_a, reloj)
    desafio = _login(client, viewer_org_a).json()["mfa_token"]
    assert _verificar(client, desafio, code=reloj.codigo(secreto)).status_code == 200
    reloj.avanzar()
    assert _verificar(client, desafio, code=reloj.codigo(secreto)).status_code == 401


def test_superar_los_intentos_de_un_desafio_lo_invalida_aunque_luego_el_codigo_sea_correcto(
    client: TestClient, viewer_org_a: User, reloj: Reloj
):
    secreto, _ = activar_mfa(client, viewer_org_a, reloj)
    desafio = _login(client, viewer_org_a).json()["mfa_token"]
    for _ in range(settings.MFA_CHALLENGE_MAX_ATTEMPTS):
        assert _verificar(client, desafio, code="000000").status_code == 401
    assert _verificar(client, desafio, code=reloj.codigo(secreto)).status_code == 401


def test_un_desafio_firmado_pero_no_registrado_en_el_servidor_se_rechaza(
    client: TestClient, viewer_org_a: User, reloj: Reloj
):
    import uuid

    secreto, _ = activar_mfa(client, viewer_org_a, reloj)
    falso = jwt.encode(
        {
            "sub": str(viewer_org_a.id),
            "exp": datetime.now(timezone.utc) + timedelta(minutes=5),
            "typ": "mfa_challenge",
            "jti": str(uuid.uuid4()),
        },
        settings.SECRET_KEY,
        algorithm=settings.JWT_ALGORITHM,
    )
    assert _verificar(client, falso, code=reloj.codigo(secreto)).status_code == 401


def test_un_desafio_caducado_en_el_servidor_se_rechaza(
    client: TestClient, db_session: Session, viewer_org_a: User, reloj: Reloj
):
    from app.models.user import MfaChallenge

    secreto, _ = activar_mfa(client, viewer_org_a, reloj)
    desafio = _login(client, viewer_org_a).json()["mfa_token"]
    db_session.query(MfaChallenge).update({"expires_at": datetime.now(timezone.utc) - timedelta(seconds=1)})
    db_session.commit()
    assert _verificar(client, desafio, code=reloj.codigo(secreto)).status_code == 401


# ============================================================ H7: reautenticación en el enrolamiento


def test_el_enrolamiento_exige_la_contrasena(client: TestClient, viewer_org_a: User):
    headers = auth_headers(viewer_org_a)
    assert client.post(f"{MFA}/setup", headers=headers).status_code == 422
    assert client.post(f"{MFA}/setup", json={"password": "incorrecta"}, headers=headers).status_code == 400
    assert client.post(f"{MFA}/setup", json={"password": PASSWORD_DE_PRUEBA}, headers=headers).status_code == 200


def test_secreto_y_codigos_no_se_filtran_por_audit_log(
    client: TestClient, db_session: Session, viewer_org_a: User, reloj: Reloj
):
    secreto, codigos = activar_mfa(client, viewer_org_a, reloj)
    volcado = " ".join(str(e.details) for e in db_session.query(AuditLog).all() if e.details)
    assert secreto not in volcado
    assert not any(c in volcado for c in codigos)
    assert codigo_totp(secreto, reloj.paso) not in volcado


# ============================================================ límite por IP (en memoria)


def test_el_limite_por_ip_de_verificaciones_responde_429(client: TestClient, viewer_org_a: User):
    estados = [_verificar(client, "no-es-un-jwt", code="000000").status_code for _ in range(21)]
    assert estados[:20] == [401] * 20
    assert estados[20] == 429
