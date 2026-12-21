"""Autoprueba y modo version (v0.8.0, GitHub Actions Windows)."""
import io
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import asistente


def _recursos_completos(carpeta):
    base = Path(carpeta)
    (base / "textos.json").write_text(
        '{"bienvenidas": ["Hola {nombre}"]}', encoding="utf-8")
    (base / "VERSION").write_text(asistente.VERSION + "\n",
                                  encoding="utf-8")
    (base / "actualizaciones.json").write_text("{}", encoding="utf-8")
    (base / "GUIA-WINDOWS.txt").write_text("guia", encoding="utf-8")
    (base / "tdjson.dll").write_bytes(b"MZ")
    (base / "whatsapp" / "node").mkdir(parents=True)
    (base / "whatsapp" / "puente.mjs").write_text("// puente",
                                                  encoding="utf-8")
    (base / "whatsapp" / "node" / "node.exe").write_bytes(b"MZ")
    baileys = (base / "whatsapp" / "node_modules" /
               "@whiskeysockets" / "baileys")
    baileys.mkdir(parents=True)
    (baileys / "package.json").write_text("{}", encoding="utf-8")
    return base


class TestAutoprueba(unittest.TestCase):
    def test_version_solo_anuncia_y_sale_0(self):
        salida = io.StringIO()
        with redirect_stdout(salida):
            codigo = asistente.main(["version"])
        self.assertEqual(codigo, 0)
        self.assertIn("versión " + asistente.VERSION,
                      salida.getvalue())

    def test_autoprueba_completa_anuncia_menu_y_sale_0(self):
        with tempfile.TemporaryDirectory() as carpeta:
            base = _recursos_completos(carpeta)
            salida = io.StringIO()
            with redirect_stdout(salida):
                codigo = asistente.autoprueba(base)
            texto = salida.getvalue()
            self.assertEqual(codigo, 0)
            self.assertIn("Autoprueba salió bien", texto)
            self.assertIn("5. WhatsApp", texto)
            self.assertIn("6. Salir.", texto)

    def test_autoprueba_sin_piezas_falla(self):
        with tempfile.TemporaryDirectory() as carpeta:
            salida = io.StringIO()
            with redirect_stdout(salida):
                codigo = asistente.autoprueba(Path(carpeta))
            self.assertEqual(codigo, 1)
            self.assertIn("FALTA", salida.getvalue())


if __name__ == "__main__":
    unittest.main()
