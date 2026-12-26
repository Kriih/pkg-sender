---
numero: 0003
version: 0.3.0
fecha: 2026-12-19 20:45 (-03)
autor: Claude Code (modelo Claude Opus 5.5, Anthropic)
pedido_por: el usuario, desde Claude Code
archivos: [app.html, server.py, config.json]
---

# Biblioteca unificada y ventana «+» para soltar .pkg

## Por qué

El usuario quería ver juntos los archivos de todas sus carpetas, separar los ya enviados y tener un «+» que abra una zona para arrastrar `.pkg` y enviarlos.

## Decisiones del usuario

| Pregunta | Respuesta |
| --- | --- |
| Orden de la biblioteca | Una lista, dos grupos: «Por enviar» arriba, «Enviados» abajo |
| Lista «Enviados» | Siempre abierta |
| Carpetas | ABDM, Downloads y las que se agreguen, guardadas |
| Dónde administrar carpetas | En el panel de la PS4 (el que se abre desde «● PS4») |
| Dónde va el «+» | En el encabezado de Biblioteca |
| Qué abre el «+» | Una ventana encima con la zona para soltar archivos |
| Qué se suelta | Archivos `.pkg` |
| Qué pasa al soltar | Se envían directo a la PS4. Si su carpeta no está en la lista, se agrega |
| Si no se encuentra el archivo | No buscar por el disco: pedir la ruta de la carpeta |
| Varios archivos | Todos a la vez |

## Qué cambió

### `server.py`
- `library_dirs(cfg)`: las carpetas fijas (`PRESET_DIRS`) más las de `config.json → "folders"`, sin repetidas.
- `folder_from_input(raw)`: acepta una ruta de carpeta, de archivo (usa su carpeta) o `file://`.
- `add_library_folder(cfg, dir)`, `is_marked_sent(cfg, path, size)` y `scan_library(cfg, pc_ip, port)`.
- Endpoints nuevos: `GET /api/library`, `POST /api/folders` y `POST /api/resolve` (detalle abajo).
- `/api/files` y `active_dir` siguen existiendo, pero la página ya no los usa.

### `app.html`
- **Biblioteca:** ya no tiene pestañas ni campo de ruta. Es una lista con todas las carpetas, en dos grupos (`#pendingList` y `#sentList`).
  - El título «Por enviar» solo aparece si también hay enviados.
  - Cada fila muestra en tenue la carpeta de origen (`.where`).
  - Las filas se identifican por ruta completa (`f.path`), no por nombre: dos carpetas pueden tener archivos con el mismo nombre.
- **Botón «+»** (`#btnAdd`) junto al título. Abre `#addDialog`, que tiene:
  - una zona para soltar archivos (`#dropZone`), en la que también se puede hacer clic para elegirlos (`#fileInput`);
  - una lista con el estado de cada archivo;
  - un formulario (`#askDir`) que pide la carpeta cuando no se encuentra el archivo.
- Arrastrar archivos sobre cualquier parte de la página abre la ventana.
- **Flujo al soltar** (`takeFiles` → `resolveAndSend`):
  1. El navegador solo entrega nombre y tamaño. Si el explorador además entrega `text/uri-list` con `file://`, se usa esa carpeta como pista.
  2. `POST /api/resolve` busca cada archivo por nombre y tamaño.
  3. Los encontrados se envían todos a la vez con `POST /api/ps4/install`.
  4. Para los no encontrados se pide la carpeta, y se repite el paso 2 con `dir`.
- **Panel de la PS4:** sección «Carpetas de la biblioteca» (`#folderList`). Las carpetas fijas dicen «Fija» y las agregadas tienen una ✕ para quitarlas. Tiene un campo para agregar una ruta.
- Se quitaron `renderPresets`, `showDirBox`, `saveConfigAndReloadDir`, `#presetButtons`, `#dirBox` y `#dirInput`. `saveConfig` ya no envía `active_dir`.
- Dentro de «Enviados» no se muestra la etiqueta «Enviado».

## API y datos

### `GET /api/library?pc_ip=...`
```json
{
  "ok": true,
  "dirs":  [{ "path": "/home/<usuario>/Downloads/ABDM", "label": "ABDM", "fixed": true, "dir_id": "…", "exists": true, "error": "" }],
  "files": [{ "name": "…pkg", "size": 0, "state": "ready", "can_send": true, "pkg_url": "…",
              "dir": "/home/<usuario>/Downloads/ABDM", "dir_id": "…", "dir_label": "ABDM",
              "path": "/home/<usuario>/Downloads/ABDM/…pkg", "sent": false }]
}
```

### `POST /api/folders`
```json
{ "action": "add", "path": "/ruta/carpeta" }
```
- `action` puede ser `"add"` o `"remove"`.
- No se pueden quitar las carpetas fijas (responde 400).
- Agregar una carpeta que no existe responde 400.

### `POST /api/resolve`
```json
{ "dir": "/carpeta/opcional", "files": [{ "name": "juego.pkg", "size": 123, "dir": "pista opcional" }] }
```
- Busca en este orden: la pista del archivo, luego `dir`, luego las carpetas de la biblioteca.
- Exige que coincida el tamaño, salvo que `size` sea 0.
- Si encuentra un archivo en una carpeta nueva, la agrega a `folders`.
- Devuelve `{ "ok": true, "results": [{ "name", "size", "found", "dir" }], "added_folders": [...] }`.

### `config.json` → clave nueva `"folders"`
Lista de rutas reales agregadas por el usuario. Las fijas (ABDM y Downloads) no se guardan aquí.

## Operaciones

- Se probó en un servidor aparte (puerto 8089), con el envío a la PS4 simulado en el navegador. Después se borró la carpeta de prueba de `folders`.
- Se reinició el servidor del puerto 8088 para cargar el código nuevo. No había envíos en curso. Ahora corre con `nohup` y escribe en `/tmp/ps4-pkg-sender.log`.
- Se marcó como enviado `[SPSX]-Marvels.Spider.Man-CUSA02299-USA-Game-(6.72+)-PS4.pkg` (ABDM), a pedido del usuario.

## Avisos para otros agentes

- `stop.sh` usa `pkill -f "python3 ${APP_DIR}/server\.py"`. Si se ejecuta desde un comando que contiene ese mismo texto, `pkill` también mata la terminal que lo lanzó. Conviene ejecutar `stop.sh` solo y arrancar el servidor en otro comando.
- Mientras se hacía este cambio, Antigravity también estaba editando `app.html` y `server.py` (diagnóstico de la PS4). Se hicieron reemplazos puntuales para no pisar ese trabajo.
