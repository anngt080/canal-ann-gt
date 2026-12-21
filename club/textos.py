"""Textos del club, en la voz de Ann Gt.

Los textos viven en textos.json, aparte del código, para que Ann Gt
los lea, los apruebe y los cambie sin tocar el programa.
"""
import json
import re
from pathlib import Path

from .rutas import carpeta_recursos

RAIZ = carpeta_recursos()
RUTA_TEXTOS = RAIZ / "textos.json"

HASHTAG = re.compile(r"#\w+", re.UNICODE)


def cargar_textos(ruta: Path | None = None) -> dict:
    ruta = ruta or RUTA_TEXTOS
    return json.loads(ruta.read_text(encoding="utf-8"))


def texto_bienvenida(textos: dict, nombre: str, indice: int = 0) -> str:
    variantes = textos["bienvenidas"]
    plantilla = variantes[indice % len(variantes)]
    return plantilla.replace("{nombre}", nombre or "fan")


def validar_aviso(texto: str) -> list[str]:
    """Reglas de Ann Gt para avisos. Devuelve lista de problemas (vacía = ok)."""
    problemas = []
    if not texto.strip():
        problemas.append("El aviso está vacío.")
    hashtags = HASHTAG.findall(texto)
    if len(hashtags) > 5:
        problemas.append(
            f"Hay {len(hashtags)} hashtags y el máximo de Ann Gt es 5."
        )
    if any(h.lower() == "#parati" for h in hashtags):
        problemas.append("#ParaTi no empuja el video; Ann Gt no lo usa.")
    if len(texto) > 4096:
        problemas.append("El aviso pasa de 4096 caracteres, el límite de Telegram.")
    return problemas
