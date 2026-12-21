"""Cola de publicaciones programadas del canal Ann Gt (Parte 2).

Flujo acordado con Ann Gt el 21 de diciembre de 2026:
1. Nala prepara el archivo de la semana completa.
2. Ann Gt lo aprueba en el chat; solo entonces el archivo lleva
   "aprobado": "si". Sin eso, el programa no publica nada de él.
3. Ella descarga el archivo y lo deja junto al programa (o en su
   carpeta de Descargas); el programa lo detecta solo, sin que ella
   edite nada.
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
import json
import time
import unicodedata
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

    def _cargar(self) -> dict:
        if self.ruta_cola.exists():
            try:
                datos = json.loads(self.ruta_cola.read_text(encoding="utf-8"))
                if isinstance(datos, dict):
                    datos.setdefault("publicaciones", [])
                    datos.setdefault("archivos_importados", [])
                    return datos
            except (ValueError, OSError):
                self.avisar("El archivo de la cola no se pudo leer. "
                            "Empiezo una cola nueva; avísale a Nala.")
        return {"publicaciones": [], "archivos_importados": []}

    def guardar(self) -> None:
        self.ruta_cola.write_text(
            json.dumps(self.datos, ensure_ascii=False, indent=2),
            encoding="utf-8")

    # --- importación del archivo de semana ------------------------------
    def importar_archivo(self, ruta: Path) -> int:
        """Importa un archivo de semana aprobado. Devuelve cuántas entraron."""
        ruta = Path(ruta)
        crudo = ruta.read_bytes()
        huella = hashlib.sha256(crudo).hexdigest()
        if huella in self.datos["archivos_importados"]:
            return 0  # ya se importó antes; no duplicar
        try:
            semana = json.loads(crudo.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            self.avisar(f"El archivo {ruta.name} no se pudo leer. "
                        "Pídele a Nala que te lo mande otra vez.")
            return 0
        if _normalizar(semana.get("aprobado")) != "si":
            self.avisar(f"El archivo {ruta.name} no está marcado como "
                        "aprobado por ti, así que no publico nada de él. "
                        "Cuando lo apruebes en el chat, Nala te manda "
                        "la versión aprobada.")
            return 0
        existentes = {
            (p.get("fecha"), p.get("hora"), p.get("tipo", "mensaje"),
             p.get("texto") or p.get("pregunta"))
            for p in self.datos["publicaciones"]
        }
        entraron = 0
        for numero, pub in enumerate(semana.get("publicaciones") or [], 1):
            problemas = validar_publicacion(pub)
            if problemas:
                self.avisar(
                    f"La publicación {numero} de {ruta.name} no entró "
                    "porque " + "; ".join(problemas) + ".")
                continue
            clave = (pub["fecha"], pub["hora"],
                     _normalizar(pub.get("tipo") or "mensaje"),
                     pub.get("texto") or pub.get("pregunta"))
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
        if entraron:
            self.avisar(f"Semana importada de {ruta.name}: "
                        f"{entraron} publicaciones programadas.")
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
