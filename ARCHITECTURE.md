# Arquitectura

```text
ai_lab/
├── cli.py                  # ai-lab <comando>
├── config.py               # .env + entorno → Settings, RoleConfig (proveedor/modelo/fallbacks)
├── errors.py               # jerarquía: infraestructura vs. fallos del código generado
├── observability.py        # EventLog JSONL por categoría, run_id
├── secret_guard.py         # patrones de archivos secretos + Redactor
├── providers/
│   ├── base.py             # AIProvider (interfaz), ProviderResponse
│   ├── openai_compat.py    # un adaptador para 9Router, LiteLLM, Groq, Gemini, OpenRouter...
│   ├── ollama.py           # Ollama nativo
│   ├── claude_cli.py       # Claude Code CLI (suscripción), sin herramientas
│   ├── gemini_cli.py       # Gemini CLI (cuenta Google), directorio vacío, GEMINI_SYSTEM_MD
│   └── factory.py          # ProviderFactory (registro) + ProviderChain (rol + fallbacks)
├── agents/
│   ├── base.py             # Agent, protocolo LLM, reintento ante formato inválido, reglas, extract_json
│   ├── planner.py          # objetivo → Roadmap (requisitos, fases, criterios, riesgos)
│   ├── security.py         # SecurityAgent: auditoría del diff; hallazgos sin evidencia literal se descartan
│   ├── developer.py        # bloques FILE/DELETE/COMMAND → DeveloperResult
│   └── reviewer.py         # JSON validado → ReviewResult
├── planning/
│   ├── roadmap.py          # Roadmap / Phase / Requirement (conceptos GSD), brief y overview
│   └── artifacts.py        # .project/: STATE, REQUIREMENTS, ROADMAP, CONTEXT, phases/*/PLAN|RESEARCH|VERIFICATION
├── knowledge/
│   ├── base.py             # KnowledgeProvider (refresh/query) → KnowledgeResult(text, files)
│   ├── repomap.py          # repo map nativo (ast + regex), alternativa sin dependencias
│   └── __init__.py         # create_knowledge: Graphify si está, repo map si no
├── integrations/
│   ├── graphify.py         # graphify update --no-cluster / query (sin LLM, entorno depurado)
│   ├── rtk.py              # RtkOptimizer: `rtk rewrite` validado + detección de fallos en su formato
│   └── claude/everything_claude_code.py  # lectura opcional de skills y reglas por lenguaje de ECC
├── skills/                 # SkillRegistry (frontmatter, selección por triggers) + Guidance (nativo ⊕ ECC)
├── security/
│   ├── scanner.py          # escáner estático determinista (secretos, APIs peligrosas) → Finding
│   ├── dependencies.py     # pip-audit / npm audit con línea base por fase
│   └── severity.py         # normalización de severidades
├── evaluation/             # EvaluationEngine: PASS / FAIL / SKIPPED / UNAVAILABLE por comprobación (modo sombra por defecto)
├── tools/                  # herramientas de solo lectura para el Developer y su protocolo (opcional)
├── editing/patches.py      # edición por bloques buscar/reemplazar con sha256 (opcional)
├── capabilities/           # capacidades auxiliares con Ollama (opcionales, desactivadas)
├── mcp_client.py           # cliente MCP por stdio para herramientas externas (opcional)
├── ui/                     # ai-lab ui: servidor HTTP stdlib, LabUI → ProjectView, RunManager por proyecto
├── mcp_server.py           # ai-lab mcp: JSON-RPC por stdio sobre la misma capa LabUI/ProjectView
├── projects.py             # proyectos: nombres, rutas (workspace/state/logs), registro de repos externos
├── metrics.py              # métricas derivadas de logs/*.log y state/history/*.json
├── execution/
│   ├── workspace.py        # guardián de rutas del workspace
│   ├── command_policy.py   # ALLOW / DENY / ASK
│   ├── sandbox.py          # Sandbox (proceso, por defecto) y DockerSandbox (contenedor desechable, sin red)
│   └── terminal.py         # política → confirmación → proceso (punto de enganche de RTK)
├── vcs/manager.py          # git: init, diff, checkpoint (sin push/reset)
├── validation/tests.py     # detección y ejecución de tests/lint (determinista, sin LLM)
└── orchestrator/
    ├── context.py          # ContextBuilder + Feedback
    ├── evaluator.py        # veredicto final
    ├── state.py            # runtime.json + history (escritura atómica), bandera STOP
    └── loop.py             # Orchestrator: el bucle
rules/                      # reglas globales en Markdown, inyectadas en el system prompt
```

## Decisiones

