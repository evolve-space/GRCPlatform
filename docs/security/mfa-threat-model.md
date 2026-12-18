# Modelo de amenazas del MFA (TOTP)

Alcance: verificación en dos pasos de los usuarios humanos de GRCPlatform
(`backend/app/core/mfa.py`, `backend/app/api/routes/mfa.py`, `backend/app/core/security.py`
y `backend/app/api/deps.py`). No cubre las API keys de integración, que tienen su
propio modelo en [../THREAT_MODEL.md](../THREAT_MODEL.md).

## 1. Activos

| Activo | Por qué importa |
|---|---|
| Secreto TOTP de cada usuario | Quien lo tenga genera códigos válidos indefinidamente |
| Códigos de recuperación | Equivalen a un segundo factor de un solo uso |
| Token de acceso (JWT) | Da acceso completo con los permisos del rol |
| Token de desafío y token de step-up | Pasos intermedios del login y de las acciones administrativas |
| Contador de último paso TOTP y estado de bloqueo | Protegen contra repetición y fuerza bruta |
| Registro de auditoría | Evidencia de qué se hizo y quién lo hizo |

## 2. Actores

| Actor | Capacidad supuesta |
|---|---|
| Usuario legítimo | Tiene contraseña, dispositivo y códigos de recuperación |
| Atacante con la contraseña | Conoce la contraseña (filtración, reutilización) pero no el segundo factor |
| Atacante con una sesión robada | Posee un JWT válido (XSS, malware, equipo comprometido) |
| Atacante con un volcado de la base de datos | Lee todas las tablas, no tiene `SECRET_KEY` |
| Administrador comprometido o malicioso | Tiene un JWT de rol admin |
| Atacante de red | Puede reenviar peticiones y lanzar peticiones concurrentes |

## 3. Flujos

1. **Enrolamiento:** `setup` (genera secreto pendiente) y `enable` (confirma con un código y entrega los códigos de recuperación).
2. **Login con desafío:** `login` valida la contraseña y devuelve un desafío; `verify` canjea desafío más código por el token de acceso.
3. **Recovery codes:** sustituyen al código TOTP en `verify` y en `disable`; se regeneran con un código TOTP vigente.
4. **Desactivación:** exige contraseña y segundo factor.
5. **Step-up:** un administrador prueba un segundo factor reciente y obtiene un token de un solo uso.
6. **Reset administrativo:** un administrador restablece el MFA de otro usuario con step-up y motivo.
7. **Cambio de contraseña:** contraseña actual (y segundo factor si hay MFA) y revocación de sesiones.
8. **Reset de emergencia:** comando offline en el servidor para el caso de que no quede ningún administrador con MFA operativo.

## 4. Amenazas (STRIDE)

| ID | STRIDE | Flujo | Amenaza | Control |
|---|---|---|---|---|
| T1 | Spoofing | verify | Fuerza bruta del código de 6 dígitos | Bloqueo persistente por usuario, límite de intentos por desafío, límite por IP |
| T2 | Spoofing | verify | Reutilizar un código TOTP observado o enviarlo en dos peticiones simultáneas | Actualización atómica del último paso usado en la base de datos |
| T3 | Spoofing | verify | Reutilizar el token de desafío | Desafío de un solo uso (`jti` en servidor, consumo atómico) |
| T4 | Spoofing | enrolamiento | Atacante con sesión robada registra su propio autenticador | Contraseña obligatoria en `setup` |
| T5 | Tampering | recovery | Dos peticiones consumen el mismo código de recuperación | Consumo atómico (`UPDATE ... WHERE used_at IS NULL`) |
| T6 | Information disclosure | BD | Volcado de la base de datos revela secretos TOTP | Cifrado Fernet con clave derivada de `SECRET_KEY` |
| T7 | Information disclosure | BD | Volcado revela códigos de recuperación y permite descifrarlos offline | Hash lento (bcrypt) y ≥ 80 bits de entropía |
| T8 | Elevation of privilege | disable, reset | Sesión robada sigue válida tras desactivar o restablecer el MFA | Revocación de sesiones con `token_version` |
| T9 | Elevation of privilege | reset admin | Sesión de administrador robada quita el MFA a cualquier usuario | Step-up con segundo factor, motivo obligatorio, sin auto-reset |
| T10 | Repudiation | reset, disable | Nadie puede demostrar quién quitó un MFA | Eventos de auditoría con actor, objetivo, motivo e IP |
| T11 | Denial of service | verify | Un atacante con la contraseña bloquea al usuario legítimo | Bloqueo temporal (no permanente) y aviso en auditoría. Riesgo aceptado |
| T12 | Denial of service | todo | Pérdida del dispositivo sin códigos de recuperación | Reset por administrador con step-up o comando de emergencia |
| T13 | Spoofing | login | Un token de desafío usado como token de acceso | Claim `typ` rechazado en `get_current_user` |

