"""Pruebas del núcleo ENS (``app/core/ens.py``) y del catálogo oficial.

Los valores esperados proceden del texto del Anexo II del Real Decreto
311/2022 (BOE-A-2022-7191): las comprobaciones fijas sirven de red de
seguridad si el catálogo se regenera con una versión distinta del BOE."""

import re

import pytest

from app.core.ens import (
    aplicabilidad_de_medida,
    cargar_catalogo,
    categoria_de_seguridad,
    declaracion_de_aplicabilidad,
    medidas_por_codigo,
)
from app.models.ens import EnsCategory, EnsLevel

LOW, MEDIUM, HIGH = EnsLevel.LOW, EnsLevel.MEDIUM, EnsLevel.HIGH
SIN_NIVELES = {"C": None, "I": None, "T": None, "A": None, "D": None}


def _niveles(**kwargs: EnsLevel | None) -> dict[str, EnsLevel | None]:
    return {**SIN_NIVELES, **kwargs}


def _todas(nivel: EnsLevel) -> dict[str, EnsLevel | None]:
    return {d: nivel for d in SIN_NIVELES}


# ---------------------------------------------------------------- catálogo


def test_el_catalogo_tiene_las_73_medidas_del_anexo_ii():
    medidas = cargar_catalogo()["measures"]
    por_grupo = {g: sum(1 for m in medidas if m["group"] == g) for g in ("org", "op", "mp")}
    assert len(medidas) == 73
    assert por_grupo == {"org": 4, "op": 33, "mp": 36}


def test_los_codigos_son_unicos_y_tienen_formato_valido():
    codigos = [m["code"] for m in cargar_catalogo()["measures"]]
    assert len(set(codigos)) == len(codigos)
    for codigo in codigos:
        assert re.fullmatch(r"org\.\d+|(op|mp)\.[a-z]+\.\d+", codigo), codigo


def test_cada_medida_tiene_requisitos_y_tres_niveles_coherentes():
    for medida in cargar_catalogo()["measures"]:
        assert medida["requirements"], medida["code"]
        assert set(medida["levels"]) == {"low", "medium", "high"}
        assert medida["applies_by"] in ("category", "dimensions")
        if medida["applies_by"] == "category":
            assert medida["dimensions"] == []
        else:
            assert medida["dimensions"] and set(medida["dimensions"]) <= set("CITAD")


def test_todo_refuerzo_exigido_por_un_nivel_esta_descrito_en_la_medida():
    for medida in cargar_catalogo()["measures"]:
        descritos = {r["code"] for r in medida["reinforcements"]}
        for celda in medida["levels"].values():
            usados = set(celda["reinforcements"]) | {r for grupo in celda["reinforcement_choices"] for r in grupo}
            assert usados <= descritos, (medida["code"], usados - descritos)


@pytest.mark.parametrize(
    ("codigo", "criterio", "dimensiones", "bajo", "medio", "alto"),
    [
        ("org.1", "category", [], "aplica", "aplica", "aplica"),
        ("op.pl.1", "category", [], "aplica", "+ R1", "+ R2"),
        ("op.pl.5", "category", [], "n.a.", "aplica", "aplica"),
        ("op.pl.4", "dimensions", ["D"], "aplica", "+ R1", "+ R1"),
        ("op.acc.3", "dimensions", ["C", "I", "T", "A"], "n.a.", "aplica", "+ R1"),
        ("op.ext.3", "category", [], "n.a.", "n.a.", "aplica"),
        ("op.cont.2", "dimensions", ["D"], "n.a.", "n.a.", "aplica"),
        ("mp.info.4", "dimensions", ["T"], "n.a.", "n.a.", "aplica"),
        ("mp.si.2", "dimensions", ["C", "I"], "n.a.", "aplica", "+ R1 + R2"),
        ("mp.s.4", "dimensions", ["D"], "n.a.", "aplica", "+ R1"),
    ],
)
def test_filas_de_la_tabla_del_anexo_ii(codigo, criterio, dimensiones, bajo, medio, alto):
    medida = medidas_por_codigo()[codigo]
    assert medida["applies_by"] == criterio
    assert medida["dimensions"] == dimensiones
    assert [medida["levels"][n]["raw"] for n in ("low", "medium", "high")] == [bajo, medio, alto]


def test_los_refuerzos_a_elegir_se_distinguen_de_los_obligatorios():
    celda = medidas_por_codigo()["op.acc.5"]["levels"]["medium"]
    assert celda["reinforcements"] == ["R5"]
    assert celda["reinforcement_choices"] == [["R2", "R3", "R4"]]


# ---------------------------------------------------------------- categoría


def test_categoria_sin_dimensiones_es_none():
    assert categoria_de_seguridad(SIN_NIVELES) is None


@pytest.mark.parametrize(
    ("niveles", "esperada"),
    [
        (_niveles(C=LOW), EnsCategory.BASIC),
        (_niveles(C=LOW, I=LOW, D=LOW), EnsCategory.BASIC),
        (_niveles(C=LOW, D=MEDIUM), EnsCategory.MEDIUM),
        (_niveles(C=MEDIUM, I=MEDIUM, T=MEDIUM, A=MEDIUM, D=MEDIUM), EnsCategory.MEDIUM),
        (_niveles(C=LOW, I=MEDIUM, A=HIGH), EnsCategory.HIGH),
        (_todas(HIGH), EnsCategory.HIGH),
    ],
)
def test_la_categoria_la_fija_la_dimension_de_nivel_mas_alto(niveles, esperada):
    assert categoria_de_seguridad(niveles) == esperada


