# Manual de referencia

Comandos, configuración y detalle de cada subsistema. Para empezar, consulta el [README](../README.md) y la [guía de uso](USO.md).

> Proyecto finalizado: este manual describe el estado del código en su cierre (diciembre de 2026). Los nombres de modelos, cuotas y CLIs de terceros pueden haber cambiado.

## Comandos

| Comando | Qué hace |
|---|---|
| `init` | crea `.env`, el workspace, `state/` y `logs/` |
| `doctor` | comprueba los proveedores de cada rol, RTK, la capa de conocimiento y la planificación |
| `plan "<objetivo>" \| -f archivo` | solo genera el roadmap en `workspace/project/.project/` |
| `run ["<objetivo>" \| -f archivo] [--no-plan] [--mode M] [--max-iterations N]` | planifica y ejecuta; sin objetivo, ejecuta el plan guardado |
| `status` | estado de la ejecución, las fases y las últimas iteraciones |
| `resume [--max-iterations N]` | continúa la última ejecución (tras stop, error, cuota agotada o fase fallida) |
| `stop` | pide al bucle que pare antes de la siguiente iteración |
| `test [-v]` | detecta y ejecuta los tests del workspace |
| `review [--goal G]` | revisa el diff actual con el Reviewer |
| `graph ["pregunta"] [--budget N]` | actualiza el índice estructural y responde preguntas sobre el código |
| `logs [system\|agents\|commands\|tests\|review\|git] [-n N]` | muestra los últimos eventos |
| `ui [--port 8765] [--no-browser]` | abre la interfaz web local |
| `projects [list\|new NOMBRE [--path DIR]\|remove NOMBRE]` | gestiona proyectos (con `--project NOMBRE` en cualquier comando) |
| `mcp` | servidor MCP por stdio para Claude Code, Gemini CLI u otros clientes |
| `metrics [--json]` | métricas de uso y calidad |
| `sandbox [status\|build]` | estado del sandbox, o construye la imagen Docker |

## Configuración

Todo está en `.env` (consulta [`.env.example`](../.env.example)). Cada rol (`PLANNER`, `DEVELOPER`, `REVIEWER`, `SECURITY`) tiene tres variables:

| Variable | Ejemplo | Significado |
|---|---|---|
| `<ROL>_PROVIDER` | `gemini` | proveedor principal |
| `<ROL>_MODEL` | *(nombre del modelo)* | modelo en ese proveedor |
| `<ROL>_FALLBACK` | `groq:<modelo>,ollama:qwen2.5-coder:7b` | alternativas en orden |

El fallback **solo** se activa por fallos de infraestructura (límite 429, caída o falta de clave), nunca porque la respuesta fuese mala. `logs/agents.log` registra qué proveedor y modelo respondieron de verdad.

### Proveedores

| Nombre | Tipo | Configuración |
|---|---|---|
| `claude_cli` | CLI oficial de Claude Code, usa tu suscripción | `claude` instalado y con la sesión iniciada |
| `gemini_cli` | CLI oficial de Gemini, usa tu cuenta de Google | `gemini` instalado y con la sesión iniciada |
| `ollama` | local, nativo | `OLLAMA_BASE_URL`, `OLLAMA_NUM_CTX` |
| `gemini`, `groq`, `cerebras`, `openrouter`, `mistral`, `github` | API compatible con OpenAI (capa gratuita) | `<PREFIJO>_API_KEY` |
| `9router`, `litellm`, `lmstudio` | router o servidor local compatible con OpenAI | `ROUTER_*`, `LITELLM_*`, `LMSTUDIO_*` |
| cualquier nombre `X` | endpoint compatible con OpenAI propio | `X_BASE_URL`, `X_API_KEY` |

**Claude CLI:**

- Se lanza con **todas sus herramientas desactivadas**, así que solo devuelve texto; los cambios y los comandos siguen pasando por la política de AI Project Lab.
- Se elimina `ANTHROPIC_API_KEY` de su entorno para que consuma tu plan y no la API de pago.
- No extraigas el token de la suscripción para usarlo en routers: va contra las condiciones de uso de Anthropic.

**Reparto orientado a minimizar el coste:**

