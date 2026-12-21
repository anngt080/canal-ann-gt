"""Actualizador del programa del canal Ann Gt (versión 0.5.0).

Ann Gt pidió: buscar actualizaciones nuevas y que siempre se
actualice correctamente. Reglas de seguridad, sin excepciones:
1. Nunca se aplica una actualización sin verificar su huella
   SHA-256 contra el manifiesto. Si la huella no coincide, no se
   toca ni un archivo.
2. Nunca se borra ni se sobrescribe lo suyo: config.local.json
   (sus datos), datos-tdlib (su sesión iniciada), la cola de
   publicaciones, el registro y los archivos de semana.
3. Antes de reemplazar, se respalda la versión anterior en
   respaldo-version-anterior. Si algo falla a mitad de camino,
   se vuelve atrás solo y se anuncia en lenguaje simple.
4. El manifiesto se lee de una URL estable configurable
   (variable CANAL_ACTUALIZACIONES_URL o clave
   "actualizaciones_url" en actualizaciones.json junto al
   programa). Solo HTTPS, salvo archivo local para pruebas.
   Mientras no haya URL configurada, el programa lo dice claro
   y no inventa actualizaciones.

Formato del manifiesto (JSON):
{
  "version": "0.7.0",
  "url": "https://.../Canal-Ann-Gt-v0.7.0.exe",
  "sha256": "<huella del paquete, 64 caracteres hexadecimales>",
  "notas": "Qué trae la versión nueva, en lenguaje simple."
}

Desde la v0.7.0 el paquete es el .exe autocontenido: se descarga,
se verifica su huella, reemplaza a Canal-Ann-Gt.exe en la carpeta
de instalación y al abrirse se auto-instala la versión nueva sin
tocar los datos de Ann Gt. Los paquetes .zip anteriores se siguen
aceptando por compatibilidad.
"""
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.parse
import urllib.request
import zipfile
from pathlib import Path

from .rutas import carpeta_datos, carpeta_ejecutable, carpeta_recursos

# VERSION y actualizaciones.json viajan dentro del programa.
RAIZ = carpeta_recursos()

# Lo de Ann Gt: jamás se sobrescribe ni se borra al actualizar.
CONSERVAR = {
    "config.local.json",
    "datos-tdlib",
    "cola-publicaciones.json",
    "registro-publicaciones.txt",
    "datos-whatsapp",
    "whatsapp-estado.json",
    "cola-whatsapp.json",
    "registro-whatsapp.txt",
    "actualizaciones.json",
    "error-programa.txt",
    "respaldo-version-anterior",
}
PATRON_CONSERVAR = re.compile(r"^semana(-whatsapp)?-\d{4}-\d{2}-\d{2}\.json$")

NOMBRE_RESPALDO = "respaldo-version-anterior"


def version_actual(raiz=None):
    ruta = Path(raiz or RAIZ) / "VERSION"
    try:
        return ruta.read_text(encoding="utf-8").strip()
    except OSError:
        return "0.0.0"


def _tupla_version(version):
    partes = []
    for trozo in str(version).strip().lstrip("v").split("."):
        numero = re.match(r"\d+", trozo)
        partes.append(int(numero.group()) if numero else 0)
    while len(partes) < 3:
        partes.append(0)
    return tuple(partes)


def es_mas_nueva(candidata, actual):
    return _tupla_version(candidata) > _tupla_version(actual)


def url_manifiesto(raiz=None):
    """URL estable del manifiesto, si ya está configurada."""
    url = os.environ.get("CANAL_ACTUALIZACIONES_URL", "").strip()
    if url:
        return url
    ruta = Path(raiz or RAIZ) / "actualizaciones.json"
    if ruta.exists():
        try:
            datos = json.loads(ruta.read_text(encoding="utf-8"))
            return str(datos.get("actualizaciones_url", "")).strip()
        except (OSError, ValueError):
            return ""
    return ""


def _url_sin_cache(url):
    """La misma dirección con una marca de tiempo única.

    El manifiesto vive en raw.githubusercontent.com, que guarda
    una copia en caché unos minutos: sin esta marca, una versión
    recién publicada no aparecía y el programa anunciaba que ya
    estaba en la más nueva (le pasó a Ann Gt con la 0.8.5).
    """
    partes = urllib.parse.urlsplit(url)
    consulta = [(clave, valor) for clave, valor in
                urllib.parse.parse_qsl(partes.query)
                if clave != "_"]
    consulta.append(("_", str(int(time.time() * 1000))))
    return urllib.parse.urlunsplit(partes._replace(
        query=urllib.parse.urlencode(consulta)))


