"""Pruebas del asistente accesible, en modo simulado."""
import sys
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import asistente
from club import whatsapp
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


class MenuWhatsAppSinSilencio(unittest.TestCase):
    def test_primer_anuncio_inmediato_y_salida_al_menu(self):
        anuncios = []
        original = asistente.decir
        asistente.decir = anuncios.append
        try:
            codigo = asistente.menu_whatsapp(
                entrada=entrada_script(["5"]))
        finally:
            asistente.decir = original
        self.assertEqual(codigo, 0)
        self.assertEqual(anuncios[0], "WhatsApp, tu canal.")

    def test_fallo_en_whatsapp_anuncia_y_vuelve(self):
        anuncios = []
        original = (asistente.decir, whatsapp.cargar_estado)
        asistente.decir = anuncios.append
        whatsapp.cargar_estado = lambda: (_ for _ in ()).throw(
            RuntimeError("boom"))
        try:
            codigo = asistente.menu_whatsapp(
                entrada=entrada_script(["5"]))
        finally:
            asistente.decir, whatsapp.cargar_estado = original
        self.assertEqual(codigo, 0)
        self.assertEqual(anuncios[0], "WhatsApp, tu canal.")
        self.assertTrue(any("Vuelves al" in a for a in anuncios))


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


class ReintentoWhatsApp(unittest.TestCase):
    def test_fallo_anuncia_causas_y_reintenta_sin_cerrar(self):
        anuncios = []

        class PuenteFalso:
            def __init__(self, falla):
                self.falla = falla
                self.cerrado = False

            def conectar(self, telefono, avisar_codigo):
                if self.falla:
                    raise whatsapp.ErrorEmparejamiento(
                        "WhatsApp no aceptó el código.")
                return {"evento": "conectado"}

            def fijar_canal(self, canal_jid):
                self.canal = canal_jid

            def cerrar(self):
                self.cerrado = True

        primero = PuenteFalso(falla=True)
        segundo = PuenteFalso(falla=False)
        estado = {"canal_jid": "120363000000000000@newsletter",
                  "canal_nombre": "Ann Gt"}
        original = (asistente.decir, whatsapp.cargar_estado,
                    whatsapp.guardar_estado,
                    whatsapp.hay_sesion_registrada)
        asistente.decir = anuncios.append
        whatsapp.cargar_estado = lambda: dict(estado)
        whatsapp.guardar_estado = lambda datos: None
        whatsapp.hay_sesion_registrada = lambda: False
        try:
            puente = asistente.conectar_whatsapp(
                entrada=entrada_script(
                    ["SI", "+52 667 123 4567", "1"]),
                puente=primero,
                fabrica_puente=lambda: segundo)
        finally:
            (asistente.decir, whatsapp.cargar_estado,
             whatsapp.guardar_estado,
             whatsapp.hay_sesion_registrada) = original
        self.assertIs(puente, segundo)
        texto = "\n".join(anuncios)
        self.assertIn("dura unos 3 minutos", texto)
        self.assertIn("límite de dispositivos vinculados", texto)
        self.assertIn("intentarlo otra vez", texto)


