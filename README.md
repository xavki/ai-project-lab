# AI Project Lab

**Orquestador multiagente para desarrollo de software, escrito en Python sin dependencias de runtime.** Recibe un objetivo, lo divide en fases y coordina cuatro agentes —Planner, Developer, Reviewer y Security— que escriben código, lo prueban, lo revisan y lo auditan sobre un repositorio git real.

![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue) ![Runtime deps](https://img.shields.io/badge/runtime%20deps-0-brightgreen) ![License](https://img.shields.io/badge/license-MIT-green) ![Status](https://img.shields.io/badge/status-finalizado-lightgrey)

> **Estado: experimento de ingeniería finalizado (diciembre de 2026).** El sistema funciona y está probado, pero sus propios benchmarks no confirmaron la hipótesis de partida. El código y la evidencia se conservan como referencia; no hay desarrollo activo. [Por qué se cerró](#resultados-y-cierre).

**In English:** a provider-agnostic multi-agent orchestrator for software development (Planner → Developer → tests → Reviewer → Security), with a local web UI, an MCP server and an optional hardened Docker sandbox. Runtime uses only the Python standard library. Finished engineering experiment: pre-registered benchmarks did not confirm the original cost/quality hypothesis, and the results are documented as they are.

![Interfaz web de AI Project Lab](docs/images/ui-overview.png)

## Qué demuestra este proyecto

- **Orquestación de agentes con control determinista.** El modelo propone; el orquestador valida, ejecuta, prueba y decide.
- **Integración de LLM sin acoplamiento.** Un único contrato para Claude CLI, Gemini CLI, Ollama y APIs compatibles con OpenAI, con fallback por rol.
- **Seguridad desde el diseño.** La salida de un modelo se trata como entrada no confiable: rutas confinadas, política de comandos, redacción de secretos y sandbox.
- **Decisiones basadas en datos.** Benchmarks con protocolo y umbrales fijados antes de medir, y un cierre coherente con lo que dijeron.

## Arquitectura

```mermaid
flowchart TD
    U["CLI · Web UI · MCP"] --> O[Orquestador]
    O --> P[Planner]
    P -->|fases y criterios| D[Developer]
    D --> T[Tests y checks]
    T -->|fallan| D
    T -->|pasan| G[Checkpoint git]
    G --> R[Reviewer]
    R -->|rechaza| D
    R -->|aprueba| S[Security]
    S -->|hallazgo grave| D
    S -->|limpio| V[Fase completada]
    V -->|siguiente fase| D
```

| Agente | Responsabilidad | Control del orquestador |
|---|---|---|
| **Planner** | convierte el objetivo en requisitos, fases y criterios de aceptación | JSON validado; el plan se puede editar antes de ejecutarlo |
| **Developer** | escribe y modifica archivos, y propone comandos | rutas confinadas al workspace y política ALLOW / DENY / ASK |
| **Reviewer** | evalúa cada criterio con evidencia | solo se le llama con los tests en verde |
| **Security** | audita el diff de la fase junto a un escáner estático | un hallazgo que no cite código literal del diff se descarta |

Cada rol usa el proveedor y el modelo que se configuren en `.env`. El fallback solo se activa por fallos de infraestructura (cuota, caída o falta de clave), nunca porque una respuesta no guste.

El detalle y la justificación de cada decisión están en [ARCHITECTURE.md](ARCHITECTURE.md). Para una explicación más visual, consulta [docs/ARQUITECTURA-VISUAL.md](docs/ARQUITECTURA-VISUAL.md).

## Funcionalidades

- **Bucle por fases** con reanudación, parada, simulación y un commit por iteración válida.
- **Proveedores LLM:** Claude Code CLI, Gemini CLI, Ollama, Gemini API, Groq, Cerebras, OpenRouter, Mistral, GitHub Models y cualquier endpoint compatible con OpenAI.
- **Interfaz web local:** progreso en directo, aprobación de comandos, plan editable, archivos, diffs y métricas.
- **Servidor MCP** por stdio, de solo lectura por defecto, para usarlo desde Claude Code o Gemini CLI.
- **Sandbox Docker opcional:** contenedor desechable, sin red, sin privilegios, con raíz y `.git` de solo lectura.
- **Varios proyectos** en paralelo, cada uno con su estado, sus logs y sus métricas.

| Modo oscuro | Métricas |
|:---:|:---:|
| ![Modo oscuro](docs/images/ui-dark.png) | ![Panel de métricas](docs/images/ui-metrics.png) |

**Tecnologías:** Python 3.11+ (solo biblioteca estándar en runtime), JSON-RPC / MCP, Docker, HTML, CSS y JavaScript sin framework, git, pytest, ruff y mypy.

## Instalación

Requisitos: Python 3.11 o superior y git. Docker, Ollama y las CLIs de Claude o Gemini son opcionales.

```bash
git clone https://github.com/xavki/ai-project-lab.git
cd ai-project-lab
python -m venv .venv
```

Activa el entorno e instala el proyecto:

```bash
source .venv/bin/activate        # Windows: .venv\Scripts\activate
python -m pip install -e ".[dev]"
python -m ai_lab init            # crea .env, workspace/, state/ y logs/
```

Elige en `.env` qué proveedor usa cada rol (las opciones están comentadas en [`.env.example`](.env.example)) y compruébalo:

```bash
python -m ai_lab doctor
```

> Ejecutar agentes consume la cuota del proveedor que configures y puede tener coste. Los tests no llaman a ningún modelo.

## Uso

```bash
python -m ai_lab ui                                             # interfaz web en http://127.0.0.1:8765
python -m ai_lab run "Crea una API FastAPI de notas con tests"  # planifica y ejecuta
python -m ai_lab plan -f objetivo.md                            # solo planifica
python -m ai_lab run --mode dry-run -f objetivo.md              # simula, sin escribir código
python -m ai_lab status                                         # fases, iteraciones y commits
```

Como servidor MCP en Claude Code, en modo de solo lectura:

```bash
claude mcp add ai-project-lab --scope user -- python -m ai_lab mcp --home "/ruta/a/ai-project-lab"
```

La [guía de uso](docs/USO.md) lo explica paso a paso. Todos los comandos y opciones están en el [manual de referencia](docs/REFERENCIA.md).

## Tests

```bash
python -m pytest tests
```

Última validación completa (24 de diciembre de 2026, Windows 11, Python 3.14, Docker activo): **763 tests pasan y 1 se omite**, con un **89 % de cobertura** de líneas en `ai_lab/`. El omitido necesita permisos para crear symlinks en Windows.

- Los modelos se simulan: la suite no necesita claves ni consume cuota.
- 10 tests comprueban el aislamiento en contenedores reales. Requieren Docker y la imagen del sandbox (`python -m ai_lab sandbox build`); si falta algo, se omiten e indican el motivo.
- `python scripts/check.py` añade una puerta de regresión: falla si algún test falla o si los avisos de ruff y mypy superan la línea base (69 y 60).
- La cobertura se obtiene con `python -m coverage run --source=ai_lab -m pytest tests` y `python -m coverage report`.
- No hay integración continua: los resultados proceden de ejecuciones locales.

## Seguridad

- **Archivos:** ninguna ruta sale del workspace, tampoco a través de symlinks.
- **Comandos:** se ejecutan sin shell, con lista blanca y sin las API keys en el entorno.
- **Secretos:** se redactan antes de llegar a un modelo, a los logs o al estado, y se escanean antes de cada commit.
- **Red local:** la interfaz solo escucha en `127.0.0.1` y protege cada acción con un token.

El aislamiento real requiere `SANDBOX_BACKEND=docker`; el modo por defecto ejecuta los comandos con los permisos del usuario. El modelo de amenaza y los límites están en [SECURITY.md](SECURITY.md).

## Resultados y cierre

La hipótesis era que un equipo de agentes con modelos gratuitos o baratos podía acercarse a la calidad de un modelo premium con menos coste. Se midió con protocolo y regla de decisión fijados de antemano:

| Benchmark | Qué se comparó | Resultado medido | Veredicto |
|---|---|---|---|
| [**B1**](docs/benchmarks/b1/REPORT.md) | Gemini solo frente a Gemini + Claude como Reviewer (8 tareas, 48 ejecuciones) | 100 % de requisitos en ambos; 129,7 s frente a 258,1 s por ejecución | **NO-GO** |
| [**B2**](docs/benchmarks/b2/REPORT.md) | Gemini siempre frente a modelo local con escalado a Gemini (6 tareas, 24 ejecuciones) | 33,3 % de calidad en ambos; 0 % de llamadas de pago evitadas | **NO-GO** |
| [**B3**](docs/benchmarks/b3/RESULTS.md) | Claude directo frente a capas gratuitas con Claude de respaldo (6 tareas) | 100 % final en ambos; Claude evitado en 2 de 6 tareas; fiabilidad del 66,7 % por errores 429 | **UNCLEAR** |

**Conclusión:** la orquestación no aportó una ventaja medible frente a usar un buen modelo directamente, así que el proyecto se cerró. Son muestras pequeñas y tareas cortas: valen para decidir sobre este proyecto, no para generalizar. En particular, **no demuestran que los modelos gratuitos superen a los de pago**.

**Lo que me llevo:**

1. Validar la premisa de valor antes de construir el sistema completo.
2. Fijar los criterios de éxito antes de medir.
3. No tratar una cuota gratuita como infraestructura.
4. No confundir «no evaluado» con «correcto».

Las limitaciones técnicas, el estado de cada función y el resto de aprendizajes están en [docs/CIERRE.md](docs/CIERRE.md). La metodología, en [docs/benchmarks/](docs/benchmarks/README.md).

## Documentación

| Documento | Contenido |
|---|---|
| [ARCHITECTURE.md](ARCHITECTURE.md) | módulos y decisiones de diseño |
| [SECURITY.md](SECURITY.md) | modelo de amenaza, barreras y límites |
| [CONTRIBUTING.md](CONTRIBUTING.md) | cómo trabajar sobre un fork |
| [docs/USO.md](docs/USO.md) | guía paso a paso |
| [docs/REFERENCIA.md](docs/REFERENCIA.md) | comandos, configuración y subsistemas |
| [docs/DOCKER_VALIDATION.md](docs/DOCKER_VALIDATION.md) | validación del sandbox con Docker real |
| [docs/benchmarks/](docs/benchmarks/README.md) | protocolos, evidencia e informes |
| [docs/CIERRE.md](docs/CIERRE.md) | motivos del cierre, limitaciones y aprendizajes |

Notas de ingeniería del desarrollo: [línea base](docs/AUDIT.md), [hardening](docs/H8_HARDENING.md), [contrato de revisión](docs/REVIEW_CONTRACT.md), [validaciones](docs/VALIDATION_V.md), [discrepancias del evaluador](docs/EVALUATION_DISCREPANCIES.md), [idioma de los agentes](docs/LANGUAGE_AUDIT.md) y [capacidades con Ollama](docs/OLLAMA_CAPABILITIES.md).

## Licencia

[MIT](LICENSE) © 2026 Xavi Martinez
