from fastapi import APIRouter, Depends, Header, Request, status
from sqlalchemy.orm import Session

from app.api.deps import autenticar_solo_integracion
from app.core.audit import registrar_evento
from app.core.database import get_db
from app.core.mcp_audit import depurar_parametros
from app.schemas.mcp import McpToolExecution

router = APIRouter()


@router.post(
    "/tool-executions",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Registrar la ejecución de una herramienta MCP",
    description=(
        "Lo usa el servidor MCP para anotar en el registro de auditoría cada llamada a una "
        "herramienta. Solo admite API key; el evento se atribuye siempre a esa credencial, a su "
        "usuario y a su organización, nunca a valores recibidos en el cuerpo."
    ),
    responses={401: {"description": "Credencial ausente, inválida, revocada o sin usuario activo."}},
)
def registrar_ejecucion_de_herramienta(
    payload: McpToolExecution,
    request: Request,
    x_api_key: str | None = Header(default=None, alias="X-API-Key"),
    db: Session = Depends(get_db),
) -> None:
    ip = request.client.host if request.client else None
    integracion, usuario = autenticar_solo_integracion(db, x_api_key, ip or "desconocida")
    registrar_evento(
        db,
        organization_id=integracion.organization_id,
        user_id=usuario.id,
        integration_token_id=integracion.id,
        action="mcp_tool_execution",
        entity_type="mcp",
        ip_address=ip,
        details={
            "tool": payload.tool,
            "parameters": depurar_parametros(payload.parameters),
            "outcome": payload.outcome,
            "status_code": payload.status_code,
        },
    )
    db.commit()
