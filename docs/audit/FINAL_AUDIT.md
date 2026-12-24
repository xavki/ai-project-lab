# AI Project Lab — Auditoría final

- **Fecha:** 2026-12-20
- **Commit auditado:** `b7932b5` (HEAD de `master` y de `product/phase0-1-premium-docker`), más 7 archivos modificados sin commit.
- **Alcance:** auditoría de cierre. No se ha corregido ni refactorizado código y no se han llamado APIs de pago.
- **Etiquetas:** **[V]** = verificado con un comando o leyendo el archivo; **[S]** = suposición.

## 1. Qué es

Orquestador de agentes de IA para desarrollo de software, independiente del proveedor. Funciona así:

1. A partir de un objetivo, el Planner genera fases y criterios en `.project/`.
2. Para cada fase ejecuta: Developer → tests (con RTK) → checkpoint git → Reviewer → puerta de seguridad.

El diseño buscaba **no pagar**: suscripción de Claude por CLI, capas gratuitas (Gemini, Groq…), Ollama local y routers. El runtime solo usa la biblioteca estándar: `dependencies = []` **[V]**.

## 2. Arquitectura y tamaño [V]

- `ai_lab/`: 10.416 LOC en 77 archivos `.py`.
- `tests/`: unas 8.000 LOC en 53 archivos; 764 tests.
- Historial: 101 commits y 3 tags (`v0.5-etapas-abc`, `v0.5.1-entorno`, `v0.6-h`).

| Subpaquete | LOC | Notas |
|---|---|---|
| capabilities | 1662 | Capacidades auxiliares Ollama (desactivadas; H7 no las validó) |
| orchestrator | 1580 | `loop.py` tiene 1171 LOC y 60 funciones: concentra la complejidad |
| execution | 704 | workspace, command_policy, sandbox (process/Docker) |
| providers | 672 | claude_cli, gemini_cli, ollama, openai_compat, http, factory/ProviderChain |
| agents | 620 | Planner, Developer, Reviewer, Security |
| tools / ui / evaluation / security / planning | 608 / 487 / 435 / 418 / 366 | |
| resto | ~1.500 | integrations, vcs, skills, knowledge, validation, editing |
| módulos de primer nivel | — | cli 439, mcp_client 299, config 251, mcp_server 228, metrics 188, secret_guard 137, projects 116 |

**Puntos de entrada:**

- CLI `ai-lab` / `python -m ai_lab`, con 17–18 subcomandos: init, run, plan, resume, status, stop, test, review, graph, logs, doctor, projects, sandbox, rollback, metrics, mcp, ui.
- UI web local (`ai-lab ui`, puerto 8765).
- Servidor MCP por stdio, de solo lectura por defecto.

## 3. Funcionalidades

### Completadas y activas por defecto [V]

- Bucle Planner → Developer → tests → git → Reviewer → Security, con resume, stop, dry-run y rollback.
- Planificación por fases (conceptos GSD), Graphify o repo map, RTK, skills y ECC.
- Revisión de seguridad por fase: escáner estático más agente con evidencia obligatoria.
- Varios proyectos en paralelo, métricas, UI web y servidor MCP.
- Sandbox Docker endurecido, validado con 9/9 tests reales según `docs/DOCKER_VALIDATION.md`. Es opcional: el valor por defecto es `process`.

### Implementadas pero desactivadas por defecto (no se validaron para activarlas) [V]

- `EVALUATION_ENGINE_ENABLED`: solo en modo sombra.
- `PATCH_EDITING_ENABLED`, `TOOL_CALLING_ENABLED`, `MCP_CLIENT_ENABLED`, `MCP_SERVER_ALLOW_RUNS`, `NETWORK_ENABLED`.
- `CONTEXT_MODE=hybrid`.
- `OLLAMA_{RESEARCH,DEBUG,SECURITY_PRECHECK,SUMMARY}_ENABLED`: H7 no cumplió criterios.

### Incompleta: perfil `premium` (7 archivos, +179/−22) [V]

> **Actualización (2026-12-20, cierre):** este trabajo se conservó en la rama **local** `wip/premium-profile` (commit `df9f815`) y **no** está en `master`. Esa rama no se sube a GitHub; solo existe en local y en el backup.

El diff íntegro está en `docs/audit/UNCOMMITTED_WORK.diff`. Empieza a aplicar la recomendación de B3 («Claude Direct / Premium Simple») con tres cambios:

- variable `PROFILE` (`premium` por defecto, o `legacy`);
- `NoReviewAgent`;
- `resolve_claude()`, que detecta varias instalaciones del CLI de Claude.

Está **a medias**:

