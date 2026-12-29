"""Cola de publicaciones programadas del canal Ann Gt (Parte 2).

Flujo acordado con Ann Gt el 21 de diciembre de 2026:
1. Nala prepara el archivo de la semana completa.
2. Ann Gt lo aprueba en el chat; solo entonces el archivo lleva
   "aprobado": "si". Sin eso, el programa no publica nada de él.
3. Desde la v0.8.3 ella NO descarga nada: la semana aprobada vive
   en semana-actual.json en su repo de GitHub y el programa la
   baja solo, la valida y la importa sin duplicar. Como respaldo
   sigue aceptando un archivo semana*.json en Descargas.
4. En modo escucha, el programa publica cada mensaje en el canal a
   su fecha y hora (America/Mazatlan). Si la laptop estaba apagada,
   al encender publica las vencidas en orden, con pausa entre cada
   una, anunciándolo en consola para NVDA.
5. Todo lo publicado queda en registro-publicaciones.txt, texto
   plano para revisar con NVDA.

Formato del archivo de semana (JSON legible, editable sin código):
{
  "semana": "21 al 27 de diciembre de 2026",
  "aprobado": "si",
  "publicaciones": [
    {"fecha": "2026-12-22", "hora": "10:00", "tipo": "mensaje",
     "texto": "Frase de Ann Gt 🌨️🌊 #AnnGt"},
    {"fecha": "2026-12-23", "hora": "18:00", "tipo": "encuesta",
     "pregunta": "¿Qué cover quieren?",
     "opciones": ["Opción uno", "Opción dos"]}
  ]
}
"""
import hashlib
import re
import json
import time
import unicodedata
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .textos import validar_aviso

from .rutas import carpeta_datos

RAIZ = carpeta_datos()
RUTA_COLA = RAIZ / "cola-publicaciones.json"
RUTA_REGISTRO = RAIZ / "registro-publicaciones.txt"

# America/Mazatlan es UTC-7 todo el año desde que México quitó el
# horario de verano. Se usa ZoneInfo si existe (en Windows el Python
# portable puede no traer la base de zonas) y si no, el fijo -07:00.
try:
    from zoneinfo import ZoneInfo
    ZONA = ZoneInfo("America/Mazatlan")
except Exception:  # pragma: no cover - depende del sistema
    ZONA = timezone(timedelta(hours=-7), "America/Mazatlan")

PAUSA_ENTRE_PUBLICACIONES = 20  # segundos; nada de ráfagas
MAX_INTENTOS = 3

# Semana aprobada en su propio repo: el programa la baja solo.
# Ann Gt no descarga archivos cada semana (v0.8.3).
URL_SEMANA_ACTUAL = (
    "https://raw.githubusercontent.com/anngt080/canal-ann-gt/"
    "main/semana-actual.json")
INTERVALO_REVISION_SEMANA = 15 * 60  # segundos entre revisiones


def ahora_mazatlan() -> datetime:
    return datetime.now(ZONA)


def _normalizar(valor) -> str:
    texto = unicodedata.normalize("NFKD", str(valor or ""))
    return "".join(c for c in texto if not unicodedata.combining(c)).strip().lower()


def _momento(publicacion: dict) -> datetime | None:
    try:
        fecha = str(publicacion["fecha"]).strip()
        hora = str(publicacion["hora"]).strip()
        return datetime.strptime(f"{fecha} {hora}", "%Y-%m-%d %H:%M").replace(tzinfo=ZONA)
    except (KeyError, ValueError):
        return None


def _encuesta_desde_texto(pub: dict) -> dict:
    """Convierte «Encuesta: ¿pregunta? A) x B) y» en encuesta nativa.

    Así una encuesta escrita como texto en la semana nunca sale
    como mensaje con letras: sale como encuesta de verdad de
    Telegram (inputMessagePoll vía enviar_encuesta).
    """
    if _normalizar(pub.get("tipo") or "mensaje") != "mensaje":
        return pub
    texto = str(pub.get("texto") or "").strip()
    m = re.match(r"(?is)encuesta\s*:\s*(.+?)\s+A\)\s*(.+)$", texto)
    if not m:
        return pub
    pregunta, resto = m.group(1).strip(), m.group(2).strip()
    partes = re.split(r"\s+[B-J]\)\s*", resto)
    opciones = [o.strip() for o in partes if o.strip()]
    if not pregunta or not 2 <= len(opciones) <= 10:
        return pub
    nueva = {k: v for k, v in pub.items() if k != "texto"}
    nueva.update({"tipo": "encuesta", "pregunta": pregunta,
                  "opciones": opciones})
    return nueva


