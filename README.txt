CANAL DE ANN GT EN TELEGRAM — PROGRAMA CON TDLIB (PARTES 1, 2 E INICIO AUTOMÁTICO) — versión 0.4.0
=========================================================

QUÉ ES
Un programa en Python que atiende el canal de Telegram de Ann Gt
(https://t.me/anngt_oficial) usando TDLib, la biblioteca oficial
de Telegram, conectado a SU cuenta. No es un bot.
El canal es variado, como su canal de WhatsApp: frases, diario,
música y avisos. No es solo club de fans.

QUÉ HACE ESTA PARTE 1
1. Se conecta a la cuenta con el flujo oficial de TDLib:
   parámetros, teléfono, código que llega a la aplicación y
   contraseña de verificación en dos pasos si la tiene.
2. Da la bienvenida a quien entra al canal o al grupo de comentarios,
   con textos en la voz de Ann Gt guardados en textos.json.
3. Publica avisos en el canal desde un archivo de texto ya aprobado,
   cuidando sus reglas: máximo 5 hashtags y nada de #ParaTi.
4. Solo actúa en su canal y su grupo. Nada de mensajes a
   desconocidos ni a otros chats. Bienvenida una sola vez por persona.

ARCHIVOS
- main.py ............ programa principal (demostración, conectar, aviso)
- club/cliente.py .... conexión: cliente simulado y cliente TDLib real
- club/club.py ....... lógica: bienvenidas y avisos
- club/config.py ..... configuración sin credenciales en el código
- club/textos.py ..... lectura de textos y reglas de avisos
- textos.json ........ bienvenidas y ejemplo de aviso (los aprueba Ann Gt)
- config.ejemplo.json  plantilla de configuración, sin valores reales
- avisos/ ............ avisos listos para publicar, uno por archivo
- tests/test_club.py . pruebas automáticas sin cuenta real
- diseno-club-fans.txt diseño acordado con Ann Gt

CÓMO SE PROBÓ (21 de diciembre de 2026)
1. Pruebas automáticas: 10 pruebas, todas pasan. Cubren bienvenida
   en el canal, bienvenida en el grupo, sin duplicados, nada fuera
   del canal/grupo, aviso válido, límite de hashtags, sin #ParaTi
   y configuración sin credenciales.
   Comando: .venv/bin/python -m unittest discover -s tests -v
2. Demostración simulada: simula una fan nueva y un aviso, y muestra
   los mensajes que saldrían. Nada se publica en Telegram real.
   Comando: .venv/bin/python main.py --simulado
3. Librería TDLib real: en este equipo la librería nativa libtdjson
   (versión 1.8.66) viene en el paquete python-telegram. Se comprobó
   que carga, arranca y pide los parámetros de autorización.
   NO se probó con la cuenta real de Ann Gt: eso se hace con ella.

QUÉ FALTA PARA CONECTAR SU CUENTA
1. Ann Gt guarda su api_id y api_hash (ya creados el 21 dic 2026 en
   la aplicación «Club Ann gt»). Nunca se pasan por chat ni se
   escriben en el código.
2. Copiar config.ejemplo.json como config.local.json en el equipo
   donde correrá el programa y llenar ahí api_id, api_hash, teléfono
   y los id numéricos del canal y del grupo. Ese archivo está en
   .gitignore y no se comparte. También se puede usar variables de
   entorno: TELEGRAM_API_ID, TELEGRAM_API_HASH, CLUB_TELEFONO,
   CLUB_CANAL_ID, CLUB_GRUPO_ID.
3. Instalar la dependencia: pip install -r requirements.txt
4. Correr: python3 main.py --conectar
   Telegram manda un código a su aplicación; ella lo escribe en el
   programa. Si tiene verificación en dos pasos, también su contraseña.
5. Probar juntas: que alguien de confianza entre al canal y confirmar
   que la bienvenida sale bien antes de anunciar nada.

DÓNDE CORRERÍA
- En su laptop: funciona mientras la laptop esté encendida y con el
  programa abierto. Simple para empezar y probar.
- En un servidor siempre encendido: bienvenidas al instante a
  cualquier hora. Es la opción buena cuando el canal crezca.
La sesión de TDLib queda guardada en la carpeta datos-tdlib; esa
carpeta equivale a su cuenta iniciada y hay que cuidarla como una
contraseña: no se comparte ni se sube a ningún lado.

DECISIONES DE ANN GT (21 de diciembre de 2026)
1. Enlace del canal: anngt_oficial, ya cambiado por ella.
2. Bienvenida aprobada por ella (neutra, mi música y mis frases,
   cierre «El que se duerme, se pierde el chisme»).
3. El programa corre en su laptop Windows con NVDA, porque el
   equipo de Nala no tiene conexión directa a Telegram.

PAQUETE WINDOWS
- canal-ann-gt-windows.zip: programa + INICIAR-CANAL-ANN-GT.bat
  (un solo archivo que prepara todo) + tdjson.dll + GUIA-WINDOWS.txt.
- asistente.py: asistente de conexión accesible en español; pide
  api_id, api_hash, teléfono y código en su laptop, identifica el
  canal anngt_oficial, guarda su id y solo publica el mensaje de
  prueba si ella escribe SI.
- tdjson.dll: TDLib 1.8.66 para Windows x86_64, del paquete npm
  @prebuilt-tdlib/win32-x64 0.1008066.0 (proyecto eilvelia/tdl,
  construido en GitHub Actions desde el código oficial de TDLib,
  commit 022d60202e446ad1287b9fb68e687c8a0760788b). python-telegram
  no soporta Windows, por eso la dll viene de ahí.
  SHA-256 de tdjson.dll:
  9d14f2e638aaa3171c146aac14868614b773a5c0de14736607663f437ca86080
- El .bat usa el Python de su laptop si existe; si no, descarga la
  versión portable oficial de python.org (3.12.10) la primera vez.
  El programa solo usa la biblioteca estándar de Python + tdjson.dll.
- NO probado en Windows ni con NVDA ni con su cuenta real: eso se
  prueba con ella en su laptop.

PARTE 2 — PUBLICACIONES DE LA SEMANA (21 de diciembre de 2026)
Ann Gt decidió: Nala prepara las publicaciones de la semana completa,
ella las aprueba en el chat y el programa en su laptop las publica
solo en su canal a la hora acordada.
1. Archivo de semana semana-AAAA-MM-DD.json, JSON legible: fecha,
   hora America/Mazatlan, tipo mensaje o encuesta, texto o
   pregunta/opciones. Solo entra si lleva "aprobado": "si"; sin eso
   el programa no publica nada de ese archivo.
2. Ella solo descarga el archivo y lo deja junto al programa o en
   Descargas; el programa lo detecta solo cada 30 segundos, sin
   editar nada. Validación: máximo 5 hashtags, sin #ParaTi, errores
   en lenguaje simple. Reimportar el mismo archivo no duplica.
3. Cola persistente cola-publicaciones.json (pendiente/publicada).
   En modo escucha publica al tocar la hora; si la laptop estaba
   apagada, al encender publica las vencidas en orden con 20
   segundos de pausa entre cada una, anunciándolo en consola.
   Si algo falla, reintenta hasta 3 veces y marca error.
4. Registro en texto plano registro-publicaciones.txt con fecha,
   hora y texto de todo lo publicado, para revisar con NVDA.
5. Encuestas por la misma cola con sendMessage + inputMessagePoll
   de TDLib (anónimas, una respuesta). Preparadas según el esquema
   oficial y probadas en simulado; NO probadas con su cuenta real.
6. Pruebas: 19 automáticas pasan (13 anteriores + 6 de la cola:
   aprobación, no duplicar, hashtags, vencidas en orden con pausa
   y registro, futura no sale antes, error reintenta y marca).
   Comando: python3 -m unittest discover -s tests -v
7. Paquete: canal-ann-gt-windows-v0.2.0.zip. Al actualizar, se
   extrae sobre la carpeta anterior o se conservan config.local.json
   y datos-tdlib: el paquete no los trae ni los sobrescribe.
   NO probado en Windows, NVDA ni su cuenta real: se prueba con ella.

PARTES SIGUIENTES (acordadas en el diseño)
Parte 3: anti-spam del grupo, resumen accesible y cuenta regresiva.
Parte 4: cumpleaños y agradecimientos.


INICIO AUTOMÁTICO CON WINDOWS — versión 0.3.0 (21 de diciembre de 2026)
Ann Gt preguntó si se podía hacer una aplicación para que se inicie
sola con Windows. Sí: se agregó al mismo programa, sin instalador.
1. Método: un archivo .bat propio («Canal Ann Gt.bat») en la carpeta
   de Inicio del usuario (shell:startup). Sin tocar el registro, sin
   permisos de administrador y reversible borrando ese único archivo.
   El programa solo borra ese archivo si trae su marca interna.
2. Menú accesible en español para NVDA: opción 3 del menú principal
   abre el submenú de inicio automático (1 activar, 2 desactivar,
   3 consultar, 4 volver). El menú principal anuncia el estado cada
   vez que se abre el programa.
3. Al arrancar con Windows, el acceso abre INICIAR-CANAL-ANN-GT.bat
   con el argumento «automatico» y ventana minimizada (start /min).
   Si ya conectó antes (datos guardados + canal identificado), entra
   directo a modo escucha: bienvenidas + cola de publicaciones, sin
   pedir datos y sin mensaje de prueba. Si nunca conectó, anuncia en
   texto que primero hay que conectar con la opción 1 y deja el menú
   principal abierto en su ventana.
4. Para ver la ventana minimizada: Alt+Tabulador, «Programa del
   canal Ann Gt»; NVDA lee los anuncios al abrirla. Para cerrar:
   Control+C dentro de la ventana.
5. Código: club/inicio_windows.py + menú y arranque_automatico() en
   asistente.py. Pruebas: 24 automáticas pasan (19 anteriores + 5
   nuevas: activar/consultar/desactivar simulado, no borrar archivo
   ajeno, menú completo, arranque sin conexión previa anuncia y va
   al menú, arranque con sesión entra directo a escucha sin prueba).
   Comando: .venv/bin/python -m unittest discover -s tests -v
6. Paquete: canal-ann-gt-windows-v0.3.0.zip. Al actualizar se extrae
   sobre la carpeta anterior: config.local.json y datos-tdlib se
   conservan, el paquete no los trae ni los sobrescribe.
7. NO probado en Windows real, NVDA ni su cuenta real desde el VM:
   se prueba con ella en su laptop (activar, reiniciar, confirmar
   que entra solo minimizado y atiende el canal).


APLICACIÓN .EXE — versión 0.4.0 (21 de diciembre de 2026)
Ann Gt pidió el programa como archivo de aplicación .exe, no .bat.
1. Vía elegida: lanzador nativo en C (lanzador.c) compilado con
   MinGW-w64 para Windows 64 bits + Python portable oficial
   (embeddable 3.12.10 de python.org) incluido en el paquete, en la
   carpeta python-embed. Ella no instala Python ni descarga nada al
   abrirlo. Se descartó PyInstaller/Nuitka: no hay Wine en este VM
   para construirlos de forma verificable, y el lanzador nativo
   produce un PE32+ x86-64 comprobable aquí mismo.
2. Canal-Ann-Gt.exe es de consola, pensado para NVDA: título
   «Programa del canal Ann Gt», texto UTF-8 en español, mismo menú
   y mismos anuncios de siempre. Al terminar pide Intro para cerrar
   (en arranque automático no espera tecla). Junto al .exe van
   asistente.py, club\, textos.json, tdjson.dll, guía y la carpeta
   python-embed. config.local.json y datos-tdlib quedan junto al
   .exe, igual que antes: al actualizar se extrae encima y se
   conservan; el paquete no los trae ni los sobrescribe.
3. Inicio automático actualizado: el acceso en la carpeta de Inicio
   ahora abre Canal-Ann-Gt.exe minimizado con el argumento
   «automatico» (antes abría el .bat). Si lo activó con v0.3.0 debe
   reactivarlo una vez desde el menú (opción 3 y luego 1) para que
   apunte al .exe.
4. INICIAR-CANAL-ANN-GT.bat queda solo como respaldo opcional por si
   el .exe diera problema en su laptop.
5. Construcción reproducible: construir-exe.sh (descarga el Python
   portable oficial, compila el lanzador, arma el zip). El .exe no
   lleva firma de empresa: Windows SmartScreen puede mostrar
   «Windows protegió tu PC» la primera vez; la guía le dice qué
   pulsar (Más información, Ejecutar de todas formas) y que avise
   si el antivirus lo bloquea.
6. Paquete: canal-ann-gt-windows-v0.4.0.zip.
   NO probado en Windows real, NVDA ni su cuenta real desde el VM
   (no hay Wine para correr el .exe aquí): se prueba con ella en su
   laptop. Verificación hecha aquí: formato PE y arquitectura del
   .exe, pruebas automáticas y auditoría sin credenciales.


INSTALADOR Y ACTUALIZACIONES — versión 0.5.0 (21 de diciembre de 2026)
Ann Gt pidió tres cosas: instalable con acceso directo al
escritorio, buscar actualizaciones nuevas y que siempre se
actualice correctamente.
1. Instalador NSIS (instalador.nsi, makensis en el VM):
   Instalar-Canal-Ann-Gt-v0.5.0.exe. Se instala solo para su
   usuario en %LOCALAPPDATA%\CanalAnnGt, sin administrador.
   Crea acceso directo «Canal Ann Gt» en el Escritorio y en el
   menú Inicio, desinstalador y entrada en Configuración >
   Aplicaciones. Pantallas MUI2 en español, estándar para NVDA.
   Al instalar encima no toca config.local.json, datos-tdlib,
   cola-publicaciones.json, registro-publicaciones.txt ni
   semana-*.json (no vienen en el paquete). Al desinstalar
   tampoco los borra: quedan en la carpeta por si reinstala.
   Ojo: si venía de la carpeta canal-ann-gt-windows en
   Descargas, la primera instalación crea carpeta nueva; hay
   que moverle config.local.json y datos-tdlib con cuidado o
   conecta de nuevo una vez.
2. Actualizador (club/actualizador.py): opción 4 del menú
   «Buscar actualizaciones nuevas» (salir pasa a la 5) y
   revisión automática al arrancar en segundo plano, sin
   bloquear el modo escucha; solo anuncia, aplicar siempre
   pide su SI. Lee un manifiesto JSON de una URL estable
   configurable (variable CANAL_ACTUALIZACIONES_URL o archivo
   actualizaciones.json junto al programa; plantilla en
   actualizaciones-ejemplo.json). Solo HTTPS. Compara versión,
   descarga el zip, verifica SHA-256 antes de aplicar (huella
   mala = no se toca nada), respalda la versión anterior en
   respaldo-version-anterior, reemplaza conservando
   config.local.json, datos-tdlib, cola, registro, semanas y
   actualizaciones.json, renombra el .exe en uso en vez de
   sobrescribirlo, reinicia el programa y, si algo falla a
   mitad, vuelve atrás solo y lo anuncia en lenguaje simple.
3. Hospedaje del manifiesto: mecanismo completo y listo, pero
   SIN activar en línea. No se creó ninguna cuenta ni se
   publicó nada. Opción recomendada: un repositorio público en
   su GitHub conectado, con el manifiesto y los zip como
   releases; la URL estable sería la del manifiesto en ese
   repo. Falta su aprobación en el chat para crear el repo y
   publicar la primera release; entonces se deja
   actualizaciones.json con esa URL en el instalador.
   Alternativas descartadas por ahora: almacenamiento Muse
   (enlaces que expiran en 2 días, no sirve como URL estable)
   y su Google Drive (descarga directa frágil para manifiesto).
4. Pruebas: 31 automáticas pasan (24 anteriores + 7 del
   actualizador con manifiesto simulado: hay actualización y
   aplica conservando lo suyo, no hay, huella mala no aplica,
   sin confirmación no aplica, sin URL lo dice claro, versión
   del paquete que no coincide no aplica, fallo a mitad
   vuelve atrás). Comando:
   python3 -m unittest discover -s tests -v
5. Paquetes: Instalar-Canal-Ann-Gt-v0.5.0.exe y
   canal-ann-gt-windows-v0.5.0.zip (el zip es el que el
   actualizador descarga en versiones futuras).
   NO probado en Windows real, NVDA ni su cuenta real desde el
   VM: se prueba con ella en su laptop. El instalador y el
   .exe no llevan firma de empresa: SmartScreen puede avisar
   la primera vez; la guía le dice qué pulsar.

ACTUALIZACIONES EN LÍNEA — versión 0.5.1 (21 de diciembre de 2026)
Ann Gt autorizó crear el repositorio público
github.com/anngt080/canal-ann-gt para publicar el manifiesto
y los paquetes de actualización. El programa trae
actualizaciones.json apuntando al manifiesto estable en
raw.githubusercontent.com/anngt080/canal-ann-gt/main/
manifiesto-actualizacion.json. El paquete zip de cada
versión se publica como asset de la release de GitHub y el
manifiesto lleva su URL y SHA-256 reales. En el repositorio
solo va el programa, el manifiesto, la guía y este README:
nunca config.local.json, datos-tdlib, cola, registro ni la
semana aprobada de Ann Gt.

MÓDULO WHATSAPP — versión 0.6.0 (21 de diciembre de 2026)
Ann Gt decidió informada construirlo aun sabiendo que no es
oficial y que existe riesgo para su número. Su propio programa
conectado a su WhatsApp como dispositivo vinculado, con máximo
cuidado.
1. Puente Go whatsapp-go/ con whatsmeow (v0.8.9, 21 dic 2026).
   Baileys se descartó tras fallar todo el día en su laptop:
   emparejamiento rechazado, lista de canales vacía, cuelgues y
   silencios. whatsmeow trae PairPhone (código telefónico en
   texto para NVDA/Jieshuo, sin QR visual) y
   GetSubscribedNewsletters (lista real de canales; se ofrecen
   solo owner/admin). Mismo protocolo JSON que el puente Node,
   que queda solo como respaldo de desarrollo. Sesión solo en
   datos-whatsapp (sesion.db SQLite puro, sin CGO), en su laptop.
   NO probado aún en su laptop: falta emparejar su WhatsApp
   Business, ver su canal en la lista y publicar de verdad.
2. Solo su canal: el puente rechaza cualquier destino que no sea
   el canal fijado; no existe orden de enviar a personas/grupos.
3. Cola semanal separada (cola-whatsapp.json,
   registro-whatsapp.txt, semana-whatsapp-AAAA-MM-DD.json con
   aprobado si), contenido distinto al de Telegram.
4. Salvaguardas: máximo 5/día, 9:00-22:30 America/Mazatlan,
   pausa aleatoria 3-10 min entre vencidas, máximo 2 intentos
   con espera de 6 horas, sesión cerrada (401) o restricción
   (403) detiene todo sin reintentar en bucle. Aviso de riesgo
   en menú y guía.
5. Empaquetado: GitHub Actions compila el puente Go para
   Windows (whatsapp/puente-whatsapp.exe) y va dentro del exe;
   ella no instala nada. Instalador NSIS y
   actualizador conservan datos-whatsapp, whatsapp-estado.json,
   cola/registro de WhatsApp y semana-whatsapp-*.json.
6. Pruebas: 39 automáticas pasan (31 anteriores + 8 de WhatsApp
   simuladas: solo canal, aprobación, cola separada, máximo
   5/día, horario, pausa aleatoria, sesión caída se detiene,
   reintentos limitados). Sintaxis del puente verificada.
   NO probado con su WhatsApp real ni Windows/NVDA desde el VM:
   se prueba con ella (emparejar por código, elegir canal,
   primera publicación aprobada).

AUTOCONTENIDO — versión 0.7.1 (21 de diciembre de 2026)
Tras tres fallos seguidos de instalación en su laptop (0.6.0 en
blanco; 0.6.1 y 0.6.2 sin encontrar python-embed), se eliminó la
dependencia de carpeta de instalación, acceso directo y registro.
1. UN SOLO .exe: lanzador.c + extractor.c + tinfl de miniz
   (terceros/miniz, dominio público) compilados con mingw; el zip
   con todo el programa va pegado al final del .exe. Ann Gt lo
   descarga y lo abre donde sea (Descargas, Escritorio).
2. Al abrir anuncia «Abriendo tu programa» y, si la instalación
   de %LOCALAPPDATA%\CanalAnnGt no está, es de otra versión o le
   falta una pieza clave, extrae/repara ahí mismo, siempre en
   esa carpeta, anunciando progreso. Nunca sobrescribe lo suyo:
   config.local.json, datos-tdlib, datos-whatsapp,
   whatsapp-estado.json, colas, registros, semanas aprobadas,
   actualizaciones.json ni error-programa.txt (lista en
   extractor.c, verificada por CRC32 archivo por archivo).
3. Se copia a sí mismo a la carpeta de instalación; el inicio
   automático apunta a esa copia. Si la misma versión ya está
   completa, no re-extrae: abre directo.
4. Actualizaciones: el manifiesto apunta al .exe autocontenido;
   el actualizador lo descarga, verifica SHA-256, lo deja como
   Canal-Ann-Gt.exe (renombrando el anterior a .viejo) y al
   abrirse se auto-instala la versión nueva. Los zip anteriores
   se siguen aceptando por compatibilidad.
5. Construcción: construir-autocontenido.sh (payload, pegado,
   auditoría sin datos de Ann Gt y prueba de extracción real en
   Linux con el mismo extractor.c: extracción completa,
   preservación de datos y reparación de piezas borradas).
   El instalador NSIS (instalador.nsi, construir-instalador.sh)
   queda como historia, ya no se usa.
6. NO probado en su Windows/NVDA desde el VM: se prueba con ella
   abriendo el .exe descargado.
