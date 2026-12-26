# Esquema Nacional de Seguridad (ENS)

GRCPlatform incluye un paquete para trabajar con el Esquema Nacional de
Seguridad (Real Decreto 311/2022, de 3 de mayo): catálogo oficial de medidas,
categorización de sistemas de información y Declaración de Aplicabilidad.

**Alcance.** Es una ayuda para preparar y mantener la adecuación al ENS. No
sustituye la evaluación según las guías CCN-STIC (804, 808 y las que fijen
perfiles de cumplimiento específicos) ni una auditoría de conformidad.

## Qué incluye

| Elemento | Descripción |
|---|---|
| Catálogo de medidas | Las 73 medidas del Anexo II (4 del marco organizativo, 33 del operacional y 36 de protección) con su aplicabilidad por categoría o nivel, sus requisitos y sus refuerzos |
| Sistemas de información | Registro de sistemas con el nivel de cada dimensión (C, I, T, A, D) y la categoría derivada (Anexo I) |
| Declaración de Aplicabilidad | Qué medidas y refuerzos corresponden a cada sistema, con exclusiones justificadas y exportación a CSV |
| Marco «ENS» | Al importar el catálogo se crea un marco de cumplimiento normal con las 73 medidas como requisitos |

## Origen de los datos

El catálogo (`backend/app/data/ens_rd311_2022.json`) no está escrito a mano:
lo genera `scripts/generar_catalogo_ens.py` a partir del texto oficial del
BOE (`BOE-A-2022-7191`, Anexo II). El script analiza la tabla resumen de
aplicabilidad y la descripción individual de cada medida, y **se detiene sin
generar nada** si encuentra incoherencias entre ambas (nombres, dimensiones,
refuerzos usados sin descripción, medidas sin requisitos).

```bash
python scripts/generar_catalogo_ens.py            # descarga el texto del BOE
python scripts/generar_catalogo_ens.py boe.xml    # desde un XML ya descargado
```

### Verificación reproducible

`scripts/verify_ens_catalog.py` comprueba el catálogo contra el XML oficial sin reutilizar el
generador: extrae sus propios valores esperados y los compara medida a medida (identificador,
nombre, marco, dimensiones, aplicabilidad por nivel o categoría, refuerzos, requisitos y sus textos).
Cruza además tres lugares del propio BOE (tabla resumen, tabla de cada medida y líneas de
«Aplicación de la medida»). Escribe un informe en Markdown y JSON con la URL, el SHA-256 del XML, las
diferencias y los avisos, y termina con código 1 si hay diferencias.

```bash
python scripts/verify_ens_catalog.py                                                    # descarga el XML del BOE
python scripts/verify_ens_catalog.py --xml backend/tests/fixtures/boe_rd311_2022.xml    # sin red
```

El XML de `backend/tests/fixtures/` es el que usa el job `ens-catalog` del CI. Si el BOE actualiza el
texto, la verificación en línea avisa de que el XML ha cambiado respecto al fixture.

El fichero guarda la fuente, la fecha de última actualización del BOE y la
fecha de generación. Los tests (`tests/test_ens_core.py`) fijan el recuento
de medidas y filas concretas de la tabla del anexo, para detectar cualquier
cambio al regenerarlo.

## Categorización de sistemas (Anexo I)

Cada sistema registra el nivel (bajo, medio o alto) de las cinco
dimensiones: confidencialidad, integridad, trazabilidad, autenticidad y
disponibilidad. Una dimensión que no afecta al sistema se deja sin nivel
(«no relevante»). Se exige al menos una.

La **categoría** (básica, media o alta) la fija el nivel más alto entre las
dimensiones. Se calcula siempre en el servidor: un valor de categoría enviado
por el cliente se ignora.

## Regla de aplicabilidad (Anexo II)

- **Medidas por categoría**: se toma la columna básica, media o alta según la
  categoría del sistema.
- **Medidas por dimensión** (por ejemplo `op.cont.1`, solo disponibilidad):
  solo cuentan las dimensiones de la medida que son relevantes en el sistema.
  Si ninguna lo es, la medida no aplica. Si lo son varias, se toma la
  columna del nivel más alto entre ellas.
