"""Pruebas del verificador del catálogo ENS (``scripts/verify_ens_catalog.py``).

Usan el XML del BOE versionado en ``tests/fixtures`` (sin red). Además de comprobar que el
catálogo coincide, hay pruebas NEGATIVAS: se estropea el catálogo de una forma concreta y se
exige que el verificador lo detecte. Sin ellas, un verificador que siempre dijera «correcto»
pasaría todas las pruebas."""

import copy
import hashlib
import importlib.util
import json
import subprocess
import sys
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parents[2]
FIXTURE = Path(__file__).parent / "fixtures" / "boe_rd311_2022.xml"
CATALOGO = RAIZ / "backend" / "app" / "data" / "ens_rd311_2022.json"
SCRIPT_VERIFICADOR = RAIZ / "scripts" / "verify_ens_catalog.py"
SCRIPT_GENERADOR = RAIZ / "scripts" / "generar_catalogo_ens.py"

# SHA-256 del XML del BOE versionado. Si cambia, hay que actualizarlo a propósito
# (y regenerar el catálogo): el fixture no debe modificarse sin querer.
FIXTURE_SHA256 = "3ba79c1edcfcff3899d7080d4e3be17b4b286f19a2f0b05d9a4e65a1cb116a64"


def _cargar_modulo(ruta: Path, nombre: str):
    spec = importlib.util.spec_from_file_location(nombre, ruta)
    modulo = importlib.util.module_from_spec(spec)
    sys.modules[nombre] = modulo
    spec.loader.exec_module(modulo)
    return modulo


@pytest.fixture(scope="module")
def verificador():
    return _cargar_modulo(SCRIPT_VERIFICADOR, "verify_ens_catalog")


@pytest.fixture(scope="module")
def xml() -> bytes:
    return FIXTURE.read_bytes()


@pytest.fixture()
def catalogo() -> dict:
    return json.loads(CATALOGO.read_text(encoding="utf-8"))


def _medida(cat: dict, codigo: str) -> dict:
    return next(m for m in cat["measures"] if m["code"] == codigo)


def _verificar(verificador, xml: bytes, cat: dict):
    return verificador.verificar(xml, cat)[1]


# ---------------------------------------------------------------- el catálogo real


def test_el_fixture_del_boe_no_ha_cambiado():
    assert hashlib.sha256(FIXTURE.read_bytes()).hexdigest() == FIXTURE_SHA256


def test_el_catalogo_versionado_coincide_con_el_boe(verificador, xml, catalogo):
    h = _verificar(verificador, xml, catalogo)
    assert h.diferencias == []
    assert h.avisos == []


def test_los_recuentos_coinciden_con_las_cifras_publicadas(verificador, xml, catalogo):
    esperado, _ = verificador.verificar(xml, catalogo)
    assert verificador.contar_boe(esperado) == verificador.contar(catalogo)
    assert verificador.contar(catalogo) == verificador.DECLARADO == {
        "medidas": 73, "requisitos": 208, "refuerzos": 133, "org": 4, "op": 33, "mp": 36,
    }


def test_el_catalogo_se_regenera_igual_desde_el_fixture(xml, catalogo):
    generador = _cargar_modulo(SCRIPT_GENERADOR, "generar_catalogo_ens")
    regenerado = generador.construir(xml)
    regenerado["source"]["generated_on"] = catalogo["source"]["generated_on"]
    assert regenerado == catalogo


# Huella del contenido (medidas y grupos) de cada versión publicada. Si el contenido
# cambia sin subir CATALOG_VERSION, esta prueba falla.
CONTENIDO_POR_VERSION = {"1.0.0": "4b32ecf3716e98f83dd1ea8d83202a894216bedcc4a4aa0455e833f72fc9eca1"}


def test_cada_cambio_de_contenido_exige_una_version_nueva(catalogo):
    contenido = json.dumps([catalogo["groups"], catalogo["measures"]], ensure_ascii=False, sort_keys=True)
    huella = hashlib.sha256(contenido.encode("utf-8")).hexdigest()
    assert CONTENIDO_POR_VERSION.get(catalogo["catalog_version"]) == huella, (
        "El contenido del catálogo ha cambiado: sube CATALOG_VERSION en el generador y añade aquí su huella."
    )


def test_el_catalogo_declara_el_xml_del_que_se_genero(catalogo):
    assert catalogo["source"]["type"] == "boe"
    assert catalogo["source"]["xml_sha256"] == FIXTURE_SHA256


def test_ningun_texto_del_catalogo_arrastra_lineas_de_aplicacion(catalogo):
    """Regresión: el BOE escribe las líneas «Nivel BAJO: ...» de mp.info.6 sin encabezado y
    el generador las pegó al texto del último requisito."""
    textos = []
    for m in catalogo["measures"]:
        textos += [r["text"] for r in m["requirements"]]
        textos += [i["text"] for rf in m["reinforcements"] for i in rf["items"]]
    contaminados = [t[:60] for t in textos if "Nivel BAJO" in t or "Categoría BÁSICA" in t]
    assert contaminados == []


# ---------------------------------------------------------------- el verificador detecta errores


def _cambiar_nivel(cat):
    _medida(cat, "op.pl.1")["levels"]["low"]["raw"] = "n.a."


