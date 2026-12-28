"""Análisis de las evidencias con ClamAV (protocolo INSTREAM de ``clamd``).

Se usa el protocolo directamente sobre TCP, sin dependencias. Con antivirus
configurado, un fichero que no se puede analizar no se admite.
"""

import socket
import struct

_TROZO = 64 * 1024
_MAXIMO_DE_RESPUESTA = 4 * 1024


class AntivirusNoDisponible(Exception):
    """No se ha podido completar el análisis."""


def buscar_amenaza(contenido: bytes, *, host: str, puerto: int, espera: float) -> str | None:
    """Devuelve el nombre de la firma detectada, o None si el fichero está limpio."""
    try:
        with socket.create_connection((host, puerto), timeout=espera) as conexion:
            conexion.sendall(b"zINSTREAM\0")
            vista = memoryview(contenido)
            for inicio in range(0, len(vista), _TROZO):
                trozo = vista[inicio : inicio + _TROZO]
                conexion.sendall(struct.pack(">I", len(trozo)))
                conexion.sendall(trozo)
            conexion.sendall(struct.pack(">I", 0))
            respuesta = b""
            while b"\0" not in respuesta and len(respuesta) < _MAXIMO_DE_RESPUESTA:
                datos = conexion.recv(1024)
                if not datos:
                    break
                respuesta += datos
    except OSError as exc:
        raise AntivirusNoDisponible(type(exc).__name__) from exc

    texto = respuesta.split(b"\0")[0].decode("utf-8", "replace").strip()
    if texto == "stream: OK":
        return None
    if texto.startswith("stream: ") and texto.endswith(" FOUND"):
        return texto[len("stream: ") : -len(" FOUND")]
    raise AntivirusNoDisponible("respuesta inesperada")
