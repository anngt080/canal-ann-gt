"""Pruebas v0.7.0: .exe autocontenido y actualizador por .exe."""
import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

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


class PruebaLimpiezaResiduales(unittest.TestCase):
    def setUp(self):
        self.temporal = tempfile.TemporaryDirectory()
        self.raiz = Path(self.temporal.name)

    def tearDown(self):
        self.temporal.cleanup()

    def test_borra_viejo_y_nuevo_y_conserva_lo_demas(self):
        (self.raiz / "Canal-Ann-Gt.exe").write_bytes(b"MZ-actual")
        (self.raiz / "Canal-Ann-Gt.exe.viejo").write_bytes(b"MZ-viejo")
        (self.raiz / "Canal-Ann-Gt-nuevo.exe").write_bytes(b"MZ-nuevo")
        (self.raiz / "config.local.json").write_text("{}")
        borrados = actualizador.limpiar_residuales_actualizacion(
            self.raiz, dormir=lambda segundos: None)
        self.assertEqual(sorted(borrados), [
            "Canal-Ann-Gt-nuevo.exe", "Canal-Ann-Gt.exe.viejo"])
        self.assertFalse(
            (self.raiz / "Canal-Ann-Gt.exe.viejo").exists())
        self.assertFalse(
            (self.raiz / "Canal-Ann-Gt-nuevo.exe").exists())
        self.assertEqual(
            (self.raiz / "Canal-Ann-Gt.exe").read_bytes(),
            b"MZ-actual")
        self.assertTrue((self.raiz / "config.local.json").exists())

    def test_sin_residuales_no_pasa_nada(self):
        borrados = actualizador.limpiar_residuales_actualizacion(
            self.raiz, dormir=lambda segundos: None)
        self.assertEqual(sorted(borrados), [
            "Canal-Ann-Gt-nuevo.exe", "Canal-Ann-Gt.exe.viejo"])

    def test_reintenta_si_windows_lo_tiene_ocupado(self):
        (self.raiz / "Canal-Ann-Gt.exe.viejo").write_bytes(b"MZ-viejo")
        borrar_real = Path.unlink
        intentos = {"n": 0}

        def borrar_ocupado(ruta, missing_ok=False):
            if ruta.name.endswith(".viejo"):
                intentos["n"] += 1
                if intentos["n"] < 3:
                    raise PermissionError("ocupado")
            return borrar_real(ruta, missing_ok=missing_ok)

        esperas = []
        with mock.patch.object(Path, "unlink", borrar_ocupado):
            borrados = actualizador.limpiar_residuales_actualizacion(
                self.raiz, intentos=5, espera=0.5,
                dormir=esperas.append)
        self.assertIn("Canal-Ann-Gt.exe.viejo", borrados)
        self.assertFalse(
            (self.raiz / "Canal-Ann-Gt.exe.viejo").exists())
        self.assertEqual(esperas, [0.5, 0.5])

    def test_si_nunca_se_puede_no_lanza_error(self):
        (self.raiz / "Canal-Ann-Gt.exe.viejo").write_bytes(b"MZ-viejo")

        def borrar_siempre_ocupado(ruta, missing_ok=False):
            raise PermissionError("ocupado")

        with mock.patch.object(Path, "unlink",
                               borrar_siempre_ocupado):
            borrados = actualizador.limpiar_residuales_actualizacion(
                self.raiz, intentos=3, espera=0.5,
                dormir=lambda segundos: None)
        self.assertEqual(borrados, [])
        self.assertTrue(
            (self.raiz / "Canal-Ann-Gt.exe.viejo").exists())


class PruebaManifiestoSinCache(unittest.TestCase):
    def test_manifiesto_se_pide_sin_cache(self):
        manifiesto = {
            "version": "0.8.6",
            "url": "https://ejemplo.invalid/Canal-Ann-Gt.exe",
            "sha256": "a" * 64,
            "notas": "Recién publicada.",
        }
        pedidos = []

        class Respuesta:
            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def read(self):
                return json.dumps(manifiesto).encode()

        def abrir(peticion, timeout=None):
            pedidos.append(peticion)
            return Respuesta()

        with mock.patch.object(actualizador.urllib.request,
                               "urlopen", abrir):
            leido = actualizador.leer_manifiesto(
                "https://raw.githubusercontent.com/anngt080/"
                "canal-ann-gt/main/manifiesto-actualizacion.json")
        self.assertEqual(leido["version"], "0.8.6")
        url_pedida = pedidos[0].full_url
        self.assertIn("manifiesto-actualizacion.json?_=", url_pedida)
        cabeceras = {clave.lower(): valor for clave, valor
                     in pedidos[0].headers.items()}
        self.assertEqual(cabeceras.get("cache-control"), "no-cache")
        self.assertEqual(cabeceras.get("pragma"), "no-cache")

    def test_url_sin_cache_conserva_la_consulta(self):
        url = actualizador._url_sin_cache(
            "https://ejemplo.invalid/manifiesto.json?x=1&_=viejo")
        self.assertIn("x=1", url)
        self.assertNotIn("_=viejo", url)
        self.assertIn("&_=", url)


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
