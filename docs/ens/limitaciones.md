# Limitaciones conocidas del módulo ENS

GRCPlatform ayuda a seguir el **estado de implementación**. No acredita nada: la conformidad con el
ENS solo se obtiene mediante los procedimientos y entidades que prevé la normativa.

## 1. El estado de implementación es de la organización, no del sistema

Los controles pertenecen a la organización. Dos sistemas con la misma medida muestran el mismo estado
aunque en la realidad uno la tenga implantada y el otro no. En una organización con varios sistemas,
la Declaración de un sistema puede mostrar como «Implementada» una medida que ese sistema no tiene.

### Diseño propuesto (no implementado)

Un ajuste por sistema que se superpone al estado de la organización:

- Tabla `ens_system_measure_status`: `organization_id`, `system_id`, `measure_code`, `status`,
  `justification`, `updated_by_id`, `updated_at`; única por (`system_id`, `measure_code`).
- Regla: si hay ajuste para el sistema, manda; si no, se hereda el estado de la organización.
- La Declaración indica el origen de cada estado (`heredado` o `ajustado para este sistema`).
- Permisos como los de las exclusiones (Admin y GRC Manager), con evento de auditoría.

Alternativa descartada por ahora: asociar cada control a uno o varios sistemas. Es más fiel, pero
obliga a cambiar controles, evidencias, panel y Compliance Score.

## 2. Los refuerzos no tienen estado propio

La Declaración lista los refuerzos exigidos, pero el estado se calcula solo por medida. Una medida de
categoría ALTA puede figurar como «Implementada» sin sus refuerzos.

Propuesta: importar los refuerzos exigidos como requisitos hijos (`Requirement.parent_requirement_id`)
y contar una medida como completa solo si lo están la base y sus refuerzos exigidos.

**Decisión (diciembre de 2026):** no se implementa estado propio para los 133 refuerzos; queda como
limitación documentada. Pendiente para la Fase 4: el informe de brechas (gap) debe listar los refuerzos
aplicables a la categoría del sistema con la etiqueta «pendiente de evaluar».

## 3. No hay medidas compensatorias

El artículo 28.3 del RD 311/2022 permite reemplazar medidas del Anexo II por otras compensatorias que
protejan igual o mejor, con la correspondencia detallada en la Declaración y aprobación formal del
responsable de la seguridad. La herramienta no lo modela. La «exclusión justificada» **no equivale** a
una medida compensatoria y por sí sola no exime de la medida.

## 4. La Declaración generada no está firmada

El artículo 28.2 exige que la Declaración de Aplicabilidad esté firmada por el responsable de la
seguridad. La exportación CSV es un borrador de trabajo: no tiene campo de firma ni flujo de
aprobación.

## 5. Criterios propios pendientes de contraste

La regla para medidas que dependen de dimensiones (usar el nivel más alto entre las relevantes, y no
aplicar la medida si ninguna lo es) es una **interpretación**, pendiente de contrastar con las guías
CCN-STIC. Ver [catalogo.md](catalogo.md).

## 6. Otras cosas que no se modelan

- Perfiles de cumplimiento específicos (artículo 30 y Anexo II, apartado 2.3).
- Segregación de subsistemas con niveles distintos (Anexo II, apartado 2.2).
- Valoración por cada información y servicio (Anexo I, apartado 3): se introduce directamente el nivel
  del sistema en cada dimensión.
- Revisión anual de la categoría (Anexo I, apartado 1): no hay aviso automático.

## 7. Verificación

El catálogo se comprueba automáticamente contra el XML del BOE. La
[revisión manual por una persona](revision-manual.md) de una muestra está **pendiente**.

## 8. El nombre «Compliance Score» (propuesta, no aplicada)

El marco «ENS» importado cuenta en el indicador global, y «Compliance Score» junto a medidas del ENS
puede leerse como un porcentaje de conformidad. Propuesta: mostrarlo como **«Índice de
implementación»**, sin renombrar el código. Sitios a cambiar:

- `frontend/src/components/dashboard/ComplianceScoreCard.tsx` (título de la tarjeta).
- `frontend/src/pages/ens/EnsSystemDetailPage.tsx` (texto que lo menciona).
- Descripción de la herramienta MCP `get_compliance_summary`, que habla de «estado de cumplimiento»
  y puede llevar al modelo a decir «cumplimiento del ENS».
- `README.md` y `docs/DEMO_SCRIPT.md`.

A valorar aparte: las etiquetas «Cumplimiento» y «marco de cumplimiento», que son genéricas para
cualquier marco.
