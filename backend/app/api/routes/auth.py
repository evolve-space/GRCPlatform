from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.api.routes.mfa import auditar, exigir_segundo_factor, limitar_contrasena, limitar_por_ip
from app.core.config import settings
from app.core.database import get_db
from app.core.mfa import crear_desafio, revocar_sesiones
from app.core.rate_limit import limitador_login
from app.core.security import (
    MFA_CHALLENGE_TYP,
    create_access_token,
    create_typed_token,
    hash_password,
    verify_password,
)
from app.models.user import User
from app.schemas.mfa import ChangePasswordRequest, MfaChallenge
from app.schemas.user import Token, UserRead

router = APIRouter()

# Protección contra fuerza bruta: 10 intentos por IP y por minuto. Es
# deliberadamente generoso (no una autenticación de dos factores) para no
# bloquear a un usuario legítimo que se equivoca un par de veces, pero basta
# para hacer inviable un ataque de fuerza bruta automatizado contra el login.
_LIMITE_INTENTOS_LOGIN = 10
_VENTANA_INTENTOS_LOGIN_SEGUNDOS = 60


def _limitar_intentos_de_login(request: Request) -> None:
    ip = request.client.host if request.client else "desconocida"
    if not limitador_login.permitir(
        f"login:{ip}", limite=_LIMITE_INTENTOS_LOGIN, ventana_segundos=_VENTANA_INTENTOS_LOGIN_SEGUNDOS
    ):
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Demasiados intentos de inicio de sesión. Inténtalo de nuevo en un minuto.",
        )


@router.post("/login", response_model=Token | MfaChallenge)
def login(
    form_data: OAuth2PasswordRequestForm = Depends(),
    db: Session = Depends(get_db),
    _limite: None = Depends(_limitar_intentos_de_login),
) -> Token | MfaChallenge:
    """Inicia sesión con email (como 'username') y contraseña.

    Sin MFA devuelve el token JWT de acceso. Con MFA activado devuelve un
    desafío (`mfa_required` + `mfa_token`): el token de acceso solo se emite
    tras verificar el segundo factor en `POST /auth/mfa/verify`.
    """
    user = db.query(User).filter(User.email == form_data.username).first()

    if user is None or not verify_password(form_data.password, user.hashed_password):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Correo electrónico o contraseña incorrectos.",
        )

    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="El usuario está desactivado.",
        )

    if user.mfa_enabled:
        desafio = crear_desafio(db, user.id, "login", settings.MFA_CHALLENGE_MINUTES)
        token = create_typed_token(
            str(user.id),
            MFA_CHALLENGE_TYP,
            str(desafio.id),
            timedelta(minutes=settings.MFA_CHALLENGE_MINUTES),
            token_version=user.token_version,
        )
        db.commit()
        return MfaChallenge(mfa_token=token)

    access_token = create_access_token(subject=str(user.id), token_version=user.token_version)
    return Token(access_token=access_token)


@router.get("/me", response_model=UserRead)
def read_current_user(current_user: User = Depends(get_current_user)) -> User:
    return current_user


@router.post("/change-password", response_model=Token)
def change_password(
    payload: ChangePasswordRequest,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> Token:
    """Cambia la contraseña y revoca TODAS las sesiones del usuario (también la
    actual: se devuelve un token nuevo). Si tiene MFA activado, exige además un
    segundo factor válido."""
    limitar_por_ip(request)
    limitar_contrasena(current_user.id)
    if not verify_password(payload.current_password, current_user.hashed_password):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="La contraseña actual es incorrecta.")
    if payload.new_password == payload.current_password:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="La contraseña nueva debe ser distinta de la actual."
        )
    if current_user.mfa_enabled:
        exigir_segundo_factor(
            db,
            request,
            current_user,
            code=payload.code,
            recovery_code=payload.recovery_code,
            contexto="change_password",
            estado_fallo=status.HTTP_400_BAD_REQUEST,
        )

    current_user.hashed_password = hash_password(payload.new_password)
    current_user.password_changed_at = datetime.now(timezone.utc)
    db.flush()
    revocar_sesiones(db, current_user)
    auditar(db, request, current_user, "password_changed", {"sessions_revoked": True})
    db.commit()
    db.refresh(current_user)
    return Token(access_token=create_access_token(subject=str(current_user.id), token_version=current_user.token_version))
