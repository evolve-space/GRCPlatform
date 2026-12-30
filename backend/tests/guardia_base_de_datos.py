"""Impide que la suite de tests se ejecute contra una base que no sea de pruebas.

La suite crea y borra tablas: apuntada a la base de desarrollo o de producción
destruiría sus datos.
"""

from sqlalchemy.engine import URL, make_url

SUFIJO_DE_PRUEBAS = "_test"


class BaseDeDatosNoEsDePruebas(RuntimeError):
    pass


def exigir_base_de_pruebas(url: str | URL) -> None:
    """Lanza si el nombre de la base no termina en ``_test``. El mensaje solo
    incluye el nombre: la URL lleva la contraseña."""
    nombre = make_url(url).database or ""
    if not nombre.endswith(SUFIJO_DE_PRUEBAS):
        raise BaseDeDatosNoEsDePruebas(
            f"Tests abortados: la base de datos «{nombre}» no es de pruebas "
            f"(el nombre debe terminar en «{SUFIJO_DE_PRUEBAS}»)."
        )
