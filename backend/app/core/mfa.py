"""Autenticación multifactor (TOTP, RFC 6238) y utilidades asociadas.

El algoritmo se implementa con la biblioteca estándar (HMAC-SHA1, 6 dígitos,
paso de 30 s: el perfil que usan Google Authenticator, Microsoft
Authenticator, FreeOTP, etc.) y se verifica contra los vectores de prueba
oficiales de los RFC 4226 y 6238 en ``tests/test_mfa_core.py``.

El secreto TOTP no puede guardarse como un hash (hay que recalcular el
código en cada login), así que se cifra en reposo con Fernet. La clave se
deriva de ``SECRET_KEY`` con HKDF: un volcado de la base de datos por sí solo
no revela los secretos TOTP. Consecuencia operativa: rotar ``SECRET_KEY``
invalida los secretos TOTP existentes; los usuarios afectados entran con un
código de recuperación o un administrador restablece su MFA.
"""

import base64
import hashlib
import hmac
import secrets
import struct
import time
import uuid
from datetime import datetime, timedelta, timezone
from urllib.parse import quote

import bcrypt
from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from sqlalchemy import case, or_, update
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.user import MfaChallenge, MfaRecoveryCode, User

TOTP_DIGITOS = 6
TOTP_PASO_SEGUNDOS = 30
TOTP_VENTANA_PASOS = 1
EMISOR_TOTP = "GRCPlatform"

NUM_CODIGOS_RECUPERACION = 10
_ALFABETO_RECUPERACION = "ABCDEFGHJKMNPQRSTVWXYZ23456789"
_LONGITUD_ID_RECUPERACION = 4
_LONGITUD_SECRETO_RECUPERACION = 18  # 18 * log2(30) = 88 bits


def generar_secreto_totp() -> str:
    """Secreto de 160 bits (recomendación del RFC 4226) en Base32 sin relleno."""
    return base64.b32encode(secrets.token_bytes(20)).decode("ascii").rstrip("=")


def _clave_desde_base32(secreto: str) -> bytes:
    relleno = "=" * (-len(secreto) % 8)
    return base64.b32decode(secreto + relleno, casefold=True)


def hotp(clave: bytes, contador: int, digitos: int = TOTP_DIGITOS) -> str:
    """HOTP (RFC 4226) con HMAC-SHA1 y truncamiento dinámico."""
    mac = hmac.new(clave, struct.pack(">Q", contador), hashlib.sha1).digest()
    desplazamiento = mac[-1] & 0x0F
    numero = struct.unpack(">I", mac[desplazamiento : desplazamiento + 4])[0] & 0x7FFFFFFF
    return str(numero % (10**digitos)).zfill(digitos)


