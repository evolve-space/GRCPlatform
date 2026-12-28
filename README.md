# GRCPlatform

> Nombre técnico/provisional del proyecto. La marca comercial definitiva aún no está decidida.

[![Python](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)](backend/requirements.txt)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.115-009688?logo=fastapi&logoColor=white)](backend/requirements.txt)
[![React](https://img.shields.io/badge/React-18.3-61DAFB?logo=react&logoColor=white)](frontend/package.json)
[![TypeScript](https://img.shields.io/badge/TypeScript-5.7-3178C6?logo=typescript&logoColor=white)](frontend/package.json)
[![PostgreSQL](https://img.shields.io/badge/PostgreSQL-16-4169E1?logo=postgresql&logoColor=white)](docker-compose.yml)
[![Docker Compose](https://img.shields.io/badge/Docker-Compose-2496ED?logo=docker&logoColor=white)](docker-compose.yml)
[![Backend tests](https://img.shields.io/badge/backend%20tests-595%20passing-brightgreen)](backend/tests)
[![MCP tests](https://img.shields.io/badge/MCP%20tests-47%20passing-brightgreen)](mcp/tests)
[![CI](https://github.com/evolve-space/GRCPlatform/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/evolve-space/GRCPlatform/actions)

**Plataforma GRC (Gobierno, Riesgo y Cumplimiento) self-hosted**, con API
REST, RBAC multi-tenant, y una integración MCP real para consultar y operar
la plataforma desde Claude u otro cliente MCP — sin que la IA acceda nunca
directamente a la base de datos.

> **Estado: `v1.0` — Release Candidate.** Aplicación funcional completa,
> endurecida y con configuración de producción preparada y verificada en un
> entorno controlado. Ver [Seguridad](#seguridad-1) para qué está verificado
> y qué queda pendiente de validar sobre infraestructura pública real.

## Qué problema resuelve

Gestionar el riesgo y el cumplimiento de una organización implica coordinar
piezas que casi siempre viven separadas: un inventario de activos en una
hoja de cálculo, los riesgos en otra, las evidencias de auditoría en una
carpeta compartida, los hallazgos de la última revisión en un documento de
Word, y las acciones correctivas en el correo. Nada está conectado, nadie
tiene una vista real del estado de cumplimiento, y demostrarlo ante una
auditoría es un ejercicio manual y propenso a errores.

GRCPlatform es un **laboratorio/plataforma GRC self-hosted** que modela
esa realidad como un grafo de entidades relacionadas —activos, riesgos,
controles, marcos de cumplimiento, evidencias, hallazgos, acciones de
remediación y proveedores— con un **registro de auditoría inmutable** y un
**Compliance Score** calculado en tiempo real a partir de datos reales, no
de una cifra fijada a mano. Es un proyecto de portfolio profesional que
demuestra diseño de producto GRC y arquitectura de software de forma
conjunta: no solo qué debe hacer una plataforma de este tipo, sino cómo
construirla con garantías reales de seguridad y aislamiento multi-tenant.

## Stack tecnológico

| Capa | Tecnologías |
|---|---|
| **Backend** | Python 3.12 · FastAPI 0.115 · SQLAlchemy 2.x · Alembic · Pydantic v2 · PyJWT · bcrypt |
| **Frontend** | React 18 · TypeScript 5.7 · Vite · Tailwind CSS · React Router · Recharts · Axios |
| **Base de datos** | PostgreSQL 16 |
| **MCP** | SDK oficial `mcp` (Python) · httpx como cliente HTTP puro hacia la API REST |
| **Infraestructura** | Docker · Docker Compose · Nginx (reverse proxy + HTTPS en producción) · GitHub Actions (CI) |
| **Calidad** | pytest · Ruff · mypy · ESLint |

Todas las versiones son las realmente fijadas en `backend/requirements.txt`,
`frontend/package.json` y `mcp/requirements.txt` — sin añadir ninguna
tecnología que no esté en uso.

## Estructura del proyecto

```text
GRCPlatform/
├── backend/                  API REST (FastAPI)
│   ├── app/
│   │   ├── api/                 Routers y dependencias (auth, RBAC, scopes)
│   │   ├── core/                  Configuración, seguridad, rate limiting, Compliance Score
│   │   ├── data/                   Catálogo oficial de medidas del ENS (JSON generado desde el BOE)
│   │   ├── db/                     Seed de datos de demostración
│   │   ├── models/                 Modelos SQLAlchemy
│   │   └── schemas/                Esquemas Pydantic (request/response)
│   ├── alembic/                 Migraciones de base de datos
│   └── tests/                    537 tests (pytest)
├── frontend/                 Aplicación web (React + TypeScript + Vite + Tailwind)
│   └── src/
│       ├── components/           Layout, gráficos, tarjetas del dashboard
│       ├── context/                Autenticación
│       ├── lib/                     Cliente API, tipos, etiquetas en español
│       └── pages/                    Pantallas de la aplicación
├── mcp/                      Servidor MCP (SDK oficial `mcp`)
│   ├── tools/                   14 herramientas (una por recurso GRC)
│   ├── schemas/                  Tipos que reflejan los enums de la API
│   └── tests/                     15 tests (unitarios + prueba arquitectónica)
├── nginx/                    Imagen de producción (build del frontend + reverse proxy)
├── scripts/                  backup.sh / restore.sh / generar_catalogo_ens.py
├── docs/                     Documentación técnica y de producto
├── .github/workflows/         CI (tests, lint, mypy, build)
├── docker-compose.yml         Orquestación de desarrollo
├── docker-compose.prod.yml    Orquestación de producción (Nginx + HTTPS)
├── .env.example / .env.prod.example
└── README.md
```

## Ciclo GRC

```
   Activo
     │
     ▼
   Riesgo ──────► Control ──────► Evidencia
     │               │                │
     │               ▼                │
     │           Requisito             │
     │        (marco de cumplimiento)   │
     ▼                                 │
  Proveedor                            │
     │                                 │
     ▼                                 ▼
  Hallazgo ◄─────────────────────────────
     │
     ▼
  Acción de remediación
     │
     ▼
  Auditoría ──────► Compliance Score
```

Cada flecha es una relación real en el modelo de datos (no solo un
concepto): un riesgo se mitiga con controles, un control se demuestra con
evidencias, un control sin evidencia vigente o no implementado puede
originar un hallazgo, un hallazgo se cierra con una acción de remediación
asignada a un responsable y una fecha límite, un proveedor hereda su
propio riesgo mediante la misma entidad `Risk`, y cada paso queda escrito
en el registro de auditoría, que alimenta el Compliance Score global.

## Funcionalidades

### Gestión GRC

- **Activos** — inventario con criticidad y clasificación de datos.
- **Riesgos** — riesgo inherente y residual (likelihood × impact),
  tratamiento, vinculación a activos y controles.
- **Controles** y **Marcos de cumplimiento** (ISO 27001, NIST CSF de
  ejemplo) — requisitos, mapeo cruzado entre marcos.
- **Esquema Nacional de Seguridad (ENS, RD 311/2022)** — catálogo oficial de
  las 73 medidas del Anexo II generado desde el BOE, categorización de
  sistemas de información y Declaración de Aplicabilidad con exclusiones
  justificadas y exportación a CSV. Catálogo versionado y verificado
  automáticamente contra el XML del BOE. Ver [docs/ENS.md](docs/ENS.md) y sus
  [limitaciones](docs/ens/limitaciones.md).
- **Evidencias** — subida de archivos con validación, hash SHA-256,
  clasificación, caducidad.
- **Hallazgos** y **Acciones de remediación** — severidad, responsable,
  fecha límite, cierre controlado por el backend.
- **Proveedores (TPRM)** — criticidad, due diligence, contrato, riesgo
  compartido con la entidad `Risk` (sin motor de scoring duplicado).
- **Registro de auditoría** — inmutable, sin endpoints de escritura,
  distingue actor humano de actor de integración.
- **Dashboard GRC + Compliance Score** — todo calculado en tiempo real
  sobre PostgreSQL, nunca cifras fijas.

### Seguridad

Autenticación JWT + bcrypt con verificación en dos pasos opcional (TOTP), RBAC por rol, aislamiento multi-tenant
verificado (un recurso ajeno responde `404`, nunca `403`), API keys de
integración con scopes de mínimo privilegio y expiración/revocación, rate
limiting (login y API keys), validación de entrada en dos capas,
protección de archivos subidos (lista blanca, magic bytes, SHA-256),
cabeceras de seguridad HTTP, configuración de producción validada al
arrancar, contenedores no-root, y separación de servicios (frontend,
backend, MCP, base de datos). Detalle completo en
[docs/SECURITY.md](docs/SECURITY.md).

### API

REST API completa bajo `/api/v1`, documentada automáticamente con OpenAPI
(Swagger UI en `/docs`), con dos esquemas de autenticación (JWT para el
frontend, API key para integraciones) y autorización por rol/scope en
cada endpoint protegido.

### MCP (Model Context Protocol)

Un servidor MCP real (SDK oficial `mcp`) permite que Claude u otro cliente
MCP consulte y opere sobre GRCPlatform en lenguaje natural — 14
herramientas, mayoritariamente de lectura. La regla que gobierna todo el
diseño:

```
Claude → MCP Server → HTTP → REST API → Autorización/RBAC → PostgreSQL
```

Por defecto usa `stdio`. El transporte HTTP hay que activarlo y exige un token por cliente; cada
llamada queda en el registro de auditoría con su usuario.

**Decisión de diseño.** El servidor MCP queda fuera del arranque normal de Docker Compose y se usa
por `stdio`. Para uso remoto, el transporte HTTP solo puede ir **detrás de Nginx con TLS y nunca
expuesto directamente**. Esa configuración de Nginx no está incluida en el proyecto.

**El servidor MCP nunca accede directamente a PostgreSQL.** Ver
[docs/MCP.md](docs/MCP.md) y [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

### Producción

Docker Compose + Nginx (reverse proxy y terminación HTTPS) + health
checks + backups con verificación de integridad + CI/CD preparado. Ver
[Producción](#producción-1) más abajo.

## Arquitectura

**En una frase, para alguien de GRC**: hay un único camino hacia los
datos, y todo el mundo lo comparte — la web y la integración con Claude
pasan exactamente por las mismas comprobaciones de seguridad, así que no
hay un "atajo" que las salte.

**Vista técnica**:

```
Navegador
   │
   ▼
 Nginx (HTTPS, producción)
   │
   ▼
 Frontend (React) ──────► REST API (FastAPI)
                                │
                                ▼
                          SQLAlchemy (ORM)
                                │
                                ▼
                           PostgreSQL

Claude / cliente MCP
   │
   ▼
 Servidor MCP (Python)
   │  HTTP + API key
   ▼
 REST API (FastAPI) ────► (mismo camino que arriba)
```

Frontend y servidor MCP son dos clientes distintos de la **misma** REST
API — ninguno tiene un acceso propio a PostgreSQL, ninguno reimplementa
autorización o lógica de negocio. Detalle y razonamiento completo en
[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

### Recorrido del despliegue (borrador)

```mermaid
flowchart LR
    dev["Equipo local<br/>Docker Compose"] -->|git push| gh["GitHub"]
    gh -->|pull request| ci["GitHub Actions<br/>tests, lint, build,<br/>catálogo ENS"]
    gh -.->|despliegue manual| srv["Servidor<br/>docker-compose.prod.yml"]
    srv --> ng["Nginx<br/>HTTPS y estáticos"]
    ng --> api["API FastAPI"]
    api --> db[("PostgreSQL")]
    web["Navegador"] -->|HTTPS| ng
    web -.->|alternativa: Cloudflare Tunnel| ng
```

Las líneas discontinuas son pasos manuales o alternativas: el CI no despliega. El servidor MCP no se
publica: su transporte HTTP exige token, pero no cifra (ver [docs/MCP.md](docs/MCP.md)).

## Seguridad

**Release Candidate v1.0**: preparado y verificado para producción en un
entorno controlado (Docker local, certificado de prueba), con
determinados controles operacionales pendientes de validación sobre
infraestructura pública real. No se presenta como "100% seguro" ni como
"production-ready sin limitaciones" — ver la categorización exacta
(verificado / no verificado / pendiente) en
[docs/SECURITY.md](docs/SECURITY.md).

**Limitaciones conocidas**, sin rodeos:

- MFA (TOTP) opcional por usuario: no existe una política que lo exija por rol u organización, ni soporte de WebAuthn/passkeys.
- Sin motor de antivirus/antimalware real sobre archivos subidos.
- Rate limiting por IP/credencial, no todavía por usuario JWT autenticado.
- Sin automatización periódica de backups (el procedimiento manual está
  documentado y probado de extremo a extremo).
- HTTPS verificado funcionalmente con un certificado de prueba; pendiente
  de validar con un dominio público y Let's Encrypt real.

## Limitaciones del módulo ENS

GRCPlatform muestra el **estado de implementación**; no acredita conformidad con el ENS.

- El estado de implementación es por organización, **no por sistema de información**.
- Los refuerzos exigidos se listan, pero no tienen estado propio.
- No modela medidas compensatorias (artículo 28.3) ni la firma de la Declaración (artículo 28.2).
- La regla para medidas que dependen de dimensiones es un criterio propio pendiente de contrastar con
  las guías CCN-STIC.

Detalle y propuestas en [docs/ens/limitaciones.md](docs/ens/limitaciones.md).

## Compliance Score

Índice interno **0–100**, cuatro dimensiones ponderadas:

| Dimensión | Peso |
|---|---|
| Controles | 40% |
| Evidencias | 20% |
| Hallazgos | 20% |
| Remediación | 20% |

Con renormalización automática cuando una dimensión no tiene datos
aplicables, y **"Sin datos"** como resultado honesto cuando no hay una
base razonable para calcular un número — nunca un `0` engañoso. Cálculo
completo y ejemplos en [docs/API.md](docs/API.md) y en el propio código
(`backend/app/core/compliance_score.py`, con tests sobre datasets
conocidos).

**No es una certificación.** El Compliance Score es un indicador interno
de cobertura/madurez GRC — nunca se presenta como una certificación ISO
27001 ni como una declaración legal de cumplimiento.

## Demostración

Vídeo de demostración de la plataforma (recorrido por la aplicación y por
la integración MCP):

[▶ Ver la demostración en YouTube](https://www.youtube.com/watch?v=PP9vM9bADZI)

## Datos de demostración

La aplicación incluye datos completamente **ficticios** de una
organización de ejemplo, **Acme Security Labs** (riesgos, controles,
evidencias, hallazgos, proveedores). Los usuarios de demostración (uno por
rol) se crean con el script de seed — las credenciales exactas no se
publican en este README; consulta [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md)
tras clonar el repositorio.

## Ejecución local

```bash
cp .env.example .env
docker compose up -d --build
```

Servicios:

| Servicio | URL |
|---|---|
| Frontend | http://localhost:5173 |
| API REST | http://localhost:8000 |
| Documentación interactiva (Swagger) | http://localhost:8000/docs |
| Comprobación de salud | http://localhost:8000/health |
| Servidor MCP por HTTP (opcional) | http://127.0.0.1:8001/mcp |
| PostgreSQL | `localhost:5433` (no expuesto en producción) |

El servidor MCP no arranca con este comando: para Claude Desktop se usa `stdio`, y el transporte
HTTP se activa aparte (ver [docs/MCP.md](docs/MCP.md)).

Comprobar el estado de los 3 servicios:

```bash
docker compose ps       # postgres y backend "healthy", frontend "running"
```

Migraciones y datos de demostración (ver
[docs/DEVELOPMENT.md](docs/DEVELOPMENT.md) para el detalle):

```bash
docker compose exec backend alembic upgrade head
docker compose exec backend python -m app.db.seed
```

## Producción

Configuración independiente de desarrollo: `docker-compose.prod.yml` +
`nginx/`.

```
Internet
   │
  443 (HTTPS)
   │
   ▼
 Nginx ──────► Frontend (estático) / API (proxy inverso)
```

- **PostgreSQL no está expuesto públicamente.**
- **El backend no está expuesto públicamente** — solo alcanzable desde Nginx.
- **El servidor MCP no arranca por defecto** y, si se activa, no publica
  ningún puerto: es un servicio interno, igual que el backend.
- Nginx es el único punto de entrada público, con redirección automática
  de HTTP a HTTPS.

Guía completa (servidor, SSH, firewall, TLS, migraciones, actualización,
rollback) en [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md).

### Despliegue local con Cloudflare Tunnel

Para enseñar la configuración de producción desde un portátil (p. ej. en
una demostración) sin un servidor ni un dominio propios, se puede levantar
`docker-compose.prod.yml` en local y publicarlo temporalmente con un
Cloudflare Quick Tunnel:

1. Crea `.env.prod` a partir de `.env.prod.example` con `DOMAIN=localhost`
   y valores aleatorios propios para `SECRET_KEY` y `POSTGRES_PASSWORD`.
2. Genera un certificado autofirmado solo para el origen local:

   ```bash
   mkdir -p nginx/certs
   openssl req -x509 -nodes -newkey rsa:2048 -days 30 -subj "/CN=localhost" \
     -keyout nginx/certs/privkey.pem -out nginx/certs/fullchain.pem
   ```

3. Levanta el stack de producción y aplica las migraciones:

   ```bash
   docker compose -f docker-compose.prod.yml --env-file .env.prod up -d --build
   docker compose -f docker-compose.prod.yml exec backend alembic upgrade head
   ```

4. Abre el túnel hacia Nginx (`--no-tls-verify` solo porque el origen usa el
   certificado autofirmado; Cloudflare sirve TLS válido al público):

   ```bash
   cloudflared tunnel --url https://localhost --no-tls-verify
   ```

**Solo se expone Nginx** (puerto 443 local): PostgreSQL, backend y servidor
MCP siguen siendo servicios internos de la red de Docker y no son
alcanzables a través del túnel; Swagger (`/docs`) tampoco se proxifica.
La URL `*.trycloudflare.com` es efímera y está pensada solo para demos.
Si cargas los datos de demostración (`python -m app.db.seed`), cambia antes
sus contraseñas, que son públicas, y no dejes el túnel abierto sin
supervisión. `.env.prod` y `nginx/certs/` están excluidos de git.

### Backups

```bash
COMPOSE_FILE=docker-compose.prod.yml ./scripts/backup.sh /ruta/segura/backups/$(date +%Y%m%d)
COMPOSE_FILE=docker-compose.prod.yml ./scripts/restore.sh /ruta/al/backup
```

Cubren PostgreSQL **y** el almacenamiento de evidencias — no solo la base
de datos. Se realizó una recuperación completa de extremo a extremo en un
entorno Docker aislado (backup real → restauración → verificación de
datos e **integridad SHA-256** de una evidencia restaurada) — ver
[docs/SECURITY.md](docs/SECURITY.md) para el detalle de la prueba.

## Documentación

| Documento | Contenido |
|---|---|
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | Por qué el frontend y el servidor MCP comparten el mismo camino hacia PostgreSQL |
| [docs/ENS.md](docs/ENS.md) | Esquema Nacional de Seguridad: catálogo, categorización de sistemas y Declaración de Aplicabilidad |
| [docs/ens/catalogo.md](docs/ens/catalogo.md) | Datos oficiales, criterios propios y versión del catálogo ENS |
| [docs/ens/limitaciones.md](docs/ens/limitaciones.md) | Limitaciones conocidas del módulo ENS |
| [docs/ens/revision-manual.md](docs/ens/revision-manual.md) | Plantilla de revisión manual del catálogo |
| [docs/API.md](docs/API.md) | Autenticación, paginación, errores, credenciales de integración, scopes |
| [docs/MCP.md](docs/MCP.md) | Servidor MCP: arquitectura, transporte, herramientas, seguridad |
| [docs/SECURITY.md](docs/SECURITY.md) | Modelo de seguridad completo, con categorización verificado/pendiente |
| [docs/THREAT_MODEL.md](docs/THREAT_MODEL.md) | Activos, amenazas, controles, riesgo residual |
| [docs/PRIVACY.md](docs/PRIVACY.md) | Qué datos almacena la plataforma y cómo los trata (incluido MCP) |
| [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) | Despliegue completo en un servidor real, desde cero |
| [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md) | Convenciones de código y flujo de trabajo local |

## Tests y calidad

```
Backend:  595/595 tests passed  ·  Ruff: sin incidencias  ·  mypy: sin incidencias (78 archivos)
MCP:       47/47  tests passed  ·  Ruff: sin incidencias  ·  mypy: sin incidencias (26 archivos)
Frontend: build (tsc + Vite) OK ·  ESLint: sin incidencias
```

```bash
cd backend && pytest && ruff check . && mypy app
cd ../mcp && pytest && ruff check . && mypy .
cd ../frontend && npm run lint && npm run build
```

Los tests de integración/seguridad del servidor MCP contra la REST API
real (multi-tenancy, scopes, tokens revocados, auditoría) viven en
`backend/tests/test_mcp_server.py` — ejercitan el código real de `mcp/`
contra la app FastAPI real y una base de datos PostgreSQL de pruebas real,
sin mockear la lógica de negocio.

## Roadmap

No implementado en esta fase — posibles evoluciones futuras:

- MFA obligatorio por política (rol u organización) y WebAuthn/passkeys.
- Motor de antivirus/antimalware real para Evidence Vault.
- Rate limiting por usuario JWT autenticado.
- Automatización periódica de backups (cron/systemd timer).
- HTTPS público verificado con Let's Encrypt y un dominio real.
- Despliegue cloud (más allá de un único servidor Docker).
- Soporte para más marcos de cumplimiento predefinidos.
- SSO / OIDC.
- Métricas y observabilidad avanzadas.

## Idioma

Todo el contenido visible del frontend (menús, botones, formularios,
mensajes, estados, etc.) está en **español de España**. Los nombres
internos del código (modelos, tablas, endpoints, variables) permanecen en
inglés cuando es una convención técnica razonable.

## Licencia

Proyecto de portfolio profesional (GRC/ciberseguridad). Todavía no tiene
asignada una licencia — decisión deliberada, no un olvido: elegir una
licencia implica una decisión legal/de negocio que corresponde al autor
del proyecto. Si se decide publicar el código abiertamente, añadir aquí la
licencia elegida en un archivo `LICENSE`.
