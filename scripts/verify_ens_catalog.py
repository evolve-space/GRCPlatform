#!/usr/bin/env python3
"""Verifica de forma reproducible el catálogo ENS versionado contra el texto oficial del BOE.

Fuente oficial: Real Decreto 311/2022 (BOE-A-2022-7191), Anexo II, Medidas de Seguridad.

Este verificador NO reutiliza el generador del catálogo: extrae sus propios valores
esperados del XML y los compara medida a medida con ``backend/app/data/ens_rd311_2022.json``.
Para cada medida cruza además tres lugares distintos del propio BOE (tabla resumen del
anexo, tabla de la propia medida y líneas de «Aplicación de la medida»); las diferencias
entre ellos se reportan como avisos, porque son inconsistencias del BOE y no del catálogo.

Uso:
    python scripts/verify_ens_catalog.py                          # descarga el XML del BOE
    python scripts/verify_ens_catalog.py --xml fichero.xml        # sin red (p. ej. el fixture de tests)
    python scripts/verify_ens_catalog.py --salida informe/        # carpeta del informe

Código de salida: 0 si no hay diferencias, 1 si las hay, 2 si no se pudo obtener el XML.
Solo usa la biblioteca estándar.
"""

import argparse
import hashlib
import json
import re
import sys
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from xml.etree import ElementTree as ET

BOE_ID = "BOE-A-2022-7191"
BOE_XML_URL = f"https://www.boe.es/diario_boe/xml.php?id={BOE_ID}"
RAIZ = Path(__file__).resolve().parent.parent
CATALOGO_POR_DEFECTO = RAIZ / "backend" / "app" / "data" / "ens_rd311_2022.json"
FIXTURE_POR_DEFECTO = RAIZ / "backend" / "tests" / "fixtures" / "boe_rd311_2022.xml"

# Cifras que se han publicado en el informe del proyecto: el verificador comprueba
# que catálogo y BOE las respetan, para que no se desactualicen en silencio.
DECLARADO = {"medidas": 73, "requisitos": 208, "refuerzos": 133, "org": 4, "op": 33, "mp": 36}

NIVELES = ("low", "medium", "high")
_NIVEL_TEXTO = {"BÁSICA": "low", "BAJO": "low", "MEDIA": "medium", "MEDIO": "medium", "ALTA": "high", "ALTO": "high"}
_SECCION_A_GRUPO = {"Marco organizativo": "org", "Marco operacional": "op", "Medidas de protección": "mp"}

CABECERA_MEDIDA = re.compile(r"^\d+(?:\.\d+)+\s+(.+?)\s+\[((?:org\.\d+|(?:op|mp)\.[a-z]+\.\d+))\]\.?$")
CABECERA_GRUPO = re.compile(r"^\d+(?:\.\d+)+\s+.+\[(?:org|op|mp)(?:\.[a-z]+)?\]\.?$")
SECCION = re.compile(r"^\d+\.\s+(Marco organizativo|Marco operacional|Medidas de protección)\b")
ITEM = re.compile(r"^(?:[–-]\s*)?\[([^\]]+)\]\.?\s*(.*)$", re.S)
REFUERZO = re.compile(r"^Refuerzo\s+R(\d+)\s*[-–]?\s*(.*?)\.?$")
LINEA_APLICACION = re.compile(r"^(?:[–-]\s*)?(Categoría|Nivel)\s+(\w+):\s*(.*?)\.?$")
CODIGO_MEDIDA = re.compile(r"^(?:org\.\d+|(?:op|mp)\.[a-z]+\.\d+)$")


# ------------------------------------------------------------------ utilidades


def colapsar(texto: str) -> str:
    return " ".join(texto.split())


def sin_espacios(texto: str) -> str:
    return re.sub(r"\s+", "", texto)


def normalizar_nombre(nombre: str) -> str:
    palabras = re.sub(r"\s*/\s*", " ", nombre.lower()).split()
    return " ".join(p for p in palabras if p not in {"el", "la", "los", "las"})


