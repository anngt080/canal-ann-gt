"""Módulo WhatsApp del programa del canal Ann Gt (v0.6.0).

Ann Gt decidió informada el 21 de diciembre de 2026 construirlo aun
sabiendo que NO es oficial: WhatsApp no ofrece una forma oficial de
publicar en canales con un programa, y usar una conexión no oficial
trae riesgo para su número. Por eso este módulo lleva salvaguardas
obligatorias, sin excepciones:

1. Solo publica en SU canal elegido (JID @newsletter guardado).
   Prohibido por diseño enviar mensajes a personas o grupos: aquí
   no existe ninguna función para eso y el puente Node también
   rechaza cualquier destino que no sea ese canal.
2. Máximo 5 publicaciones al día, solo entre 9:00 y 22:30
   America/Mazatlan. Fuera de ese horario no sale nada; lo vencido
   espera al día siguiente a las 9:00.
3. Entre publicaciones vencidas hay pausa aleatoria de minutos.
   Nunca ráfaga.
4. Reintentos muy limitados: máximo 2 intentos por publicación,
   con espera larga (6 horas) entre ellos.
5. Si WhatsApp cierra la sesión o marca restricción, el módulo se
   detiene, lo anuncia en lenguaje simple y NO reintenta en bucle.
6. Solo publica semanas aprobadas por Ann Gt en el chat
   (archivo semana-whatsapp-AAAA-MM-DD.json con "aprobado": "si"),
   con contenido distinto al de Telegram.

La conexión real la hace el puente Go con whatsmeow
(whatsapp-go/, compilado a whatsapp/puente-whatsapp.exe en
Windows), como dispositivo vinculado, emparejado con código
telefónico que ella lee en texto (sin QR visual). Baileys se
descartó el 21 de diciembre de 2026 tras fallar todo el día con
emparejamiento, lista de canales vacía, cuelgues y silencios;
whatsmeow trae PairPhone y GetSubscribedNewsletters de fábrica.
La sesión queda solo en su laptop, en datos-whatsapp.
"""
import hashlib
import json
import queue
import random
import re
import os
import subprocess
import threading
import time
import unicodedata
from datetime import datetime, time as hora_del_dia, timedelta
from pathlib import Path

from .cola import ZONA, ahora_mazatlan
from .textos import validar_aviso

from .rutas import carpeta_datos, carpeta_recursos

# Estado, cola, registro y sesión: datos de Ann Gt.
RAIZ = carpeta_datos()
# Puente y node.exe: recursos que viajan dentro del programa.
RAIZ_RECURSOS = carpeta_recursos()
RUTA_ESTADO = RAIZ / "whatsapp-estado.json"
RUTA_COLA = RAIZ / "cola-whatsapp.json"
RUTA_REGISTRO = RAIZ / "registro-whatsapp.txt"
CARPETA_SESION = RAIZ / "datos-whatsapp"

MAX_PUBLICACIONES_DIA = 5
HORA_INICIO = hora_del_dia(9, 0)
HORA_FIN = hora_del_dia(22, 30)
PAUSA_MIN_SEGUNDOS = 180        # 3 minutos
PAUSA_MAX_SEGUNDOS = 600        # 10 minutos
MAX_INTENTOS = 2
ESPERA_REINTENTO = timedelta(hours=6)

AVISO_RIESGO = (
    "Ojo, Ann Gt: esta parte de WhatsApp no es oficial. WhatsApp "
    "no permite publicar en canales con programas, y usar esta "
    "conexión trae riesgo para tu número. Tú decidiste usarla con "
    "cuidado: solo tu canal, máximo 5 publicaciones al día, en "
    "horario normal y sin ráfagas. Si WhatsApp cierra la sesión o "
    "marca una restricción, el programa se detiene y te avisa; no "
    "insiste.")


class SesionCerrada(Exception):
    """WhatsApp cerró la sesión o marcó restricción: detenerse."""


class ErrorEmparejamiento(Exception):
    """El código no se aceptó o venció: se puede reintentar guiado."""


