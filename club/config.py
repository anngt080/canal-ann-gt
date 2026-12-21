"""Configuración del Club de fans Ann Gt.

Las credenciales (api_id y api_hash) NUNCA se escriben en el código.
Se leen, en este orden:
1. Variables de entorno: TELEGRAM_API_ID, TELEGRAM_API_HASH,
   CLUB_CANAL_ID, CLUB_GRUPO_ID, CLUB_TELEFONO.
2. Archivo local config.local.json (ignorado por git, ver .gitignore).
   Hay una plantilla sin valores en config.ejemplo.json.
"""
import json
import os
from dataclasses import dataclass
from pathlib import Path

from .rutas import carpeta_datos

# Lo de Ann Gt (config y sesión) vive en la carpeta de datos,
# nunca dentro del .exe ni en su carpeta temporal.
RAIZ = carpeta_datos()


@dataclass
class Config:
    api_id: int | None = None
    api_hash: str | None = None
    telefono: str | None = None
    canal_id: int | None = None      # id numérico del canal (TDLib)
    grupo_id: int | None = None      # id numérico del grupo de comentarios
    canal_usuario: str = "anngt_oficial"
    directorio_datos: str = str(RAIZ / "datos-tdlib")
    biblioteca_tdlib: str | None = None  # ruta a libtdjson.so / tdjson.dll

    def faltan_credenciales(self) -> list[str]:
        faltan = []
        if not self.api_id:
            faltan.append("api_id")
        if not self.api_hash:
            faltan.append("api_hash")
        if not self.telefono:
            faltan.append("telefono")
        return faltan


def _entero(valor):
    try:
        return int(valor) if valor not in (None, "") else None
    except (TypeError, ValueError):
        return None


def cargar_config(ruta_local: Path | None = None) -> Config:
    ruta_local = ruta_local or (RAIZ / "config.local.json")
    datos = {}
    if ruta_local.exists():
        datos = json.loads(ruta_local.read_text(encoding="utf-8"))

    def valor(clave_env, clave_archivo):
        return os.environ.get(clave_env) or datos.get(clave_archivo)

    return Config(
        api_id=_entero(valor("TELEGRAM_API_ID", "api_id")),
        api_hash=valor("TELEGRAM_API_HASH", "api_hash"),
        telefono=valor("CLUB_TELEFONO", "telefono"),
        canal_id=_entero(valor("CLUB_CANAL_ID", "canal_id")),
        grupo_id=_entero(valor("CLUB_GRUPO_ID", "grupo_id")),
        canal_usuario=valor("CLUB_CANAL_USUARIO", "canal_usuario")
        or "anngt_oficial",
        directorio_datos=valor("CLUB_DIRECTORIO_DATOS", "directorio_datos")
        or str(RAIZ / "datos-tdlib"),
        biblioteca_tdlib=valor("TDLIB_LIBRARY_PATH", "biblioteca_tdlib"),
    )


def guardar_config(config: Config, ruta_local: Path | None = None) -> Path:
    """Guarda la configuración SOLO en el equipo de Ann Gt.

    El archivo config.local.json no se comparte ni va en el paquete:
    contiene su api_hash. Se escribe con permisos restringidos cuando
    el sistema lo permite.
    """
    ruta_local = ruta_local or (RAIZ / "config.local.json")
    datos = {
        "_nota": "Datos privados de Ann Gt. No compartir este archivo.",
        "api_id": config.api_id,
        "api_hash": config.api_hash,
        "telefono": config.telefono,
        "canal_id": config.canal_id,
        "grupo_id": config.grupo_id,
        "canal_usuario": config.canal_usuario,
    }
    ruta_local.write_text(
        json.dumps(datos, ensure_ascii=False, indent=2), encoding="utf-8")
    try:
        os.chmod(ruta_local, 0o600)
    except OSError:
        pass
    return ruta_local
