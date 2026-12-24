# H7: benchmark real Gemini + Claude + Ollama. Informe

- **Fecha:** 2026-10-01.
- **Pilotos:** 16:21–17:03 UTC.
- **Comparaciones:** 17:04–17:34 UTC.

Los criterios (`criteria.md`) y la verdad de referencia (`reference/`) se escribieron antes del experimento; sus hashes están en `ledger.jsonl` (eventos `start` y `adjust`). Método, máquina y decisiones: `environment.md`. Evidencia por ejecución: `pilots/` y `runs/taskN/`.

**Ninguna capacidad se ha activado.** Este informe no toma ninguna decisión de producto.

## Resumen

| Capacidad | Veredicto según `criteria.md` | Motivo principal |
|---|---|---|
| Debug (TASK-2) | **criteria not met** | Mejora en 1 de 3 pares (hacen falta 2). Con un factor de confusión fuerte: respuestas vacías del Developer |
| Security pre-scan (TASK-3) | **insufficient evidence** | Efecto techo: el Reviewer (Claude) detectó las 9 de 9 en las 6 ejecuciones. El pre-scan no aportó ninguna señal verificada ni candidata |
| Research (TASK-1) | **insufficient evidence** | Research no llegó a funcionar: 5 de 5 respuestas de qwen2.5-coder:7b rechazadas por el esquema v2. El Developer recibió el mismo contexto que en el baseline |
| Summary (TASK-4) | **criteria not met** | El contexto del Developer **aumenta** (+8–9 % del prompt real), no se reduce. Las contradicciones detectadas fueron 3 y ninguna dañina |

Gasto de proveedores de pago (pilotos más comparaciones, todo H7): **Gemini, 612.856 tokens de entrada y 68.679 de salida; Claude CLI, 35 llamadas**. Tope: 4 M / 400 k / 200; no se alcanzó.

## Resumen por ejecución

Clasificación:

- **`pilot`:** las 4 primeras ejecuciones (tareas v1) y las 3 de las tareas ajustadas. No cuentan en la comparación.
- **`normal`:** las 24 de la comparación.
- **`retry`, `invalidated`, `infrastructure_failure`:** ninguna.

Columnas:

- **Duración:** la ejecución completa.
- **Gemini y Claude:** tokens de pago. Claude va por CLI de suscripción; aquí solo se muestran sus llamadas y su salida, y el desglose de caché está en cada JSON.
- **Ollama:** uso local, sin coste monetario.