def texto_de(elemento) -> str:
    return colapsar("".join(elemento.itertext()))


def interpretar_celda(bruto: str) -> dict:
    """Mismo criterio que documenta el catálogo: n.a., aplica o aplica más refuerzos (fijos u opcionales)."""
    bruto = colapsar(bruto)
    if bruto == "n.a.":
        return {"applies": False, "reinforcements": [], "reinforcement_choices": []}
    opciones = [re.findall(r"R\d+", g) for g in re.findall(r"\[([^\]]+)\]", bruto)]
    fijos = re.findall(r"R\d+", re.sub(r"\[[^\]]+\]", "", bruto))
    return {"applies": True, "reinforcements": fijos, "reinforcement_choices": opciones}


def celda_desde_linea_de_aplicacion(descripcion: str, codigo: str) -> str:
    """«op.pl.1 + R1» -> «+ R1»; «org.1» -> «aplica»; «n.a.» -> «n.a.»."""
    descripcion = colapsar(descripcion)
    if "n.a." in descripcion or descripcion.lower().startswith("no aplica"):
        return "n.a."
    resto = descripcion.replace(codigo, "", 1).strip()
    return "aplica" if not resto else resto


# ------------------------------------------------------------------ extracción desde el BOE


def tokens_del_anexo_ii(raiz) -> list[tuple]:
    tokens = []
    for hijo in raiz.find("texto"):
        if hijo.tag == "p":
            tokens.append(("p", hijo.attrib.get("class", ""), texto_de(hijo)))
        elif hijo.tag == "table":
            filas = [[texto_de(c) for c in tr if c.tag in ("td", "th")] for tr in hijo.iter("tr")]
            tokens.append(("t", "", filas))
    inicio = next(i for i, t in enumerate(tokens) if t[0] == "p" and t[1] == "anexo_num" and t[2] == "ANEXO II")
    fin = next(i for i, t in enumerate(tokens) if t[0] == "p" and t[1] == "anexo_num" and t[2] == "ANEXO III")
    return tokens[inicio:fin]


def extraer_esperado(raiz) -> dict:
    """Valores esperados, extraídos solo del XML."""
    tokens = tokens_del_anexo_ii(raiz)

    resumen: dict[str, dict] = {}
    for t in tokens:
        if t[0] == "t" and any(f and f[0] == "org.1" for f in t[2]):
            for fila in t[2]:
                if len(fila) == 6 and CODIGO_MEDIDA.match(fila[0]):
                    resumen[fila[0]] = {"nombre": fila[1], "criterio": fila[2], "celdas": dict(zip(NIVELES, fila[3:6]))}
            break

    medidas: dict[str, dict] = {}
    seccion = None
    actual = None
    modo = None
    ultimo = None
    for t in tokens:
        if t[0] == "p" and t[1] == "centro_cursiva":
            m = SECCION.match(t[2])
            seccion = _SECCION_A_GRUPO[m.group(1)] if m else None
            actual = None
            continue
        if t[0] == "p" and t[1] in ("parrafo_2", "parrafo"):
            cab = CABECERA_MEDIDA.match(t[2])
            if cab:
                actual = {
                    "codigo": cab.group(2), "nombre_detalle": cab.group(1), "grupo_seccion": seccion,
                    "dimensiones": None, "celdas_detalle": {}, "aplicacion": {},
                    "requisitos": [], "refuerzos": {},
                }
                medidas[actual["codigo"]] = actual
                modo, ultimo = None, None
                continue
            if CABECERA_GRUPO.match(t[2]):
                actual = None
                continue
        if actual is None:
            continue
        if t[0] == "t":
            filas = t[2]
            if filas and filas[0] and filas[0][0] == "dimensiones":
                actual["dimensiones"] = filas[0][1]
                ultima = filas[-1]
                celdas = ultima[-3:]
                actual["celdas_detalle"] = dict(zip(NIVELES, celdas))
            continue
        cuerpo = t[2]
        if re.match(r"^Requisitos\b.*\.$", cuerpo):
            modo, ultimo = "req", None
            continue
        ref = REFUERZO.match(cuerpo)
        if ref and cuerpo.startswith("Refuerzo"):
            codigo_ref = f"R{ref.group(1)}"
            actual["refuerzos"][codigo_ref] = {"nombre": ref.group(2).strip(), "items": []}
            modo, ultimo = codigo_ref, None
            continue
        if cuerpo.startswith("Aplicación de la medida"):
            modo, ultimo = "apl", None
            continue
        # Las líneas de aplicación pueden ir sin guion (op.acc.4) o sin el encabezado
        # «Aplicación de la medida» (mp.info.6): se reconocen por su forma.
        lin = LINEA_APLICACION.match(cuerpo)
        if lin and lin.group(2) in _NIVEL_TEXTO:
            modo, ultimo = "apl", None
            actual["aplicacion"][_NIVEL_TEXTO[lin.group(2)]] = celda_desde_linea_de_aplicacion(lin.group(3), actual["codigo"])
            continue
        if modo == "apl":
            continue
        if modo is None:
            continue
        destino = actual["requisitos"] if modo == "req" else actual["refuerzos"][modo]["items"]
        item = ITEM.match(cuerpo)
        if item:
            ultimo = {"codigo": item.group(1).strip().rstrip("."), "texto": item.group(2).strip()}
            destino.append(ultimo)
        elif ultimo is not None:
            ultimo["texto"] += "\n" + cuerpo

    fecha = raiz.attrib.get("fecha_actualizacion", "")
    return {"resumen": resumen, "medidas": medidas, "fecha_actualizacion_boe": fecha}


