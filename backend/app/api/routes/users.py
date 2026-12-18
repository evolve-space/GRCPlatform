import uuid

import jwt
from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy.orm import Session

from app.api.deps import require_roles
from app.core.audit import registrar_evento
from app.core.database import get_db
from app.core.mfa import consumir_desafio, limpiar_mfa
from app.core.security import MFA_STEP_UP_TYP, decode_typed_token, hash_password
from app.models.user import User, UserRole
from app.schemas.mfa import MfaAdminResetRequest
from app.schemas.user import UserCreate, UserRead

router = APIRouter()


@router.post("", response_model=UserRead, status_code=status.HTTP_201_CREATED)
def create_user(
    payload: UserCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(UserRole.ADMIN)),
) -> User:
    """Crea un usuario dentro de la organización del administrador autenticado.

    La organización nunca se toma del cuerpo de la petición: siempre es la del
    usuario que realiza la llamada, para garantizar el aislamiento entre organizaciones.
    """
    ya_existe = db.query(User).filter(User.email == payload.email).first()
    if ya_existe is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Ya existe un usuario con ese correo electrónico.",
        )

    nuevo_usuario = User(
        organization_id=current_user.organization_id,
        email=payload.email,
        hashed_password=hash_password(payload.password),
        full_name=payload.full_name,
        role=payload.role,
    )
    db.add(nuevo_usuario)
    db.commit()
    db.refresh(nuevo_usuario)
    return nuevo_usuario


@router.get("", response_model=list[UserRead])
def list_users(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(UserRole.ADMIN)),
) -> list[User]:
    """Lista los usuarios de la organización del administrador autenticado."""
    return (
        db.query(User)
        .filter(User.organization_id == current_user.organization_id)
        .order_by(User.created_at)
        .all()
    )


@router.post("/{user_id}/mfa/reset", status_code=status.HTTP_204_NO_CONTENT)
def reset_user_mfa(
    user_id: uuid.UUID,
    payload: MfaAdminResetRequest,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(UserRole.ADMIN)),
) -> Response:
    """Restablece el MFA de otro usuario de la propia organización.

    Exige un token de step-up (segundo factor del propio administrador, de un
    solo uso y vigente pocos minutos) y un motivo. Revoca las sesiones del
    usuario afectado y queda en el registro de auditoría. Un administrador no
    puede usar esta vía sobre sí mismo (para eso está «Desactivar»).
    """
    usuario = (
        db.query(User)
        .filter(User.id == user_id, User.organization_id == current_user.organization_id)
        .first()
    )
    if usuario is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Usuario no encontrado.")
    if usuario.id == current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="No puedes restablecer tu propio MFA por esta vía. Usa «Desactivar» en Seguridad de la cuenta.",
        )

    sin_step_up = HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail="Se necesita una verificación reciente con tu segundo factor (step-up) para esta acción.",
    )
    if not payload.step_up_token:
        raise sin_step_up
    try:
        datos = decode_typed_token(payload.step_up_token, MFA_STEP_UP_TYP)
        valido = (
            uuid.UUID(datos["sub"]) == current_user.id
            and datos.get("tv", 0) == current_user.token_version
            and consumir_desafio(db, uuid.UUID(datos["jti"]), current_user.id, "step_up")
        )
    except (jwt.InvalidTokenError, ValueError, KeyError):
        raise sin_step_up from None
    if not valido:
        raise sin_step_up

    limpiar_mfa(db, usuario)
    registrar_evento(
        db,
        organization_id=current_user.organization_id,
        user_id=current_user.id,
        action="mfa_reset_by_admin",
        entity_type="user",
        entity_id=usuario.id,
        ip_address=request.client.host if request.client else None,
        details={"target_user_id": str(usuario.id), "reason": payload.reason, "step_up": True, "sessions_revoked": True},
    )
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/{user_id}", response_model=UserRead)
def get_user(
    user_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(UserRole.ADMIN)),
) -> User:
    """Obtiene un usuario por id, siempre restringido a la propia organización.

    Si el usuario existe pero pertenece a otra organización, se responde 404
    (no 403) para no revelar la existencia de datos de otras organizaciones.
    """
    usuario = (
        db.query(User)
        .filter(User.id == user_id, User.organization_id == current_user.organization_id)
        .first()
    )
    if usuario is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Usuario no encontrado.")
    return usuario
