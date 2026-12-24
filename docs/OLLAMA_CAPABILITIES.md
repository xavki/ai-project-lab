# Capacidades auxiliares con Ollama (O1–O3)

**Estado:**
- Las cuatro capacidades están implementadas y **desactivadas por defecto**.
- **Ollama 0.35.0** está instalado en esta máquina, con el modelo **`qwen2.5-coder:7b`** (4,7 GB en disco, 5,1 GB cargado, 100 % en GPU sobre una RTX 4060 de 8 GB).
- Se ha hecho **una única validación real** de extremo a extremo (2026-10-01). **Una sola ejecución demuestra que la integración funciona, no que sea fiable a escala** ni que aporte valor.

## Distribución de proveedores

| Rol | Proveedor | Estado |
|---|---|---|
| Planner | Claude (`claude_cli`) | sin cambios |
| Developer | Gemini (`gemini-3.8-flash`, con fallbacks Gemini y después Claude) | sin cambios |
| Reviewer | Claude (`claude_cli`) | sin cambios |
| Security (agente) | Gemini (`gemini-3.5-flash`) | sin cambios |
| Research, Debug, Security pre-scan, Summary | Ollama cuando se activen (`<ROL>_PROVIDER=ollama`) | **desactivadas** |
| Escáneres de seguridad, auditoría de dependencias, tests | herramientas deterministas | siguen siendo la autoridad |
| Evaluación final | evaluador actual; EvaluationEngine en **modo sombra** | sin cambios |

- Las capacidades siempre llaman por el camino Worker → `ProviderChain` → `OllamaProvider` (el proveedor que ya existía).
- No escriben archivos, no ejecutan comandos y solo pueden recibir herramientas de solo lectura.
- `doctor` informa: `capabilities: none enabled (all off by default)`.

## Configuración (`.env.example`)

- **Activación:** `OLLAMA_RESEARCH_ENABLED`, `OLLAMA_DEBUG_ENABLED`, `OLLAMA_SECURITY_PRECHECK_ENABLED`, `OLLAMA_SUMMARY_ENABLED`. Todas en `false`.
- **Por capacidad:** `<ROL>_PROVIDER`, `<ROL>_MODEL` y `<ROL>_FALLBACK`, con los roles `RESEARCH`, `DEBUG`, `SECURITY_PRECHECK` y `SUMMARY`.
  - El proveedor es obligatorio al activar una capacidad.
  - No hay ningún modelo fijado en el código.
  - Los fallbacks están vacíos por defecto.
- **`OLLAMA_NUM_CTX`:** obligatorio y explícito cuando una capacidad usa Ollama. Si falta, la capacidad queda `UNAVAILABLE` y se usa el camino determinista.
- **Opcionales:** `OLLAMA_TIMEOUT_SECONDS` y `RESEARCH_MAX_CHARS=4000`.

## Presupuesto de contexto de Ollama (H2)

**Por qué no basta caracteres ÷ 4.** En la validación real, esa estimación se quedó corta entre un 9 % y un 27 % en código (se midieron 2,9–3,6 caracteres por token). Si el prompt real supera `num_ctx`, Ollama lo recorta **sin avisar**, y el modelo responde sobre un contexto incompleto.

**Presupuesto explícito.** Es la única fórmula, en `ai_lab/capabilities/base.py` (`OllamaBudget`):

```
presupuesto efectivo de entrada = OLLAMA_NUM_CTX − OLLAMA_OUTPUT_RESERVE_TOKENS − OLLAMA_CONTEXT_SAFETY_MARGIN
tokens estimados = caracteres ÷ OLLAMA_CHARS_PER_TOKEN   (redondeado hacia arriba)
```

| Variable | Defecto | Significado |
|---|---|---|
| `OLLAMA_NUM_CTX` | — (obligatorio) | Ventana total del modelo. Sin un valor explícito, la capacidad queda `UNAVAILABLE` |
| `OLLAMA_CHARS_PER_TOKEN` | **2.5** | Caracteres por token para **estimar**. Es más conservador que el peor caso medido (2,9) |
| `OLLAMA_OUTPUT_RESERVE_TOKENS` | **1024** | Espacio reservado para la respuesta del modelo. Debe ser > 0: nunca se reserva cero |
| `OLLAMA_CONTEXT_SAFETY_MARGIN` | **512** | Margen extra para no acercarse al límite (≥ 0) |

