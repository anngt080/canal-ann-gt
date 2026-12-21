"""Rutas del programa: recursos embebidos vs datos de Ann Gt.

Desde la v0.8.0 el programa se construye con PyInstaller (un solo
.exe) y se prueba en Windows real con GitHub Actions antes de
entregarlo. En ese .exe hay dos mundos distintos:

- RECURSOS: lo que va dentro del .exe (textos.json, tdjson.dll,
  puente de WhatsApp, node.exe, VERSION). PyInstaller los extrae a
  una carpeta temporal (sys._MEIPASS) que se borra al cerrar.
- DATOS: lo de Ann Gt (config.local.json, sesiones de Telegram y
  WhatsApp, colas, registros, semanas). Vive en una carpeta fija
  y escribible de su laptop: %LOCALAPPDATA%\\CanalAnnGt. Nunca en
  la carpeta temporal, o su sesión se perdería al cerrar.

En desarrollo (sin PyInstaller) ambos son la carpeta del proyecto,
como siempre, y las pruebas locales no cambian.
"""
import os
import sys
from pathlib import Path

_CARPETA_PROYECTO = Path(__file__).resolve().parent.parent


def es_ejecutable() -> bool:
    """True si corremos dentro del .exe de PyInstaller."""
    return bool(getattr(sys, "frozen", False))


def carpeta_recursos() -> Path:
    """Dónde están los archivos que viajan dentro del programa."""
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        return Path(meipass)
    return _CARPETA_PROYECTO


def carpeta_datos() -> Path:
    """Dónde vive lo de Ann Gt: fijo, escribible, nunca temporal."""
    if not es_ejecutable():
        return _CARPETA_PROYECTO
    local = os.environ.get("LOCALAPPDATA")
    if local:
        return Path(local) / "CanalAnnGt"
    return Path.home() / "CanalAnnGt"


def carpeta_ejecutable() -> Path:
    """Carpeta donde está el .exe que Ann Gt abrió."""
    if es_ejecutable():
        return Path(sys.executable).resolve().parent
    return _CARPETA_PROYECTO


def asegurar_carpeta_datos() -> Path:
    carpeta = carpeta_datos()
    try:
        carpeta.mkdir(parents=True, exist_ok=True)
    except OSError:
        pass
    return carpeta