## 5. Supuestos y riesgo residual

- El token de sesión se guarda en el almacenamiento local del navegador: un XSS real sigue siendo un riesgo (mitigado por CSP y por no usar `dangerouslySetInnerHTML`).
- El límite por IP sigue en memoria de proceso (una sola réplica). El bloqueo por usuario y por desafío, que es el que protege el código de 6 dígitos, está en base de datos.
- Rotar `SECRET_KEY` invalida los secretos TOTP (documentado en [../SECURITY.md](../SECURITY.md)).
- El MFA es opcional: no hay política que lo exija por rol u organización, ni soporte de WebAuthn.
- Un bloqueo por fuerza bruta puede usarse para molestar a un usuario concreto (T11). Se acepta a cambio de no bloquear de forma permanente.

## 6. Findings & remediation

La severidad es una valoración propia (impacto si se explota, por la facilidad de
explotarlo): **Alta** si permite tomar o conservar el control de una cuenta;
**Media** si debilita una defensa pero exige otras condiciones.

| Hallazgo | Severidad | Fix | Test de regresión | Estado |
|---|---|---|---|---|
| H1. Carrera en la verificación TOTP: el mismo código aceptado dos veces en peticiones simultáneas | Media | `UPDATE ... WHERE mfa_last_used_step IS NULL OR mfa_last_used_step < :paso` con comprobación de `rowcount` (`consumir_paso_totp`) | `test_dos_verificaciones_simultaneas_con_el_mismo_codigo_totp_solo_una_tiene_exito` (hilos, sesiones y commits reales) | Corregido y verificado |
| H2. JWT válidos hasta 60 minutos tras desactivar o restablecer el MFA | Alta | `users.token_version` y claim `tv` en el JWT, validado en `get_current_user`; se sube al desactivar, restablecer o cambiar la contraseña | `test_token_emitido_antes_de_desactivar_el_mfa_es_rechazado_despues`, `test_un_token_sin_la_version_correcta_es_rechazado`, `test_al_desactivar_el_mfa_la_sesion_que_lo_hizo_recibe_un_token_nuevo_valido` | Corregido y verificado |
| H3. Reset administrativo del MFA sin reautenticación | Alta | Step-up con TOTP del administrador (token de un solo uso, 5 minutos), motivo obligatorio, sin auto-reset, revocación de las sesiones del afectado, auditoría y comando de emergencia offline | `test_reset_administrativo_sin_step_up_da_403`, `test_reset_con_step_up_restablece_audita_y_revoca_las_sesiones`, `test_el_token_de_step_up_es_de_un_solo_uso`, `test_un_step_up_de_otro_administrador_no_sirve`, `test_un_admin_no_puede_restablecer_su_propio_mfa_por_esta_via`, `test_un_admin_sin_mfa_no_puede_hacer_step_up`, `test_el_reset_de_emergencia_*` | Corregido y verificado |
| H4. Códigos de recuperación de unos 49 bits con SHA-256 y límite de intentos solo en memoria | Media | 88 bits, formato legible, identificador público más bcrypt, de un solo uso y regenerables; bloqueo por usuario persistente en la base de datos (5 fallos, 15 minutos) | `test_los_codigos_de_recuperacion_tienen_al_menos_80_bits_y_formato_legible`, `..._se_guardan_con_un_hash_lento_y_nunca_en_claro`, `test_tras_5_fallos_la_cuenta_se_bloquea_y_el_bloqueo_sobrevive_a_un_reinicio` | Corregido y verificado |
| H5. Token de desafío reutilizable durante 5 minutos | Media | Desafío con `jti` registrado en `mfa_challenges`, consumo atómico, 3 intentos por desafío | `test_el_desafio_no_puede_reutilizarse_tras_un_login_correcto`, `test_superar_los_intentos_de_un_desafio_lo_invalida_*`, `test_un_desafio_firmado_pero_no_registrado_*`, `test_un_desafio_caducado_en_el_servidor_se_rechaza` | Corregido y verificado |
| H6. Carrera al consumir un código de recuperación (hallazgo nuevo) | Media | `UPDATE ... WHERE used_at IS NULL` atómico | `test_dos_verificaciones_simultaneas_con_el_mismo_codigo_de_recuperacion_solo_una_tiene_exito` | Corregido y verificado |
| H7. El alta del MFA no pedía reautenticación (hallazgo nuevo) | Media | `setup` exige la contraseña actual | `test_el_enrolamiento_exige_la_contrasena` | Corregido y verificado |
| H8. No existía cambio de contraseña, así que no se podían revocar sesiones al cambiarla (hallazgo nuevo) | Media | `POST /auth/change-password` (contraseña actual, segundo factor si hay MFA, revocación de sesiones, auditoría) | `test_cambiar_la_contrasena_revoca_las_sesiones_anteriores`, `..._exige_la_actual_y_una_nueva_distinta`, `test_con_mfa_activo_cambiar_la_contrasena_exige_un_codigo_valido` | Corregido y verificado |

