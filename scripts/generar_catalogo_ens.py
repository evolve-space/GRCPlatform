#!/usr/bin/env python3
"""Genera el catálogo de medidas del ENS a partir del texto oficial del BOE.

Fuente: Real Decreto 311/2022, de 3 de mayo, por el que se regula el Esquema
Nacional de Seguridad (BOE-A-2022-7191), Anexo II. El texto de las
disposiciones legales es información pública oficial.

Uso:
    python scripts/generar_catalogo_ens.py                 # descarga del BOE
    python scripts/generar_catalogo_ens.py ruta/boe.xml    # desde un XML local

Escribe backend/app/data/ens_rd311_2022.json. El script falla (no genera un
catálogo parcial) si detecta incoherencias entre la tabla resumen del anexo y
la descripción detallada de cada medida.
"""

import hashlib
import json
import re
import sys
import urllib.request
from datetime import date
from pathlib import Path
from xml.etree import ElementTree as ET

BOE_ID = "BOE-A-2022-7191"
BOE_XML_URL = f"https://www.boe.es/diario_boe/xml.php?id={BOE_ID}"
BOE_URL = f"https://www.boe.es/buscar/act.php?id={BOE_ID}"
DESTINO = Path(__file__).resolve().parent.parent / "backend" / "app" / "data" / "ens_rd311_2022.json"

# Versión semántica del catálogo. Súbela cada vez que cambie el contenido (ver docs/ens/catalogo.md):
# MAJOR: cambia la estructura o se añaden o quitan medidas; MINOR: el BOE cambia aplicabilidad,
# refuerzos o requisitos; PATCH: correcciones de extracción o de metadatos.
CATALOG_VERSION = "1.0.0"

CODIGO_MEDIDA = re.compile(r"^(?:org\.\d+|(?:op|mp)\.[a-z]+\.\d+)$")
CODIGO_GRUPO = re.compile(r"^(?:org|op|mp|(?:op|mp)\.[a-z]+)$")
CABECERA_MEDIDA = re.compile(r"^\d+(?:\.\d+)+\s+(.+?)\s+\[((?:org\.\d+|(?:op|mp)\.[a-z]+\.\d+))\]\.?$")
ITEM = re.compile(r"^(?:[–-]\s*)?\[([^\]]+)\]\.?\s*(.*)$", re.S)
LINEA_APLICACION = re.compile(r"^(?:[–-]\s*)?(?:Categoría|Nivel)\s+(?:BÁSICA|MEDIA|ALTA|BAJO|MEDIO|ALTO):")
REFUERZO = re.compile(r"^Refuerzo\s+R(\d+)\s*[-–]?\s*(.*?)\.?$")

GRUPOS = {
    "org": "Marco organizativo",
    "op": "Marco operacional",
    "mp": "Medidas de protección",
}


def normalizar_nombre(nombre: str) -> str:
    """Compara nombres ignorando mayúsculas, espacios y artículos: el BOE escribe
    algunos nombres de forma ligeramente distinta en la tabla resumen y en el detalle."""
    palabras = re.sub(r"\s*/\s*", " ", nombre.lower()).split()
    return " ".join(p for p in palabras if p not in {"el", "la", "los", "las"})


def texto(elemento) -> str:
    return " ".join("".join(elemento.itertext()).split())


def tokens_del_anexo_ii(raiz):
    tokens = []
    for hijo in raiz.find("texto"):
        if hijo.tag == "p":
            tokens.append(("p", hijo.attrib.get("class", ""), texto(hijo)))
        elif hijo.tag == "table":
            filas = [[texto(c) for c in tr if c.tag in ("td", "th")] for tr in hijo.iter("tr")]
            tokens.append(("t", "", filas))
    inicio = next(i for i, t in enumerate(tokens) if t[0] == "p" and t[1] == "anexo_num" and t[2] == "ANEXO II")
    fin = next(i for i, t in enumerate(tokens) if t[0] == "p" and t[1] == "anexo_num" and t[2] == "ANEXO III")
    return tokens[inicio:fin]