# ------------------------------------------------------------------ comparación


class Hallazgos:
    def __init__(self) -> None:
        self.diferencias: list[dict] = []
        self.avisos: list[dict] = []
        self.comprobaciones: list[tuple[str, str]] = []

    def diferencia(self, medida, campo, boe, catalogo, detalle=""):
        self.diferencias.append({"medida": medida, "campo": campo, "boe": boe, "catalogo": catalogo, "detalle": detalle})

    def aviso(self, medida, campo, boe, otro, detalle=""):
        self.avisos.append({"medida": medida, "campo": campo, "boe": boe, "catalogo": otro, "detalle": detalle})


def _numero(codigo: str) -> int:
    return int(codigo.rsplit(".", 1)[1])


def _subgrupo(codigo: str) -> str:
    partes = codigo.split(".")
    return "org" if partes[0] == "org" else ".".join(partes[:2])


def _huecos(numeros: list[int]) -> list[int]:
    return [n for n in range(1, max(numeros) + 1) if n not in set(numeros)] if numeros else []


def contar(catalogo: dict) -> dict:
    medidas = catalogo["measures"]
    return {
        "medidas": len(medidas),
        "requisitos": sum(len(m["requirements"]) for m in medidas),
        "refuerzos": sum(len(m["reinforcements"]) for m in medidas),
        **{g: sum(1 for m in medidas if m["group"] == g) for g in ("org", "op", "mp")},
    }


def contar_boe(esperado: dict) -> dict:
    ms = esperado["medidas"].values()
    return {
        "medidas": len(esperado["medidas"]),
        "requisitos": sum(len(m["requisitos"]) for m in ms),
        "refuerzos": sum(len(m["refuerzos"]) for m in ms),
        **{g: sum(1 for m in ms if m["codigo"].split(".")[0] == g) for g in ("org", "op", "mp")},
    }


