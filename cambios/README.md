# Historial de cambios

Registro de cada cambio hecho a PS4 PKG Sender, con su autor.

Desde el 2026-12-19 el proyecto también usa **git** (rama `main`). Esta carpeta explica el porqué y el qué de cada cambio, y git guarda las versiones exactas de los archivos. Con `git log` se ve el historial, y con `git show <commit>` lo que cambió en cada uno. `config.json` y `tasks.json` no están en git (ver `.gitignore`) porque la app los escribe mientras se usa.

## Cómo leerlo

- Hay **un archivo por cambio**, numerado en orden: `NNNN-AAAA-MM-DD-tema.md`. El número más alto es el más reciente.
- Cada archivo empieza con una cabecera que dice versión, fecha, autor, quién lo pidió y qué archivos tocó.
- La tabla de abajo es el índice.

## Reglas para quien agregue un cambio (personas o agentes, como Antigravity o Claude Code)

1. Crea un archivo nuevo con el número siguiente. **No edites los archivos anteriores**: son el historial.
2. Usa la misma cabecera que los demás y pon tu nombre en `autor`.
3. Agrega una línea en la tabla de abajo.
4. Haz un commit con el código y la entrada juntos, y menciona el número de entrada en el mensaje (por ejemplo `0004: …`).
5. Si cambias un endpoint o una clave de `config.json`, dilo en la sección «API y datos».
6. Antes de editar `app.html` o `server.py`, vuelve a leerlos: puede que otro agente los haya cambiado hace poco.

## Índice

| # | Versión | Fecha | Autor | Cambio |
| --- | --- | --- | --- | --- |
| 0001 | 0.1.0 | 2026-12-19 | Claude Code (Claude Opus 5.5) | [Menos texto en pantalla](0001-2026-12-19-texto-minimalista.md) |
| 0002 | 0.2.0 | 2026-12-19 | Claude Code (Claude Opus 5.5) | [Marcar archivos como enviados](0002-2026-12-19-marcar-enviados.md) |
| 0003 | 0.3.0 | 2026-12-19 | Claude Code (Claude Opus 5.5) | [Biblioteca unificada y ventana «+» para soltar .pkg](0003-2026-12-19-biblioteca-unificada.md) |
| 0004 | 0.3.1 | 2026-12-19 | Claude Code (Claude Opus 5.5) | [Git y notas para Gemini](0004-2026-12-19-notas-gemini-y-git.md) |
| 0005 | 0.4.0 | 2026-12-19 | Claude Code (Claude Opus 5.5) | [Borrar del PC sin perderlo de la biblioteca; completados que salen solos](0005-2026-12-19-borrar-y-completados.md) |
| 0006 | 0.4.1 | 2026-12-19 | Claude Code (Claude Opus 5.5) | [Los no enviados que se borran no quedan en la lista](0006-2026-12-19-borrados-sin-rastro.md) |
| 0007 | 0.4.2 | 2026-12-26 | Antigravity (Gemini) | [Preparación para repositorio público en GitHub](0007-2026-12-26-publicacion-github.md) |

Hay cambios de Antigravity que no están en esta tabla (por ejemplo, el diagnóstico de la PS4 con `diagnose_ps4`, el aviso `diagBanner` y el endpoint `/api/ps4/diagnose`). Si Antigravity los documenta, deberían ir como entradas nuevas con su propio autor.
