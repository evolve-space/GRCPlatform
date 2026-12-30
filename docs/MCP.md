# Servidor MCP de GRCPlatform

**El servidor MCP no accede directamente a PostgreSQL. Todas las operaciones
pasan por la API REST de GRCPlatform.**

Esto no es una preferencia de estilo: es una regla arquitectónica obligatoria
(ver [ARCHITECTURE.md](ARCHITECTURE.md) para el razonamiento completo) y está
verificada automáticamente en
`mcp/tests/test_no_direct_db_access.py` — ningún módulo de `mcp/` importa
`sqlalchemy` ni modelos del backend, `mcp/requirements.txt` no incluye ningún
driver de PostgreSQL, y ningún módulo lee `DATABASE_URL`.

## Arquitectura

```
Claude / cliente MCP
        │  (protocolo MCP: stdio o streamable-http)
        ▼
  Servidor MCP (mcp/server.py)
        │  httpx + X-API-Key (la credencial de quien pide la acción)
        ▼
  REST API de GRCPlatform (FastAPI)
        │  Actor / require_access (autenticación + RBAC + scopes)
        ▼
  Multi-tenancy + lógica de negocio
        │
        ▼
  AuditLog (mcp_tool_call por petición, mcp_tool_execution por herramienta)
        │
        ▼
     PostgreSQL
```

El servidor MCP es, desde el punto de vista del backend, un cliente HTTP más
— exactamente como el frontend, salvo que se autentica con una API key
(`X-API-Key`) en vez de un JWT de usuario. Nunca recalcula lógica de negocio
(el Compliance Score, los niveles de riesgo, los estados derivados de
proveedor, etc. se calculan siempre en el backend); las herramientas MCP solo
traducen la llamada de una herramienta a una petición HTTP y su respuesta de
vuelta a un resultado estructurado.

## Transporte

| Transporte | Uso | Cómo se activa | Credencial |
|---|---|---|---|
| `stdio` (por defecto) | Claude Desktop u otro cliente local que lanza `python server.py` como subproceso | No hay que hacer nada | `GRC_MCP_TOKEN` en el entorno del servidor |
| `streamable-http` | Varios clientes contra un servidor en marcha | `MCP_TRANSPORT=streamable-http` (en Compose, `--profile mcp-http`) | Cada cliente envía la suya en `Authorization: Bearer` |

Cualquier otro valor de `MCP_TRANSPORT` detiene el arranque. En HTTP el servidor escucha en
`127.0.0.1:8001`, ruta `/mcp`, salvo que se cambie `MCP_HTTP_HOST`.

## Configuración (variables de entorno)

| Variable | Transporte | Por defecto | Descripción |
|---|---|---|---|
| `MCP_TRANSPORT` | ambos | `stdio` | `stdio` o `streamable-http`. |
| `GRC_API_BASE_URL` | ambos | `http://localhost:8000` | Base de la REST API. En Docker: `http://backend:8000`. |
| `GRC_MCP_TOKEN` | `stdio` (obligatoria) | ninguno | Secreto de la credencial de integración (`grc_...`). En HTTP se ignora. |
| `MCP_HTTP_TOKEN_SHA256` | HTTP (obligatoria) | ninguno | Hashes SHA-256 de los tokens admitidos, separados por comas. Sin ninguno válido el servidor no arranca. |
| `MCP_HTTP_HOST` | HTTP | `127.0.0.1` | Interfaz de escucha. |
| `MCP_HTTP_PORT` | HTTP | `8001` | Puerto de escucha. |

## Autenticación y autorización

La credencial es siempre una **credencial de integración** de la API (`POST /api/v1/integration-tokens`,
rol Admin), y va ligada a **una organización y un usuario** (campo `user_id`; si se omite, quien la crea):

- Sus **scopes** (`risks:read`, `risks:write`, `controls:read`, `evidence:read`, `findings:read`,
  `remediation:read`, `vendors:read`, `dashboard:read`, `compliance:read`) limitan qué puede pedir.
- El **rol del usuario** limita además esos scopes: una credencial con `risks:write` ligada a un usuario
  *viewer* no puede crear riesgos.
- Si el usuario se desactiva o la credencial se revoca (`DELETE /api/v1/integration-tokens/{id}`) o
  caduca, la siguiente llamada responde `401`. No hay que tocar el servidor MCP.

Un error de permisos llega a la herramienta como resultado estructurado
(`{"error": true, "status_code": 403, ...}`), nunca como excepción sin controlar.

### Transporte HTTP: dar acceso a un cliente

1. Un Admin crea la credencial para esa persona (con `user_id`) y le entrega el secreto, que solo se
   muestra una vez.
2. Se calcula su hash sin escribir el token en la línea de órdenes:

   ```bash
   python mcp/http_auth.py
   ```

3. Se añade el hash a `MCP_HTTP_TOKEN_SHA256` y se reinicia el servicio.
4. El cliente envía `Authorization: Bearer grc_...` en cada petición.

Qué hace el servidor con cada petición:

- Sin cabecera, con otra forma o con un token cuyo hash no está en la lista: `401`, sin llamar a la API.
- La comparación de hashes es en tiempo constante y el token no se escribe en ningún log.
- El token admitido se reenvía a la API como `X-API-Key`. El servidor no tiene credencial propia en
  este modo, así que no puede hacer nada que quien llama no pueda. Es un reenvío deliberado: el token lo
  emite GRCPlatform para su propia API; no es un token OAuth de terceros.
- No hay sesiones: cada petición se autentica y se atiende por separado.

La lista de hashes decide quién puede usar **este endpoint**; los permisos los decide siempre la API.
Quitar a alguien de la lista no revoca su credencial: para eso hay que revocarla en la API.

**No hay TLS.** Fuera de la propia máquina hace falta un proxy o túnel que cifre la conexión; el
proyecto no lo configura.

## Multi-tenancy

Igual que un usuario humano, cada credencial
pertenece a una única organización, fijada por el backend en el momento en
que un Admin la crea — nunca se acepta un `organization_id` del propio
servidor MCP ni de la herramienta. Un intento de leer un recurso de **otra**
organización (por ejemplo, pasando manualmente el UUID de un riesgo ajeno a
`get_risk`) responde `404`, nunca `403` — no se confirma ni se niega la
existencia del recurso. Verificado en
`backend/tests/test_mcp_server.py::test_get_risk_de_otra_organizacion_via_mcp_da_404_no_403`
y demostrado en vivo contra el contenedor Docker real (ver más abajo).

## Herramientas disponibles

| Herramienta | Scope | Descripción |
|---|---|---|
| `list_risks` | `risks:read` | Lista riesgos con búsqueda y filtros. |
| `get_risk` | `risks:read` | Detalle de un riesgo por UUID. |
| `create_risk` | `risks:write` | Crea un riesgo (único endpoint de escritura expuesto por MCP). |
| `list_controls` | `controls:read` | Lista controles con búsqueda y filtros. |
| `get_control` | `controls:read` | Detalle de un control. |
| `list_evidence` | `evidence:read` | Lista evidencias (solo metadatos, nunca el archivo). |
| `get_evidence` | `evidence:read` | Metadatos completos de una evidencia. |
| `list_findings` | `findings:read` | Lista hallazgos con búsqueda y filtros. |
| `list_remediation_actions` | `remediation:read` | Lista acciones de remediación. |
| `list_vendors` | `vendors:read` | Lista proveedores (TPRM) con búsqueda y filtros. |
| `get_vendor` | `vendors:read` | Detalle de un proveedor. |
| `get_dashboard_summary` | `dashboard:read` | KPIs del Dashboard GRC y Compliance Score global (reutiliza `/api/v1/dashboard/summary`, no recalcula nada). |
| `get_compliance_summary` | `compliance:read` | Estado de cumplimiento por control/categoría/framework (reutiliza `/api/v1/dashboard/compliance`). |
| `search_grc` | varios | Búsqueda unificada sobre riesgos/controles/evidencias/hallazgos/proveedores; una categoría sin scope se devuelve vacía con una nota, sin fallar la búsqueda completa. |

`create_risk` es deliberadamente la única herramienta de escritura: valida
todos los campos, respeta el scope `risks:write`, nunca acepta un
`organization_id` (se fija siempre por la credencial), genera un evento de
auditoría (`create_risk`) y devuelve el recurso creado. El score de riesgo y
su nivel los calcula siempre el backend.

Cada parámetro de cada herramienta tiene un tipo explícito (UUID como
`string`, enums como `Literal`, fechas como `string` `AAAA-MM-DD`, paginación
como `int`), generado automáticamente como JSON Schema por el SDK MCP a
partir de las anotaciones de tipo — visible en vivo vía `tools/list`. La
propia REST API **vuelve a validar todo de forma independiente** (doble capa
deliberada): un UUID mal formado o una página fuera de rango responden `422`
aunque el esquema MCP ya los describa como tales.

## ENS: cobertura actual y propuesta

**Ninguna de las 14 herramientas cubre hoy el ENS** de forma específica. `get_compliance_summary`
incluye el marco «ENS» (si se ha importado) como un marco más, pero no conoce sistemas, categorías ni
la Declaración de Aplicabilidad.

Propuesta **no implementada**, toda de solo lectura:

| Herramienta | Qué devolvería | Base |
|---|---|---|
| `list_ens_systems(category)` | Sistemas con sus niveles y categoría | `GET /ens/systems` |
| `get_ens_applicability(system_id, status)` | Declaración de Aplicabilidad resumida, con versión del catálogo y criterios propios | `GET /ens/systems/{id}/applicability` |
| `list_ens_gaps(system_id)` | Medidas aplicables que no constan como implementadas | Filtro de la anterior |
| `generate_ens_gap_report(system_id)` | Informe de brechas en Markdown, con las limitaciones del cálculo | Composición en el backend |

