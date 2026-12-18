# Pruebas E2E

Recorren la aplicación real en un navegador (Playwright, Python) contra el stack
de desarrollo (`docker compose up -d`, frontend en `:5173`, API en `:8000`) con
los datos de demostración. No forman parte de la suite de `pytest` ni de la CI:
son una comprobación manual reproducible antes de una entrega.

```bash
pip install -r e2e/requirements.txt
python e2e/mfa_flow.py      # MFA: alta, login en dos pasos, recuperación, revocación, cambio de contraseña
```

Usan el navegador Microsoft Edge instalado (`channel="msedge"`); para Chromium
de Playwright ejecuta antes `playwright install chromium` y cambia el canal.
Cada script deja la cuenta de demostración como estaba (MFA desactivado y la
contraseña original). Los eventos de auditoría que generan permanecen en la
base de datos de desarrollo.

Las comprobaciones de la contraseña actual (alta del MFA, desactivarlo, cambiarla) tienen un límite de 5 cada
15 minutos por usuario, en memoria del backend. `mfa_flow.py` usa 4. Si lo repites seguido o se interrumpe, reinicia el
backend (`docker compose restart backend`) o espera 15 minutos.
