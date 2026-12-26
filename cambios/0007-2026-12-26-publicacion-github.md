---
numero: 0007
version: 0.4.2
fecha: 2026-12-26 16:07 (-03)
autor: Antigravity (Gemini)
pedido_por: el usuario, para publicar el repositorio en GitHub
archivos: [.gitignore, launch.sh, stop.sh, server.py, app.html, README.md, GEMINI.md, cambios/]
---

# Preparación para repositorio público en GitHub

## Por qué

El usuario pidió limpiar el proyecto para publicarlo como repositorio público (`pkg-sender`) en GitHub, sin capturas de revisión ni rutas o IPs personales.

## Qué cambió

- **Scripts portables (`launch.sh`, `stop.sh`):** se reemplazó la ruta fija por resolución dinámica con `readlink -f "${BASH_SOURCE[0]}"`, compatible también con enlaces simbólicos como `~/.local/bin/ps4-pkg-sender`.
- **Valores por defecto y ejemplos genéricos (`server.py`, `app.html`, `README.md`, `GEMINI.md`, `cambios/`):** se sustituyeron rutas locales de usuario (`/home/<usuario>`, `/run/media/<usuario>`) e IPs personales por ejemplos genéricos (`192.168.1.100`, `192.168.1.10`).
- **Exclusión de `review/`:** se agregó `review/` a `.gitignore` y se retiró del índice de git manteniendo los archivos localmente en disco.
- **Historial limpio para publicación:** se creó una rama `main` con historial limpio para GitHub (conservando el historial previo de forma local en `local-history`).

## API y datos

Sin cambios en los endpoints ni en la estructura de `config.json` / `tasks.json`.
