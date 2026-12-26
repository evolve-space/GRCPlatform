"""Esquema Nacional de Seguridad (Real Decreto 311/2022): catálogo de medidas,
categorización de sistemas y aplicabilidad.

El catálogo (`app/data/ens_rd311_2022.json`) se genera a partir del texto
oficial del BOE con `scripts/generar_catalogo_ens.py` (datos oficiales,
``source="boe"``). Aquí solo se aplica la lógica del Anexo I (categoría de
seguridad) y del Anexo II (qué medidas y refuerzos corresponden a cada nivel o
categoría).

* Medidas por **categoría** (criterio "Categoría"): se toma la columna
  BÁSICA, MEDIA o ALTA según la categoría del sistema.
* Medidas por **dimensión** (criterio "C", "I T A", ...): la elección de
  columna usa criterios propios, que viven aparte en
  `app/core/ens_interpretaciones.py` (``source="interpretacion"``).

Es un criterio de selección, no una auditoría: las guías CCN-STIC (804, 808)
precisan los casos particulares y pueden fijar perfiles de cumplimiento
específicos.
"""

import json
from functools import lru_cache
from pathlib import Path
from typing import Any

from app.core.ens_interpretaciones import columna_por_dimension
from app.models.ens import DIMENSIONES_ENS, EnsCategory, EnsLevel

RUTA_CATALOGO = Path(__file__).resolve().parent.parent / "data" / "ens_rd311_2022.json"

_ORDEN_NIVEL = {EnsLevel.LOW: 1, EnsLevel.MEDIUM: 2, EnsLevel.HIGH: 3}
_CATEGORIA_A_COLUMNA = {
    EnsCategory.BASIC: "low",
    EnsCategory.MEDIUM: "medium",
    EnsCategory.HIGH: "high",
}
_NIVEL_A_CATEGORIA = {
    EnsLevel.LOW: EnsCategory.BASIC,
    EnsLevel.MEDIUM: EnsCategory.MEDIUM,
    EnsLevel.HIGH: EnsCategory.HIGH,
}


@lru_cache(maxsize=1)
def cargar_catalogo() -> dict[str, Any]:
    with RUTA_CATALOGO.open(encoding="utf-8") as archivo:
        return json.load(archivo)


def version_del_catalogo() -> dict[str, str]:
    """Versión del catálogo y huella del XML del BOE del que se generó."""
    catalogo = cargar_catalogo()
    fuente = catalogo["source"]
    return {
        "version": catalogo["catalog_version"],
        "source": fuente["type"],
        "boe_id": fuente["id"],
        "boe_updated": fuente["boe_updated"],
        "xml_sha256": fuente["xml_sha256"],
    }


@lru_cache(maxsize=1)
def medidas_por_codigo() -> dict[str, dict[str, Any]]:
    return {m["code"]: m for m in cargar_catalogo()["measures"]}


@lru_cache(maxsize=1)
def nombres_de_grupo() -> dict[str, str]:
    return {g["code"]: g["name"] for g in cargar_catalogo()["groups"]}


def categoria_de_seguridad(niveles: dict[str, EnsLevel | None]) -> EnsCategory | None:
    """Anexo I, apartado 4: la categoría la fija el nivel más alto de las
    dimensiones. ``None`` si el sistema no tiene ninguna dimensión valorada."""
    valorados = [n for n in niveles.values() if n is not None]
    if not valorados:
        return None
    return _NIVEL_A_CATEGORIA[max(valorados, key=_ORDEN_NIVEL.__getitem__)]


def aplicabilidad_de_medida(
    medida: dict[str, Any],
    niveles: dict[str, EnsLevel | None],
    categoria: EnsCategory,
) -> dict[str, Any]:
    """Qué exige la medida a un sistema con esos niveles y categoría.

    Devuelve ``applies`` (bool), los refuerzos exigidos, los grupos de
    refuerzos entre los que se puede elegir, el nivel de columna utilizado y,
    si no aplica, el motivo (``not_applicable_by_level`` o
    ``dimension_not_relevant``). ``interpretations`` lista los criterios propios
    que han decidido el resultado (vacía si sale directamente del BOE).
    """
    criterios: list[str] = []
    dimensiones_relevantes: list[str] = []
    columna: str | None
    if medida["applies_by"] == "category":
        columna = _CATEGORIA_A_COLUMNA[categoria]
    else:
        columna, dimensiones_relevantes, criterios = columna_por_dimension(medida["dimensions"], niveles)
    if columna is None:
        return {
            "applies": False,
            "reason": "dimension_not_relevant",
            "level_column": None,
            "reinforcements": [],
            "reinforcement_choices": [],
            "driving_dimensions": [],
            "interpretations": criterios,
        }

    celda = medida["levels"][columna]
    return {
        "applies": celda["applies"],
        "reason": None if celda["applies"] else "not_applicable_by_level",
        "level_column": columna,
        "reinforcements": list(celda["reinforcements"]),
        "reinforcement_choices": [list(g) for g in celda["reinforcement_choices"]],
        "driving_dimensions": dimensiones_relevantes,
        "interpretations": criterios,
    }


def declaracion_de_aplicabilidad(niveles: dict[str, EnsLevel | None]) -> tuple[EnsCategory, list[dict[str, Any]]]:
    """Aplicabilidad de las 73 medidas del catálogo para un sistema."""
    categoria = categoria_de_seguridad(niveles)
    if categoria is None:
        raise ValueError("El sistema no tiene ninguna dimensión valorada.")
    filas = []
    for medida in cargar_catalogo()["measures"]:
        filas.append(
            {
                "code": medida["code"],
                "name": medida["name"],
                "group": medida["group"],
                "subgroup": medida["subgroup"],
                "applies_by": medida["applies_by"],
                "dimensions": medida["dimensions"],
                **aplicabilidad_de_medida(medida, niveles, categoria),
            }
        )
    return categoria, filas


__all__ = [
    "DIMENSIONES_ENS",
    "aplicabilidad_de_medida",
    "cargar_catalogo",
    "categoria_de_seguridad",
    "declaracion_de_aplicabilidad",
    "medidas_por_codigo",
    "nombres_de_grupo",
    "version_del_catalogo",
]
