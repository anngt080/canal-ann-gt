"""Pruebas simuladas del módulo WhatsApp (v0.6.0).

Nada toca WhatsApp real: publicar es una función falsa que apunta
lo que saldría. Se prueban las salvaguardas obligatorias.
"""
import json
import sys
import tempfile
import time
import unittest
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from club import whatsapp
from club.cola import ZONA

CANAL = "120363000000000000@newsletter"


def momento(fecha_hora):
    return datetime.strptime(fecha_hora, "%Y-%m-%d %H:%M").replace(
        tzinfo=ZONA)


class ColaWhatsAppSimulada(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        carpeta = Path(self.tmp.name)
        self.cola = whatsapp.ColaWhatsApp(
            ruta_cola=carpeta / "cola-whatsapp.json",
            ruta_registro=carpeta / "registro-whatsapp.txt",
            avisar=lambda texto="": None)
        self.carpeta = carpeta
        self.enviados = []

    def tearDown(self):
        self.tmp.cleanup()

    def publicar_falso(self, jid, texto):
        self.enviados.append((jid, texto))

    def escribir_semana(self, publicaciones, aprobado="si",
                        nombre="semana-whatsapp-2026-12-22.json"):
        ruta = self.carpeta / nombre
        ruta.write_text(json.dumps({
            "semana": "prueba", "aprobado": aprobado,
            "publicaciones": publicaciones}, ensure_ascii=False),
            encoding="utf-8")
        return ruta

    def pub(self, hora, texto="Frase de Ann Gt 🌨️🌊 #AnnGt",
            fecha="2026-12-22"):
        return {"fecha": fecha, "hora": hora, "tipo": "mensaje",
                "texto": texto}

    def test_solo_canal_nunca_personas_ni_grupos(self):
        self.cola.importar_archivo(self.escribir_semana([self.pub("10:00")]))
        for destino in ("5216671234567@s.whatsapp.net",
                        "120363000000000000@g.us", "status@broadcast"):
            with self.assertRaises(ValueError):
                self.cola.publicar_vencidas(
                    self.publicar_falso, destino,
                    ahora=momento("2026-12-22 10:05"))
        self.assertEqual(self.enviados, [])
        self.assertFalse(whatsapp.es_jid_canal("521667@s.whatsapp.net"))
        self.assertTrue(whatsapp.es_jid_canal(CANAL))

    def test_sin_aprobacion_no_entra(self):
        entraron = self.cola.importar_archivo(self.escribir_semana(
            [self.pub("10:00")], aprobado="no"))
        self.assertEqual(entraron, 0)
        self.assertEqual(self.cola.pendientes(), [])

    def test_cola_separada_de_telegram(self):
        # El buscador de WhatsApp ignora semana-AAAA... de Telegram.
        self.escribir_semana([self.pub("10:00")],
                             nombre="semana-2026-12-22.json")
        self.assertEqual(
            self.cola.buscar_e_importar([self.carpeta]), 0)
        self.escribir_semana([self.pub("11:00", "Otra frase 🌨️🌊")])
        self.assertEqual(
            self.cola.buscar_e_importar([self.carpeta]), 1)

    def test_maximo_cinco_al_dia(self):
        pubs = [self.pub(f"{hora}:00", f"Frase {hora} 🌨️🌊")
                for hora in (9, 11, 13, 15, 17, 19)]
        self.cola.importar_archivo(self.escribir_semana(pubs))
        self.assertEqual(len(self.cola.pendientes()), 5)
        publicadas = self.cola.publicar_vencidas(
            self.publicar_falso, CANAL,
            ahora=momento("2026-12-22 20:00"),
            dormir=lambda s: None, aleatorio=lambda a, b: 0)
        self.assertEqual(publicadas, 5)
        # Una sexta aprobada después tampoco sale hoy.
        self.cola.datos["publicaciones"].append({
            "fecha": "2026-12-22", "hora": "20:30", "tipo": "mensaje",
            "texto": "Extra 🌨️🌊", "estado": "pendiente",
            "intentos": 0})
        self.assertEqual(self.cola.publicar_vencidas(
            self.publicar_falso, CANAL,
            ahora=momento("2026-12-22 21:00"),
            dormir=lambda s: None), 0)
        self.assertEqual(len(self.enviados), 5)

    def test_horario_cuidado(self):
        # Programar fuera de 9:00-22:30 no entra.
        entraron = self.cola.importar_archivo(self.escribir_semana(
            [self.pub("08:00"), self.pub("23:00", "Tarde 🌨️🌊"),
             self.pub("10:00", "Bien 🌨️🌊")]))
        self.assertEqual(entraron, 1)
        # Y publicar de madrugada tampoco sale.
        self.assertEqual(self.cola.publicar_vencidas(
            self.publicar_falso, CANAL,
            ahora=momento("2026-12-22 23:30")), 0)
        self.assertEqual(self.enviados, [])

    def test_pausa_aleatoria_entre_vencidas(self):
        self.cola.importar_archivo(self.escribir_semana(
            [self.pub("10:00"), self.pub("11:00", "Otra 🌨️🌊")]))
        pausas = []
        self.cola.publicar_vencidas(
            self.publicar_falso, CANAL,
            ahora=momento("2026-12-22 12:00"),
            dormir=pausas.append, aleatorio=lambda a, b: 300)
        self.assertEqual(pausas, [300])
        self.assertEqual(len(self.enviados), 2)

    def test_sesion_caida_se_detiene_sin_reintentar(self):
        self.cola.importar_archivo(self.escribir_semana(
            [self.pub("10:00"), self.pub("11:00", "Otra 🌨️🌊")]))

        def publicar_caido(jid, texto):
            raise whatsapp.SesionCerrada("WhatsApp cerró la sesión.")

        with self.assertRaises(whatsapp.SesionCerrada):
            self.cola.publicar_vencidas(
                publicar_caido, CANAL,
                ahora=momento("2026-12-22 12:00"),
                dormir=lambda s: None)
        # Nada quedó marcado como error ni publicada: se detuvo.
        self.assertEqual(len(self.cola.pendientes()), 2)

    def test_reintentos_limitados_con_espera_larga(self):
        self.cola.importar_archivo(self.escribir_semana([self.pub("10:00")]))

        def publicar_falla(jid, texto):
            raise RuntimeError("red caída")

        self.cola.publicar_vencidas(
            publicar_falla, CANAL, ahora=momento("2026-12-22 10:05"))
        pub = self.cola.datos["publicaciones"][0]
        self.assertEqual(pub["intentos"], 1)
        self.assertEqual(pub["proximo_intento"], "2026-12-22 16:05")
        # Antes de la espera no reintenta.
        self.cola.publicar_vencidas(
            publicar_falla, CANAL, ahora=momento("2026-12-22 12:00"))
        self.assertEqual(pub["intentos"], 1)
        # Segundo intento falla: queda en error, no insiste más.
        self.cola.publicar_vencidas(
            publicar_falla, CANAL, ahora=momento("2026-12-22 16:10"))
        self.assertEqual(pub["estado"], "error")


class EmparejamientoWhatsApp(unittest.TestCase):
    def test_normalizacion_mexico_y_otros_paises(self):
        casos = {
            "+52 667 123 4567": "5216671234567",
            "526671234567": "5216671234567",
            "+52 1 667 123 4567": "5216671234567",
            "5216671234567": "5216671234567",
            "+1 415 555 0132": "14155550132",
            "+34 612 345 678": "34612345678",
            "+54 9 11 1234 5678": "5491112345678",
        }
        for entrada, esperado in casos.items():
            with self.subTest(entrada=entrada):
                self.assertEqual(
                    whatsapp.normalizar_telefono_emparejamiento(entrada),
                    esperado)

    def _puente(self, carpeta, avisos):
        puente = whatsapp.PuenteWhatsApp(
            avisar=avisos.append, carpeta_sesion=carpeta)
        puente.arrancar = lambda: None
        return puente

    def test_anuncia_ultimos_4_y_pide_codigo_normalizado(self):
        with tempfile.TemporaryDirectory() as tmp:
            sesion = Path(tmp) / "datos-whatsapp"
            sesion.mkdir()
            (sesion / "creds.json").write_text(
                json.dumps({"registered": False}), encoding="utf-8")
            (sesion / "sesion.db").write_bytes(b"intento go")
            avisos, ordenes = [], []
            puente = self._puente(sesion, avisos)

            def pedir(orden, tiempo_espera=30, **kw):
                ordenes.append((orden,
                                (sesion / "creds.json").exists(),
                                (sesion / "sesion.db").exists()))
                return {"ok": True}

            puente.pedir = pedir
            puente.esperar_evento = (
                lambda nombres, tiempo_espera=180, **kw:
                {"evento": "conectado"})
            puente.conectar("+52 667 123 4567", lambda codigo: None)
            self.assertEqual(
                avisos,
                ["Voy a pedir el código para tu número terminado "
                 "en 4567."])
            self.assertNotIn("6671234567", " ".join(avisos))
            self.assertEqual(ordenes[0][0]["telefono"],
                             "5216671234567")
            # El intento Go fallido se limpió antes de pedir, pero
            # creds.json de Baileys queda intacto como respaldo.
            self.assertTrue(ordenes[0][1])
            self.assertFalse(ordenes[0][2])

    def test_fallo_limpia_solo_intento_go_y_respeta_baileys(self):
        with tempfile.TemporaryDirectory() as tmp:
            sesion = Path(tmp) / "datos-whatsapp"
            sesion.mkdir()
            contenido_creds = json.dumps({"registered": False})
            (sesion / "creds.json").write_text(
                contenido_creds, encoding="utf-8")
            (sesion / "app-state-sync-key-1.json").write_text(
                "{}", encoding="utf-8")
            (sesion / "sesion.db").write_bytes(b"intento go")
            puente = self._puente(sesion, [])
            puente.pedir = lambda orden, tiempo_espera=30, **kw: {"ok": True}
            puente.esperar_evento = (
                lambda nombres, tiempo_espera=180, **kw: {
                    "evento": "error_emparejamiento",
                    "motivo": "WhatsApp no aceptó el código."})
            with self.assertRaises(whatsapp.ErrorEmparejamiento):
                puente.conectar("+526671234567", lambda codigo: None)
            # Solo se quitó el intento Go; Baileys intacto.
            self.assertFalse((sesion / "sesion.db").exists())
            self.assertEqual(
                (sesion / "creds.json").read_text(encoding="utf-8"),
                contenido_creds)
            self.assertTrue(
                (sesion / "app-state-sync-key-1.json").exists())

    def test_creds_baileys_registrado_no_impide_emparejar(self):
        # Regresión v0.8.9: creds.json viejo con registered=true
        # no es sesión del puente Go; debe pedir código nuevo y
        # dejar el archivo byte por byte igual.
        with tempfile.TemporaryDirectory() as tmp:
            sesion = Path(tmp) / "datos-whatsapp"
            sesion.mkdir()
            contenido_creds = json.dumps({
                "registered": True,
                "me": {"id": "5216671234567@s.whatsapp.net"}})
            (sesion / "creds.json").write_text(
                contenido_creds, encoding="utf-8")
            self.assertFalse(
                whatsapp.hay_sesion_registrada(sesion))
            avisos = []
            puente = self._puente(sesion, avisos)
            puente.pedir = lambda orden, tiempo_espera=30, **kw: {
                "ok": True}
            puente.esperar_evento = (
                lambda nombres, tiempo_espera=180, **kw:
                {"evento": "conectado"})
            puente.conectar("+526671234567", lambda codigo: None)
            self.assertTrue(any("Voy a pedir el código" in a
                                for a in avisos))
            self.assertEqual(
                (sesion / "creds.json").read_text(encoding="utf-8"),
                contenido_creds)

    def test_fallo_no_borra_sesion_go_registrada(self):
        with tempfile.TemporaryDirectory() as tmp:
            sesion = Path(tmp) / "datos-whatsapp"
            sesion.mkdir()
            (sesion / "sesion.db").write_bytes(b"sqlite")
            (sesion / "sesion-registrada.json").write_text(
                '{"registrada": true}', encoding="utf-8")
            avisos = []
            puente = self._puente(sesion, avisos)
            puente.pedir = lambda orden, tiempo_espera=30, **kw: {"ok": True}
            puente.esperar_evento = (
                lambda nombres, tiempo_espera=180, **kw: {
                    "evento": "sesion_cerrada",
                    "motivo": "WhatsApp cerró la sesión."})
            with self.assertRaises(
                    whatsapp.SesionCerrada):
                puente.conectar("+526671234567", lambda codigo: None)
            self.assertTrue((sesion / "sesion.db").exists())
            self.assertTrue(
                (sesion / "sesion-registrada.json").exists())
            self.assertEqual(avisos, [])


class SinSilencioWhatsApp(unittest.TestCase):
    """Opción 5: ningún paso callado más de unos segundos."""

    def test_puente_que_no_arranca_anuncia_y_no_cuelga(self):
        with tempfile.TemporaryDirectory() as tmp:
            avisos = []
            puente = whatsapp.PuenteWhatsApp(
                avisar=avisos.append,
                carpeta_sesion=Path(tmp) / "datos-whatsapp",
                comando=["/no/existe/node-que-no-esta"])
            inicio = time.monotonic()
            with self.assertRaises(
                    whatsapp.ErrorEmparejamiento):
                puente.conectar("+526671234567",
                                lambda codigo: None,
                                tiempo_espera=5, aviso_cada=0.05)
            self.assertLess(time.monotonic() - inicio, 5)
            self.assertTrue(any("Abriendo la conexión" in a
                                for a in avisos))

    def test_puente_colgado_anuncia_cada_poco_y_vence(self):
        with tempfile.TemporaryDirectory() as tmp:
            avisos = []
            puente = whatsapp.PuenteWhatsApp(
                avisar=avisos.append,
                carpeta_sesion=Path(tmp) / "datos-whatsapp",
                comando=[sys.executable, "-c",
                         "import time; time.sleep(30)"])
            try:
                with self.assertRaises(
                        whatsapp.ErrorEmparejamiento):
                    puente.conectar("+526671234567",
                                    lambda codigo: None,
                                    tiempo_espera=1, aviso_cada=0.1)
            finally:
                puente.cerrar()
            esperas = [a for a in avisos if "Sigo" in a]
            self.assertGreaterEqual(len(esperas), 3)

    def test_sesion_guardada_anuncia_mientras_conecta(self):
        with tempfile.TemporaryDirectory() as tmp:
            sesion = Path(tmp) / "datos-whatsapp"
            sesion.mkdir()
            (sesion / "sesion.db").write_bytes(b"sqlite")
            (sesion / "sesion-registrada.json").write_text(
                '{"registrada": true}', encoding="utf-8")
            avisos = []
            puente = whatsapp.PuenteWhatsApp(
                avisar=avisos.append, carpeta_sesion=sesion)
            puente.arrancar = lambda: avisos.append(
                "Abriendo la conexión de WhatsApp en tu laptop.")
            puente.pedir = lambda orden, tiempo_espera=30, **kw: {
                "ok": True}

            def esperar(nombres, tiempo_espera=180,
                        mensaje_espera=None, aviso_cada=5):
                # Simula WhatsApp tardando: anuncia como el real.
                for _ in range(3):
                    avisos.append(mensaje_espera)
                return {"evento": "conectado"}

            puente.esperar_evento = esperar
            puente.conectar("+526671234567", lambda codigo: None,
                            aviso_cada=0.05)
            self.assertTrue(any("sesión guardada" in a
                                for a in avisos))


class TestPuenteGo(unittest.TestCase):
    def test_prefiere_ejecutable_go_sobre_node(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            (base / "whatsapp").mkdir()
            exe = base / "whatsapp" / "puente-whatsapp.exe"
            exe.write_bytes(b"MZ")
            self.assertEqual(whatsapp._comando_puente(base),
                             [str(exe)])

    def test_marca_go_cuenta_como_sesion_registrada(self):
        with tempfile.TemporaryDirectory() as tmp:
            sesion = Path(tmp) / "datos-whatsapp"
            sesion.mkdir()
            (sesion / "sesion.db").write_bytes(b"sqlite")
            (sesion / "sesion-registrada.json").write_text(
                '{"registrada": true}', encoding="utf-8")
            self.assertTrue(
                whatsapp.hay_sesion_registrada(sesion))
            # Y una sesión registrada jamás se limpia.
            self.assertFalse(
                whatsapp.limpiar_sesion_fallida(sesion))
            self.assertTrue(sesion.exists())

    def test_creds_baileys_solo_no_cuenta_y_no_se_toca(self):
        with tempfile.TemporaryDirectory() as tmp:
            sesion = Path(tmp) / "datos-whatsapp"
            sesion.mkdir()
            contenido = json.dumps({
                "registered": True,
                "me": {"id": "5216671234567@s.whatsapp.net"}})
            (sesion / "creds.json").write_text(
                contenido, encoding="utf-8")
            self.assertFalse(
                whatsapp.hay_sesion_registrada(sesion))
            whatsapp.limpiar_sesion_fallida(sesion)
            self.assertEqual(
                (sesion / "creds.json").read_text(encoding="utf-8"),
                contenido)


if __name__ == "__main__":
    unittest.main()
