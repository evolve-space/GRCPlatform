from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class McpToolExecution(BaseModel):
    """Lo que el servidor MCP comunica tras ejecutar una herramienta. No incluye
    la respuesta de la herramienta, solo cómo terminó."""

    model_config = ConfigDict(
        extra="forbid",
        json_schema_extra={
            "example": {
                "tool": "list_risks",
                "parameters": {"level": "critico", "search": "fuga de datos", "page": 1},
                "outcome": "ok",
            }
        },
    )

    tool: str = Field(pattern=r"^[a-z0-9_]{1,64}$", description="Nombre de la herramienta MCP.")
    parameters: dict[str, Any] = Field(
        default_factory=dict,
        description="Argumentos recibidos. La API los depura antes de guardarlos.",
    )
    outcome: Literal["ok", "error", "denied"] = Field(description="Resultado de la ejecución.")
    status_code: int | None = Field(
        default=None, ge=100, le=599, description="Código HTTP del error devuelto por la API, si lo hubo."
    )
