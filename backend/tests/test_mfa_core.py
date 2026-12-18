"""Pruebas del núcleo MFA (``app/core/mfa.py``), sin base de datos.

El algoritmo se valida contra los vectores de prueba oficiales: RFC 4226
(Apéndice D, HOTP) y RFC 6238 (Apéndice B, TOTP con SHA-1)."""

import base64

import pytest

from app.core.mfa import (
    TOTP_PASO_SEGUNDOS,
    cifrar_secreto,
    codigo_totp,
    descifrar_secreto,
    generar_secreto_totp,
    formatear_codigo_recuperacion,
    hash_secreto_recuperacion,
    partir_codigo_recuperacion,
    verificar_secreto_recuperacion,
    hotp,
    normalizar_codigo_recuperacion,
    uri_aprovisionamiento,
    verificar_codigo_totp,
)

CLAVE_RFC = b"12345678901234567890"
SECRETO_RFC = base64.b32encode(CLAVE_RFC).decode("ascii").rstrip("=")


@pytest.mark.parametrize(
    ("contador", "esperado"),
    [
        (0, "755224"),
        (1, "287082"),
        (2, "359152"),
        (3, "969429"),
        (4, "338314"),
        (5, "254676"),
        (6, "287922"),
        (7, "162583"),
        (8, "399871"),
        (9, "520489"),
    ],
)
def test_hotp_vectores_rfc_4226(contador: int, esperado: str):
    assert hotp(CLAVE_RFC, contador) == esperado


@pytest.mark.parametrize(
    ("instante", "esperado_8_digitos"),
    [
        (59, "94287082"),
        (1111111109, "07081804"),
        (1111111111, "14050471"),
        (1234567890, "89005924"),
        (2000000000, "69279037"),
        (20000000000, "65353130"),
    ],
)
def test_totp_vectores_rfc_6238(instante: int, esperado_8_digitos: str):
    paso = instante // TOTP_PASO_SEGUNDOS
    assert codigo_totp(SECRETO_RFC, paso, digitos=8) == esperado_8_digitos
    assert codigo_totp(SECRETO_RFC, paso) == esperado_8_digitos[-6:]


def test_verificar_acepta_el_codigo_del_paso_actual():
    instante = 1111111111
    codigo = codigo_totp(SECRETO_RFC, instante // TOTP_PASO_SEGUNDOS)
    assert verificar_codigo_totp(SECRETO_RFC, codigo, ahora=instante) == instante // TOTP_PASO_SEGUNDOS


def test_verificar_tolera_un_paso_de_desfase_pero_no_dos():
    instante = 1111111111
    paso = instante // TOTP_PASO_SEGUNDOS
    assert verificar_codigo_totp(SECRETO_RFC, codigo_totp(SECRETO_RFC, paso - 1), ahora=instante) == paso - 1
    assert verificar_codigo_totp(SECRETO_RFC, codigo_totp(SECRETO_RFC, paso + 1), ahora=instante) == paso + 1
    assert verificar_codigo_totp(SECRETO_RFC, codigo_totp(SECRETO_RFC, paso - 2), ahora=instante) is None
    assert verificar_codigo_totp(SECRETO_RFC, codigo_totp(SECRETO_RFC, paso + 2), ahora=instante) is None


def test_verificar_rechaza_la_reutilizacion_de_un_paso_ya_usado():
    instante = 1111111111
    paso = instante // TOTP_PASO_SEGUNDOS
    codigo = codigo_totp(SECRETO_RFC, paso)
    assert verificar_codigo_totp(SECRETO_RFC, codigo, ahora=instante, ultimo_paso_usado=paso - 1) == paso
    assert verificar_codigo_totp(SECRETO_RFC, codigo, ahora=instante, ultimo_paso_usado=paso) is None


@pytest.mark.parametrize("codigo", ["", "12345", "1234567", "abcdef", "12 34 5", "１２３４５６", "123456\n7"])
def test_verificar_rechaza_formatos_invalidos(codigo: str):
    assert verificar_codigo_totp(SECRETO_RFC, codigo, ahora=1111111111) is None


def test_verificar_acepta_espacios_alrededor_y_en_medio():
    instante = 1111111111
    codigo = codigo_totp(SECRETO_RFC, instante // TOTP_PASO_SEGUNDOS)
    con_espacios = f" {codigo[:3]} {codigo[3:]} "
    assert verificar_codigo_totp(SECRETO_RFC, con_espacios, ahora=instante) is not None


def test_secreto_generado_tiene_160_bits_y_es_base32_valido():
    secreto = generar_secreto_totp()
    assert len(secreto) == 32
    assert base64.b32decode(secreto + "=" * (-len(secreto) % 8))
    assert generar_secreto_totp() != secreto


def test_cifrado_del_secreto_es_reversible_y_no_deja_el_secreto_en_claro():
    secreto = generar_secreto_totp()
    cifrado = cifrar_secreto(secreto)
    assert secreto not in cifrado
    assert descifrar_secreto(cifrado) == secreto


def test_descifrar_un_valor_manipulado_devuelve_none():
    cifrado = cifrar_secreto(generar_secreto_totp())
    manipulado = cifrado[:-4] + ("AAAA" if not cifrado.endswith("AAAA") else "BBBB")
    assert descifrar_secreto(manipulado) is None
    assert descifrar_secreto("no-es-un-token-fernet") is None


def test_uri_de_aprovisionamiento_tiene_el_formato_otpauth():
    uri = uri_aprovisionamiento("JBSWY3DPEHPK3PXP", "ana@example.com")
    assert uri.startswith("otpauth://totp/GRCPlatform%3Aana%40example.com?")
    assert "secret=JBSWY3DPEHPK3PXP" in uri
    assert "issuer=GRCPlatform" in uri
    assert "digits=6" in uri and "period=30" in uri


def test_el_codigo_de_recuperacion_se_formatea_y_se_parte_de_forma_reversible():
    codigo = formatear_codigo_recuperacion("ABCD", "EFGHJKMNPQRSTVWXYZ")
    assert codigo == "ABCD-EFGHJK-MNPQRS-TVWXYZ"
    assert partir_codigo_recuperacion(codigo) == ("ABCD", "EFGHJKMNPQRSTVWXYZ")


def test_partir_ignora_mayusculas_guiones_y_espacios():
    assert partir_codigo_recuperacion(" abcd efghjk-mnpqrs tvwxyz ") == ("ABCD", "EFGHJKMNPQRSTVWXYZ")
    assert normalizar_codigo_recuperacion("ab-cd") == "ABCD"


def test_partir_rechaza_longitud_o_caracteres_invalidos():
    assert partir_codigo_recuperacion("") is None
    assert partir_codigo_recuperacion("ABCD-EFGHJK-MNPQRS") is None
    assert partir_codigo_recuperacion("ABCD-EFGHJK-MNPQRS-TVWXY0") is None  # el 0 no está en el alfabeto


def test_el_hash_de_recuperacion_es_bcrypt_y_solo_verifica_el_secreto_correcto():
    hash_guardado = hash_secreto_recuperacion("EFGHJKMNPQRSTVWXYZ")
    assert hash_guardado.startswith("$2")
    assert verificar_secreto_recuperacion("EFGHJKMNPQRSTVWXYZ", hash_guardado)
    assert not verificar_secreto_recuperacion("EFGHJKMNPQRSTVWXYY", hash_guardado)
