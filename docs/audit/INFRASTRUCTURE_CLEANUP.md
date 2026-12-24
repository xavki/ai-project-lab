# AI Project Lab — Infraestructura y limpieza

- **Fecha:** 2026-12-20
- **Modo:** solo lectura. **No se ha detenido, borrado ni desactivado nada.**
- **Etiquetas:** **[V]** = verificado; **[S]** = suposición.

## Resumen

**No se ha encontrado ningún recurso de pago activo** **[V]**, ni ningún proceso, tarea programada o servicio del proyecto en ejecución permanente **[V]**.

Lo que es exclusivo del proyecto:

- 3 claves de API;
- el repo privado de GitHub;
- la carpeta local (152 MB);
- quizá una imagen Docker.

## Inventario

| Recurso | Exclusivo / Compartido | Coste actual | Coste potencial | Acción propuesta (requiere autorización) |
|---|---|---|---|---|
| `GEMINI_API_KEY` (`AQ.A…`) | **Exclusivo** [V] | 0 € [S] | Cobro por uso si el proyecto de Google tiene la facturación activada [S] | 1) Mirar en Google Cloud Console → Billing si ese proyecto tiene facturación. 2) Revocar la clave en AI Studio |
| `GEMINI_FREE_API_KEY` (`AQ.A…`) | **Exclusivo** [V] | 0 € (capa gratuita) [S] | Igual que la anterior | Revocar |
| `GROQ_API_KEY` (`gsk_…`) | **Exclusivo** [V] | 0 € (capa gratuita) [S] | Bajo | Revocar en console.groq.com |
| Repo GitHub `xavki/ai-project-lab` (privado, ~909 KB, último push 2026-10-08) | **Exclusivo** [V] | 0 € | 0 € | Archivar el repo en GitHub (reversible) **o** borrarlo. No hacer push sin autorización |
| GitHub Actions, webhooks, Pages, secrets | No existen [V] | 0 | 0 | Nada |
| Imagen Docker `ai-lab-sandbox:latest` | Exclusiva | 0 | 0 | **No existe** [V, 2026-12-20]. Tampoco su imagen base `python:3.12.15-slim-bookworm`. Docker Desktop se arrancó solo para comprobarlo y se volvió a parar, sin tocar su configuración. No hay nada que borrar |
| Docker Desktop / WSL2 | **Compartido** [V] | — | — | No tocar |
| Ollama (instalado, parado; modelos `qwen2.5-coder:7b`, `qwen2.5:7b`, `nomic-embed-text`, 9 GB) | **Compartido** con Atlas, Ordenar pc, yt, idiomas, mods… [V] | 0 | — | **No tocar** |
| Claude Code CLI y Gemini CLI (suscripción y cuenta personales) | **Compartido** [V] | Ya incluido en la suscripción | — | No tocar. **Nota:** hay 2 instalaciones de Claude CLI (2.1.283 por npm y 2.1.140 en `.local\bin`). Ordenarlas es tarea aparte, no de este cierre |
| Clave de API de Anthropic | No existe [V] | 0 | 0 | Nada |
| Variables de entorno de Windows con claves de proveedores | Ninguna [V] | 0 | 0 | Nada |
| Tareas programadas e inicio de Windows | Ninguna del proyecto [V] | 0 | 0 | Nada |
| Puertos locales 8765 (UI), 4000, 20128 y 11434 | Cerrados [V] | 0 | 0 | Nada |
| Procesos del proyecto | Ninguno a la hora del cierre [V]. Los `pytest` de esta auditoría ya terminaron | 0 | 0 | Nada |
| Bases de datos, dominios, subdominios, cloud y webhooks | No existen; solo URLs `localhost` y endpoints públicos de proveedores [V] | 0 | 0 | Nada |
| Servidores MCP | Ninguno configurado [V] | 0 | 0 | Nada |

## Disco local (152 MB)

| Parte | Tamaño | ¿Se regenera? | Propuesta |
|---|---|---|---|
| `.venv` | 127 MB | Sí | Se puede borrar (con autorización) |
| `.git` | 7,6 MB | — | Conservar |
| `.mypy_cache`, `.ruff_cache`, `.pytest_cache`, `.coverage` | ~6 MB | Sí | Se puede borrar |
| `docs/` (benchmarks incluidos) | 3,5 MB | No | Conservar |
| `workspace/`, `state/`, `logs/` | ~2,9 MB | No (datos de ejecución) | Conservar o borrar, a elección; no están en el backup sin credenciales |
| `bash.exe.stackdump` | 1 KB | — | Se puede borrar |

**Ejecutado el 2026-12-20, con autorización:** se eliminaron `.venv`, `.mypy_cache`, `.ruff_cache`, `.pytest_cache`, `.coverage`, `__pycache__/`, `ai_project_lab.egg-info` y `bash.exe.stackdump`. En total, 130.477.354 bytes (~124 MiB), medidos antes de borrar. Se conservan `.env` (hasta confirmar la revocación), `workspace/`, `state/`, `logs/` y `.git`.

## Checklist de desactivación externa (pendiente del usuario)

- [ ] Comprobar si el proyecto de Google asociado a `GEMINI_API_KEY` tiene la facturación activada.
- [ ] Revocar `GEMINI_API_KEY` y `GEMINI_FREE_API_KEY` en aistudio.google.com/apikey o en Cloud Console → Credentials.
- [ ] Revocar `GROQ_API_KEY` en console.groq.com/keys.
- [ ] Revisar las GitHub Apps instaladas en el repo (Settings → Integrations; no se pudo comprobar).
- [ ] Decidir qué hacer con el repo: subir el commit y el tag de archivo y luego **Archive repository**, o borrarlo.
- [x] Imagen Docker `ai-lab-sandbox`: no existe (comprobado el 2026-12-20).
- [x] `.venv` y cachés eliminados.
- [ ] Borrar el `.env` local cuando el usuario confirme la revocación de las claves.
