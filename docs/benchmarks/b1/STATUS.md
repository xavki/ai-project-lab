# B1: estado (2026-10-07)

## CAMPAÑA COMPLETADA: Resultado NO-GO

La campaña B1 ha finalizado con las 48 ejecuciones programadas procesadas de forma estricta según el protocolo prerregistrado.

* **Resultado:** **NO-GO**
* **Diferencia media ($D$):** $0,0$ pp (Intervalo Bootstrap 90%: $[0,0, 0,0]$ pp).
* **Causa:** Gemini 3.8 Flash en solitario (CONTROL) obtuvo un **100% de tasa de paso de requisitos** en las 8 tareas (24/24 ejecuciones válidas). El brazo TREATMENT (con Claude Reviewer) no ofreció mejora funcional alguna ($+0,0$ pp) duplicando el tiempo de ejecución e introduciendo fallos de infraestructura por límites del CLI de Claude.
* **Informe completo:** `docs/benchmarks/b1/REPORT.md`.

---

## Historial previo


Con A1 commiteada (`c45bf5d`), la **comprobación de estabilidad 1** (5 llamadas mínimas, sin reintentos; registrada en `ledger.jsonl`) **falló**:

- **Resultado:** las 2 primeras llamadas respondieron (8,5 s y 6,6 s); las siguientes devolvieron **HTTP 429 `RESOURCE_EXHAUSTED`**.
- **Mensaje del proveedor:** *"Quota exceeded for metric: `generativelanguage.googleapis.com/generate_content_free_tier_requests`, limit: 20, model: gemini-3.8-flash. Please retry in 9h22m"*.

Por tanto, **la clave de Gemini está en el free tier, con un límite de 20 peticiones diarias para `gemini-3.8-flash`**. Las llamadas de comprobación y del piloto de hoy consumieron parte de esa cuota.

- **Por qué A1 no basta:** absorbe 503/429 transitorios (esperas de hasta 10,5 minutos por llamada), no una cuota diaria.
- **Cuánto necesita la campaña:** del orden de 150 a 300 llamadas del Developer (48 ejecuciones × 1 a 4 iteraciones, más reintentos de respuestas inválidas), es decir, unos 8 a 15 días con 20 al día y con todos los riesgos de una campaña tan larga (versiones del modelo, carga variable).
- **Decisión:** se detiene la campaña. **No** se cambia el modelo ni el protocolo. El criterio de estabilidad no se cumple, así que `campaign` no arrancaría.

### Qué hace falta para lanzar (decisión del usuario)

1. **Ampliar la cuota de `gemini-3.8-flash`:** activar la facturación de la clave (pasar a un tier de pago) o usar otra clave con cuota suficiente para unas 300 peticiones en un día. No requiere enmienda: el modelo y el protocolo no cambian.
2. **Sin cambiar de cuota,** cualquier alternativa (repartir la campaña en muchos días u otro modelo con más cuota) cambia las condiciones del experimento y requiere una decisión explícita y una nueva enmienda.

Con la cuota resuelta, los pasos son los mismos que abajo:

1. dos comprobaciones de estabilidad separadas al menos 30 minutos (`b1_benchmark.py stability`);
2. los dos pilotos T5 en `valid`;
3. `b1_benchmark.py campaign`.

## Bloqueado por un problema externo de disponibilidad

El protocolo fija `gemini-3.8-flash` como Developer, **sin fallback** (`PROTOCOL.md`, sección 2). Hoy ese modelo **no está disponible de forma fiable**:

| Hora (UTC) | Comprobación | Resultado |
|---|---|---|
| ~12:40 | sondeo de 3 llamadas mínimas | 3/3 OK (8–17 s) |
| 13:16 | piloto del runner, T5 control | **HTTP 503** "This model is currently experiencing high demand" en la primera llamada |
| 13:16 | piloto del runner, T5 treatment | **HTTP 503** (igual) |
| ~13:20–13:32 | sondeo de 5 llamadas por modelo | sin ninguna respuesta de `gemini-3.8-flash` en más de 10 minutos (sondeo cancelado) |
| ~13:33 | 3 llamadas mínimas con timeout de 30 s | 3/3 OK (5–13 s) |

En el benchmark H7 (2026-10-01) ya se vieron 503 y 429 sostenidos en los modelos `gemini-3.x-flash`.

