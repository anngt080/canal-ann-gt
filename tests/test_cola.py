"""Pruebas de la cola de publicaciones (Parte 2), sin cuenta real."""
import json
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from club.cliente import ClienteSimulado
from club.cola import ZONA, ColaPublicaciones

CANAL = -1000000000001


def momento(texto):
    return datetime.strptime(texto, "%Y-%m-%d %H:%M").replace(tzinfo=ZONA)


class ColaTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name)
        self.avisos = []
        self.cola = ColaPublicaciones(base / "cola.json",
                                      base / "registro.txt",
                                      avisar=self.avisos.append)
        self.base = base

    def tearDown(self):
        self.tmp.cleanup()

    def escribir_semana(self, datos, nombre="semana-2026-12-21.json"):
        ruta = self.base / nombre
        ruta.write_text(json.dumps(datos, ensure_ascii=False),
                        encoding="utf-8")
        return ruta

    def semana(self, aprobado="si"):
        return {"semana": "prueba", "aprobado": aprobado,
                "publicaciones": [
                    {"fecha": "2026-12-22", "hora": "10:00",
                     "tipo": "mensaje", "texto": "Primera 🌨️🌊 #AnnGt"},
                    {"fecha": "2026-12-22", "hora": "18:00",
                     "tipo": "mensaje", "texto": "Segunda 🌨️🌊 #AnnGt"},
                    {"fecha": "2026-12-23", "hora": "10:00",
                     "tipo": "encuesta", "pregunta": "¿Qué quieren?",
                     "opciones": ["Cover", "Frase"]},
                ]}

    def test_importa_semana_aprobada_y_no_duplica(self):
        ruta = self.escribir_semana(self.semana())
        self.assertEqual(self.cola.importar_archivo(ruta), 3)
        self.assertEqual(self.cola.importar_archivo(ruta), 0)
        self.assertEqual(len(self.cola.pendientes()), 3)

    def test_sin_aprobacion_no_entra_nada(self):
        ruta = self.escribir_semana(self.semana(aprobado="no"))
        self.assertEqual(self.cola.importar_archivo(ruta), 0)
        self.assertEqual(self.cola.pendientes(), [])
        self.assertTrue(any("aprobado" in a for a in self.avisos))

    def test_hashtags_invalidos_no_entran(self):
        datos = self.semana()
        datos["publicaciones"][0]["texto"] = "Hola #ParaTi"
        datos["publicaciones"][1]["texto"] = " ".join(
            f"#t{i}" for i in range(6))
        ruta = self.escribir_semana(datos)
        self.assertEqual(self.cola.importar_archivo(ruta), 1)  # la encuesta
        self.assertTrue(any("ParaTi" in a for a in self.avisos))

    def test_vencidas_en_orden_con_pausa_y_registro(self):
        self.cola.importar_archivo(self.escribir_semana(self.semana()))
        cliente = ClienteSimulado()
        pausas = []
        # Laptop apagada: se enciende el 23 a las 11:00, todo venció.
        publicadas = self.cola.publicar_vencidas(
            cliente, CANAL, ahora=momento("2026-12-23 11:00"),
            pausa=20, dormir=pausas.append)
        self.assertEqual(publicadas, 3)
        self.assertEqual([e.get("texto") or e.get("pregunta")
                          for e in cliente.enviados],
                         ["Primera 🌨️🌊 #AnnGt", "Segunda 🌨️🌊 #AnnGt",
                          "¿Qué quieren?"])
        self.assertEqual(cliente.enviados[2]["opciones"], ["Cover", "Frase"])
        self.assertEqual(pausas, [20, 20])  # pausa entre cada una
        self.assertEqual(self.cola.pendientes(), [])
        registro = (self.base / "registro.txt").read_text(encoding="utf-8")
        self.assertIn("Primera", registro)
        self.assertIn("Encuesta: ¿Qué quieren?", registro)
        estados = [p["estado"] for p in self.cola.datos["publicaciones"]]
        self.assertEqual(estados, ["publicada"] * 3)

    def test_futura_no_se_publica_antes(self):
        self.cola.importar_archivo(self.escribir_semana(self.semana()))
        cliente = ClienteSimulado()
        publicadas = self.cola.publicar_vencidas(
            cliente, CANAL, ahora=momento("2026-12-22 09:59"),
            pausa=0, dormir=lambda s: None)
        self.assertEqual(publicadas, 0)
        self.assertEqual(cliente.enviados, [])

    def test_error_reintenta_y_marca(self):
        class ClienteQueFalla(ClienteSimulado):
            def enviar_mensaje(self, chat_id, texto):
                return {"@type": "error", "message": "sin red"}
        self.cola.importar_archivo(self.escribir_semana(self.semana()))
        cliente = ClienteQueFalla()
        for _ in range(3):
            self.cola.publicar_vencidas(
                cliente, CANAL, ahora=momento("2026-12-22 10:30"),
                pausa=0, dormir=lambda s: None)
        primera = self.cola.datos["publicaciones"][0]
        self.assertEqual(primera["estado"], "error")


if __name__ == "__main__":
    unittest.main()
