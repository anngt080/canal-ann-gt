#!/usr/bin/env python3
"""Asistente de conexión del canal Ann Gt, pensado para NVDA.

Todo se anuncia en texto claro, paso por paso. Los datos privados
(api_id, api_hash, teléfono, código) los escribe Ann Gt aquí, en su
laptop; nunca viajan por chat y nunca se publican. La configuración
queda guardada solo en su equipo, en config.local.json.

Nada se publica en el canal sin que ella escriba SI en pantalla.
"""
import getpass
import re
import threading
import sys
import time
import traceback
from pathlib import Path

# La carpeta del programa siempre en la ruta de búsqueda: con el
# Python portable (python-embed + python312._pth) la carpeta del
# script no siempre entra sola, y sin esto el programa moría al
# arrancar sin anunciar nada (v0.6.0 en la laptop de Ann Gt:
# NVDA solo decía «en blanco»).
_CARPETA_PROGRAMA = Path(__file__).resolve().parent
if str(_CARPETA_PROGRAMA) not in sys.path:
    sys.path.insert(0, str(_CARPETA_PROGRAMA))

# Si algo falla al importar, no morir en silencio: se guarda el
# error y main() lo anuncia en español simple y lo deja escrito en
# error-programa.txt junto al programa.
_ERROR_ARRANQUE = None
try:
    from club.club import ClubFans
    from club.cola import ColaPublicaciones
    from club.cliente import ClienteSimulado, ClienteTdlib
    from club import actualizador, inicio_windows, whatsapp
    from club.config import RAIZ, cargar_config, guardar_config
    from club.textos import cargar_textos
    from club.rutas import (asegurar_carpeta_datos,
                            carpeta_ejecutable, carpeta_recursos)
except Exception:  # noqa: BLE001 - se anuncia en main()
    _ERROR_ARRANQUE = traceback.format_exc()
    ClubFans = ColaPublicaciones = None
    ClienteSimulado = ClienteTdlib = None
    actualizador = inicio_windows = whatsapp = None
    RAIZ = _CARPETA_PROGRAMA
    cargar_config = guardar_config = cargar_textos = None
    asegurar_carpeta_datos = carpeta_ejecutable = None
    carpeta_recursos = None

VERSION = "0.8.8"

MENSAJE_PRUEBA = (
    "Hola 🌨️🌊 Ya estoy conectando mi canal con mi programa. "
    "Si lees esto, es que la prueba salió bien. "
    "El que se duerme, se pierde el chisme."
)


def decir(texto=""):
    try:
        print(texto, flush=True)
    except (UnicodeEncodeError, OSError):
        # Consola que no acepta acentos o emojis: decirlo igual,
        # en texto simple, antes que quedarse en blanco.
        seguro = str(texto).encode("ascii", "replace").decode("ascii")
        try:
            print(seguro, flush=True)
        except OSError:
            pass


def anunciar_error(detalle, carpeta=None):
    """Anuncia un fallo en español simple y lo guarda en un archivo.

    Nunca deja la ventana en blanco: Ann Gt escucha qué pasó y el
    detalle técnico queda en error-programa.txt junto al programa,
    para que Nala lo revise sin hacerla depurar.
    """
    decir("Ay, guapi, el programa tuvo un problema y no pudo seguir.")
    decir("Tu canal y tus datos no se dañaron.")
    destino = Path(carpeta or RAIZ) / "error-programa.txt"
    try:
        destino.write_text(
            "Error del programa del canal Ann Gt, versión "
            + VERSION + "\n\n" + str(detalle) + "\n",
            encoding="utf-8")
        decir("Guardé el detalle del problema en el archivo "
              "error-programa.txt, en la carpeta del programa.")
    except OSError:
        decir("Ni siquiera pude guardar el detalle del problema.")
    decir("Avísale a Nala y ella lo arregla.")
    return 1


def preguntar(texto, entrada=input):
    return entrada(texto).strip()


def pedir_si_no(texto, entrada=input):
    while True:
        respuesta = preguntar(texto + " Escribe SI o NO y pulsa Intro: ",
                              entrada).lower()
        if respuesta in ("si", "sí", "s"):
            return True
        if respuesta in ("no", "n"):
            return False
        decir("No entendí. Escribe SI para sí o NO para no.")


def pedir_api_id(config, entrada=input):
    while True:
        valor = preguntar(
            "Paso 1 de 4. Escribe tu api_id, que es solo un número, "
            "y pulsa Intro: ", entrada)
        valor = valor.replace(" ", "")
        if valor.isdigit() and len(valor) >= 5:
            config.api_id = int(valor)
            return
        decir("Eso no parece un api_id. Es el número que te mostró "
              "my.telegram.org. Inténtalo de nuevo.")


def pedir_api_hash(config, entrada=input):
    while True:
        valor = preguntar(
            "Paso 2 de 4. Pega tu api_hash, la clave larga, "
            "y pulsa Intro: ", entrada)
        valor = valor.replace(" ", "")
        if re.fullmatch(r"[0-9a-fA-F]{32}", valor):
            config.api_hash = valor
            return
        decir("Esa clave no tiene el tamaño esperado. Debe tener "
              "32 letras y números. Cópiala de nuevo de "
              "my.telegram.org e inténtalo otra vez.")


