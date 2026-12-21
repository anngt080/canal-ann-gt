// Puente WhatsApp del programa del canal Ann Gt (whatsmeow, Go).
//
// Reemplaza al puente Node/Baileys, que falló todo el día con
// emparejamiento, lista de canales vacía, cuelgues y silencios.
// whatsmeow trae de fábrica lo que Baileys no: PairPhone (código
// telefónico en texto, accesible con NVDA/Jieshuo) y
// GetSubscribedNewsletters (lista real de canales suscritos).
//
// Salvaguardas por diseño, iguales que antes:
// - Solo sabe publicar texto en UN canal fijado (@newsletter).
//   No existe orden para enviar mensajes a personas ni grupos, y
//   publicar a cualquier otro destino se rechaza aquí mismo.
// - Si WhatsApp cierra la sesión o marca restricción, avisa y se
//   detiene. No reintenta en bucle.
// - La sesión vive solo en la carpeta de datos de su laptop
//   (CANAL_DATOS_WHATSAPP), en sesion.db (SQLite puro, sin CGO).
// - Ninguna consulta se cuelga: cada orden tiene límite de
//   tiempo y los errores salen en español simple, sin texto
//   técnico para NVDA.
//
// Protocolo con el programa Python: líneas JSON por stdin/stdout,
// el mismo que usaba puente.mjs. Órdenes: conectar,
// listar_canales, canal_por_enlace, fijar_canal, publicar,
// desconectar, salir. Eventos: codigo_emparejamiento, conectado,
// sesion_cerrada, restriccion, error_emparejamiento.
package main

import (
	"bufio"
	"context"
	"database/sql"
	"encoding/json"
	"errors"
	"fmt"
	"os"
	"path/filepath"
	"regexp"
	"strings"
	"sync"
	"time"

	"go.mau.fi/whatsmeow"
	waE2E "go.mau.fi/whatsmeow/proto/waE2E"
	"go.mau.fi/whatsmeow/store/sqlstore"
	"go.mau.fi/whatsmeow/types"
	"go.mau.fi/whatsmeow/types/events"
	waLog "go.mau.fi/whatsmeow/util/log"

	_ "modernc.org/sqlite"
)

var (
	salidaMu       sync.Mutex
	cliente        *whatsmeow.Client
	canalPermitido string
	carpetaSesion  string
	conectadoUnaVez bool
)

func emitir(datos map[string]any) {
	salidaMu.Lock()
	defer salidaMu.Unlock()
	crudo, err := json.Marshal(datos)
	if err != nil {
		return
	}
	fmt.Println(string(crudo))
}

func responder(id any, datos map[string]any) {
	if id == nil {
		return
	}
	datos["respuesta_a"] = id
	datos["ok"] = true
	emitir(datos)
}

func responderError(id any, mensaje string, sesionCerrada bool) {
	if id == nil {
		return
	}
	emitir(map[string]any{
		"respuesta_a":    id,
		"ok":             false,
		"error":          mensaje,
		"sesion_cerrada": sesionCerrada,
	})
}

var patronCanal = regexp.MustCompile(`^\d+@newsletter$`)

func esCanal(jid string) bool { return patronCanal.MatchString(jid) }

// México: +52 + 10 dígitos se empareja como 521 + 10 dígitos.
func normalizarTelefono(telefono string) string {
	digitos := regexp.MustCompile(`\D`).ReplaceAllString(telefono, "")
	if len(digitos) == 12 && strings.HasPrefix(digitos, "52") {
		return "521" + digitos[2:]
	}
	return digitos
}

func rutaMarca() string {
	return filepath.Join(carpetaSesion, "sesion-registrada.json")
}

// La marca le dice a Python que el emparejamiento terminó alguna
// vez, para no limpiar jamás una sesión que sí conectó. No trae
// ningún secreto: solo que existe sesión.
func marcarRegistrada() {
	_ = os.MkdirAll(carpetaSesion, 0o700)
	_ = os.WriteFile(rutaMarca(), []byte(`{"registrada": true}`+"\n"), 0o600)
}