def _normalizar(valor) -> str:
    texto = unicodedata.normalize("NFKD", str(valor or ""))
    return "".join(c for c in texto
                   if not unicodedata.combining(c)).strip().lower()


def es_jid_canal(jid) -> bool:
    return bool(re.fullmatch(r"\d+@newsletter", str(jid or "")))


def dentro_de_horario(momento: datetime) -> bool:
    return HORA_INICIO <= momento.time() <= HORA_FIN


def _momento(pub: dict):
    try:
        return datetime.strptime(
            f"{pub['fecha']} {pub['hora']}", "%Y-%m-%d %H:%M"
        ).replace(tzinfo=ZONA)
    except (KeyError, ValueError):
        return None


def validar_publicacion_whatsapp(pub: dict) -> list[str]:
    problemas = []
    momento = _momento(pub)
    if momento is None:
        problemas.append("la fecha o la hora no se entienden "
                         "(fecha como 2026-12-22 y hora como 10:00)")
    elif not dentro_de_horario(momento):
        problemas.append("la hora está fuera del horario cuidado "
                         "de WhatsApp (9:00 a 22:30)")
    if _normalizar(pub.get("tipo") or "mensaje") != "mensaje":
        problemas.append("en WhatsApp solo van mensajes de texto")
    problemas += validar_aviso(str(pub.get("texto") or ""))
    return problemas


# --- estado (canal elegido) -------------------------------------------
def cargar_estado(ruta=None) -> dict:
    ruta = Path(ruta or RUTA_ESTADO)
    if ruta.exists():
        try:
            datos = json.loads(ruta.read_text(encoding="utf-8"))
            if isinstance(datos, dict):
                return datos
        except (OSError, ValueError):
            pass
    return {}


def guardar_estado(estado: dict, ruta=None) -> None:
    Path(ruta or RUTA_ESTADO).write_text(
        json.dumps(estado, ensure_ascii=False, indent=2),
        encoding="utf-8")


def hay_sesion(carpeta=None) -> bool:
    carpeta = Path(carpeta or CARPETA_SESION)
    return carpeta.is_dir() and any(carpeta.iterdir())


def normalizar_telefono_emparejamiento(telefono) -> str:
    """Número en el formato que WhatsApp usa para emparejar.

    México es el caso especial: ella escribe +52 seguido de sus
    10 dígitos, pero el identificador de WhatsApp de un número
    mexicano lleva 521 seguido de esos 10 dígitos. Si el código
    se pide para 52+10, WhatsApp (también Business) lo rechaza
    porque no es el número de su teléfono. Si ya trae 521 no se
    duplica el 1, y los demás países quedan intactos.
    """
    digitos = re.sub(r"\D", "", str(telefono or ""))
    if len(digitos) == 12 and digitos.startswith("52"):
        return "521" + digitos[2:]
    return digitos


def hay_sesion_registrada(carpeta=None) -> bool:
    """True solo si el puente Go terminó de emparejar alguna vez.

    El puente Go deja la marca sesion-registrada.json solo cuando
    el emparejamiento terminó. creds.json es de la biblioteca
    anterior (Baileys): esa sesión no sirve para el puente Go,
    así que NO cuenta como registrada; si contara, el programa
    creería que ya hay sesión y nunca pediría código nuevo.
    Los archivos de Baileys no se tocan: quedan intactos como
    respaldo.
    """
    carpeta = Path(carpeta or CARPETA_SESION)
    return (carpeta / "sesion-registrada.json").exists()


def limpiar_sesion_fallida(carpeta=None) -> bool:
    """Borra solo el intento fallido del puente Go, nada más.

    Nunca borra una sesión Go registrada ni los archivos de
    Baileys (creds.json y compañía quedan intactos como
    respaldo): solo quita la base de sesión Go sin registrar
    para que el código nuevo empiece limpio. Devuelve True si
    quitó algo.
    """
    carpeta = Path(carpeta or CARPETA_SESION)
    if hay_sesion_registrada(carpeta) or not carpeta.is_dir():
        return False
    # Protección mínima: jamás tocar una raíz o la carpeta personal.
    resuelta = carpeta.resolve()
    if resuelta.parent == resuelta or resuelta == Path.home().resolve():
        return False
    limpio = False
    for nombre in ("sesion.db", "sesion.db-journal",
                   "sesion.db-wal", "sesion.db-shm"):
        try:
            (carpeta / nombre).unlink()
            limpio = True
        except OSError:
            pass
    try:
        carpeta.rmdir()  # solo si quedó vacía
        limpio = True
    except OSError:
        pass
    return limpio