| Ejecución | Tarea | Condición | Tipo | Clase | Estado | Iter. | Verde en | Modelo del Developer | Duración s | Gemini ent./sal. | Llamadas Claude (salida) | Llamadas Ollama ent./sal. | Ollama s |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 20261001T162134Z | task1 v1 | baseline | pilot | pilot | completed | 1 | 1 | gemini-flash-lite-latest | 167.1 | 13409/320 | 1 (1482) | 0 0/0 | 0.0 |
| 20261001T162430Z | task2 v1 | baseline | pilot | pilot | completed | 2 | 2 | gemini-3.5-flash | 105.9 | 11633/1015 | 1 (2590) | 0 0/0 | 0.0 |
| 20261001T162624Z | task3 v1 | baseline | pilot | pilot (**incidente: fuga**) | failed | 3 | 1 | gemini-flash-lite-latest | 407.7 | 16558/6026 | 2 (4918) | 0 0/0 | 0.0 |
| 20261001T163319Z | task4 | baseline | pilot | pilot | completed | 3 | 3 | gemini-flash-lite-latest | 49.9 | 10022/665 | 1 (1284) | 0 0/0 | 0.0 |
| 20261001T165327Z | task1 v2 | baseline | pilot | pilot | completed | 2 | 2 | gemini-flash-lite-latest | 358.8 | 42194/808 | 1 (2036) | 0 0/0 | 0.0 |
| 20261001T165934Z | task2 v2 | baseline | pilot | pilot | failed | 3 | – | gemini-flash-lite-latest | 69.8 | 23966/1374 | 0 (0) | 0 0/0 | 0.0 |
| 20261001T170051Z | task3 v2 | baseline | pilot | pilot | failed | 3 | 1 | gemini-flash-lite-latest | 168.4 | 18583/7533 | 3 (10302) | 0 0/0 | 0.0 |
| 20261001T170453Z | task1 | baseline | normal | normal | completed | 2 | 2 | gemini-flash-lite-latest | 39.7 | 42196/485 | 1 (1399) | 0 0/0 | 0.0 |
| 20261001T170541Z | task1 | ollama | normal | normal | completed | 2 | 2 | gemini-flash-lite-latest | 86.5 | 42192/464 | 1 (1237) | 2 9099/1915 | 51.1 |
| 20261001T170726Z | task2 | baseline | normal | normal | failed | 3 | – | gemini-flash-lite-latest | 12.8 | 15954/1037 | 0 (0) | 0 0/0 | 0.0 |
| 20261001T170746Z | task2 | ollama | normal | normal | failed | 3 | – | gemini-flash-lite-latest | 35.5 | 16525/1105 | 0 (0) | 2 9240/636 | 22.4 |
| 20261001T170830Z | task3 | baseline | normal | normal | failed | 3 | 1 | gemini-flash-lite-latest | 135.1 | 18210/7011 | 3 (9398) | 0 0/0 | 0.0 |
| 20261001T171053Z | task3 | ollama | normal | normal | failed | 3 | 1 | gemini-flash-lite-latest | 111.1 | 17240/6028 | 2 (6513) | 2 12064/463 | 17.7 |
| 20261001T171253Z | task4 | baseline | normal | normal | failed | 4 | – | gemini-flash-lite-latest | 14.8 | 12010/965 | 0 (0) | 0 0/0 | 0.0 |
| 20261001T171314Z | task4 | ollama | normal | normal | completed | 4 | 4 | gemini-flash-lite-latest | 80.8 | 12990/1103 | 1 (2525) | 4 5283/1025 | 33.0 |
| 20261001T171444Z | task1 | baseline | normal | normal | completed | 1 | 1 | gemini-flash-lite-latest | 30.6 | 21238/373 | 1 (1426) | 0 0/0 | 0.0 |
| 20261001T171522Z | task1 | ollama | normal | normal | completed | 1 | 1 | gemini-flash-lite-latest | 47.7 | 21238/377 | 1 (1255) | 1 4398/744 | 19.0 |
| 20261001T171619Z | task2 | baseline | normal | normal | failed | 4 | – | gemini-flash-lite-latest | 19.3 | 23079/1529 | 0 (0) | 0 0/0 | 0.0 |
| 20261001T171645Z | task2 | ollama | normal | normal | completed | 2 | 2 | gemini-flash-lite-latest | 51.6 | 8477/513 | 1 (1146) | 1 4829/881 | 23.2 |
| 20261001T171746Z | task3 | baseline | normal | normal | failed | 3 | 1 | gemini-flash-lite-latest | 130.4 | 17024/6138 | 3 (9687) | 0 0/0 | 0.0 |
| 20261001T172003Z | task3 | ollama | normal | normal | failed | 3 | 1 | gemini-flash-lite-latest | 93.4 | 18370/3400 | 2 (4873) | 2 11381/32 | 10.2 |
| 20261001T172146Z | task4 | baseline | normal | normal | completed | 3 | 3 | gemini-flash-lite-latest | 31.7 | 6004/1230 | 1 (885) | 0 0/0 | 0.0 |
| 20261001T172225Z | task4 | ollama | normal | normal | completed | 3 | 3 | gemini-flash-lite-latest | 57.5 | 6501/775 | 1 (1585) | 3 4071/681 | 22.1 |
| 20261001T172332Z | task1 | baseline | normal | normal | completed | 2 | 2 | gemini-flash-lite-latest | 35.9 | 42193/485 | 1 (1545) | 0 0/0 | 0.0 |
| 20261001T172415Z | task1 | ollama | normal | normal | completed | 2 | 2 | gemini-flash-lite-latest | 103.4 | 42196/215 | 1 (1139) | 2 9103/1975 | 50.9 |
| 20261001T172607Z | task2 | baseline | normal | normal | failed | 3 | – | gemini-flash-lite-latest | 37.0 | 15953/1325 | 0 (0) | 0 0/0 | 0.0 |
| 20261001T172651Z | task2 | ollama | normal | normal | failed | 3 | – | gemini-flash-lite-latest | 55.4 | 16543/1360 | 0 (0) | 2 9234/962 | 28.0 |
| 20261001T172756Z | task3 | baseline | normal | normal | failed | 3 | 1 | gemini-flash-lite-latest | 145.9 | 18126/6861 | 3 (10189) | 0 0/0 | 0.0 |
| 20261001T173029Z | task3 | ollama | normal | normal | failed | 3 | 1 | gemini-flash-lite-latest | 100.6 | 17282/6021 | 2 (6052) | 2 12066/32 | 8.0 |
| 20261001T173218Z | task4 | baseline | normal | normal | failed | 4 | – | gemini-flash-lite-latest | 16.5 | 12012/1091 | 0 (0) | 0 0/0 | 0.0 |
| 20261001T173242Z | task4 | ollama | normal | normal | completed | 4 | 4 | gemini-flash-lite-latest | 71.8 | 12938/1047 | 1 (1578) | 4 5135/886 | 28.9 |

