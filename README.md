# PS4 PKG Sender

Herramienta local en Python + HTML interactivo para listar archivos `.pkg` en tu PC (Linux), detectar automáticamente cuáles todavía se están descargando y enviarlos a una PS4 en red local mediante **Remote Package Installer (RPI)** con seguimiento de progreso en vivo.

> **Historial de cambios:** [`cambios/`](cambios/README.md). Tiene un archivo por cambio, con versión, fecha y autor. Si eres un agente (Antigravity, Claude Code u otro), léelo antes de editar y agrega ahí tu propia entrada. Hay notas para Gemini en [`GEMINI.md`](GEMINI.md).

---

## Plan y objetivos del proyecto

1. **Servidor HTTP/1.1 con soporte `Range` (`206 Partial Content`):** indispensable para que la PS4 descargue `.pkg` por red local (el servidor estándar `python3 -m http.server` no soporta `Range`).
2. **Detección confiable de descargas en curso:** evitar enviar archivos incompletos o corruptos combinando 4 señales:
   - Base de datos de **AB Download Manager** (`~/.abdm/config/download_db/downloadlist/*.json`).
   - Comparación entre tamaño lógico (`st_size`) y bloques asignados en disco (`st_blocks * 512`) para archivos pre-asignados (sparse).
   - Cambios recientes de modificación (`mtime`) o crecimiento entre sondeos.
   - Archivos temporales acompañantes (`.part`, `.crdownload`, `.tmp`, `.download`, `.aria2`).
3. **Interfaz web interactiva unificada:**
   - Selector rápido de carpetas (`~/Downloads/ABDM`, `~/Downloads` o cualquier ruta personalizada).
   - Botón **Enviar a la PS4** bloqueado automáticamente mientras el archivo sigue descargándose.
   - Panel de envíos activos con progreso en vivo, tiempo restante y controles **Pausar / Reanudar / Cancelar**.
   - Pestaña integrada con la **Guía manual (red local + USB)**.
4. **Uso diario sin terminal:** lanzador automático (`launch.sh`), comando en PATH (`ps4-pkg-sender`) y acceso directo en el menú de aplicaciones.

---

## Estructura de archivos

| Archivo | Propósito |
| --- | --- |
| `server.py` | Backend en Python 3 (solo librería estándar). Sirve la UI, la API REST y los archivos `.pkg` con soporte `Range`. |
| `app.html` | Interfaz web principal con 2 pestañas: **Enviar** (envío en curso + biblioteca de `.pkg`) y **Guía y USB**. La conexión con la PS4 se abre desde la píldora de estado. |
| `launch.sh` | Arranca `server.py` en segundo plano si no está activo y abre `http://127.0.0.1:8088` en el navegador. |
| `stop.sh` | Detiene el servidor local `server.py` de forma limpia. |
| `icon.svg` | Ícono usado por el acceso directo del menú de aplicaciones. |
| `config.json` | Configuración persistida: IP de la PS4, puerto RPI, IP del PC, carpeta activa (ya no la usa la página), `folders` (carpetas agregadas a la biblioteca), `sent` (archivos ya enviados, con su tamaño) y `deleted` (archivos enviados que se borraron desde la app). |
| `cambios/` | Historial de cambios: un archivo por versión, con autor. |
| `tasks.json` | Historial de tareas enviadas a la PS4 para seguir su progreso tras recargar la página. |
| `~/.local/share/applications/ps4-pkg-sender.desktop` | Acceso directo **PS4 PKG Sender** en el menú de aplicaciones. |
| `~/.local/bin/ps4-pkg-sender` | Enlace simbólico a `launch.sh` disponible desde cualquier terminal. |

---

## Endpoints de la API local (`http://127.0.0.1:8088`)

| Método | Ruta | Descripción |
| --- | --- | --- |
| `GET` | `/` | Interfaz web unificada (`app.html`). |
| `GET` / `HEAD` | `/pkg/<dir_id>/<archivo.pkg>` | Streaming del `.pkg` con soporte `Accept-Ranges: bytes` y `206 Partial Content`. Solo permite `.pkg` dentro de carpetas registradas. |
| `GET` | `/api/status` | Devuelve IP local detectada, configuración guardada, carpetas preset y estado online de la PS4. |
| `POST` | `/api/config` | Guarda IP de PS4, puerto RPI, IP de PC y carpeta activa en `config.json`. |
| `GET` | `/api/files?dir=...` | Lista archivos `.pkg` con tamaño, bloques asignados, estado (`ready`/`downloading`/`paused`/`incomplete`) y URL lista para RPI. |
| `GET` | `/api/library` | Biblioteca completa: `.pkg` de todas las carpetas (fijas y agregadas), con la carpeta de origen y si ya se envió. Es lo que usa la página. |
| `POST` | `/api/folders` | Agrega (`action: "add"`) o quita (`"remove"`) una carpeta de la biblioteca. Las fijas no se quitan. |
| `POST` | `/api/resolve` | Busca por nombre y tamaño los `.pkg` soltados en la ventana «+». Si los encuentra en una carpeta nueva, la agrega. |
| `POST` | `/api/sent` | Marca (`sent: true`) o desmarca un `.pkg` como enviado. |
| `POST` | `/api/delete` | Borra **definitivamente** un `.pkg` de una carpeta de la biblioteca (nunca mientras se envía). Si ya se había enviado, sigue en la lista atenuado como «Borrado del PC»; si no, desaparece. |
| `POST` | `/api/forget_file` | Quita de la biblioteca un archivo que ya no está en el PC. |
| `POST` | `/api/ps4/diagnose` (alias `/api/ps4/ping`) | Diagnóstico en capas de la PS4 y RPI (ping ICMP + TCP + HTTP `/api/is_exists`) que distingue `ok`, `rpi_hung`, `rpi_closed`, `ps4_unreachable` y `transferring`. |
| `POST` | `/api/ps4/install` | Valida que el `.pkg` esté completo y envía `POST /api/install` a la PS4 (si falla, adjunta diagnóstico automático). |
| `GET` | `/api/ps4/tasks` | Consulta `/api/get_task_progress` (incluyendo valores hex de RPI) y combina telemetría en vivo del servidor local y `/proc` (velocidad y ETA incluso si RPI está en segundo plano). |
| `GET` | `/api/transfers` | Detecta transferencias activas de `.pkg` hacia la PS4 usando streams internos de `server.py` y descriptores solo-lectura en `/proc/<pid>/fdinfo` + `/proc/net/tcp`. |
| `POST` | `/api/ps4/task_action` | Ejecuta `pause`, `resume`, `remove` (en PS4) o `forget` (solo lista local). |

---

## Comandos rápidos

```bash
# Arrancar el servidor y abrir la interfaz en el navegador
./launch.sh

# O ejecutar directamente el servidor (sin dependencias externas)
python3 server.py --port 8088

# Ver logs del servidor en vivo
tail -f /tmp/ps4-pkg-sender.log

# Detener el servidor
./stop.sh
```
