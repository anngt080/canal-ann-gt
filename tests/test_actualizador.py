import hashlib
import io
import json
import os
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

from club import actualizador


def hacer_zip(version="0.6.0", texto_asistente="nuevo"):
    bufer = io.BytesIO()
    with zipfile.ZipFile(bufer, "w") as zf:
        base = "canal-ann-gt-windows/"
        zf.writestr(base + "VERSION", version + "\n")
        zf.writestr(base + "asistente.py", texto_asistente)
        zf.writestr(base + "club/nuevo.py", "# nuevo\n")
        # Aunque el paquete trajera esto, jamás debe aplicarse:
        zf.writestr(base + "config.local.json", '{"api_hash": "MALO"}')
        zf.writestr(base + "datos-tdlib/sesion.txt", "SESION MALA")
        zf.writestr(base + "cola-publicaciones.json", "COLA MALA")
    return bufer.getvalue()


class PruebaActualizador(unittest.TestCase):
    def setUp(self):
        self.temporal = tempfile.TemporaryDirectory()
        self.raiz = Path(self.temporal.name)
        (self.raiz / "VERSION").write_text("0.5.0\n")
        (self.raiz / "asistente.py").write_text("viejo")
        (self.raiz / "config.local.json").write_text(
            '{"api_hash": "de-ann-gt"}')
        (self.raiz / "datos-tdlib").mkdir()
        (self.raiz / "datos-tdlib" / "sesion.txt").write_text(
            "sesion de ann gt")
        (self.raiz / "cola-publicaciones.json").write_text("su cola")
        (self.raiz / "registro-publicaciones.txt").write_text(
            "su registro")
        self.mensajes = []

    def tearDown(self):
        self.temporal.cleanup()

    def avisar(self, texto=""):
        self.mensajes.append(texto)

    def manifiesto_y_descarga(self, datos_zip, version="0.6.0",
                              huella=None):
        manifiesto = {
            "version": version,
            "url": "https://ejemplo.invalid/paquete.zip",
            "sha256": huella or hashlib.sha256(datos_zip).hexdigest(),
            "notas": "Mejoras de prueba.",
        }
        (self.raiz / "actualizaciones.json").write_text(json.dumps(
            {"actualizaciones_url":
             "https://ejemplo.invalid/manifiesto.json"}))

        def descargar(url):
            if url.endswith("manifiesto.json"):
                return json.dumps(manifiesto).encode()
            return datos_zip
        return descargar

    def test_hay_actualizacion_y_aplica_conservando_lo_suyo(self):
        descargar = self.manifiesto_y_descarga(hacer_zip())
        ok = actualizador.actualizar(
            self.raiz, descargar, self.avisar,
            confirmar=lambda m: True, reiniciar=lambda: True)
        self.assertTrue(ok)
        self.assertEqual(
            (self.raiz / "VERSION").read_text().strip(), "0.6.0")
        self.assertEqual(
            (self.raiz / "asistente.py").read_text(), "nuevo")
        self.assertTrue((self.raiz / "club" / "nuevo.py").exists())
        # Lo suyo, intacto:
        self.assertIn("de-ann-gt",
                      (self.raiz / "config.local.json").read_text())
        self.assertEqual(
            (self.raiz / "datos-tdlib" / "sesion.txt").read_text(),
            "sesion de ann gt")
        self.assertEqual(
            (self.raiz / "cola-publicaciones.json").read_text(),
            "su cola")
        self.assertEqual(
            (self.raiz / "registro-publicaciones.txt").read_text(),
            "su registro")
        # Respaldo de la versión anterior:
        respaldo = self.raiz / "respaldo-version-anterior"
        self.assertEqual(
            (respaldo / "VERSION").read_text().strip(), "0.5.0")
        self.assertEqual(
            (respaldo / "asistente.py").read_text(), "viejo")

    def test_no_hay_actualizacion(self):
        descargar = self.manifiesto_y_descarga(
            hacer_zip("0.5.0"), version="0.5.0")
        ok = actualizador.actualizar(
            self.raiz, descargar, self.avisar,
            confirmar=lambda m: True, reiniciar=lambda: True)
        self.assertFalse(ok)
        self.assertEqual(
            (self.raiz / "asistente.py").read_text(), "viejo")
        self.assertTrue(any("más nueva" in m
                            for m in self.mensajes))

    def test_huella_mala_no_aplica_nada(self):
        descargar = self.manifiesto_y_descarga(
            hacer_zip(), huella="0" * 64)
        ok = actualizador.actualizar(
            self.raiz, descargar, self.avisar,
            confirmar=lambda m: True, reiniciar=lambda: True)
        self.assertFalse(ok)
        self.assertEqual(
            (self.raiz / "VERSION").read_text().strip(), "0.5.0")
        self.assertEqual(
            (self.raiz / "asistente.py").read_text(), "viejo")
        self.assertTrue(any("huella" in m for m in self.mensajes))

    def test_sin_confirmacion_no_aplica(self):
        descargar = self.manifiesto_y_descarga(hacer_zip())
        ok = actualizador.actualizar(
            self.raiz, descargar, self.avisar,
            confirmar=lambda m: False, reiniciar=lambda: True)
        self.assertFalse(ok)
        self.assertEqual(
            (self.raiz / "VERSION").read_text().strip(), "0.5.0")

    def test_sin_url_configurada_lo_dice_claro(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            manifiesto = actualizador.buscar_actualizacion(
                self.raiz, avisar=self.avisar)
        self.assertIsNone(manifiesto)
        self.assertTrue(any("no hay dirección" in m
                            for m in self.mensajes))

    def test_version_del_paquete_no_coincide_no_aplica(self):
        datos = hacer_zip("0.7.0")
        with self.assertRaises(ValueError):
            actualizador.aplicar_paquete(
                datos, self.raiz, "0.6.0", self.avisar)
        self.assertEqual(
            (self.raiz / "VERSION").read_text().strip(), "0.5.0")

    def test_fallo_a_mitad_vuelve_atras(self):
        datos = hacer_zip()
        copiar_real = actualizador.shutil.copy2
        llamadas = {"n": 0}

        def copiar_que_falla(origen, destino):
            llamadas["n"] += 1
            # Falla ya aplicando (después del respaldo).
            if "actualizacion-" in str(origen):
                raise OSError("fallo simulado")
            return copiar_real(origen, destino)

        with mock.patch.object(actualizador.shutil, "copy2",
                               copiar_que_falla):
            with self.assertRaises(OSError):
                actualizador.aplicar_paquete(
                    datos, self.raiz, "0.6.0", self.avisar)
        self.assertEqual(
            (self.raiz / "VERSION").read_text().strip(), "0.5.0")
        self.assertEqual(
            (self.raiz / "asistente.py").read_text(), "viejo")
        self.assertTrue(any("Vuelvo atrás" in m
                            for m in self.mensajes))


if __name__ == "__main__":
    unittest.main()