def _descargar_bytes(url, sin_cache=False):
    if url.startswith("file://"):
        return Path(urllib.request.url2pathname(
            url[len("file://"):])).read_bytes()
    if not url.startswith("https://"):
        raise ValueError(
            "La dirección de actualizaciones no es segura "
            "(debe empezar con https). No descargo nada.")
    cabeceras = {"User-Agent": "CanalAnnGt-Actualizador"}
    if sin_cache:
        url = _url_sin_cache(url)
        cabeceras.update({
            "Cache-Control": "no-cache",
            "Pragma": "no-cache",
            "Expires": "0",
        })
    peticion = urllib.request.Request(url, headers=cabeceras)
    with urllib.request.urlopen(peticion, timeout=30) as respuesta:
        return respuesta.read()


def leer_manifiesto(url, descargar=None):
    if descargar is None:
        # El manifiesto siempre sin caché: una versión recién
        # publicada tiene que aparecer de inmediato.
        descargar = lambda direccion: _descargar_bytes(
            direccion, sin_cache=True)
    datos = json.loads(descargar(url).decode("utf-8"))
    version = str(datos.get("version", "")).strip()
    url_paquete = str(datos.get("url", "")).strip()
    huella = str(datos.get("sha256", "")).strip().lower()
    if not version or not url_paquete:
        raise ValueError("El manifiesto de actualizaciones está "
                         "incompleto. No actualizo nada.")
    if not re.fullmatch(r"[0-9a-f]{64}", huella):
        raise ValueError("El manifiesto no trae una huella de "
                         "seguridad válida. No actualizo nada.")
    return {"version": version, "url": url_paquete, "sha256": huella,
            "notas": str(datos.get("notas", "")).strip()}


def huella_sha256(datos):
    return hashlib.sha256(datos).hexdigest()


def _se_conserva(relativo):
    primero = relativo.parts[0]
    return primero in CONSERVAR or bool(
        PATRON_CONSERVAR.match(primero))


def _raiz_paquete(carpeta):
    """El zip trae canal-ann-gt-windows/ o los archivos sueltos."""
    if (carpeta / "VERSION").exists():
        return carpeta
    for hijo in carpeta.iterdir():
        if hijo.is_dir() and (hijo / "VERSION").exists():
            return hijo
    raise ValueError("El paquete descargado no trae el programa "
                     "completo. No actualizo nada.")


def aplicar_paquete(datos_zip, raiz, version_esperada, avisar=print):
    """Aplica el zip ya verificado. Devuelve la versión aplicada.

    Respalda antes de tocar nada; si algo falla, vuelve atrás.
    Nunca toca lo conservado (config, sesión, cola, registro).
    """
    raiz = Path(raiz)
    raiz.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(
            prefix="actualizacion-", dir=str(raiz)) as temporal:
        temporal = Path(temporal)
        ruta_zip = temporal / "paquete.zip"
        ruta_zip.write_bytes(datos_zip)
        staging = temporal / "nuevo"
        staging.mkdir()
        with zipfile.ZipFile(ruta_zip) as zf:
            for nombre in zf.namelist():
                destino = (staging / nombre).resolve()
                if not str(destino).startswith(
                        str(staging.resolve())):
                    raise ValueError(
                        "El paquete trae rutas raras. "
                        "No actualizo nada.")
            zf.extractall(staging)
        nuevo = _raiz_paquete(staging)
        version_nueva = version_actual(nuevo)
        if version_nueva != version_esperada:
            raise ValueError(
                "El paquete dice ser la versión " + version_nueva
                + " y el manifiesto anuncia la "
                + version_esperada + ". No actualizo nada.")

        archivos = []
        for ruta in nuevo.rglob("*"):
            if ruta.is_file():
                relativo = ruta.relative_to(nuevo)
                if not _se_conserva(relativo):
                    archivos.append((ruta, relativo))

        respaldo = raiz / NOMBRE_RESPALDO
        if respaldo.exists():
            shutil.rmtree(respaldo)
        respaldo.mkdir()
        respaldados = []
        for _, relativo in archivos:
            actual = raiz / relativo
            if actual.exists():
                copia = respaldo / relativo
                copia.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(actual, copia)
                respaldados.append(relativo)

        aplicados = []
        exe_viejo_renombrado = None
        try:
            for origen, relativo in archivos:
                destino = raiz / relativo
                destino.parent.mkdir(parents=True, exist_ok=True)
                if (relativo.name == "Canal-Ann-Gt.exe"
                        and destino.exists()):
                    # En Windows un .exe en uso no se puede
                    # sobrescribir, pero sí renombrar.
                    renombrado = destino.with_name(
                        "Canal-Ann-Gt.exe.viejo")
                    if renombrado.exists():
                        renombrado.unlink()
                    destino.rename(renombrado)
                    exe_viejo_renombrado = renombrado
                shutil.copy2(origen, destino)
                aplicados.append(relativo)
        except Exception:
            avisar("Algo falló a mitad de la actualización. "
                   "Vuelvo atrás para dejar todo como estaba.")
            for relativo in aplicados:
                destino = raiz / relativo
                copia = respaldo / relativo
                if copia.exists():
                    shutil.copy2(copia, destino)
                elif destino.exists():
                    destino.unlink()
            if exe_viejo_renombrado and exe_viejo_renombrado.exists():
                destino_exe = raiz / "Canal-Ann-Gt.exe"
                if destino_exe.exists():
                    destino_exe.unlink()
                exe_viejo_renombrado.rename(destino_exe)
            raise
        if exe_viejo_renombrado and exe_viejo_renombrado.exists():
            try:
                exe_viejo_renombrado.unlink()
            except OSError:
                pass  # se borra solo en el próximo arranque
    return version_nueva


