import uuid
from datetime import date, datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.models.ens import EnsCategory, EnsLevel

_CAMPOS_NIVEL = (
    "confidentiality_level",
    "integrity_level",
    "traceability_level",
    "authenticity_level",
    "availability_level",
)


# Ejemplos ficticios para la documentación OpenAPI.
_ID = "3f2b6c1e-8a4d-4e0b-9c3a-7d5e2f1a0b9c"
_FECHA = "2026-12-01T09:00:00Z"
_EJEMPLO_ALTA = {
    "code": "SIS-001",
    "name": "Sede electrónica",
    "description": "Trámites en línea de la ciudadanía.",
    "owner": "Responsable del sistema",
    "confidentiality_level": "medium",
    "integrity_level": "medium",
    "traceability_level": None,
    "authenticity_level": None,
    "availability_level": "low",
    "categorization_justification": "Trata datos personales de la ciudadanía.",
    "categorization_date": "2026-12-01",
}
_EJEMPLO_SISTEMA: dict[str, Any] = {
    **_EJEMPLO_ALTA, "id": _ID, "organization_id": _ID, "category": "medium", "created_at": _FECHA, "updated_at": _FECHA,
}
_EJEMPLO_CELDA = {"applies": True, "raw": "+ R1", "reinforcements": ["R1"], "reinforcement_choices": []}
_EJEMPLO_MEDIDA = {
    "code": "op.exp.4",
    "name": "Mantenimiento y actualizaciones de seguridad",
    "group": "op",
    "subgroup": "op.exp",
    "applies_by": "category",
    "dimensions": [],
    "levels": {
        "low": {"applies": True, "raw": "aplica", "reinforcements": [], "reinforcement_choices": []},
        "medium": _EJEMPLO_CELDA,
        "high": {"applies": True, "raw": "+ R1 + R2", "reinforcements": ["R1", "R2"], "reinforcement_choices": []},
    },
}
_EJEMPLO_DETALLE = {
    **_EJEMPLO_MEDIDA,
    "requirements_intro": [],
    "requirements": [{"code": "op.exp.4.1", "text": "Texto del requisito según el Anexo II."}],
    "reinforcements": [{"code": "R1", "name": "Nombre del refuerzo", "intro": [], "items": [{"code": "op.exp.4.r1.1", "text": "Texto del refuerzo."}]}],
}
_EJEMPLO_FUENTE = {"type": "boe", "id": "BOE-A-2022-7191", "xml_sha256": "0" * 64}
_EJEMPLO_CATALOGO = {
    "catalog_version": "1.0.0",
    "source": _EJEMPLO_FUENTE,
    "groups": [{"code": "op", "name": "Marco operacional", "parent": None}],
    "measures": [_EJEMPLO_MEDIDA],
}
_EJEMPLO_EXCLUSION: dict[str, Any] = {
    "measure_code": "mp.sw.1", "justification": "Producto comercial sin desarrollo propio.", "created_by_id": _ID, "created_at": _FECHA,
}
_EJEMPLO_FILA = {
    "code": "op.exp.4",
    "name": "Mantenimiento y actualizaciones de seguridad",
    "group": "op",
    "subgroup": "op.exp",
    "applies_by": "category",
    "dimensions": [],
    "status": "applicable",
    "reason": None,
    "level_column": "medium",
    "reinforcements": ["R1"],
    "reinforcement_choices": [],
    "driving_dimensions": [],
    "interpretations": [],
    "exclusion": None,
    "coverage": {"controls": 1, "status": "partially_implemented"},
}
_EJEMPLO_DDA = {
    "system": _EJEMPLO_SISTEMA,
    "category": "medium",
    "framework_imported": True,
    "generated_at": _FECHA,
    "catalog": {"version": "1.0.0", "source": "boe", "boe_id": "BOE-A-2022-7191", "boe_updated": "20261030082601", "xml_sha256": "0" * 64},
    "interpretations": [
        {"id": "INT-03", "title": "Estado de implementación de una medida", "rule": "Según los controles vinculados.",
         "justification": "El Real Decreto no define cómo medirlo.", "source": "interpretacion", "pendiente_validar_ccn_stic": True}
    ],
    "summary": {"total_measures": 73, "applicable": 68, "excluded": 0, "not_applicable": 5, "with_controls": 1,
                "implemented": 0, "partially_implemented": 1, "not_implemented": 0, "without_control": 67},
    "measures": [_EJEMPLO_FILA],
}


def _con_ejemplo(ejemplo: dict[str, Any]) -> ConfigDict:
    return ConfigDict(json_schema_extra={"examples": [ejemplo]})


class InformationSystemCreate(BaseModel):
    model_config = _con_ejemplo(_EJEMPLO_ALTA)

    code: str = Field(min_length=1, max_length=50)
    name: str = Field(min_length=1, max_length=255)
    description: str | None = None
    owner: str = Field(min_length=1, max_length=255)
    confidentiality_level: EnsLevel | None = None
    integrity_level: EnsLevel | None = None
    traceability_level: EnsLevel | None = None
    authenticity_level: EnsLevel | None = None
    availability_level: EnsLevel | None = None
    categorization_justification: str | None = None
    categorization_date: date | None = None

    @model_validator(mode="after")
    def _al_menos_una_dimension(self) -> "InformationSystemCreate":
        if all(getattr(self, campo) is None for campo in _CAMPOS_NIVEL):
            raise ValueError("Indica el nivel de al menos una dimensión de seguridad (C, I, T, A o D).")
        return self


