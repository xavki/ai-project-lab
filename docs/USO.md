# Cómo usar AI Project Lab

Le das un objetivo (tu "prompt") y trabaja solo por fases hasta terminarlo o hasta necesitarte. Hay dos formas de usarlo: **la interfaz web** (la más cómoda) o **la terminal**.

Todos los comandos se lanzan desde la carpeta del proyecto (`ai-project-lab/`). Puedes escribir `ai-lab` si la carpeta de scripts de Python está en tu PATH; si no, usa `python -m ai_lab`.

## 0. La forma fácil: la interfaz web

```bash
python -m ai_lab ui
```

Se abre el navegador en `http://127.0.0.1:8765`. Solo es accesible desde tu PC, y para pararlo pulsa `Ctrl+C` en la terminal.

**Panel izquierdo:**

- **Nuevo objetivo:** escribe el prompt. «Insertar plantilla» te da una estructura con stack, requisitos y restricciones. El borrador se guarda solo.
- **Modo:**
  - *Interactivo:* cuando el agente quiera ejecutar algo sensible, como `npm install`, aparece un aviso amarillo con los botones **Aprobar** y **Rechazar**.
  - *Autónomo:* no pregunta; lo sensible se rechaza.
  - *Seguro:* igual que autónomo, pero más estricto.
  - *Simulación:* muestra lo que haría sin escribir nada.
- **Botones:**
  - **Planificar:** solo crea el plan.
  - **Planificar y ejecutar:** crea el plan y lo ejecuta todo.
  - **Ejecutar plan:** ejecuta el plan guardado, con tus ediciones.
  - **Reanudar:** continúa la última ejecución.
  - **Parar:** se detiene al acabar la iteración en curso.
- **Ejecuciones anteriores:** haz clic en una para copiar su objetivo al editor.

**Pestañas:**

| Pestaña | Qué ves |
|---|---|
| **Progreso** | estado, fases (✓ completada, ▶ en curso, ! fallida), tabla de iteraciones (qué IA trabajó, tests, nota del reviewer, commit) y la **consola en directo** |
| **Plan** | ROADMAP, requisitos, estado y, por cada fase, su PLAN, RESEARCH y VERIFICATION. «Editar roadmap.json» te deja cambiar el plan antes de ejecutarlo |
| **Archivos** | el código generado, con un visor, y una caja para **preguntar sobre el código** (Graphify), que resalta los archivos relevantes |
| **Commits** | el historial git del proyecto; haz clic en un commit para ver su diff |

**Varios proyectos:** arriba tienes el selector **Proyecto** y el botón **+ Nuevo**. Cada proyecto tiene su código, su plan y su historial, y pueden trabajar a la vez. En el selector, «● trabajando» indica cuál está en marcha.

**Pestaña Métricas:** éxito de las ejecuciones, fases aprobadas a la primera y, por cada IA, llamadas, fallos, tiempos y tokens.

## 0b. Desde el chat de Claude Code o Gemini CLI (MCP)

Registra AI Project Lab **una vez** como servidor MCP (sustituye la ruta por la de tu copia del repositorio). Por defecto es de **solo lectura**; `--allow-runs` permite además crear proyectos y lanzar, aprobar, parar o retomar ejecuciones, que gastan cuota de los proveedores:

```bash
claude mcp add ai-project-lab --scope user -- python -m ai_lab mcp --home "/ruta/a/ai-project-lab" --allow-runs
```

Después pídeselo en lenguaje natural dentro de Claude Code, por ejemplo:

- *«Con ai-project-lab, crea el proyecto tienda y lanza: API FastAPI de productos con tests.»*
- *«¿Cómo va el proyecto tienda?»*, que usa `get_status`.
- *«Enséñame el informe final de tienda»*, que usa `get_report`.