func desmarcarRegistrada() { _ = os.Remove(rutaMarca()) }

func manejadorEventos(evt any) {
	switch evt.(type) {
	case *events.Connected:
		marcarRegistrada()
		if !conectadoUnaVez {
			conectadoUnaVez = true
			emitir(map[string]any{"evento": "conectado"})
		}
	case *events.PairSuccess:
		marcarRegistrada()
	case *events.LoggedOut:
		desmarcarRegistrada()
		conectadoUnaVez = false
		emitir(map[string]any{
			"evento": "sesion_cerrada",
			"motivo": "WhatsApp cerró la sesión de este programa. " +
				"No insisto. Si quieres, vuelve a conectar desde " +
				"el menú cuando tú decidas.",
		})
	case *events.TemporaryBan:
		conectadoUnaVez = false
		emitir(map[string]any{
			"evento": "restriccion",
			"motivo": "WhatsApp marcó una restricción para esta " +
				"conexión. Me detengo por cuidado de tu número " +
				"y no reintento.",
		})
	case *events.PairError:
		emitir(map[string]any{
			"evento": "error_emparejamiento",
			"motivo": "WhatsApp no aceptó el código de " +
				"emparejamiento, o el código ya venció.",
		})
	case *events.ConnectFailure:
		emitir(map[string]any{
			"evento": "error_emparejamiento",
			"motivo": "WhatsApp no aceptó la conexión ahorita.",
		})
	}
}

func crearCliente(ctx context.Context) error {
	if cliente != nil {
		return nil
	}
	if err := os.MkdirAll(carpetaSesion, 0o700); err != nil {
		return err
	}
	rutaDB := filepath.Join(carpetaSesion, "sesion.db")
	// SQLite puro (modernc, sin CGO) para compilar en Windows sin
	// herramientas extra. El dialecto que entiende whatsmeow es
	// "sqlite3"; el driver registrado por modernc es "sqlite".
	db, err := sql.Open("sqlite",
		"file:"+rutaDB+"?_pragma=foreign_keys(1)&_pragma=busy_timeout(5000)")
	if err != nil {
		return err
	}
	db.SetMaxOpenConns(1)
	contenedor := sqlstore.NewWithDB(db, "sqlite3",
		waLog.Stdout("BaseWhatsApp", "ERROR", true))
	if err := contenedor.Upgrade(ctx); err != nil {
		return err
	}
	dispositivo, err := contenedor.GetFirstDevice(ctx)
	if err != nil {
		return err
	}
	cliente = whatsmeow.NewClient(dispositivo,
		waLog.Stdout("WhatsApp", "ERROR", true))
	cliente.AddEventHandler(manejadorEventos)
	return nil
}

