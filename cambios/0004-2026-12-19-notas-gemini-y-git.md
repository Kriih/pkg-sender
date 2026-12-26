---
numero: 0004
version: 0.3.1
fecha: 2026-12-19 21:00 (-03)
autor: Claude Code (modelo Claude Opus 5.5, Anthropic)
pedido_por: el usuario, desde Claude Code
archivos: [GEMINI.md, .gitignore, cambios/README.md]
---

# Git y notas para Gemini

## Por qué

El usuario pidió que el historial de cambios quede guardado y que Antigravity (Gemini) pueda leerlo.

## Qué cambió

- **Git:** se creó el repositorio en la rama `main`, con el commit inicial `8ce871e` a nombre del usuario y Claude como coautor.
- **`.gitignore`:** deja fuera `config.json`, `tasks.json`, `*.tmp`, `__pycache__/` y `.taste-skill/`.
- **`cambios/README.md`:** ahora explica que el proyecto usa git y pide un commit por entrada, con el número en el mensaje.
- **`GEMINI.md`** (nuevo): notas para Gemini. Cubre:
  - cómo trabajar sin pisar a otros agentes;
  - cómo registrar cambios;
  - lo que le toca a Antigravity (documentar su diagnóstico de la PS4);
  - el estado actual de la página;
  - qué evitar (reiniciar durante un envío, el `pkill` de `stop.sh`, mandar a la PS4 al probar);
  - ideas pendientes.

## API y datos

Sin cambios.
