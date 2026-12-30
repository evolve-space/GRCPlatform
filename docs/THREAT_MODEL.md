# Modelo de amenazas

> Documento vivo, escrito para defender el proyecto, no como ejercicio
> académico. Metodología: Activos → Amenazas/superficie de ataque →
> Controles implementados → Riesgo residual. Todo lo marcado como
> "implementado" está verificado con tests automatizados y/o una prueba
> manual real documentada en `docs/SECURITY.md` o en el informe de la
> Fase 10 — nada se declara "mitigado" solo porque "debería funcionar".

## Activos a proteger

1. Datos de riesgos, controles, evidencias, hallazgos, proveedores y
   Compliance Score de cada organización cliente (multi-tenant).
2. Credenciales: contraseñas de usuarios, claves de integración (API keys),
   `SECRET_KEY` de firma JWT.
3. Archivos de Evidence Vault (pueden contener información sensible/
   confidencial de la organización cliente).
4. El propio Registro de auditoría (integridad de la traza de quién hizo qué).
5. Disponibilidad del servicio (para el uso normal de la plataforma).

## 1. Autenticación

| Amenaza | Superficie | Control implementado | Riesgo residual |
|---|---|---|---|
| Fuerza bruta contra `/auth/login` | Formulario de login | Rate limiting por IP: 10 intentos/60s (`app/core/rate_limit.py`), verificado en tests y en vivo contra Docker (10x 401 → 11º intento 429) | Un atacante distribuido (muchas IPs) no está cubierto — mitigación completa requeriría un WAF/CDN delante, fuera del alcance de este proyecto |
| Credenciales robadas (contraseña filtrada) | Login | bcrypt (coste por defecto), contraseña nunca en logs/respuestas, mínimo 8 caracteres; MFA opcional (TOTP) con login en dos pasos, secreto cifrado en reposo, códigos de recuperación (bcrypt, 88 bits), antirreplay atómico, bloqueo persistente y revocación de sesiones (modelo completo en [security/mfa-threat-model.md](security/mfa-threat-model.md)) | El MFA es opcional: un usuario que no lo active sigue protegido solo por su contraseña. No hay política que lo exija ni WebAuthn |
| JWT robado (XSS, dispositivo comprometido) | `localStorage` del frontend | Expiración corta (60 min por defecto), `SECRET_KEY` obligatorio sin valor por defecto inseguro, algoritmo fijado explícitamente (`algorithms=[...]`, sin aceptar `alg=none`) | `localStorage` es accesible por JS — un XSS real robaría el token; mitigado en parte por CSP y por no tener `dangerouslySetInnerHTML` en el frontend (verificado, cero usos) |
| Fuerza bruta / spray contra API keys de integración | Cabecera `X-API-Key` | Rate limiting por IP (30/60s) antes incluso de mirar la base de datos, más rate limiting por credencial válida (120/60s) — verificado en tests y en vivo | Igual que el login: atacante multi-IP no cubierto |

## 2. Autorización (IDOR / escalada de privilegios / de scope)

| Amenaza | Superficie | Control implementado | Riesgo residual |
|---|---|---|---|
| Usuario de rol bajo accede a una acción restringida (p. ej. Viewer crea un riesgo) | Cualquier endpoint de escritura | `require_roles(...)` / `require_access(roles=..., scope=...)` en cada endpoint — nunca decidido solo en el frontend | Ninguno conocido; cubierto por tests de RBAC en cada módulo |
| Una credencial de integración usa un scope que no tiene | Cualquier endpoint dual-auth (MCP) | Comprobación de scope explícita en `require_access`, `403` con el scope que falta | Ninguno conocido |
| Una credencial de integración intenta ampliar sus propios scopes | Gestión de API keys | No existe ningún endpoint de "actualizar" una credencial — solo crear (con scopes fijados por un Admin humano) y revocar | Ninguno: la superficie de ataque no existe |
| IDOR: adivinar/enumerar un UUID de otra organización | Cualquier endpoint `GET/PATCH/DELETE /{id}` | El backend nunca confía en `organization_id` del cliente; toda consulta filtra por la organización del actor autenticado; un recurso ajeno responde `404` (nunca `403`, para no confirmar su existencia) | Ninguno conocido; verificado exhaustivamente en tests (`test_*.py` de cada módulo) y en vivo vía MCP (Fase 9) |

