# H7: benchmark real Gemini + Claude + Ollama

Objetivo: medir con datos reales si cada capacidad auxiliar de Ollama (Research, Debug, Security pre-scan y Summary) aporta valor frente al pipeline actual (Developer Gemini, Reviewer Claude). **Ninguna capacidad se activa al terminar.**

## Contenido

| Ruta | Qué es | Cuándo se escribió |
|---|---|---|
| `criteria.md` | criterios de utilidad por capacidad | **antes** del piloto (hash en `ledger.jsonl`) |
| `reference/task3-security-truth.{md,json}` | verdad de referencia de TASK-3 | **antes** del piloto (hash en `ledger.jsonl`) |
| `fixtures/taskN/` | proyecto inicial, objetivo (`goal.md`) y respuestas sembradas del Developer (`seeds/`) | antes del piloto (hashes en `ledger.jsonl`) |
| `environment.md` | máquina, proveedores, configuración y decisiones de método | antes y durante |
| `ledger.jsonl` | una línea por ejecución, en orden: hora, tarea, condición, tipo, clasificación, uso de pago y local, estado de la máquina | durante |
| `pilots/`, `runs/taskN/` | el JSON completo de cada ejecución (y las notas de Research o el `ITERATION_SUMMARY.md` cuando aplica) | durante |
| `report.md` | resultados y veredicto por capacidad | al final |

## Runner

`scripts/h7_benchmark.py` (no es código del producto). Ejecuta el Orchestrator real en el mismo proceso (el mismo camino que `ai-lab run --no-plan`) y lo instrumenta solo desde fuera:

- **Configuración:** con overrides de proceso, nunca con el `.env` real.
- **Proyecto temporal:** va en `%TEMP%/ai-lab-h7/<run>` (workspace, estado y logs), fuera de `workspace/`. Se borra después de guardar la evidencia.
- **Medición de llamadas:** envuelve `ProviderChain.generate` para medir cada llamada (tokens, latencia, fallos). También devuelve las respuestas **sembradas** del Developer que algunas tareas necesitan; esas nunca llegan a un proveedor y se informan aparte.

```bash
.venv\Scripts\python scripts\h7_benchmark.py start
.venv\Scripts\python scripts\h7_benchmark.py run task1 baseline pilot
.venv\Scripts\python scripts\h7_benchmark.py run task1 ollama normal
.venv\Scripts\python scripts\h7_benchmark.py budget
```

`--smoke` valida el runner con todos los roles en Ollama local. No escribe nada aquí y no forma parte de los resultados.