def comparar(esperado: dict, catalogo: dict) -> Hallazgos:
    h = Hallazgos()
    boe = esperado["medidas"]
    cat_lista = catalogo["measures"]

    # ---- identificadores, duplicados y presencia
    codigos_cat = [m["code"] for m in cat_lista]
    duplicados = sorted({c for c in codigos_cat if codigos_cat.count(c) > 1})
    for c in duplicados:
        h.diferencia(c, "código duplicado", "único", f"{codigos_cat.count(c)} veces")
    cat = {m["code"]: m for m in cat_lista}
    for c in sorted(set(boe) - set(cat)):
        h.diferencia(c, "medida ausente en el catálogo", "presente", "ausente")
    for c in sorted(set(cat) - set(boe)):
        h.diferencia(c, "medida sobrante en el catálogo", "ausente", "presente")
    h.comprobaciones.append(("Identificadores: mismas medidas en BOE y catálogo", "OK" if set(boe) == set(cat) else "FALLO"))

    # ---- recuentos
    cb, cc = contar_boe(esperado), contar(catalogo)
    for clave in DECLARADO:
        if cb[clave] != DECLARADO[clave]:
            h.diferencia("(global)", f"recuento {clave} del BOE frente al declarado", DECLARADO[clave], cb[clave],
                         "el BOE ha cambiado respecto a las cifras publicadas o el extractor no las reproduce")
        if cc[clave] != DECLARADO[clave]:
            h.diferencia("(global)", f"recuento {clave} del catálogo frente al declarado", DECLARADO[clave], cc[clave])
        if cb[clave] != cc[clave]:
            h.diferencia("(global)", f"recuento {clave}: BOE frente a catálogo", cb[clave], cc[clave])

    # ---- tabla resumen frente a catálogo
    for c, fila in esperado["resumen"].items():
        if c not in cat:
            continue
        m = cat[c]
        if colapsar(m["name"]) != fila["nombre"]:
            h.diferencia(c, "nombre", fila["nombre"], m["name"])
        for nivel in NIVELES:
            bruto = colapsar(m["levels"][nivel]["raw"])
            if sin_espacios(bruto) != sin_espacios(fila["celdas"][nivel]):
                h.diferencia(c, f"aplicabilidad ({nivel})", fila["celdas"][nivel], bruto)
            esperado_celda = interpretar_celda(fila["celdas"][nivel])
            for campo, clave in (("applies", "applies"), ("reinforcements", "reinforcements"), ("reinforcement_choices", "reinforcement_choices")):
                if m["levels"][nivel][campo] != esperado_celda[clave]:
                    h.diferencia(c, f"{campo} derivado ({nivel})", esperado_celda[clave], m["levels"][nivel][campo])
        criterio = fila["criterio"]
        dims_esperadas = [] if criterio == "Categoría" else criterio.split()
        por = "category" if criterio == "Categoría" else "dimensions"
        if m["applies_by"] != por:
            h.diferencia(c, "criterio de aplicación", por, m["applies_by"])
        if m["dimensions"] != dims_esperadas:
            h.diferencia(c, "dimensiones", dims_esperadas, m["dimensions"])

    # ---- cada medida frente a su propio detalle
    for c, b in boe.items():
        if c not in cat:
            continue
        m = cat[c]
        prefijo = c.split(".")[0]
        if m["group"] != prefijo:
            h.diferencia(c, "grupo frente al prefijo del código", prefijo, m["group"])
        if b["grupo_seccion"] != m["group"]:
            h.diferencia(c, "grupo (marco) según el apartado del BOE", b["grupo_seccion"], m["group"])
        if m["subgroup"] != _subgrupo(c):
            h.diferencia(c, "subgrupo", _subgrupo(c), m["subgroup"])
        resumen = esperado["resumen"].get(c)
        if resumen and normalizar_nombre(resumen["nombre"]) != normalizar_nombre(b["nombre_detalle"]):
            h.aviso(c, "nombre: tabla resumen frente a título de la medida", resumen["nombre"], b["nombre_detalle"],
                    "inconsistencia interna del BOE")
        # dimensiones según la tabla propia de la medida
        dims_detalle = [] if b["dimensiones"] == "Todas" else (b["dimensiones"] or "").split()
        if m["dimensions"] != dims_detalle:
            h.diferencia(c, "dimensiones según la tabla de la medida", dims_detalle, m["dimensions"])
        # aplicabilidad según tabla de la medida y líneas de aplicación (tres fuentes)
        for nivel in NIVELES:
            catalogo_raw = sin_espacios(m["levels"][nivel]["raw"])
            if b["celdas_detalle"].get(nivel) is not None and sin_espacios(b["celdas_detalle"][nivel]) != catalogo_raw:
                h.aviso(c, f"aplicabilidad ({nivel}): tabla resumen frente a tabla de la medida",
                        b["celdas_detalle"][nivel], m["levels"][nivel]["raw"], "inconsistencia interna del BOE")
            if nivel in b["aplicacion"] and sin_espacios(b["aplicacion"][nivel]) != catalogo_raw:
                h.aviso(c, f"aplicabilidad ({nivel}): líneas de «Aplicación de la medida»",
                        b["aplicacion"][nivel], m["levels"][nivel]["raw"], "inconsistencia interna del BOE")
        if not b["aplicacion"]:
            h.aviso(c, "sin líneas de «Aplicación de la medida»", "ausentes", "-", "el BOE no las incluye para esta medida")
        # refuerzos
        if set(m_refs := {r["code"] for r in m["reinforcements"]}) != set(b["refuerzos"]):
            h.diferencia(c, "refuerzos (códigos)", sorted(b["refuerzos"]), sorted(m_refs))
        for r in m["reinforcements"]:
            br = b["refuerzos"].get(r["code"])
            if br is None:
                continue
            if colapsar(r["name"]) != colapsar(br["nombre"]):
                h.diferencia(c, f"refuerzo {r['code']}: nombre", br["nombre"], r["name"])
            _comparar_items(h, c, f"refuerzo {r['code']}", br["items"], r["items"])
        # requisitos
        _comparar_items(h, c, "requisitos", b["requisitos"], m["requirements"])

    # ---- huecos en la numeración (medidas)
    for etiqueta, medidas in (("catálogo", cat), ("BOE", boe)):
        por_subgrupo: dict[str, list[int]] = {}
        for c in medidas:
            por_subgrupo.setdefault(_subgrupo(c), []).append(_numero(c))
        for sub, nums in sorted(por_subgrupo.items()):
            huecos = _huecos(nums)
            if huecos:
                (h.diferencia if etiqueta == "catálogo" else h.aviso)(
                    f"{sub}.*", f"huecos en la numeración de medidas ({etiqueta})", "contigua", f"faltan {huecos}")
    h.comprobaciones.append(("Medidas: sin duplicados ni huecos en la numeración", "OK" if not any(
        d["campo"].startswith(("huecos en la numeración de medidas (catálogo", "código duplicado")) for d in h.diferencias) else "FALLO"))

    # ---- textos vacíos en el catálogo
    for m in cat_lista:
        if not colapsar(m["name"]):
            h.diferencia(m["code"], "nombre vacío", "texto", "vacío")
        for r in m["requirements"]:
            if not colapsar(r["text"]):
                h.diferencia(m["code"], f"requisito {r['code']}: texto vacío", "texto", "vacío")
        for rf in m["reinforcements"]:
            if not colapsar(rf["name"]):
                h.diferencia(m["code"], f"refuerzo {rf['code']}: nombre vacío", "texto", "vacío")
            for it in rf["items"]:
                if not colapsar(it["text"]):
                    h.diferencia(m["code"], f"refuerzo {rf['code']} {it['code']}: texto vacío", "texto", "vacío")
    h.comprobaciones.append(("Textos: ninguno vacío", "OK" if not any("vacío" in d["campo"] for d in h.diferencias) else "FALLO"))
    h.comprobaciones.append(("Contenido: todos los campos coinciden con el BOE", "OK" if not h.diferencias else "FALLO"))
    return h


