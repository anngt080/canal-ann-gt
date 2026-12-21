/* Canal-Ann-Gt.exe - programa autocontenido del canal Ann Gt.
 *
 * v0.7.1, diagnóstico tras el cuarto fallo: en la laptop de Ann Gt
 * se anunció el mensaje viejo de «no encontré python-embed», que
 * ni siquiera existe dentro del .exe v0.7.0. Sin su laptop no se
 * puede saber si se abrió una copia anterior o si la extracción
 * falló en silencio, así que esta versión:
 * 1. Anuncia su versión y su propia ruta al abrir: si se escucha
 *    otra cosa, es una copia vieja.
 * 2. Prueba destinos escribibles de verdad (archivo de prueba)
 *    antes de extraer: %LOCALAPPDATA%\CanalAnnGt, junto al .exe,
 *    %USERPROFILE%\CanalAnnGt y %TEMP%\CanalAnnGt. Anuncia el
 *    destino elegido y cada destino que falle, con su código.
 * 3. Extrae, verifica pieza por pieza, reintenta lo faltante y,
 *    si python.exe desaparece tras extraer, lo anuncia como
 *    posible antivirus. Nunca termina en un mensaje genérico:
 *    cada fallo dice paso, carpeta, archivo y código de Windows.
 * Sus datos (config, sesiones, colas, registros, semanas) nunca
 * se sobrescriben al extraer.
 */
#include <windows.h>
#include <conio.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <wchar.h>

#include "extractor.h"

#define VERSION_PROGRAMA L"0.8.7"
#define VERSION_PROGRAMA_TEXTO "0.8.7"
#define LARGO_RUTA 1024

static void decir(const wchar_t *texto) {
    HANDLE salida = GetStdHandle(STD_OUTPUT_HANDLE);
    DWORD escritos = 0;
    if (salida != INVALID_HANDLE_VALUE &&
        WriteConsoleW(salida, texto, (DWORD)wcslen(texto),
                      &escritos, NULL)) {
        return;
    }
    int bytes = WideCharToMultiByte(CP_UTF8, 0, texto, -1,
                                    NULL, 0, NULL, NULL);
    if (bytes <= 1) return;
    char *utf8 = malloc((size_t)bytes);
    if (!utf8) return;
    WideCharToMultiByte(CP_UTF8, 0, texto, -1, utf8, bytes,
                        NULL, NULL);
    fwrite(utf8, 1, (size_t)bytes - 1, stdout);
    fflush(stdout);
    free(utf8);
}

static void decir_linea_utf8(const char *texto) {
    int n = MultiByteToWideChar(CP_UTF8, 0, texto, -1, NULL, 0);
    if (n <= 0) return;
    wchar_t *ancho = malloc((size_t)n * sizeof(wchar_t));
    if (!ancho) return;
    MultiByteToWideChar(CP_UTF8, 0, texto, -1, ancho, n);
    decir(ancho);
    decir(L"\n");
    free(ancho);
}

static void pausa_final(void) {
    decir(L"\nPulsa Intro para cerrar esta ventana.\n");
    for (;;) {
        int tecla = _getwch();
        if (tecla == L'\r' || tecla == L'\n' || tecla == EOF) {
            return;
        }
        if (tecla == 0 || tecla == 0xE0) {
            (void)_getwch(); /* flecha: no cierra */
            continue;
        }
        if (tecla == 0x1B) {
            int siguiente = _getwch();
            if (siguiente == L'[' || siguiente == L'O') {
                int c;
                do {
                    c = _getwch();
                } while (c != EOF && !(c >= 0x40 && c <= 0x7E));
            }
            continue;
        }
    }
}

