"""Capa de conexión con Telegram.

El resto del programa solo conoce la interfaz ClienteClub. Detrás hay
dos implementaciones:

- ClienteSimulado: no se conecta a nada; guarda lo que se enviaría.
  Sirve para probar bienvenidas y avisos sin cuenta real.
- ClienteTdlib: TDLib real (biblioteca oficial de Telegram) por su
  interfaz JSON, cargando la librería nativa libtdjson con ctypes.
  La librería viene en el paquete python-telegram (pip) o se puede
  indicar su ruta con TDLIB_LIBRARY_PATH.

Ninguna credencial vive en este archivo: llegan por Config.
"""
import ctypes
import ctypes.util
import json
import time
from pathlib import Path
from typing import Callable, Protocol

from .config import Config


class ClienteClub(Protocol):
    def enviar_mensaje(self, chat_id: int, texto: str) -> dict: ...
    def enviar_encuesta(self, chat_id: int, pregunta: str,
                        opciones: list[str]) -> dict: ...
    def escuchar(self, al_recibir: Callable[[dict], None]) -> None: ...
    def cerrar(self) -> None: ...


class ClienteSimulado:
    """Cliente falso para pruebas y demostración. No toca Telegram."""

    def __init__(self):
        self.enviados: list[dict] = []
        self._al_recibir = None

    def enviar_mensaje(self, chat_id: int, texto: str) -> dict:
        mensaje = {"chat_id": chat_id, "texto": texto}
        self.enviados.append(mensaje)
        return {"@type": "message", "chat_id": chat_id, "simulado": True}

    def enviar_encuesta(self, chat_id: int, pregunta: str,
                        opciones: list[str]) -> dict:
        mensaje = {"chat_id": chat_id, "tipo": "encuesta",
                   "pregunta": pregunta, "opciones": list(opciones)}
        self.enviados.append(mensaje)
        return {"@type": "message", "chat_id": chat_id, "simulado": True}

    def escuchar(self, al_recibir, al_pasar_el_tiempo=None):
        self._al_recibir = al_recibir
        self._al_pasar_el_tiempo = al_pasar_el_tiempo

    def buscar_chat_publico(self, usuario: str) -> dict:
        return {"@type": "chat", "id": -1000000000001,
                "title": "Ann gt ❄️ 🌊🌨️ (simulado)",
                "type": {"@type": "chatTypeSupergroup",
                         "supergroup_id": 1234567890, "is_channel": True}}

    def grupo_vinculado(self, chat: dict) -> int | None:
        return -1000000000002

    def esperar_autorizado(self, segundos: float = 300) -> bool:
        return True

    def inyectar_actualizacion(self, actualizacion: dict) -> None:
        """Mete una actualización falsa como si viniera de Telegram."""
        if self._al_recibir:
            self._al_recibir(actualizacion)

    def cerrar(self) -> None:
        pass


def _buscar_biblioteca(config: Config) -> str:
    if config.biblioteca_tdlib:
        return config.biblioteca_tdlib
    # Paquete Windows: tdjson.dll va junto al programa.
    from .rutas import carpeta_recursos

    raiz = carpeta_recursos()
    for nombre in ("tdjson.dll", "libtdjson.so", "libtdjson.dylib"):
        candidata = raiz / nombre
        if candidata.exists():
            return str(candidata)
    try:  # el paquete python-telegram trae libtdjson incluida
        import telegram

        candidata = Path(telegram.__file__).parent / "lib" / "libtdjson.so"
        if candidata.exists():
            return str(candidata)
        candidata_dll = Path(telegram.__file__).parent / "lib" / "tdjson.dll"
        if candidata_dll.exists():
            return str(candidata_dll)
    except ImportError:
        pass
    encontrada = ctypes.util.find_library("tdjson")
    if encontrada:
        return encontrada
    raise RuntimeError(
        "No se encontró la librería nativa de TDLib (libtdjson). "
        "Instala el paquete python-telegram o indica TDLIB_LIBRARY_PATH."
    )


def peticiones_silencio_tdlib(directorio_datos: str) -> list[dict]:
    """Peticiones para que TDLib no llene la consola de registros.

    NVDA lee todo lo que sale en la ventana: los registros internos
    de TDLib (Client.cpp, FileManager.cpp) tapan los anuncios del
    programa. Se mandan a un archivo en la carpeta de datos y se
    baja la verbosidad a 0. Los errores de Telegram siguen llegando
    como actualizaciones y el programa los anuncia en español.
    """
    ruta_registro = str(Path(directorio_datos) / "registro-tdlib.txt")
    return [
        {"@type": "setLogStream",
         "log_stream": {"@type": "logStreamFile",
                        "path": ruta_registro,
                        "max_file_size": 1048576,
                        "redirect_stderr": True}},
        {"@type": "setLogVerbosityLevel", "new_verbosity_level": 0},
    ]