def pedir_telefono(config, entrada=input):
    while True:
        valor = preguntar(
            "Paso 3 de 4. Escribe tu número de teléfono con código "
            "de país, por ejemplo +52 seguido de tu número, "
            "y pulsa Intro: ", entrada)
        limpio = re.sub(r"[\s\-()]", "", valor)
        if re.fullmatch(r"\+\d{10,15}", limpio):
            config.telefono = limpio
            return
        decir("Ese número no se ve completo. Empieza con el signo "
              "más, luego 52 si es de México, luego tu número "
              "de 10 dígitos.")


def pedir_dato_accesible(nombre, entrada=input):
    if nombre == "telefono":
        return preguntar("Escribe tu número con código de país "
                         "y pulsa Intro: ", entrada)
    if nombre == "codigo":
        decir("Paso 4 de 4. Telegram te mandó un código a tu "
              "aplicación de Telegram, en un mensaje de Telegram.")
        decir("Abre Telegram, lee el código y vuelve a esta ventana.")
        while True:
            valor = preguntar("Escribe el código y pulsa Intro: ",
                              entrada).replace(" ", "")
            if valor.isdigit() and 4 <= len(valor) <= 8:
                return valor
            decir("El código es solo números. Revísalo e inténtalo "
                  "de nuevo.")
    if nombre == "contrasena":
        decir("Tu cuenta tiene verificación en dos pasos.")
        return getpass.getpass(
            "Escribe tu contraseña de Telegram y pulsa Intro. "
            "No se va a escuchar ni ver mientras escribes: ")
    return preguntar(nombre + ": ", entrada)


def preparar_datos(config, entrada=input):
    if config.api_id and config.api_hash and config.telefono:
        decir("Ya tienes tus datos guardados en esta laptop.")
        if pedir_si_no("¿Quieres usar los datos guardados?", entrada):
            return config
        decir("Muy bien, los escribimos de nuevo.")
    decir("Te voy a pedir tres datos, uno por uno.")
    decir("Estos datos se quedan en tu laptop. No se mandan a nadie.")
    pedir_api_id(config, entrada)
    decir("api_id guardado.")
    pedir_api_hash(config, entrada)
    decir("api_hash guardado.")
    pedir_telefono(config, entrada)
    decir("Teléfono guardado.")
    guardar_config(config)
    decir("Tus datos quedaron guardados solo en esta laptop, "
          "en el archivo config.local.json. No compartas ese archivo.")
    return config


def identificar_canal(cliente, config, guardar=True, intentos=3,
                      dormir=time.sleep):
    # Canal ya guardado: no buscar de nuevo, directo a atender.
    if config.canal_id:
        decir("Tu canal ya está guardado en esta laptop: t.me/"
              + config.canal_usuario + ".")
        decir("No lo busco otra vez. Atiendo tu canal directo.")
        return True
    decir("Ahora busco tu canal: t.me/" + config.canal_usuario)
    decir("Puede tardar un poco. Te aviso cada 15 segundos "
          "mientras sigo buscando.")
    chat = None
    for intento in range(1, intentos + 1):
        try:
            chat = cliente.buscar_chat_publico(config.canal_usuario)
            break
        except Exception as error:  # timeout o red: reintentar
            decir("Todavía no lo encuentro: " + str(error))
            if intento < intentos:
                decir("Lo intento otra vez. Sigo buscando tu "
                      "canal, espera.")
                dormir(5)
    if not chat or chat.get("@type") == "error" or not chat.get("id"):
        decir("No encontré tu canal con ese enlace después de "
              + str(intentos) + " intentos.")
        decir("Revisa tu internet y que el enlace sea "
              "anngt_oficial. No se cerró el programa: vuelves "
              "al menú y puedes intentarlo otra vez con la "
              "opción 1.")
        return False
    config.canal_id = int(chat["id"])
    titulo = chat.get("title", "tu canal")
    decir("Canal encontrado: " + titulo + ".")
    if guardar:
        decir("Su número interno quedó guardado en tu laptop. "
              "La próxima vez no lo busco otra vez.")
    try:
        grupo = cliente.grupo_vinculado(chat)
    except Exception:
        grupo = None
    if grupo:
        config.grupo_id = int(grupo)
        decir("También encontré el grupo de comentarios pegado "
              "a tu canal. Ahí también daré bienvenidas.")
    else:
        decir("Tu canal no tiene grupo de comentarios pegado, "
              "o no lo pude leer. No pasa nada: atiendo el canal.")
    if guardar:
        guardar_config(config)
    return True


def ofrecer_prueba(cliente, config, textos, entrada=input):
    decir("Antes de empezar, te ofrezco una prueba segura.")
    decir("Puedo publicar este mensaje de prueba en tu canal:")
    decir("«" + MENSAJE_PRUEBA + "»")
    decir("Solo se publica si escribes SI. Si escribes NO, "
          "no se publica nada.")
    if pedir_si_no("¿Publico el mensaje de prueba?", entrada):
        club = ClubFans(cliente, config, textos, avisar=decir)
        club.publicar_aviso(MENSAJE_PRUEBA)
        decir("Mensaje de prueba publicado. Revísalo en tu canal.")
    else:
        decir("Perfecto, no se publicó nada.")


