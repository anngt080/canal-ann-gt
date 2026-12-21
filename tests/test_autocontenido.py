"""Pruebas v0.7.0: .exe autocontenido y actualizador por .exe."""
import hashlib
import json
import tempfile
import unittest
from pathlib import Path

import asistente
from club import actualizador

RAIZ_PROYECTO = Path(__file__).resolve().parent.parent


class PruebaActualizadorExe(unittest.TestCase):
    def setUp(self):
        self.temporal = tempfile.TemporaryDirectory()
        self.raiz = Path(self.temporal.name)
        (self.raiz / "VERSION").write_text("0.6.2\n")
        (self.raiz / "Canal-Ann-Gt.exe").write_bytes(b"MZ-viejo")
        (self.raiz / "config.local.json").write_text(
            '{"api_hash": "de-ann-gt"}')
        self.mensajes = []

    def tearDown(self):
        self.temporal.cleanup()

    def avisar(self, texto=""):
        self.mensajes.append(texto)

    def descargar_exe(self, datos_exe, version="0.7.0",
                      huella=None):
        manifiesto = {
            "version": version,
            "url": "https://ejemplo.invalid/"
                   "Canal-Ann-Gt-v0.7.0.exe",
            "sha256": huella or hashlib.sha256(
                datos_exe).hexdigest(),
            "notas": "Un solo archivo que se prepara solo.",
        }
        (self.raiz / "actualizaciones.json").write_text(json.dumps(
            {"actualizaciones_url":
             "https://ejemplo.invalid/manifiesto.json"}))

        def descargar(url):
            if url.endswith("manifiesto.json"):
                return json.dumps(manifiesto).encode()
            return datos_exe
        return descargar

    def test_actualiza_con_exe_y_conserva_lo_suyo(self):
        datos = b"MZ-programa-nuevo-autocontenido"
        ok = actualizador.actualizar(
            self.raiz, self.descargar_exe(datos), self.avisar,
            confirmar=lambda m: True, reiniciar=lambda: True)
        self.assertTrue(ok)
        self.assertEqual(
            (self.raiz / "Canal-Ann-Gt.exe").read_bytes(), datos)
        self.assertEqual(
            (self.raiz / "Canal-Ann-Gt.exe.viejo").read_bytes(),
            b"MZ-viejo")
        self.assertIn("de-ann-gt",
                      (self.raiz / "config.local.json").read_text())

    def test_huella_mala_no_toca_el_exe(self):
        datos = b"MZ-programa-nuevo"
        ok = actualizador.actualizar(
            self.raiz,
            self.descargar_exe(datos, huella="0" * 64),
            self.avisar,
            confirmar=lambda m: True, reiniciar=lambda: True)
        self.assertFalse(ok)
        self.assertEqual(
            (self.raiz / "Canal-Ann-Gt.exe").read_bytes(),
            b"MZ-viejo")

    def test_descarga_que_no_es_exe_no_aplica(self):
        with self.assertRaises(ValueError):
            actualizador.aplicar_exe_autocontenido(
                b"esto no es un exe", self.raiz, self.avisar)
        self.assertEqual(
            (self.raiz / "Canal-Ann-Gt.exe").read_bytes(),
            b"MZ-viejo")


class PruebaVersionConsistente(unittest.TestCase):
    def test_version_en_todos_lados(self):
        version = (RAIZ_PROYECTO / "VERSION").read_text().strip()
        self.assertEqual(asistente.VERSION, version)
        lanzador = (RAIZ_PROYECTO / "lanzador.c").read_text(
            encoding="utf-8")
        self.assertIn(f'#define VERSION_PROGRAMA L"{version}"',
                      lanzador)
        rc = (RAIZ_PROYECTO / "lanzador.rc").read_text(
            encoding="utf-8")
        self.assertIn(f'"{version}"', rc)


if __name__ == "__main__":
    unittest.main()
