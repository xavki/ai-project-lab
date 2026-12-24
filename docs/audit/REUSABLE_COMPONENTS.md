# AI Project Lab — Componentes reutilizables

- **Fecha:** 2026-12-20
- **Alcance:** inventario y clasificación. **No se ha migrado nada ni se ha tocado ningún otro proyecto.**
- **Etiquetas:** REUTILIZABLE · ARCHIVAR · DESCARTAR · NO RECOMENDADO.

**Contexto [V]:**

- El paquete es Python ≥3.11 y solo usa la biblioteca estándar.
- Lenguajes de los proyectos destino:
  - **Python:** Atlas, xavki-hub.
  - **TypeScript:** Nexora y launchpad.
  - **Rust:** sistemaoperativo/VELOX OS.
- Atlas ya tiene proveedores para Anthropic, Gemini y OpenAI (`core/llm/`).
- Nexora ya tiene adaptadores propios para Claude Code y Codex.

## Tabla

| Ruta | Qué es | Etiqueta | Motivo | Acoplamiento | Dónde aportaría |
|---|---|---|---|---|---|
| `ai_lab/secret_guard.py` | Patrones de archivos protegidos y `Redactor` (tokens, URLs con credenciales, asignaciones) | **REUTILIZABLE** | Pieza más madura; endurecida en H8 | Ninguno | Atlas (logs y prompts); Nexora runner y launchpad (como patrón, port a TS) |
| `ai_lab/execution/command_policy.py` | Política de comandos ALLOW/DENY/ASK sin shell | **REUTILIZABLE** | Genérica y probada | Bajo (solo `secret_guard`) | Atlas (`actions/`), Nexora runner |
| `ai_lab/execution/workspace.py` | Confina rutas y protege secretos | **REUTILIZABLE** | Sirve para cualquier agente que edite archivos | Bajo | Atlas, Nexora runner |
| `ai_lab/execution/sandbox.py` + `docker/sandbox.Dockerfile` | `docker run` endurecido: `--cap-drop ALL`, `no-new-privileges`, red `none`, raíz de solo lectura, uid ≠ root, imagen fijada por digest | **REUTILIZABLE** (patrón) | Validado con 9/9 tests reales | Bajo | launchpad (builds), Nexora runner |
| `ai_lab/providers/{base,http,openai_compat,ollama,claude_cli,gemini_cli}.py` | Adaptadores LLM; Claude y Gemini por CLI con la suscripción, sin clave de API | **REUTILIZABLE** | Atlas no tiene CLI de suscripción, Ollama ni OpenAI-compatible | Bajo (solo `errors`) | Atlas |
| `ai_lab/providers/factory.py` (`ProviderChain`) | Fallback entre proveedores con descarte permanente y gestión de 5xx | **REUTILIZABLE** (requiere refactor) | Hay que desacoplarlo de `Settings` y `observability` | Medio | Atlas |
| `ai_lab/mcp_client.py` + `tests/fake_mcp_server.py` | Cliente MCP stdio en stdlib (entorno aislado, plazo absoluto) y servidor MCP falso para tests | **REUTILIZABLE** | Pequeño y acotado | Bajo | Atlas; Nexora-mcp (patrón) |
| `ai_lab/observability.py` | `EventLog` JSONL con redacción (~66 LOC) | **REUTILIZABLE** | Fácil de copiar | Bajo | Atlas |
| `ai_lab/orchestrator/state.py` | `StateStore` con guardado atómico (tmp + `os.replace`) | **REUTILIZABLE** (patrón) | Simple y correcto | Bajo | Atlas (`memory/`) |
| `ai_lab/knowledge/repomap.py` | Mapa de repo con AST + regex (Py/JS/Rust/Go) | **REUTILIZABLE** | Ligero, sin dependencias | Bajo-medio | Herramientas de contexto en general [opinión] |
| `ai_lab/security/scanner.py`, `severity.py` | Escáner estático de secretos y vulnerabilidades, y normalización de severidad | **REUTILIZABLE** (requiere refactor) | Hay que separarlo de `Workspace` | Medio | xavki-hub y launchpad (antes de desplegar) |
| `scripts/check.py` | Puerta de regresión: tests en verde y que la deuda de ruff/mypy no supere una línea base | **REUTILIZABLE** | Patrón muy portable | Ninguno | Atlas, xavki-hub |
| `docs/benchmarks/*/PROTOCOL.md`, `REPORT.md`, `CODEX_REVIEW.md`, `ledger.jsonl` | Metodología de benchmark pre-registrado: protocolo congelado, enmiendas, ledger con hashes, regla GO/NO-GO/UNCLEAR y revisión independiente | **REUTILIZABLE** (plantilla) | El activo más valioso para decidir con datos | Ninguno | **VELOX OS** (demostrar la regla «siempre menos que Windows»), Nexora (evaluar agentes), Atlas |
| `ai_lab/mcp_server.py` | Servidor MCP de solo lectura por defecto y con redacción | **ARCHIVAR** | Ligado a `LabUI`; vale como referencia de diseño | Alto | Nexora-mcp (idea) |
| `ai_lab/ui/server.py` | UI HTTP local con comprobación de Host, token CSRF y CSP | **ARCHIVAR** | Ligado al orquestador; vale como plantilla de UI local segura | Alto | Atlas (panel local) |
| `ai_lab/agents/*` (prompts) | Planner, Developer, Reviewer y Security con parsers JSON | **ARCHIVAR** | Prompts ligados a los esquemas del lab | Alto | Nexora (referencia) |
| `ai_lab/evaluation/` | EvaluationEngine y emparejamiento de criterios | **ARCHIVAR** | Nunca salió del modo sombra | Medio | — |
| `ai_lab/security/dependencies.py`, `metrics.py`, `integrations/{graphify,rtk}.py` | Auditoría de dependencias, métricas y wrappers | **ARCHIVAR** | Ligados al lab; el usuario ya usa Graphify y RTK directamente | Medio-alto | — |
| `scripts/b1_*`, `b2_*`, `b3_*`, `h7_*`, `context_baseline.py` y `docs/benchmarks/*/runs`, `pilot`, `tasks` | Harnesses y evidencia cruda | **ARCHIVAR** | Respaldan los veredictos | Alto | — |
| `docs/H8_HARDENING.md`, `REVIEW_CONTRACT.md`, `OLLAMA_CAPABILITIES.md` | Lecciones: credenciales en URLs; seguridad independiente del Reviewer; IDs de criterio deterministas; chars÷4 subestima los tokens entre un 9 y un 27 %; Ollama trunca sin avisar | **ARCHIVAR** (lecciones) | Checklists útiles | — | Nexora runner, Atlas |
| `ai_lab/orchestrator/{loop,context,evaluator}.py` | Bucle principal y construcción de contexto | **NO RECOMENDADO** | Monolítico y con la premisa refutada por B1, B2 y B3 | Muy alto | — |
| `ai_lab/capabilities/*` | Capacidades Ollama (research, debug, precheck, summary) | **DESCARTAR** | H7 no cumplió criterios | Alto | — |
| `ai_lab/integrations/claude/everything_claude_code.py` | Carga de skills de ECC | **DESCARTAR** | Ya lo cubre el plugin ECC | — | — |
| `skills/`, `rules/` (16 archivos, ~143 líneas) | Guías genéricas | **DESCARTAR** | Duplican ECC y superpowers | — | — |
| `.claude/launch.json` | Lanzador de la UI | **DESCARTAR** | Específico del proyecto | — | — |
| `.env`, `.venv`, `workspace/`, `state/`, `logs/`, cachés, `bash.exe.stackdump` | Datos y artefactos locales | **DESCARTAR** | **No copiar `.env`**: tiene claves vivas | — | — |
| `docs/audit/UNCOMMITTED_WORK.diff` (perfil `premium`, `resolve_claude`) | Trabajo a medias | **ARCHIVAR** | `resolve_claude()` (detecta varias instalaciones del CLI de Claude) podría interesar a quien invoque `claude -p` | — | Atlas, Nexora runner [opinión] |

## Notas

1. El valor real está en dos sitios, y los dos se pueden llevar a otro proyecto casi sin cambios:
   - la **capa de seguridad**: `secret_guard`, `command_policy`, `workspace` y `sandbox`, unas 680 LOC con tests en `tests/test_security.py`;
   - la **metodología de benchmark pre-registrado**.
2. **Atlas** (Python) es el destino natural para reutilizar el código tal cual.
3. **Nexora** y **launchpad** (TypeScript) solo pueden aprovecharlo como patrón o portándolo. No conviene duplicar los adaptadores de CLI que ya tienen.
4. **No conviene rescatar** el orquestador, los agentes ni las capacidades Ollama: su premisa no se validó.
5. La cobertura de las piezas reutilizables no se ha medido ahora. La auditoría A1 daba un 79 % global.
