// Puente WhatsApp del programa del canal Ann Gt (v0.6.0).
//
// Usa Baileys (@whiskeysockets/baileys), biblioteca NO oficial de
// WhatsApp Web, como dispositivo vinculado. Ann Gt decidió usarlo
// informada del riesgo para su número. Salvaguardas por diseño:
// - Solo sabe publicar texto en UN canal fijado (@newsletter).
//   No existe orden para enviar mensajes a personas ni grupos, y
//   publicar a cualquier otro destino se rechaza aquí mismo.
// - Emparejamiento con código de 8 caracteres en texto
//   (requestPairingCode), sin QR visual: accesible con NVDA/Jieshuo.
// - Si WhatsApp cierra la sesión (401) o marca restricción (403),
//   avisa y se detiene. No reintenta en bucle.
// - La sesión vive solo en ../datos-whatsapp, en su laptop.
//
// Protocolo con el programa Python: líneas JSON por stdin/stdout.
import readline from 'node:readline'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import makeWASocket, {
  DisconnectReason,
  fetchLatestBaileysVersion,
  useMultiFileAuthState
} from '@whiskeysockets/baileys'
import pino from 'pino'

const RAIZ = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..')
const CARPETA_SESION = process.env.CANAL_DATOS_WHATSAPP
  || path.join(RAIZ, 'datos-whatsapp')

let sock = null
let canalPermitido = null
let telefonoPendiente = null
let codigoPedido = false
let reconexiones = 0
let detenido = false
let sesionRegistrada = false
const chatsConocidos = new Map() // jid -> nombre

function emitir(datos) {
  process.stdout.write(JSON.stringify(datos) + '\n')
}

function responder(id, datos) {
  emitir({ respuesta_a: id, ok: true, ...datos })
}

function responderError(id, error, sesionCerrada = false) {
  // Nunca se le anuncia el error técnico (por ejemplo el de
  // GraphQL al leer un enlace de canal): se traduce a español
  // simple antes de salir del puente.
  let mensaje = String(error?.message || error || 'Error desconocido')
  if (/graphql|bad request|server error/i.test(mensaje)) {
    mensaje = 'WhatsApp no pudo leer eso ahorita.'
  }
  emitir({
    respuesta_a: id,
    ok: false,
    error: mensaje,
    sesion_cerrada: sesionCerrada
  })
}

function esCanal(jid) {
  return /^\d+@newsletter$/.test(String(jid || ''))
}

function normalizarTelefonoEmparejamiento(telefono) {
  // México: +52 + 10 dígitos se empareja como 521 + 10 dígitos.
  // Sin ese 1, WhatsApp Business rechaza el código. Si ya trae
  // 521 no se duplica; otros países quedan intactos.
  const digitos = String(telefono || '').replace(/\D/g, '')
  if (digitos.length === 12 && digitos.startsWith('52')) {
    return '521' + digitos.slice(2)
  }
  return digitos
}

function recordarChats(chats) {
  for (const chat of chats || []) {
    const jid = chat?.id || chat?.jid
    if (esCanal(jid)) {
      chatsConocidos.set(jid, chat.name || chat.subject || '')
    }
  }
}

function nombreDeMeta(meta, jid) {
  const bruto = meta?.name || meta?.thread_metadata?.name
  const nombre = typeof bruto === 'string' ? bruto : bruto?.text
  return nombre || chatsConocidos.get(jid) || 'Canal sin nombre'
}

function canalDeMeta(meta) {
  if (!meta?.id) return null
  const jid = String(meta.id).includes('@')
    ? String(meta.id) : String(meta.id) + '@newsletter'
  if (!esCanal(jid)) return null
  const rol = meta.viewer_metadata?.role || null
  return {
    jid,
    nombre: nombreDeMeta(meta, jid),
    rol,
    es_admin: rol === 'OWNER' || rol === 'ADMIN',
    suscriptores: meta.subscribers
      ?? meta.thread_metadata?.subscribers_count ?? null
  }
}

// Ninguna consulta a WhatsApp puede colgarse: cada una tiene
// límite de tiempo y la lista completa también, para que el
// programa nunca se quede buscando en silencio.
function conLimite(promesa, ms) {
  return Promise.race([
    promesa,
    new Promise((_, rechazar) => setTimeout(
      () => rechazar(new Error('Todavía no pude leer tus canales.')), ms))
  ])
}

async function datosCanal(jid) {
  const meta = await conLimite(
    sock.newsletterMetadata('jid', jid), 5000)
  if (!meta) return null
  return canalDeMeta({ ...meta, id: meta.id || jid })
}

