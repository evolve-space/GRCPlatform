import csv
import io
import uuid
from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy.orm import Session

from app.api.deps import require_roles
from app.core.audit import registrar_evento
from app.core.database import get_db
from app.core.ens import (
    cargar_catalogo,
    declaracion_de_aplicabilidad,
    medidas_por_codigo,
    nombres_de_grupo,
    version_del_catalogo,
)
from app.core.ens_interpretaciones import (
    ESTADO_DE_IMPLEMENTACION,
    EXCLUSION_JUSTIFICADA,
    describir,
    estado_de_cobertura,
)
from app.models.associations import control_requirements
from app.models.control import Control, ControlStatus
from app.models.ens import EnsApplicabilityStatement, EnsMeasureExclusion, InformationSystem
from app.models.framework import Framework, FrameworkStatus, Requirement
from app.models.user import User, UserRole
from app.schemas.ens import (
    DdaMeasure,
    DdaResponse,
    DdaSummary,
    EnsCatalog,
    EnsImportResult,
    EnsMeasureDetail,
    ExclusionCreate,
    ExclusionRead,
    InformationSystemCreate,
    InformationSystemRead,
    InformationSystemUpdate,
    MeasureCoverage,
)

router = APIRouter()

_ROLES_LECTURA = (UserRole.ADMIN, UserRole.GRC_MANAGER, UserRole.ANALYST, UserRole.VIEWER)
_ROLES_ESCRITURA = (UserRole.ADMIN, UserRole.GRC_MANAGER, UserRole.ANALYST)
_ROLES_GESTION = (UserRole.ADMIN, UserRole.GRC_MANAGER)

_CAMPOS_NIVEL = (
    "confidentiality_level",
    "integrity_level",
    "traceability_level",
    "authenticity_level",
    "availability_level",
)

ENS_SHORT_NAME = "ENS"
ENS_FRAMEWORK_NAME = "Esquema Nacional de Seguridad (ENS)"
ENS_FRAMEWORK_VERSION = "RD 311/2022"

_NO_ENCONTRADO: dict[int | str, dict[str, Any]] = {404: {"description": "No existe o pertenece a otra organización."}}
_CODIGO_REPETIDO: dict[int | str, dict[str, Any]] = {409: {"description": "Ya existe un sistema con ese código."}}

_ETIQUETAS_CSV = {
    "applicable": "Aplica",
    "excluded": "Excluida",
    "not_applicable": "No aplica",
}
_MOTIVOS_NO_APLICA = {
    "not_applicable_by_level": "No exigible para el nivel o la categoría del sistema (n.a. en el Anexo II).",
    "dimension_not_relevant": "Ninguna de las dimensiones a las que afecta la medida es relevante en el sistema.",
}
_ETIQUETAS_ESTADO = {
    "implemented": "Implementada",
    "partially_implemented": "Parcialmente implementada",
    "not_implemented": "No implementada",
    "without_control": "Sin control vinculado",
}


def _ip(request: Request) -> str | None:
    return request.client.host if request.client else None


def _obtener_sistema_o_404(db: Session, system_id: uuid.UUID, organization_id: uuid.UUID) -> InformationSystem:
    sistema = (
        db.query(InformationSystem)
        .filter(InformationSystem.id == system_id, InformationSystem.organization_id == organization_id)
        .first()
    )
    if sistema is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Sistema de información no encontrado.")
    return sistema


def _auditar(
    db: Session,
    request: Request,
    usuario: User,
    accion: str,
    entidad_id: uuid.UUID | None,
    details: dict | None = None,
    entity_type: str = "information_system",
) -> None:
    registrar_evento(
        db,
        organization_id=usuario.organization_id,
        user_id=usuario.id,
        action=accion,
        entity_type=entity_type,
        entity_id=entidad_id,
        ip_address=_ip(request),
        details=details,
    )


# ---------------------------------------------------------------- catálogo


@router.get("/catalog", response_model=EnsCatalog)
def get_catalog(_: User = Depends(require_roles(*_ROLES_LECTURA))) -> dict[str, Any]:
    """Catálogo de las 73 medidas del Anexo II (sin el texto de requisitos)."""
    catalogo = cargar_catalogo()
    return {
        "catalog_version": catalogo["catalog_version"],
        "source": catalogo["source"],
        "groups": catalogo["groups"],
        "measures": catalogo["measures"],
    }


