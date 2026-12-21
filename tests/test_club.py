"""Pruebas de la Parte 1, sin cuenta real de Telegram."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from club.club import ClubFans
from club.cliente import ClienteSimulado
from club.config import Config, cargar_config
from club.textos import cargar_textos, validar_aviso

CANAL = -1001234567890
GRUPO = -1009876543210
OTRO_CHAT = -1005555555555


def club_de_prueba():
    config = Config(canal_id=CANAL, grupo_id=GRUPO)
    cliente = ClienteSimulado()
    club = ClubFans(cliente, config, cargar_textos(), avisar=lambda *_: None)
    cliente.escuchar(club.procesar_actualizacion)
    return club, cliente


def fan_nuevo(chat_id, usuario_id=111, nombre="Valentina"):
    return {
        "@type": "updateChatMember",
        "chat_id": chat_id,
        "new_chat_member": {
            "member_id": {"@type": "messageSenderUser", "user_id": usuario_id},
            "status": {"@type": "chatMemberStatusMember"},
            "nombre": nombre,
        },
    }


class Bienvenidas(unittest.TestCase):
    def test_bienvenida_en_el_canal(self):
        club, cliente = club_de_prueba()
        cliente.inyectar_actualizacion(fan_nuevo(CANAL))
        self.assertEqual(len(cliente.enviados), 1)
        self.assertEqual(cliente.enviados[0]["chat_id"], CANAL)
        self.assertIn("Valentina", cliente.enviados[0]["texto"])
        self.assertIn("🌨️🌊", cliente.enviados[0]["texto"])

    def test_sin_duplicados(self):
        club, cliente = club_de_prueba()
        cliente.inyectar_actualizacion(fan_nuevo(CANAL))
        cliente.inyectar_actualizacion(fan_nuevo(CANAL))
        self.assertEqual(len(cliente.enviados), 1)

    def test_nada_fuera_del_club(self):
        club, cliente = club_de_prueba()
        cliente.inyectar_actualizacion(fan_nuevo(OTRO_CHAT))
        self.assertEqual(cliente.enviados, [])

    def test_bienvenida_por_enlace_en_grupo(self):
        club, cliente = club_de_prueba()
        cliente.inyectar_actualizacion({
            "@type": "updateNewMessage",
            "message": {
                "chat_id": GRUPO,
                "sender_id": {"@type": "messageSenderUser", "user_id": 222},
                "content": {"@type": "messageChatJoinByLink", "nombre": "Sofía"},
            },
        })
        self.assertEqual(len(cliente.enviados), 1)
        self.assertIn("Sofía", cliente.enviados[0]["texto"])


class Avisos(unittest.TestCase):
    def test_aviso_valido_se_publica_en_el_canal(self):
        club, cliente = club_de_prueba()
        club.publicar_aviso("Video nuevo 🌨️🌊 #AnnGt #PopLatinoUrbano")
        self.assertEqual(cliente.enviados[0]["chat_id"], CANAL)

    def test_maximo_cinco_hashtags(self):
        club, cliente = club_de_prueba()
        with self.assertRaises(ValueError):
            club.publicar_aviso("Hola #a #b #c #d #e #f")
        self.assertEqual(cliente.enviados, [])

    def test_sin_parati(self):
        self.assertTrue(validar_aviso("Hola #ParaTi"))

    def test_aviso_vacio(self):
        self.assertTrue(validar_aviso("   "))


class Configuracion(unittest.TestCase):
    def test_sin_credenciales_se_reportan(self):
        config = Config()
        self.assertEqual(
            set(config.faltan_credenciales()),
            {"api_id", "api_hash", "telefono"})

    def test_cargar_sin_archivo_local_no_revienta(self):
        config = cargar_config(Path("/tmp/no-existe-config.json"))
        self.assertEqual(config.canal_usuario, "anngt_oficial")


if __name__ == "__main__":
    unittest.main()


class TestSilencioTdlib(unittest.TestCase):
    def test_registros_a_archivo_y_verbosidad_cero(self):
        from club.cliente import peticiones_silencio_tdlib
        peticiones = peticiones_silencio_tdlib("datos-tdlib")
        self.assertEqual(peticiones[0]["@type"], "setLogStream")
        self.assertTrue(peticiones[0]["log_stream"]["path"]
                        .endswith("registro-tdlib.txt"))
        self.assertEqual(peticiones[1],
                         {"@type": "setLogVerbosityLevel",
                          "new_verbosity_level": 0})


class TestEsperaAnunciada(unittest.TestCase):
    def test_llamar_avisa_mientras_espera(self):
        from club.cliente import ClienteTdlib
        cliente = ClienteTdlib.__new__(ClienteTdlib)
        cliente._extra = 0
        avisos = []
        cliente.avisar = avisos.append
        cliente._enviar = lambda peticion: None
        respuestas = [None, None,
                      {"@type": "chat", "id": 1, "@extra": "club-1"}]
        cliente._recibir = lambda espera=1.0: (
            respuestas.pop(0) if respuestas else None)
        cliente._procesar_actualizacion = lambda a, r: None
        resultado = cliente.llamar(
            "searchPublicChat", espera_total=5, aviso_cada=0,
            mensaje_espera="Sigo buscando tu canal, espera.",
            username="anngt_oficial")
        self.assertEqual(resultado["id"], 1)
        self.assertTrue(any("Sigo buscando" in a for a in avisos))