# ------------------------------------------------------------ aplicabilidad


def test_medida_por_categoria_usa_la_columna_de_la_categoria():
    medida = medidas_por_codigo()["op.pl.2"]
    resultado = aplicabilidad_de_medida(medida, _niveles(C=HIGH), EnsCategory.HIGH)
    assert resultado["applies"] is True
    assert resultado["level_column"] == "high"
    assert resultado["reinforcements"] == ["R1", "R2", "R3"]


def test_una_medida_n_a_en_la_categoria_no_aplica_y_dice_por_que():
    medida = medidas_por_codigo()["op.pl.5"]
    resultado = aplicabilidad_de_medida(medida, _niveles(C=LOW), EnsCategory.BASIC)
    assert resultado["applies"] is False
    assert resultado["reason"] == "not_applicable_by_level"


def test_medida_por_dimension_no_aplica_si_la_dimension_no_es_relevante():
    medida = medidas_por_codigo()["op.cont.1"]
    resultado = aplicabilidad_de_medida(medida, _niveles(C=HIGH), EnsCategory.HIGH)
    assert resultado["applies"] is False
    assert resultado["reason"] == "dimension_not_relevant"
    assert resultado["level_column"] is None


def test_medida_por_dimension_usa_el_nivel_de_su_dimension_y_no_el_de_la_categoria():
    medida = medidas_por_codigo()["op.cont.2"]
    # Categoría ALTA por la confidencialidad, pero la disponibilidad es BAJA: n.a.
    bajo = aplicabilidad_de_medida(medida, _niveles(C=HIGH, D=LOW), EnsCategory.HIGH)
    assert bajo["applies"] is False and bajo["reason"] == "not_applicable_by_level"
    alto = aplicabilidad_de_medida(medida, _niveles(C=LOW, D=HIGH), EnsCategory.HIGH)
    assert alto["applies"] is True and alto["driving_dimensions"] == ["D"]


def test_con_varias_dimensiones_se_toma_la_columna_del_nivel_mas_alto_entre_las_relevantes():
    medida = medidas_por_codigo()["op.acc.3"]  # C I T A: n.a. / aplica / + R1
    resultado = aplicabilidad_de_medida(medida, _niveles(C=LOW, I=HIGH, D=HIGH), EnsCategory.HIGH)
    assert resultado["level_column"] == "high"
    assert resultado["reinforcements"] == ["R1"]
    assert sorted(resultado["driving_dimensions"]) == ["C", "I"]


def test_la_declaracion_sin_dimensiones_es_un_error():
    with pytest.raises(ValueError):
        declaracion_de_aplicabilidad(SIN_NIVELES)


@pytest.mark.parametrize(
    ("nivel", "categoria", "aplican", "no_aplican"),
    [(LOW, EnsCategory.BASIC, 52, 21), (MEDIUM, EnsCategory.MEDIUM, 68, 5), (HIGH, EnsCategory.HIGH, 73, 0)],
)
def test_numero_de_medidas_aplicables_con_todas_las_dimensiones_al_mismo_nivel(nivel, categoria, aplican, no_aplican):
    cat, filas = declaracion_de_aplicabilidad(_todas(nivel))
    assert cat == categoria
    assert len(filas) == 73
    assert sum(1 for f in filas if f["applies"]) == aplican
    assert sum(1 for f in filas if not f["applies"]) == no_aplican


def test_una_categoria_mayor_nunca_exige_menos_medidas():
    aplicables = []
    for nivel in (LOW, MEDIUM, HIGH):
        _, filas = declaracion_de_aplicabilidad(_todas(nivel))
        aplicables.append({f["code"] for f in filas if f["applies"]})
    assert aplicables[0] <= aplicables[1] <= aplicables[2]


def test_un_sistema_con_una_sola_dimension_deja_sin_aplicar_las_medidas_de_las_demas():
    _, filas = declaracion_de_aplicabilidad(_niveles(C=LOW))
    no_relevantes = {f["code"] for f in filas if f["reason"] == "dimension_not_relevant"}
    assert len(no_relevantes) == 16
    assert {"op.pl.4", "op.cont.1", "op.exp.8"} <= no_relevantes
    assert "mp.com.2" not in no_relevantes  # medida por confidencialidad


@pytest.mark.parametrize(
    ("niveles", "criterios"),
    [
        (_niveles(C=HIGH, D=LOW), ["INT-01"]),  # niveles distintos: decide el criterio propio
        (_niveles(C=HIGH, D=HIGH), []),  # mismo nivel: no hay nada que decidir
        (_niveles(I=HIGH), ["INT-02"]),  # ninguna dimensión de la medida está valorada
    ],
)
def test_la_medida_declara_el_criterio_propio_usado(niveles, criterios):
    medida = {**medidas_por_codigo()["mp.info.6"], "dimensions": ["C", "D"], "applies_by": "dimensions"}
    assert aplicabilidad_de_medida(medida, niveles, EnsCategory.HIGH)["interpretations"] == criterios