## 3. Multi-tenancy

| Amenaza | Superficie | Control implementado | Riesgo residual |
|---|---|---|---|
| Fuga de datos entre organizaciones por un filtro olvidado | Cualquier query de listado/agregación | Todas las queries filtran explícitamente por `organization_id`; el Dashboard/Compliance Score se probó explícitamente con datasets de dos organizaciones | El riesgo real es "un desarrollador futuro olvida el filtro en un endpoint nuevo" — mitigado por convención de código consistente, no por un mecanismo automático (p. ej. no hay row-level security de PostgreSQL) |
| Manipulación de UUID para acceder a datos ajenos | Path/query params | Ver IDOR arriba: siempre `404` | Ninguno conocido |

## 4. API (inyección, mass assignment, abuso de endpoints)

| Amenaza | Superficie | Control implementado | Riesgo residual |
|---|---|---|---|
| SQL injection | Cualquier query | 100% SQLAlchemy ORM; único SQL literal es `SELECT 1` sin interpolación (`/health`); verificado por búsqueda exhaustiva en el código | Ninguno conocido |
| Mass assignment (el cliente fija campos que no debería) | Creación/edición de cualquier entidad | Los esquemas Pydantic de entrada (`*Create`/`*Update`) son listas blancas explícitas de campos — nunca se hace `Model(**request.json())`; campos derivados (`inherent_score`, `is_review_overdue`, `closed_at`, etc.) se calculan siempre en el backend | Ninguno conocido |
| Abuso de un endpoint por volumen (scraping, DoS de aplicación) | Cualquier endpoint autenticado por API key | Rate limiting por credencial (120 peticiones/60s) | Sin rate limiting general para JWT humano (se confía en el uso normal de la UI); un usuario humano malicioso con credenciales válidas podría hacer scraping — riesgo aceptado, bajo impacto (ya tiene acceso legítimo a esos datos) |
| Filtración de información en errores | Cualquier endpoint | Formato de error normalizado, sin trazas/SQL/rutas; errores 500 se registran en el servidor, nunca se devuelven al cliente (verificado con un error real inducido en la Fase 10: DB sin migrar → 500 genérico, traza solo en logs) | Ninguno conocido |

## 5. Evidence Vault (archivos)

| Amenaza | Superficie | Control implementado | Riesgo residual |
|---|---|---|---|
| Subida de malware/ejecutable | `POST /evidence` | Lista blanca de extensiones, comprobación de magic bytes, lista negra de firmas peligrosas (`MZ`, ELF, `#!`, `<script`, `<?php`) | Revisión de contenido activo y antivirus ClamAV (obligatorio en producción). Riesgo residual: un antivirus no detecta todo |
| Path traversal en el nombre de archivo | Subida/descarga | Nombre físico generado siempre por el servidor (`{organization_id}/{uuid4}.{ext}`); `sanear_nombre_original` descarta cualquier componente de ruta; `_resolver_ruta` rechaza cualquier resultado fuera del directorio base | Ninguno conocido |
| Acceso no autorizado a un archivo de otra organización | Descarga | Mismo patrón multi-tenant que el resto de la API; `404` si no pertenece a la organización del actor | Ninguno conocido |
| Manipulación silenciosa de un archivo ya almacenado | Almacenamiento en disco | SHA-256 calculado al subir y comparado bajo demanda (`/integrity`) | Ninguno automático: la comprobación es bajo demanda, no continua/programada — mejora futura razonable |
| DoS por archivos enormes | Subida | Límite de tamaño configurable (`MAX_EVIDENCE_FILE_SIZE_MB`, 20 MB por defecto), rechazo de archivos vacíos | Sin límite de número total de archivos/cuota de organización — mejora futura |

## 6. MCP