- Planner y Reviewer: `claude_cli` (pocas llamadas, mucho valor).
- Developer: una capa gratuita (por ejemplo Gemini).
- Fallbacks: otra capa gratuita y, al final, `ollama`.

## Planificación, conocimiento y RTK

### Planificación (conceptos de GSD) — `GSD_ENABLED=true`

El **Planner** convierte el objetivo en:

- requisitos numerados (`REQ-01`...);
- de 1 a 8 fases pequeñas y testeables, cada una con criterios de aceptación y tareas;
- riesgos y supuestos.

Todo se guarda en el propio proyecto:

```text
workspace/project/.project/
├── STATE.md          # progreso actual (se actualiza en cada fase)
├── REQUIREMENTS.md
├── ROADMAP.md
├── CONTEXT.md        # qué existía cuando se planificó
├── roadmap.json      # fuente de verdad legible por máquina (editable entre plan y run)
└── phases/01-.../
    ├── PLAN.md
    ├── RESEARCH.md   # archivos probablemente afectados + contexto estructural
    └── VERIFICATION.md
```

Cómo se ejecuta cada fase:

- Cada fase se desarrolla, se prueba y se revisa por separado. El Reviewer solo ve **el diff de esa fase**, así que su contexto es más pequeño.
- Una fase aprobada genera `VERIFICATION.md` y un commit `ai-lab: complete phase NN-...`.
- Cada fase admite `MAX_PHASE_RETRIES` rechazos, y `MAX_ITERATIONS` es el tope global.
- `.project/` lo escribe solo el orquestador: los agentes no pueden modificarlo.

GSD **no** es un segundo orquestador. Sus conceptos (goal, requisitos, roadmap, fase, plan, research, verification, state) están implementados de forma nativa en `ai_lab/planning/`, y el orquestador sigue siendo la autoridad central.

Si no hay `PLANNER_PROVIDER` o usas `--no-plan`, el objetivo se ejecuta como una sola fase.

### Conocimiento estructural — Graphify o repo map

Antes de cada iteración se actualiza el índice del workspace y se consulta con la fase actual. El resultado entra en el contexto del Developer y **prioriza qué archivos se le muestran**.

- Con **Graphify** instalado (`GRAPHIFY_ENABLED=true`): usa `graphify update --no-cluster` y `graphify query`. Es la vía sin LLM, y se ejecuta con el entorno depurado, así que nunca recibe tus API keys.
- Sin Graphify: un **repo map nativo** (símbolos e imports de Python con `ast`, y de JS/TS y otros lenguajes con expresiones regulares).
- Graphify no es la fuente de verdad: esa sigue siendo archivos + git + tests. Si falla, se continúa sin contexto extra, salvo que `GRAPHIFY_REQUIRED=true`.

### RTK — compresión de la salida de comandos

Con `RTK_ENABLED=true` y `rtk` instalado, el `TerminalExecutor` pide a RTK su reescritura (`rtk rewrite`) y ejecuta, por ejemplo, `rtk pytest -q` en lugar de `python -m pytest -q`.

- La salida de tests, git o linters llega a los modelos comprimida.
- La reescritura **solo se acepta** si es un filtro puro de la misma herramienta con los mismos argumentos. La política de comandos siempre juzga el comando original.
- Los códigos de salida se conservan.
- Sin RTK se ejecuta normal, salvo que `RTK_REQUIRED=true`.

## Seguridad, skills y verificación

### Seguridad — `SECURITY_REVIEW=phase`

Cuando el Reviewer aprueba una fase, antes de darla por buena pasa una **puerta de seguridad**:

1. **Escáner estático** (determinista, sin LLM, gratis). Busca secretos o tokens expuestos, credenciales en el código, `shell=True`, `os.system`, `eval`/`exec`, `pickle`, `yaml.load`, SQL construido con strings, TLS desactivado, hashes rápidos para contraseñas, `innerHTML`, `chmod 777` y CORS abierto con credenciales. En tests y documentación los hallazgos se rebajan a `low`, así que nunca bloquean.
2. **Agente Security** (opcional, `SECURITY_PROVIDER`). Audita el diff de la fase. **Cada hallazgo debe citar código literal del diff**; si no, se descarta automáticamente, de modo que no puede inventar vulnerabilidades.

