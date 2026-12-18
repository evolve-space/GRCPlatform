import math
import uuid
from datetime import datetime, timedelta, timezone

import jwt
from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.audit import registrar_evento
from app.core.config import settings
from app.core.database import get_db
from app.core.mfa import (
    MfaBloqueado,
    cifrar_secreto,
    consumir_desafio,
    crear_desafio,
    descifrar_secreto,
    generar_secreto_totp,
    limpiar_mfa,
    reclamar_intento_de_desafio,
    sustituir_codigos_recuperacion,
    uri_aprovisionamiento,
    validar_segundo_factor,
    verificar_codigo_totp,
)
from app.core.rate_limit import limitador_mfa
from app.core.security import (
    MFA_CHALLENGE_TYP,
    MFA_STEP_UP_TYP,
    create_access_token,
    create_typed_token,
    decode_typed_token,
    verify_password,
)
from app.models.user import MfaRecoveryCode, User
from app.schemas.mfa import (
    MfaDisableRequest,
    MfaEnableRequest,
    MfaRecoveryCodes,
    MfaRegenerateRequest,
    MfaSetupRequest,
    MfaSetupResponse,
    MfaStatus,
    MfaStepUpRequest,
    MfaStepUpResponse,
    MfaVerifyRequest,
)
from app.schemas.user import Token

router = APIRouter()

# Límites en memoria (una sola réplica). El que protege el código de 6 dígitos
# (bloqueo por usuario y por desafío) NO está aquí: vive en la base de datos.
_LIMITE_INTENTOS_POR_IP = 20
_VENTANA_POR_IP_SEGUNDOS = 60
_LIMITE_COMPROBACIONES_CONTRASENA = 5
_VENTANA_CONTRASENA_SEGUNDOS = 900


def _ip(request: Request) -> str | None:
    return request.client.host if request.client else None


def limitar_por_ip(request: Request) -> None:
    if not limitador_mfa.permitir(
        f"mfa-ip:{_ip(request) or 'desconocida'}",
        limite=_LIMITE_INTENTOS_POR_IP,
        ventana_segundos=_VENTANA_POR_IP_SEGUNDOS,
    ):
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Demasiados intentos de verificación. Inténtalo de nuevo en un minuto.",
        )


def limitar_contrasena(usuario_id: uuid.UUID) -> None:
    """Acota las comprobaciones de la contraseña actual desde una sesión ya iniciada."""
    if not limitador_mfa.permitir(
        f"pwd-user:{usuario_id}",
        limite=_LIMITE_COMPROBACIONES_CONTRASENA,
        ventana_segundos=_VENTANA_CONTRASENA_SEGUNDOS,
    ):
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Demasiados intentos con la contraseña. Inténtalo de nuevo en unos minutos.",
        )


def _http_bloqueado(hasta: datetime | None) -> HTTPException:
    segundos = 60
    if hasta is not None:
        segundos = max(1, math.ceil((hasta - datetime.now(timezone.utc)).total_seconds()))
    return HTTPException(
        status_code=status.HTTP_429_TOO_MANY_REQUESTS,
        detail="Demasiados intentos fallidos. La verificación está bloqueada temporalmente.",
        headers={"Retry-After": str(segundos)},
    )


def auditar(
    db: Session,
    request: Request,
    usuario: User,
    accion: str,
    details: dict | None = None,
    *,
    actor_id: uuid.UUID | None = None,
) -> None:
    registrar_evento(
        db,
        organization_id=usuario.organization_id,
        user_id=actor_id if actor_id is not None else usuario.id,
        action=accion,
        entity_type="user",
        entity_id=usuario.id,
        ip_address=_ip(request),
        details=details,
    )


def exigir_segundo_factor(
    db: Session,
    request: Request,
    usuario: User,
    *,
    code: str | None = None,
    recovery_code: str | None = None,
    contexto: str,
    estado_fallo: int,
) -> str:
    """Valida el segundo factor con bloqueo persistente o responde con el error
    HTTP adecuado (429 si está bloqueado, ``estado_fallo`` si es incorrecto)."""
    try:
        metodo, bloqueo_aplicado = validar_segundo_factor(db, usuario, code=code, recovery_code=recovery_code)
    except MfaBloqueado as exc:
        raise _http_bloqueado(exc.hasta) from None

    if bloqueo_aplicado:
        auditar(db, request, usuario, "mfa_locked", {"context": contexto, "minutes": settings.MFA_LOCKOUT_MINUTES})
    if metodo is None:
        auditar(db, request, usuario, "mfa_verify_failed", {"context": contexto})
        db.commit()
        raise HTTPException(status_code=estado_fallo, detail="Código de verificación incorrecto.")
    return metodo