def interpretar_celda(bruto: str) -> dict:
    bruto = bruto.strip()
    if bruto == "n.a.":
        return {"applies": False, "raw": bruto, "reinforcements": [], "reinforcement_choices": []}
    opciones = [re.findall(r"R\d+", g) for g in re.findall(r"\[([^\]]+)\]", bruto)]
    sin_opciones = re.sub(r"\[[^\]]+\]", "", bruto)
    refuerzos = re.findall(r"R\d+", sin_opciones)
    if not (bruto == "aplica" or bruto.startswith("+")):
        raise ValueError(f"Celda de aplicabilidad no reconocida: {bruto!r}")
    return {"applies": True, "raw": bruto, "reinforcements": refuerzos, "reinforcement_choices": opciones}


def tabla_resumen(tokens):
    """Tabla resumen del apartado 2.4 del Anexo II: código, nombre, criterio y 3 niveles."""
    filas = next(t[2] for t in tokens if t[0] == "t" and any(f and f[0] == "org.1" for f in t[2]))
    grupos, medidas = {}, {}
    for fila in filas:
        if len(fila) < 2 or not CODIGO_GRUPO.match(fila[0]) and not CODIGO_MEDIDA.match(fila[0]):
            continue
        codigo, nombre = fila[0], fila[1]
        if CODIGO_MEDIDA.match(codigo):
            if len(fila) != 6:
                raise ValueError(f"Fila de medida con {len(fila)} columnas: {fila}")
            criterio = fila[2]
            medidas[codigo] = {
                "name": nombre,
                "criterion": criterio,
                "levels": {nivel: interpretar_celda(celda) for nivel, celda in zip(("low", "medium", "high"), fila[3:6])},
            }
        else:
            grupos[codigo] = nombre
    return grupos, medidas


def detalle_de_medidas(tokens):
    """Requisitos y refuerzos de cada medida, a partir de la descripción individual."""
    cabeceras = []
    for i, t in enumerate(tokens):
        if t[0] == "p" and t[1] in ("parrafo_2", "parrafo"):
            m = CABECERA_MEDIDA.match(t[2])
            if m:
                cabeceras.append((i, m.group(2), m.group(1)))
    detalle = {}
    for n, (inicio, codigo, nombre) in enumerate(cabeceras):
        fin = cabeceras[n + 1][0] if n + 1 < len(cabeceras) else len(tokens)
        modo = "previo"
        requisitos = {"intro": [], "items": []}
        refuerzos = []
        actual = requisitos
        ultimo_item = None
        dimensiones = None
        for t in tokens[inicio + 1 : fin]:
            if t[0] == "t":
                for fila in t[2]:
                    if len(fila) >= 2 and fila[0] == "dimensiones":
                        dimensiones = fila[1]
                continue
            clase, cuerpo = t[1], t[2]
            if clase == "centro_cursiva" or (clase in ("parrafo_2", "parrafo") and re.match(r"^\d+\.\d+(\.\d+)* .*\[[a-z.]+\]\.?$", cuerpo) and not CABECERA_MEDIDA.match(cuerpo)):
                break
            if re.match(r"^Requisitos\b.*\.$", cuerpo):
                modo, actual, ultimo_item = "req", requisitos, None
                continue
            m = REFUERZO.match(cuerpo)
            if m and cuerpo.startswith("Refuerzo"):
                refuerzo = {"code": f"R{m.group(1)}", "name": m.group(2).strip(), "intro": [], "items": []}
                refuerzos.append(refuerzo)
                modo, actual, ultimo_item = "ref", refuerzo, None
                continue
            if cuerpo.startswith("Aplicación de la medida") or LINEA_APLICACION.match(cuerpo):
                # El BOE a veces omite el encabezado (mp.info.6) o el guion (op.acc.4).
                modo = "aplicacion"
                continue
            if modo == "aplicacion" or modo == "previo":
                continue
            item = ITEM.match(cuerpo)
            if item:
                ultimo_item = {"code": item.group(1).strip().rstrip("."), "text": item.group(2).strip()}
                actual["items"].append(ultimo_item)
            elif ultimo_item is not None and re.match(r"^[a-z]\)\s", cuerpo):
                ultimo_item["text"] += "\n" + cuerpo
            elif ultimo_item is not None:
                ultimo_item["text"] += "\n" + cuerpo
            else:
                actual["intro"].append(cuerpo)
        detalle[codigo] = {
            "name": nombre,
            "dimensions_label": dimensiones,
            "requirements": requisitos,
            "reinforcements": refuerzos,
        }
    return detalle