Un hallazgo `critical` o `high` **bloquea la fase** y vuelve al Developer con la evidencia y la corrección sugerida. Si el agente Security falla (por ejemplo, por cuota), se sigue solo con el escáner, salvo `SECURITY_REQUIRED=true`.

### Skills — `skills/`

Son pautas **independientes del modelo** que se inyectan solo cuando son relevantes, según palabras clave del objetivo, la fase y los problemas, o las extensiones de los archivos.

Incluidas: `tdd`, `python-testing`, `secure-coding`, `api-design`, `fastapi`, `react`, `sql-databases`, `systematic-debugging`, `modular-design` y `documentation`. Puedes añadir las tuyas; el formato está en [skills/README.md](../skills/README.md).

### Everything Claude Code — `ECC_ENABLED=true`

Si tienes ECC instalado como plugin de Claude Code, se detecta solo. Aporta dos cosas:

- **Skills**: cada skill nativa con `ecc: <nombre>` se amplía con el `SKILL.md` de ECC (`ECC_SKILLS=append`) o se sustituye por él (`prefer`).
- **Reglas por lenguaje**: las reglas de ECC de los lenguajes presentes en el proyecto (`rules/python/*.md`, `rules/typescript/*.md`...).

Sin ECC, todo sigue funcionando solo con las skills nativas.

### Gemini CLI — `gemini_cli`

Es un proveedor más, igual que `claude_cli`: usa tu cuenta de Google con sesión iniciada (capa gratuita, sin API key). Solo devuelve texto: se ejecuta en un directorio temporal vacío, recibe el system prompt vía `GEMINI_SYSTEM_MD` y el prompt por stdin.

Para instalarlo:

```bash
npm install -g @google/gemini-cli
```

### Verificación avanzada

- **Criterios de aceptación con evidencia:** el Reviewer evalúa cada criterio de la fase (`met` + evidencia). Un criterio no cumplido bloquea la aprobación y aparece en `VERIFICATION.md`.
- **Lint y typecheck:** `ruff`, `mypy`, `tsc` y `eslint`, cuando están instalados y configurados. Informan por defecto; con `CHECKS_BLOCKING=true`, bloquean.
- **Verificación final:** al terminar se vuelven a ejecutar los tests y los checks, se escanea todo el proyecto y se genera **`.project/REPORT.md`** con la checklist de *Definition of Done*, las fases, los modelos usados, la seguridad y los commits.

## Varios proyectos, MCP, métricas y sandbox

### Varios proyectos, en paralelo

Cada proyecto tiene su propio código, plan, estado y logs. El proyecto por defecto (`project`) conserva la estructura original, y los demás se guardan así:

- el código en `workspace/<nombre>`;
- el estado en `state/projects/<nombre>`;
- los logs en `logs/projects/<nombre>`.

Crea un proyecto nuevo:

```bash
python -m ai_lab projects new tienda
```

Registra un repositorio que ya tengas (nunca se borra nada):

```bash
python -m ai_lab projects new mi-app --path C:/ruta/mi-app
```

Lista los proyectos:

```bash
python -m ai_lab projects
```

Trabaja en uno concreto con `--project`:

```bash
python -m ai_lab --project tienda run -f objetivo.md
```

En la interfaz web hay un **selector de proyecto** y un botón «+ Nuevo». Cada proyecto tiene su propio gestor de ejecución, así que **varios proyectos pueden trabajar a la vez**.

### Servidor MCP: dar prompts desde Claude Code o Gemini CLI

`ai-lab mcp` expone AI Project Lab como servidor MCP local por **stdio** (sin transporte HTTP ni autenticación: lo usa quien lanza el proceso). Herramientas:

| Grupo | Herramientas | Disponibilidad |
|---|---|---|
| Lectura | `list_projects`, `get_status` (logs incrementales), `get_report`, `list_files`, `read_file`, `ask_code`, `get_metrics` | siempre |
| Efectos o coste | `create_project`, `start_run` (planificar, ejecutar o ejecutar un plan guardado; en segundo plano), `approve`, `stop`, `resume` | solo con `--allow-runs` o `MCP_SERVER_ALLOW_RUNS=true` |

Garantías:

- **Solo lectura por defecto:** sin el opt-in, las herramientas con efectos no se listan y, si se llaman, devuelven error. Así un cliente conectado no puede gastar cuota de los proveedores ni aprobar comandos.
- **Redacción de toda la salida** (resultados, errores, progreso): los ficheros y logs pueden contener secretos que el bloqueo de ficheros protegidos (`.env`, claves...) no detecta.
- `read_file` y `get_report` pasan por la guarda del workspace: nada fuera de él, tampoco a través de symlinks.
- `approve` solo acepta un booleano JSON (`"false"` es un error, nunca una aprobación).

Regístralo **una vez** en Claude Code (sustituye la ruta por la de tu copia del repositorio; añade `--allow-runs` solo si quieres lanzar ejecuciones desde el cliente):

```bash
claude mcp add ai-project-lab --scope user -- python -m ai_lab mcp --home "/ruta/a/ai-project-lab"
```

En Gemini CLI, añade esto a `~/.gemini/settings.json`:

```json
{ "mcpServers": { "ai-project-lab": { "command": "python",
    "args": ["-m", "ai_lab", "mcp", "--home", "/ruta/a/ai-project-lab"] } } }
```

Después, en el chat (con el servidor registrado con `--allow-runs`): *«Con ai-project-lab, crea el proyecto tienda y pon en marcha: una API FastAPI de productos con tests. Avísame del progreso.»* En solo lectura: *«Con ai-project-lab, enséñame el informe y los ficheros del proyecto tienda.»*

Las ejecuciones corren dentro del proceso MCP: si cierras el cliente se detienen, y se retoman con `resume`.

### Métricas

```bash
python -m ai_lab metrics
```

`--json` da la salida en JSON. También están en la pestaña **Métricas** de la interfaz y en la herramienta MCP `get_metrics`.

Se calculan a partir de los logs y del historial:

- éxito de las ejecuciones y aprobación de fases a la primera;
- iteraciones por fase;
- por proveedor y modelo: llamadas, fallos, latencia, uso de fallback y tokens (incluida la caché);
- comandos (con RTK, rechazados, preguntados) y seguridad.

### Sandbox en contenedor (opcional) — `SANDBOX_BACKEND=docker`

**Alcance:** AI Project Lab se ejecuta en el host; Docker solo aísla, de forma opcional, los comandos y tests que ejecutan los agentes. La aplicación no está contenerizada (las CLIs de Claude y Gemini, RTK, Graphify y Ollama siguen en el host).

Cada comando se ejecuta en un contenedor desechable con estas restricciones:

- **solo ve el workspace** (montado en `/workspace`), y dentro de él:
  - `.git` está montado en **solo lectura**: el código del contenedor no puede instalar hooks ni configuración que luego ejecutaría el git del host;
  - los ficheros y carpetas secretos (`.env`, claves, `credentials`, `.npmrc`...) se tapan con un marcador vacío de solo lectura (no se buscan dentro de dependencias como `node_modules` o `.venv`);
  - si `.git` o un fichero secreto es un enlace (symlink o junction), el comando no se ejecuta: tapar el enlace dejaría accesible su destino;
- **sin red** (salvo `NETWORK_ENABLED=true`);
- **sistema de ficheros raíz de solo lectura** (`--read-only`) con un `tmpfs` en `/tmp` (también `HOME`); `SANDBOX_READ_ONLY_ROOT=false` lo desactiva para imágenes propias que lo necesiten;
- **usuario sin privilegios** también con imágenes propias: en Linux y macOS, el uid:gid de quien ejecuta el lab; en Windows (o si el lab corre como root), `1000:1000`. `SANDBOX_USER` lo cambia; solo admite un uid numérico distinto de 0;
- límites de CPU, memoria y procesos, `--cap-drop ALL`, `no-new-privileges` e `--init`;
- ninguna API key del host.

La imagen está fijada para que sea reproducible: Python 3.12.15 sobre Debian bookworm por tag y digest, y pytest, ruff y mypy con versión exacta. Lo que se instala con `pip install` dentro de un contenedor no persiste (cada comando usa uno nuevo); los cambios en el workspace sí.

Requiere Docker Desktop. Para construir la imagen (Python + pytest/ruff/mypy + Node):