@router.get("/catalog/{code}", response_model=EnsMeasureDetail, responses=_NO_ENCONTRADO)
def get_measure(code: str, _: User = Depends(require_roles(*_ROLES_LECTURA))) -> dict[str, Any]:
    """Una medida del Anexo II por su código (p. ej. `op.acc.5`), con el texto de sus requisitos y refuerzos."""
    medida = medidas_por_codigo().get(code)
    if medida is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Medida del ENS no encontrada.")
    return medida


@router.post("/framework/import", response_model=EnsImportResult)
def import_framework(
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(*_ROLES_GESTION)),
) -> EnsImportResult:
    """Crea (o completa) el marco «ENS» de la organización con las 73 medidas
    como requisitos, para poder vincularles controles y que cuenten en el
    Compliance Score. Es idempotente: no modifica lo que ya exista."""
    marco = (
        db.query(Framework)
        .filter(Framework.organization_id == current_user.organization_id, Framework.short_name == ENS_SHORT_NAME)
        .first()
    )
    marco_creado = marco is None
    if marco is None:
        fuente = cargar_catalogo()["source"]
        marco = Framework(
            organization_id=current_user.organization_id,
            name=ENS_FRAMEWORK_NAME,
            short_name=ENS_SHORT_NAME,
            version=ENS_FRAMEWORK_VERSION,
            description=f"Medidas del Anexo II del Real Decreto 311/2022 ({fuente['id']}), importadas del catálogo oficial.",
            status=FrameworkStatus.ACTIVE,
        )
        db.add(marco)
        db.flush()

    existentes = {
        codigo
        for (codigo,) in db.query(Requirement.code).filter(Requirement.framework_id == marco.id).all()
    }
    grupos = nombres_de_grupo()
    creados = 0
    for medida in cargar_catalogo()["measures"]:
        if medida["code"] in existentes:
            continue
        lineas = list(medida["requirements_intro"])
        lineas += [f"[{r['code']}] {r['text']}" for r in medida["requirements"]]
        db.add(
            Requirement(
                organization_id=current_user.organization_id,
                framework_id=marco.id,
                code=medida["code"],
                name=medida["name"],
                category=grupos.get(medida["subgroup"], grupos[medida["group"]]),
                description="\n".join(lineas),
            )
        )
        creados += 1

    _auditar(
        db,
        request,
        current_user,
        "ens_framework_imported",
        marco.id,
        {"framework_created": marco_creado, "requirements_created": creados},
        entity_type="framework",
    )
    db.commit()
    return EnsImportResult(
        framework_id=marco.id,
        framework_created=marco_creado,
        requirements_created=creados,
        requirements_existing=len(existentes),
    )


# ---------------------------------------------------------------- sistemas


@router.get("/systems", response_model=list[InformationSystemRead])
def list_systems(
    db: Session = Depends(get_db), current_user: User = Depends(require_roles(*_ROLES_LECTURA))
) -> list[InformationSystem]:
    """Sistemas de información de la organización, ordenados por código, con su categoría calculada."""
    return (
        db.query(InformationSystem)
        .filter(InformationSystem.organization_id == current_user.organization_id)
        .order_by(InformationSystem.code)
        .all()
    )


def _validar_codigo_libre(db: Session, organization_id: uuid.UUID, code: str, excepto: uuid.UUID | None = None) -> None:
    consulta = db.query(InformationSystem).filter(
        InformationSystem.organization_id == organization_id, InformationSystem.code == code
    )
    if excepto is not None:
        consulta = consulta.filter(InformationSystem.id != excepto)
    if consulta.first() is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Ya existe un sistema con ese código.")


@router.post(
    "/systems", response_model=InformationSystemRead, status_code=status.HTTP_201_CREATED, responses=_CODIGO_REPETIDO
)
def create_system(
    payload: InformationSystemCreate,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(*_ROLES_ESCRITURA)),
) -> InformationSystem:
    """Da de alta un sistema con el nivel de al menos una dimensión. La categoría se calcula en el servidor."""
    _validar_codigo_libre(db, current_user.organization_id, payload.code)
    sistema = InformationSystem(organization_id=current_user.organization_id, **payload.model_dump())
    db.add(sistema)
    db.flush()
    _auditar(
        db,
        request,
        current_user,
        "ens_system_created",
        sistema.id,
        {"code": sistema.code, "category": sistema.category.value if sistema.category else None},
    )
    db.commit()
    db.refresh(sistema)
    return sistema


@router.get("/systems/{system_id}", response_model=InformationSystemRead, responses=_NO_ENCONTRADO)
def get_system(
    system_id: uuid.UUID, db: Session = Depends(get_db), current_user: User = Depends(require_roles(*_ROLES_LECTURA))
) -> InformationSystem:
    """Un sistema de información de la organización."""
    return _obtener_sistema_o_404(db, system_id, current_user.organization_id)


