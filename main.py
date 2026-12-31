#!/usr/bin/env python3
"""Club de fans Ann Gt — programa principal (Parte 1).

Uso:
  python3 main.py --simulado
      Demostración sin cuenta real: simula una fan nueva y un aviso.
  python3 main.py --aviso avisos/mi-aviso.txt
      Publica en el canal el texto de ese archivo (ya aprobado).
  python3 main.py --conectar
      Conecta la cuenta real con TDLib y queda atendiendo el club.
      Pide el código que Telegram manda a la aplicación.
"""
import argparse
import getpass
import sys
from pathlib import Path

from club.club import ClubFans
from club.cliente import ClienteSimulado, ClienteTdlib
from club.config import cargar_config
from club.textos import cargar_textos

CANAL_SIMULADO = -1000000000001


def demostracion() -> int:
    config = cargar_config()
    config.canal_id = CANAL_SIMULADO
    cliente = ClienteSimulado()
    club = ClubFans(cliente, config, cargar_textos())
    cliente.escuchar(club.procesar_actualizacion)

    print("=== Demostración del club (sin cuenta real) ===")
    print("1. Entra una fan nueva llamada Valentina al canal...")
    cliente.inyectar_actualizacion({
        "@type": "updateChatMember",
        "chat_id": CANAL_SIMULADO,
        "new_chat_member": {
            "member_id": {"@type": "messageSenderUser", "user_id": 111},
            "status": {"@type": "chatMemberStatusMember"},
            "nombre": "Valentina",
        },
    })
    print("   Mensaje que saldría en el canal:")
    print("   " + cliente.enviados[-1]["texto"])

    print("2. Ann Gt aprueba un aviso y se publica...")
    club.publicar_aviso(cargar_textos()["aviso_ejemplo"])
    print("   Mensaje que saldría en el canal:")
    print("   " + cliente.enviados[-1]["texto"])
    print("Demostración terminada. Nada se publicó en Telegram real.")
    return 0


def pedir_dato(nombre: str) -> str:
    if nombre == "telefono":
        return input("Tu número con código de país (ejemplo +52...): ").strip()
    if nombre == "codigo":
        return input("Código que llegó a tu Telegram: ").strip()
    if nombre == "contrasena":
        return getpass.getpass("Contraseña de verificación en dos pasos: ")
    return input(f"{nombre}: ").strip()


def conectar() -> int:
    config = cargar_config()
    faltan = config.faltan_credenciales()
    if faltan:
        print("Faltan datos para conectar: " + ", ".join(faltan) + ".")
        print("Ponlos en variables de entorno o en config.local.json")
        print("(hay plantilla en config.ejemplo.json). No se guardan en el código.")
        return 1
    cliente = ClienteTdlib(config, pedir_dato)
    club = ClubFans(cliente, config, cargar_textos())
    print("Conectando con Telegram. Deja esta ventana abierta;")
    print("el club atiende mientras el programa esté corriendo.")
    try:
        cliente.escuchar(club.procesar_actualizacion)
    except KeyboardInterrupt:
        print("Club detenido.")
    finally:
        cliente.cerrar()
    return 0


def publicar_aviso(ruta: str) -> int:
    config = cargar_config()
    texto = Path(ruta).read_text(encoding="utf-8").strip()
    faltan = config.faltan_credenciales()
    if faltan:
        print("Faltan datos para conectar: " + ", ".join(faltan) + ".")
        return 1
    cliente = ClienteTdlib(config, pedir_dato)
    club = ClubFans(cliente, config, cargar_textos())
    try:
        # Primero se atiende la autorización hasta quedar listo.
        while not cliente.autorizado:
            actualizacion = cliente._recibir(1.0)
            if actualizacion:
                cliente._procesar_actualizacion(actualizacion, None)
        club.publicar_aviso(texto)
    finally:
        cliente.cerrar()
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Club de fans Ann Gt")
    parser.add_argument("--simulado", action="store_true",
                        help="demostración sin cuenta real")
    parser.add_argument("--conectar", action="store_true",
                        help="conectar la cuenta real y atender el club")
    parser.add_argument("--aviso", metavar="ARCHIVO",
                        help="publicar el aviso guardado en ese archivo")
    args = parser.parse_args()
    if args.simulado:
        return demostracion()
    if args.conectar:
        return conectar()
    if args.aviso:
        return publicar_aviso(args.aviso)
    parser.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