**Es un problema del proveedor, no del harness ni del producto.** El piloto clasificó las dos ejecuciones como `infrastructure_failure` (no como fallo del modelo), registró el intento con su error y puntuó el artefacto. Evidencia en `pilot/` y en `ledger.jsonl` (entradas con `pilot: true`, excluidas de los resultados).

Por decisión del usuario:

- **No** se lanzan las 48 ejecuciones mientras el modelo fijado no esté estable.
- **No** se sustituye `gemini-3.8-flash` por otro modelo (flash-lite, Claude u otro) ni se habilitan fallbacks sin su aprobación.

## Qué está listo

| Commit | Contenido |
|---|---|
| `fbc093c` | Protocolo prerregistrado: `PROTOCOL.md`, la revisión de Codex del protocolo (`CODEX_REVIEW.md`), las 8 tareas con su auditoría (`TASK_AUDIT.md`) y su validación (`TASK_VALIDATION.json`, las 8 válidas), `SCHEDULE.json` (semilla 20261005), el runner `scripts/b1_benchmark.py`, el scoring aislado `scripts/b1_score.py`, el validador y el análisis `scripts/b1_analyze.py`, con tests |
| `6954bc7` | Base del producto (`FINAL H8 COMMIT`) |

- **Piloto del runner:** la configuración efectiva se comprueba antes de llamar a ningún modelo; las dos ramas superan la comprobación, el stub de control no llama a ningún modelo y el agente de seguridad con IA está apagado. Cada intento contra un proveedor queda registrado, y el scoring y la clasificación funcionan.

## Qué falta para lanzar el benchmark

1. **Esperar a que `gemini-3.8-flash` esté estable.** Criterio propuesto (barato): 5 llamadas mínimas seguidas sin 503/429 y con menos de 30 s cada una, en dos momentos separados al menos 30 minutos.
2. **Repetir el piloto:**

   ```bash
   .venv\Scripts\python scripts\b1_benchmark.py run T5 control 1 --pilot
   .venv\Scripts\python scripts\b1_benchmark.py run T5 treatment 1 --pilot
   ```

   Hay que comprobar que las dos terminan con `classification = valid` y llamadas reales a Gemini (y a Claude en treatment). Si el piloto revela un fallo del harness, se corrige como enmienda documentada en `PROTOCOL.md` antes de la primera ejecución contabilizada.
3. **Lanzar la campaña**, que se puede reanudar y respeta el presupuesto:

   ```bash
   .venv\Scripts\python scripts\b1_benchmark.py campaign
   ```

   Son las 48 ejecuciones en el orden de `SCHEDULE.json`, con un reinicio por ejecución si hay un fallo de infraestructura.
4. **Analizar** con `scripts/b1_analyze.py` (regla fija de la sección 6) y escribir `REPORT.md`.

## Decisión tomada: opción (a), enmienda A1

El usuario eligió la opción (a). La política de reintentos con el mismo modelo ante 503/429 está en `PROTOCOL.md`, sección *Amendments → A1*, y en el runner (`call_with_retries`, `RETRY_WAITS_S`, con tests en `tests/test_b1_retry.py`). Datos clave:

- 5 reintentos como máximo por llamada, con esperas de 30, 60, 120, 180 y 240 s;
- la misma política en control y treatment;
- sin fallback y sin cambio de modelo;
- agotar los reintentos cuenta como `infrastructure_failure`, nunca como peor resultado del modelo.

Además, `b1_benchmark.py campaign` comprueba solo el criterio de estabilidad (`b1_benchmark.py stability`) y que los dos pilotos T5 estén en `valid` antes de empezar.

## Opciones que se consideraron (registro)

Si la disponibilidad sigue siendo intermitente, hay dos opciones, y ambas requieren aprobación **antes** de la primera ejecución contabilizada y quedar registradas como enmienda:

- **(a)** Mantener `gemini-3.8-flash` y añadir, en el runner, reintentos con espera (por ejemplo, hasta 5 intentos en unos 5 minutos) **sobre el mismo modelo** cuando haya 503/429. No cambia de modelo ni contamina la comparación, pero alarga las ejecuciones.
- **(b)** Fijar otro modelo. Requiere la aprobación explícita del usuario y documentar que el resultado describe el pipeline con ese modelo, no con el de producción.
