# Arquitectura de AI Project Lab, de un vistazo

## 1. Las 3 formas de usarlo y el camino que sigue tu prompt

Tu prompt entra por una de estas tres vías:

- **Interfaz web**: `python -m ai_lab ui`
- **Terminal**: `python -m ai_lab run -f ...`
- **Chat MCP** (Claude Code o Gemini CLI): `python -m ai_lab mcp`

Las tres llegan al mismo **ORQUESTADOR** (`ai_lab/orchestrator/loop.py`), que es el jefe: decide qué se hace y en qué orden. Su recorrido es este:

1. **Planner** (`agents/planner.py`): convierte el objetivo en requisitos y fases. Lo guarda en `workspace/<proyecto>/.project/` (ROADMAP, fases, estado).
2. **Para cada fase**, se repite este ciclo:
   1. **Research**: Graphify o el repo map (`knowledge/`) indica qué archivos importan, y las skills (`skills/` + ECC) aportan las buenas prácticas que tocan.
   2. **Developer** (`agents/developer.py`): escribe o cambia archivos. El guardián del workspace y la política de comandos lo vigilan todo.
   3. **Tests** (`validation/`): pytest, npm, etc., más lint y typecheck. La salida se comprime con RTK. Si fallan, el Developer vuelve a intentarlo **sin gastar Reviewer**.
   4. **Commit git**: un checkpoint en el repositorio del proyecto.
   5. **Reviewer** (`agents/reviewer.py`): comprueba los criterios con evidencia. Si no aprueba, su feedback vuelve al Developer.
   6. **Seguridad**: escáner automático + agente Security, que debe citar el código literal. Un hallazgo grave vuelve al Developer.
   7. **Fase aprobada**: se escribe `VERIFICATION.md`, se hace commit y se pasa a la siguiente fase.
3. **Verificación final**: tests + escaneo completo + `.project/REPORT.md` (checklist de Definition of Done).

## 2. Cómo llega cada agente a una IA

Los agentes **nunca** conocen a Claude, Gemini, etc. Solo dicen «genérame una respuesta». El camino hasta la IA es este:

1. El agente (Planner, Developer, Reviewer o Security) llama a `ProviderChain` (`providers/factory.py`).
2. `ProviderChain` lee en el `.env` las variables `<ROL>_PROVIDER` y `<ROL>_MODEL` de ese agente.
3. Llama al proveedor principal. **Si falla** por cuota, caída o falta de clave, prueba uno a uno los de `<ROL>_FALLBACK`.
4. Cada proveedor es un adaptador:

| Adaptador | Qué cubre |
|---|---|
| `claude_cli.py` | Claude Code CLI (tu plan Pro) |
| `gemini_cli.py` | Gemini CLI (tu cuenta de Google) |
| `openai_compat.py` | Gemini API, Groq, OpenRouter, 9Router, LiteLLM... |
| `ollama.py` | Ollama en local |

Por eso **cambiar de modelo es solo editar el `.env`**: no se toca código. La guía paso a paso está en los comentarios de la sección ROLES del `.env`.

## 3. Mapa de carpetas

```text
ai-project-lab/
├── .env                     ← TU configuración (qué IA hace cada cosa). No se sube a git.
├── .env.example             ← plantilla con explicaciones
├── ai_lab/                  ← el programa
│   ├── cli.py               ← comandos: run, plan, ui, mcp, status, metrics...
│   ├── config.py            ← lee el .env
│   ├── projects.py          ← varios proyectos
│   ├── orchestrator/        ← EL JEFE: bucle por fases, contexto, evaluación, estado
│   ├── agents/              ← planner, developer, reviewer, security (qué pide cada uno)
│   ├── providers/           ← adaptadores a cada IA + fallbacks
│   ├── planning/            ← roadmap y archivos .project/
│   ├── execution/           ← seguridad al ejecutar: workspace, política de comandos, sandbox
│   ├── validation/          ← detecta y ejecuta tests, lint y typecheck
│   ├── security/            ← escáner estático de vulnerabilidades
│   ├── skills/              ← elige qué buenas prácticas dar a cada agente
│   ├── knowledge/           ← mapa del código (repo map nativo)
│   ├── integrations/        ← Graphify, RTK, Everything Claude Code (opcionales)
│   ├── vcs/                 ← git (commits, diffs; nunca push ni reset)
│   ├── ui/                  ← interfaz web
│   ├── mcp_server.py        ← servidor MCP
│   └── metrics.py           ← métricas
├── rules/                   ← reglas que TODOS los agentes deben cumplir (editables)
├── skills/                  ← buenas prácticas por tema (editables; añade las tuyas)
├── docker/                  ← imagen del sandbox Docker (opcional)
├── docs/                    ← USO.md (guía), este archivo
├── tests/                   ← tests del propio AI Project Lab
│
├── workspace/<proyecto>/    ← EL CÓDIGO QUE GENERAN LOS AGENTES (con su propio git)
│   └── .project/            ← plan, estado, verificaciones y REPORT.md
├── state/                   ← estado de las ejecuciones (permite resume)
└── logs/                    ← qué pasó: agents, commands, tests, review, git
```

## 4. Qué tocar según lo que quieras

| Quiero... | Toco... |
|---|---|
| cambiar la IA de un agente | `.env` → sección ROLES (`<ROL>_PROVIDER` / `_MODEL` / `_FALLBACK`) |
| que no pregunte antes de instalar dependencias | `.env` → `NETWORK_ENABLED=true` |
| más o menos intentos por fase | `.env` → `MAX_PHASE_RETRIES` |
| reglas que siempre se cumplan | `rules/*.md` |
| enseñar buenas prácticas nuevas | un `.md` nuevo en `skills/<tema>/` |
| trabajar en otro proyecto | selector de proyecto en la interfaz, o `--project NOMBRE` |
| ver qué IA respondió y cuánto gastó | pestaña Métricas, o `python -m ai_lab metrics` |
