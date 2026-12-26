import uuid
from datetime import date, datetime

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.models.ens import EnsCategory, EnsLevel

_CAMPOS_NIVEL = (
    "confidentiality_level",
    "integrity_level",
    "traceability_level",
    "authenticity_level",
    "availability_level",
)


class InformationSystemCreate(BaseModel):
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
    model_config = ConfigDict(from_attributes=True)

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
    requirements_intro: list[str]
    requirements: list[EnsRequirementItem]
    reinforcements: list[EnsReinforcement]


class EnsGroup(BaseModel):
    code: str
    name: str
    parent: str | None


class EnsCatalog(BaseModel):
    catalog_version: str
    source: dict[str, str]
    groups: list[EnsGroup]
    measures: list[EnsMeasureSummary]


class EnsImportResult(BaseModel):
    framework_id: uuid.UUID
    framework_created: bool
    requirements_created: int
    requirements_existing: int


# ------------------------------------------------------- Declaración de Aplicabilidad


class ExclusionCreate(BaseModel):
    justification: str = Field(min_length=10, max_length=4000)


class ExclusionRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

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
    system: InformationSystemRead
    category: EnsCategory
    framework_imported: bool
    generated_at: datetime
    catalog: CatalogVersion
    interpretations: list[Interpretation]
    summary: DdaSummary
    measures: list[DdaMeasure]