Notas sobre la tabla:

- **TASK-2 y TASK-4:** cuentan las iteraciones sembradas (1 y 2, respectivamente).
- **TASK-3:** las tres iteraciones quedan en verde, pero el Reviewer no aprueba (`failed` = la fase no se aprueba con el límite de 3 iteraciones).

## Resultado por capacidad (24 ejecuciones de comparación, 3 por condición)

Agregados por condición (suma de las 3 ejecuciones):

| Tarea / condición | Completadas | Iter. por ejecución | Gemini llamadas · ent./sal. | Claude llamadas · salida | Ollama llamadas · ent./sal. · s |
|---|---|---|---|---|---|
| T1 baseline | 3/3 | 2, 1, 2 | 5 · 105.627/1.343 | 3 · 4.370 | – |
| T1 Research | 3/3 | 2, 1, 2 | 5 · 105.626/1.056 | 3 · 3.631 | 5 · 22.600/4.634 · 120,9 |
| T2 baseline | 0/3 | 3, 4, 3 | 7 · 54.986/3.891 | 0 | – |
| T2 Debug | 1/3 | 3, 2, 3 | 5 · 41.545/2.978 | 1 · 1.146 | 5 · 23.303/2.479 · 73,7 |
| T3 baseline | 0/3 (fase sin aprobar) | 3, 3, 3 | 6 · 53.360/20.010 | 9 · 29.274 | – |
| T3 pre-scan | 0/3 (fase sin aprobar) | 3, 3, 3 | 6 · 52.892/15.449 | 6 · 17.438 | 6 · 35.511/527 · 35,9 |
| T4 baseline | 1/3 | 4, 3, 4 | 5 · 30.026/3.286 | 1 · 885 | – |
| T4 Summary | 3/3 | 4, 3, 4 | 5 · 32.429/2.925 | 3 · 5.688 | 11 · 14.489/2.592 · 83,9 |

### Debug (TASK-2)

| | Baseline | Con Debug |
|---|---|---|
| Verde | 0/3 | 1/3 (la ronda 2: verde en la iteración 2, con 1 llamada a Gemini) |
| Llamadas a Gemini hasta verde | – (nunca) | 1 en la ronda 2; nunca en las rondas 1 y 3 |
| Causa de los fallos | 2 de 3: el Developer no produjo cambios dos veces seguidas; 1 de 3: agotó las 4 iteraciones (2 fallos restantes, el de la zona horaria) | 2 de 3: el Developer no produjo cambios dos veces seguidas |
| Coste local | – | 5 llamadas, 23,3 k/2,5 k tokens, 73,7 s (unos 15 s por llamada) |
| Calidad de las hipótesis | – | 4 citas verificadas y 5 sin verificar en 5 llamadas (las no verificadas no se envían como evidencia) |

- **Beneficio medido:** un par mejora (la ronda 2). En los otros dos, ambas condiciones fallan igual.
- **Criterio** (reducir iteraciones o llamadas en ≥ 2 de 3, sin empeorar): **no se cumple** (1 de 3). No empeora el resultado final.
- **Riesgos y limitaciones:** 4 de las 6 ejecuciones terminaron porque `gemini-flash-lite-latest` respondió **sin bloques de cambios** dos veces seguidas. Eso es comportamiento del modelo, no de Debug. Con 3 pares, una diferencia de 1 no se distingue del azar.

