"""Pruebas simuladas del módulo WhatsApp (v0.6.0).

Nada toca WhatsApp real: publicar es una función falsa que apunta
lo que saldría. Se prueban las salvaguardas obligatorias.
"""
import json
import sys
import tempfile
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


if __name__ == "__main__":
    unittest.main()