func ordenConectar(datos map[string]any) error {
	ctx, cancelar := context.WithTimeout(
		context.Background(), 60*time.Second)
	defer cancelar()
	if err := crearCliente(ctx); err != nil {
		return errors.New("No pude abrir tu sesión de WhatsApp " +
			"en esta laptop.")
	}
	if cliente.IsConnected() && cliente.IsLoggedIn() {
		marcarRegistrada()
		if !conectadoUnaVez {
			conectadoUnaVez = true
			emitir(map[string]any{"evento": "conectado"})
		}
		return nil
	}
	registrada := cliente.Store.ID != nil
	var canalQR <-chan whatsmeow.QRChannelItem
	if !registrada {
		var err error
		canalQR, err = cliente.GetQRChannel(ctx)
		if err != nil {
			return errors.New("WhatsApp no aceptó empezar el " +
				"emparejamiento.")
		}
	}
	if err := cliente.Connect(); err != nil {
		return errors.New("WhatsApp no aceptó la conexión ahorita. " +
			"Revisa tu internet e inténtalo otra vez.")
	}
	if registrada {
		// El evento Connected avisa a Python; si ya estaba
		// conectado, se avisa aquí mismo.
		if cliente.IsLoggedIn() {
			marcarRegistrada()
			if !conectadoUnaVez {
				conectadoUnaVez = true
				emitir(map[string]any{"evento": "conectado"})
			}
		}
		return nil
	}
	// PairPhone exige la conexión ya establecida: se espera el
	// primer evento QR (que se ignora, no hay QR visual) con
	// límite de tiempo, jamás en silencio infinito.
	esperaQR := time.NewTimer(30 * time.Second)
	defer esperaQR.Stop()
esperando:
	for {
		select {
		case item, abierto := <-canalQR:
			if !abierto {
				return errors.New("WhatsApp cerró el " +
					"emparejamiento antes de dar el código.")
			}
			if item.Event == "code" {
				break esperando
			}
			if item.Event == "error" {
				return errors.New("WhatsApp no aceptó pedir " +
					"el código de emparejamiento.")
			}
		case <-esperaQR.C:
			return errors.New("WhatsApp tardó demasiado en " +
				"responder para el código.")
		}
	}
	telefono := normalizarTelefono(fmt.Sprint(datos["telefono"]))
	if len(telefono) < 10 {
		return errors.New("Falta el número de WhatsApp para " +
			"pedir el código.")
	}
	codigo, err := cliente.PairPhone(ctx, telefono, true,
		whatsmeow.PairClientChrome, "Canal Ann Gt")
	if err != nil {
		return errors.New("WhatsApp no aceptó pedir el código de " +
			"emparejamiento para ese número.")
	}
	emitir(map[string]any{
		"evento": "codigo_emparejamiento",
		"codigo": codigo,
	})
	return nil
}

func canalDeMeta(meta *types.NewsletterMetadata) map[string]any {
	if meta == nil {
		return nil
	}
	jid := meta.ID.String()
	if !esCanal(jid) {
		return nil
	}
	rol := ""
	if meta.ViewerMeta != nil {
		rol = string(meta.ViewerMeta.Role)
	}
	nombre := strings.TrimSpace(meta.ThreadMeta.Name.Text)
	if nombre == "" {
		nombre = "Canal sin nombre"
	}
	return map[string]any{
		"jid":          jid,
		"nombre":       nombre,
		"rol":          rol,
		"es_admin":     rol == "owner" || rol == "admin",
		"suscriptores": meta.ThreadMeta.SubscriberCount,
	}
}

func ordenListarCanales() (map[string]any, error) {
	if cliente == nil || !cliente.IsLoggedIn() {
		return nil, errors.New("WhatsApp no está conectado.")
	}
	ctx, cancelar := context.WithTimeout(
		context.Background(), 15*time.Second)
	defer cancelar()
	metas, err := cliente.GetSubscribedNewsletters(ctx)
	if err != nil {
		return nil, errors.New("Todavía no pude leer tus canales.")
	}
	canales := []map[string]any{}
	for _, meta := range metas {
		canal := canalDeMeta(meta)
		if canal == nil {
			continue
		}
		if canal["rol"] == "" {
			// Sin rol en la lista, se verifica el canal por su id.
			ctxInfo, cancelarInfo := context.WithTimeout(
				context.Background(), 5*time.Second)
			info, errInfo := cliente.GetNewsletterInfo(
				ctxInfo, meta.ID)
			cancelarInfo()
			if errInfo == nil {
				if verificado := canalDeMeta(info); verificado != nil {
					canal = verificado
				}
			}
		}
		if canal["es_admin"] == true {
			canales = append(canales, canal)
		}
	}
	if len(canales) == 0 {
		// Jamás afirmar que ella no tiene canales: su canal
		// existe y es administradora.
		return nil, errors.New("Todavía no pude leer tus canales.")
	}
	return map[string]any{"canales": canales}, nil
}

