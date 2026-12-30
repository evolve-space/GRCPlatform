"""La suite no puede ejecutarse contra una base que no sea de pruebas."""

import os
import subprocess
import sys
from pathlib import Path

import pytest

from app.core.database import engine as motor_de_la_aplicacion

from .guardia_base_de_datos import BaseDeDatosNoEsDePruebas, exigir_base_de_pruebas

_BACKEND = Path(__file__).resolve().parent.parent
_SERVIDOR = "postgresql+psycopg://usuario:clave-ficticia@localhost:1"


@pytest.mark.parametrize("base", ["grcplatform", "grcplatform_test_copia", "test", ""])
def test_rechaza_una_base_que_no_es_de_pruebas(base: str) -> None:
    with pytest.raises(BaseDeDatosNoEsDePruebas) as error:
        exigir_base_de_pruebas(f"{_SERVIDOR}/{base}")
    assert "clave-ficticia" not in str(error.value)


def test_admite_una_base_de_pruebas() -> None:
    exigir_base_de_pruebas(f"{_SERVIDOR}/grcplatform_test")


def test_la_aplicacion_tambien_usa_la_base_de_pruebas() -> None:
    assert motor_de_la_aplicacion.url.database == "grcplatform_test"


def test_aborta_si_la_aplicacion_ya_apuntaba_a_otra_base() -> None:
    """El error que se quiere evitar: la aplicación se importa antes de redirigir
    la base. El puerto 1 garantiza que, sin la protección, no se toque nada."""
    proceso = subprocess.run(
        [sys.executable, "-c", "import app.core.database; import tests.conftest"],
        cwd=_BACKEND,
        env={**os.environ, "DATABASE_URL": f"{_SERVIDOR}/grcplatform"},
        capture_output=True,
        timeout=120,
    )
    assert proceso.returncode != 0
    assert b"BaseDeDatosNoEsDePruebas" in proceso.stderr