- **Rompe 10 tests.** Con `PROFILE=legacy` vuelven a pasar.
- **No tiene tests propios ni documentación.**
- **Empeora lint y tipos:** ruff +2 y mypy +1 respecto a la línea base.
- **Riesgo:** con el perfil `premium`, los tests del bucle intentan crear un `claude_cli` real. En esta máquina solo los frena el conflicto entre dos versiones instaladas del CLI (2.1.283 y 2.1.140) **[V]**. Con una sola instalación podrían consumir la suscripción **[S]**.

### Defectos y riesgos residuales conocidos

Documentados en `docs/AUDIT.md` y `docs/H8_HARDENING.md`, sin resolver **[S]**:

- **R8:** se pierde estado entre el Developer y los tests.
- **R9:** los trabajos de UI y MCP mueren con el proceso.
- **R14:** los logs no rotan.
- **Redacción de secretos:** funciona por patrones, así que se le escapan secretos con un nombre neutro.

## 4. Dependencias y deuda técnica [V]

- **Dependencias:**
  - Runtime: ninguna. Un análisis AST no encuentra imports de terceros.
  - `pip check`: sin problemas. Hay 41 paquetes instalados, todos de desarrollo.
  - El `.venv` usa Python 3.14.0.
- **ruff:**
  - HEAD: 69 avisos, igual que la línea base.
  - Árbol de trabajo: 71 (+2, por el trabajo sin commit).
  - Casi todo es estilo: I001, FURB167, PLW1510, F401.
- **mypy:**
  - HEAD: 60 errores, igual que la línea base.
  - Árbol de trabajo: 61.
  - Son sobre todo `union-attr` sobre `EventLog | None`.
- **Duplicación:**
  - `claude_cli.py` y `gemini_cli.py` repiten la estructura `_executable` / `generate` / `_parse`.
  - No hay otra duplicación relevante.
- **Deuda principal:** el monolito `orchestrator/loop.py`.
- **Residuos locales:** `bash.exe.stackdump`, `.mypy_cache`, `.ruff_cache`, `.pytest_cache` y `.coverage`. Todos están en `.gitignore` o se pueden regenerar.

## 5. Estado de Git [V]

**Estado final, tras el cierre:**

- `master` contiene el commit de archivo y el tag `archive/2026-12-20`.
- `wip/premium-profile` existe solo en local, con el perfil `premium`.
- Se eliminó `product/phase0-1-premium-docker`: no tenía commits exclusivos.
- El detalle está en [CLOSURE_REPORT](CLOSURE_REPORT.md).

La tabla siguiente muestra el estado **antes** del cierre:

| Elemento | Estado |
|---|---|
| Ramas locales | `master` y `product/phase0-1-premium-docker`, las dos en `b7932b5` (la segunda no tiene upstream) |
| Remoto | `origin` = `github.com/xavki/ai-project-lab` (**privado**); `master` sincronizado (0 por delante y 0 por detrás) |
| Cambios sin commit | 7 archivos modificados (el trabajo descrito en §3) |
| Sin seguimiento | `docs/audit/` (esta auditoría) |
| Stash | vacío |
| `git fsck --full` | sin errores; 39 objetos dangling (inofensivos); 2.039 objetos sueltos (3,21 MiB), sin empaquetar |

## 6. Objetivos originales frente a resultado

| Objetivo | Resultado |
|---|---|
| Orquestador multiagente funcional | **Cumplido técnicamente.** HEAD: 753 passed, 11 skipped |
| Equipo gratuito o barato que se acerque a la calidad de Claude | **No demostrado.** B1 NO-GO; B2 NO-GO (0 % de reducción de llamadas de pago); B3 UNCLEAR (N=6, Gemini Free con 429 en 4 de 6 tareas) |
| Capacidades auxiliares locales (Ollama) | **No validadas.** H7 no cumplió criterios |
| Utilidad práctica diaria | **Insuficiente.** La recomendación final de B3 es usar Claude directamente, sin orquestador |

## 7. Estado real

Es un producto técnicamente sólido, probado y con buenas defensas de seguridad. Pero su premisa de valor no se sostiene: orquestar proveedores gratuitos o baratos no mejoró ni abarató usar Claude directamente (B1, B2, B3). El último trabajo, sin commit, era el giro hacia «solo Claude», lo que equivale a vaciar de sentido el orquestador. Discontinuarlo es coherente con la evidencia que el propio proyecto generó.

Para el detalle, consulta los demás informes: [SECURITY_AUDIT](SECURITY_AUDIT.md), [INFRASTRUCTURE_CLEANUP](INFRASTRUCTURE_CLEANUP.md), [REUSABLE_COMPONENTS](REUSABLE_COMPONENTS.md) y [CLOSURE_REPORT](CLOSURE_REPORT.md).
