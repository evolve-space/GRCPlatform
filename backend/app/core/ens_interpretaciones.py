"""Criterios PROPIOS de GRCPlatform sobre el ENS (``source="interpretacion"``).

Lo oficial (medidas, refuerzos, columnas BAJO/MEDIO/ALTO, convenciones «aplica»,
«n.a.», «+ R», «[Rn o Rm]» y la categoría del Anexo I) vive en el catálogo
generado desde el BOE (``app/data/ens_rd311_2022.json``, ``source="boe"``).

Aquí vive lo que el texto del Real Decreto 311/2022 no dice de forma explícita y
la herramienta ha tenido que decidir. Cada criterio lleva su justificación y queda
marcado como pendiente de contrastar con las guías CCN-STIC. Si un criterio se
valida o se corrige, se cambia solo en este módulo. Ver ``docs/ens/catalogo.md``.
"""

from dataclasses import asdict, dataclass

from app.models.control import ControlStatus
from app.models.ens import EnsLevel

_ORDEN_NIVEL = {EnsLevel.LOW: 1, EnsLevel.MEDIUM: 2, EnsLevel.HIGH: 3}


@dataclass(frozen=True)
class Interpretacion:
    id: str
    title: str
    rule: str
    justification: str
    source: str = "interpretacion"
    pendiente_validar_ccn_stic: bool = True


NIVEL_MAS_ALTO = Interpretacion(
    id="INT-01",
    title="Medida que afecta a varias dimensiones con niveles distintos",
    rule="Se toma la columna del nivel más alto entre las dimensiones de la medida que están valoradas en el sistema.",
    justification=(
        "El Anexo II (apartados 1 y 2) pide seleccionar las medidas «de acuerdo con las dimensiones y sus niveles "
        "de seguridad», pero no dice qué columna usar cuando la medida afecta a varias dimensiones con niveles "
        "distintos. Elegir el más alto es la opción prudente."
    ),
)

DIMENSION_NO_RELEVANTE = Interpretacion(
    id="INT-02",
    title="Medida cuyas dimensiones no están valoradas en el sistema",
    rule="Si ninguna de las dimensiones de la medida tiene nivel en el sistema, la medida no se aplica.",
    justification=(
        "El Anexo I (apartado 3) dice que una dimensión no afectada no se adscribe a ningún nivel. De ahí se "
        "deduce que una medida exigida solo por esas dimensiones no tiene columna aplicable."
    ),
)

ESTADO_DE_IMPLEMENTACION = Interpretacion(
    id="INT-03",
    title="Estado de implementación de una medida",
    rule=(
        "Implementada: todos los controles vinculados lo están. Parcial: alguno lo está total o parcialmente. "
        "No implementada: ninguno. Los controles marcados «no aplica» se ignoran. No se evalúan los refuerzos."
    ),
    justification=(
        "El Real Decreto no define cómo medir el estado de implementación. Es un criterio de seguimiento de la "
        "herramienta y no acredita nada."
    ),
)

EXCLUSION_JUSTIFICADA = Interpretacion(
    id="INT-04",
    title="Exclusión justificada de una medida aplicable",
    rule="Un administrador o responsable GRC puede excluir una medida aplicable escribiendo una justificación.",
    justification=(
        "No es el mecanismo de medidas compensatorias del artículo 28.3, que permite reemplazar una medida por "
        "otra que proteja igual o mejor, indicando la correspondencia en la Declaración de Aplicabilidad y con "
        "aprobación formal del responsable de la seguridad. La herramienta todavía no modela eso."
    ),
)

INTERPRETACIONES: dict[str, Interpretacion] = {
    i.id: i for i in (NIVEL_MAS_ALTO, DIMENSION_NO_RELEVANTE, ESTADO_DE_IMPLEMENTACION, EXCLUSION_JUSTIFICADA)
}


def describir(ids: set[str]) -> list[dict]:
    return [asdict(INTERPRETACIONES[i]) for i in sorted(ids)]


def columna_por_dimension(
    dimensiones_de_la_medida: list[str], niveles: dict[str, EnsLevel | None]
) -> tuple[str | None, list[str], list[str]]:
    """Columna (``low``/``medium``/``high``) de una medida exigida por dimensiones.

    Devuelve la columna (``None`` si ninguna dimensión es relevante), las
    dimensiones relevantes y los identificadores de los criterios propios que han
    decidido el resultado (INT-01 solo si los niveles relevantes difieren)."""
    relevantes = [d for d in dimensiones_de_la_medida if niveles.get(d) is not None]
    valores = [n for n in (niveles.get(d) for d in relevantes) if n is not None]
    if not valores:
        return None, [], [DIMENSION_NO_RELEVANTE.id]
    criterios = [NIVEL_MAS_ALTO.id] if len(set(valores)) > 1 else []
    return max(valores, key=_ORDEN_NIVEL.__getitem__).value, relevantes, criterios


def estado_de_cobertura(estados: list[ControlStatus]) -> tuple[int, str]:
    """(controles que cuentan, estado) de una medida según sus controles (INT-03)."""
    vinculados = [e for e in estados if e != ControlStatus.NOT_APPLICABLE]
    if not vinculados:
        return 0, "without_control"
    if all(e == ControlStatus.IMPLEMENTED for e in vinculados):
        return len(vinculados), "implemented"
    if any(e in (ControlStatus.IMPLEMENTED, ControlStatus.PARTIALLY_IMPLEMENTED) for e in vinculados):
        return len(vinculados), "partially_implemented"
    return len(vinculados), "not_implemented"