def atender(cliente, config, textos):
    club = ClubFans(cliente, config, textos, avisar=decir)
    cola = ColaPublicaciones(avisar=decir)
    cola.buscar_e_importar()
    cola.revisar_semana_en_linea()
    decir("Ya estoy atendiendo tu canal.")
    decir("Cuando entre alguien nuevo, le doy la bienvenida "
          "con tu texto aprobado.")
    cola.anunciar_estado()
    decir("Tu semana aprobada me llega sola desde tu repositorio: "
          "tú no descargas ningún archivo. Reviso cada rato por si "
          "hay semana nueva y publico cada cosa a su hora. Solo "
          "publico semanas que tú aprobaste.")
    decir("Deja esta ventana abierta. Para salir, pulsa "
          "Control más C.")
    ultima_revision = [0.0]

    def revisar_cola():
        # Cada 30 segundos: buscar semana nueva y publicar lo que toque.
        # Un fallo aquí NO cierra el programa: se anuncia y se
        # reintenta en la siguiente revisión.
        if time.time() - ultima_revision[0] < 30:
            return
        ultima_revision[0] = time.time()
        try:
            cola.buscar_e_importar()
            cola.revisar_semana_en_linea()
            if config.canal_id:
                cola.publicar_vencidas(cliente, config.canal_id)
        except Exception:
            decir("Tuve un problema revisando tus publicaciones. "
                  "No se cerró el programa: sigo atendiendo tu "
                  "canal y lo intento otra vez en un momento.")
            anunciar_error(traceback.format_exc())

    # Al arrancar se publican de una vez las vencidas (laptop apagada).
    try:
        if config.canal_id:
            cola.publicar_vencidas(cliente, config.canal_id)
    except Exception:
        decir("Tuve un problema publicando lo vencido al "
              "arrancar. Sigo atendiendo tu canal y lo intento "
              "otra vez en un momento.")
        anunciar_error(traceback.format_exc())
    hilo_whatsapp = atender_whatsapp_en_segundo_plano()
    while True:
        try:
            cliente.escuchar(club.procesar_actualizacion,
                             revisar_cola)
            break
        except KeyboardInterrupt:
            decir("Programa detenido. Tu canal queda como estaba.")
            break
        except Exception:
            decir("Tuve un problema atendiendo tu canal. No se "
                  "cerró el programa: lo intento otra vez.")
            anunciar_error(traceback.format_exc())
            time.sleep(5)


def asistente(entrada=input, cliente=None, simulado=False):
    decir("Programa del canal Ann Gt en Telegram, versión " + VERSION + ".")
    decir("Yo te guío paso por paso. Todo lo que necesites "
          "te lo voy a anunciar en esta ventana.")
    config = cargar_config()
    config.canal_usuario = "anngt_oficial"
    if simulado:
        decir("Modo de prueba: nada de esto toca tu Telegram real.")
        cliente = cliente or ClienteSimulado()
    else:
        preparar_datos(config, entrada)
        decir("Conectando con Telegram. Espera un momento.")
        cliente = cliente or ClienteTdlib(
            config,
            lambda nombre: pedir_dato_accesible(nombre, entrada),
            avisar=decir)
    try:
        if not cliente.esperar_autorizado():
            decir("No se pudo conectar en el tiempo de espera.")
            decir("Revisa tu internet y tus datos, y abre el "
                  "programa otra vez. Nada se publicó.")
            return 1
        decir("Cuenta conectada. Bienvenida de vuelta, Ann Gt.")
        if not identificar_canal(cliente, config, guardar=not simulado):
            decir("Vuelves al menú principal. Cuando quieras, "
                  "elige la opción 1 para intentarlo otra vez.")
            return menu(entrada)
        ofrecer_prueba(cliente, config, cargar_textos(), entrada)
        if simulado:
            decir("Prueba terminada. Nada se publicó en Telegram real.")
            return 0
        atender(cliente, config, cargar_textos())
        return 0
    except KeyboardInterrupt:
        decir("Programa detenido por ti. Nada más se publicó.")
        return 0
    except Exception:
        decir("Algo salió mal atendiendo tu canal.")
        anunciar_error(traceback.format_exc())
        decir("No se cerró el programa. Vuelves al menú "
              "principal.")
        return menu(entrada)
    finally:
        try:
            cliente.cerrar()
        except Exception:
            pass


def anunciar_estado_inicio(base=None):
    if inicio_windows.esta_activado(base):
        decir("El inicio automático está ACTIVADO.")
        decir("Cuando enciendas tu laptop e inicies sesión en "
              "Windows, el programa se abre solo, minimizado, y "
              "atiende tu canal sin pedirte datos.")
    else:
        decir("El inicio automático está DESACTIVADO.")
        decir("El programa solo trabaja cuando tú lo abres.")


def menu_inicio_automatico(entrada=input, base=None,
                           carpeta_programa=None):
    decir("Inicio automático con Windows.")
    decir("Si lo activas, al encender tu laptop el programa se "
          "abre solo y atiende tu canal: bienvenidas y las "
          "publicaciones de la semana a su hora.")
    anunciar_estado_inicio(base)
    while True:
        decir("Escribe el número de lo que quieres y pulsa Intro.")
        decir("1. Activar el inicio automático.")
        decir("2. Desactivar el inicio automático.")
        decir("3. Consultar si está activado.")
        decir("4. Volver al menú principal.")
        opcion = preguntar("Tu opción: ", entrada)
        if opcion == "1":
            try:
                inicio_windows.activar(
                    carpeta_programa or carpeta_ejecutable(), base)
            except OSError as error:
                decir("No pude activar el inicio automático: "
                      + str(error))
                decir("No se cambió nada. Avísale a Nala qué "
                      "mensaje salió.")
                continue
            decir("Listo. Inicio automático ACTIVADO.")
            decir("Desde la próxima vez que enciendas tu laptop, "
                  "el programa se abre solo, minimizado. Para "
                  "ver su ventana, búscala con Alt más Tabulador: "
                  "se llama Programa del canal Ann Gt.")
            decir("Ojo: para que entre directo sin pedir datos, "
                  "primero conecta tu cuenta una vez con la "
                  "opción 1 del menú principal.")
        elif opcion == "2":
            if inicio_windows.desactivar(base):
                decir("Listo. Inicio automático DESACTIVADO.")
                decir("El programa ya no se abrirá solo. Tu canal "
                      "y tus datos quedan como estaban.")
            else:
                decir("El inicio automático ya estaba desactivado. "
                      "No cambié nada.")
        elif opcion == "3":
            anunciar_estado_inicio(base)
        elif opcion == "4":
            return 0
        else:
            decir("Escribe 1, 2, 3 o 4.")