def aplicar_exe_autocontenido(datos_exe, raiz, avisar=print):
    """Deja el .exe nuevo como Canal-Ann-Gt.exe de la instalación.

    El .exe en uso no se puede sobrescribir en Windows, pero sí
    renombrar: el anterior queda como Canal-Ann-Gt.exe.viejo (se
    borra en el próximo arranque) y el nuevo ocupa su lugar. Al
    abrirse, el nuevo se auto-instala su versión conservando los
    datos de Ann Gt. Si algo falla, se vuelve atrás.
    """
    raiz = Path(raiz)
    raiz.mkdir(parents=True, exist_ok=True)
    if not datos_exe.startswith(b"MZ"):
        raise ValueError(
            "La descarga no es el programa esperado. "
            "No actualizo nada.")
    destino = raiz / "Canal-Ann-Gt.exe"
    temporal = raiz / "Canal-Ann-Gt-nuevo.exe"
    viejo = raiz / "Canal-Ann-Gt.exe.viejo"
    temporal.write_bytes(datos_exe)
    renombrado = False
    try:
        if destino.exists():
            if viejo.exists():
                viejo.unlink()
            destino.rename(viejo)
            renombrado = True
        temporal.rename(destino)
    except Exception:
        avisar("Algo falló a mitad de la actualización. "
               "Vuelvo atrás para dejar todo como estaba.")
        if renombrado and viejo.exists() and not destino.exists():
            viejo.rename(destino)
        if temporal.exists():
            temporal.unlink()
        raise
    return destino


RESIDUALES_ACTUALIZACION = (
    "Canal-Ann-Gt.exe.viejo",
    "Canal-Ann-Gt-nuevo.exe",
)


def limpiar_residuales_actualizacion(carpeta=None, intentos=10,
                                     espera=0.5, dormir=time.sleep):
    """Borra los restos de la actualización anterior al arrancar.

    Al actualizar, el .exe anterior queda renombrado como
    Canal-Ann-Gt.exe.viejo porque Windows no deja borrarlo
    mientras su ventana sigue abierta, y un Canal-Ann-Gt-nuevo.exe
    puede quedar si algo se interrumpió. Ann Gt no tiene que
    borrar nada a mano: esto lo intenta en silencio, con
    reintentos breves por si Windows todavía lo tiene ocupado
    (la ventana vieja cerrándose), y si no se puede, no anuncia
    ningún error técnico: se reintenta en el próximo arranque.
    Devuelve los nombres que sí borró.
    """
    carpeta = Path(carpeta) if carpeta else carpeta_ejecutable()
    try:
        ejecutable_actual = Path(sys.executable).resolve()
    except OSError:
        ejecutable_actual = None
    pendientes = []
    for nombre in RESIDUALES_ACTUALIZACION:
        ruta = carpeta / nombre
        # Nunca borrarse a uno mismo si abrieron justo ese archivo.
        if ejecutable_actual is not None:
            try:
                if ruta.resolve() == ejecutable_actual:
                    continue
            except OSError:
                pass
        pendientes.append(ruta)
    borrados = []
    for intento in range(max(1, intentos)):
        quedan = []
        for ruta in pendientes:
            try:
                ruta.unlink(missing_ok=True)
                borrados.append(ruta.name)
            except OSError:
                quedan.append(ruta)
        pendientes = quedan
        if not pendientes:
            break
        if intento < intentos - 1:
            dormir(espera)
    return borrados