static const wchar_t *significado(DWORD codigo) {
    switch (codigo) {
    case ERROR_FILE_NOT_FOUND: return L"archivo no encontrado";
    case ERROR_PATH_NOT_FOUND: return L"carpeta no encontrada";
    case ERROR_ACCESS_DENIED:
        return L"acceso denegado, puede ser el antivirus o permisos";
    case ERROR_SHARING_VIOLATION:
        return L"el archivo está en uso por otro programa";
    case ERROR_DISK_FULL: return L"disco lleno";
    case ERROR_FILENAME_EXCED_RANGE:
        return L"la ruta es demasiado larga";
    case ERROR_BAD_EXE_FORMAT:
        return L"el archivo no es un programa válido para esta laptop";
    case ERROR_MOD_NOT_FOUND:
        return L"falta una pieza interna de Windows o del programa";
    case ERROR_VIRUS_INFECTED:
    case ERROR_VIRUS_DELETED:
        return L"el antivirus bloqueó o borró el archivo";
    default: return L"error de Windows";
    }
}

static void anunciar_fallo(const wchar_t *paso,
                           const wchar_t *ruta, DWORD codigo) {
    wchar_t mensaje[LARGO_RUTA + 256];
    swprintf(mensaje, LARGO_RUTA + 256,
             L"Falló el paso de %s. Ruta: %s. "
             L"Código de error de Windows: %lu, %s.\n",
             paso, ruta, codigo, significado(codigo));
    decir(mensaje);
}

static char *a_utf8(const wchar_t *ancho) {
    int n = WideCharToMultiByte(CP_UTF8, 0, ancho, -1,
                                NULL, 0, NULL, NULL);
    if (n <= 0) return NULL;
    char *utf8 = malloc((size_t)n);
    if (!utf8) return NULL;
    WideCharToMultiByte(CP_UTF8, 0, ancho, -1, utf8, n, NULL, NULL);
    for (int i = 0; utf8[i]; i++) {
        if (utf8[i] == '\\') utf8[i] = '/';
    }
    return utf8;
}

/* Ruta con prefijo \\?\ si es absoluta: evita el límite de 260
 * caracteres de MAX_PATH en rutas profundas. */
static void ruta_larga(const wchar_t *ruta, wchar_t *salida,
                       size_t capacidad) {
    if (ruta[0] && ruta[1] == L':' && ruta[2] == L'\\' &&
        wcsncmp(ruta, L"\\\\?\\", 4) != 0) {
        swprintf(salida, capacidad, L"\\\\?\\%s", ruta);
    } else {
        swprintf(salida, capacidad, L"%s", ruta);
    }
}

static int crear_carpeta_recursiva(const wchar_t *carpeta,
                                   DWORD *codigo) {
    wchar_t copia[LARGO_RUTA];
    ruta_larga(carpeta, copia, LARGO_RUTA);
    wchar_t *inicio = copia;
    if (wcsncmp(inicio, L"\\\\?\\", 4) == 0) inicio += 4;
    if (inicio[0] && inicio[1] == L':') inicio += 2;
    for (wchar_t *p = inicio + 1; ; p++) {
        if (*p == L'\\' || *p == L'\0') {
            wchar_t guardado = *p;
            *p = L'\0';
            if (!CreateDirectoryW(copia, NULL)) {
                DWORD c = GetLastError();
                if (c != ERROR_ALREADY_EXISTS) {
                    if (codigo) *codigo = c;
                    return 0;
                }
                /* Ya existe: confirmar que es carpeta, no archivo. */
                DWORD atributos = GetFileAttributesW(copia);
                if (atributos == INVALID_FILE_ATTRIBUTES ||
                    !(atributos & FILE_ATTRIBUTE_DIRECTORY)) {
                    if (codigo) *codigo = ERROR_PATH_NOT_FOUND;
                    return 0;
                }
            }
            *p = guardado;
            if (guardado == L'\0') break;
        }
    }
    return 1;
}

/* Destino escribible de verdad: crear la carpeta y escribir y
 * borrar un archivo de prueba dentro. */
