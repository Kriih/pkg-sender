---
numero: 0002
version: 0.2.0
fecha: 2026-12-19 03:06 (-03)
autor: Claude Code (modelo Claude Opus 5.5, Anthropic)
pedido_por: el usuario, desde Claude Code («silson ya se envió, márcalo»)
archivos: [app.html, server.py, config.json]
---

# Marcar archivos como enviados

## Por qué

La app no recordaba qué `.pkg` ya se habían mandado a la PS4.

## Qué cambió

### `server.py`
- Nuevo endpoint `POST /api/sent` para marcar o desmarcar un archivo.

### `app.html`
- Un archivo marcado muestra «Enviado» en verde, y su botón pasa a «Reenviar» en estilo secundario. *(En 0003 la etiqueta se quitó porque el grupo «Enviados» ya lo dice.)*
- **Marcado automático:** la página marca un archivo cuando:
  - una transferencia local desaparece habiendo llegado al 99 % o más (`applyLocalTransfers` → `markSent`), o
  - una tarjeta de «Enviando ahora» queda como completada (`renderNow` → `markSent`).
- `markSent` actualiza primero la vista y después llama a `/api/sent`. Si el servidor no conoce el endpoint, la marca dura solo esa sesión.

## API y datos

### `POST /api/sent`
```json
{ "dir": "/home/<usuario>/Downloads/ABDM", "filename": "juego.pkg", "sent": true }
```
- `sent: false` quita la marca.
- Devuelve `{ "ok": true, "sent": { ... } }`.

### `config.json` → clave nueva `"sent"`
```json
"sent": {
  "/ruta/real/de/la/carpeta/juego.pkg": { "size": 2702901248, "sent_at": 1797660347.42 }
}
```
- La clave es la ruta real de la carpeta (`realpath`) más el nombre del archivo.
- `size` sirve para que un archivo nuevo con el mismo nombre y otro tamaño **no** herede la marca.
- `load_config()` ya combinaba cualquier clave guardada, así que `/api/status` devuelve `config.sent` sin más cambios.

## Operaciones sobre datos

- Se marcó `silson.pkg` (ABDM) como enviado, a pedido del usuario. Se escribió directo en `config.json` porque el servidor en uso estaba enviando un juego a la PS4 y no convenía reiniciarlo.

## Limitaciones

- La marca automática la pone la página. Si ninguna pestaña está abierta cuando termina un envío, ese archivo no se marca.