```bash
python -m ai_lab sandbox build
```

El modo por defecto sigue siendo `process`. RTK no se aplica dentro del contenedor. Estado de la validación con Docker real: [DOCKER_VALIDATION.md](DOCKER_VALIDATION.md).

## Motor de evaluación y auditoría de dependencias

- **Auditoría y línea base** (`docs/AUDIT.md`): tests, cobertura, `doctor`, contadores de lint y typecheck, y tamaño del contexto que recibe cada agente. Se reproduce con `python scripts/context_baseline.py --project NOMBRE`.
- **EvaluationEngine** (`ai_lab/evaluation/`):
  - cada comprobación (`requirements`, `tests`, `lint`, `typecheck`, `review`, `security`, `git`, `verification`) da `PASS | FAIL | SKIPPED | UNAVAILABLE`, y `SKIPPED` nunca cuenta como `PASS`;
  - con `EVALUATION_ENGINE_ENABLED=false` (defecto) funciona en **modo sombra**: el informe se guarda en el estado de la fase y en `VERIFICATION.md` y se ve en `status`, en la interfaz (columna Evaluación) y en MCP, pero decide el evaluador clásico;
  - con `true`, decide el motor. Bloqueantes configurables con `EVAL_BLOCKING` y `EVAL_ALLOW_UNVERIFIED`.
- **Auditoría de dependencias y 4 fuentes de seguridad**: `static`, `secrets`, `dependencies` (pip-audit / npm audit, con línea base de preexistentes) y `ai`. Consulta [SECURITY.md](../SECURITY.md).

## Herramientas y contexto controlado

- **Redacción de secretos** en todo lo que ven los agentes: diffs del Reviewer y del agente Security, resultados de herramientas y evidencias del escáner. Los valores se sustituyen por `[REDACTED]` y se avisa al modelo de que hubo redacción.
- **Tool System** (`ai_lab/tools/`):
  - Herramientas de solo lectura: `read_file`, `list_files`, `search`, `find_symbol`, `git_status`, `git_diff`, `git_log`, `graph_query`, `graph_path`, `read_project_state` y `read_phase`.
  - `run_tests` es privilegiada: se aprueba con `TOOL_AUTO_APPROVE` o preguntándote en modo `interactive`; si no, se deniega.
  - Toda salida llega al modelo marcada como **datos no confiables**.
  - El protocolo es propio (JSON `{"tool": ..., "arguments": ...}`), así que no depende del proveedor y funciona con Claude CLI, Gemini u Ollama.
- **`CONTEXT_MODE=hybrid`** (opcional; `legacy` sigue siendo el defecto): el Developer recibe un contexto inicial pequeño y pide lo que necesita. La mejora se mide con `python scripts/context_baseline.py --project NOMBRE --context-mode hybrid`.
- **Presupuesto de contexto**:
  - `MAX_CONTEXT_TOKENS` (tokens **estimados** = caracteres / `CHARS_PER_TOKEN`), `MAX_CONTEXT_FILES`, `MAX_FILE_SIZE` y `MAX_TOOL_CALLS`;
  - se recorta por prioridad (objetivo > requisitos > fase > fallos > review > archivos > grafo > reglas > documentación) y **siempre se registra lo omitido**.
- **Métricas por ejecución de agente** (evento `context_usage` en `logs/agents.log`): `context_chars`, `estimated_context_tokens`, `files_loaded`, `tool_calls` y, cuando el proveedor los da, `provider_tokens` reales.
- **Regresión**: `python scripts/check.py` (tests + lint/typecheck, que no pueden crecer respecto a la línea base).

## Patches, sandbox Docker y cliente MCP

- **Ningún secreto en el historial de git:** antes de cada checkpoint se escanea lo que va a commitearse. Si hay un secreto, el commit se retiene y se registra (`checkpoint_withheld`), aunque la fase se bloquee después.
- **Edición por patches** (`PATCH_EDITING_ENABLED=false` por defecto):
  - bloques buscar/reemplazar con el sha256 del archivo que vio el modelo, aplicados todo o nada;
  - se rechazan si el archivo cambió o si el bloque es ambiguo, con un reintento y después error visible;
  - un checkpoint por iteración antes de la primera modificación; `python -m ai_lab rollback` vuelve a él sin tocar el historial.