def validar_publicacion(pub: dict) -> list[str]:
    """Problemas en lenguaje simple; lista vacía = está bien."""
    problemas = []
    if _momento(pub) is None:
        problemas.append("la fecha o la hora no se entienden "
                         "(fecha como 2026-12-22 y hora como 10:00)")
    tipo = _normalizar(pub.get("tipo") or "mensaje")
    if tipo == "mensaje":
        problemas += validar_aviso(str(pub.get("texto") or ""))
    elif tipo == "encuesta":
        pregunta = str(pub.get("pregunta") or "").strip()
        opciones = [str(o).strip() for o in pub.get("opciones") or []]
        if not pregunta:
            problemas.append("la encuesta no tiene pregunta")
        if len(pregunta) > 300:
            problemas.append("la pregunta de la encuesta es muy larga "
                             "(máximo 300 letras)")
        problemas += [p for p in validar_aviso(pregunta)
                      if "hashtags" in p or "ParaTi" in p]
        if not 2 <= len(opciones) <= 10:
            problemas.append("la encuesta necesita entre 2 y 10 opciones")
        if any(not o or len(o) > 100 for o in opciones):
            problemas.append("cada opción de la encuesta debe tener "
                             "entre 1 y 100 letras")
    else:
        problemas.append(f"el tipo «{pub.get('tipo')}» no existe; "
                         "solo hay mensaje o encuesta")
    return problemas