Necesita: un scope nuevo `ens:read`, que las lecturas del ENS admitan API key (hoy solo JWT) y
validar los UUID.

**Evidencias reservadas (decisión de diseño, pendiente de implementar con estas herramientas).** De las
evidencias `confidential` o `restricted` solo se enviarán la clasificación y la vigencia, nunca el
nombre, la descripción ni el fichero, porque la respuesta llega a un proveedor de IA. La regla no se
aplica todavía a `list_evidence`, `get_evidence` ni `search_grc` (hallazgo MCP-04, abierto).

## Ejemplos de uso (flujos reales, no simulados)

Preguntas en lenguaje natural y la herramienta MCP que las resuelve, contra
la organización de demostración "Acme Security Labs":

- *"Muéstrame los riesgos críticos"* → `list_risks(level="critico")`.
- *"¿Cuál es el riesgo más crítico de fuga de datos?"* → `list_risks(search="fuga de datos")` seguido de `get_risk(risk_id=...)`.
- *"¿Cómo está el nivel de cumplimiento?"* → `get_compliance_summary()`.
- *"¿Qué proveedores críticos tienen revisiones próximas?"* → `list_vendors(criticality="critical", review_overdue=true)`.

## Registro de auditoría

Toda llamada a una herramienta, por cualquiera de los dos transportes y también si falla o no existe,
deja un evento `mcp_tool_execution` con: usuario, credencial, nombre de la herramienta, parámetros,
resultado (`ok`, `error`, `denied`), código HTTP del error y hora.

- Los parámetros se depuran en la API: se conservan identificadores, números, booleanos, fechas de
  revisión y valores de listas cerradas; cualquier otro texto se sustituye por su longitud.
- No se guarda la respuesta de la herramienta.
- Si una consulta no se puede registrar, **no se entregan los datos**. Una escritura ya hecha
  (`create_risk`) sí se devuelve, para no invitar a repetirla; la API la audita además por su cuenta.
- Cada petición que la herramienta hace a la API sigue dejando su propio evento `mcp_tool_call`.

Se consulta con `GET /api/v1/audit-logs?action=mcp_tool_execution` (Admin y GRC Manager).

## Ejecución local (transporte stdio)

```bash
cd mcp
python -m venv .venv && .venv/Scripts/activate  # o source .venv/bin/activate
pip install -r requirements.txt
export GRC_MCP_TOKEN=grc_tu_secreto_real
export GRC_API_BASE_URL=http://localhost:8000
python server.py
```

Un cliente MCP (Claude Desktop, u otro) que lance este comando como subproceso puede usar las
herramientas inmediatamente.

## Ejecución en Docker (transporte HTTP)

El servicio `mcp` está en el perfil `mcp-http`: **`docker compose up` no lo arranca**. Con
`MCP_HTTP_TOKEN_SHA256` definido en `.env`:

```bash
docker compose --profile mcp-http up -d --build mcp
curl -i -X POST http://127.0.0.1:8001/mcp \
  -H "Authorization: Bearer grc_tu_secreto_real" \
  -H "Content-Type: application/json" \
  -H "Accept: application/json, text/event-stream" \
  -d '{"jsonrpc":"2.0","id":1,"method":"tools/list"}'
```

Dentro del contenedor escucha en `0.0.0.0` (lo necesita Docker), pero el puerto se publica **solo en
`127.0.0.1`** del equipo. Los demás contenedores de la misma red sí pueden alcanzarlo, y también
necesitan token. En `docker-compose.prod.yml` no publica ningún puerto. El contenedor no recibe
`DATABASE_URL` ni credenciales de PostgreSQL.

## Seguridad

- El token no se registra en logs ni en `AuditLog`; del lado del servidor HTTP solo se guarda su hash.
- Autenticación obligatoria en HTTP, desactivado por defecto.
- Doble capa de validación: el esquema de cada herramienta y, de forma independiente, la REST API.
- Aislamiento multi-tenant idéntico al de un usuario humano (404, nunca 403, ante un recurso ajeno).
- Límites en la REST API: 30 peticiones/minuto por IP para datos, otras 30 para auditoría y 120 por
  credencial en total. Como el servidor MCP sale de una sola IP, en la práctica rige el de IP.
- Siguen abiertos otros hallazgos; ver
  [THREAT_MODEL.md](THREAT_MODEL.md#revisión-de-seguridad-del-servidor-mcp-diciembre-de-2026).

## Limitaciones conocidas

- Solo lectura salvo `create_risk`. Ampliar a otras entidades es
  intencionadamente un paso futuro, no de esta fase.
- `search_grc` es una búsqueda de texto simple (reutiliza el filtro `search`
  ya existente en cada listado), no full-text ni semántica.
- Sin streaming de resultados grandes: cada herramienta de listado respeta
  el mismo límite de `page_size` que la REST API (máximo 100).

## Ver también

- [API.md](API.md) — contrato completo de la REST API que consume este servidor.
- [ARCHITECTURE.md](ARCHITECTURE.md) — por qué esta arquitectura y no acceso directo a datos.