def _comparar_items(h: Hallazgos, medida: str, etiqueta: str, boe_items: list[dict], cat_items: list[dict]) -> None:
    codigos_boe = [i["codigo"] for i in boe_items]
    codigos_cat = [i["code"] for i in cat_items]
    duplicados = sorted({c for c in codigos_cat if codigos_cat.count(c) > 1})
    for c in duplicados:
        h.diferencia(medida, f"{etiqueta}: código de ítem duplicado", "único", c)
    if codigos_boe != codigos_cat:
        h.diferencia(medida, f"{etiqueta}: códigos de ítem", codigos_boe, codigos_cat)
    mapa_cat = {i["code"]: i["text"] for i in cat_items}
    for i in boe_items:
        if i["codigo"] in mapa_cat and colapsar(i["texto"]) != colapsar(mapa_cat[i["codigo"]]):
            h.diferencia(medida, f"{etiqueta} {i['codigo']}: texto", colapsar(i["texto"])[:160], colapsar(mapa_cat[i["codigo"]])[:160])
    for i in boe_items:
        if not colapsar(i["texto"]):
            h.aviso(medida, f"{etiqueta} {i['codigo']}: texto vacío en el BOE", "vacío", "-", "extracción o BOE")


# ------------------------------------------------------------------ informe