class ColaPublicaciones:
    """Cola persistente en cola-publicaciones.json, junto al programa."""

    def __init__(self, ruta_cola: Path | None = None,
                 ruta_registro: Path | None = None, avisar=print):
        self.ruta_cola = Path(ruta_cola or RUTA_COLA)
        self.ruta_registro = Path(ruta_registro or RUTA_REGISTRO)
        self.avisar = avisar
        self.datos = self._cargar()
        self._ultima_revision_en_linea = 0.0
        self._aviso_sin_conexion = False

    def _cargar(self) -> dict:
        if self.ruta_cola.exists():
            try:
                datos = json.loads(self.ruta_cola.read_text(encoding="utf-8"))
                if isinstance(datos, dict):
                    datos.setdefault("publicaciones", [])
                    datos.setdefault("archivos_importados", [])
                    datos.setdefault("semana_en_linea_huella", "")
                    return datos
            except (ValueError, OSError):
                self.avisar("El archivo de la cola no se pudo leer. "
                            "Empiezo una cola nueva; avísale a Nala.")
        return {"publicaciones": [], "archivos_importados": [],
                "semana_en_linea_huella": ""}

    def guardar(self) -> None:
        self.ruta_cola.write_text(
            json.dumps(self.datos, ensure_ascii=False, indent=2),
            encoding="utf-8")

    # --- importación de la semana (archivo local o en línea) -------
    def importar_archivo(self, ruta: Path) -> int:
        """Importa un archivo de semana aprobado (respaldo Descargas)."""
        ruta = Path(ruta)
        entraron, _ = self._importar_crudo(ruta.read_bytes(), ruta.name)
        return entraron

    def _importar_crudo(self, crudo: bytes, nombre: str,
                        anunciar_importada: bool = True):
        """Valida e importa una semana. Devuelve (entraron, es_valida).

        Nunca duplica: una publicación con la misma fecha, hora,
        tipo y texto/pregunta que otra ya en la cola (pendiente o
        ya publicada) se reconoce y no entra otra vez.
        """
        huella = hashlib.sha256(crudo).hexdigest()
        if huella in self.datos["archivos_importados"]:
            return 0, True  # ya se importó antes; no duplicar
        try:
            semana = json.loads(crudo.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            self.avisar(f"El archivo {nombre} no se pudo leer. "
                        "Pídele a Nala que lo revise.")
            return 0, False
        if not isinstance(semana, dict) or not isinstance(
                semana.get("publicaciones"), list) or not semana["publicaciones"]:
            self.avisar(f"El archivo {nombre} no trae publicaciones "
                        "en el formato esperado, así que no publico "
                        "nada de él. Avísale a Nala.")
            return 0, False
        if _normalizar(semana.get("aprobado")) != "si":
            self.avisar(f"El archivo {nombre} no está marcado como "
                        "aprobado por ti, así que no publico nada de él. "
                        "Cuando lo apruebes en el chat, Nala lo sube "
                        "aprobado.")
            return 0, False
        existentes = {
            (p.get("fecha"), p.get("hora"),
             _normalizar(p.get("tipo") or "mensaje"),
             str(p.get("texto") or p.get("pregunta") or "").strip())
            for p in self.datos["publicaciones"]
        }
        entraron = 0
        for numero, pub in enumerate(semana["publicaciones"], 1):
            if not isinstance(pub, dict):
                self.avisar(f"La publicación {numero} de {nombre} "
                            "no entró porque no tiene el formato "
                            "esperado.")
                continue
            pub = _encuesta_desde_texto(pub)
            problemas = validar_publicacion(pub)
            if problemas:
                self.avisar(
                    f"La publicación {numero} de {nombre} no entró "
                    "porque " + "; ".join(problemas) + ".")
                continue
            clave = (pub["fecha"], pub["hora"],
                     _normalizar(pub.get("tipo") or "mensaje"),
                     str(pub.get("texto") or pub.get("pregunta")
                         or "").strip())
            if clave in existentes:
                continue
            nueva = {
                "fecha": pub["fecha"], "hora": pub["hora"],
                "tipo": _normalizar(pub.get("tipo") or "mensaje"),
                "estado": "pendiente", "intentos": 0,
            }
            if nueva["tipo"] == "encuesta":
                nueva["pregunta"] = str(pub["pregunta"]).strip()
                nueva["opciones"] = [str(o).strip() for o in pub["opciones"]]
            else:
                nueva["texto"] = str(pub["texto"]).strip()
            self.datos["publicaciones"].append(nueva)
            existentes.add(clave)
            entraron += 1
        self.datos["archivos_importados"].append(huella)
        self.datos["publicaciones"].sort(
            key=lambda p: _momento(p) or ahora_mazatlan())
        self.guardar()
        if entraron and anunciar_importada:
            self.avisar(f"Semana importada de {nombre}: "
                        f"{entraron} publicaciones programadas.")
        return entraron, True

    @staticmethod
    def _descargar_semana(url: str) -> bytes:
        if url.startswith("file://"):  # solo para pruebas
            return Path(urllib.request.url2pathname(
                url[len("file://"):])).read_bytes()
        if not url.startswith("https://"):
            raise ValueError("La dirección de la semana no es "
                             "segura (debe empezar con https).")
        peticion = urllib.request.Request(
            url, headers={"User-Agent": "CanalAnnGt-Semana",
                          "Cache-Control": "no-cache"})
        with urllib.request.urlopen(peticion, timeout=20) as respuesta:
            return respuesta.read()

    def revisar_semana_en_linea(self, descargar=None,
                                url: str = URL_SEMANA_ACTUAL,
                                ahora_ts: float | None = None,
                                forzar: bool = False) -> int:
        """Baja la semana aprobada de GitHub si cambió. No cierra nunca.

        Revisa como máximo cada INTERVALO_REVISION_SEMANA segundos.
        Anuncia «Semana nueva recibida» solo cuando el archivo
        cambia. Sin conexión avisa una vez y sigue con la cola
        local. Devuelve cuántas publicaciones nuevas entraron.
        """
        ahora_ts = time.time() if ahora_ts is None else ahora_ts
        if not forzar and ahora_ts - self._ultima_revision_en_linea \
                < INTERVALO_REVISION_SEMANA:
            return 0
        self._ultima_revision_en_linea = ahora_ts
        descargar = descargar or self._descargar_semana
        try:
            crudo = descargar(url)
        except Exception:
            if not self._aviso_sin_conexion:
                self._aviso_sin_conexion = True
                self.avisar("No pude revisar tu semana en línea "
                            "(sin conexión o GitHub no respondió). "
                            "No pasa nada: sigo con tus publicaciones "
                            "ya guardadas y lo intento otra vez en "
                            "un rato.")
            return 0
        self._aviso_sin_conexion = False
        huella = hashlib.sha256(crudo).hexdigest()
        if huella == self.datos.get("semana_en_linea_huella"):
            return 0  # misma semana de siempre; silencio
        entraron, es_valida = self._importar_crudo(
            crudo, "semana-actual.json", anunciar_importada=False)
        # Se recuerda esta versión (válida o no) para no anunciar
        # lo mismo en cada revisión; si Nala la corrige, la huella
        # cambia y se vuelve a revisar.
        self.datos["semana_en_linea_huella"] = huella
        self.guardar()
        if es_valida:
            if entraron:
                self.avisar("Semana nueva recibida: "
                            f"{entraron} publicaciones nuevas "
                            "programadas. Tú no tuviste que "
                            "descargar nada.")
            else:
                self.avisar("Semana nueva recibida. No traía "
                            "publicaciones nuevas para ti.")
        return entraron

    def buscar_e_importar(self, carpetas: list[Path] | None = None) -> int:
        """Detecta archivos semana*.json junto al programa o en Descargas."""
        if carpetas is None:
            carpetas = [RAIZ, Path.home() / "Downloads",
                        Path.home() / "Descargas"]
        total = 0
        vistos = set()
        for carpeta in carpetas:
            if not carpeta.is_dir():
                continue
            for ruta in sorted(carpeta.glob("semana*.json")):
                if ruta in vistos or "ejemplo" in ruta.name.lower():
                    continue
                vistos.add(ruta)
                total += self.importar_archivo(ruta)
        return total

    # --- publicación ------------------------------------------------------
    def pendientes(self) -> list[dict]:
        return [p for p in self.datos["publicaciones"]
                if p.get("estado") == "pendiente"]

    def proxima(self) -> dict | None:
        pendientes = sorted(self.pendientes(),
                            key=lambda p: _momento(p) or ahora_mazatlan())
        return pendientes[0] if pendientes else None

    def anunciar_estado(self) -> None:
        pendientes = self.pendientes()
        if not pendientes:
            self.avisar("No hay publicaciones programadas pendientes.")
            return
        siguiente = self.proxima()
        self.avisar(f"Tienes {len(pendientes)} publicaciones "
                    "programadas pendientes.")
        self.avisar(f"La siguiente sale el {siguiente['fecha']} "
                    f"a las {siguiente['hora']}, hora de Mazatlán.")

    def _registrar(self, pub: dict, cuando: datetime) -> None:
        if pub["tipo"] == "encuesta":
            detalle = ("Encuesta: " + pub["pregunta"] + " | Opciones: "
                       + " / ".join(pub["opciones"]))
        else:
            detalle = pub["texto"]
        linea = (f"{cuando.strftime('%Y-%m-%d %H:%M')} "
                 f"(programada {pub['fecha']} {pub['hora']}) {detalle}\n")
        with self.ruta_registro.open("a", encoding="utf-8") as archivo:
            archivo.write(linea)

    def publicar_vencidas(self, cliente, canal_id: int,
                          ahora: datetime | None = None,
                          pausa: float = PAUSA_ENTRE_PUBLICACIONES,
                          dormir=time.sleep) -> int:
        """Publica en orden todo lo pendiente cuya hora ya pasó."""
        ahora = ahora or ahora_mazatlan()
        vencidas = [p for p in self.pendientes()
                    if (_momento(p) or ahora) <= ahora]
        vencidas.sort(key=lambda p: _momento(p) or ahora)
        if not vencidas:
            return 0
        if len(vencidas) > 1:
            self.avisar(f"Hay {len(vencidas)} publicaciones cuya hora "
                        "ya pasó. Las publico en orden, con calma "
                        "entre cada una.")
        publicadas = 0
        for indice, pub in enumerate(vencidas):
            if indice and pausa:
                dormir(pausa)
            try:
                if pub["tipo"] == "encuesta":
                    resultado = cliente.enviar_encuesta(
                        canal_id, pub["pregunta"], pub["opciones"])
                else:
                    resultado = cliente.enviar_mensaje(
                        canal_id, pub["texto"])
            except Exception as error:  # red caída, TDLib ocupado, etc.
                resultado = {"@type": "error", "message": str(error)}
            if isinstance(resultado, dict) and resultado.get("@type") == "error":
                pub["intentos"] = int(pub.get("intentos") or 0) + 1
                if pub["intentos"] >= MAX_INTENTOS:
                    pub["estado"] = "error"
                    self.avisar(
                        f"No pude publicar la del {pub['fecha']} "
                        f"{pub['hora']} después de {MAX_INTENTOS} intentos. "
                        "Queda marcada con error; avísale a Nala.")
                else:
                    self.avisar(
                        f"No pude publicar la del {pub['fecha']} "
                        f"{pub['hora']} todavía. Lo intento otra vez "
                        "en un rato.")
                self.guardar()
                continue
            pub["estado"] = "publicada"
            pub["publicada_el"] = ahora.strftime("%Y-%m-%d %H:%M")
            self.guardar()
            self._registrar(pub, ahora)
            publicadas += 1
            if pub["tipo"] == "encuesta":
                self.avisar("Encuesta publicada en tu canal: "
                            + pub["pregunta"])
            else:
                self.avisar("Publicación publicada en tu canal: "
                            + pub["texto"])
        return publicadas