| Amenaza | Superficie | Control implementado | Riesgo residual |
|---|---|---|---|
| Abuso de herramientas MCP para saltarse la autorización | Cualquier herramienta MCP | El servidor MCP nunca accede a PostgreSQL: cada herramienta pasa por la misma REST API, el mismo `require_access`, los mismos scopes — verificado en vivo (scope insuficiente → 403 a través del propio servidor MCP desplegado) | Ninguno conocido |
| Acceso cross-tenant a través de una herramienta MCP | `get_risk`, `get_vendor`, etc. con un UUID ajeno | Mismo aislamiento que la API REST — `404`, verificado en tests (`test_mcp_server.py`) y en vivo | Ninguno conocido |
| Abuso de la herramienta de escritura (`create_risk`) | `create_risk` | Requiere scope `risks:write`; el `organization_id` se fija siempre por la credencial, nunca es un parámetro de la herramienta; genera un evento de auditoría (`create_risk`) igual que si lo creara un humano | Ninguno conocido |
| Exposición de información sensible en la respuesta de una herramienta | Cualquier herramienta | Nunca se expone el secreto de la propia credencial; `list_evidence`/`get_evidence` nunca devuelven el contenido binario del archivo, solo metadatos | Ninguno conocido |
| "Prompt/tool abuse": un modelo de lenguaje mal instruido invoca `create_risk` repetidamente o con datos basura | `create_risk` | Rate limiting por credencial (120/60s); validación de tipos/enum en el esquema de la herramienta y, de forma independiente, en la REST API | El contenido semántico de un riesgo creado por un LLM no se valida por "sensatez" (p. ej. un `title` sin sentido) — es responsabilidad de quien opera el cliente MCP, documentado en `docs/MCP.md` |
| Servidor MCP comprometido | Contenedor `grcplatform-mcp` | No tiene ninguna credencial de PostgreSQL ni el driver instalado (verificado: `docker exec mcp env`, `pip list`); solo hereda los scopes de la credencial que usa | En HTTP no hay credencial propia, pero un proceso comprometido vería los tokens de quienes se conecten; en stdio, el `GRC_MCP_TOKEN`. Impacto acotado a sus scopes y al rol del usuario, revocable en segundos |

### Revisión de seguridad del servidor MCP (diciembre de 2026)

Revisión posterior a la tabla anterior. **Corrige** el «ninguno conocido» de esa tabla. La columna
de estado indica qué se ha corregido después.

| Id | Severidad | Hallazgo | Cómo se comprobó | Mitigación propuesta | Estado |
|---|---|---|---|---|---|
| MCP-01 | **Alta** (crítica si se publica) | El transporte `streamable-http` no autentica al cliente: quien llegue al puerto usa la API key del servidor, incluido `create_risk`. `docker-compose.yml` publica el 8001 en todas las interfaces | Prueba: `initialize` y `tools/list` sin credenciales devuelven 200 y las 14 herramientas | Publicar solo en `127.0.0.1`; exigir un token propio del MCP antes de exponerlo; no incluirlo en la demo pública | **Corregido** (`fe6f8be`, con `4523694`): HTTP desactivado por defecto, bearer obligatorio, escucha y publicación en `127.0.0.1` |
| MCP-02 | Media | No se validan `Host` ni `Origin` (riesgo de *DNS rebinding* desde el navegador de quien lo ejecute en local) | Misma prueba con `Host` y `Origin` ajenos: 200 | Activar la protección de transporte del SDK con listas de `Host` y `Origin` permitidos | **Mitigado en parte** (`fe6f8be`): escuchando en `127.0.0.1` el SDK rechaza `Host` y `Origin` ajenos; en Docker (`0.0.0.0`) no, aunque sin token no hay acceso |
| MCP-03 | Media | Inyección de instrucciones: títulos, descripciones y nombres de archivo escritos por usuarios llegan tal cual al modelo, que además tiene una herramienta de escritura | Revisión de código | Token de solo lectura por defecto; `create_risk` desactivada salvo opción explícita; advertir en las descripciones que el contenido son datos, no instrucciones; confirmación humana en el cliente | Abierto |
| MCP-04 | Media | Se entregan al cliente (y a su proveedor de IA) metadatos de evidencias de cualquier clasificación, incluidas las restringidas | Revisión de código | Filtrar o resumir por clasificación en las respuestas a integraciones | Abierto |
| MCP-05 | Baja | Los identificadores no se validan: `risk_id="../evidence/<id>"` cambia de endpoint. Los scopes se siguen aplicando, pero la herramienta que el usuario aprueba no es la que se ejecuta | Prueba: `httpx` normaliza la ruta a `/api/v1/evidence/<id>` | Validar como UUID antes de construir la URL | Abierto |
| MCP-06 | Baja | La auditoría registra scope, método y ruta, pero no los parámetros ni la persona que pidió la acción; la IP es la del contenedor MCP | Revisión de código | Registrar nombre de herramienta y parámetros no sensibles; credencial por persona | **Corregido** (`7c47392`, `0ef8241`): evento por herramienta con usuario, parámetros depurados y resultado |
| MCP-07 | Baja (disponibilidad) | El límite por IP (30/min) se aplica antes que el de credencial (120/min) y todo el MCP sale de una IP; `search_grc` consume 5 peticiones | Revisión de código | Limitar por IP solo los intentos fallidos | Abierto. Auditar tiene su propio cupo por IP, pero cuenta para el límite por credencial |