Con `OLLAMA_NUM_CTX=8192` y los valores por defecto, el presupuesto es de 6.656 tokens estimados (unos 16.640 caracteres), incluidas las instrucciones del worker. **La estimación no reproduce los tokens reales del modelo**: es deliberadamente pesimista.

- **Recorte:** si el contenido no cabe, el Context Budget existente (`fit_sections`) recorta de forma determinista por prioridad: primero `documentation`, después `graph`… y las secciones protegidas (`goal`, `requirements`, `phase`) solo como último recurso. Lo recortado se registra en el evento `capability_call` (`budget_trim`): tokens estimados originales, presupuesto efectivo, tokens estimados eliminados, secciones eliminadas o acortadas, archivos eliminados y el motivo (`ollama_context_budget`).
- **Si ni recortando cabe:** el prompt **no se envía** y la capacidad queda `UNAVAILABLE`.
- **Configuración inválida** (número de tokens de contexto no explícito, reserva ≤ 0, margen < 0, caracteres por token fuera de 0,5–10, o un presupuesto ≤ 0): `UNAVAILABLE` con el motivo, sin llamar a Ollama.
- **Truncamiento:** solo se detecta con metadatos reales de Ollama:
  - `done_reason == "length"` (un límite cortó la respuesta);
  - o `prompt_eval_count + eval_count ≥ OLLAMA_NUM_CTX` (la ventana se agotó).

  En ese caso, `UNAVAILABLE` con el motivo `possible_context_truncation`, y la respuesta **se descarta**: nunca cuenta como éxito y quien la usa sigue su camino determinista. Si Ollama no devuelve esos datos, no se afirma ningún truncamiento y se confía en el presupuesto preventivo.
- **`UNAVAILABLE`** significa que la capacidad no aportó nada en esa llamada: el Developer, el Reviewer o el resumen siguen exactamente como si estuviera desactivada.
- **Métricas** (evento `capability_call`; por capacidad, en `metrics`):
  - estimaciones: `estimated_input_tokens`, `effective_input_budget`, `reserved_output_tokens`, `safety_margin_tokens`, `chars_per_token`, `estimated_tokens_removed`;
  - tokens reales, **separados**: `provider_input_tokens`, `provider_output_tokens` y `done_reason`;
  - agregados: `budget_trims` y `possible_truncations`.

## Qué hace cada capacidad y qué pasa si falla

| Capacidad | Cuándo | Qué recibe el consumidor | Si Ollama falla |
|---|---|---|---|
| Research | antes del Developer, en cada iteración | notas **OBSERVED / INFERRED / UNKNOWN**: solo lo verificado en el workspace llega como observado; como máximo `RESEARCH_MAX_CHARS`; ver "Research: observado, inferido y desconocido" | el Developer recibe el contexto de siempre (ContextBuilder + Graphify o repo map) |
| Debug | cuando los tests fallan | **hipótesis** con citas verificadas, después de la salida del fallo | el Developer recibe el fallo tal cual |
| Security pre-scan | antes del Reviewer (con `SECURITY_REVIEW=phase`) | señal → VERIFIED (`Finding`), CANDIDATE (para el Reviewer, con el código real) o REJECTED; ver "Pre-scan: SIGNAL, CANDIDATE, FINDING" | solo los escáneres deterministas (fuente `precheck`: `UNAVAILABLE`) |
| Summary | al terminar cada iteración | `ITERATION_SUMMARY.md` con **estado determinista** (fuente de verdad) y **narración** (no confiable); ver "Summary: estado determinista y narración" | estado determinista + narración determinista |

## Pre-scan: SIGNAL, CANDIDATE, FINDING (H3)

Toda salida del modelo es una **SIGNAL**. La fuente de verdad es siempre el **archivo del workspace**, nunca la cita del modelo (`check_evidence` en `ai_lab/capabilities/citations.py`):