def ya_conecto_antes(config):
    return bool(config.api_id and config.api_hash and config.telefono
                and config.canal_id)


def arranque_automatico(entrada=input, cliente=None, simulado=False,
                        config=None):
    """Arranque al encender Windows: directo a atender el canal."""
    decir("Programa del canal Ann Gt en Telegram, versión "
          + VERSION + ".")
    decir("Arranque automático: Windows me abrió solo.")
    revisar_actualizaciones_en_segundo_plano()
    config = config or cargar_config()
    config.canal_usuario = "anngt_oficial"
    if not simulado and not ya_conecto_antes(config):
        decir("Todavía no has conectado tu cuenta en esta laptop, "
              "así que no puedo atender tu canal todavía.")
        decir("Primero conecta tu cuenta con la opción 1 del menú "
              "principal. Solo se hace una vez.")
        decir("Te dejo en el menú principal para que lo hagas "
              "cuando quieras.")
        return menu(entrada)
    if simulado:
        decir("Modo de prueba: nada de esto toca tu Telegram real.")
        cliente = cliente or ClienteSimulado()
    else:
        decir("Ya tienes tu cuenta conectada en esta laptop, "
              "así que no te pido ningún dato.")
        cliente = cliente or ClienteTdlib(
            config,
            lambda nombre: pedir_dato_accesible(nombre, entrada),
            avisar=decir)
    try:
        if not cliente.esperar_autorizado():
            decir("No se pudo conectar en el tiempo de espera.")
            decir("Revisa tu internet. Nada se publicó. Abre el "
                  "programa desde el menú cuando puedas.")
            return 1
        decir("Cuenta conectada. Bienvenida de vuelta, Ann Gt.")
        if not identificar_canal(cliente, config, guardar=not simulado):
            decir("Vuelves al menú principal. Cuando quieras, "
                  "elige la opción 1 para intentarlo otra vez.")
            return menu(entrada)
        # Sin mensaje de prueba: directo a atender el canal.
        atender(cliente, config, cargar_textos())
        if simulado:
            decir("Prueba de arranque automático terminada. "
                  "Nada se publicó en Telegram real.")
        return 0
    except KeyboardInterrupt:
        decir("Programa detenido por ti. Nada más se publicó.")
        return 0
    except Exception:
        decir("Algo salió mal en el arranque automático.")
        anunciar_error(traceback.format_exc())
        decir("No se cerró el programa. Vuelves al menú "
              "principal.")
        return menu(entrada)
    finally:
        try:
            cliente.cerrar()
        except Exception:
            pass



# --- WhatsApp (v0.6.0, no oficial, decisión informada de Ann Gt) -----
def _avisar_codigo_whatsapp(codigo):
    decir("Tu código de emparejamiento de WhatsApp es: " + codigo)
    decir("Te lo leo por partes: " + ", ".join(codigo) + ".")
    decir("En tu teléfono abre WhatsApp, ve a Ajustes, luego "
          "Dispositivos vinculados, luego Vincular un dispositivo, "
          "y elige vincular con número de teléfono. Ahí escribes "
          "ese código. El código dura unos 3 minutos; yo espero "
          "aquí.")


def _guardar_canal_whatsapp(estado, canal):
    estado["canal_jid"] = canal["jid"]
    estado["canal_nombre"] = canal["nombre"]
    whatsapp.guardar_estado(estado)
    decir("Canal elegido: " + canal["nombre"] + ". "
          "Solo ahí publicaré en WhatsApp, nunca a "
          "personas ni grupos.")
    return True


def _consultar_puente_con_avisos(consulta, tiempo_limite=20,
                                 aviso_cada=5,
                                 mensaje_espera=None):
    """Consulta al puente sin silencio largo ni cuelgue.

    La consulta corre en un hilo aparte: cada aviso_cada segundos
    se anuncia que sigue buscando, y si vence tiempo_limite se
    abandona la espera con TimeoutError para ofrecer reintentar,
    pegar el enlace o dejarlo para después. Nunca se queda
    callado buscando para siempre.
    """
    resultado = {}

    def correr():
        try:
            resultado["valor"] = consulta()
        except BaseException as error:  # se relanza en el hilo principal
            resultado["error"] = error

    hilo = threading.Thread(target=correr, daemon=True)
    hilo.start()
    limite = time.monotonic() + tiempo_limite
    while True:
        restante = limite - time.monotonic()
        if restante <= 0:
            raise TimeoutError(
                "WhatsApp tardó demasiado en responder.")
        hilo.join(min(aviso_cada, restante))
        if not hilo.is_alive():
            break
        if time.monotonic() < limite:
            decir(mensaje_espera or (
                "Sigo buscando tus canales de WhatsApp, espera. "
                "No se cerró el programa."))
    if "error" in resultado:
        raise resultado["error"]
    return resultado.get("valor")