**Decisión de diseño (diciembre de 2026).** El servidor MCP queda fuera del arranque normal de Docker
Compose y se usa por `stdio`. Para uso remoto, HTTP solo detrás de Nginx con TLS, nunca expuesto
directamente. El proyecto no incluye esa configuración: mientras no exista, no hay uso remoto
soportado.

**Decisión de diseño (diciembre de 2026): evidencias reservadas.** Lo que devuelve una herramienta MCP
llega a un proveedor de IA. Por eso las herramientas del ENS (todavía no implementadas) no enviarán el
nombre, la descripción ni el nombre de fichero de las evidencias `confidential` o `restricted`: solo su
clasificación y vigencia. El filtro irá en la API, para credenciales de integración, de modo que no se
pueda saltar desde el cliente. `list_evidence`, `get_evidence` y `search_grc` siguen enviando esos datos:
**MCP-04 continúa abierto** para ellas.

Riesgos residuales tras la corrección de MCP-01:

- El transporte HTTP no cifra: usarlo fuera de la propia máquina exige TLS por delante.
- El token admitido sirve también directamente contra la API, con los mismos permisos. La lista de
  hashes limita el acceso al endpoint MCP, no a la API.
- Cambiar la lista de hashes exige reiniciar el servidor; revocar la credencial en la API es inmediato.
- Quien tenga una credencial puede enviar eventos `mcp_tool_execution` sobre sí mismo (no sobre otros).
  La prueba de qué datos se han leído es el evento `mcp_tool_call`, que genera la propia API.

Lo que sí está bien: sin acceso a PostgreSQL, scopes comprobados por endpoint, aislamiento por
organización resuelto en el backend, secretos fuera de las respuestas y sin contenido de archivos.

### Revisión de la subida de evidencias (diciembre de 2026)

| Id | Severidad | Hallazgo | Cómo se comprobó | Mitigación propuesta | Estado |
|---|---|---|---|---|---|
| EVD-01 | Media | `.docx` y `.xlsx` solo comprueban la firma ZIP: se acepta cualquier ZIP (con ejecutables dentro) y libros con macros, que otros usuarios descargan | Prueba con ficheros sintéticos | Verificar la estructura OOXML, rechazar `vbaProject.bin`, antivirus (ClamAV) | **Corregido** (`a67030a`): se valida la estructura y se rechaza el contenido activo |
| EVD-02 | Media | Sin antivirus; se aceptan PDF con JavaScript | Prueba | ClamAV en un contenedor aparte, con cuarentena | **Corregido** (`91ffde9`, `a67030a`): ClamAV, obligatorio en producción, y PDF sin JavaScript. Sin cuarentena: lo detectado no se guarda |
| EVD-03 | Media | Vincular y desvincular evidencias con controles, riesgos, activos y requisitos no queda en la auditoría | Revisión de las 8 rutas | Registrar un evento en cada una | Abierto |
| EVD-04 | Baja | El archivo se lee entero en memoria antes de comprobar el tamaño; Nginx limita a 25 MB en producción, el backend directo no | Revisión de código | Leer por bloques y cortar al superar el máximo | Abierto |
| EVD-05 | Baja | Sin cuota por organización ni límite de frecuencia de subida | Revisión de código | Cuota y límite por usuario | Abierto |
| EVD-06 | Baja | Los archivos se guardan sin cifrar; la integridad solo se comprueba a petición | Revisión de código | Cifrado del volumen y verificación periódica | Abierto |
| EVD-07 | Baja | La lista de firmas peligrosas solo mira el inicio: un `.txt` con `<script>` tras un salto de línea pasa. Lo mitigan la descarga como adjunto y `nosniff` | Prueba | Mantener esas cabeceras; no previsualizar en línea | Abierto |