# --- cola semanal de WhatsApp (separada de Telegram) -------------------
class ColaWhatsApp:
    """Cola persistente propia: cola-whatsapp.json.

    Mismo flujo de aprobación que Telegram, pero archivo y registro
    separados, porque Ann Gt no comparte lo mismo en ambos canales.
    """

    def __init__(self, ruta_cola=None, ruta_registro=None, avisar=print):
        self.ruta_cola = Path(ruta_cola or RUTA_COLA)
        self.ruta_registro = Path(ruta_registro or RUTA_REGISTRO)
        self.avisar = avisar
        self.datos = self._cargar()

    def _cargar(self) -> dict:
        if self.ruta_cola.exists():
            try:
                datos = json.loads(
                    self.ruta_cola.read_text(encoding="utf-8"))
                if isinstance(datos, dict):
                    datos.setdefault("publicaciones", [])
                    datos.setdefault("archivos_importados", [])
                    return datos
            except (ValueError, OSError):
                self.avisar("El archivo de la cola de WhatsApp no se "
                            "pudo leer. Empiezo una cola nueva; "
                            "avísale a Nala.")
        return {"publicaciones": [], "archivos_importados": []}

    def guardar(self) -> None:
        self.ruta_cola.write_text(
            json.dumps(self.datos, ensure_ascii=False, indent=2),
            encoding="utf-8")

    def _conteo_dia(self, fecha: str) -> int:
        return sum(1 for p in self.datos["publicaciones"]
                   if p.get("fecha") == fecha
                   and p.get("estado") in ("pendiente", "publicada"))

    def importar_archivo(self, ruta) -> int:
        ruta = Path(ruta)
        crudo = ruta.read_bytes()
        huella = hashlib.sha256(crudo).hexdigest()
        if huella in self.datos["archivos_importados"]:
            return 0
        try:
            semana = json.loads(crudo.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            self.avisar(f"El archivo {ruta.name} no se pudo leer. "
                        "Pídele a Nala que te lo mande otra vez.")
            return 0
        if _normalizar(semana.get("aprobado")) != "si":
            self.avisar(f"El archivo {ruta.name} no está marcado como "
                        "aprobado por ti, así que no publico nada de "
                        "él en WhatsApp.")
            return 0
        existentes = {(p.get("fecha"), p.get("hora"), p.get("texto"))
                      for p in self.datos["publicaciones"]}
        entraron = 0
        for numero, pub in enumerate(
                semana.get("publicaciones") or [], 1):
            problemas = validar_publicacion_whatsapp(pub)
            if (not problemas
                    and self._conteo_dia(pub["fecha"])
                    >= MAX_PUBLICACIONES_DIA):
                problemas.append(
                    f"ese día ya tiene {MAX_PUBLICACIONES_DIA} "
                    "publicaciones de WhatsApp, que es el máximo "
                    "cuidado")
            if problemas:
                self.avisar(
                    f"La publicación {numero} de {ruta.name} no "
                    "entró porque " + "; ".join(problemas) + ".")
                continue
            clave = (pub["fecha"], pub["hora"], pub.get("texto"))
            if clave in existentes:
                continue
            self.datos["publicaciones"].append({
                "fecha": pub["fecha"], "hora": pub["hora"],
                "tipo": "mensaje",
                "texto": str(pub["texto"]).strip(),
                "estado": "pendiente", "intentos": 0,
            })
            existentes.add(clave)
            entraron += 1
        self.datos["archivos_importados"].append(huella)
        self.datos["publicaciones"].sort(
            key=lambda p: _momento(p) or ahora_mazatlan())
        self.guardar()
        if entraron:
            self.avisar(f"Semana de WhatsApp importada de "
                        f"{ruta.name}: {entraron} publicaciones "
                        "programadas.")
        return entraron

    def buscar_e_importar(self, carpetas=None) -> int:
        if carpetas is None:
            carpetas = [RAIZ, Path.home() / "Downloads",
                        Path.home() / "Descargas"]
        total = 0
        vistos = set()
        for carpeta in carpetas:
            if not carpeta.is_dir():
                continue
            for ruta in sorted(carpeta.glob("semana-whatsapp*.json")):
                if ruta in vistos or "ejemplo" in ruta.name.lower():
                    continue
                vistos.add(ruta)
                total += self.importar_archivo(ruta)
        return total

    def pendientes(self) -> list[dict]:
        return [p for p in self.datos["publicaciones"]
                if p.get("estado") == "pendiente"]

    def publicadas_el(self, fecha: str) -> int:
        return sum(1 for p in self.datos["publicaciones"]
                   if p.get("estado") == "publicada"
                   and str(p.get("publicada_el", "")).startswith(fecha))

    def anunciar_estado(self) -> None:
        pendientes = self.pendientes()
        if not pendientes:
            self.avisar("No hay publicaciones de WhatsApp "
                        "programadas pendientes.")
            return
        siguiente = min(pendientes,
                        key=lambda p: _momento(p) or ahora_mazatlan())
        self.avisar(f"Tienes {len(pendientes)} publicaciones de "
                    "WhatsApp programadas pendientes.")
        self.avisar(f"La siguiente sale el {siguiente['fecha']} "
                    f"a las {siguiente['hora']}, hora de Mazatlán.")

    def _registrar(self, pub: dict, cuando: datetime) -> None:
        linea = (f"{cuando.strftime('%Y-%m-%d %H:%M')} "
                 f"(programada {pub['fecha']} {pub['hora']}) "
                 f"{pub['texto']}\n")
        with self.ruta_registro.open("a", encoding="utf-8") as archivo:
            archivo.write(linea)

    def publicar_vencidas(self, publicar, canal_jid: str,
                          ahora: datetime | None = None,
                          dormir=time.sleep, aleatorio=random.uniform,
                          avisar=None) -> int:
        """Publica lo vencido respetando TODAS las salvaguardas.

        publicar(canal_jid, texto) debe lanzar SesionCerrada si
        WhatsApp cerró la sesión o marcó restricción; en ese caso
        se detiene todo y se propaga la excepción.
        """
        avisar = avisar or self.avisar
        if not es_jid_canal(canal_jid):
            raise ValueError("El destino no es un canal de WhatsApp. "
                             "No publico nada.")
        ahora = ahora or ahora_mazatlan()
        if not dentro_de_horario(ahora):
            return 0  # fuera de horario cuidado: espera a las 9:00
        hoy = ahora.strftime("%Y-%m-%d")
        cupo = MAX_PUBLICACIONES_DIA - self.publicadas_el(hoy)
        if cupo <= 0:
            avisar("Ya salieron las 5 publicaciones de WhatsApp de "
                   "hoy. Las demás esperan a mañana, por cuidado "
                   "de tu número.")
            return 0
        vencidas = []
        for pub in self.pendientes():
            momento = _momento(pub)
            if momento is None or momento > ahora:
                continue
            proximo = pub.get("proximo_intento")
            if proximo:
                try:
                    if datetime.strptime(
                            proximo, "%Y-%m-%d %H:%M").replace(
                            tzinfo=ZONA) > ahora:
                        continue
                except ValueError:
                    pass
            vencidas.append(pub)
        vencidas.sort(key=lambda p: _momento(p) or ahora)
        vencidas = vencidas[:cupo]
        publicadas = 0
        for indice, pub in enumerate(vencidas):
            if indice:
                pausa = aleatorio(PAUSA_MIN_SEGUNDOS,
                                  PAUSA_MAX_SEGUNDOS)
                avisar("Espero unos minutos antes de la siguiente "
                       "publicación de WhatsApp, para no hacer "
                       "ráfaga.")
                dormir(pausa)
                if not dentro_de_horario(ahora_mazatlan()):
                    avisar("Ya pasó el horario cuidado de WhatsApp. "
                           "Lo que falta espera a mañana a las 9:00.")
                    break
            try:
                publicar(canal_jid, pub["texto"])
            except SesionCerrada:
                self.guardar()
                raise
            except Exception as error:
                pub["intentos"] = int(pub.get("intentos") or 0) + 1
                if pub["intentos"] >= MAX_INTENTOS:
                    pub["estado"] = "error"
                    avisar(f"No pude publicar en WhatsApp la del "
                           f"{pub['fecha']} {pub['hora']} después de "
                           f"{MAX_INTENTOS} intentos. Queda marcada "
                           "con error; avísale a Nala.")
                else:
                    siguiente = ahora + ESPERA_REINTENTO
                    pub["proximo_intento"] = siguiente.strftime(
                        "%Y-%m-%d %H:%M")
                    avisar("No pude publicar en WhatsApp todavía "
                           f"({error}). Lo intento otra vez en "
                           "unas horas, sin insistir.")
                self.guardar()
                continue
            pub["estado"] = "publicada"
            pub["publicada_el"] = ahora.strftime("%Y-%m-%d %H:%M")
            pub.pop("proximo_intento", None)
            self.guardar()
            self._registrar(pub, ahora)
            publicadas += 1
            avisar("Publicación publicada en tu canal de WhatsApp: "
                   + pub["texto"])
        return publicadas


# --- puente Go (whatsmeow) ---------------------------------------------
def _comando_puente(raiz=None) -> list:
    """Comando del puente WhatsApp: el ejecutable Go compilado.

    En Windows viaja dentro del programa como
    whatsapp/puente-whatsapp.exe. El puente Node/Baileys quedó
    solo como respaldo de desarrollo si el ejecutable no está.
    """
    raiz = Path(raiz or RAIZ_RECURSOS)
    for candidata in (raiz / "whatsapp" / "puente-whatsapp.exe",
                      raiz / "whatsapp" / "puente-whatsapp"):
        if candidata.exists():
            return [str(candidata)]
    return ["node", str(raiz / "whatsapp" / "puente.mjs")]


class PuenteWhatsApp:
    """Habla con el puente Go (whatsmeow) por líneas JSON.

    El puente solo sabe hacer cuatro cosas: conectar con código de
    emparejamiento, listar canales donde ella es administradora,
    publicar texto en el canal elegido y desconectar. No sabe
    enviar mensajes a personas ni grupos.
    """

    def __init__(self, raiz=None, avisar=print, comando=None,
                 carpeta_sesion=None):
        self.raiz = Path(raiz or RAIZ_RECURSOS)
        self.avisar = avisar
        self.carpeta_sesion = Path(carpeta_sesion or CARPETA_SESION)
        self.comando = comando or _comando_puente(self.raiz)
        self.proceso = None
        self._respuestas = queue.Queue()
        self._eventos = queue.Queue()
        self._siguiente_id = 0
        self._hilo = None

    def arrancar(self):
        if self.proceso and self.proceso.poll() is None:
            return
        # Primer anuncio antes de cualquier espera: abrir el puente
        # puede tardar y Ann Gt no debe escuchar silencio.
        self.avisar("Abriendo la conexión de WhatsApp en tu "
                    "laptop. Espera un momento.")
        entorno = dict(os.environ)
        entorno["CANAL_DATOS_WHATSAPP"] = str(self.carpeta_sesion)
        try:
            self.carpeta_sesion.parent.mkdir(parents=True,
                                             exist_ok=True)
            self.proceso = subprocess.Popen(
                self.comando, cwd=str(RAIZ), env=entorno,
                stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT, text=True,
                encoding="utf-8", errors="replace", bufsize=1)
        except OSError:
            self.proceso = None
            raise SesionCerrada(
                "No pude abrir la conexión de WhatsApp en esta "
                "laptop. No se cerró el programa.")
        self._hilo = threading.Thread(target=self._leer, daemon=True)
        self._hilo.start()

    def _leer(self):
        for linea in self.proceso.stdout:
            linea = linea.strip()
            if not linea:
                continue
            try:
                datos = json.loads(linea)
            except ValueError:
                continue  # ruido de la biblioteca; no se anuncia
            if "respuesta_a" in datos:
                self._respuestas.put(datos)
            elif "evento" in datos:
                self._eventos.put(datos)

    def pedir(self, orden: dict, tiempo_espera=120,
              mensaje_espera=None, aviso_cada=5) -> dict:
        self.arrancar()
        self._siguiente_id += 1
        orden = dict(orden, id=self._siguiente_id)
        try:
            self.proceso.stdin.write(json.dumps(orden) + "\n")
            self.proceso.stdin.flush()
        except (OSError, ValueError):
            raise SesionCerrada(
                "La conexión de WhatsApp se cerró. No se cerró "
                "el programa.")
        limite = time.monotonic() + tiempo_espera
        proximo_aviso = time.monotonic() + aviso_cada
        while time.monotonic() < limite:
            try:
                respuesta = self._respuestas.get(
                    timeout=min(0.5, aviso_cada))
            except queue.Empty:
                if self.proceso.poll() is not None:
                    raise SesionCerrada(
                        "La conexión de WhatsApp se cerró. "
                        "No se cerró el programa.")
                if (mensaje_espera
                        and time.monotonic() >= proximo_aviso):
                    self.avisar(mensaje_espera)
                    proximo_aviso = time.monotonic() + aviso_cada
                continue
            if respuesta.get("respuesta_a") == orden["id"]:
                if not respuesta.get("ok"):
                    mensaje = str(respuesta.get("error") or
                                  "WhatsApp no respondió.")
                    # Nunca anunciar el error técnico a Ann Gt.
                    if ("graphql" in mensaje.lower()
                            or "bad request" in mensaje.lower()):
                        mensaje = ("WhatsApp no pudo leer eso "
                                   "ahorita.")
                    if respuesta.get("sesion_cerrada"):
                        raise SesionCerrada(mensaje)
                    raise RuntimeError(mensaje)
                return respuesta
        raise TimeoutError("WhatsApp tardó demasiado en responder.")

    def esperar_evento(self, nombres, tiempo_espera=180,
                       mensaje_espera=None, aviso_cada=5):
        limite = time.monotonic() + tiempo_espera
        proximo_aviso = time.monotonic() + aviso_cada
        while time.monotonic() < limite:
            try:
                evento = self._eventos.get(
                    timeout=min(0.5, aviso_cada))
            except queue.Empty:
                if self.proceso and self.proceso.poll() is not None:
                    return {"evento": "sesion_cerrada",
                            "motivo": "La conexión de WhatsApp se "
                                      "cerró. No se cerró el "
                                      "programa."}
                if (mensaje_espera
                        and time.monotonic() >= proximo_aviso):
                    self.avisar(mensaje_espera)
                    proximo_aviso = time.monotonic() + aviso_cada
                continue
            if evento.get("evento") in nombres:
                return evento
            if evento.get("evento") in ("sesion_cerrada",
                                        "restriccion",
                                        "error_emparejamiento"):
                return evento
        return None

    def _fallo_conexion(self, motivo: str):
        """Cierra el puente y limpia solo un intento no registrado."""
        registrada = hay_sesion_registrada(self.carpeta_sesion)
        self.cerrar()
        if registrada:
            raise SesionCerrada(motivo)
        limpiar_sesion_fallida(self.carpeta_sesion)
        raise ErrorEmparejamiento(motivo)

    def conectar(self, telefono: str, avisar_codigo,
                 tiempo_espera=180, aviso_cada=5) -> dict:
        """Empareja con código de 8 caracteres o reusa la sesión."""
        registrada = hay_sesion_registrada(self.carpeta_sesion)
        numero = normalizar_telefono_emparejamiento(telefono)
        if not registrada:
            if len(numero) < 10:
                raise ErrorEmparejamiento(
                    "Falta el número de WhatsApp para pedir el código.")
            # Un intento Go anterior fallido deja su base sin
            # registrar, que estorba al código nuevo: se quita
            # solo eso. Los archivos de Baileys quedan intactos
            # y una sesión Go registrada nunca pasa por aquí.
            if self.proceso and self.proceso.poll() is None:
                self.cerrar()
            limpiar_sesion_fallida(self.carpeta_sesion)
            self.avisar(
                "Voy a pedir el código para tu número terminado en "
                + numero[-4:] + ".")
        try:
            self.arrancar()
            self.pedir(
                {"orden": "conectar", "telefono": numero},
                tiempo_espera=min(30, tiempo_espera),
                aviso_cada=aviso_cada,
                mensaje_espera=(
                    "Sigo abriendo tu WhatsApp, espera. "
                    "No se cerró el programa."))
        except Exception as error:
            self._fallo_conexion(
                "WhatsApp no aceptó empezar el emparejamiento. "
                + str(error))
        limite = time.monotonic() + tiempo_espera
        codigo_anunciado = False
        while True:
            restante = limite - time.monotonic()
            if restante <= 0:
                self._fallo_conexion(
                    "El código de emparejamiento venció o WhatsApp "
                    "no lo aceptó.")
            if registrada:
                espera = ("Sigo conectando tu sesión guardada de "
                          "WhatsApp, espera. No se cerró el "
                          "programa.")
            elif codigo_anunciado:
                espera = ("Sigo esperando que escribas el código "
                          "en tu teléfono, espera. No se cerró "
                          "el programa.")
            else:
                espera = ("Sigo esperando el código de "
                          "emparejamiento de WhatsApp, espera. "
                          "No se cerró el programa.")
            evento = self.esperar_evento(
                {"codigo_emparejamiento", "conectado"},
                tiempo_espera=restante, mensaje_espera=espera,
                aviso_cada=aviso_cada)
            if evento is None:
                self._fallo_conexion(
                    "El código de emparejamiento venció o WhatsApp "
                    "no lo aceptó.")
            if evento["evento"] == "codigo_emparejamiento":
                codigo_anunciado = True
                avisar_codigo(evento.get("codigo", ""))
                continue
            if evento["evento"] == "conectado":
                return evento
            self._fallo_conexion(evento.get(
                "motivo", "WhatsApp no aceptó el emparejamiento."))

    def listar_canales(self) -> list[dict]:
        # Límite corto por intento: si WhatsApp no responde en
        # 20 segundos, se anuncia y se ofrecen opciones; jamás
        # se queda buscando en silencio.
        respuesta = self.pedir({"orden": "listar_canales"},
                               tiempo_espera=20)
        return respuesta.get("canales") or []

    def canal_por_enlace(self, enlace: str) -> dict | None:
        respuesta = self.pedir(
            {"orden": "canal_por_enlace", "enlace": enlace},
            tiempo_espera=20)
        return respuesta.get("canal")

    def fijar_canal(self, canal_jid: str) -> None:
        if not es_jid_canal(canal_jid):
            raise ValueError("Eso no es un canal de WhatsApp.")
        self.pedir({"orden": "fijar_canal", "canal": canal_jid},
                   tiempo_espera=30,
                   mensaje_espera=("Sigo fijando tu canal de "
                                   "WhatsApp, espera."))

    def publicar(self, canal_jid: str, texto: str) -> None:
        if not es_jid_canal(canal_jid):
            raise ValueError("El destino no es un canal de WhatsApp. "
                             "No publico nada.")
        self.pedir({"orden": "publicar", "canal": canal_jid,
                    "texto": texto}, tiempo_espera=90,
                   mensaje_espera=("Sigo publicando en tu canal "
                                   "de WhatsApp, espera."))

    def desconectar(self) -> None:
        try:
            self.pedir({"orden": "desconectar"}, tiempo_espera=30,
                       mensaje_espera=("Sigo desconectando "
                                       "WhatsApp, espera."))
        finally:
            self.cerrar()

    def cerrar(self) -> None:
        if self.proceso and self.proceso.poll() is None:
            try:
                self.proceso.stdin.write(
                    json.dumps({"orden": "salir"}) + "\n")
                self.proceso.stdin.flush()
                self.proceso.wait(timeout=5)
            except Exception:
                self.proceso.kill()
        self.proceso = None