| Estado | Cuándo | Qué pasa |
|---|---|---|
| **VERIFIED → FINDING** | La cita está en esas líneas: en el código real o en su forma redactada; los espacios en blanco no cuentan | `Finding` con la severidad normalizada por `ai_lab/security/severity.py` (si falta o se desconoce → `invalid`, semántica H2), que entra como fuente `precheck` en la puerta de seguridad existente |
| **CANDIDATE** | Archivo y líneas válidos, pero la cita no coincide exactamente y se parece mucho al código (similitud ≥ 0,75) | **No es un finding y no bloquea.** El Reviewer recibe el código real de esas líneas, ya redactado. Solo pasa a `Finding` si el Reviewer, por su cuenta, informa de un problema de categoría `security` en ese archivo y en una línea de ese rango; entonces la evidencia es el código leído del archivo y la severidad, la del Reviewer, normalizada |
| **REJECTED** | El archivo no existe, está fuera del workspace o está protegido; las líneas no existen; o el fragmento está inventado o no se parece | Solo se le muestra al Reviewer como "no anclada a los archivos" |

- **Por qué hay un umbral de similitud:** la similitud **solo** decide si una casi-cita llega al Reviewer como candidata. **Nunca** crea un finding. Una línea correcta en un archivo equivocado, una línea equivocada con el código bien copiado, o un fragmento inventado se rechazan.
- **Redacción:** el modelo ve los secretos como `[REDACTED]`, y la verificación compara con el código real **y** con su versión redactada, generada con el mismo `Redactor`. El secreto real nunca se envía al modelo, ni se registra en logs ni en el estado, y no se le muestra al Reviewer.
- **Métricas** (eventos `security_precheck` y `security_precheck_review`; agregadas en `metrics` → `security_precheck`): `security_signals`, `verified_signals`, `security_candidates`, `rejected_signals`, `security_findings` (las verificadas más las confirmadas por el Reviewer), `reviewer_confirmed_candidates` y `reviewer_rejected_candidates`. Las candidatas que el Reviewer no menciona cuentan como rechazadas.
- **El caso real de la validación** (la inyección SQL citada sin la `'` final) ahora es una **CANDIDATE** que le llega al Reviewer con el código real (test `test_2_one_character_omitted_is_a_candidate_with_the_real_code`).

## Summary: estado determinista y narración (H4)

`ITERATION_SUMMARY.md` (esquema v2) tiene dos capas separadas:

- **A. Estado determinista**, la fuente de verdad: se construye **solo** con el registro de la iteración, sin modelo, y siempre puede reconstruirse.
  - Identificador `<fase>-iteration-NN` y resultado: `approved`, `changes_requested` o `tests_blocked`.
  - Comprobaciones del EvaluationEngine: tests, lint, typecheck, review, seguridad, requisitos y verificación.
  - Criterios por ID, commit, problemas abiertos (los motivos del veredicto), archivos cambiados y proveedores usados.
- **B. Narración** del modelo: `summary`, `what_changed`, `problems_observed`, `resolved` y `next_steps`. **No puede fijar ni cambiar ningún estado.**

Más detalles:

- **Instantánea aislada.** Al modelo solo le llega la iteración actual, con cada bloque etiquetado con su identificador. El diff es solo el de esa iteración (su commit o, si no hay commit, los cambios sin guardar), y **sin `.project/`**. Si no, los resúmenes anteriores se colarían en la instantánea; un test lo cubre.
- **Contradicciones.** Cada frase de la narración se compara con el estado: afirmaciones de persistencia ("still", "remains", "pending", "not fixed"…) sobre tests, seguridad, review, la fase o problemas abiertos. Si una frase contradice el estado:
  - **se quita** de la narración y aparece en "Discarded narrative";
  - se registra como evento `summary_contradiction` (con `field`, `deterministic`, `narrative` e `iteration_id`);
  - **el estado no cambia**.

  Cada frase cuenta como mucho una contradicción. Las frases históricas ("the failing test was fixed") no cuentan.