static int probar_destino(const wchar_t *carpeta, DWORD *codigo) {
    if (!crear_carpeta_recursiva(carpeta, codigo)) return 0;
    wchar_t prueba[LARGO_RUTA], prueba_larga[LARGO_RUTA + 8];
    swprintf(prueba, LARGO_RUTA, L"%s\\prueba-escritura.tmp",
             carpeta);
    ruta_larga(prueba, prueba_larga, LARGO_RUTA + 8);
    HANDLE h = CreateFileW(prueba_larga, GENERIC_WRITE, 0, NULL,
                           CREATE_ALWAYS, FILE_ATTRIBUTE_NORMAL,
                           NULL);
    if (h == INVALID_HANDLE_VALUE) {
        if (codigo) *codigo = GetLastError();
        return 0;
    }
    DWORD hecho = 0;
    int bien = WriteFile(h, "prueba", 6, &hecho, NULL) && hecho == 6;
    if (!bien && codigo) *codigo = GetLastError();
    CloseHandle(h);
    DeleteFileW(prueba_larga);
    return bien;
}

static int pieza_presente(const wchar_t *carpeta,
                          const wchar_t *relativo) {
    wchar_t ruta[LARGO_RUTA], larga[LARGO_RUTA + 8];
    swprintf(ruta, LARGO_RUTA, L"%s\\%s", carpeta, relativo);
    ruta_larga(ruta, larga, LARGO_RUTA + 8);
    WIN32_FILE_ATTRIBUTE_DATA datos;
    if (!GetFileAttributesExW(larga, GetFileExInfoStandard,
                              &datos)) {
        return 0;
    }
    if (datos.dwFileAttributes & FILE_ATTRIBUTE_DIRECTORY) return 0;
    return datos.nFileSizeLow > 0 || datos.nFileSizeHigh > 0;
}

static const wchar_t *PIEZAS[] = {
    L"asistente.py",
    L"python-embed\\python.exe",
    L"python-embed\\python312.zip",
    L"club\\whatsapp.py",
    L"tdjson.dll",
    L"whatsapp\\puente.mjs",
    L"whatsapp\\node\\node.exe",
    NULL
};

/* Verifica pieza por pieza y anuncia cada faltante. */
static int verificar_piezas(const wchar_t *carpeta, int anunciar) {
    int completa = 1;
    for (int i = 0; PIEZAS[i]; i++) {
        if (!pieza_presente(carpeta, PIEZAS[i])) {
            completa = 0;
            if (anunciar) {
                wchar_t mensaje[LARGO_RUTA];
                swprintf(mensaje, LARGO_RUTA,
                         L"Falta esta pieza: %s\\%s\n",
                         carpeta, PIEZAS[i]);
                decir(mensaje);
            }
        }
    }
    wchar_t ruta[LARGO_RUTA], larga[LARGO_RUTA + 8];
    swprintf(ruta, LARGO_RUTA, L"%s\\VERSION", carpeta);
    ruta_larga(ruta, larga, LARGO_RUTA + 8);
    HANDLE h = CreateFileW(larga, GENERIC_READ, FILE_SHARE_READ,
                           NULL, OPEN_EXISTING,
                           FILE_ATTRIBUTE_NORMAL, NULL);
    if (h == INVALID_HANDLE_VALUE) {
        if (anunciar) {
            wchar_t mensaje[LARGO_RUTA];
            swprintf(mensaje, LARGO_RUTA,
                     L"Falta esta pieza: %s\\VERSION\n", carpeta);
            decir(mensaje);
        }
        return 0;
    }
    char contenido[64] = {0};
    DWORD leidos = 0;
    ReadFile(h, contenido, sizeof(contenido) - 1, &leidos, NULL);
    CloseHandle(h);
    if (strncmp(contenido, VERSION_PROGRAMA_TEXTO,
                strlen(VERSION_PROGRAMA_TEXTO)) != 0) {
        if (anunciar) {
            decir(L"La carpeta tiene otra versión del programa; "
                  L"la actualizo ahora.\n");
        }
        return 0;
    }
    return completa;
}

