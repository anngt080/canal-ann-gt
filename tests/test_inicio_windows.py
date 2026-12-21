"""Pruebas del inicio automático con Windows, en carpeta temporal.

Nada toca Windows real ni Telegram real: la carpeta de Inicio es una
carpeta temporal y el cliente es el simulado.
"""
import contextlib
import io
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import asistente
from club import inicio_windows
from club.cliente import ClienteSimulado
from club.config import Config


def entrada_script(respuestas):
    iterador = iter(respuestas)
    return lambda texto="": next(iterador)


class InicioWindows(unittest.TestCase):
    def test_activar_consultar_desactivar(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp) / "Startup"
            programa = Path(tmp) / "canal-ann-gt-windows"
            programa.mkdir()
            self.assertFalse(inicio_windows.esta_activado(base))
            ruta = inicio_windows.activar(programa, base)
            self.assertTrue(ruta.exists())
            self.assertTrue(inicio_windows.esta_activado(base))
            contenido = ruta.read_text(encoding="utf-8")
            self.assertIn("Canal-Ann-Gt.exe", contenido)
            self.assertIn("automatico", contenido)
            self.assertIn("/min", contenido)
            self.assertTrue(inicio_windows.desactivar(base))
            self.assertFalse(inicio_windows.esta_activado(base))
            # Desactivar otra vez no falla ni borra nada ajeno.
            self.assertFalse(inicio_windows.desactivar(base))

    def test_no_borra_archivo_ajeno(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            ajeno = inicio_windows.ruta_acceso(base)
            ajeno.write_text("@echo off\r\necho otra cosa\r\n",
                             encoding="utf-8")
            self.assertFalse(inicio_windows.desactivar(base))
            self.assertTrue(ajeno.exists())

    def test_menu_activar_consultar_desactivar_volver(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp) / "Startup"
            programa = Path(tmp) / "programa"
            programa.mkdir()
            salida = io.StringIO()
            with contextlib.redirect_stdout(salida):
                codigo = asistente.menu_inicio_automatico(
                    entrada=entrada_script(["3", "1", "3", "2", "4"]),
                    base=base, carpeta_programa=programa)
            texto = salida.getvalue()
            self.assertEqual(codigo, 0)
            self.assertIn("DESACTIVADO", texto)
            self.assertIn("Inicio automático ACTIVADO", texto)
            self.assertIn("Inicio automático DESACTIVADO", texto)
            self.assertFalse(inicio_windows.esta_activado(base))


class ArranqueAutomatico(unittest.TestCase):
    def test_sin_conexion_previa_anuncia_y_va_al_menu(self):
        salida = io.StringIO()
        with mock.patch.object(asistente, "menu",
                               return_value=0) as menu_falso:
            with contextlib.redirect_stdout(salida):
                codigo = asistente.arranque_automatico(
                    entrada=entrada_script([]), config=Config())
        texto = salida.getvalue()
        self.assertEqual(codigo, 0)
        self.assertTrue(menu_falso.called)
        self.assertIn("Todavía no has conectado tu cuenta", texto)
        self.assertIn("opción 1 del menú", texto)

    def test_con_sesion_entra_directo_a_escucha_sin_prueba(self):
        config = Config(api_id=12345678, api_hash="a" * 32,
                        telefono="+526671234567",
                        canal_id=-1000000000001)
        cliente = ClienteSimulado()
        atendio = []
        salida = io.StringIO()
        with mock.patch.object(
                asistente, "atender",
                side_effect=lambda c, cfg, t: atendio.append(cfg)):
            with contextlib.redirect_stdout(salida):
                codigo = asistente.arranque_automatico(
                    entrada=entrada_script([]), cliente=cliente,
                    simulado=True, config=config)
        texto = salida.getvalue()
        self.assertEqual(codigo, 0)
        self.assertEqual(len(atendio), 1)
        # Directo a escucha: no ofrece ni publica mensaje de prueba.
        self.assertNotIn("mensaje de prueba", texto)
        self.assertEqual(cliente.enviados, [])
        self.assertIn("Arranque automático", texto)


if __name__ == "__main__":
    unittest.main()
