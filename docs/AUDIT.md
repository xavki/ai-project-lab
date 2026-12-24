# Auditoría de AI Project Lab — Etapa A1 (línea base v3)

Fecha: 2026-09-29 · Commit auditado: `ef62f47` · Rama única: `master` · Árbol de trabajo limpio.

Este documento es la **línea base** contra la que se comparan las etapas A, B y C de la continuación v3. No se modificó código para producirlo.

## 1. Línea base

### Tests

```text
$ python -m pytest tests
146 passed in 47.70s
```

| Archivo | Cubre |
|---|---|
| test_security.py | workspace (rutas, secretos), política de comandos, redacción, timeout del árbol de procesos |
| test_agents.py | parsers Developer/Reviewer, reintento por formato, evaluator |
| test_providers.py | config, factory, ProviderChain (fallback, descarte permanente, 5xx), Claude/Gemini CLI, OpenAI-compatible |
| test_loop.py | bucle e2e con LLM simulado, resume, dry-run, stop, git sin secretos, TestRunner |
| test_phase2.py | Planner, fases, .project/, repo map, Graphify real, RTK real |
| test_phase3.py | skills, ECC, escáner estático, agente Security (evidencia), criterios, checks, informe final, Gemini CLI |
| test_phase4.py | multiproyecto y paralelo, MCP (protocolo, stdio real), métricas, Docker (simulado) |
| test_ui.py | seguridad HTTP (token, Host, CSP), archivos, RunManager |

**Cobertura aproximada** (`coverage run --source=ai_lab -m pytest tests`): **79 %** (3650 sentencias, 780 sin cubrir).

- Las más bajas son `cli.py` 0 % y `__main__.py` 0 %: solo se ejecutan como subproceso en `test_mcp_over_real_stdio`, que `coverage` no sigue.
- Otras bajas: `providers/http.py` 32 %, `ollama.py` 47 %, `claude_cli.py` 56 %, `gemini_cli.py` 60 %. Son las rutas de red y subproceso reales.
- El núcleo está bien cubierto: `orchestrator/loop.py` 87 %, `evaluator.py` 100 %, `state.py` 100 %, `command_policy.py` 95 %, `workspace.py` 82 %.

### doctor

```text
AI Project Lab 0.1.0 | mode=interactive | workspace=...\workspace\project
git: ok | rtk: enabled (rtk.EXE) | knowledge: graphify | planning: on
skills: 9 native skills, ECC 2.2.2 (append) | security review: phase
sandbox: process (no isolation: commands run with your user's permissions)
  planner      claude_cli:(default) -> installed (2.1.283 (Claude Code))
  developer    gemini:gemini-3.8-flash -> reachable
    fallback   gemini:gemini-3.5-flash -> reachable
    fallback   gemini:gemini-flash-lite-latest -> reachable
    fallback   claude_cli:(default) -> installed
  reviewer     claude_cli:(default) -> installed
  security     gemini:gemini-3.5-flash -> reachable
```

### Lint y typecheck

Herramientas instaladas como dependencias de desarrollo para esta auditoría: `ruff 0.16.9` y `mypy 2.3.1`. No están instaladas: `pip-audit` (deliberadamente; se usa para probar el caso de herramienta ausente en A3). `npm 11.9.0` sí está disponible.

- **ruff** (`ruff check ai_lab tests`): **69 avisos**, 49 corregibles automáticamente. Casi todos son de estilo: imports sin usar u ordenados, `noqa` sobrantes, f-strings sin variables, `subprocess.run` sin `check`. Ninguno es un fallo funcional. Las reglas activas vienen de la configuración de ruff del usuario; el proyecto no define `[tool.ruff]`.
- **mypy** (`mypy ai_lab --ignore-missing-imports`): **60 errores** en 16 archivos:
  - 34 `union-attr`: acceso a `EventLog | None` o `ProjectView | None` que en tiempo de ejecución siempre está inicializado tras `prepare()`;
  - 14 `arg-type`;
  - 4 `list-item`;
  - 3 `assignment`;
  - 5 otros.

  Ninguno se ha reproducido como fallo en ejecución.

**Regla de regresión adoptada:** las etapas siguientes no pueden aumentar estos contadores (69 ruff / 60 mypy). El código nuevo debe entrar sin avisos.

### Contexto por agente (línea base de eficiencia)

Medido con `scripts/context_baseline.py`, que reconstruye el prompt exacto (system + mensaje) de cada agente para un proyecto real, con un LLM de captura que no llama a ningún modelo. `estimated_context_tokens = caracteres / 4` es una **estimación**, no los tokens reales del proveedor.

| Agente | `project` (12 archivos) | `projecto_prueba` (55 archivos, fase 4) |
|---|---|---|
| Planner | 8.483 car. · ~2.121 tok. est. | 8.777 car. · ~2.194 tok. est. |
| Developer | 27.138 car. · ~6.784 tok. est. | **75.075 car. · ~18.769 tok. est.** |
| Reviewer | 41.098 car. · ~10.274 tok. est. | 61.029 car. · ~15.257 tok. est. |
| Security | 31.337 car. · ~7.834 tok. est. | 53.045 car. · ~13.261 tok. est. |