func ordenCanalPorEnlace(datos map[string]any) (map[string]any, error) {
	if cliente == nil || !cliente.IsLoggedIn() {
		return nil, errors.New("WhatsApp no está conectado.")
	}
	enlace := strings.TrimSpace(fmt.Sprint(datos["enlace"]))
	clave := enlace
	if coincidencia := regexp.MustCompile(
		`whatsapp\.com/channel/([A-Za-z0-9]+)`).
		FindStringSubmatch(enlace); coincidencia != nil {
		clave = coincidencia[1]
	}
	ctx, cancelar := context.WithTimeout(
		context.Background(), 15*time.Second)
	defer cancelar()
	meta, err := cliente.GetNewsletterInfoWithInvite(ctx, clave)
	if err != nil || meta == nil {
		return nil, errors.New(
			"WhatsApp no pudo leer ese enlace ahorita.")
	}
	return map[string]any{"canal": canalDeMeta(meta)}, nil
}

func ordenPublicar(datos map[string]any) error {
	if cliente == nil || !cliente.IsLoggedIn() {
		return errors.New("WhatsApp no está conectado.")
	}
	canal := fmt.Sprint(datos["canal"])
	if !esCanal(canal) || canal != canalPermitido {
		return errors.New("Destino no permitido: este programa " +
			"solo publica en tu canal elegido, nunca a personas " +
			"ni grupos.")
	}
	texto := strings.TrimSpace(fmt.Sprint(datos["texto"]))
	if texto == "" {
		return errors.New("La publicación está vacía.")
	}
	jid, err := types.ParseJID(canalPermitido)
	if err != nil {
		return errors.New("Eso no es un canal de WhatsApp.")
	}
	ctx, cancelar := context.WithTimeout(
		context.Background(), 60*time.Second)
	defer cancelar()
	_, err = cliente.SendMessage(ctx, jid,
		&waE2E.Message{Conversation: &texto})
	if err != nil {
		return errors.New("WhatsApp no aceptó publicar ahorita.")
	}
	return nil
}

func main() {
	carpetaSesion = os.Getenv("CANAL_DATOS_WHATSAPP")
	if carpetaSesion == "" {
		carpetaSesion = "datos-whatsapp"
	}
	lector := bufio.NewScanner(os.Stdin)
	lector.Buffer(make([]byte, 0, 64*1024), 1024*1024)
	for lector.Scan() {
		var datos map[string]any
		if err := json.Unmarshal(lector.Bytes(), &datos); err != nil {
			continue
		}
		id := datos["id"]
		switch fmt.Sprint(datos["orden"]) {
		case "conectar":
			if err := ordenConectar(datos); err != nil {
				responderError(id, err.Error(), false)
			} else {
				responder(id, map[string]any{})
			}
		case "listar_canales":
			resultado, err := ordenListarCanales()
			if err != nil {
				responderError(id, err.Error(), false)
			} else {
				responder(id, resultado)
			}
		case "canal_por_enlace":
			resultado, err := ordenCanalPorEnlace(datos)
			if err != nil {
				responderError(id, err.Error(), false)
			} else {
				responder(id, resultado)
			}
		case "fijar_canal":
			canal := fmt.Sprint(datos["canal"])
			if !esCanal(canal) {
				responderError(id,
					"Eso no es un canal de WhatsApp.", false)
			} else {
				canalPermitido = canal
				responder(id, map[string]any{})
			}
		case "publicar":
			if err := ordenPublicar(datos); err != nil {
				responderError(id, err.Error(), false)
			} else {
				responder(id, map[string]any{})
			}
		case "desconectar":
			if cliente != nil {
				ctx, cancelar := context.WithTimeout(
					context.Background(), 20*time.Second)
				_ = cliente.Logout(ctx)
				cancelar()
				cliente.Disconnect()
				cliente = nil
			}
			desmarcarRegistrada()
			conectadoUnaVez = false
			responder(id, map[string]any{})
		case "salir":
			if cliente != nil {
				cliente.Disconnect()
			}
			responder(id, map[string]any{})
			return
		default:
			responderError(id, "Orden no conocida.", false)
		}
	}
}