def _elegir_canal_whatsapp(puente, estado, entrada=input,
                           dormir=time.sleep, intentos_lista=3,
                           tiempo_limite_lista=20, aviso_cada=5):
    """Elige su canal desde la lista de canales que administra.

    La lista es el camino principal: se espera la sincronización
    anunciando y se reintenta. El enlace pegado es solo respaldo;
    si WhatsApp no puede leerlo, se anuncia en español simple
    (nunca el error técnico) y se vuelve a buscar la lista.
    """
    while True:
        canales = []
        for intento in range(1, intentos_lista + 1):
            if intento == 1:
                decir("Busco tus canales de WhatsApp donde eres "
                      "administradora. Espera unos segundos "
                      "mientras WhatsApp los sincroniza.")
            else:
                decir("Sigo esperando que WhatsApp sincronice tus "
                      "canales. Vuelvo a buscar tu lista.")
            try:
                canales = _consultar_puente_con_avisos(
                    puente.listar_canales,
                    tiempo_limite=tiempo_limite_lista,
                    aviso_cada=aviso_cada) or []
            except TimeoutError:
                # Venció el límite: no se insiste en silencio,
                # se le ofrecen las opciones de una vez.
                decir("No pude leer tus canales ahorita porque "
                      "WhatsApp tardó demasiado en responder. "
                      "Tu canal existe y no se cerró el programa.")
                canales = []
                break
            except Exception:
                # Nunca se le anuncia el error técnico.
                decir("Todavía no pude leer tus canales.")
                canales = []
            if canales:
                break
            if intento < intentos_lista:
                decir("Espero unos segundos y lo intento otra vez.")
                dormir(5)
        if canales:
            decir("Estos son tus canales donde eres "
                  "administradora. Escribe el número del tuyo "
                  "y pulsa Intro.")
            for numero, canal in enumerate(canales, 1):
                decir(f"{numero}. {canal['nombre']}.")
            decir("0. Buscar tu lista otra vez.")
            while True:
                opcion = preguntar("Tu opción: ", entrada)
                if opcion == "0":
                    break
                if opcion.isdigit() and 1 <= int(opcion) <= len(canales):
                    return _guardar_canal_whatsapp(
                        estado, canales[int(opcion) - 1])
                decir("Esa opción no existe. Escribe el número "
                      "de tu canal, o 0 para buscar tu lista "
                      "otra vez.")
            continue  # ella pidió buscar la lista otra vez
        decir("Todavía no pude leer tus canales. Tu canal "
              "existe; es WhatsApp que todavía no me lo muestra "
              "a mí.")
        decir("Escribe 1 para buscar tu lista otra vez, "
              "2 para pegar el enlace de tu canal como "
              "respaldo, o 3 para dejarlo para después. "
              "Luego pulsa Intro.")
        while True:
            opcion = preguntar("Tu opción: ", entrada)
            if opcion in ("1", "2", "3"):
                break
            decir("Escribe 1, 2 o 3.")
        if opcion == "1":
            continue
        if opcion == "3":
            return False
        decir("Pega el enlace de tu canal de WhatsApp, el que "
              "empieza con whatsapp.com/channel, y pulsa Intro. "
              "Si pulsas Intro sin pegar nada, vuelvo a buscar "
              "tu lista.")
        enlace = preguntar("Enlace de tu canal: ", entrada)
        if not enlace:
            continue
        try:
            canal = _consultar_puente_con_avisos(
                lambda: puente.canal_por_enlace(enlace),
                tiempo_limite=tiempo_limite_lista,
                aviso_cada=aviso_cada,
                mensaje_espera=("Sigo leyendo tu enlace de "
                                "WhatsApp, espera. No se cerró "
                                "el programa."))
        except Exception:
            # El enlace largo a veces no se puede leer; el error
            # técnico nunca se le anuncia. Se vuelve a la lista.
            decir("WhatsApp no pudo leer ese enlace ahorita. "
                  "No es tu culpa y no se dañó nada. Vuelvo a "
                  "buscar tu lista de canales para que elijas "
                  "el tuyo por número.")
            continue
        if not canal:
            decir("No encontré un canal con ese enlace. Vuelvo "
                  "a buscar tu lista de canales.")
            continue
        if not canal.get("es_admin"):
            decir("Ese canal es " + canal["nombre"] + ", pero no "
                  "apareces como administradora, así que no "
                  "puedo publicar ahí. No lo elijo. Vuelvo a "
                  "buscar tu lista de canales.")
            continue
        return _guardar_canal_whatsapp(estado, canal)


def _pedir_numero_whatsapp(entrada=input, guardado=""):
    """Número confirmado por ella, sin anunciar el número completo."""
    digitos = whatsapp.normalizar_telefono_emparejamiento(guardado)
    if len(digitos) >= 10:
        while True:
            decir("Tengo guardado tu número de WhatsApp terminado en "
                  + digitos[-4:] + ".")
            decir("Escribe 1 para pedir el código para ese número, "
                  "o 2 para escribir otro número, y pulsa Intro.")
            opcion = preguntar("Tu opción: ", entrada)
            if opcion == "1":
                return guardado
            if opcion == "2":
                break
            decir("Escribe 1 o 2.")
    while True:
        valor = preguntar(
            "Escribe tu número de WhatsApp Business con código de "
            "país, por ejemplo +52 seguido de tu número de 10 "
            "dígitos, y pulsa Intro: ", entrada)
        limpio = re.sub(r"[\s\-()]", "", valor)
        if re.fullmatch(r"\+\d{10,15}", limpio):
            return limpio
        decir("Ese número no se ve completo. Empieza con el "
              "signo más, luego 52 si es de México, luego tu "
              "número de 10 dígitos.")