Cómo se reparte en el Developer del proyecto grande:

- **system prompt: 15.006 caracteres** (reglas + skills + reglas ECC);
- **mensaje: 60.069 caracteres**, el tope de `MAX_CONTEXT_CHARS`. El ContextBuilder empuja contenido de archivos hasta llenar el presupuesto.

En el Reviewer, el diff de fase (42.068 caracteres) se recorta a 40.000.

Referencia de tokens reales: `ai-lab metrics` registra, para Claude en `project`, 34.318 tokens de entrada y 7.609 de salida en 4 llamadas.

## 2. Mapa de componentes

**Puntos de entrada:**

| Entrada | Dónde |
|---|---|
| CLI | `ai_lab/cli.py:main` (`python -m ai_lab …`) |
| Web UI | `ai_lab/ui/server.py:serve`, que usa `LabUI` → `ProjectView` → `RunManager` (un hilo por proyecto) |
| MCP Server | `ai_lab/mcp_server.py:serve_stdio`, que reutiliza `LabUI`/`ProjectView` |

**Flujo principal:** `Orchestrator` (`orchestrator/loop.py`)

1. `plan()` → `PlannerAgent` → `Roadmap` → `.project/` (`ProjectArtifacts`)
2. `_execute()` → para cada fase, `_run_phase()`:
   1. `_query_knowledge()`: `KnowledgeProvider` (Graphify | RepoMap)
   2. `ContextBuilder.build()`: contexto *push* con presupuesto de caracteres
   3. `_apply_guidance()`: `Guidance` (skills + ECC)
   4. `DeveloperAgent.run()` → `_apply()`: `Workspace.write_file` + `TerminalExecutor.run`
   5. `TestRunner.run()` (+ `run_checks`)
   6. `GitManager.checkpoint()`
   7. `ReviewerAgent.run()`
   8. `evaluate()`: decisión booleana (orchestrator/evaluator.py)
   9. `_security_gate()`: `SecurityScanner` + `SecurityAgent`
3. `_final_report()` → `REPORT.md`

**Interfaces clave** (puntos de extensión):

| Interfaz | Contrato | Implementaciones |
|---|---|---|
| `AIProvider.generate(messages, model, system, tools, json_mode)` | `ProviderResponse` | ClaudeCLI, GeminiCLI, OpenAICompatible, Ollama |
| `ProviderChain.generate(messages, system, json_mode)` (protocolo `LLM`) | lo que ven los agentes | fallback, descarte permanente |
| `Agent.run(context)` + `_ask()` | parseo con 1 reintento | Planner, Developer, Reviewer, Security |
| `KnowledgeProvider.refresh()/query()` | `KnowledgeResult(text, files)` | GraphifyKnowledge, RepoMap |
| `Sandbox.prepare(argv, workspace)` | `(argv, cwd, env)` | Sandbox (proceso), DockerSandbox |
| `TerminalExecutor.run(command)` | política → RTK → sandbox → `run_process_tree` | — |
| `StateStore.save/load` | `RunState` JSON atómico | — |
| `EventLog.event(category, action, …)` | JSONL redactado | — |

**Dependencias:**

- Runtime: solo la librería estándar.
- Externas opcionales, detectadas en ejecución: `git` (obligatoria), `rtk`, `graphify`, `claude`, `gemini`, `docker`, `ruff`/`mypy`/`tsc`/`eslint` en los proyectos generados, y ECC (plugin de Claude Code).

## 3. Riesgos y deuda técnica

| # | Riesgo / deuda | Severidad | Dónde | Etapa que lo aborda |
|---|---|---|---|---|
| R1 | **Los diffs que reciben el Reviewer y el agente Security no pasan por la redacción de secretos.** Los archivos protegidos se excluyen del stage, pero una clave escrita en código fuente llegaría al modelo. `Redactor` solo se aplica a logs y a la salida de comandos. | Alta | `vcs/manager.py:diff`, `loop.py` | B1 (git tools con redacción); mitigación parcial posible antes |
| R2 | **El contenido de archivos, Graphify y la salida de tests se inyecta en el prompt sin delimitarlo como datos no confiables** (superficie de prompt injection) | Media | `orchestrator/context.py`, `agents/*` | B1 |
| R3 | La decisión final es un booleano; «lint no configurado» y «no instalado» no se distinguen de «pasa» | Media | `orchestrator/evaluator.py`, `validation/tests.py` | A2 |
| R4 | Sin auditoría de dependencias (pip-audit / npm audit) | Media | — | A3 |
| R5 | Contexto *push* grande: el Developer llega a ~75.000 caracteres por llamada en un proyecto de 55 archivos | Media (coste/cuota) | `orchestrator/context.py` | B2, B3 |
| R6 | El Developer reescribe archivos completos: coste en tokens y riesgo de perder cambios externos | Media | `agents/developer.py`, `loop._apply` | C1 |
| R7 | `GitManager.diff()` hace `git add -A` como efecto secundario: modifica el índice (también en repos externos registrados) | Media | `vcs/manager.py` | C1 (checkpoint por iteración) |
| R8 | El estado no se guarda entre el resultado del Developer y los tests: si el proceso muere ahí, se pierde el registro de la iteración (los archivos sí quedan escritos) | Baja | `loop._run_phase` | — (documentado) |
| R9 | Los trabajos de la UI y del MCP viven en el proceso: reiniciar el servidor corta la ejecución (se recupera con `resume`) | Baja | `ui/runner.py` | — |
| R10 | Docker no validado (no instalado en esta máquina) | Media | `execution/sandbox.py` | C2 |
| R11 | 60 errores de mypy (Optional sin estrechar) | Baja | varios | continuo |
| R12 | `cli.py` sin cobertura en proceso | Baja | `cli.py` | continuo |
| R13 | Gemini CLI inutilizable con la cuenta del usuario (movida a Antigravity); se usa la API de Gemini | Info | — | — |
| R14 | Logs sin rotación | Baja | `observability.py` | — |