- **Docker:** VALIDADO con Docker real (Docker Desktop + WSL 2 en Windows, 2026-10-06: los 9 tests reales pasan). Consulta [DOCKER_VALIDATION.md](DOCKER_VALIDATION.md). Los tests reales llevan `@pytest.mark.docker` y se saltan solos sin Docker. Los contenedores tienen nombre y se matan con `docker kill` al agotarse el tiempo.
- **Cliente MCP** (`MCP_CLIENT_ENABLED=false` por defecto, opt-in): usa servidores MCP externos por stdio (`mcp_servers.json`) como herramientas **solo del Developer**, y solo cuando tiene herramientas activas (`CONTEXT_MODE=hybrid` o `TOOL_CALLING_ENABLED=true`). Planner, Reviewer y Security no las reciben.
  - Solo se ofrecen las herramientas de la allowlist (`allow`).
  - Son privilegiadas salvo las de `read_only`, que es una declaración de confianza sobre la herramienta externa, no algo que el lab pueda comprobar.
  - En los modos `dry-run` y `safe`, las privilegiadas se deniegan siempre, aunque estén en `TOOL_AUTO_APPROVE`: actúan fuera de la guarda del workspace, la política de comandos y el sandbox.
  - El proceso del servidor recibe un entorno mínimo (rutas del sistema, locale); las API keys del host no se heredan. Si un servidor necesita una variable, se lista su **nombre** en `env`.
  - Cada petición tiene un plazo absoluto (`timeout`). La salida se redacta y se marca como no confiable.
  - Un servidor caído no rompe nada. Al terminar la ejecución, el servidor (con sus procesos hijos) se cierra.

## Modos (`MODE` o `--mode`)

| Modo | Comportamiento |
|---|---|
| `interactive` (por defecto) | pregunta antes de los comandos que la política marca como ASK |
| `autonomous` | ejecuta lo permitido y **rechaza** lo que pediría confirmación |
| `safe` | todo lo que sería ASK pasa a DENY |
| `debug` | como `interactive`, pero los logs no se recortan |
| `dry-run` | planifica y muestra lo que el Developer haría en la fase 1, sin escribir nada |

## Commits (`AUTO_COMMIT_MODE`)

| Modo | Cuándo se hace commit |
|---|---|
| `checkpoint` (por defecto) | tras cada iteración con tests verdes y al completar cada fase |
| `iteration` | tras cada iteración, aunque fallen los tests |
| `final` | solo al completar cada fase |
| `disabled` | nunca |

Los commits se hacen solo en `workspace/project/`. Nunca se hace push, reset ni se reescribe el historial.

## Seguridad

Consulta [SECURITY.md](../SECURITY.md). En resumen:

- Las rutas se validan con `resolve()` + `is_relative_to()`.
- Los archivos secretos no se escriben, no se envían al modelo y no se commitean.
- Los comandos se ejecutan sin shell, con una política ALLOW/DENY/ASK y un entorno sin API keys.
- Los logs se redactan.
- `.project/` y `graphify-out/` están reservados al orquestador.

## Troubleshooting

| Problema | Solución |
|---|---|
| `ai-lab` no se reconoce | usa `python -m ai_lab`, o añade la carpeta `Scripts` de Python al PATH |
| `<ROL>_PROVIDER is not configured` | rellena el rol en `.env` (sin Planner se usa una sola fase) |
| `missing API key` | define `<PREFIJO>_API_KEY` (por ejemplo `GEMINI_API_KEY`) |
| `claude_cli: not found` | instala Claude Code y ejecuta `claude` una vez para iniciar sesión |
| `claude_cli: usage limit` | se alcanzó el límite del plan; se usará el fallback, o `resume` más tarde |
| `phase ... not approved after N iteration(s)` | revisa `status` y `logs review`; aclara el objetivo o sube `MAX_PHASE_RETRIES`, y luego `resume` |
| Ollama no responde | `ollama pull <modelo>` y comprueba `OLLAMA_BASE_URL` |
| Un comando se rechaza en modo `autonomous` | es ASK en la política: usa `interactive`, o `NETWORK_ENABLED=true` para instalar dependencias |