def _codigos_restantes(db: Session, usuario: User) -> int:
    return (
        db.query(MfaRecoveryCode)
        .filter(MfaRecoveryCode.user_id == usuario.id, MfaRecoveryCode.used_at.is_(None))
        .count()
    )


@router.post("/verify", response_model=Token)
def verify_mfa(payload: MfaVerifyRequest, request: Request, db: Session = Depends(get_db)) -> Token:
    """Segundo paso del login con MFA: canjea el desafío (de un solo uso) y un
    código (TOTP o de recuperación) por el token de acceso."""
    limitar_por_ip(request)

    sesion_invalida = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="La sesión de verificación no es válida o ha caducado. Vuelve a iniciar sesión.",
    )
    try:
        datos = decode_typed_token(payload.mfa_token, MFA_CHALLENGE_TYP)
        usuario_id = uuid.UUID(datos["sub"])
        jti = uuid.UUID(datos["jti"])
    except (jwt.InvalidTokenError, ValueError, KeyError):
        raise sesion_invalida from None

    usuario = db.get(User, usuario_id)
    if usuario is None or not usuario.is_active or not usuario.mfa_enabled:
        raise sesion_invalida
    if not reclamar_intento_de_desafio(db, jti, usuario.id, "login"):
        raise sesion_invalida
    db.commit()

    metodo = exigir_segundo_factor(
        db,
        request,
        usuario,
        code=payload.code,
        recovery_code=payload.recovery_code,
        contexto="login",
        estado_fallo=status.HTTP_401_UNAUTHORIZED,
    )
    if not consumir_desafio(db, jti, usuario.id, "login"):
        db.rollback()
        raise sesion_invalida

    if metodo == "recovery":
        auditar(db, request, usuario, "mfa_recovery_code_used", {"remaining": _codigos_restantes(db, usuario)})
    db.commit()
    db.refresh(usuario)
    return Token(access_token=create_access_token(subject=str(usuario.id), token_version=usuario.token_version))


@router.get("/status", response_model=MfaStatus)
def mfa_status(db: Session = Depends(get_db), usuario: User = Depends(get_current_user)) -> MfaStatus:
    return MfaStatus(enabled=usuario.mfa_enabled, recovery_codes_remaining=_codigos_restantes(db, usuario))


@router.post("/setup", response_model=MfaSetupResponse)
def mfa_setup(
    payload: MfaSetupRequest,
    db: Session = Depends(get_db),
    usuario: User = Depends(get_current_user),
) -> MfaSetupResponse:
    """Genera un secreto TOTP nuevo (pendiente de confirmar con `/enable`).
    Exige la contraseña actual: una sesión robada no basta para registrar un
    autenticador. Repetirlo antes de confirmar sustituye el secreto anterior."""
    if usuario.mfa_enabled:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="La verificación en dos pasos ya está activada. Desactívala antes de volver a configurarla.",
        )
    limitar_contrasena(usuario.id)
    if not verify_password(payload.password, usuario.hashed_password):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Contraseña incorrecta.")

    secreto = generar_secreto_totp()
    usuario.mfa_secret_encrypted = cifrar_secreto(secreto)
    usuario.mfa_last_used_step = None
    db.commit()
    return MfaSetupResponse(secret=secreto, otpauth_uri=uri_aprovisionamiento(secreto, usuario.email))


