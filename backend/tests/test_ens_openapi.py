"""La documentación OpenAPI del ENS está completa: descripción en cada operación y ejemplos válidos."""

import pytest

from app.main import app
from app.schemas import ens as esquemas

MODELOS = [
    esquemas.InformationSystemCreate, esquemas.InformationSystemUpdate, esquemas.InformationSystemRead,
    esquemas.EnsMeasureSummary, esquemas.EnsMeasureDetail, esquemas.EnsCatalog, esquemas.EnsImportResult,
    esquemas.ExclusionCreate, esquemas.ExclusionRead, esquemas.DdaMeasure, esquemas.DdaResponse,
]


def _operaciones():
    return [
        (metodo, ruta, operacion)
        for ruta, operaciones in app.openapi()["paths"].items()
        if ruta.startswith("/api/v1/ens")
        for metodo, operacion in operaciones.items()
    ]


def test_todas_las_operaciones_del_ens_tienen_descripcion():
    operaciones = _operaciones()
    assert len(operaciones) == 12
    assert [f"{m} {r}" for m, r, o in operaciones if not o.get("description")] == []


@pytest.mark.parametrize("modelo", MODELOS, ids=lambda m: m.__name__)
def test_cada_ejemplo_cumple_su_propio_esquema(modelo):
    ejemplos = modelo.model_json_schema()["examples"]
    assert ejemplos
    for ejemplo in ejemplos:
        assert set(ejemplo) <= set(modelo.model_fields), "el ejemplo tiene campos que no existen"
        modelo.model_validate(ejemplo)
