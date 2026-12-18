import hashlib
import secrets
from datetime import datetime, timedelta, timezone

import bcrypt
import jwt

from app.core.config import settings

INTEGRATION_TOKEN_PREFIX = "grc_"


def generar_integration_token() -> str:
    """Genera un secreto de integración de alta entropía. Solo se muestra al
    cliente en el momento de la creación; nunca se recupera después."""
    return f"{INTEGRATION_TOKEN_PREFIX}{secrets.token_urlsafe(32)}"


def hash_integration_token(token: str) -> str:
    """Hash determinista (SHA-256) para poder buscar el token por igualdad
    indexada. No es un hash lento (bcrypt) a propósito: el secreto ya tiene
    entropía suficiente por ser generado por el servidor, no elegido por un
    humano (ver docstring de IntegrationToken)."""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


def verify_password(plain_password: str, hashed_password: str) -> bool:
    return bcrypt.checkpw(plain_password.encode("utf-8"), hashed_password.encode("utf-8"))


def create_access_token(
    subject: str, expires_delta: timedelta | None = None, token_version: int = 0
) -> str:
    """JWT de acceso. ``tv`` es la versión de sesión del usuario: si el usuario
    cambia (desactiva el MFA, cambia la contraseña, lo restablece un admin), la
    versión sube y los tokens anteriores dejan de valer."""
    expire = datetime.now(timezone.utc) + (
        expires_delta or timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)
    )
    payload = {"sub": subject, "exp": expire, "tv": token_version}
    return jwt.encode(payload, settings.SECRET_KEY, algorithm=settings.JWT_ALGORITHM)


def decode_access_token(token: str) -> dict:
    return jwt.decode(token, settings.SECRET_KEY, algorithms=[settings.JWT_ALGORITHM])


MFA_CHALLENGE_TYP = "mfa_challenge"
MFA_STEP_UP_TYP = "mfa_step_up"


def create_typed_token(subject: str, typ: str, jti: str, expires_delta: timedelta, token_version: int = 0) -> str:
    """Token intermedio (desafío de login o step-up). Lleva ``typ`` (que
    ``get_current_user`` rechaza, así que nunca vale como token de acceso) y un
    ``jti`` que debe existir en la tabla ``mfa_challenges`` y consumirse una vez."""
    payload = {
        "sub": subject,
        "exp": datetime.now(timezone.utc) + expires_delta,
        "typ": typ,
        "jti": jti,
        "tv": token_version,
    }
    return jwt.encode(payload, settings.SECRET_KEY, algorithm=settings.JWT_ALGORITHM)


def decode_typed_token(token: str, typ: str) -> dict:
    payload = jwt.decode(token, settings.SECRET_KEY, algorithms=[settings.JWT_ALGORITHM])
    if payload.get("typ") != typ or not payload.get("jti"):
        raise jwt.InvalidTokenError("Tipo de token incorrecto.")
    return payload