// Baileys 7.2.4 no trae newsletterSubscribed: se pide la lista de
// canales suscritos directo a WhatsApp con la consulta WMex que
// usa WhatsApp Web (query_id 6388546374527196, sin variables,
// respuesta en xwa2_newsletter_subscribed). La lista de chats
// sincronizados queda solo como respaldo, porque puede venir
// vacía aunque su canal exista y ella sea administradora.
async function canalesSuscritos() {
  const resultado = await conLimite(sock.query({
    tag: 'iq',
    attrs: {
      id: sock.generateMessageTag(),
      type: 'get',
      to: 's.whatsapp.net',
      xmlns: 'w:mex'
    },
    content: [{
      tag: 'query',
      attrs: { query_id: '6388546374527196' },
      content: Buffer.from(
        JSON.stringify({ variables: {} }), 'utf-8')
    }]
  }), 10000)
  const hijo = Array.isArray(resultado?.content)
    ? resultado.content.find((nodo) => nodo.tag === 'result')
    : null
  if (!hijo?.content) {
    throw new Error('Todavía no pude leer tus canales.')
  }
  const datos = JSON.parse(
    Buffer.from(hijo.content).toString('utf-8'))
  if (datos.errors?.length) {
    // El error técnico nunca sale del puente.
    throw new Error('Todavía no pude leer tus canales.')
  }
  const lista = datos.data?.xwa2_newsletter_subscribed
  if (!Array.isArray(lista)) {
    throw new Error('Todavía no pude leer tus canales.')
  }
  const canales = []
  const limiteLista = Date.now() + 8000
  for (const meta of lista) {
    if (Date.now() > limiteLista) break
    let canal = canalDeMeta(meta)
    if (!canal) continue
    if (!canal.rol) {
      // Sin rol en la lista, se verifica el canal por su id.
      try { canal = await datosCanal(canal.jid) || canal } catch { /* sigue */ }
    }
    if (canal.es_admin) canales.push(canal)
  }
  return canales
}

async function canalesDeChatsSincronizados(esperarMs) {
  // Espera acotada: jamás sincronización infinita. En total,
  // con la lectura de cada canal, no pasa de unos 8 segundos.
  const limiteTotal = Date.now() + 8000
  const limite = Math.min(Date.now() + esperarMs, limiteTotal)
  while (chatsConocidos.size === 0 && Date.now() < limite) {
    await new Promise((resolve) => setTimeout(resolve, 500))
  }
  if (chatsConocidos.size > 0) {
    await new Promise((resolve) => setTimeout(resolve, 1000))
  }
  const canales = []
  for (const jid of chatsConocidos.keys()) {
    if (Date.now() > limiteTotal) break
    try {
      const canal = await datosCanal(jid)
      if (canal && canal.es_admin) canales.push(canal)
    } catch { /* canal ilegible: se omite, sin insistir */ }
  }
  return canales
}

async function conectar() {
  if (sock) return
  detenido = false
  const { state, saveCreds } = await useMultiFileAuthState(CARPETA_SESION)
  let version
  try {
    ;({ version } = await fetchLatestBaileysVersion())
  } catch {
    version = undefined // sin red para consultar: Baileys usa la suya
  }
  sock = makeWASocket({
    version,
    auth: state,
    logger: pino({ level: 'silent' }),
    browser: ['Canal Ann Gt', 'Chrome', '1.0'],
    syncFullHistory: false,
    markOnlineOnConnect: false
  })
  sesionRegistrada = Boolean(state.creds.registered || state.creds.me?.id)
  sock.ev.on('creds.update', async () => {
    sesionRegistrada = Boolean(
      sock.authState.creds.registered || sock.authState.creds.me?.id)
    try { await saveCreds() } catch { /* Baileys reintenta al cambiar */ }
  })
  sock.ev.on('messaging-history.set', ({ chats }) => recordarChats(chats))
  sock.ev.on('chats.upsert', recordarChats)
  sock.ev.on('chats.update', recordarChats)
  sock.ev.on('connection.update', async (actualizacion) => {
    const { connection, lastDisconnect, qr } = actualizacion
    if (qr && telefonoPendiente && !sock.authState.creds.registered
        && !codigoPedido) {
      codigoPedido = true
      try {
        const codigo = await sock.requestPairingCode(telefonoPendiente)
        emitir({ evento: 'codigo_emparejamiento', codigo })
      } catch (error) {
        codigoPedido = false
        emitir({
          evento: 'error_emparejamiento',
          motivo: 'WhatsApp no aceptó pedir el código de '
            + 'emparejamiento para ese número.'
        })
      }
    }
    if (connection === 'open') {
      reconexiones = 0
      telefonoPendiente = null
      sesionRegistrada = true
      emitir({ evento: 'conectado' })
    }
    if (connection === 'close') {
      const codigo = lastDisconnect?.error?.output?.statusCode
      sock = null
      if (detenido) return
      if (codigo === DisconnectReason.loggedOut) {
        emitir({
          evento: 'sesion_cerrada',
          motivo: 'WhatsApp cerró la sesión de este programa. '
            + 'No insisto. Si quieres, vuelve a conectar desde '
            + 'el menú cuando tú decidas.'
        })
        return
      }
      if (codigo === DisconnectReason.forbidden) {
        emitir({
          evento: 'restriccion',
          motivo: 'WhatsApp marcó una restricción para esta '
            + 'conexión. Me detengo por cuidado de tu número '
            + 'y no reintento.'
        })
        return
      }
      if (!sesionRegistrada && telefonoPendiente
          && codigo !== DisconnectReason.restartRequired) {
        // El código venció o WhatsApp no lo aceptó. No se insiste
        // en bucle: Python limpia el intento y ella reintenta
        // guiada desde el menú, con un código nuevo.
        telefonoPendiente = null
        codigoPedido = false
        emitir({
          evento: 'error_emparejamiento',
          motivo: 'WhatsApp no aceptó el código de '
            + 'emparejamiento, o el código ya venció.'
        })
        return
      }
      if (codigo === DisconnectReason.restartRequired
          || reconexiones < 3) {
        // 515 tras emparejar es normal: se reconecta una vez.
        reconexiones += 1
        const espera = codigo === DisconnectReason.restartRequired
          ? 1000 : 30000 * reconexiones
        setTimeout(() => { conectar().catch(() => {}) }, espera)
        return
      }
      emitir({
        evento: 'sesion_cerrada',
        motivo: 'La conexión con WhatsApp se cayó varias veces. '
          + 'Me detengo sin insistir; revisa tu internet y abre '
          + 'el programa otra vez cuando quieras.'
      })
    }
  })
}