class ClienteTdlib:
    """TDLib real por su interfaz JSON (td_json_client).

    pedir_dato(nombre) se llama cuando TDLib necesita algo de la
    persona: 'telefono', 'codigo' o 'contrasena' (verificación en
    dos pasos). Así el código y la contraseña los mete Ann Gt en el
    momento; nunca se guardan en archivos.
    """

    def __init__(self, config: Config, pedir_dato: Callable[[str], str],
                 avisar: Callable[[str], None] = print):
        self.config = config
        self.pedir_dato = pedir_dato
        self.avisar = avisar
        self._lib = ctypes.CDLL(_buscar_biblioteca(config))
        self._lib.td_json_client_create.restype = ctypes.c_void_p
        self._lib.td_json_client_send.argtypes = [ctypes.c_void_p, ctypes.c_char_p]
        self._lib.td_json_client_receive.argtypes = [ctypes.c_void_p, ctypes.c_double]
        self._lib.td_json_client_receive.restype = ctypes.c_char_p
        self._lib.td_json_client_execute.argtypes = [ctypes.c_void_p, ctypes.c_char_p]
        self._lib.td_json_client_execute.restype = ctypes.c_char_p
        self._lib.td_json_client_destroy.argtypes = [ctypes.c_void_p]
        # Silenciar registros ANTES de crear el cliente: si no, la
        # consola se llena de texto interno que NVDA lee sin parar.
        for peticion in peticiones_silencio_tdlib(
                config.directorio_datos):
            self._lib.td_json_client_execute(
                None, json.dumps(peticion).encode("utf-8"))
        self._cliente = self._lib.td_json_client_create()
        self._extra = 0
        self.autorizado = False
        self.ultimo_error = None

    # --- transporte JSON -------------------------------------------------
    def _enviar(self, peticion: dict) -> None:
        datos = json.dumps(peticion).encode("utf-8")
        self._lib.td_json_client_send(self._cliente, datos)

    def _recibir(self, espera: float = 1.0) -> dict | None:
        crudo = self._lib.td_json_client_receive(self._cliente, espera)
        if not crudo:
            return None
        return json.loads(crudo.decode("utf-8"))

    def llamar(self, metodo: str, espera_total: float = 120,
               aviso_cada: float = 15, mensaje_espera: str | None = None,
               **parametros) -> dict:
        """Llama un método de TDLib y espera su respuesta.

        La espera es larga y anunciada: cada aviso_cada segundos se
        dice mensaje_espera para que Ann Gt sepa que el programa
        sigue trabajando y no se quedó colgado en silencio.
        """
        self._extra += 1
        marca = f"club-{self._extra}"
        self._enviar({"@type": metodo, "@extra": marca, **parametros})
        inicio = time.time()
        limite = inicio + espera_total
        proximo_aviso = inicio + aviso_cada
        while time.time() < limite:
            respuesta = self._recibir(1.0)
            if respuesta and respuesta.get("@extra") == marca:
                return respuesta
            if respuesta:
                self._procesar_actualizacion(respuesta, None)
            if mensaje_espera and time.time() >= proximo_aviso:
                self.avisar(mensaje_espera)
                proximo_aviso = time.time() + aviso_cada
        raise TimeoutError(
            f"Telegram no respondió a {metodo} en "
            f"{int(espera_total)} segundos.")

    # --- autorización ----------------------------------------------------
    def _parametros_tdlib(self) -> dict:
        return {
            "@type": "setTdlibParameters",
            "use_test_dc": False,
            "database_directory": self.config.directorio_datos,
            "files_directory": str(Path(self.config.directorio_datos) / "archivos"),
            "database_encryption_key": "",
            "use_file_database": True,
            "use_chat_info_database": True,
            "use_message_database": True,
            "use_secret_chats": False,
            "api_id": self.config.api_id,
            "api_hash": self.config.api_hash,
            "system_language_code": "es",
            "device_model": "Club de fans Ann Gt",
            "system_version": "",
            "application_version": "0.2.0",
        }

    def _procesar_actualizacion(self, actualizacion: dict,
                                al_recibir) -> None:
        tipo = actualizacion.get("@type")
        if tipo == "error":
            self.ultimo_error = actualizacion
            mensaje = actualizacion.get("message", "")
            self.avisar("Telegram respondió con un problema: " + mensaje)
            self.avisar("Revisa el dato que acabas de escribir e inténtalo "
                        "de nuevo. Si se repite, cierra con Control más C "
                        "y avísale a Nala qué mensaje salió.")
        elif tipo == "updateAuthorizationState":
            estado = actualizacion["authorization_state"]["@type"]
            self._responder_autorizacion(estado)
        elif al_recibir:
            al_recibir(actualizacion)

    def _responder_autorizacion(self, estado: str) -> None:
        if estado == "authorizationStateWaitTdlibParameters":
            self._enviar(self._parametros_tdlib())
        elif estado == "authorizationStateWaitPhoneNumber":
            telefono = self.config.telefono or self.pedir_dato("telefono")
            self._enviar({
                "@type": "setAuthenticationPhoneNumber",
                "phone_number": telefono,
            })
        elif estado == "authorizationStateWaitCode":
            self.avisar("Telegram mandó un código a tu aplicación.")
            self._enviar({
                "@type": "checkAuthenticationCode",
                "code": self.pedir_dato("codigo"),
            })
        elif estado == "authorizationStateWaitPassword":
            self._enviar({
                "@type": "checkAuthenticationPassword",
                "password": self.pedir_dato("contrasena"),
            })
        elif estado == "authorizationStateReady":
            self.autorizado = True
            self.avisar("Cuenta conectada. El club está trabajando.")
        elif estado == "authorizationStateClosed":
            self.autorizado = False

    # --- interfaz ClienteClub -------------------------------------------
    def enviar_mensaje(self, chat_id: int, texto: str) -> dict:
        return self.llamar(
            "sendMessage",
            chat_id=chat_id,
            input_message_content={
                "@type": "inputMessageText",
                "text": {"@type": "formattedText", "text": texto, "entities": []},
                "disable_web_page_preview": True,
                "clear_draft": True,
            },
        )

    def enviar_encuesta(self, chat_id: int, pregunta: str,
                        opciones: list[str]) -> dict:
        """Encuesta NATIVA de Telegram: sendMessage + inputMessagePoll.

        Esquema oficial TDLib: question/options como formattedText,
        is_anonymous True (obligatorio en canales), pollTypeRegular
        sin respuestas múltiples. Nunca se manda como texto A/B/C.
        """
        pregunta = str(pregunta).strip()
        opciones = [str(o).strip() for o in opciones if str(o).strip()]
        if not pregunta or len(pregunta) > 255:
            raise ValueError("La pregunta de la encuesta debe tener "
                             "entre 1 y 255 letras.")
        if not 2 <= len(opciones) <= 10 or any(
                len(o) > 100 for o in opciones):
            raise ValueError("La encuesta necesita entre 2 y 10 "
                             "opciones de máximo 100 letras.")
        return self.llamar(
            "sendMessage",
            chat_id=chat_id,
            input_message_content={
                "@type": "inputMessagePoll",
                "question": {"@type": "formattedText",
                             "text": pregunta, "entities": []},
                "options": [{"@type": "formattedText", "text": opcion,
                             "entities": []} for opcion in opciones],
                "is_anonymous": True,
                "type": {"@type": "pollTypeRegular",
                         "allow_multiple_answers": False},
                "open_period": 0,
                "close_date": 0,
                "is_closed": False,
            },
        )

    def esperar_autorizado(self, segundos: float = 600) -> bool:
        """Atiende la autorización hasta quedar listo o agotar el tiempo."""
        limite = time.time() + segundos
        while not self.autorizado and time.time() < limite:
            actualizacion = self._recibir(1.0)
            if actualizacion:
                self._procesar_actualizacion(actualizacion, None)
        return self.autorizado

    def buscar_chat_publico(self, usuario: str,
                            espera_total: float = 120) -> dict:
        """Busca un canal o grupo público por su enlace, sin arroba.

        Espera larga anunciada cada 15 segundos: buscar el canal
        puede tardar y Ann Gt debe escuchar que sigue buscando.
        """
        return self.llamar(
            "searchPublicChat", espera_total=espera_total,
            aviso_cada=15,
            mensaje_espera=("Sigo buscando tu canal, espera. "
                            "Telegram está tardando, pero sigo aquí."),
            username=usuario)

    def grupo_vinculado(self, chat: dict) -> int | None:
        """Id del grupo de comentarios pegado al canal, si existe."""
        tipo = chat.get("type", {})
        supergroup_id = tipo.get("supergroup_id")
        if not supergroup_id:
            return None
        info = self.llamar("getSupergroupFullInfo",
                           supergroup_id=supergroup_id)
        vinculado = info.get("linked_chat_id")
        return int(vinculado) if vinculado else None

    def escuchar(self, al_recibir: Callable[[dict], None],
                 al_pasar_el_tiempo: Callable[[], None] | None = None) -> None:
        """Bucle principal: autorización, actualizaciones y reloj.

        al_pasar_el_tiempo se llama en cada vuelta (más o menos cada
        segundo); ahí la cola revisa si toca publicar algo.
        """
        while True:
            actualizacion = self._recibir(1.0)
            if actualizacion:
                self._procesar_actualizacion(actualizacion, al_recibir)
            if al_pasar_el_tiempo:
                al_pasar_el_tiempo()

    def cerrar(self) -> None:
        if self._cliente:
            self._enviar({"@type": "close"})
            self._lib.td_json_client_destroy(self._cliente)
            self._cliente = None