class InformationSystemUpdate(BaseModel):
    model_config = _con_ejemplo({"availability_level": "medium", "categorization_justification": "Revisión anual."})

    code: str | None = Field(default=None, min_length=1, max_length=50)
    name: str | None = Field(default=None, min_length=1, max_length=255)
    description: str | None = None
    owner: str | None = Field(default=None, min_length=1, max_length=255)
    confidentiality_level: EnsLevel | None = None
    integrity_level: EnsLevel | None = None
    traceability_level: EnsLevel | None = None
    authenticity_level: EnsLevel | None = None
    availability_level: EnsLevel | None = None
    categorization_justification: str | None = None
    categorization_date: date | None = None


class InformationSystemRead(BaseModel):
    model_config = ConfigDict(from_attributes=True, json_schema_extra={"examples": [_EJEMPLO_SISTEMA]})

    id: uuid.UUID
    organization_id: uuid.UUID
    code: str
    name: str
    description: str | None
    owner: str
    confidentiality_level: EnsLevel | None
    integrity_level: EnsLevel | None
    traceability_level: EnsLevel | None
    authenticity_level: EnsLevel | None
    availability_level: EnsLevel | None
    category: EnsCategory | None
    categorization_justification: str | None
    categorization_date: date | None
    created_at: datetime
    updated_at: datetime


# ------------------------------------------------------------------ catálogo


class EnsLevelCell(BaseModel):
    applies: bool
    raw: str
    reinforcements: list[str]
    reinforcement_choices: list[list[str]]


class EnsMeasureSummary(BaseModel):
    model_config = _con_ejemplo(_EJEMPLO_MEDIDA)

    code: str
    name: str
    group: str
    subgroup: str
    applies_by: str
    dimensions: list[str]
    levels: dict[str, EnsLevelCell]


class EnsRequirementItem(BaseModel):
    code: str
    text: str


class EnsReinforcement(BaseModel):
    code: str
    name: str
    intro: list[str]
    items: list[EnsRequirementItem]


class EnsMeasureDetail(EnsMeasureSummary):
    model_config = _con_ejemplo(_EJEMPLO_DETALLE)

    requirements_intro: list[str]
    requirements: list[EnsRequirementItem]
    reinforcements: list[EnsReinforcement]


class EnsGroup(BaseModel):
    code: str
    name: str
    parent: str | None


class EnsCatalog(BaseModel):
    model_config = _con_ejemplo(_EJEMPLO_CATALOGO)

    catalog_version: str
    source: dict[str, str]
    groups: list[EnsGroup]
    measures: list[EnsMeasureSummary]


class EnsImportResult(BaseModel):
    model_config = _con_ejemplo({"framework_id": _ID, "framework_created": True, "requirements_created": 73, "requirements_existing": 0})

    framework_id: uuid.UUID
    framework_created: bool
    requirements_created: int
    requirements_existing: int


# ------------------------------------------------------- Declaración de Aplicabilidad


class ExclusionCreate(BaseModel):
    model_config = _con_ejemplo({"justification": "Producto comercial sin desarrollo propio."})

    justification: str = Field(min_length=10, max_length=4000)


class ExclusionRead(BaseModel):
    model_config = ConfigDict(from_attributes=True, json_schema_extra={"examples": [_EJEMPLO_EXCLUSION]})

    measure_code: str
    justification: str
    created_by_id: uuid.UUID | None
    created_at: datetime


class MeasureCoverage(BaseModel):
    controls: int
    status: str


class CatalogVersion(BaseModel):
    version: str
    source: str
    boe_id: str
    boe_updated: str
    xml_sha256: str


class Interpretation(BaseModel):
    id: str
    title: str
    rule: str
    justification: str
    source: str
    pendiente_validar_ccn_stic: bool


class DdaMeasure(BaseModel):
    model_config = _con_ejemplo(_EJEMPLO_FILA)

    code: str
    name: str
    group: str
    subgroup: str
    applies_by: str
    dimensions: list[str]
    status: str
    reason: str | None
    level_column: str | None
    reinforcements: list[str]
    reinforcement_choices: list[list[str]]
    driving_dimensions: list[str]
    interpretations: list[str]
    exclusion: ExclusionRead | None
    coverage: MeasureCoverage | None


class DdaSummary(BaseModel):
    total_measures: int
    applicable: int
    excluded: int
    not_applicable: int
    with_controls: int
    implemented: int
    partially_implemented: int
    not_implemented: int
    without_control: int


class DdaResponse(BaseModel):
    model_config = _con_ejemplo(_EJEMPLO_DDA)

    system: InformationSystemRead
    category: EnsCategory
    framework_imported: bool
    generated_at: datetime
    catalog: CatalogVersion
    interpretations: list[Interpretation]
    summary: DdaSummary
    measures: list[DdaMeasure]