- Cada celda puede ser `n.a.`, `aplica` o `aplica` más refuerzos. Cuando el
  anexo permite elegir entre refuerzos (`[R1 o R2 o R3]`), la Declaración los
  muestra como grupos «a elegir».

La elección de columna en las medidas por dimensión es un **criterio propio**
pendiente de contrastar con las guías CCN-STIC, separado de los datos del BOE.
Ver [ens/catalogo.md](ens/catalogo.md) (criterios y versión del catálogo) y
[ens/limitaciones.md](ens/limitaciones.md).

Con todas las dimensiones al mismo nivel, el catálogo actual da: 52 medidas
aplicables en categoría básica, 68 en media y 73 en alta.

## Exclusiones justificadas

Una medida que aplica puede excluirse de la Declaración de un sistema con una
justificación obligatoria (mínimo 10 caracteres). Solo Admin y GRC Manager
pueden crearla, sustituirla o quitarla. No se puede excluir una medida que ya
no aplica. Si el sistema cambia de nivel y la medida deja de aplicar, la
exclusión guardada deja de mostrarse.

## Estado de implementación

Tras importar el catálogo (`POST /api/v1/ens/framework/import`), cada medida
es un requisito del marco «ENS». Al vincular controles a esos requisitos, la
Declaración muestra el estado de cada medida:

| Estado | Criterio |
|---|---|
| Implementada | Todos los controles vinculados (salvo «no aplicable») están implementados |
| Parcial | Alguno implementado o parcialmente implementado |
| No implementada | Hay controles vinculados pero ninguno implementado |
| Sin control | Ningún control vinculado |

Como el marco es un marco normal, también cuenta en el Compliance Score y en
el panel (puntuación por marco) sin ninguna lógica adicional.

**Limitación.** Los controles pertenecen a la organización, no a un sistema.
El estado de implementación es el mismo para todos los sistemas de la
organización. Si dos sistemas tienen una implementación distinta de la misma
medida, hoy no se puede reflejar. El diseño propuesto para resolverlo y el
resto de limitaciones están en [ens/limitaciones.md](ens/limitaciones.md).

## API

Prefijo `/api/v1/ens`. Lectura para los cuatro roles. Escritura de sistemas
para Admin, GRC Manager y Analyst. Eliminar sistemas, importar el catálogo y
gestionar exclusiones, solo Admin y GRC Manager. Un recurso de otra
organización responde `404`.

| Endpoint | Descripción |
|---|---|
| `GET /catalog` | Las 73 medidas con su aplicabilidad (sin el texto de requisitos) |
| `GET /catalog/{código}` | Una medida con requisitos y refuerzos completos |
| `POST /framework/import` | Crea o completa el marco «ENS» de la organización (idempotente) |
| `GET/POST /systems` | Lista y alta de sistemas |
| `GET/PATCH/DELETE /systems/{id}` | Consulta, modificación y baja |
| `GET /systems/{id}/applicability` | Declaración de Aplicabilidad (JSON) |
| `GET /systems/{id}/applicability.csv` | La misma Declaración en CSV |
| `PUT/DELETE /systems/{id}/exclusions/{código}` | Excluir una medida con justificación o quitar la exclusión |

El CSV usa `;` como separador y UTF-8 con BOM para abrirse bien en Excel con
configuración regional española. Los textos escritos por usuarios que
empiezan por `=`, `+`, `-` o `@` se neutralizan para evitar la inyección de
fórmulas.

## Auditoría

`ens_system_created`, `ens_system_updated` (con la categoría anterior y la
nueva), `ens_system_deleted`, `ens_framework_imported`,
`ens_measure_exclusion_set`, `ens_measure_exclusion_removed` y
`ens_applicability_exported`.

## Pantallas

Menú **ENS**: listado de sistemas con importación del catálogo, formulario de
sistema con vista previa de la categoría, y la Declaración de Aplicabilidad
con filtros, requisitos de cada medida, exclusiones y exportación a CSV.

## Pendiente

- Controles por sistema (hoy son de la organización).
- Informe de estado de implementación y Declaración de Aplicabilidad en
  documento (DOCX o PDF), además del CSV.
- Perfiles de cumplimiento específicos de las guías CCN-STIC.
- Plan de adecuación con acciones derivadas de las medidas no implementadas.