| Decisión | Motivo |
|---|---|
| Un único paquete `ai_lab/` en lugar de `core/`, `git/`... en la raíz | `git` o `core` como paquetes de nivel superior chocan con librerías de terceros. Se conserva la separación de responsabilidades por subpaquete. |
| `vcs/` en lugar de `git/` | Evita tapar el módulo `git` (GitPython). |
| Un `OpenAICompatibleProvider` genérico en lugar de `router.py` | 9Router, LiteLLM y las capas gratuitas hablan el mismo protocolo. Cambiar de router es editar `.env`. |
| Runtime solo con la librería estándar | Principio de no introducir dependencias si una abstracción interna basta. HTTP con `urllib` en `asyncio.to_thread`. |
| El Developer responde en bloques de texto, no en JSON | El código dentro de JSON obliga a escapar, y los modelos pequeños lo rompen a menudo. |
| El Reviewer responde en JSON | Salida corta y estructurada; se valida y se normaliza (severidades y categorías desconocidas). |
| Los tests no usan LLM | Deben ser reproducibles y no gastar cuota. |
| Reviewer solo con tests en verde | Ahorra la llamada más cara cuando ya se sabe que hay que corregir. |
| Agentes con carga perezosa | `ai-lab test` funciona sin ningún proveedor configurado. |
| Claude CLI con `--tools ""`, cwd temporal y system prompt en archivo | Solo texto, sin tocar el disco; los prompts multilínea rompen los shims `.cmd` de Windows. |
| Sin `[tool.pytest.ini_options]` en `pyproject.toml` | pytest dentro de `workspace/project` heredaría la configuración de este proyecto. |
| GSD como conceptos nativos (`planning/`), no como dependencia | El orquestador es la única autoridad. Los skills de GSD para Claude Code son interactivos y no sirven como motor; aquí el Roadmap es un dato que el orquestador ejecuta. |
| El Planner responde en JSON y cada fase tiene un id `NN-slug` | Da un orden estable, nombres de carpeta legibles y requisitos filtrados a los que existen. |
| `.project/` reservado al orquestador | Un agente no puede reescribir su propio plan ni sus verificaciones. |
| El Reviewer revisa el diff desde el inicio de la fase | Menos contexto, y no se re-litigan fases ya aprobadas. |
| `roadmap.json` es la fuente; los `.md` son vistas | El usuario puede editar el plan entre `plan` y `run`; los Markdown se regeneran. |
| Graphify solo por su vía sin LLM | Es determinista, no gasta cuota y no recibe claves (se ejecuta con el entorno del sandbox). |
| RTK vía `rtk rewrite`, validado | RTK decide qué comandos sabe filtrar (fuente única de verdad), pero solo se acepta un filtro puro de la misma herramienta con los mismos argumentos. La política siempre juzga el comando original. |
| La puerta de seguridad va después de la aprobación del Reviewer | No se gasta cuota auditando trabajo que de todos modos va a cambiar. |
| Seguridad en dos capas: escáner estático + agente | El escáner es determinista, gratis y sin falsos "creativos"; el agente aporta contexto. El agente debe citar código literal del diff: lo que no aparece se descarta. |
| Los hallazgos en tests y documentación bajan a `low` | Los datos de prueba no deben bloquear fases. |
| Skills = Markdown con frontmatter; ECC como implementación alternativa | Son independientes del modelo. ECC amplía o sustituye (`ECC_SKILLS`), pero nunca es una dependencia. |
| Las skills van en el system prompt por iteración, con presupuesto (`SKILLS_MAX_CHARS`) | Solo las relevantes (máximo 3), y las skills largas de ECC se recortan por secciones. |
| Criterios de aceptación evaluados por el Reviewer con evidencia | La aprobación se liga a los criterios de la fase, no solo a `approved`. |
| Lint/typecheck informativos por defecto | Muchos proyectos generados no los configuran; `CHECKS_BLOCKING=true` los convierte en puerta. |
| REPORT.md final con Definition of Done | Deja una verificación reproducible del estado final (tests, checks, escaneo completo, commits). |
| El proyecto por defecto conserva la estructura original | Las ejecuciones y workspaces existentes siguen siendo válidos sin migración. |
| Un RunManager por proyecto | El paralelismo se da entre proyectos. Dentro de un proyecto las fases son secuenciales por dependencia, y dos trabajos sobre el mismo workspace/git se pisarían. |
| Los repositorios externos se registran por ruta y nunca se borran | «Quitar» un proyecto solo lo olvida; AI Project Lab no elimina código del usuario. |
| MCP y la interfaz web comparten LabUI/ProjectView | Un único punto de acceso: misma validación y mismos guardianes, sin duplicar lógica. |
| MCP no bloqueante (`start_run` + `get_status` con `since`) | Una ejecución dura minutos y los clientes MCP tienen timeouts por llamada. |
| stdout del MCP reservado al protocolo | `sys.stdout` se redirige a stderr: ningún `print` puede corromper el canal JSON-RPC. |
| Métricas derivadas, no recolectadas | Cada número se puede rastrear hasta un evento de log o un archivo de historial. |
| Docker opcional, con `process` por defecto | Docker da aislamiento real, pero exige instalarlo. El sandbox es una interfaz (`prepare → argv, cwd, env`), así que se puede añadir otro backend (WSL2, VM, remoto) sin tocar el terminal. |
| Sin RTK dentro del contenedor | RTK es un binario del host; envolver el `docker run` filtraría la salida del cliente Docker, no la del comando. |
| La capa de conocimiento es tolerante a fallos | Si Graphify falla, se registra y se sigue sin contexto extra, salvo `GRAPHIFY_REQUIRED=true`. |

## Añadir un proveedor

```python
from ai_lab.providers import ProviderFactory
ProviderFactory.register("mi_proveedor", lambda name, settings: MiProveedor(...))
```

Los agentes no cambian: dependen del protocolo `LLM` (`generate(messages, system, json_mode)`).

## Estado y reproducibilidad

`state/runtime.json` (y una copia en `state/history/<run_id>.json`) guarda:

- objetivo, iteración y modo;
- el roadmap completo, con el estado de cada fase, el índice de la fase actual y su commit base;
- la capa de conocimiento y RTK usados;
- el commit base y el último commit;
- el feedback pendiente, que es lo que permite `resume`;
- para cada iteración: el proveedor y modelo usados, los archivos tocados, el resultado de los tests, la review, el veredicto y el commit;
- los errores tipados.

Junto con los logs y el historial git del workspace, basta para reconstruir una ejecución.