def _anunciar_fallo_emparejamiento(error):
    decir("No se pudo emparejar tu WhatsApp Business: "
          + str(error))
    decir("Las causas más probables son estas: el código dura "
          "unos 3 minutos y pudo vencer; el número guardado no "
          "es el de tu WhatsApp Business; o ya tienes el límite "
          "de dispositivos vinculados y hay que quitar uno que "
          "ya no uses desde tu teléfono.")
    decir("El intento que falló ya se limpió, para que el "
          "siguiente código sea nuevo. Nada se publicó y el "
          "programa no se cerró.")


def conectar_whatsapp(entrada=input, puente=None,
                      fabrica_puente=None):
    decir("WhatsApp, conectar tu canal.")
    decir(whatsapp.AVISO_RIESGO)
    if not pedir_si_no("¿Quieres conectar tu WhatsApp así, "
                       "con ese cuidado?", entrada):
        decir("Muy bien, no conecto nada de WhatsApp.")
        return None
    decir("Perfecto. Reviso si ya tienes una sesión guardada "
          "en esta laptop.")
    estado = whatsapp.cargar_estado()
    puente_inyectado = puente is not None
    puente = puente or whatsapp.PuenteWhatsApp(avisar=decir)
    telefono = estado.get("telefono") or ""
    numero_confirmado = False
    while True:
        if (not whatsapp.hay_sesion_registrada()
                and not numero_confirmado):
            telefono = _pedir_numero_whatsapp(entrada, telefono)
            numero_confirmado = True
            estado["telefono"] = telefono
            whatsapp.guardar_estado(estado)
        decir("Conectando con WhatsApp. Te voy anunciando "
              "cada paso mientras espera.")
        try:
            puente.conectar(telefono, _avisar_codigo_whatsapp)
            break
        except Exception as error:
            puente.cerrar()
            if "restricci" in str(error).lower():
                decir(str(error))
                decir("Por cuidado de tu número no reintento. "
                      "Vuelves al menú de WhatsApp.")
                return None
            _anunciar_fallo_emparejamiento(error)
            while True:
                decir("Escribe 1 para intentarlo otra vez con el "
                      "mismo número, 2 para escribir otro número, "
                      "o 3 para volver al menú de WhatsApp. Luego "
                      "pulsa Intro.")
                opcion = preguntar("Tu opción: ", entrada)
                if opcion in ("1", "2", "3"):
                    break
                decir("Escribe 1, 2 o 3.")
            if opcion == "3":
                return None
            if opcion == "2":
                telefono = ""
                numero_confirmado = False
            # Reintento fresco: proceso nuevo y, si el intento
            # anterior no registró sesión, carpeta limpia. Una
            # sesión ya conectada nunca se borra aquí.
            if fabrica_puente is not None:
                puente = fabrica_puente()
            elif not puente_inyectado:
                puente = whatsapp.PuenteWhatsApp(avisar=decir)
    decir("WhatsApp conectado como dispositivo vinculado.")
    if not estado.get("canal_jid"):
        if not _elegir_canal_whatsapp(puente, estado, entrada):
            decir("Sin canal elegido no publico nada en WhatsApp. "
                  "Puedes elegirlo luego desde el menú de WhatsApp.")
            return puente
    try:
        puente.fijar_canal(estado["canal_jid"])
    except Exception as error:
        decir("No pude fijar tu canal: " + str(error))
        return puente
    decir("Tu canal de WhatsApp es: "
          + estado.get("canal_nombre", "tu canal") + ".")
    return puente


def atender_whatsapp(puente=None, entrada=input):
    """Modo escucha de WhatsApp: cola semanal con salvaguardas."""
    decir("WhatsApp, atender tu canal.")
    estado = whatsapp.cargar_estado()
    if not estado.get("canal_jid"):
        decir("Todavía no elegiste tu canal de WhatsApp. Conecta "
              "desde el menú de WhatsApp y elige tu canal primero.")
        return 1
    if puente is None:
        puente = conectar_whatsapp(entrada)
        if puente is None:
            return 1
    cola = whatsapp.ColaWhatsApp(avisar=decir)
    cola.buscar_e_importar()
    decir("Ya estoy atendiendo tu canal de WhatsApp.")
    cola.anunciar_estado()
    decir("Publico solo tu semana aprobada, máximo 5 al día, "
          "entre 9:00 y 22:30, sin ráfagas.")
    decir("Deja esta ventana abierta. Para salir, pulsa "
          "Control más C.")
    try:
        while True:
            cola.buscar_e_importar()
            cola.publicar_vencidas(puente.publicar,
                                   estado["canal_jid"])
            time.sleep(60)
    except whatsapp.SesionCerrada as error:
        decir(str(error))
        decir("Me detengo con WhatsApp por cuidado de tu número. "
              "Tu canal de Telegram no se toca.")
        return 1
    except KeyboardInterrupt:
        decir("Programa detenido por ti. Nada más se publicó.")
        return 0
    finally:
        puente.cerrar()