Hallazgos adicionales descubiertos al verificar:

- El E2E en navegador detectó que el campo de la interfaz para el código de recuperación
  limitaba a 16 caracteres y el código nuevo tiene 25 (se recortaba). Corregido
  (`LoginPage.tsx`, `SecurityPage.tsx`); el E2E (`e2e/mfa_flow.py`) lo cubre.

## 7. Cómo se ha verificado

- **Suite completa:** 537 tests en el backend, `ruff` y `mypy` sin incidencias, frontend con `tsc`, ESLint y build correctos.
- **Sabotaje controlado:** para cada arreglo se desactivó el código (una sola línea o condición) y se comprobó que su prueba de
  regresión **falla**; después se restauró el código. 36 mutantes: 35 detectados de forma individual y 1 (la comprobación de
  existencia del desafío en el servidor) solo al quitar a la vez sus dos defensas redundantes. Ningún mutante superviviente.
- **E2E en navegador real** (`e2e/mfa_flow.py`): alta con contraseña, login en dos pasos, código de recuperación de un solo
  uso, desactivación con revocación de la sesión anterior, cambio de contraseña y restauración.
- **Reset de emergencia:** ejecutado de verdad en el contenedor (`python -m app.cli reset-mfa`) y confirmado en la auditoría.

### Limitaciones de esta verificación

- No se ha usado una herramienta de mutation testing automática (`mutmut`): exige ejecutar la suite con base de datos por cada
  mutante, y el módulo tiene cientos. Los 36 mutantes los elegí yo sobre las defensas de seguridad; no son exhaustivos.
- La concurrencia se reproduce con dos hilos y una barrera, no con varias réplicas reales del backend.
- No ha habido revisión externa de la implementación del TOTP (propia, con la biblioteca estándar) ni del diseño.
- El límite por IP y el de comprobaciones de contraseña siguen en memoria de proceso.
