# Catálogo ENS: datos oficiales, criterios propios y versión

## Dos cosas distintas, en sitios distintos

| | Datos oficiales | Criterios propios |
|---|---|---|
| Marca | `source="boe"` | `source="interpretacion"` |
| Dónde está | `backend/app/data/ens_rd311_2022.json` | `backend/app/core/ens_interpretaciones.py` |
| Cómo se cambia | Solo regenerándolo desde el XML del BOE | Editando el módulo, con su justificación |
| Cómo se comprueba | `scripts/verify_ens_catalog.py` | Tests y contraste pendiente con las guías CCN-STIC |

**Del BOE** (RD 311/2022): las 73 medidas, sus nombres, requisitos y refuerzos; qué pide cada columna
BAJO/MEDIO/ALTO o BÁSICA/MEDIA/ALTA; las convenciones «aplica», «n.a.», «+ R» y «[Rn o Rm]»
(Anexo II, apartado 2.5); la categoría como nivel más alto de las dimensiones (Anexo I, apartado 4) y
que los refuerzos opcionales no se exigen (Anexo II, apartado 2.6).

**Criterios de la herramienta** (todos marcados `pendiente_validar_ccn_stic=true`):

| Id | Qué decide |
|---|---|
| `INT-01` | Si una medida afecta a varias dimensiones con niveles distintos, se usa el más alto |
| `INT-02` | Si ninguna dimensión de la medida está valorada, la medida no aplica |
| `INT-03` | Cómo se calcula el estado de implementación a partir de los controles |
| `INT-04` | Qué significa excluir una medida aplicable (no son las medidas compensatorias del artículo 28.3) |

El texto completo de cada regla y su justificación está en el módulo. La Declaración de Aplicabilidad
indica qué criterios ha usado: `interpretations` en cada medida y en la respuesta, y la columna
«Criterio propio aplicado» en el CSV. Una medida sin criterios sale directamente del BOE.

## Versión del catálogo

Cada catálogo lleva `catalog_version` (semántica) y `source.xml_sha256`, la huella del XML del BOE
del que se generó.

| Parte | Cuándo sube |
|---|---|
| MAJOR | Cambia la estructura del fichero o se añaden o quitan medidas |
| MINOR | El BOE cambia aplicabilidad, refuerzos o requisitos |
| PATCH | Correcciones de extracción o de metadatos |

Para publicar una versión nueva:

1. Descargar el XML del BOE a `backend/tests/fixtures/boe_rd311_2022.xml`.
2. Subir `CATALOG_VERSION` en `scripts/generar_catalogo_ens.py`.
3. Regenerar: `python scripts/generar_catalogo_ens.py backend/tests/fixtures/boe_rd311_2022.xml`.
4. Actualizar en `tests/test_ens_catalog_verification.py` la huella del XML y la del contenido.

Los tests fallan si el contenido cambia sin versión nueva o si el fixture no es el XML declarado.
El BOE puede republicar el XML sin cambiar el contenido (cambia la huella): el verificador lo muestra
como aviso, no como diferencia.

| Versión | XML del BOE (actualizado) | Notas |
|---|---|---|
| 1.0.0 | 2026-10-30 | Primera versión numerada. Corrige `mp.info.6.r2.1`, que arrastraba las líneas «Nivel BAJO/MEDIO/ALTO» |

## Versión en las declaraciones generadas

- La respuesta JSON incluye `catalog` (versión, origen, identificador del BOE y huella del XML).
- El CSV incluye la columna «Versión del catálogo».
- Cada exportación a CSV queda registrada en la tabla `ens_applicability_statements`: sistema,
  niveles, categoría, usuario, fecha, versión y huella. El registro sobrevive al borrado del sistema.
- Consultar la Declaración en pantalla no crea registro. No se guarda el contenido exportado ni hay
  todavía pantalla para consultar estos registros.