Para Gemini CLI, consulta la [sección MCP del manual de referencia](REFERENCIA.md#servidor-mcp-dar-prompts-desde-claude-code-o-gemini-cli).

El resto de esta guía explica lo mismo desde la terminal.

## 1. Preparación (una sola vez)

1. Crea `.env`, `workspace/`, `state/` y `logs/`:

   ```bash
   python -m ai_lab init
   ```

2. Abre `.env` y elige qué IA usa cada rol. Con tu plan de Claude Pro, lo mínimo es:

   ```env
   PLANNER_PROVIDER=claude_cli
   DEVELOPER_PROVIDER=claude_cli
   REVIEWER_PROVIDER=claude_cli
   ```

   Para ahorrar cuota de Claude, pon el Developer en una capa gratuita:

   ```env
   DEVELOPER_PROVIDER=gemini
   DEVELOPER_MODEL=<modelo de Gemini>
   GEMINI_API_KEY=<tu clave de Google AI Studio>
   DEVELOPER_FALLBACK=claude_cli
   ```

3. Comprueba que cada rol responde:

   ```bash
   python -m ai_lab doctor
   ```

## 2. Darle un objetivo

### Objetivo corto, directo en la línea de comandos

```bash
python -m ai_lab run "Crea una API REST con FastAPI para gestionar notas, con tests"
```

### Objetivo largo, desde un archivo (lo recomendado)

Escribe tu prompt en un `.md` con todo el detalle que quieras y pásalo con `-f`:

```bash
python -m ai_lab run -f objetivo.md
```

Un buen `objetivo.md` tiene esta forma:

```markdown
Crea una aplicación web para gestionar proyectos y tareas.

Stack: FastAPI + SQLite en el backend, React (Vite) en el frontend.

Requisitos:
- CRUD de proyectos y de tareas; cada tarea pertenece a un proyecto.
- Estados de tarea: pendiente, en curso, hecha.
- API documentada con OpenAPI.
- Tests con pytest para la API.

Restricciones:
- Sin autenticación por ahora.
- Nada de Docker.

Orden sugerido: primero backend y tests, luego frontend.
```

**Consejos para que salga bien:**

- **Di el stack.** Si no, el Planner elige el más simple.
- **Separa requisitos y restricciones** en listas. Cada requisito se convierte en un `REQ-xx` verificable.
- **Pide tests explícitamente para lo importante.** La aprobación exige tests verdes.
- **Sugiere un orden o un número de fases** si lo tienes claro ("hazlo en 3 fases").
- **Empieza pequeño.** Un objetivo de 2–4 fases sale mucho mejor que "hazme un SaaS completo". Cuando termine, lanza otro objetivo sobre el mismo workspace: el Planner verá el proyecto existente y planificará solo lo nuevo.

## 3. Revisar el plan antes de ejecutar (recomendado para objetivos grandes)

1. Solo planifica; no escribe código:

   ```bash
   python -m ai_lab plan -f objetivo.md
   ```

2. Revisa lo que ha propuesto en `workspace/project/.project/`:
   - `ROADMAP.md`: fases y criterios de aceptación;
   - `REQUIREMENTS.md`: requisitos numerados;
   - `phases/NN-.../PLAN.md`: tareas de cada fase.

3. Si quieres cambiar algo, **edita `workspace/project/.project/roadmap.json`**: quita o reordena fases, cambia criterios o añade tareas.

4. Ejecuta el plan guardado, con tus cambios:

   ```bash
   python -m ai_lab run
   ```

## 4. Durante la ejecución

Verás algo así:

```text
[Planning]
      planner (claude_cli/default): 4 requirement(s), 2 phase(s)
##### Phase 1/2: 01-add-and-list - Add and list
=== 01-add-and-list | iteration 1/4 (total 1/20) ===
[1/6] Research: graphify: 2 relevant file(s)
[2/6] Development: developer is working
[3/6] Tests: passed via python -m pytest ...
[4/6] Git checkpoint: creating checkpoint
[5/6] Review: reviewer is checking the work
[6/6] Verification: phase 01-add-and-list APPROVED
```

- En modo `interactive` te preguntará `[y/N]` antes de comandos sensibles, como `npm install` o `pip install`.
- Si quieres que no pregunte nada, usa `--mode autonomous`; lo que requeriría confirmación se rechaza y el agente busca otra vía.
- Para pararlo con calma, ejecuta esto desde otra terminal:

  ```bash
  python -m ai_lab stop
  ```

  Termina la iteración actual y se detiene. `Ctrl+C` también funciona.

## 5. Después: ver, retomar, corregir

| Quiero... | Comando |
|---|---|
| ver en qué fase va y cómo fue cada iteración | `python -m ai_lab status` |
| continuar donde se quedó (tras un stop, un error o un límite de cuota) | `python -m ai_lab resume` |
| darle más intentos a una fase que falló | `python -m ai_lab resume --max-iterations 30` |
| ver qué IA respondió en cada llamada | `python -m ai_lab logs agents` |
| ver los comandos ejecutados o rechazados | `python -m ai_lab logs commands` |
| ejecutar los tests del proyecto | `python -m ai_lab test -v` |
| preguntar por la estructura del código | `python -m ai_lab graph "dónde se guardan las tareas"` |
| una revisión extra del estado actual | `python -m ai_lab review` |
| ver el historial de cambios | `git -C workspace/project log --oneline` |
| probar sin tocar nada | `python -m ai_lab run -f objetivo.md --mode dry-run` |

Al terminar, lee **`workspace/project/.project/REPORT.md`**, que en la interfaz está en la pestaña Plan, primer documento. Incluye:

- la checklist de *Definition of Done*;
- el resultado final de los tests y los checks;
- los hallazgos de seguridad;
- qué modelos trabajaron;
- los commits.

Cada fase tiene además su `VERIFICATION.md`, con los criterios de aceptación y la evidencia de cada uno.

El código generado está en `workspace/project/`, con su propio historial git: un commit por iteración verde y otro al completar cada fase. Puedes abrirlo, ejecutarlo y modificarlo tú. En la siguiente ejecución, los agentes verán tus cambios.

## 6. Trabajar sobre un proyecto que ya tienes

Apunta el workspace a tu repositorio en `.env`:

```env
WORKSPACE_DIR=C:/ruta/a/mi-proyecto
```

Después lanza un objetivo de cambio:

```bash
python -m ai_lab run "Añade paginación al endpoint GET /tasks, con tests"
```

El Planner verá los archivos y la estructura (Graphify) y planificará sobre lo que existe. Todo queda en commits `ai-lab: ...`; nunca se hace push, reset ni se reescribe historia.

## 7. Si algo va mal

| Mensaje | Qué hacer |
|---|---|
| `provider failure` / `usage limit` | Se acabó la cuota. Espera o configura un `*_FALLBACK`, y luego `resume`. |
| `phase ... not approved after N iteration(s)` | Mira `status` y `logs review`. Aclara el objetivo o sube `MAX_PHASE_RETRIES`, y luego `resume`. |
| `command rejected` | La política bloqueó un comando. En `interactive` puedes aprobarlo; para instalar dependencias sin preguntar, pon `NETWORK_ENABLED=true`. |
| `developer produced no changes twice` | El objetivo está ya cumplido o es ambiguo. Reformúlalo. |