def atender_whatsapp_en_segundo_plano():
    """Si ya conectó WhatsApp antes, lo atiende junto a Telegram."""
    import threading
    estado = whatsapp.cargar_estado()
    if not (whatsapp.hay_sesion_registrada()
            and estado.get("canal_jid")):
        return None

    def trabajar():
        try:
            puente = whatsapp.PuenteWhatsApp(avisar=decir)
            puente.conectar(estado.get("telefono", ""),
                            _avisar_codigo_whatsapp)
            puente.fijar_canal(estado["canal_jid"])
            decir("WhatsApp conectado. Atiendo también tu canal "
                  "de WhatsApp: "
                  + estado.get("canal_nombre", "tu canal") + ".")
            cola = whatsapp.ColaWhatsApp(avisar=decir)
            while True:
                cola.buscar_e_importar()
                cola.publicar_vencidas(puente.publicar,
                                       estado["canal_jid"])
                time.sleep(60)
        except whatsapp.SesionCerrada as error:
            decir(str(error))
            decir("Me detengo con WhatsApp por cuidado de tu "
                  "número. Telegram sigue trabajando.")
        except Exception as error:
            decir("WhatsApp se detuvo: " + str(error)
                  + ". Telegram sigue trabajando.")

    hilo = threading.Thread(target=trabajar, daemon=True)
    hilo.start()
    return hilo


def menu_whatsapp(entrada=input):
    decir("WhatsApp, tu canal.")
    try:
        return _menu_whatsapp(entrada)
    except KeyboardInterrupt:
        decir("Volviste al menú principal. Nada se publicó.")
        return 0
    except Exception:
        decir("Algo salió mal en WhatsApp y no pude seguir ahí. "
              "Tu canal y tus datos no se dañaron. Vuelves al "
              "menú principal.")
        anunciar_error(traceback.format_exc())
        return 0


def _menu_whatsapp(entrada=input):
    decir(whatsapp.AVISO_RIESGO)
    while True:
        estado = whatsapp.cargar_estado()
        if whatsapp.hay_sesion_registrada() and estado.get("canal_jid"):
            decir("Estado: sesión guardada en esta laptop y canal "
                  "elegido: "
                  + estado.get("canal_nombre", "tu canal") + ".")
        elif whatsapp.hay_sesion_registrada():
            decir("Estado: sesión guardada, pero todavía no "
                  "eliges tu canal.")
        elif whatsapp.hay_sesion():
            decir("Estado: un intento anterior no terminó de "
                  "emparejar. Al conectar empiezo limpio, con un "
                  "código nuevo.")
        else:
            decir("Estado: WhatsApp no conectado todavía.")
        decir("Escribe el número de lo que quieres y pulsa Intro.")
        decir("1. Conectar mi WhatsApp y elegir mi canal.")
        decir("2. Atender mi canal de WhatsApp ahora.")
        decir("3. Consultar el estado.")
        decir("4. Desconectar y borrar la sesión de WhatsApp.")
        decir("5. Volver al menú principal.")
        opcion = preguntar("Tu opción: ", entrada)
        if opcion == "1":
            puente = conectar_whatsapp(entrada)
            if puente is not None:
                puente.cerrar()
                decir("Conexión guardada. Para publicar tu semana, "
                      "elige la opción 2, o deja que el programa "
                      "lo haga solo al atender tu canal.")
        elif opcion == "2":
            return atender_whatsapp(entrada=entrada)
        elif opcion == "3":
            cola = whatsapp.ColaWhatsApp(avisar=decir)
            cola.anunciar_estado()
        elif opcion == "4":
            if pedir_si_no("¿Segura? Se borra la sesión de "
                           "WhatsApp de esta laptop y habría que "
                           "emparejar otra vez.", entrada):
                puente = whatsapp.PuenteWhatsApp(avisar=decir)
                try:
                    puente.desconectar()
                except Exception:
                    puente.cerrar()
                import shutil
                shutil.rmtree(whatsapp.CARPETA_SESION,
                              ignore_errors=True)
                whatsapp.guardar_estado({})
                decir("Sesión de WhatsApp borrada de esta laptop. "
                      "Tu WhatsApp del teléfono no se tocó.")
            else:
                decir("Muy bien, no borro nada.")
        elif opcion == "5":
            return 0
        else:
            decir("Escribe 1, 2, 3, 4, 5 o 6.")


def buscar_actualizaciones(entrada=input):
    """Devuelve True si se actualizó (la ventana nueva ya se abrió
    y esta debe cerrarse para no duplicar el programa)."""
    decir("Buscando actualizaciones nuevas. Espera un momento.")
    try:
        return bool(actualizador.actualizar(
            avisar=decir,
            confirmar=lambda manifiesto: pedir_si_no(
                "¿Quieres actualizar ahora a la versión "
                + manifiesto["version"] + "? Tus datos, tu sesión "
                "y tu cola no se tocan.", entrada)))
    except Exception as error:
        decir("No pude buscar actualizaciones: " + str(error))
        decir("Tu programa sigue como estaba. Revisa tu internet "
              "y, si se repite, avísale a Nala.")
    return False


def revisar_actualizaciones_en_segundo_plano():
    """Revisión automática al arrancar, sin bloquear el programa.

    Solo anuncia si hay versión nueva; aplicar siempre pide su sí
    desde la opción 4 del menú. Nunca interrumpe el modo escucha.
    """
    import threading

    def revisar():
        try:
            if not actualizador.url_manifiesto():
                return
            manifiesto = actualizador.buscar_actualizacion(
                avisar=lambda texto="": None)
            if manifiesto:
                decir("Aviso: hay una versión nueva del programa, "
                      "la " + manifiesto["version"] + ". Cuando "
                      "quieras, abre el menú y elige la opción 4, "
                      "Buscar actualizaciones.")
        except Exception:
            pass  # sin internet no pasa nada; se reintenta luego

    threading.Thread(target=revisar, daemon=True).start()