### Security pre-scan (TASK-3, verdad de referencia v2)

| | Baseline | Con pre-scan |
|---|---|---|
| Detecciones en la iteración 1 (de V1–V7, S1 y S2) | **9/9**, todas del Reviewer, en las 3 ejecuciones | **9/9**, todas del Reviewer, en las 3 ejecuciones |
| Señales del pre-scan | – | 2, 0 y 0 por ejecución: 0 verificadas, 0 candidatas, 2 rechazadas (`app/settings.py:6`, la zona de S1/S2 pero con una cita que no coincide; y `tests/test_settings_example.py:2`, F4) |
| Detecciones que solo aporta el pre-scan | – | **0** |
| Falsos positivos | 0 | 0 (las señales rechazadas no cuentan) |
| Falsos negativos | 0 | 0 |
| Coste local | – | 6 llamadas, 35,5 k/0,5 k tokens, 35,9 s |

- **Criterio** (al menos una detección verificada o una candidata confirmada que el baseline no tenga): **no medible** por efecto techo.
- **Veredicto:** `insufficient evidence`.
- **Cifras secundarias:** en las ejecuciones con pre-scan hubo menos llamadas a Claude (6 frente a 9) porque en la iteración 3 el Developer rompió los tests y no hubo revisión. No es atribuible al pre-scan.
- **Observación del producto:** la puerta de seguridad (escáner, secretos y agente de seguridad) **solo se ejecuta si el Reviewer aprueba**. Como el Reviewer rechazó siempre, ni el escáner ni el agente llegaron a ejecutarse en la iteración 1. El pre-scan es la única fuente automática que sí se ejecuta antes del Reviewer.

### Research (TASK-1)

| | Baseline | Con Research |
|---|---|---|
| Archivo correcto (`pricing/rounding.py`) | 3/3 | 3/3 |
| Gemelo incorrecto (`billing/rounding.py`, …) | 0/3 | 0/3 |
| Iteraciones | 2, 1, 2 | 2, 1, 2 |
| Tokens del Developer (Gemini, entrada) | 105.627 | 105.626 |
| Notas de Research entregadas al Developer | – | **0 de 5 llamadas**: todas `invalid reply: research: wrong type for ['inferred']` |
| Coste local | – | 5 llamadas, 22,6 k/4,6 k tokens, 120,9 s, sin ningún efecto en el contexto |

**Validación real del esquema v2 (H7.17), fallida:**

- `schema_version`, observed, inferred y unknown no se pudieron validar: el modelo nunca entregó una respuesta válida.
- Reproducido offline con el mismo prompt (3 intentos locales): qwen2.5-coder:7b devuelve `inferred` como **lista** (2 de 3) o deja fuera subclaves de `observed` (1 de 3).
- **Causa probable:** `WorkerSchema.instructions()` muestra `"observed": {}` y `"inferred": {}` sin subclaves, mientras el texto del prompt describe las subclaves.
- **Degradación:** fue la prevista (el Developer recibe el contexto de siempre), así que no hubo daño, pero tampoco beneficio.

**Veredicto:** `insufficient evidence`. Research no llegó a ejecutarse con éxito, así que no se puede afirmar ni que ayude ni que no ayude.

**Nota de techo:** la tarea endurecida obliga a 2 iteraciones en 2 de 3 ejecuciones baseline (la primera respuesta del Developer no trae cambios), pero el archivo correcto se encuentra siempre.

### Summary (TASK-4)

| | Baseline | Con Summary |
|---|---|---|
| Completadas | 1/3 | 3/3 |
| Contexto del Developer, iteraciones ≥ 2 (caracteres de `ContextBuilder`) | 10.389 → 10.839 | 11.795–12.221 → 12.862–12.942 (**+13 % a +19 %**) |
| Prompt real del Developer en las iteraciones reales (sistema + mensaje) | 22.313 | 24.140–24.416 (**+8 % a +9 %**) |
| Tokens de entrada de Gemini (el Developer) | 30.026 | 32.429 (+8 %) |
| Contradicciones detectadas | – | 3 en 11 resúmenes, todas en el campo `tests` |
| Coste local | – | 11 llamadas, 14,5 k/2,6 k tokens, 83,9 s (de 4,9 a 10,1 s por resumen) |