def reiniciar_programa(raiz=None):
    """Abre el programa ya actualizado y devuelve True si pudo."""
    raiz = Path(raiz or carpeta_ejecutable())
    exe = raiz / "Canal-Ann-Gt.exe"
    try:
        if sys.platform.startswith("win") and exe.exists():
            subprocess.Popen([str(exe)], cwd=str(raiz))
        else:
            subprocess.Popen(
                [sys.executable, str(raiz / "asistente.py")],
                cwd=str(raiz))
        return True
    except OSError:
        return False


def buscar_actualizacion(raiz=None, descargar=None, avisar=print):
    """Consulta el manifiesto. Devuelve el manifiesto si hay una
    versión más nueva, o None si ya está al día o no hay URL."""
    raiz = Path(raiz or RAIZ)
    url = url_manifiesto(raiz)
    if not url:
        avisar("Todavía no hay dirección de actualizaciones "
               "configurada, así que no puedo buscar en línea.")
        avisar("Tu versión actual es la " + version_actual(raiz)
               + ". Cuando Nala active las actualizaciones en "
               "línea, aquí mismo te aviso.")
        return None
    manifiesto = leer_manifiesto(url, descargar)
    actual = version_actual(raiz)
    if not es_mas_nueva(manifiesto["version"], actual):
        avisar("Ya tienes la versión más nueva: la " + actual + ".")
        return None
    avisar("Hay una versión nueva: la " + manifiesto["version"]
           + ". Tú tienes la " + actual + ".")
    if manifiesto["notas"]:
        avisar("Qué trae: " + manifiesto["notas"])
    return manifiesto


def actualizar(raiz=None, descargar=None, avisar=print,
               confirmar=None, reiniciar=None):
    raiz_explicita = raiz is not None
    """Flujo completo. Devuelve True si quedó actualizado.

    confirmar: función que pregunta a Ann Gt y devuelve True/False.
    Sin confirmar, no se aplica nada.
    """
    raiz = Path(raiz or RAIZ)
    descargar = descargar or _descargar_bytes
    manifiesto = buscar_actualizacion(raiz, descargar, avisar)
    if manifiesto is None:
        return False
    if confirmar is not None and not confirmar(manifiesto):
        avisar("Muy bien, no actualizo nada. Sigues con la "
               "versión " + version_actual(raiz) + ".")
        return False
    avisar("Descargando la versión " + manifiesto["version"]
           + ". Espera un momento.")
    datos = descargar(manifiesto["url"])
    if huella_sha256(datos) != manifiesto["sha256"]:
        avisar("La descarga no pasó la revisión de seguridad: "
               "la huella no coincide.")
        avisar("No actualicé nada y tu programa sigue como "
               "estaba. Avísale a Nala.")
        return False
    avisar("Descarga revisada y segura. Actualizando. "
           "Tus datos, tu sesión y tu cola no se tocan.")
    if manifiesto["url"].lower().endswith(".exe") or \
            datos.startswith(b"MZ"):
        aplicar_exe_autocontenido(
            datos,
            raiz if raiz_explicita else carpeta_ejecutable(),
            avisar)
        version = manifiesto["version"]
    else:
        version = aplicar_paquete(datos, raiz,
                                  manifiesto["version"], avisar)
    avisar("Listo. Ya tienes la versión " + version + ".")
    avisar("Tu configuración, tu sesión de Telegram, tu cola "
           "de publicaciones y tu registro quedaron intactos.")
    reiniciar = reiniciar if reiniciar is not None else (
        lambda: reiniciar_programa(raiz))
    if reiniciar():
        avisar("Abro el programa actualizado. Esta ventana se "
               "puede cerrar.")
    else:
        avisar("Cierra esta ventana y abre el programa otra vez "
               "para usar la versión nueva.")
    return True