@router.patch(
    "/systems/{system_id}", response_model=InformationSystemRead, responses={**_NO_ENCONTRADO, **_CODIGO_REPETIDO}
)
def update_system(
    system_id: uuid.UUID,
    payload: InformationSystemUpdate,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(*_ROLES_ESCRITURA)),
) -> InformationSystem:
    """Modifica los campos enviados. Debe quedar al menos una dimensión valorada; la categoría se recalcula."""
    sistema = _obtener_sistema_o_404(db, system_id, current_user.organization_id)
    datos = payload.model_dump(exclude_unset=True)
    if "code" in datos:
        _validar_codigo_libre(db, current_user.organization_id, datos["code"], excepto=sistema.id)

    niveles_finales = {campo: datos.get(campo, getattr(sistema, campo)) for campo in _CAMPOS_NIVEL}
    if all(valor is None for valor in niveles_finales.values()):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="El sistema debe conservar el nivel de al menos una dimensión de seguridad.",
        )

    categoria_anterior = sistema.category
    for campo, valor in datos.items():
        setattr(sistema, campo, valor)

    categoria_nueva = sistema.category
    _auditar(
        db,
        request,
        current_user,
        "ens_system_updated",
        sistema.id,
        {
            "fields": sorted(datos),
            "category_before": categoria_anterior.value if categoria_anterior else None,
            "category_after": categoria_nueva.value if categoria_nueva else None,
        },
    )
    db.commit()
    db.refresh(sistema)
    return sistema


@router.delete("/systems/{system_id}", status_code=status.HTTP_204_NO_CONTENT, responses=_NO_ENCONTRADO)
def delete_system(
    system_id: uuid.UUID,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(*_ROLES_GESTION)),
) -> Response:
    """Elimina el sistema y sus exclusiones. Los registros de declaraciones exportadas se conservan."""
    sistema = _obtener_sistema_o_404(db, system_id, current_user.organization_id)
    _auditar(db, request, current_user, "ens_system_deleted", sistema.id, {"code": sistema.code})
    db.delete(sistema)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# ------------------------------------------------- Declaración de Aplicabilidad


def _cobertura_por_medida(db: Session, organization_id: uuid.UUID) -> dict[str, MeasureCoverage] | None:
    """Estado de implementación de cada medida según los controles vinculados
    a su requisito en el marco «ENS». ``None`` si el marco no se ha importado.

    Los controles pertenecen a la organización, no a un sistema concreto: la
    cobertura es la misma para todos los sistemas de la organización."""
    marco = (
        db.query(Framework)
        .filter(Framework.organization_id == organization_id, Framework.short_name == ENS_SHORT_NAME)
        .first()
    )
    if marco is None:
        return None

    estados: dict[str, list[ControlStatus]] = {}
    filas = (
        db.query(Requirement.code, Control.status)
        .join(control_requirements, control_requirements.c.requirement_id == Requirement.id)
        .join(Control, Control.id == control_requirements.c.control_id)
        .filter(
            Requirement.framework_id == marco.id,
            Requirement.organization_id == organization_id,
            Control.organization_id == organization_id,
        )
        .all()
    )
    for codigo, estado in filas:
        estados.setdefault(codigo, []).append(estado)

    cobertura = {}
    for codigo in medidas_por_codigo():
        controles, estado = estado_de_cobertura(estados.get(codigo, []))
        cobertura[codigo] = MeasureCoverage(controls=controles, status=estado)
    return cobertura