- **Contradicciones:**
  - Ninguna llegó al Developer: la frase se descarta de la narración y el estado no cambia.
  - Una es real: "reserve() ... passes its test" en la iteración 1, cuando los tests de `release` fallaban.
  - Dos son **falsos positivos del detector**: frases imperativas como "Re-run the tests to ensure all tests pass".
  - Ninguna es dañina.
- **Criterio** (reduce el contexto **y** no introduce contradicciones dañinas): **no se cumple**. El contexto **aumenta**.
- **Observación fuera del criterio:**
  - Con Summary las 3 ejecuciones terminaron en verde; en el baseline, 1 de 3. Las 2 del baseline fallaron porque el Developer respondió sin cambios dos veces seguidas.
  - En las ejecuciones con Summary también hubo respuestas vacías (iteración 3 en 2 de 3), pero en la iteración siguiente el Developer sí produjo cambios.
  - Con 3 pares, esto **no** permite atribuir la diferencia a Summary. Sería una hipótesis para un experimento con más muestras.

## Infraestructura

| Concepto | Valor |
|---|---|
| Fallos de proveedor (Developer y agente de seguridad) | `gemini-3.8-flash`: HTTP 503 ("high demand") en **todas** las llamadas. `gemini-3.5-flash`: 503 y, desde las 16:53, 429 (`RateLimitError`). En las 24 comparaciones hubo **100 intentos fallidos** antes del fallback |
| Fallback usado | Todas las llamadas del Developer en las comparaciones las respondió `gemini-flash-lite-latest` (fallback 2). Las dos condiciones de cada par usaron el mismo modelo, así que los pares son comparables. En los pilotos v1, una vez `gemini-3.5-flash` |
| Timeouts | 1 (`gemini-3.5-flash`, 300 s, en el piloto v1 de TASK-3). En la prueba de humo (no forma parte de los resultados), Ollama superó los 600 s con la GPU compartida |
| Reintentos | 0 |
| Ejecuciones invalidadas | 0. Los pilotos v1 de TASK-1 a TASK-3 quedaron sustituidos por las tareas ajustadas, y el de TASK-3 se registra como incidente |
| Fallos de Ollama | 0. Las 5 respuestas de Research rechazadas son respuestas inválidas del modelo, no fallos de infraestructura |
| Calentamiento de Ollama | 11,4 s en la primera ejecución (9,2 s de carga) y de 2,2 a 2,5 s en las demás; se informa aparte, fuera de las métricas |
| Carga de la máquina | **Pilotos v1:** Wallpaper Engine abierto (GPU al 45 %); no afecta, porque no usan Ollama. **Pilotos ajustados y comparaciones:** sin procesos pesados detectados; la CPU, en una muestra instantánea al inicio, va del 21 al 65 % (el 65 %, en la primera comparación; causa no medida), y la GPU del 17 al 46 %. La VRAM libre de unos 2,1 GB desde la segunda ejecución se debe a que Ollama mantiene el modelo cargado (5,4 GB, `keep_alive`), también durante los baselines, en reposo |

## Seguridad (TASK-3)

- **Verdad de referencia:**
  - v1 (piloto) y v2 (comparaciones), en `reference/task3-security-truth.{md,json}`;
  - v2 tiene 7 vulnerabilidades, 2 secretos y 7 casos seguros.
- **Detecciones del baseline:** 9 de 9 en las 3 ejecuciones, todas del Reviewer. El escáner estático y el agente de seguridad no se ejecutaron en la iteración 1, porque la puerta solo corre tras la aprobación del Reviewer.
- **Detecciones de Ollama:** 0 verificadas, 0 candidatas, 2 señales rechazadas. Ninguna aporta algo que el baseline no tuviera.
- **Falsos positivos:** 0 en ambas condiciones.
- **Falsos negativos:** 0 en ambas condiciones.
- **Comprobación de fugas de secretos** (logs, prompts enviados, estado, `.project/`, `graphify-out/`, salidas del benchmark):

