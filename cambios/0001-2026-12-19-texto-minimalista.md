---
numero: 0001
version: 0.1.0
fecha: 2026-12-19 03:00 (-03)
autor: Claude Code (modelo Claude Opus 5.5, Anthropic)
pedido_por: el usuario, desde Claude Code
archivos: [app.html]
respaldo_previo: review/app.antes-minimal.html
---

# Menos texto en pantalla

## Por qué

El usuario pidió una cantidad mínima de texto. Casi todo lo que sobraba eran datos repetidos dos o tres veces en la misma pantalla.

## Qué cambió (solo `app.html`)

### Encabezado
- Se quitó el reloj (`#clock`, `tickClock`, `.clock`): el sistema operativo ya muestra la hora.
- El indicador de conexión dice solo `PS4` en vez de `PS4 conectada · <IP>`. La IP sigue en el `title` y en el panel de conexión.

### Tarjeta «Enviando ahora»
- Se quitaron las iniciales del juego (`.tile`) en la tarjeta y en las filas.
- Se quitó la línea de metadatos (`.now-meta`: CUSA, región, FW, tamaño, número de tarea).
- La línea de estado quedó en `<tiempo> restantes · <velocidad>`. Los GB enviados y la hora de término pasaron al `title` de esa línea.
- `Transferencia completada · <tamaño>` pasó a `Completado`.
- El aviso largo para envíos sin tarea de Remote Package Installer pasó a `Para pausar o cancelar, usa la PS4.`. El aviso de «RPI en segundo plano» pasó a tooltip del porcentaje.
- El contador `1 en curso` solo aparece con más de un envío.
- Si no hay envíos, la sección completa se oculta (`#nowSection[hidden]`).

### Biblioteca
- Se quitaron el interruptor «Actualización automática» y el botón «Actualizar lista». La lista se actualiza sola siempre (cada 3 s; los envíos, cada 1 a 3 s).
- El campo de ruta quedó detrás de un botón «Otra carpeta». *(Reemplazado en 0003.)*
- El filtro aparece solo con 8 archivos o más. El contador aparece solo mientras se filtra.
- En las filas se quitaron la fecha, el estado «Listo» y el texto «Enviándose a la PS4 · %». El estado solo aparece cuando impide enviar (descargando, pausado o incompleto).
- El botón pasó de «Enviar a la PS4» a «Enviar». Mientras se envía dice «Enviándose» y queda desactivado.

## API y datos

Sin cambios.

## Cómo volver atrás

Copiar `review/app.antes-minimal.html` sobre `app.html`. Ojo: eso también deshace los cambios posteriores (0002, 0003 y los de Antigravity).