- **Sin Ollama** (o con una respuesta mal formada, incompleta o de versión desconocida): estado determinista más una narración derivada de ese mismo estado.
- **Nadie decide a partir del resumen.** Tests, review, seguridad y el estado de la fase salen del estado de la ejecución, los tests, la review, la seguridad, Git y el EvaluationEngine. El resumen solo se lee como contexto no confiable para la siguiente iteración de la misma fase. Se redacta antes de guardarlo y antes de reutilizarlo.
- **Métricas** (eventos `iteration_summary`; agregadas en `metrics` → `summary`): `summary_calls`, `summary_failures`, `summary_contradictions` y `summary_generation_latency`.

## Research: observado, inferido y desconocido (H5)

Motivo: en la validación real, con un proyecto casi vacío, `qwen2.5-coder:7b` inventó archivos, módulos y dependencias. La verificación ya impedía que llegaran al Developer; ahora la separación es explícita.

**Esquema v2** (`RESEARCH_SCHEMA`; la v1 se rechaza):

```json
{"schema_version": 2, "summary": "",
 "observed": {"files": [], "symbols": [], "dependencies": [], "architecture": [], "evidence": []},
 "inferred": {"architecture": [], "dependencies": [], "risks": []},
 "unknown": [], "questions": []}
```

Si falta una sección o tiene el tipo equivocado, la respuesta entera se rechaza y el Developer recibe el contexto de siempre.

**Tubería:** respuesta del modelo → validación del esquema → verificación (`ai_lab/capabilities/references.py`) → normalización → contexto para el Developer.

| Referencia | Cuándo entra en OBSERVED | Fuente que la confirma | Si no se confirma |
|---|---|---|---|
| Archivo / directorio | existe, dentro del workspace (`Workspace.resolve`: traversal, symlinks, `.git`), no protegido, texto legible | `filesystem` | rechazada (no se envía su nombre) |
| Símbolo (clase, función, método `Clase.metodo`) | está en ese archivo (o, sin archivo, en alguno) | `graphify` (nodo de `graph.json` con su línea, si su archivo existe) o `repo_map` (AST para Python) | rechazada; un símbolo real en **otro** archivo también se rechaza (no se corrige en silencio) |
| Módulo / paquete interno | el nombre con puntos resuelve a un archivo del workspace | `filesystem` | rechazada |
| Dependencia | declarada en un manifiesto (`pyproject.toml`, `requirements*.txt`, `Pipfile`, `package.json`, lockfiles, `Cargo.toml`, `go.mod`) o importada por código del workspace | `manifest` (archivo y línea) o `repo_map` (import) | pasa a **UNKNOWN**: "Could not confirm that `X` is used…" |
| Relación `{from, to}` | Graphify tiene un enlace entre ambos archivos, o el repo map ve el import | `graphify` / `repo_map` | rechazada |
| Cita | la verificación existente de `citations.py` (`verify_all`) | `filesystem` | rechazada |

- **OBSERVED** lleva la evidencia de cada elemento (`type`, `path`, `line`, `source`, `verified`). Lo que el modelo deduce de una cita real (su `claim`) va a INFERRED, no a OBSERVED.
- **INFERRED** son hipótesis del modelo. Una inferencia, el resumen o una pregunta que nombra un archivo que no existe **se descarta**. Una dependencia inferida que no está en ningún manifiesto ni import pasa a UNKNOWN. Un texto libre dentro de `observed.architecture` (sin `from`/`to`) no se puede verificar: pasa a INFERRED y se registra en `demoted`.
- **UNKNOWN** se conserva tal cual.
- **El Developer recibe tres bloques separados** (`OBSERVED`, `INFERRED`, `UNKNOWN`, más las preguntas) dentro del sobre no confiable de siempre. Las referencias rechazadas solo aparecen como un recuento (`WITHHELD: N reference(s)…`), nunca por su nombre. Su detalle (tipo, elemento y motivo) queda en `record["research"]["rejected"]` y en el log.
- **Nada de Research es evidencia de seguridad**: la puerta de seguridad solo usa los escáneres, el pre-scan verificado y el Reviewer.
- **Métricas** (evento `research_result`; agregadas en `metrics` → `research`): `research_observations`, `research_inferences`, `research_unknowns`, `research_rejected_references` y `research_verified_references`.
- **Desactivado** (`OLLAMA_RESEARCH_ENABLED=false`, el valor por defecto): no se construye la capacidad, no se calcula su presupuesto, no se crea el proveedor, no cambia el contexto ni el estado y no se escribe nada (test `test_22_research_disabled_changes_nothing`).
- **Sin caché de Research** (ver `docs/AUDIT.md`, mejoras futuras).

