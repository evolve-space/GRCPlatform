"""E2E del MFA: alta, login en dos pasos, código de recuperación, revocación de
sesiones al desactivar y cambio de contraseña (con restauración de la original)."""

import base64
import hashlib
import hmac
import json
import re
import struct
import time
import urllib.error
import urllib.parse
import urllib.request

from playwright.sync_api import expect, sync_playwright

BASE = "http://localhost:5173"
API = "http://localhost:8000"
EMAIL = "admin@acme-labs.demo"
PASSWORD = "Demo1234!"
TEMPORAL = "Temporal-E2E-98765!"
FORMATO_RECUPERACION = re.compile(r"^[A-Z0-9]{4}(-[A-Z0-9]{6}){3}$")


def totp(secreto: str, desfase: int = 0) -> str:
    clave = base64.b32decode(secreto + "=" * (-len(secreto) % 8))
    contador = int(time.time() // 30) + desfase
    mac = hmac.new(clave, struct.pack(">Q", contador), hashlib.sha1).digest()
    o = mac[-1] & 0x0F
    return str((struct.unpack(">I", mac[o : o + 4])[0] & 0x7FFFFFFF) % 10**6).zfill(6)


def api_login(password: str) -> tuple[int, dict]:
    datos = urllib.parse.urlencode({"username": EMAIL, "password": password}).encode()
    try:
        with urllib.request.urlopen(urllib.request.Request(f"{API}/api/v1/auth/login", data=datos), timeout=20) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, {}


def api_me(token: str) -> int:
    peticion = urllib.request.Request(f"{API}/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
    try:
        with urllib.request.urlopen(peticion, timeout=20) as r:
            return r.status
    except urllib.error.HTTPError as e:
        return e.code


def paso(texto: str) -> None:
    print("PASO:", texto, flush=True)


def entrar(page, password: str = PASSWORD) -> None:
    page.goto(f"{BASE}/login")
    page.fill("#email", EMAIL)
    page.fill("#password", password)
    page.click("button[type=submit]")


def main() -> None:
    estado, cuerpo = api_login(PASSWORD)
    assert estado == 200 and "access_token" in cuerpo, "La cuenta de demostración debe empezar sin MFA y con la contraseña original"

    with sync_playwright() as p:
        navegador = p.chromium.launch(channel="msedge", headless=True)
        page = navegador.new_context(viewport={"width": 1280, "height": 900}, locale="es-ES").new_page()
        page.set_default_timeout(20000)

        paso("iniciar sesión y abrir Seguridad")
        entrar(page)
        page.wait_for_url(f"{BASE}/")
        page.click("text=Seguridad")
        expect(page.get_by_text("Desactivada")).to_be_visible()

        paso("el alta exige la contraseña")
        page.click("text=Activar verificación en dos pasos")
        page.fill("#password-setup", PASSWORD)
        page.click("button:has-text('Continuar')")
        secreto = page.locator("p.font-mono").first.inner_text().replace(" ", "")
        assert len(secreto) == 32

        paso("confirmar con un código incorrecto y luego con uno correcto")
        page.fill("#codigo-activacion", "000000")
        page.click("text=Confirmar y activar")
        expect(page.get_by_text("Código de verificación incorrecto.")).to_be_visible()
        page.fill("#codigo-activacion", totp(secreto))
        page.click("text=Confirmar y activar")
        expect(page.get_by_text("Se muestran solo ahora")).to_be_visible()
        codigos = [li.inner_text() for li in page.locator("ul.grid li").all()]
        assert len(codigos) == 10 and all(FORMATO_RECUPERACION.match(c) for c in codigos), codigos
        page.get_by_label("He guardado los códigos de recuperación").check()
        page.click("text=Hecho")
        expect(page.get_by_text("Activada")).to_be_visible()

        paso("login en dos pasos: código incorrecto y después correcto")
        page.click("text=Cerrar sesión")
        entrar(page)
        expect(page.get_by_text("Verificación en dos pasos")).to_be_visible()
        page.fill("#codigo-mfa", "000000")
        page.click("button[type=submit]")
        expect(page.get_by_text("Código de verificación incorrecto.")).to_be_visible()
        page.fill("#codigo-mfa", totp(secreto, 1))
        page.click("button[type=submit]")
        page.wait_for_url(f"{BASE}/")

        paso("login con código de recuperación (un solo uso)")
        page.click("text=Cerrar sesión")
        entrar(page)
        page.click("text=Usar un código de recuperación")
        page.fill("#codigo-mfa", codigos[0])
        page.click("button[type=submit]")
        page.wait_for_url(f"{BASE}/")
        page.click("text=Cerrar sesión")
        entrar(page)
        page.click("text=Usar un código de recuperación")
        page.fill("#codigo-mfa", codigos[0])
        page.click("button[type=submit]")
        expect(page.get_by_text("Código de verificación incorrecto.")).to_be_visible()

        paso("entrar de nuevo y desactivar el MFA: las sesiones anteriores se revocan")
        page.fill("#codigo-mfa", codigos[1])
        page.click("button[type=submit]")
        page.wait_for_url(f"{BASE}/")
        token_antiguo = page.evaluate("localStorage.getItem('grcplatform_token')")
        assert api_me(token_antiguo) == 200
        page.click("text=Seguridad")
        page.click("button:has-text('Desactivar')")
        page.fill("#password-desactivar", PASSWORD)
        page.click("text=Usar un código de recuperación")
        page.fill("#codigo-desactivar", codigos[2])
        page.click("text=Desactivar verificación en dos pasos")
        expect(page.get_by_text("Desactivada")).to_be_visible()
        assert api_me(token_antiguo) == 401, "el token anterior a desactivar debe quedar revocado"
        page.reload()
        expect(page.get_by_text("Seguridad de la cuenta")).to_be_visible()

        paso("cambiar la contraseña revoca sesiones y se restaura la original")
        token_previo = page.evaluate("localStorage.getItem('grcplatform_token')")

        def cambiar(actual: str, nueva: str) -> None:
            page.fill("#password-actual", actual)
            page.fill("#password-nueva", nueva)
            page.fill("#password-repetida", nueva)
            page.click("button:has-text('Cambiar contraseña')")
            expect(page.get_by_text("Contraseña cambiada")).to_be_visible()

        cambiar(PASSWORD, TEMPORAL)
        assert api_me(token_previo) == 401
        assert api_login(PASSWORD)[0] == 401 and api_login(TEMPORAL)[0] == 200
        cambiar(TEMPORAL, PASSWORD)
        assert api_login(PASSWORD)[0] == 200 and api_login(TEMPORAL)[0] == 401
        navegador.close()

    estado, cuerpo = api_login(PASSWORD)
    assert estado == 200 and "mfa_required" not in cuerpo
    print("E2E MFA OK: la cuenta de demostración queda sin MFA y con su contraseña original")


if __name__ == "__main__":
    main()
