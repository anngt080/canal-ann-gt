"""Inicio automático con Windows, sin permisos de administrador.

Método elegido: un archivo .bat propio en la carpeta de Inicio del
usuario (shell:startup). Es el método estándar más simple y seguro:
- No toca el registro de Windows.
- No pide permisos de administrador.
- Se desactiva borrando ese único archivo.
- Ann Gt puede verlo y borrarlo ella misma si quiere.

Ese .bat abre Canal-Ann-Gt.exe minimizado y en modo automático, para
que entre directo a atender el canal sin pedir datos si ya conectó
antes. Desde la versión 0.4.0 el programa es un .exe de verdad; el
.bat de Inicio es solo el acceso que Windows abre al encender.
"""
import os
from pathlib import Path

NOMBRE_ARCHIVO = "Canal Ann Gt.bat"
MARCA = "REM Canal Ann Gt - inicio automatico (no borrar esta linea)"


def carpeta_inicio(base: Path | None = None) -> Path:
    """Carpeta de Inicio del usuario actual (shell:startup)."""
    if base is not None:
        return Path(base)
    appdata = os.environ.get("APPDATA")
    if appdata:
        return (Path(appdata) / "Microsoft" / "Windows" / "Start Menu"
                / "Programs" / "Startup")
    return (Path.home() / "AppData" / "Roaming" / "Microsoft" / "Windows"
            / "Start Menu" / "Programs" / "Startup")


def ruta_acceso(base: Path | None = None) -> Path:
    return carpeta_inicio(base) / NOMBRE_ARCHIVO


def contenido_acceso(carpeta_programa: Path) -> str:
    carpeta = str(Path(carpeta_programa).resolve())
    lineas = [
        "@echo off",
        MARCA,
        'cd /d "{}"'.format(carpeta),
        'start "Programa del canal Ann Gt" /min '
        '"{}\\Canal-Ann-Gt.exe" automatico'.format(carpeta),
        "",
    ]
    return "\r\n".join(lineas)


def esta_activado(base: Path | None = None) -> bool:
    return ruta_acceso(base).exists()


def activar(carpeta_programa: Path, base: Path | None = None) -> Path:
    """Crea el acceso de inicio automático. Devuelve su ruta."""
    destino = ruta_acceso(base)
    destino.parent.mkdir(parents=True, exist_ok=True)
    destino.write_text(contenido_acceso(carpeta_programa),
                       encoding="utf-8", newline="")
    return destino


def desactivar(base: Path | None = None) -> bool:
    """Borra solo nuestro acceso. Devuelve True si había uno.

    Por seguridad, si el archivo existe pero no trae nuestra marca,
    no se toca: podría ser de otra cosa.
    """
    destino = ruta_acceso(base)
    if not destino.exists():
        return False
    try:
        texto = destino.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        texto = ""
    if MARCA not in texto:
        return False
    destino.unlink()
    return True