def _cambiar_applies(cat):
    m = _medida(cat, "op.pl.5")
    m["levels"]["medium"]["applies"] = not m["levels"]["medium"]["applies"]


def _cambiar_nombre(cat):
    _medida(cat, "org.1")["name"] = "Política de seguridad (modificada)"


def _quitar_medida(cat):
    cat["measures"] = [m for m in cat["measures"] if m["code"] != "mp.eq.2"]


def _quitar_medida_intermedia(cat):
    cat["measures"] = [m for m in cat["measures"] if m["code"] != "op.acc.3"]


def _medida_inventada(cat):
    nueva = copy.deepcopy(_medida(cat, "org.1"))
    nueva["code"] = "org.9"
    cat["measures"].append(nueva)


def _duplicar_medida(cat):
    cat["measures"].append(copy.deepcopy(_medida(cat, "org.2")))


def _vaciar_requisito(cat):
    _medida(cat, "op.exp.1")["requirements"][0]["text"] = ""


def _alterar_texto(cat):
    r = _medida(cat, "op.acc.5")["requirements"][2]
    r["text"] = r["text"].replace("control exclusivo", "control compartido")


def _arrastrar_linea_de_aplicacion(cat):
    r = _medida(cat, "mp.info.6")["reinforcements"][1]["items"][0]
    r["text"] += "\n– Nivel BAJO: mp.info.6."


def _quitar_refuerzo(cat):
    _medida(cat, "op.acc.5")["reinforcements"].pop()


def _renombrar_refuerzo(cat):
    _medida(cat, "op.acc.5")["reinforcements"][0]["name"] = "Otro nombre"


def _cambiar_dimensiones(cat):
    _medida(cat, "op.cont.1")["dimensions"] = ["C"]


def _cambiar_grupo(cat):
    _medida(cat, "op.pl.1")["group"] = "mp"


def _cambiar_codigo_de_item(cat):
    _medida(cat, "org.1")["requirements"][0]["code"] = "org.1.9"


def _quitar_requisito(cat):
    _medida(cat, "org.4")["requirements"].pop()


@pytest.mark.parametrize(
    ("estropear", "fragmento_del_campo"),
    [
        (_cambiar_nivel, "aplicabilidad (low)"),
        (_cambiar_applies, "applies derivado (medium)"),
        (_cambiar_nombre, "nombre"),
        (_quitar_medida, "medida ausente en el catálogo"),
        (_quitar_medida_intermedia, "huecos en la numeración de medidas (catálogo)"),
        (_medida_inventada, "medida sobrante en el catálogo"),
        (_duplicar_medida, "código duplicado"),
        (_vaciar_requisito, "texto vacío"),
        (_alterar_texto, "texto"),
        (_arrastrar_linea_de_aplicacion, "texto"),
        (_quitar_refuerzo, "refuerzos (códigos)"),
        (_renombrar_refuerzo, "nombre"),
        (_cambiar_dimensiones, "dimensiones"),
        (_cambiar_grupo, "grupo"),
        (_cambiar_codigo_de_item, "códigos de ítem"),
        (_quitar_requisito, "códigos de ítem"),
    ],
)
def test_el_verificador_detecta_cada_tipo_de_error(verificador, xml, catalogo, estropear, fragmento_del_campo):
    estropear(catalogo)
    h = _verificar(verificador, xml, catalogo)
    campos = [d["campo"] for d in h.diferencias]
    assert any(fragmento_del_campo in c for c in campos), campos


def test_un_recuento_distinto_del_publicado_se_reporta(verificador, xml, catalogo):
    _quitar_medida(catalogo)
    campos = [d["campo"] for d in _verificar(verificador, xml, catalogo).diferencias]
    assert any("recuento medidas" in c for c in campos)


# ---------------------------------------------------------------- línea de órdenes


def _ejecutar(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(SCRIPT_VERIFICADOR), *args], capture_output=True, text=True, encoding="utf-8")


def test_el_script_sale_con_0_y_escribe_el_informe_si_coincide(tmp_path):
    r = _ejecutar("--xml", str(FIXTURE), "--salida", str(tmp_path))
    assert r.returncode == 0, r.stdout + r.stderr
    informe = json.loads((tmp_path / "informe.json").read_text(encoding="utf-8"))
    assert informe["ok"] is True
    assert informe["meta"]["sha256"] == FIXTURE_SHA256
    assert (tmp_path / "informe.md").read_text(encoding="utf-8").startswith("# Verificación del catálogo ENS")


def test_el_script_sale_con_1_si_hay_diferencias(tmp_path, catalogo):
    _cambiar_nombre(catalogo)
    estropeado = tmp_path / "catalogo.json"
    estropeado.write_text(json.dumps(catalogo, ensure_ascii=False), encoding="utf-8")
    r = _ejecutar("--xml", str(FIXTURE), "--catalogo", str(estropeado), "--salida", str(tmp_path / "salida"))
    assert r.returncode == 1
    informe = json.loads((tmp_path / "salida" / "informe.json").read_text(encoding="utf-8"))
    assert informe["ok"] is False and informe["diferencias"]


def test_el_script_sale_con_2_si_no_puede_leer_el_xml(tmp_path):
    r = _ejecutar("--xml", str(tmp_path / "no-existe.xml"), "--salida", str(tmp_path))
    assert r.returncode == 2