@router.post("/enable", response_model=MfaRecoveryCodes)
def mfa_enable(
    payload: MfaEnableRequest,
    request: Request,
    db: Session = Depends(get_db),
    usuario: User = Depends(get_current_user),
) -> MfaRecoveryCodes:
    """Confirma el alta con un primer código y devuelve los códigos de
    recuperación, que solo se muestran esta vez."""
    if usuario.mfa_enabled:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="La verificación en dos pasos ya está activada.")
    secreto = descifrar_secreto(usuario.mfa_secret_encrypted) if usuario.mfa_secret_encrypted else None
    if secreto is None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="No hay una configuración pendiente. Inicia la configuración de nuevo.",
        )

    limitar_por_ip(request)
    paso = verificar_codigo_totp(secreto, payload.code)
    if paso is None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Código de verificación incorrecto.")

    usuario.mfa_enabled = True
    usuario.mfa_enabled_at = datetime.now(timezone.utc)
    usuario.mfa_last_used_step = paso
    codigos = sustituir_codigos_recuperacion(db, usuario)
    auditar(db, request, usuario, "mfa_enabled")
    db.commit()
    return MfaRecoveryCodes(recovery_codes=codigos)


@router.post("/disable", response_model=Token)
def mfa_disable(
    payload: MfaDisableRequest,
    request: Request,
    db: Session = Depends(get_db),
    usuario: User = Depends(get_current_user),
) -> Token:
    """Desactiva el MFA (contraseña y segundo factor) y revoca TODAS las
    sesiones del usuario. Devuelve un token nuevo para la sesión actual."""
    if not usuario.mfa_enabled:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="La verificación en dos pasos no está activada.")

    limitar_por_ip(request)
    limitar_contrasena(usuario.id)
    if not verify_password(payload.password, usuario.hashed_password):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Contraseña incorrecta.")
    exigir_segundo_factor(
        db,
        request,
        usuario,
        code=payload.code,
        recovery_code=payload.recovery_code,
        contexto="disable",
        estado_fallo=status.HTTP_400_BAD_REQUEST,
    )

    limpiar_mfa(db, usuario)
    auditar(db, request, usuario, "mfa_disabled", {"sessions_revoked": True})
    db.commit()
    db.refresh(usuario)
    return Token(access_token=create_access_token(subject=str(usuario.id), token_version=usuario.token_version))


@router.post("/recovery-codes", response_model=MfaRecoveryCodes)
def mfa_regenerar_codigos(
    payload: MfaRegenerateRequest,
    request: Request,
    db: Session = Depends(get_db),
    usuario: User = Depends(get_current_user),
) -> MfaRecoveryCodes:
    """Sustituye todos los códigos de recuperación por un juego nuevo. Exige un
    código TOTP vigente (no vale un código de recuperación)."""
    if not usuario.mfa_enabled:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="La verificación en dos pasos no está activada.")

    limitar_por_ip(request)
    exigir_segundo_factor(
        db, request, usuario, code=payload.code, contexto="recovery-codes", estado_fallo=status.HTTP_400_BAD_REQUEST
    )
    codigos = sustituir_codigos_recuperacion(db, usuario)
    auditar(db, request, usuario, "mfa_recovery_codes_regenerated")
    db.commit()
    return MfaRecoveryCodes(recovery_codes=codigos)


@router.post("/step-up", response_model=MfaStepUpResponse)
def mfa_step_up(
    payload: MfaStepUpRequest,
    request: Request,
    db: Session = Depends(get_db),
    usuario: User = Depends(get_current_user),
) -> MfaStepUpResponse:
    """Reautenticación reciente con segundo factor para acciones sensibles (p. ej.
    restablecer el MFA de otro usuario). Devuelve un token de un solo uso."""
    if not usuario.mfa_enabled:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Activa la verificación en dos pasos de tu cuenta para realizar esta acción.",
        )
    limitar_por_ip(request)
    exigir_segundo_factor(
        db, request, usuario, code=payload.code, contexto="step_up", estado_fallo=status.HTTP_400_BAD_REQUEST
    )
    desafio = crear_desafio(db, usuario.id, "step_up", settings.STEP_UP_MINUTES)
    token = create_typed_token(
        str(usuario.id),
        MFA_STEP_UP_TYP,
        str(desafio.id),
        timedelta(minutes=settings.STEP_UP_MINUTES),
        token_version=usuario.token_version,
    )
    auditar(db, request, usuario, "mfa_step_up")
    db.commit()
    return MfaStepUpResponse(step_up_token=token, expires_in=settings.STEP_UP_MINUTES * 60)
