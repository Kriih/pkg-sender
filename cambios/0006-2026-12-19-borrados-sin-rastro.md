---
numero: 0006
version: 0.4.1
fecha: 2026-12-19 22:22 (-03)
autor: Claude Code (modelo Claude Opus 5.5, Anthropic)
pedido_por: el usuario, desde Claude Code
archivos: [server.py, app.html, README.md, GEMINI.md]
capturas: [review/estado/2026-12-19-2221-borrados-antes.jpg, review/estado/2026-12-19-2222-borrados-despues.jpg]
---

# Los archivos no enviados que se borran ya no quedan en la lista

## Por qué

El usuario borró seis `.pkg` que nunca envió (DawnStation, Store R2 y cuatro actualizaciones) y seguían en «Por enviar», atenuados como «Borrado del PC». Pidió que, si no se enviaron, ni siquiera queden como historial.

## Qué cambió

### `server.py`
- **`scan_library`**: solo muestra archivos que ya no están en disco si están marcados como enviados (`config.json → sent`). Los demás no aparecen.
- **`POST /api/delete`**: solo registra el borrado en `config.json → deleted` si el archivo estaba enviado (`is_marked_sent`). Si no, lo borra y no deja registro.

### `app.html`
- La confirmación de borrado de un archivo no enviado ahora avisa también que desaparecerá de la lista.

## API y datos

- `config.json → deleted` ahora solo guarda archivos **enviados** que se borraron desde la app.

## Operaciones

- Se quitaron de `config.json → deleted` las seis entradas de archivos no enviados.
- Se reinició el 8088 (sin envíos activos).
- Se probó en el 8089 con un `.pkg` vacío en una carpeta temporal: tras borrarlo, no queda en la lista ni en `deleted`. La carpeta temporal se quitó.

## Pendiente

- Nada. El 8088 ya corre con el código de 0005 y 0006.
