"""Depuración de los parámetros de una herramienta MCP antes de auditarlos.

Se decide por lista de lo permitido: solo se conservan identificadores,
números, booleanos, fechas de revisión y valores de enumerados. Cualquier otro
texto (búsquedas, títulos, descripciones, nombres de personas) se sustituye por
su longitud, porque puede contener datos personales o información sensible."""

import re
import uuid
from typing import Any

_NOMBRE_DE_PARAMETRO = re.compile(r"[a-z_]{1,40}")
_VALOR_DE_ENUMERADO = re.compile(r"[a-z_]{1,40}")
_FECHA = re.compile(r"\d{4}-\d{2}-\d{2}")
_PARAMETROS_ENUMERADOS = frozenset(
    {
        "level",
        "status",
        "treatment",
        "severity",
        "priority",
        "classification",
        "criticality",
        "due_diligence_status",
    }
)
_MAXIMO_DE_PARAMETROS = 30


def _es_uuid(valor: str) -> bool:
    try:
        return str(uuid.UUID(valor)) == valor.lower()
    except ValueError:
        return False


def _depurar(nombre: str, valor: Any) -> Any:
    if isinstance(valor, bool):
        return valor
    if isinstance(valor, int):
        return valor if abs(valor) < 1_000_000 else "[omitido]"
    if not isinstance(valor, str):
        return "[omitido]"
    if _es_uuid(valor):
        return valor
    if nombre in _PARAMETROS_ENUMERADOS and _VALOR_DE_ENUMERADO.fullmatch(valor):
        return valor
    if nombre == "review_date" and _FECHA.fullmatch(valor):
        return valor
    return f"[omitido: {len(valor)} caracteres]"


def depurar_parametros(parametros: dict[str, Any]) -> dict[str, Any]:
    """Devuelve una copia apta para el registro de auditoría. Los parámetros
    sin valor se descartan y los de nombre inesperado no se copian."""
    depurados: dict[str, Any] = {}
    for nombre, valor in list(parametros.items())[:_MAXIMO_DE_PARAMETROS]:
        if valor is None or not _NOMBRE_DE_PARAMETRO.fullmatch(nombre):
            continue
        depurados[nombre] = _depurar(nombre, valor)
    return depurados
