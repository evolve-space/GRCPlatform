"""Rechazo de contenido activo en documentos subidos como evidencia.

Las evidencias las descargan otras personas de la organización, así que no
basta con la firma inicial del fichero: un ``.docx`` o ``.xlsx`` es un ZIP que
puede llevar macros o ejecutables, y un PDF puede llevar JavaScript. Ante la
duda (fichero que no se puede analizar) se rechaza.

No sustituye al antivirus (``app.core.antivirus``): son dos barreras distintas.
"""

import zipfile
from io import BytesIO
from pathlib import PurePosixPath
from typing import Any
from xml.etree import ElementTree

from pypdf import PdfReader
from pypdf.generic import ArrayObject, DictionaryObject, IndirectObject

_PARTE_PRINCIPAL = {".docx": "word/document.xml", ".xlsx": "xl/workbook.xml"}
_MAXIMO_DE_ENTRADAS = 5_000
_MAXIMO_DESCOMPRIMIDO = 200 * 1024 * 1024
_MAXIMO_XML_REVISADO = 2 * 1024 * 1024
_EXTENSIONES_EJECUTABLES = frozenset(
    {".exe", ".dll", ".com", ".scr", ".msi", ".bat", ".cmd", ".ps1", ".vbs", ".js", ".jse", ".wsf",
     ".hta", ".jar", ".sh", ".lnk"}
)
_FIRMAS_EJECUTABLES = (b"MZ", b"\x7fELF")
# Relaciones externas que hacen que Office cargue contenido remoto al abrir.
_RELACIONES_EXTERNAS_PROHIBIDAS = ("/attachedtemplate", "/oleobject", "/frame", "/subdocument")

_CLAVES_PDF_PROHIBIDAS = ("/JS", "/JavaScript", "/Launch", "/XFA")
_ACCIONES_PDF_PROHIBIDAS = ("/JavaScript", "/Launch")
_MAXIMO_DE_OBJETOS_PDF = 100_000


class ContenidoNoPermitido(Exception):
    """El documento lleva contenido activo o no se puede analizar."""


def _leer_acotado(documento: zipfile.ZipFile, nombre: str) -> bytes:
    with documento.open(nombre) as entrada:
        datos = entrada.read(_MAXIMO_XML_REVISADO + 1)
    if len(datos) > _MAXIMO_XML_REVISADO:
        raise ContenidoNoPermitido("El documento tiene una estructura interna demasiado grande.")
    return datos


def _revisar_entrada(documento: zipfile.ZipFile, info: zipfile.ZipInfo) -> None:
    nombre = info.filename.lower()
    ruta = PurePosixPath(nombre)
    if info.flag_bits & 0x1:
        raise ContenidoNoPermitido("El documento contiene partes cifradas y no se puede revisar.")
    if "vbaproject" in ruta.name or "vbadata" in ruta.name or "macrosheets" in ruta.parts:
        raise ContenidoNoPermitido("El documento contiene macros.")
    if "activex" in ruta.parts or ("embeddings" in ruta.parts and ruta.suffix == ".bin"):
        raise ContenidoNoPermitido("El documento contiene objetos incrustados ejecutables.")
    if ruta.suffix in _EXTENSIONES_EJECUTABLES:
        raise ContenidoNoPermitido("El documento contiene ficheros ejecutables.")
    if info.is_dir():
        return
    with documento.open(info) as entrada:
        if entrada.read(4).startswith(_FIRMAS_EJECUTABLES):
            raise ContenidoNoPermitido("El documento contiene ficheros ejecutables.")


def _revisar_relaciones(documento: zipfile.ZipFile, nombre: str) -> None:
    datos = _leer_acotado(documento, nombre)
    if b"<!DOCTYPE" in datos or b"<!ENTITY" in datos:
        raise ContenidoNoPermitido("El documento contiene declaraciones XML no permitidas.")
    for relacion in ElementTree.fromstring(datos):
        externa = relacion.get("TargetMode", "").lower() == "external"
        if externa and relacion.get("Type", "").lower().endswith(_RELACIONES_EXTERNAS_PROHIBIDAS):
            raise ContenidoNoPermitido("El documento carga contenido externo al abrirse.")


def validar_ooxml(contenido: bytes, extension: str) -> None:
    """Comprueba que el ZIP es de verdad un documento de ese tipo y sin contenido activo."""
    try:
        with zipfile.ZipFile(BytesIO(contenido)) as documento:
            entradas = documento.infolist()
            if len(entradas) > _MAXIMO_DE_ENTRADAS or sum(e.file_size for e in entradas) > _MAXIMO_DESCOMPRIMIDO:
                raise ContenidoNoPermitido("El documento es demasiado grande al descomprimirse.")
            nombres = {e.filename for e in entradas}
            if "[Content_Types].xml" not in nombres or _PARTE_PRINCIPAL[extension] not in nombres:
                raise ContenidoNoPermitido("El contenido no corresponde a un documento de ese tipo.")
            tipos = _leer_acotado(documento, "[Content_Types].xml").lower()
            if b"macroenabled" in tipos or b"vbaproject" in tipos:
                raise ContenidoNoPermitido("El documento contiene macros.")
            for info in entradas:
                _revisar_entrada(documento, info)
                if info.filename.lower().endswith(".rels"):
                    _revisar_relaciones(documento, info.filename)
    except ContenidoNoPermitido:
        raise
    except Exception as exc:
        # Cualquier fallo al analizar un fichero ajeno es motivo de rechazo.
        raise ContenidoNoPermitido("No se ha podido analizar el documento; no se admite.") from exc


def _revisar_objeto_pdf(objeto: Any) -> None:
    """Recorre un objeto sin seguir referencias: cada objeto indirecto se visita aparte."""
    pendientes = [objeto]
    while pendientes:
        actual = pendientes.pop()
        if isinstance(actual, DictionaryObject):
            accion = actual.get("/S")
            if isinstance(accion, IndirectObject):
                accion = accion.get_object()
            if any(clave in actual for clave in _CLAVES_PDF_PROHIBIDAS) or accion in _ACCIONES_PDF_PROHIBIDAS:
                raise ContenidoNoPermitido("El PDF contiene JavaScript, formularios activos o acciones de ejecución.")
            pendientes.extend(dict.values(actual))
        elif isinstance(actual, ArrayObject):
            pendientes.extend(list.__iter__(actual))


def validar_pdf(contenido: bytes) -> None:
    try:
        lector = PdfReader(BytesIO(contenido), strict=False)
        if lector.is_encrypted:
            raise ContenidoNoPermitido("El PDF está cifrado y no se puede revisar.")
        objetos = {(numero, generacion) for generacion, tabla in lector.xref.items() for numero in tabla}
        objetos |= {(numero, 0) for numero in lector.xref_objStm}
        objetos = {(numero, generacion) for numero, generacion in objetos if numero > 0}
        if not objetos or len(objetos) > _MAXIMO_DE_OBJETOS_PDF:
            raise ContenidoNoPermitido("No se ha podido analizar el PDF; no se admite.")
        for numero, generacion in sorted(objetos):
            _revisar_objeto_pdf(lector.get_object(IndirectObject(numero, generacion, lector)))
    except ContenidoNoPermitido:
        raise
    except Exception as exc:
        raise ContenidoNoPermitido("No se ha podido analizar el PDF; no se admite.") from exc
