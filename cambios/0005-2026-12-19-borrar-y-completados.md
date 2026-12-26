---
numero: 0005
version: 0.4.0
fecha: 2026-12-19 21:15 (-03)
autor: Claude Code (modelo Claude Opus 5.5, Anthropic)
pedido_por: el usuario, desde Claude Code
archivos: [app.html, server.py, README.md, GEMINI.md]
capturas: [review/estado/2026-12-19-2105-antes.jpg, review/estado/2026-12-19-2115-despues.jpg, review/estado/2026-12-19-2115-despues-enviados.jpg]
---

# Borrar del PC sin perderlo de la biblioteca, y completados que salen solos

## Por qué

- HITMAN 3 seguía en «Enviando ahora» como «Completado» aunque ya no se estaba enviando.
- El usuario quiere borrar archivos del PC para liberar espacio y que sigan en la biblioteca. Las opciones van en un menú de tres puntos.

## Decisiones del usuario

| Pregunta | Respuesta |
| --- | --- |
| Tarjeta al llegar al 100 % | Se ve «Completado» unos segundos (10 s) y desaparece sola |
| Carpeta de HITMAN 3 | Agregarla, y además cualquier carpeta desde la que se envíe algo se agrega sola |
| Cómo borrar | Borrado definitivo, con confirmación |
| «Quitar de la biblioteca» | Solo en archivos que ya no están en el PC |
| Cómo se ve un borrado | Atenuado en su mismo grupo, con «Borrado del PC» |
| Borrar algo no enviado | Se puede, pero la confirmación avisa que aún no se envió. Lo que se está enviando no se puede borrar |

## Qué cambió

### `server.py`
- **`scan_library`** ahora también devuelve archivos que ya no están en disco, con `state: "deleted"`, `can_send: false` y `deleted: true`. Son de dos tipos:
  - los borrados desde la app (`config.json → deleted`), con `reason: "Borrado del PC"`;
  - los marcados como enviados que desaparecieron, con `reason: "Ya no está en el PC"`, o `"Carpeta no disponible"` si la carpeta no existe (por ejemplo, un disco desconectado).
- Solo se muestran si su carpeta está en la biblioteca. Van al final de su grupo.
- **`is_path_streaming(path, ps4_ip)`** dice si un `.pkg` se está enviando, ya sea desde este servidor o desde otro proceso detectado en `/proc`.
- **`POST /api/delete`** borra un archivo definitivamente.
- **`POST /api/forget_file`** quita un archivo de la biblioteca.
- **`POST /api/ps4/install`**: si el envío arranca bien, la carpeta del archivo se agrega a la biblioteca (`add_library_folder`).

### `app.html`
- **Completados:** `renderNow` recuerda cuándo se vio completada cada tarjeta (`doneSince`). Pasados `DONE_LINGER_MS` (10 s), la quita y, si era una tarea de Remote Package Installer, la saca de `tasks.json` con `forget`, sin mostrar aviso.
- Si Remote Package Installer no responde pero el archivo ya está marcado como enviado, la tarjeta cuenta como completada en vez de mostrar error.
- **Menú ⋯** (`.row-more`, `#rowMenu` compartido) en cada fila de la Biblioteca:
  - si el archivo está en disco: «Borrar del PC», desactivado mientras se envía;
  - si ya no está: «Quitar de la biblioteca».
  - Se cierra con un clic afuera, con Escape, al hacer scroll o al cambiar el tamaño de la ventana.
- **Confirmación de borrado:** muestra nombre, tamaño y carpeta, y avisa que no se puede deshacer. Si el archivo no se ha enviado, lo avisa también. El botón dice «Borrar para siempre».
- `confirmAction({ title, text, yes, no })` es ahora un diálogo de confirmación reutilizable. `confirmCancel` lo usa con sus textos de siempre.
- **Filas borradas** (`.file-row.is-deleted`): atenuadas, sin botón de envío (oculto con `visibility` para no descuadrar las columnas) y con el motivo en lugar del estado.
- La fila tiene una columna más en la cuadrícula (`… auto auto auto`) para el ⋯.

## API y datos

### `POST /api/delete`
```json
{ "path": "/home/<usuario>/Downloads/ABDM/juego.pkg" }
```
- Exige ruta absoluta, terminada en `.pkg`, cuya carpeta esté en la biblioteca, y que el archivo exista.
- Responde 409 si el archivo se está enviando y 400 en los demás casos inválidos.
- Usa `os.remove`, así que **no pasa por la papelera**.
- Registra el borrado en `config.json → deleted`.

### `POST /api/forget_file`
```json
{ "path": "/ruta/juego.pkg" }
```
- Solo funciona si el archivo ya no existe (si existe, responde 400).
- Borra sus entradas en `deleted` y en `sent`.

### `config.json` → clave nueva `"deleted"`
```json
"deleted": { "/ruta/juego.pkg": { "size": 26151813120, "deleted_at": 1797725000.0 } }
```

## Operaciones

- Se agregó `/run/media/<usuario>/Games` (HITMAN 3) a las carpetas de la biblioteca.
- Se probó en el puerto 8089 con archivos de prueba en una carpeta temporal: borrar uno no enviado, borrar uno enviado, quitar ambos de la biblioteca, y que se rechacen rutas fuera de la biblioteca y quitar archivos que siguen en disco.
- Se verificó con `is_path_streaming`, sin pedir ningún borrado, que RE4 se detecta como «en envío». La carpeta temporal se borró y se quitó de la configuración.
- **El servidor del 8088 no se reinició**: Resident Evil 4 se estaba enviando desde él. Hasta que se reinicie, la página nueva funciona, pero «Borrar del PC», «Quitar de la biblioteca», las filas atenuadas y el agregado automático de carpetas responden 404 o no aparecen.

## Pendiente

- Reiniciar el 8088 cuando termine el envío de RE4.