def paso_actual(ahora: float | None = None) -> int:
    return int((time.time() if ahora is None else ahora) // TOTP_PASO_SEGUNDOS)


def codigo_totp(secreto: str, paso: int, digitos: int = TOTP_DIGITOS) -> str:
    return hotp(_clave_desde_base32(secreto), paso, digitos)


def verificar_codigo_totp(
    secreto: str,
    codigo: str,
    *,
    ahora: float | None = None,
    ultimo_paso_usado: int | None = None,
) -> int | None:
    """Devuelve el paso TOTP que coincide con el código, o ``None``.

    Acepta el paso actual y ±``TOTP_VENTANA_PASOS`` para tolerar desfases de
    reloj. Rechaza cualquier paso menor o igual que ``ultimo_paso_usado``:
    un código ya consumido no puede reutilizarse (protección frente a
    repetición si alguien lo observa). Comparación en tiempo constante.
    """
    codigo = codigo.strip().replace(" ", "")
    if len(codigo) != TOTP_DIGITOS or not codigo.isascii() or not codigo.isdigit():
        return None

    clave = _clave_desde_base32(secreto)
    actual = paso_actual(ahora)
    coincidencia: int | None = None
    for paso in range(actual - TOTP_VENTANA_PASOS, actual + TOTP_VENTANA_PASOS + 1):
        if ultimo_paso_usado is not None and paso <= ultimo_paso_usado:
            continue
        if hmac.compare_digest(hotp(clave, paso), codigo):
            coincidencia = paso
    return coincidencia


def uri_aprovisionamiento(secreto: str, cuenta: str, emisor: str = EMISOR_TOTP) -> str:
    """URI ``otpauth://`` que las aplicaciones autenticadoras leen del código QR."""
    etiqueta = quote(f"{emisor}:{cuenta}", safe="")
    return (
        f"otpauth://totp/{etiqueta}?secret={secreto}&issuer={quote(emisor, safe='')}"
        f"&algorithm=SHA1&digits={TOTP_DIGITOS}&period={TOTP_PASO_SEGUNDOS}"
    )


def _fernet() -> Fernet:
    clave = HKDF(
        algorithm=hashes.SHA256(),
        length=32,
        salt=None,
        info=b"grcplatform-mfa-secret-v1",
    ).derive(settings.SECRET_KEY.encode("utf-8"))
    return Fernet(base64.urlsafe_b64encode(clave))


def cifrar_secreto(secreto: str) -> str:
    return _fernet().encrypt(secreto.encode("ascii")).decode("ascii")


def descifrar_secreto(secreto_cifrado: str) -> str | None:
    """``None`` si el valor no se puede descifrar (p. ej. ``SECRET_KEY`` rotada)."""
    try:
        return _fernet().decrypt(secreto_cifrado.encode("ascii")).decode("ascii")
    except InvalidToken:
        return None


# ---------------------------------------------------------------- códigos de recuperación


def _aleatorio(longitud: int) -> str:
    return "".join(secrets.choice(_ALFABETO_RECUPERACION) for _ in range(longitud))


def formatear_codigo_recuperacion(code_id: str, secreto: str) -> str:
    """``AAAA-BBBBBB-CCCCCC-DDDDDD``: 4 caracteres públicos y 18 secretos."""
    return f"{code_id}-{secreto[:6]}-{secreto[6:12]}-{secreto[12:]}"


def normalizar_codigo_recuperacion(codigo: str) -> str:
    return codigo.strip().upper().replace("-", "").replace(" ", "")


def partir_codigo_recuperacion(codigo: str) -> tuple[str, str] | None:
    """Separa un código introducido por el usuario en (identificador, secreto),
    o ``None`` si no tiene la forma esperada."""
    limpio = normalizar_codigo_recuperacion(codigo)
    if len(limpio) != _LONGITUD_ID_RECUPERACION + _LONGITUD_SECRETO_RECUPERACION:
        return None
    if any(c not in _ALFABETO_RECUPERACION for c in limpio):
        return None
    return limpio[:_LONGITUD_ID_RECUPERACION], limpio[_LONGITUD_ID_RECUPERACION:]


def hash_secreto_recuperacion(secreto: str) -> str:
    """bcrypt, el mismo algoritmo que las contraseñas del proyecto. Con 88 bits
    de entropía un hash lento no es imprescindible, pero encarece cualquier
    intento sobre un volcado de la base de datos."""
    sal = bcrypt.gensalt(rounds=settings.RECOVERY_CODE_BCRYPT_ROUNDS)
    return bcrypt.hashpw(secreto.encode("ascii"), sal).decode("ascii")


# Hash de relleno: si el identificador no existe se comprueba igualmente contra
# un hash para que la respuesta tarde lo mismo.
_HASH_RELLENO = hash_secreto_recuperacion(_aleatorio(_LONGITUD_SECRETO_RECUPERACION))


def verificar_secreto_recuperacion(secreto: str, hash_guardado: str) -> bool:
    return bcrypt.checkpw(secreto.encode("ascii"), hash_guardado.encode("ascii"))


def sustituir_codigos_recuperacion(db: Session, usuario: User) -> list[str]:
    """Invalida todos los códigos anteriores y genera un juego nuevo (se
    devuelven en claro una única vez; en la base de datos solo queda el hash)."""
    db.query(MfaRecoveryCode).filter(MfaRecoveryCode.user_id == usuario.id).delete()
    codigos: list[str] = []
    usados: set[str] = set()
    while len(codigos) < NUM_CODIGOS_RECUPERACION:
        code_id = _aleatorio(_LONGITUD_ID_RECUPERACION)
        if code_id in usados:
            continue
        usados.add(code_id)
        secreto = _aleatorio(_LONGITUD_SECRETO_RECUPERACION)
        db.add(MfaRecoveryCode(user_id=usuario.id, code_id=code_id, code_hash=hash_secreto_recuperacion(secreto)))
        codigos.append(formatear_codigo_recuperacion(code_id, secreto))
    return codigos


def consumir_codigo_recuperacion(db: Session, usuario_id: uuid.UUID, codigo: str) -> bool:
    """Valida y consume un código de recuperación de forma atómica: el
    ``UPDATE ... WHERE used_at IS NULL`` solo afecta a una fila aunque dos
    peticiones lo presenten a la vez."""
    partes = partir_codigo_recuperacion(codigo)
    if partes is None:
        verificar_secreto_recuperacion(_aleatorio(_LONGITUD_SECRETO_RECUPERACION), _HASH_RELLENO)
        return False
    code_id, secreto = partes
    fila = (
        db.query(MfaRecoveryCode)
        .filter(
            MfaRecoveryCode.user_id == usuario_id,
            MfaRecoveryCode.code_id == code_id,
            MfaRecoveryCode.used_at.is_(None),
        )
        .first()
    )
    correcto = verificar_secreto_recuperacion(secreto, fila.code_hash if fila else _HASH_RELLENO)
    if fila is None or not correcto:
        return False
    resultado = db.execute(
        update(MfaRecoveryCode)
        .where(MfaRecoveryCode.id == fila.id, MfaRecoveryCode.used_at.is_(None))
        .values(used_at=_ahora())
        .execution_options(synchronize_session=False)
    )
    return resultado.rowcount == 1


# ---------------------------------------------------------------- operaciones atómicas en BD


def _ahora() -> datetime:
    return datetime.now(timezone.utc)


class MfaBloqueado(Exception):
    """El usuario está bloqueado temporalmente por demasiados fallos."""

    def __init__(self, hasta: datetime | None):
        super().__init__("Verificación bloqueada temporalmente.")
        self.hasta = hasta


def consumir_paso_totp(db: Session, usuario_id: uuid.UUID, paso: int) -> bool:
    """Marca ``paso`` como usado solo si es posterior al último usado. Al ser
    un único UPDATE condicional, dos peticiones con el mismo código no pueden
    aceptarse a la vez: la segunda ve ``rowcount == 0``."""
    resultado = db.execute(
        update(User)
        .where(User.id == usuario_id, or_(User.mfa_last_used_step.is_(None), User.mfa_last_used_step < paso))
        .values(mfa_last_used_step=paso)
        .execution_options(synchronize_session=False)
    )
    return resultado.rowcount == 1


def reservar_intento(db: Session, usuario_id: uuid.UUID) -> tuple[bool, bool]:
    """Cuenta un intento de segundo factor ANTES de comprobarlo.

    Devuelve ``(permitido, bloqueo_aplicado)``. Si el usuario ya está bloqueado,
    no se permite. Si este intento alcanza el máximo de fallos seguidos, se
    fija el bloqueo para los siguientes. Contar antes de comprobar impide que
    una ráfaga de peticiones paralelas adivine más códigos que el límite.
    El éxito (``registrar_exito``) vuelve a poner el contador a cero.
    """
    ahora = _ahora()
    alcanza_maximo = User.mfa_failed_attempts + 1 >= settings.MFA_LOCKOUT_MAX_FAILURES
    resultado = db.execute(
        update(User)
        .where(User.id == usuario_id, or_(User.mfa_locked_until.is_(None), User.mfa_locked_until <= ahora))
        .values(
            mfa_locked_until=case(
                (alcanza_maximo, ahora + timedelta(minutes=settings.MFA_LOCKOUT_MINUTES)), else_=None
            ),
            mfa_failed_attempts=case((alcanza_maximo, 0), else_=User.mfa_failed_attempts + 1),
        )
        .returning(User.mfa_locked_until)
        .execution_options(synchronize_session=False)
    )
    fila = resultado.first()
    if fila is None:
        return False, False
    return True, fila[0] is not None


def registrar_exito(db: Session, usuario_id: uuid.UUID) -> None:
    db.execute(
        update(User)
        .where(User.id == usuario_id)
        .values(mfa_failed_attempts=0, mfa_locked_until=None)
        .execution_options(synchronize_session=False)
    )


def validar_segundo_factor(
    db: Session, usuario: User, *, code: str | None = None, recovery_code: str | None = None
) -> tuple[str | None, bool]:
    """Comprueba un código TOTP o de recuperación con bloqueo persistente.

    Devuelve ``(método, bloqueo_aplicado)``: ``"totp"``, ``"recovery"`` o
    ``None`` si no es válido. Lanza ``MfaBloqueado`` si el usuario ya estaba
    bloqueado. El intento se confirma (commit) antes de verificar, para que el
    contador y el bloqueo no dependan de lo que ocurra después.
    """
    permitido, bloqueo_aplicado = reservar_intento(db, usuario.id)
    db.commit()
    if not permitido:
        db.refresh(usuario)
        raise MfaBloqueado(usuario.mfa_locked_until)

    metodo: str | None = None
    if code:
        secreto = descifrar_secreto(usuario.mfa_secret_encrypted) if usuario.mfa_secret_encrypted else None
        if secreto is not None:
            db.refresh(usuario)
            paso = verificar_codigo_totp(secreto, code, ultimo_paso_usado=usuario.mfa_last_used_step)
            if paso is not None and consumir_paso_totp(db, usuario.id, paso):
                metodo = "totp"
    elif recovery_code and consumir_codigo_recuperacion(db, usuario.id, recovery_code):
        metodo = "recovery"

    if metodo is not None:
        registrar_exito(db, usuario.id)
    return metodo, bloqueo_aplicado


def crear_desafio(db: Session, usuario_id: uuid.UUID, proposito: str, minutos: int) -> MfaChallenge:
    ahora = _ahora()
    db.query(MfaChallenge).filter(MfaChallenge.expires_at < ahora - timedelta(hours=1)).delete()
    desafio = MfaChallenge(user_id=usuario_id, purpose=proposito, expires_at=ahora + timedelta(minutes=minutos))
    db.add(desafio)
    db.flush()
    return desafio


def reclamar_intento_de_desafio(db: Session, jti: uuid.UUID, usuario_id: uuid.UUID, proposito: str) -> bool:
    """Cuenta un intento sobre el desafío si sigue vigente y no ha agotado los suyos."""
    resultado = db.execute(
        update(MfaChallenge)
        .where(
            MfaChallenge.id == jti,
            MfaChallenge.user_id == usuario_id,
            MfaChallenge.purpose == proposito,
            MfaChallenge.consumed_at.is_(None),
            MfaChallenge.expires_at > _ahora(),
            MfaChallenge.attempts < settings.MFA_CHALLENGE_MAX_ATTEMPTS,
        )
        .values(attempts=MfaChallenge.attempts + 1)
        .execution_options(synchronize_session=False)
    )
    return resultado.rowcount == 1


def consumir_desafio(db: Session, jti: uuid.UUID, usuario_id: uuid.UUID, proposito: str) -> bool:
    """Consume el desafío (un solo uso). ``False`` si ya estaba consumido o caducado."""
    resultado = db.execute(
        update(MfaChallenge)
        .where(
            MfaChallenge.id == jti,
            MfaChallenge.user_id == usuario_id,
            MfaChallenge.purpose == proposito,
            MfaChallenge.consumed_at.is_(None),
            MfaChallenge.expires_at > _ahora(),
        )
        .values(consumed_at=_ahora())
        .execution_options(synchronize_session=False)
    )
    return resultado.rowcount == 1


def revocar_sesiones(db: Session, usuario: User) -> None:
    """Sube la versión de sesión: todos los JWT emitidos antes dejan de valer."""
    db.execute(
        update(User)
        .where(User.id == usuario.id)
        .values(token_version=User.token_version + 1)
        .execution_options(synchronize_session=False)
    )
    db.refresh(usuario)


def limpiar_mfa(db: Session, usuario: User) -> None:
    """Deja al usuario sin MFA (secreto, estado, códigos de recuperación y
    bloqueo) y revoca todas sus sesiones."""
    usuario.mfa_enabled = False
    usuario.mfa_secret_encrypted = None
    usuario.mfa_enabled_at = None
    usuario.mfa_last_used_step = None
    usuario.mfa_failed_attempts = 0
    usuario.mfa_locked_until = None
    db.query(MfaRecoveryCode).filter(MfaRecoveryCode.user_id == usuario.id).delete()
    db.flush()
    revocar_sesiones(db, usuario)