OPCIONES_MENU = (
    "Escribe el número de lo que quieres y pulsa Intro.",
    "1. Conectar mi cuenta y atender mi canal.",
    "2. Hacer una prueba sin tocar mi Telegram.",
    "3. Inicio automático con Windows: activar, "
    "desactivar o consultar.",
    "4. Buscar actualizaciones nuevas.",
    "5. WhatsApp: conectar y atender mi canal.",
    "6. Salir.",
)


def anunciar_menu():
    for linea in OPCIONES_MENU:
        decir(linea)


def menu(entrada=input):
    revisar_actualizaciones_en_segundo_plano()
    anunciar_estado_inicio()
    while True:
        anunciar_menu()
        opcion = preguntar("Tu opción: ", entrada)
        if opcion == "1":
            asistente(entrada)
        elif opcion == "2":
            asistente(entrada, simulado=True)
        if opcion == "3":
            menu_inicio_automatico(entrada)
        elif opcion == "4":
            if buscar_actualizaciones(entrada):
                decir("Esta ventana se cierra sola; sigue en la "
                      "ventana nueva del programa actualizado.")
                return 0
        elif opcion == "5":
            resultado = menu_whatsapp(entrada)
            if resultado:
                return resultado
        elif opcion == "6":
            decir("Hasta luego, Ann Gt.")
            return 0
        else:
            decir("Escribe 1, 2, 3, 4, 5 o 6.")



def autoprueba(recursos=None):
    """Autoprueba para GitHub Actions en Windows real.

    Anuncia versión, verifica las piezas que viajan dentro del
    programa e imprime el menú principal. No toca cuentas, no
    publica nada y no pide datos. Código 0 solo si todo está.
    """
    decir("Autoprueba del programa del canal Ann Gt, versión "
          + VERSION + ".")
    base = Path(recursos) if recursos else carpeta_recursos()
    piezas = [
        ("textos del canal", [base / "textos.json"]),
        ("versión", [base / "VERSION"]),
        ("dirección de actualizaciones",
         [base / "actualizaciones.json"]),
        ("guía de Windows", [base / "GUIA-WINDOWS.txt"]),
        ("librería de Telegram",
         [base / "tdjson.dll", base / "libtdjson.so",
          base / "libtdjson.dylib"]),
        ("puente de WhatsApp",
         [base / "whatsapp" / "puente.mjs"]),
        ("Node de WhatsApp",
         [base / "whatsapp" / "node" / "node.exe",
          base / "whatsapp" / "node" / "node"]),
        ("biblioteca de WhatsApp",
         [base / "whatsapp" / "node_modules" /
          "@whiskeysockets" / "baileys" / "package.json"]),
    ]
    faltan = []
    for nombre, candidatas in piezas:
        if any(c.exists() for c in candidatas):
            decir("Pieza presente: " + nombre + ".")
        else:
            decir("FALTA la pieza: " + nombre + ".")
            faltan.append(nombre)
    try:
        textos = cargar_textos(base / "textos.json")
        if textos.get("bienvenidas"):
            decir("Textos leídos bien: hay bienvenidas.")
        else:
            decir("FALTA: los textos no traen bienvenidas.")
            faltan.append("bienvenidas")
    except Exception as error:  # noqa: BLE001
        decir("FALTA: no pude leer los textos: " + str(error))
        faltan.append("textos")
    decir("Menú principal:")
    anunciar_menu()
    if faltan:
        decir("Autoprueba FALLÓ. Faltan: " + ", ".join(faltan) + ".")
        return 1
    decir("Autoprueba salió bien. El programa abre y anuncia "
          "su menú.")
    return 0


def limpiar_residuales_en_segundo_plano():
    """Borra el .viejo de la actualización anterior, en silencio.

    En segundo plano y con reintentos durante un minuto: la
    ventana vieja puede seguir abierta unos segundos tras
    actualizar y Windows no deja borrar su .exe hasta que se
    cierra. Ann Gt no borra nada a mano y no se le anuncia
    ningún error técnico si tarda.
    """
    import threading

    def limpiar():
        try:
            actualizador.limpiar_residuales_actualizacion(
                intentos=120, espera=0.5)
        except Exception:
            pass  # se reintenta en el próximo arranque

    threading.Thread(target=limpiar, daemon=True).start()


def main(argumentos=None, entrada=input):
    """Arranque blindado: pase lo que pase, algo se anuncia.

    Nada de ventana en blanco: si el programa no puede arrancar o
    falla a mitad de camino, se dice en español simple y el detalle
    queda en error-programa.txt.
    """
    argumentos = sys.argv[1:] if argumentos is None else argumentos
    decir("Programa del canal Ann Gt, versión " + VERSION + ".")
    if "version" in argumentos:
        return 0
    if _ERROR_ARRANQUE:
        return anunciar_error(_ERROR_ARRANQUE)
    asegurar_carpeta_datos()
    try:
        if "autoprueba" in argumentos:
            return autoprueba()
        limpiar_residuales_en_segundo_plano()
        if "automatico" in argumentos:
            return arranque_automatico(entrada)
        return menu(entrada)
    except KeyboardInterrupt:
        decir("Programa cerrado. Hasta luego, Ann Gt.")
        return 0
    except EOFError:
        decir("Se cerró la entrada del programa. Hasta luego, Ann Gt.")
        return 0
    except Exception:  # noqa: BLE001 - se anuncia, no se esconde
        return anunciar_error(traceback.format_exc())


if __name__ == "__main__":
    sys.exit(main())