def _construir_dda(db: Session, sistema: InformationSystem) -> DdaResponse:
    categoria, filas = declaracion_de_aplicabilidad(sistema.levels)
    exclusiones = {
        e.measure_code: e
        for e in db.query(EnsMeasureExclusion).filter(
            EnsMeasureExclusion.system_id == sistema.id,
            EnsMeasureExclusion.organization_id == sistema.organization_id,
        )
    }
    cobertura = _cobertura_por_medida(db, sistema.organization_id)

    medidas: list[DdaMeasure] = []
    for fila in filas:
        codigo = fila["code"]
        if not fila["applies"]:
            estado = "not_applicable"
        elif codigo in exclusiones:
            estado = "excluded"
        else:
            estado = "applicable"
        criterios = list(fila["interpretations"])
        if estado == "excluded":
            criterios.append(EXCLUSION_JUSTIFICADA.id)
        medidas.append(
            DdaMeasure(
                code=codigo,
                name=fila["name"],
                group=fila["group"],
                subgroup=fila["subgroup"],
                applies_by=fila["applies_by"],
                dimensions=fila["dimensions"],
                status=estado,
                reason=fila["reason"],
                level_column=fila["level_column"],
                reinforcements=fila["reinforcements"],
                reinforcement_choices=fila["reinforcement_choices"],
                driving_dimensions=fila["driving_dimensions"],
                interpretations=criterios,
                exclusion=ExclusionRead.model_validate(exclusiones[codigo]) if estado == "excluded" else None,
                coverage=cobertura[codigo] if cobertura is not None and estado == "applicable" else None,
            )
        )

    aplicables = [m for m in medidas if m.status == "applicable"]
    conteo = {"implemented": 0, "partially_implemented": 0, "not_implemented": 0, "without_control": 0}
    if cobertura is not None:
        for m in aplicables:
            if m.coverage is not None:
                conteo[m.coverage.status] += 1
    resumen = DdaSummary(
        total_measures=len(medidas),
        applicable=len(aplicables),
        excluded=sum(1 for m in medidas if m.status == "excluded"),
        not_applicable=sum(1 for m in medidas if m.status == "not_applicable"),
        with_controls=sum(1 for m in aplicables if m.coverage is not None and m.coverage.controls > 0),
        implemented=conteo["implemented"],
        partially_implemented=conteo["partially_implemented"],
        not_implemented=conteo["not_implemented"],
        without_control=conteo["without_control"],
    )
    criterios_usados = {i for m in medidas for i in m.interpretations}
    if cobertura is not None:
        criterios_usados.add(ESTADO_DE_IMPLEMENTACION.id)
    return DdaResponse(
        system=InformationSystemRead.model_validate(sistema),
        category=categoria,
        framework_imported=cobertura is not None,
        generated_at=datetime.now(timezone.utc),
        catalog=version_del_catalogo(),
        interpretations=describir(criterios_usados),
        summary=resumen,
        measures=medidas,
    )


@router.get("/systems/{system_id}/applicability", response_model=DdaResponse, responses=_NO_ENCONTRADO)
def get_applicability(
    system_id: uuid.UUID, db: Session = Depends(get_db), current_user: User = Depends(require_roles(*_ROLES_LECTURA))
) -> DdaResponse:
    """Declaración de Aplicabilidad del sistema: qué medidas del Anexo II le
    corresponden según su categoría y sus dimensiones, con sus exclusiones
    justificadas y el estado de implementación según los controles vinculados."""
    return _construir_dda(db, _obtener_sistema_o_404(db, system_id, current_user.organization_id))


def _celda_csv(valor: str) -> str:
    """Neutraliza la inyección de fórmulas en hojas de cálculo: un texto
    escrito por un usuario que empiece por = + - @ se interpretaría como fórmula."""
    return "'" + valor if valor[:1] in ("=", "+", "-", "@", "\t", "\r") else valor


