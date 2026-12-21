"""Pruebas del arranque blindado (v0.6.1).

La v0.6.0 abrió «en blanco» en la laptop de Ann Gt: NVDA no anunció
nada y la ventana se cerraba sin explicación. Estas pruebas fijan
que el arranque siempre anuncia algo, que un fallo se dice en
español simple y que el detalle queda en error-programa.txt.
"""
import io
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import asistente


class ArranqueBlindado(unittest.TestCase):
    def test_main_anuncia_version_y_menu(self):
        salida = io.StringIO()
        with redirect_stdout(salida):
            codigo = asistente.main(
                [], entrada=lambda texto="": "6")
        texto = salida.getvalue()
        self.assertEqual(codigo, 0)
        self.assertIn("Programa del canal Ann Gt, versión "
                      + asistente.VERSION, texto)
        self.assertIn("5. WhatsApp", texto)
        self.assertIn("Hasta luego", texto)

    def test_error_de_importacion_se_anuncia_y_se_guarda(self):
        with tempfile.TemporaryDirectory() as carpeta:
            salida = io.StringIO()
            with mock.patch.object(
                    asistente, "_ERROR_ARRANQUE",
                    "Traceback simulado: falta un módulo"), \
                    mock.patch.object(
                        asistente, "RAIZ", Path(carpeta)), \
                    redirect_stdout(salida):
                codigo = asistente.main([])
            texto = salida.getvalue()
            self.assertEqual(codigo, 1)
            self.assertIn("tuvo un problema", texto)
            self.assertIn("error-programa.txt", texto)
            detalle = (Path(carpeta) / "error-programa.txt") \
                .read_text(encoding="utf-8")
            self.assertIn("falta un módulo", detalle)
            self.assertIn(asistente.VERSION, detalle)

    def test_fallo_en_menu_no_muere_en_silencio(self):
        with tempfile.TemporaryDirectory() as carpeta:
            salida = io.StringIO()
            with mock.patch.object(
                    asistente, "menu",
                    side_effect=RuntimeError("boom simulado")), \
                    mock.patch.object(
                        asistente, "RAIZ", Path(carpeta)), \
                    redirect_stdout(salida):
                codigo = asistente.main([])
            self.assertEqual(codigo, 1)
            self.assertIn("tuvo un problema", salida.getvalue())
            detalle = (Path(carpeta) / "error-programa.txt") \
                .read_text(encoding="utf-8")
            self.assertIn("boom simulado", detalle)

    def test_carpeta_del_programa_en_ruta_de_busqueda(self):
        carpeta = str(Path(asistente.__file__).resolve().parent)
        self.assertIn(carpeta, sys.path)

    def test_decir_sobrevive_consola_sin_acentos(self):
        class ConsolaLimitada(io.StringIO):
            def write(self, texto):
                texto.encode("ascii")  # truena con acentos/emojis
                return super().write(texto)

        salida = ConsolaLimitada()
        with redirect_stdout(salida):
            asistente.decir("Atención 🌨️🌊 versión")
        self.assertIn("Atenci", salida.getvalue())


if __name__ == "__main__":
    unittest.main()