static void guardar_error_en(const wchar_t *carpeta,
                             const char *detalle_utf8) {
    wchar_t ruta[LARGO_RUTA], larga[LARGO_RUTA + 8];
    swprintf(ruta, LARGO_RUTA, L"%s\\error-programa.txt", carpeta);
    ruta_larga(ruta, larga, LARGO_RUTA + 8);
    HANDLE h = CreateFileW(larga, GENERIC_WRITE, 0, NULL,
                           CREATE_ALWAYS, FILE_ATTRIBUTE_NORMAL,
                           NULL);
    if (h == INVALID_HANDLE_VALUE) return;
    const char *cabecera =
        "Error del programa del canal Ann Gt, versión "
        VERSION_PROGRAMA_TEXTO "\n\n";
    DWORD hecho = 0;
    WriteFile(h, cabecera, (DWORD)strlen(cabecera), &hecho, NULL);
    WriteFile(h, detalle_utf8, (DWORD)strlen(detalle_utf8),
              &hecho, NULL);
    WriteFile(h, "\n", 1, &hecho, NULL);
    CloseHandle(h);
}

int wmain(int argc, wchar_t *argv[]) {
    SetConsoleOutputCP(CP_UTF8);
    SetConsoleCP(CP_UTF8);
    SetConsoleTitleW(L"Programa del canal Ann Gt");
    decir(L"Abriendo tu programa, versión " VERSION_PROGRAMA
          L". Espera un momento.\n");

    int automatico = 0;
    for (int i = 1; i < argc; i++) {
        if (wcscmp(argv[i], L"automatico") == 0) automatico = 1;
    }

    wchar_t exe[LARGO_RUTA];
    DWORD n = GetModuleFileNameW(NULL, exe, LARGO_RUTA);
    if (n == 0 || n >= LARGO_RUTA) {
        anunciar_fallo(L"encontrar el propio programa", L"(sin ruta)",
                       GetLastError());
        if (!automatico) pausa_final();
        return 1;
    }
    wchar_t mensaje[LARGO_RUTA + 128];
    swprintf(mensaje, LARGO_RUTA + 128,
             L"Este archivo es: %s\n", exe);
    decir(mensaje);

    wchar_t carpeta_exe[LARGO_RUTA];
    swprintf(carpeta_exe, LARGO_RUTA, L"%s", exe);
    wchar_t *barra = wcsrchr(carpeta_exe, L'\\');
    if (barra) *barra = L'\0';

    /* Destinos candidatos, en orden de preferencia. */
    wchar_t candidatos[4][LARGO_RUTA];
    int total_candidatos = 0;
    wchar_t base[LARGO_RUTA];
    DWORD m = GetEnvironmentVariableW(L"LOCALAPPDATA", base,
                                      LARGO_RUTA);
    if (m > 0 && m < LARGO_RUTA) {
        swprintf(candidatos[total_candidatos++], LARGO_RUTA,
                 L"%s\\CanalAnnGt", base);
    } else {
        anunciar_fallo(L"preguntar a Windows por la carpeta local",
                       L"LOCALAPPDATA", GetLastError());
    }
    swprintf(candidatos[total_candidatos++], LARGO_RUTA,
             L"%s\\CanalAnnGt-programa", carpeta_exe);
    m = GetEnvironmentVariableW(L"USERPROFILE", base, LARGO_RUTA);
    if (m > 0 && m < LARGO_RUTA) {
        swprintf(candidatos[total_candidatos++], LARGO_RUTA,
                 L"%s\\CanalAnnGt", base);
    }
    m = GetEnvironmentVariableW(L"TEMP", base, LARGO_RUTA);
    if (m > 0 && m < LARGO_RUTA) {
        swprintf(candidatos[total_candidatos++], LARGO_RUTA,
                 L"%s\\CanalAnnGt", base);
    }

    wchar_t carpeta[LARGO_RUTA] = {0};
    char ultimo_error[1600] = {0};
    for (int c = 0; c < total_candidatos && !carpeta[0]; c++) {
        const wchar_t *destino = candidatos[c];
        int repetido = 0;
        for (int j = 0; j < c; j++) {
            if (_wcsicmp(destino, candidatos[j]) == 0) repetido = 1;
        }
        if (repetido) continue;
        DWORD codigo = 0;
        if (!probar_destino(destino, &codigo)) {
            anunciar_fallo(L"preparar la carpeta del programa",
                           destino, codigo);
            continue;
        }
        if (verificar_piezas(destino, 0)) {
            swprintf(carpeta, LARGO_RUTA, L"%s", destino);
            swprintf(mensaje, LARGO_RUTA + 128,
                     L"Tu programa ya está preparado en la "
                     L"carpeta: %s\n", carpeta);
            decir(mensaje);
            break;
        }
        swprintf(mensaje, LARGO_RUTA + 128,
                 L"Estoy preparando tu programa en la carpeta: "
                 L"%s\n", destino);
        decir(mensaje);
        decir(L"Esto solo pasa la primera vez o cuando hay "
              L"versión nueva, y tus datos no se tocan.\n");
        for (int intento = 1; intento <= 2; intento++) {
            char *exe_utf8 = a_utf8(exe);
            char *destino_utf8 = a_utf8(destino);
            char error[1400] = {0};
            int archivos = 0;
            int bien = exe_utf8 && destino_utf8 &&
                       extraer_payload(exe_utf8, destino_utf8,
                                       decir_linea_utf8, error,
                                       sizeof(error), &archivos);
            free(exe_utf8);
            free(destino_utf8);
            if (bien) {
                swprintf(mensaje, LARGO_RUTA + 128,
                         L"Paso de extracción terminado: %d "
                         L"archivos guardados.\n", archivos);
                decir(mensaje);
            } else {
                decir(L"Falló el paso de extracción.\n");
                if (error[0]) {
                    decir_linea_utf8(error);
                    snprintf(ultimo_error, sizeof(ultimo_error),
                             "%s", error);
                }
            }
            decir(L"Verifico pieza por pieza que todo quedó.\n");
            /* Dar tiempo a que un antivirus actúe, para poder
             * anunciarlo si borra python.exe tras extraer. */
            Sleep(2000);
            if (verificar_piezas(destino, 1)) {
                swprintf(carpeta, LARGO_RUTA, L"%s", destino);
                decir(L"Verificación completa: no falta ninguna "
                      L"pieza.\n");
                break;
            }
            if (bien &&
                !pieza_presente(destino,
                                L"python-embed\\python.exe")) {
                decir(L"Ojo: python.exe se extrajo y luego "
                      L"desapareció de la carpeta. Eso suele "
                      L"hacerlo el antivirus de Windows. "
                      L"Avísale a Nala con este mensaje.\n");
                snprintf(ultimo_error, sizeof(ultimo_error),
                         "python.exe desapareció tras extraer; "
                         "posible antivirus.");
            }
            if (intento == 1) {
                decir(L"Reintento la extracción de lo que falta.\n");
            }
        }
        if (!carpeta[0]) {
            swprintf(mensaje, LARGO_RUTA + 128,
                     L"En la carpeta %s no quedó completo; pruebo "
                     L"otra carpeta.\n", destino);
            decir(mensaje);
        }
    }

    if (!carpeta[0]) {
        decir(L"Ay, guapi, no pude preparar tu programa en "
              L"ninguna carpeta.\n");
        decir(L"Tu canal y tus datos no se dañaron. Avísale a "
              L"Nala y dile los mensajes que acabo de anunciar, "
              L"con el paso y el código de error.\n");
        guardar_error_en(carpeta_exe,
                         ultimo_error[0] ? ultimo_error
                                         : "Ningún destino quedó "
                                           "completo.");
        if (!automatico) pausa_final();
        return 1;
    }
    decir(L"Listo, tu programa quedó preparado.\n");

    /* Copiarse a la carpeta de instalación: el inicio automático
     * y las actualizaciones apuntan siempre a esa copia. */
    wchar_t exe_instalado[LARGO_RUTA], viejo[LARGO_RUTA];
    swprintf(exe_instalado, LARGO_RUTA, L"%s\\Canal-Ann-Gt.exe",
             carpeta);
    swprintf(viejo, LARGO_RUTA, L"%s\\Canal-Ann-Gt.exe.viejo",
             carpeta);
    DeleteFileW(viejo);
    if (_wcsicmp(exe, exe_instalado) != 0) {
        if (!CopyFileW(exe, exe_instalado, FALSE)) {
            DWORD codigo = GetLastError();
            DeleteFileW(viejo);
            MoveFileW(exe_instalado, viejo);
            if (!CopyFileW(exe, exe_instalado, FALSE)) {
                anunciar_fallo(L"copiar el programa a su carpeta "
                               L"(no es grave, sigo abriendo)",
                               exe_instalado, codigo);
            }
        }
    }

    SetCurrentDirectoryW(carpeta);
    SetEnvironmentVariableW(L"PYTHONUTF8", L"1");
    SetEnvironmentVariableW(L"PYTHONIOENCODING", L"utf-8");
    SetEnvironmentVariableW(L"PYTHONUNBUFFERED", L"1");
    wchar_t tdlib[LARGO_RUTA];
    swprintf(tdlib, LARGO_RUTA, L"%s\\tdjson.dll", carpeta);
    SetEnvironmentVariableW(L"TDLIB_LIBRARY_PATH", tdlib);

    size_t capacidad = 4096;
    for (int i = 1; i < argc; i++) capacidad += wcslen(argv[i]) + 4;
    wchar_t *comando = malloc(capacidad * sizeof(wchar_t));
    if (!comando) return 1;
    swprintf(comando, capacidad,
             L"\"%s\\python-embed\\python.exe\" -u "
             L"\"%s\\asistente.py\"",
             carpeta, carpeta);
    for (int i = 1; i < argc; i++) {
        wcscat(comando, L" \"");
        wcscat(comando, argv[i]);
        wcscat(comando, L"\"");
    }

    STARTUPINFOW si;
    PROCESS_INFORMATION pi;
    ZeroMemory(&si, sizeof(si));
    si.cb = sizeof(si);
    ZeroMemory(&pi, sizeof(pi));
    if (!CreateProcessW(NULL, comando, NULL, NULL, TRUE, 0, NULL,
                        carpeta, &si, &pi)) {
        DWORD codigo = GetLastError();
        wchar_t ruta_python[LARGO_RUTA];
        swprintf(ruta_python, LARGO_RUTA,
                 L"%s\\python-embed\\python.exe", carpeta);
        anunciar_fallo(L"abrir el programa ya preparado",
                       ruta_python, codigo);
        decir(L"Tu canal no se dañó. Avísale a Nala con este "
              L"mensaje exacto.\n");
        char *detalle = a_utf8(ruta_python);
        if (detalle) {
            char texto[1600];
            snprintf(texto, sizeof(texto),
                     "CreateProcess falló con código %lu en %s",
                     codigo, detalle);
            guardar_error_en(carpeta, texto);
            free(detalle);
        }
        free(comando);
        if (!automatico) pausa_final();
        return 1;
    }
    free(comando);
    WaitForSingleObject(pi.hProcess, INFINITE);
    DWORD codigo = 0;
    GetExitCodeProcess(pi.hProcess, &codigo);
    CloseHandle(pi.hProcess);
    CloseHandle(pi.hThread);

    if (codigo != 0) {
        decir(L"\nEl programa terminó con un problema.\n");
        decir(L"Tu canal y tus datos no se dañaron. El detalle "
              L"quedó guardado en el archivo error-programa.txt, "
              L"en la carpeta del programa. Avísale a Nala.\n");
    } else {
        decir(L"\nEl programa terminó bien.\n");
    }
    if (!automatico) pausa_final();
    return (int)codigo;
}