const ordenes = {
  async conectar(datos) {
    telefonoPendiente = normalizarTelefonoEmparejamiento(datos.telefono)
    codigoPedido = false
    await conectar()
    return {}
  },

  async listar_canales() {
    if (!sock) throw new Error('WhatsApp no está conectado.')
    // Camino principal: pedir a WhatsApp los canales suscritos.
    // Respaldo: los chats sincronizados, esperando unos segundos.
    // Si ninguno da canales, se avisa que todavía no se pudieron
    // leer; jamás se afirma que ella no tiene canales.
    const porJid = new Map()
    try {
      for (const canal of await canalesSuscritos()) {
        porJid.set(canal.jid, canal)
      }
    } catch { /* se prueba el respaldo de chats sincronizados */ }
    if (porJid.size === 0) {
      for (const canal of await canalesDeChatsSincronizados(5000)) {
        porJid.set(canal.jid, canal)
      }
    }
    if (porJid.size === 0) {
      throw new Error('Todavía no pude leer tus canales.')
    }
    return { canales: [...porJid.values()] }
  },

  async canal_por_enlace(datos) {
    if (!sock) throw new Error('WhatsApp no está conectado.')
    const enlace = String(datos.enlace || '').trim()
    const coincidencia = enlace.match(
      /whatsapp\.com\/channel\/([A-Za-z0-9]+)/)
    const clave = coincidencia ? coincidencia[1] : enlace
    let meta
    try {
      meta = await conLimite(
        sock.newsletterMetadata('invite', clave), 10000)
    } catch {
      // Con enlaces largos esta lectura falla en Baileys; el
      // error técnico no sale del puente.
      throw new Error('WhatsApp no pudo leer ese enlace ahorita.')
    }
    if (!meta) return { canal: null }
    const rol = meta.viewer_metadata?.role || null
    return {
      canal: {
        jid: meta.id,
        nombre: nombreDeMeta(meta, meta.id),
        rol,
        es_admin: rol === 'OWNER' || rol === 'ADMIN',
        suscriptores: meta.subscribers ?? null
      }
    }
  },

  async fijar_canal(datos) {
    if (!esCanal(datos.canal)) {
      throw new Error('Eso no es un canal de WhatsApp.')
    }
    canalPermitido = datos.canal
    return {}
  },

  async publicar(datos) {
    if (!sock) throw new Error('WhatsApp no está conectado.')
    if (!esCanal(datos.canal) || datos.canal !== canalPermitido) {
      throw new Error(
        'Destino no permitido: este programa solo publica en tu '
        + 'canal elegido, nunca a personas ni grupos.')
    }
    const texto = String(datos.texto || '').trim()
    if (!texto) throw new Error('La publicación está vacía.')
    await sock.sendMessage(canalPermitido, { text: texto })
    return {}
  },

  async desconectar() {
    detenido = true
    if (sock) {
      try { await sock.logout() } catch { /* ya estaba fuera */ }
      sock = null
    }
    return {}
  },

  async salir() {
    detenido = true
    if (sock) {
      try { sock.end(undefined) } catch { /* cierre tranquilo */ }
      sock = null
    }
    setTimeout(() => process.exit(0), 200)
    return {}
  }
}

const lector = readline.createInterface({ input: process.stdin })
lector.on('line', async (linea) => {
  let datos
  try {
    datos = JSON.parse(linea)
  } catch {
    return
  }
  const orden = ordenes[datos.orden]
  if (!orden) {
    if (datos.id) responderError(datos.id, 'Orden no conocida.')
    return
  }
  try {
    const resultado = await orden(datos)
    if (datos.id) responder(datos.id, resultado || {})
  } catch (error) {
    if (datos.id) responderError(datos.id, error)
  }
})