## 4. Incidentes previos relevantes

- **Cuelgue npm → cmd → node en Windows:** el timeout no mataba a los nietos. Corregido en `ef62f47` (`run_process_tree`) con un test de regresión.
- **Saturación de Gemini (503):** mitigada con un reintento ante 5xx y la cadena de fallbacks (`3240a82`).

## 5. Mejoras futuras y observaciones abiertas (decididas tras la Etapa B)

- **Hybrid** (`CONTEXT_MODE=hybrid` sigue desactivado, `legacy` es el defecto):
  - reducir el system prompt que se reenvía en cada petición del bucle de herramientas (~17.000 caracteres de reglas + skills + ECC);
  - bajar `MAX_TOOL_CALLS`;
  - aplicar hybrid también al Reviewer.

  Medido en la Etapa B: el contexto inicial baja un 59 %, pero el total por ejecución puede subir (+22 % con Claude y 3 peticiones).
- **Planner:** que genere un comando de verificación por cada criterio de aceptación. Hoy la evidencia sale de la revisión, con `EVAL_ALLOW_UNVERIFIED=requirements`.
- **Código de salida 4 sin reproducir:** en la validación hybrid con Claude, el proceso terminó con código 4 durante los tests, tras un paso del Developer correcto. En la reproducción aislada, `npm test` se cortó por timeout a los 60 s y el proceso padre siguió vivo. Si vuelve a aparecer, se investigará entonces.
- **Entorno propio por proyecto (no implementado):** hoy los tests de un proyecto Python se ejecutan con el intérprete que ejecuta AI Project Lab (con RTK, su carpeta va primera en el PATH del subproceso; ruff, mypy y pip-audit se buscan primero junto a ese intérprete). Mejora: que cada proyecto pueda usar su propio entorno (p. ej. `<proyecto>/.venv` o un `PROJECT_PYTHON` por proyecto), para que sus dependencias no tengan que estar instaladas en el entorno de AI Project Lab.
- **Idioma para el usuario (no implementado):** la auditoría de idioma (`docs/LANGUAGE_AUDIT.md`) concluyó que no hace falta una capa de idioma para los agentes. Queda como mejora futura, sin fecha:
  - `USER_LANGUAGE`: informe final y mensajes de la CLI en el idioma del usuario (hoy en inglés);
  - `UI_LANGUAGE`: catálogo en/es para la interfaz web (hoy en español).

  Si se hace, los valores por defecto deben reproducir el comportamiento actual, y no deben traducirse ni los logs ni el feedback entre agentes.
- **Activación de skills por metadatos (no implementado):** hoy `SkillRegistry.select` busca las palabras clave del frontmatter (`triggers:`, en inglés) dentro del objetivo y del brief de la fase. Con un objetivo en español, skills como `sql-databases` ("base de datos") o `secure-coding` ("usuario", "contraseña") no se activan (`docs/LANGUAGE_AUDIT.md` 2.6). Mejora futura: que cada skill declare metadatos de activación estructurados:
  - roles;
  - tipos de tarea (por ejemplo, api, persistencia, autenticación, UI, tests);
  - señales del proyecto (extensiones, archivos de manifiesto, dependencias);
  - conceptos en varios idiomas.

  Así la selección no dependería de palabras en inglés. El motor de activación no se ha tocado.
- **Caché de Research (no implementada, a propósito; H5 tampoco la añade):** podría estudiarse más adelante **solo si** las mediciones con un modelo real muestran que Research compensa (`docs/o2/CONTEXT_MEASUREMENT.md`: hoy añade contexto en hybrid y desplaza contenido en legacy). La caché debería invalidarse si cambia cualquiera de estos criterios: objetivo, fase, archivos relevantes, estado de Git, estado de Graphify y requisitos.