def informe_markdown(meta: dict, esperado: dict, catalogo: dict, h: Hallazgos) -> str:
    cb, cc = contar_boe(esperado), contar(catalogo)
    estado = "CORRECTO: el catálogo coincide con el BOE" if not h.diferencias else f"DIFERENCIAS: {len(h.diferencias)}"
    f = []
    f.append("# Verificación del catálogo ENS frente al BOE\n")
    f.append(f"**Resultado: {estado}**\n")
    f.append("## Fuente\n")
    f.append("| Dato | Valor |\n|---|---|")
    f.append(f"| Norma | Real Decreto 311/2022, Anexo II ({BOE_ID}) |")
    f.append(f"| Origen del XML | {meta['origen']} |")
    f.append(f"| SHA-256 del XML | `{meta['sha256']}` |")
    f.append(f"| Última actualización del BOE (campo `fecha_actualizacion`) | {meta['fecha_actualizacion_boe']} |")
    f.append(f"| Catálogo verificado | `{meta['catalogo']}` |")
    f.append(f"| Versión del catálogo | {catalogo.get('catalog_version', '(sin versión)')} |")
    f.append(f"| Origen declarado por el catálogo | actualización BOE {catalogo['source'].get('boe_updated', '?')}, generado el {catalogo['source'].get('generated_on', '?')} |")
    f.append(f"| Verificado el | {meta['fecha']} |\n")
    f.append("## Recuentos\n")
    f.append("| Concepto | Declarado | BOE | Catálogo | Estado |\n|---|---|---|---|---|")
    nombres = {"medidas": "Medidas", "requisitos": "Requisitos (ítems)", "refuerzos": "Refuerzos", "org": "Marco organizativo", "op": "Marco operacional", "mp": "Medidas de protección"}
    for clave, nombre in nombres.items():
        ok = DECLARADO[clave] == cb[clave] == cc[clave]
        f.append(f"| {nombre} | {DECLARADO[clave]} | {cb[clave]} | {cc[clave]} | {'OK' if ok else 'FALLO'} |")
    f.append("\n## Comprobaciones\n")
    f.append("| Comprobación | Estado |\n|---|---|")
    for nombre, ok in h.comprobaciones:
        f.append(f"| {nombre} | {ok} |")
    f.append(f"\n## Diferencias entre el catálogo y el BOE ({len(h.diferencias)})\n")
    if h.diferencias:
        f.append("| Medida | Campo | BOE | Catálogo | Detalle |\n|---|---|---|---|---|")
        for d in h.diferencias:
            f.append(f"| {d['medida']} | {d['campo']} | {_celda(d['boe'])} | {_celda(d['catalogo'])} | {d['detalle']} |")
    else:
        f.append("Ninguna.")
    f.append(f"\n## Avisos: inconsistencias internas del BOE u observaciones ({len(h.avisos)})\n")
    if h.avisos:
        f.append("Estos avisos NO indican un error del catálogo: son lugares del propio BOE que no coinciden entre sí o casos que conviene conocer.\n")
        f.append("| Medida | Campo | Valor A | Valor B | Detalle |\n|---|---|---|---|---|")
        for d in h.avisos:
            f.append(f"| {d['medida']} | {d['campo']} | {_celda(d['boe'])} | {_celda(d['catalogo'])} | {d['detalle']} |")
    else:
        f.append("Ninguno.")
    return "\n".join(f) + "\n"


