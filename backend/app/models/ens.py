import enum
import uuid
from datetime import date, datetime

from sqlalchemy import JSON, Date, DateTime, Enum, ForeignKey, String, Text, UniqueConstraint, Uuid, func
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.models.asset import _enum_values

# Dimensiones de seguridad del Anexo I del ENS (RD 311/2022).
DIMENSIONES_ENS = ("C", "I", "T", "A", "D")


class EnsLevel(str, enum.Enum):
    """Nivel de seguridad requerido en una dimensión (Anexo I, apartado 3)."""

    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


class EnsCategory(str, enum.Enum):
    """Categoría de seguridad de un sistema (Anexo I, apartado 4)."""

    BASIC = "basic"
    MEDIUM = "medium"
    HIGH = "high"


def _columna_nivel() -> Mapped[EnsLevel | None]:
    return mapped_column(
        Enum(EnsLevel, name="ens_level", native_enum=True, values_callable=_enum_values),
        nullable=True,
    )


class InformationSystem(Base):
    """Sistema de información sobre el que se aplica el ENS. Guarda el nivel
    de cada dimensión; la categoría de seguridad nunca se almacena ni se
    acepta del cliente: se deriva siempre de esos niveles."""

    __tablename__ = "information_systems"
    __table_args__ = (UniqueConstraint("organization_id", "code", name="uq_information_systems_org_code"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    code: Mapped[str] = mapped_column(String(50), nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    owner: Mapped[str] = mapped_column(String(255), nullable=False)

    confidentiality_level: Mapped[EnsLevel | None] = _columna_nivel()
    integrity_level: Mapped[EnsLevel | None] = _columna_nivel()
    traceability_level: Mapped[EnsLevel | None] = _columna_nivel()
    authenticity_level: Mapped[EnsLevel | None] = _columna_nivel()
    availability_level: Mapped[EnsLevel | None] = _columna_nivel()

    categorization_justification: Mapped[str | None] = mapped_column(Text, nullable=True)
    categorization_date: Mapped[date | None] = mapped_column(Date, nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    @property
    def levels(self) -> dict[str, EnsLevel | None]:
        return {
            "C": self.confidentiality_level,
            "I": self.integrity_level,
            "T": self.traceability_level,
            "A": self.authenticity_level,
            "D": self.availability_level,
        }

    @property
    def category(self) -> EnsCategory | None:
        from app.core.ens import categoria_de_seguridad

        return categoria_de_seguridad(self.levels)


class EnsMeasureExclusion(Base):
    """Exclusión justificada de una medida que, por el nivel o la categoría del
    sistema, le correspondería aplicar. Sin justificación no se admite."""

    __tablename__ = "ens_measure_exclusions"
    __table_args__ = (UniqueConstraint("system_id", "measure_code", name="uq_ens_exclusions_system_measure"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    system_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("information_systems.id", ondelete="CASCADE"), nullable=False, index=True
    )
    measure_code: Mapped[str] = mapped_column(String(20), nullable=False)
    justification: Mapped[str] = mapped_column(Text, nullable=False)
    created_by_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class EnsApplicabilityStatement(Base):
    """Constancia de una Declaración de Aplicabilidad generada como documento:
    con qué versión del catálogo (y de qué XML del BOE) se calculó, para qué
    sistema y niveles, quién la generó y cuándo. Sobrevive al borrado del
    sistema, por eso copia su código."""

    __tablename__ = "ens_applicability_statements"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    system_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("information_systems.id", ondelete="SET NULL"), nullable=True, index=True
    )
    system_code: Mapped[str] = mapped_column(String(50), nullable=False)
    generated_by_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    generated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    format: Mapped[str] = mapped_column(String(10), nullable=False)
    category: Mapped[str] = mapped_column(String(10), nullable=False)
    levels: Mapped[dict] = mapped_column(JSON, nullable=False)
    catalog_version: Mapped[str] = mapped_column(String(20), nullable=False)
    catalog_xml_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