Controles correctos: nombre físico generado por el servidor, comprobación de ruta, descarga como
adjunto con `nosniff`, SHA-256 y aislamiento por organización.

## 7. Infraestructura

| Amenaza | Superficie | Control implementado | Riesgo residual |
|---|---|---|---|
| PostgreSQL expuesto públicamente | Puerto 5432 | En desarrollo se publica en `5433` del host (conveniencia local); en producción (`docker-compose.prod.yml`) **no se publica ningún puerto** — solo alcanzable dentro de la red interna de Docker, verificado (`docker compose ps` sin `PORTS` para postgres/backend/mcp en producción) | Ninguno en producción; en desarrollo, riesgo aceptado (entorno local, no público) |
| Contenedor comprometido con privilegios de root | Cualquier contenedor | `backend` y `mcp` corren como usuario no-root (`appuser`), verificado en Docker real (`whoami` dentro del contenedor); `frontend` (solo el servidor de desarrollo Vite) corre como root, excepción documentada — no existe en producción, sustituido por `nginx` sirviendo estáticos | El `frontend` de desarrollo como root es un riesgo aceptado y acotado a la máquina de desarrollo local |
| Secretos commiteados a Git | Repositorio | Búsqueda exhaustiva realizada (Fase 10); `.env`/`.env.prod` excluidos por `.gitignore`; solo `.env*.example` con placeholders | Depende de la disciplina futura del equipo — mitigado con revisión antes de cada commit (`git status`/`git diff` antes de `git add`) |
| Dependencias con vulnerabilidades conocidas | `pip`/`npm` | `pip-audit`/`npm audit` ejecutados; `pyjwt` y `python-multipart` actualizados tras detectarse vulnerabilidades conocidas; `starlette`/`pytest` deliberadamente sin actualizar (romperían la compatibilidad con FastAPI, mismo conflicto documentado en la Fase 9) | Dependencias no actualizadas por compatibilidad quedan con el hallazgo documentado, no oculto |
| Ausencia de HTTPS | Tráfico en tránsito | `docker-compose.prod.yml` + Nginx con terminación TLS, verificado end-to-end con un certificado de prueba (login, consulta autenticada y cabeceras de seguridad funcionando sobre HTTPS real) | **No verificado con un dominio público y un certificado real de Let's Encrypt** (sin acceso a un dominio en este entorno) — ver categorización en el informe final |
| Pérdida de datos (fallo de disco, error humano) | PostgreSQL + almacenamiento de evidencias | `scripts/backup.sh`/`scripts/restore.sh`, probados de extremo a extremo (backup real → restauración en un stack aislado → verificación de datos e integridad SHA-256 de una evidencia) | Sin automatización de backups periódicos (cron) todavía — documentado como recomendación en `docs/DEPLOYMENT.md` |

## Resumen de riesgo residual aceptado (explícito, no oculto)

- MFA opcional (TOTP), no obligatorio por política; sin WebAuthn/passkeys.
- `localStorage` para el JWT (XSS residual si se introdujera uno en el futuro).
- El antivirus de las evidencias es opcional fuera de producción y no detecta todo.
- Rate limiting por IP, no por usuario autenticado con JWT (bajo impacto: ya tiene acceso legítimo).
- Sin automatización de backups periódicos (procedimiento manual documentado y probado).
- HTTPS preparado y verificado funcionalmente, pero no contra un dominio/certificado público reales.

Ninguno de estos se presenta como "resuelto" en `docs/SECURITY.md` — están listados ahí también, bajo "Recomendado / futuro".