@router.get(
    "/systems/{system_id}/applicability.csv",
    response_class=Response,
    responses={
        200: {
            "description": "Fichero CSV (`;`, UTF-8 con BOM).",
            "content": {
                "text/csv": {
                    "schema": {"type": "string"},
                    "example": "Código;Medida;Grupo;Aplicabilidad;Refuerzos exigidos;Motivo o justificación;"
                    "Controles vinculados;Implementación;Criterio propio aplicado;Versión del catálogo\r\n"
                    "org.1;Política de seguridad;Marco organizativo;Aplica;;;;;;1.0.0\r\n",
                }
            },
        },
        **_NO_ENCONTRADO,
    },
)
def export_applicability_csv(
    system_id: uuid.UUID,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(*_ROLES_LECTURA)),
) -> Response:
    """Exporta la Declaración de Aplicabilidad en CSV y deja constancia de la versión del catálogo usada.

    Es un borrador de trabajo: no lleva la firma que exige el artículo 28.2 del RD 311/2022."""
    sistema = _obtener_sistema_o_404(db, system_id, current_user.organization_id)
    dda = _construir_dda(db, sistema)
    grupos = nombres_de_grupo()

    salida = io.StringIO()
    escritor = csv.writer(salida, delimiter=";", lineterminator="\r\n")
    escritor.writerow(
        ["Código", "Medida", "Grupo", "Aplicabilidad", "Refuerzos exigidos", "Motivo o justificación", "Controles vinculados", "Implementación", "Criterio propio aplicado", "Versión del catálogo"]
    )
    for m in dda.measures:
        refuerzos = ", ".join(m.reinforcements)
        if m.reinforcement_choices:
            refuerzos = ", ".join([refuerzos, *[" o ".join(g) + " (a elegir)" for g in m.reinforcement_choices]]).strip(", ")
        if m.status == "excluded" and m.exclusion is not None:
            motivo = _celda_csv(m.exclusion.justification)
        elif m.status == "not_applicable":
            motivo = _MOTIVOS_NO_APLICA.get(m.reason or "", "")
        else:
            motivo = ""
        escritor.writerow(
            [
                m.code,
                m.name,
                grupos.get(m.subgroup, grupos[m.group]),
                _ETIQUETAS_CSV[m.status],
                refuerzos,
                motivo,
                m.coverage.controls if m.coverage else "",
                _ETIQUETAS_ESTADO[m.coverage.status] if m.coverage else "",
                ", ".join(m.interpretations),
                dda.catalog.version,
            ]
        )

    nombre = f"declaracion-aplicabilidad-{sistema.code}.csv".replace("/", "-").replace("\\", "-").replace('"', "")
    registrar_evento(
        db,
        organization_id=current_user.organization_id,
        user_id=current_user.id,
        action="ens_applicability_exported",
        entity_type="information_system",
        entity_id=sistema.id,
        ip_address=_ip(request),
        details={"format": "csv", "catalog_version": dda.catalog.version},
    )
    db.add(
        EnsApplicabilityStatement(
            organization_id=current_user.organization_id,
            system_id=sistema.id,
            system_code=sistema.code,
            generated_by_id=current_user.id,
            format="csv",
            category=dda.category.value,
            levels={d: n.value if n else None for d, n in sistema.levels.items()},
            catalog_version=dda.catalog.version,
            catalog_xml_sha256=dda.catalog.xml_sha256,
        )
    )
    db.commit()
    return Response(
        content="﻿" + salida.getvalue(),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{nombre}"'},
    )


@router.put(
    "/systems/{system_id}/exclusions/{measure_code}",
    response_model=ExclusionRead,
    responses={**_NO_ENCONTRADO, 409: {"description": "La medida no aplica a este sistema."}},
)
def set_exclusion(
    system_id: uuid.UUID,
    measure_code: str,
    payload: ExclusionCreate,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(*_ROLES_GESTION)),
) -> EnsMeasureExclusion:
    """Excluye una medida aplicable del sistema, con justificación obligatoria
    (crea la exclusión o sustituye la justificación de la existente)."""
    sistema = _obtener_sistema_o_404(db, system_id, current_user.organization_id)
    medida = medidas_por_codigo().get(measure_code)
    if medida is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Medida del ENS no encontrada.")

    dda = _construir_dda(db, sistema)
    fila = next(m for m in dda.measures if m.code == measure_code)
    if fila.status == "not_applicable":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Esa medida no aplica a este sistema, así que no necesita una exclusión.",
        )

    exclusion = (
        db.query(EnsMeasureExclusion)
        .filter(EnsMeasureExclusion.system_id == sistema.id, EnsMeasureExclusion.measure_code == measure_code)
        .first()
    )
    if exclusion is None:
        exclusion = EnsMeasureExclusion(
            organization_id=sistema.organization_id,
            system_id=sistema.id,
            measure_code=measure_code,
            justification=payload.justification,
            created_by_id=current_user.id,
        )
        db.add(exclusion)
    else:
        exclusion.justification = payload.justification
    db.flush()
    _auditar(db, request, current_user, "ens_measure_exclusion_set", sistema.id, {"measure_code": measure_code})
    db.commit()
    db.refresh(exclusion)
    return exclusion


@router.delete(
    "/systems/{system_id}/exclusions/{measure_code}", status_code=status.HTTP_204_NO_CONTENT, responses=_NO_ENCONTRADO
)
def remove_exclusion(
    system_id: uuid.UUID,
    measure_code: str,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(*_ROLES_GESTION)),
) -> Response:
    """Quita la exclusión: la medida vuelve a figurar como aplicable."""
    sistema = _obtener_sistema_o_404(db, system_id, current_user.organization_id)
    exclusion = (
        db.query(EnsMeasureExclusion)
        .filter(EnsMeasureExclusion.system_id == sistema.id, EnsMeasureExclusion.measure_code == measure_code)
        .first()
    )
    if exclusion is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="La medida no está excluida en este sistema.")
    db.delete(exclusion)
    _auditar(db, request, current_user, "ens_measure_exclusion_removed", sistema.id, {"measure_code": measure_code})
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
