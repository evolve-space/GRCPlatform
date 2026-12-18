"""Comandos de administración que se ejecutan en el servidor (no por la API).

Reset de emergencia del MFA, para el caso de que no quede ningún administrador
capaz de hacer el step-up (p. ej. el único administrador perdió su dispositivo y
sus códigos de recuperación). Exige acceso al servidor, queda auditado y revoca
las sesiones del usuario:

    docker compose exec backend python -m app.cli reset-mfa --email ana@example.com --reason "..."
"""

import argparse
import getpass
import sys

from sqlalchemy.orm import Session

from app.core.audit import registrar_evento
from app.core.database import SessionLocal
from app.core.mfa import limpiar_mfa
from app.models.user import User

LONGITUD_MINIMA_MOTIVO = 10


def reset_mfa(db: Session, email: str, motivo: str) -> None:
    motivo = motivo.strip()
    if len(motivo) < LONGITUD_MINIMA_MOTIVO:
        raise ValueError(f"El motivo debe tener al menos {LONGITUD_MINIMA_MOTIVO} caracteres.")
    usuario = db.query(User).filter(User.email == email).first()
    if usuario is None:
        raise ValueError("No existe ningún usuario con ese correo.")

    limpiar_mfa(db, usuario)
    registrar_evento(
        db,
        organization_id=usuario.organization_id,
        user_id=None,
        action="mfa_reset_by_cli",
        entity_type="user",
        entity_id=usuario.id,
        details={"reason": motivo, "operator": getpass.getuser(), "sessions_revoked": True},
    )
    db.commit()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="app.cli", description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="comando", required=True)
    reset = sub.add_parser("reset-mfa", help="Restablece el MFA de un usuario (emergencia)")
    reset.add_argument("--email", required=True)
    reset.add_argument("--reason", required=True, help="Motivo obligatorio, queda en la auditoría")
    args = parser.parse_args(argv)

    with SessionLocal() as db:
        try:
            reset_mfa(db, args.email, args.reason)
        except ValueError as exc:
            print(f"Error: {exc}", file=sys.stderr)
            return 1
    print("MFA restablecido. Las sesiones del usuario se han revocado y el evento queda auditado.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
