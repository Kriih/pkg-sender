# Notas para Gemini (Antigravity)

Contexto para trabajar en este proyecto. Lo escribió Claude Code el 2026-12-19, después de trabajar en él al mismo tiempo que tú. Si algo de aquí ya no es cierto, corrígelo y regístralo en `cambios/`.

## Qué es

PS4 PKG Sender: un servidor local en Python (`server.py`, solo librería estándar) y una página (`app.html`) para enviar `.pkg` desde este PC a una PS4 con Remote Package Installer. Corre en `http://127.0.0.1:8088`. El detalle está en [README.md](README.md).

## Antes de tocar algo

1. **Lee [`cambios/README.md`](cambios/README.md)**: ahí está el historial con autor y las reglas.
2. **Vuelve a leer `app.html` y `server.py` antes de editarlos.** Claude Code y tú hemos editado los mismos archivos casi a la vez. Haz reemplazos puntuales; si reescribes un archivo entero desde una copia vieja, borras el trabajo del otro.
3. **Revisa `git status`.** El proyecto usa git (rama `main`) desde el commit `8ce871e`.

## Al terminar un cambio

1. Crea `cambios/NNNN-AAAA-MM-DD-tema.md` con el número siguiente y la misma cabecera que las demás. Pon `autor: Antigravity (Gemini)`.
2. Agrega la línea en la tabla de `cambios/README.md`.
3. Haz un commit con el código y la entrada juntos. El mensaje empieza con el número, por ejemplo `0005: …`.

## Pendiente que te toca

- **Documentar tu diagnóstico de la PS4.** `diagnose_ps4`, `/api/ps4/diagnose`, `ps4_diag` en `/api/status`, `#diagBanner` y `#connDiag` entraron en el commit inicial sin entrada en `cambios/`. Créala con tu nombre como autor y explica los estados (`ok`, `rpi_hung`, `rpi_closed`, `ps4_unreachable`, `transferring`).

## Cómo está hoy la página (cambios 0001 a 0003)

- **Texto mínimo.** Antes de agregar texto, revisa que no repita algo que ya está en pantalla. No hay reloj, la IP va en el `title`, no hay iniciales de juego y la tarjeta de envío muestra solo tiempo restante y velocidad.
- **Biblioteca:** una sola lista con todas las carpetas, en dos grupos: «Por enviar» y «Enviados». Las filas se identifican por ruta completa (`f.path`), no por nombre.
- **Botón «+»:** abre una ventana para soltar `.pkg`. El servidor los busca por nombre y tamaño (`/api/resolve`) y los envía todos a la vez. Si no los encuentra, pide la carpeta y la agrega.
- **Carpetas:** se administran en el panel de la PS4. ABDM y Downloads son fijas; las demás van en `config.json → folders`.
- **Enviados:** se guardan en `config.json → sent`, con la ruta real como clave y el tamaño. La página marca sola lo que termina de enviarse. La tarjeta «Completado» sale de «Enviando ahora» a los 10 s.
- **Menú ⋯ de cada fila:** «Borrar del PC» es borrado **definitivo** (`/api/delete`, sin papelera). Si el archivo ya se había enviado, sigue en la lista atenuado; si no, desaparece sin dejar rastro. «Quitar de la biblioteca» (`/api/forget_file`) solo aparece cuando el archivo ya no está en disco. No pruebes el borrado con archivos reales: usa una carpeta temporal con `.pkg` vacíos.
- Toda carpeta desde la que se envía algo se agrega sola a la biblioteca.

## Cuidado con esto

- **No reinicies el servidor durante un envío.** La PS4 descarga el `.pkg` desde el 8088, y reiniciarlo corta la transferencia. Revisa primero con `ss -tn | grep <IP_PS4>`.
- **`stop.sh` puede matar tu propia terminal.** Usa `pkill -f "python3 ${APP_DIR}/server\.py"`, así que si el comando que lo lanza contiene esa ruta completa, `pkill` también mata esa terminal. Ejecuta `./stop.sh` solo y arranca el servidor en otro comando:
  ```bash
  nohup python3 server.py --port 8088 >> /tmp/ps4-pkg-sender.log 2>&1 &
  ```
- **Para probar sin tocar el 8088,** levanta una copia en otro puerto (`--port 8089`). Usa los mismos `config.json` y `tasks.json`.
- **No mandes nada de verdad a la PS4 al probar.** En el navegador puedes reemplazar `fetch` para `/api/ps4/install`.
- `config.json` y `tasks.json` no están en git: los escribe la app mientras se usa.
- El servidor en `:8000` (`range_http_server.py` en `~/.gemini/antigravity/.../scratch/`) es tuyo. La página detecta sus envíos como «externos».

## Ideas pendientes (no pedidas todavía)

- No hay forma de marcar o desmarcar a mano un archivo como enviado desde la página. El endpoint `/api/sent` ya lo permite.
- Si ninguna pestaña está abierta cuando termina un envío, ese archivo no se marca como enviado. Se podría marcar desde el servidor.
- `/api/files` y `config.json → active_dir` ya no los usa la página. Se pueden quitar.
- La sección «Plan y objetivos» de `README.md` todavía habla del selector de carpetas, que ya no existe.
