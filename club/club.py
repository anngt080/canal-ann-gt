"""Lógica del Club de fans Ann Gt (Parte 1).

Reglas duras:
- Solo actúa en el canal y el grupo configurados. Nada de mensajes
  a desconocidos ni a otros chats.
- Bienvenida una sola vez por fan (sin duplicados).
- Avisos solo con texto aprobado y máximo 5 hashtags, sin #ParaTi.
"""
import time

from .cliente import ClienteClub
from .config import Config
from .textos import texto_bienvenida, validar_aviso


class ClubFans:
    def __init__(self, cliente: ClienteClub, config: Config, textos: dict,
                 avisar=print):
        self.cliente = cliente
        self.config = config
        self.textos = textos
        self.avisar = avisar
        self._bienvenidos: set[tuple[int, int]] = set()
        self._contador_bienvenidas = 0
        self._ultima_bienvenida = 0.0

    @property
    def chats_permitidos(self) -> set[int]:
        return {c for c in (self.config.canal_id, self.config.grupo_id) if c}

    # --- bienvenidas -----------------------------------------------------
    def _dar_bienvenida(self, chat_id: int, usuario_id: int, nombre: str):
        if chat_id not in self.chats_permitidos:
            return None
        clave = (chat_id, usuario_id)
        if clave in self._bienvenidos:
            return None
        # Calma entre bienvenidas: nada de ráfagas que parezcan spam.
        ahora = time.time()
        if ahora - self._ultima_bienvenida < 2:
            time.sleep(2 - (ahora - self._ultima_bienvenida))
        texto = texto_bienvenida(
            self.textos, nombre, self._contador_bienvenidas)
        resultado = self.cliente.enviar_mensaje(chat_id, texto)
        self._bienvenidos.add(clave)
        self._contador_bienvenidas += 1
        self._ultima_bienvenida = time.time()
        self.avisar(f"Bienvenida enviada a {nombre or usuario_id}.")
        return resultado

    def procesar_actualizacion(self, actualizacion: dict):
        """Reacciona a fans nuevos que entren al canal o al grupo."""
        tipo = actualizacion.get("@type")

        if tipo == "updateChatMember":
            nuevo = actualizacion.get("new_chat_member", {})
            estado = nuevo.get("status", {}).get("@type", "")
            if estado in ("chatMemberStatusMember",
                          "chatMemberStatusAdministrator",
                          "chatMemberStatusCreator"):
                usuario_id = nuevo.get("member_id", {}).get("user_id")
                nombre = nuevo.get("nombre", "")
                if usuario_id:
                    return self._dar_bienvenida(
                        actualizacion["chat_id"], usuario_id, nombre)

        if tipo == "updateNewMessage":
            mensaje = actualizacion.get("message", {})
            contenido = mensaje.get("content", {})
            if contenido.get("@type") in ("messageChatJoinByLink",
                                          "messageChatAddMembers"):
                chat_id = mensaje.get("chat_id")
                remitente = mensaje.get("sender_id", {})
                usuario_id = remitente.get("user_id")
                nombre = contenido.get("nombre", "")
                if chat_id and usuario_id:
                    return self._dar_bienvenida(chat_id, usuario_id, nombre)
        return None

    # --- avisos ----------------------------------------------------------
    def publicar_aviso(self, texto: str) -> dict:
        problemas = validar_aviso(texto)
        if problemas:
            raise ValueError("Aviso no válido: " + " ".join(problemas))
        if not self.config.canal_id:
            raise ValueError(
                "Falta el id del canal (CLUB_CANAL_ID) para publicar.")
        resultado = self.cliente.enviar_mensaje(self.config.canal_id, texto)
        self.avisar("Aviso publicado en el canal.")
        return resultado