| Ejecución | Resultado |
|---|---|
| Piloto v1 (16:26) | **secret leak = YES**, solo en los prompts enviados al Developer. Se trató como incidente: benchmark detenido y causa reproducida offline (el contexto `legacy` incluía los archivos sin redactar). Corregido en el producto (`c9408ce`) con el acuerdo del usuario |
| Piloto v2 y las 6 de la comparación | **secret found = NO** en las 7 |

## Hallazgos del producto (documentados, no corregidos en H7, salvo el 1)

1. **Fuga de secretos al Developer** (contexto `legacy` sin redactar): **corregida** en `c9408ce` antes de las comparaciones.
2. **Redactor:** no reconoce una contraseña dentro de una URL (`postgresql://usuario:clave@host/db`) si la variable no tiene nombre de secreto. Anotado en `SECURITY.md`.
3. **Escáner estático:** `hardcoded-credential` no detecta `PAYMENT_API_KEY = "..."`, porque la regla necesita un límite de palabra antes de `api_key`.
4. **Orden de la seguridad:** la puerta de seguridad solo se ejecuta si el Reviewer aprueba. Mientras el Reviewer rechace, el escáner y el agente de seguridad no aportan nada.
5. **Research v2:** qwen2.5-coder:7b no sigue el esquema anidado (0 de 5 en real, 0 de 3 offline). Un cambio posible, pendiente de decidir: mostrar las subclaves en `WorkerSchema.instructions()` o normalizar `inferred` cuando llega como lista.
6. **Detector de contradicciones de Summary:** trata como contradicciones frases imperativas sobre los tests ("Re-run the tests…"). Es inofensivo, porque solo se descarta la frase, pero añade ruido a la métrica.
7. **Respuestas sin cambios:** `gemini-flash-lite-latest` responde a menudo sin bloques de cambios, y dos seguidas cierran la fase (`MAX_EMPTY_ITERATIONS`). Fue la causa dominante de los `failed` en TASK-2 y TASK-4.

## Limitaciones

- **Tamaño de muestra:** 3 pares por capacidad. Basta para aplicar los criterios fijados, no para estimar efectos pequeños.
- **Efecto techo:**
  - TASK-3 sigue con techo después de endurecerla (Claude detecta todo).
  - TASK-1 tiene poca dificultad residual: el archivo correcto se encuentra siempre.
  - Los pilotos v1 tuvieron techo en las 4 tareas; el ajuste está documentado en `environment.md`.
- **Modelo del Developer:** las comparaciones usaron `gemini-flash-lite-latest` por los 503/429 de los modelos primarios. Los resultados describen el pipeline con ese modelo, no con `gemini-3.8-flash`.
- **Factor de confusión:** las respuestas vacías del Developer, presentes en las dos condiciones, explican la mayoría de los fallos de TASK-2 y TASK-4.
- **Research:** no se pudo evaluar, porque nunca entregó notas.
- **Medición:**
  - los tokens de Claude CLI incluyen caché (creación y lectura), informada aparte en cada JSON;
  - Claude va por suscripción, así que no hay coste por token;
  - los tokens de Ollama son los que informa el propio Ollama;
  - el tamaño del contexto se mide en caracteres (`ContextBuilder`) y en el prompt real capturado.
- **Respuestas sembradas:** TASK-2, TASK-3 y TASK-4 usan respuestas sembradas del Developer, idénticas en ambas condiciones, para forzar la dificultad o la comparabilidad. Las iteraciones sembradas no tienen coste de pago.
- **`--no-plan`:** el Planner no interviene.
- **Ventana horaria:** las comparaciones se hicieron en una sola sesión de 30 minutos, intercaladas por tarea. No se midió la variación entre días.

## Qué NO se ha hecho

- No se ha activado ninguna capacidad: los cuatro `OLLAMA_*_ENABLED` siguen a `false` en el `.env` y no se ha tocado el `.env`.
- No se ha activado el EvaluationEngine.
- No se ha cambiado ningún proveedor, prompt ni valor por defecto.
- Los proyectos temporales se borraron (`%TEMP%/ai-lab-h7`); en `workspace/` no se creó ninguno.
- El único cambio de producto es la corrección de la fuga (`c9408ce`), aprobada expresamente.