def _celda(valor) -> str:
    texto = valor if isinstance(valor, str) else json.dumps(valor, ensure_ascii=False)
    return texto.replace("|", "\\|").replace("\n", " ")


# ------------------------------------------------------------------ programa


def obtener_xml(ruta: Path | None) -> tuple[bytes, str]:
    if ruta is not None:
        return ruta.read_bytes(), f"fichero local `{ruta.name}`"
    with urllib.request.urlopen(BOE_XML_URL, timeout=60) as respuesta:
        return respuesta.read(), BOE_XML_URL


def verificar(xml: bytes, catalogo: dict) -> tuple[dict, Hallazgos]:
    esperado = extraer_esperado(ET.fromstring(xml))
    return esperado, comparar(esperado, catalogo)


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="Verifica el catálogo ENS contra el BOE.")
    parser.add_argument("--xml", type=Path, help="XML del BOE ya descargado (sin red)")
    parser.add_argument("--catalogo", type=Path, default=CATALOGO_POR_DEFECTO)
    parser.add_argument("--salida", type=Path, default=Path("ens-verification-report"))
    parser.add_argument("--fixture", type=Path, default=FIXTURE_POR_DEFECTO,
                        help="XML versionado en el repositorio: si se descarga del BOE y difiere, se avisa")
    args = parser.parse_args(argv)

    try:
        xml, origen = obtener_xml(args.xml)
    except OSError as exc:
        print(f"No se pudo obtener el XML del BOE: {exc}", file=sys.stderr)
        return 2
    catalogo = json.loads(args.catalogo.read_text(encoding="utf-8"))
    esperado, h = verificar(xml, catalogo)

    sha = hashlib.sha256(xml).hexdigest()
    sha_catalogo = catalogo.get("source", {}).get("xml_sha256")
    if sha_catalogo != sha:
        h.aviso("(global)", "el catálogo declara haberse generado desde otro XML", sha, sha_catalogo,
                "el BOE ha republicado el texto o hay que regenerar el catálogo")
    if args.xml is None and args.fixture.exists():
        sha_fixture = hashlib.sha256(args.fixture.read_bytes()).hexdigest()
        if sha_fixture != sha:
            h.aviso("(global)", "el XML del BOE ha cambiado respecto al fixture versionado", sha_fixture, sha,
                    "actualiza el fixture y regenera el catálogo si procede")
    meta = {
        "origen": origen, "sha256": sha, "fecha_actualizacion_boe": esperado["fecha_actualizacion_boe"],
        "catalogo": str(args.catalogo.relative_to(RAIZ)) if args.catalogo.is_relative_to(RAIZ) else str(args.catalogo),
        "fecha": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
    }
    args.salida.mkdir(parents=True, exist_ok=True)
    (args.salida / "informe.md").write_text(informe_markdown(meta, esperado, catalogo, h), encoding="utf-8")
    (args.salida / "informe.json").write_text(
        json.dumps({"meta": meta, "ok": not h.diferencias, "recuentos_boe": contar_boe(esperado), "recuentos_catalogo": contar(catalogo),
                    "declarado": DECLARADO, "diferencias": h.diferencias, "avisos": h.avisos, "comprobaciones": h.comprobaciones},
                   ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    print(f"SHA-256 del XML: {sha}")
    print(f"Medidas BOE/catálogo: {contar_boe(esperado)['medidas']}/{contar(catalogo)['medidas']} | "
          f"diferencias: {len(h.diferencias)} | avisos: {len(h.avisos)}")
    print(f"Informe: {args.salida / 'informe.md'}")
    return 0 if not h.diferencias else 1


if __name__ == "__main__":
    raise SystemExit(main())