class EleccionCanalWhatsApp(unittest.TestCase):
    CANAL = {"jid": "120363000000000000@newsletter",
             "nombre": "Ann Gt", "es_admin": True}

    def _correr(self, puente, respuestas, **opciones):
        anuncios = []
        estado = {}
        original = (asistente.decir, whatsapp.guardar_estado)
        asistente.decir = anuncios.append
        whatsapp.guardar_estado = lambda datos: None
        try:
            ok = asistente._elegir_canal_whatsapp(
                puente, estado,
                entrada=entrada_script(respuestas),
                dormir=lambda s: None, **opciones)
        finally:
            asistente.decir, whatsapp.guardar_estado = original
        return ok, estado, "\n".join(anuncios)

    def test_lista_llega_tras_reintentar_y_elige_por_numero(self):
        canal = self.CANAL

        class PuenteLento:
            def __init__(self):
                self.llamadas = 0

            def listar_canales(self):
                self.llamadas += 1
                return [] if self.llamadas < 3 else [canal]

        puente = PuenteLento()
        ok, estado, texto = self._correr(puente, ["1"])
        self.assertTrue(ok)
        self.assertEqual(puente.llamadas, 3)
        self.assertEqual(estado["canal_jid"], canal["jid"])
        self.assertIn("sincroniza", texto)
        self.assertIn("1. Ann Gt.", texto)

    def test_enlace_roto_no_muestra_error_tecnico_y_vuelve_a_lista(self):
        canal = self.CANAL

        class PuenteEnlaceRoto:
            def __init__(self):
                self.llamadas = 0

            def listar_canales(self):
                self.llamadas += 1
                # Vacía en los 3 primeros intentos; tras el enlace
                # roto, la lista ya trae su canal.
                return [] if self.llamadas <= 3 else [canal]

            def canal_por_enlace(self, enlace):
                raise RuntimeError(
                    "GraphQL server error: Bad Request")

        puente = PuenteEnlaceRoto()
        ok, estado, texto = self._correr(
            puente,
            ["2",
             "https://whatsapp.com/channel/0029VaAjlsD65yDDnHz5ip0",
             "1"])
        self.assertTrue(ok)
        self.assertEqual(estado["canal_jid"], canal["jid"])
        self.assertNotIn("GraphQL", texto)
        self.assertNotIn("Bad Request", texto)
        self.assertIn("WhatsApp no pudo leer ese enlace ahorita",
                      texto)
        self.assertIn("Vuelvo a buscar tu lista", texto)

    def test_lista_con_error_tecnico_no_se_anuncia(self):
        canal = self.CANAL

        class PuenteConError:
            def __init__(self):
                self.llamadas = 0

            def listar_canales(self):
                self.llamadas += 1
                if self.llamadas == 1:
                    raise RuntimeError(
                        "GraphQL server error: Bad Request")
                return [canal]

        ok, estado, texto = self._correr(PuenteConError(), ["1"])
        self.assertTrue(ok)
        self.assertNotIn("GraphQL", texto)
        self.assertIn("Todavía no pude leer tus canales", texto)


    def test_puente_lento_avisa_mientras_espera_y_elige(self):
        canal = self.CANAL

        class PuenteLentoDeVerdad:
            def listar_canales(self):
                time.sleep(0.35)
                return [canal]

        ok, estado, texto = self._correr(
            PuenteLentoDeVerdad(), ["1"],
            tiempo_limite_lista=2, aviso_cada=0.1)
        self.assertTrue(ok)
        self.assertEqual(estado["canal_jid"], canal["jid"])
        self.assertGreaterEqual(
            texto.count("Sigo buscando tus canales"), 2)

    def test_puente_colgado_vence_avisa_y_ofrece_opciones(self):
        class PuenteColgado:
            def listar_canales(self):
                time.sleep(5)
                return []

        inicio = time.monotonic()
        ok, estado, texto = self._correr(
            PuenteColgado(), ["3"],
            tiempo_limite_lista=0.3, aviso_cada=0.1)
        self.assertLess(time.monotonic() - inicio, 2)
        self.assertFalse(ok)
        self.assertNotIn("canal_jid", estado)
        self.assertIn("Sigo buscando tus canales", texto)
        self.assertIn("tardó demasiado", texto)
        self.assertIn("1 para buscar tu lista otra vez", texto)
        self.assertIn("2 para pegar el enlace", texto)
        self.assertIn("3 para dejarlo para después", texto)

    def test_tras_vencer_puede_reintentar_y_encontrar(self):
        canal = self.CANAL

        class PuenteQueSeCuelgaUnaVez:
            def __init__(self):
                self.llamadas = 0

            def listar_canales(self):
                self.llamadas += 1
                if self.llamadas == 1:
                    time.sleep(5)
                return [canal]

        ok, estado, texto = self._correr(
            PuenteQueSeCuelgaUnaVez(), ["1", "1"],
            tiempo_limite_lista=0.3, aviso_cada=0.1)
        self.assertTrue(ok)
        self.assertEqual(estado["canal_jid"], canal["jid"])

    def test_dejar_para_despues_no_elige(self):
        class PuenteVacio:
            def listar_canales(self):
                return []

        ok, estado, texto = self._correr(PuenteVacio(), ["3"])
        self.assertFalse(ok)
        self.assertNotIn("canal_jid", estado)