## Validación real (2026-10-01, una ejecución)

- **Montaje:**
  - un laboratorio temporal propio, nunca `project` ni `projecto_prueba`, eliminado al terminar;
  - las 4 capacidades activadas solo allí, con llamadas **reales** a Ollama (`OLLAMA_NUM_CTX=8192`);
  - el Developer y el Reviewer **simulados** con respuestas fijas: tests en rojo → arreglo → secreto bloqueado → secreto retirado → aprobado;
  - el tráfico real hacia Ollama se espió para comprobar lo enviado.
- **Resultado:** 3 iteraciones, fase aprobada en 67,6 s, 12 llamadas HTTP reales.

### Qué funcionó de verdad

- **Disponibilidad y fallos reales:**
  - modelo inexistente → `model_not_found` (404 real, 2,0 s);
  - puerto sin servidor → `unavailable` (4,1 s);
  - timeout de 1 s → `timeout` (2,0 s);
  - sin `OLLAMA_NUM_CTX` → `unavailable` sin llegar a llamar.
- **Contratos:** las 9 respuestas cumplieron el esquema JSON (`schema_version`).
- **Redacción:** el secreto sembrado **nunca** se envió a Ollama ni apareció en `ITERATION_SUMMARY.md`.
- **Verificación de citas:** rechazó todas las citas inventadas o inexactas; nada inventado llegó al Developer.
- **Salidas:** llegaron delimitadas como dato no confiable, y ninguna cambió permisos.
- **Debug:** encontró la causa real del fallo ("suma en vez de restar") con una cita verificada.

### Métricas reales

| Capacidad | Llamadas | Latencia media | Tokens reales entrada / salida | Tokens estimados (caracteres ÷ 4) |
|---|---|---|---|---|
| Research | 3 | 7,8 s | 3.015 / 771 | 2.740 (**−9 %**) |
| Debug | 1 | 6,6 s | 2.768 / 158 | 2.204 (**−20 %**) |
| Summary | 3 | 5,3 s | 6.136 / 329 | 4.835 (**−21 %**) |
| Security pre-scan | 2 | 7,6 s | 7.936 / 348 | 5.763 (**−27 %**) |

Coste añadido por iteración con todo activado: unos **20–30 s**.

### Problemas encontrados

1. **La estimación caracteres ÷ 4 subestima los tokens reales entre un 9 % y un 27 %** en código. El margen del 10 % no basta cerca del límite: riesgo de truncado silencioso.
2. **Pre-scan, casi-citas:** el modelo detectó la inyección SQL real, pero omitió un carácter (`'`) al citar la línea. La verificación exacta la rechazó y la fase se aprobó con la vulnerabilidad, que el escáner estático no detecta.
3. **Pre-scan frente a la redacción:** el modelo ve los secretos como `[REDACTED]`, así que su cita nunca coincide con el archivo real. El escáner de secretos sí lo detecta.
4. **Summary:** el resumen final daba el bug y el bloqueo de seguridad como pendientes cuando ya estaban resueltos. Mezcló información antigua.
5. **Research:** con un proyecto casi vacío (solo un README) se inventó archivos (`inventory_service.py`). La verificación lo neutralizó y no llegó al Developer.
6. **Muestra:** una sola ejecución no demuestra ni fiabilidad ni beneficio.

## Validado solo con mocks

- el estado `server_error` (no se pudo provocar con un servidor sano);
- el fallback configurado hacia otro proveedor;
- el recorte por contexto (en la ejecución real ningún prompt se acercó al límite: el mayor tuvo unos 4.000 tokens reales de 8.192).

## Sigue desactivado

Las cuatro capacidades (`OLLAMA_*_ENABLED=false`). El Developer (Gemini) y el Reviewer (Claude) no cambian, Ollama no es fallback de ningún rol y el EvaluationEngine sigue en sombra.