def construir(xml: bytes):
    raiz = ET.fromstring(xml)
    tokens = tokens_del_anexo_ii(raiz)
    grupos, resumen = tabla_resumen(tokens)
    detalle = detalle_de_medidas(tokens)

    errores = []
    if set(resumen) != set(detalle):
        errores.append(f"Medidas distintas entre la tabla resumen y el detalle: {sorted(set(resumen) ^ set(detalle))}")

    medidas = []
    for codigo in resumen:
        if codigo not in detalle:
            continue
        r, d = resumen[codigo], detalle[codigo]
        if normalizar_nombre(r["name"]) != normalizar_nombre(d["name"]):
            errores.append(f"{codigo}: nombre distinto ({r['name']!r} / {d['name']!r})")
        criterio = r["criterion"]
        dimensiones = [] if criterio == "Categoría" else criterio.split()
        etiqueta = (d["dimensions_label"] or "").strip()
        if criterio == "Categoría" and etiqueta != "Todas":
            errores.append(f"{codigo}: la tabla resumen dice categoría pero el detalle dice {etiqueta!r}")
        if criterio != "Categoría" and etiqueta.split() != dimensiones:
            errores.append(f"{codigo}: dimensiones {dimensiones} frente a {etiqueta!r}")
        codigos_refuerzo = {x["code"] for x in d["reinforcements"]}
        usados = {ref for nivel in r["levels"].values() for ref in nivel["reinforcements"] + [x for g in nivel["reinforcement_choices"] for x in g]}
        if usados - codigos_refuerzo:
            errores.append(f"{codigo}: refuerzos usados sin descripción: {sorted(usados - codigos_refuerzo)}")
        if not d["requirements"]["items"]:
            errores.append(f"{codigo}: sin requisitos detallados")
        partes = codigo.split(".")
        subgrupo = ".".join(partes[:2]) if partes[0] != "org" else "org"
        medidas.append(
            {
                "code": codigo,
                "name": r["name"],
                "group": partes[0],
                "subgroup": subgrupo,
                "applies_by": "category" if criterio == "Categoría" else "dimensions",
                "dimensions": dimensiones,
                "levels": r["levels"],
                "requirements_intro": d["requirements"]["intro"],
                "requirements": d["requirements"]["items"],
                "reinforcements": d["reinforcements"],
            }
        )
    if errores:
        raise SystemExit("Incoherencias detectadas, no se genera el catálogo:\n  - " + "\n  - ".join(errores))

    fecha_boe = raiz.attrib.get("fecha_actualizacion", "")
    return {
        "catalog_version": CATALOG_VERSION,
        "source": {
            "type": "boe",
            "id": BOE_ID,
            "title": "Real Decreto 311/2022, de 3 de mayo, por el que se regula el Esquema Nacional de Seguridad. Anexo II, Medidas de Seguridad",
            "url": BOE_URL,
            "boe_updated": fecha_boe,
            "xml_sha256": hashlib.sha256(xml).hexdigest(),
            "generated_on": date.today().isoformat(),
            "generator": "scripts/generar_catalogo_ens.py",
        },
        "groups": [{"code": c, "name": n, "parent": c.split(".")[0] if "." in c else None} for c, n in grupos.items()],
        "measures": medidas,
    }


def main() -> None:
    if len(sys.argv) > 1:
        xml = Path(sys.argv[1]).read_bytes()
    else:
        with urllib.request.urlopen(BOE_XML_URL, timeout=60) as respuesta:
            xml = respuesta.read()
    catalogo = construir(xml)
    DESTINO.parent.mkdir(parents=True, exist_ok=True)
    DESTINO.write_text(json.dumps(catalogo, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    por_grupo = {}
    for m in catalogo["measures"]:
        por_grupo[m["group"]] = por_grupo.get(m["group"], 0) + 1
    print(f"Catálogo generado: {len(catalogo['measures'])} medidas {por_grupo} -> {DESTINO}")


if __name__ == "__main__":
    main()
