"""Pruebas del asistente accesible, en modo simulado."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import asistente
from club.cliente import ClienteSimulado


def entrada_script(respuestas):
    iterador = iter(respuestas)
    return lambda texto="": next(iterador)


class AsistenteSimulado(unittest.TestCase):
    def test_sin_publicar_si_dice_no(self):
        cliente = ClienteSimulado()
        codigo = asistente.asistente(
            entrada=entrada_script(["NO"]), cliente=cliente,
            simulado=True)
        self.assertEqual(codigo, 0)
        self.assertEqual(cliente.enviados, [])

    def test_publica_solo_si_dice_si(self):
        cliente = ClienteSimulado()
        codigo = asistente.asistente(
            entrada=entrada_script(["SI"]), cliente=cliente,
            simulado=True)
        self.assertEqual(codigo, 0)
        self.assertEqual(len(cliente.enviados), 1)
        self.assertIn("prueba", cliente.enviados[0]["texto"])

    def test_validaciones_de_datos(self):
        from club.config import Config
        config = Config()
        asistente.pedir_api_id(
            config, entrada_script(["abc", "12345678"]))
        self.assertEqual(config.api_id, 12345678)
        asistente.pedir_api_hash(
            config, entrada_script(["corta", "a" * 32]))
        self.assertEqual(config.api_hash, "a" * 32)
        asistente.pedir_telefono(
            config, entrada_script(["123", "+52 667 123 4567"]))
        self.assertEqual(config.telefono, "+526671234567")


if __name__ == "__main__":
    unittest.main()


class CanalGuardadoYBusqueda(unittest.TestCase):
    def test_canal_guardado_no_busca_de_nuevo(self):
        from club.config import Config
        class ClienteQueNoDebeBuscar:
            def buscar_chat_publico(self, usuario):
                raise AssertionError("no debió buscar")
        config = Config(canal_id=-100123, canal_usuario="anngt_oficial")
        self.assertTrue(asistente.identificar_canal(
            ClienteQueNoDebeBuscar(), config, guardar=False))

    def test_busqueda_con_reintentos_anunciados(self):
        from club.config import Config
        class ClienteLento:
            def __init__(self):
                self.intentos = 0
            def buscar_chat_publico(self, usuario):
                self.intentos += 1
                if self.intentos < 3:
                    raise TimeoutError("Telegram no respondió")
                return {"@type": "chat", "id": -100999,
                        "title": "Ann gt"}
            def grupo_vinculado(self, chat):
                return None
        config = Config(canal_usuario="anngt_oficial")
        cliente = ClienteLento()
        self.assertTrue(asistente.identificar_canal(
            cliente, config, guardar=False, dormir=lambda s: None))
        self.assertEqual(cliente.intentos, 3)
        self.assertEqual(config.canal_id, -100999)

    def test_busqueda_fallida_no_cierra(self):
        from club.config import Config
        class ClienteSinRed:
            def buscar_chat_publico(self, usuario):
                raise TimeoutError("sin respuesta")
        config = Config(canal_usuario="anngt_oficial")
        self.assertFalse(asistente.identificar_canal(
            ClienteSinRed(), config, guardar=False,
            dormir=lambda s: None))
