# B3: auditoría previa al freeze (2026-10-07)

Auditoría de la implementación de B3 hecha por Antigravity, antes de ejecutar ninguna run (**0/12**). No se ha cambiado la hipótesis, las tareas T1–T6, los hidden tests, el calendario, la semilla ni la regla de decisión.

## Estado inicial encontrado

- Todo B3 estaba **sin commitear** (untracked). Último commit: `4e054f4` (B2). No existía ningún freeze verificable en git, aunque `PROTOCOL.md` y `STATUS.md` decían "FROZEN" / "READY".
- `PROTOCOL.md` declaraba la enmienda A1, pero las secciones 2 y 4 y `STATUS.md` seguían nombrando `qwen-2.5-coder-32b`.
- `CODEX_REVIEW.md` ("APPROVED FOR FREEZE") no tiene trazabilidad (ni prompt ni salida de Codex) y no detectó los defectos de abajo.
- No hay ninguna clave en ficheros de B3 ni en ficheros versionados (la única coincidencia, en `tests/test_ui.py`, es un valor de prueba). `.env` está ignorado por git.

## Defectos de implementación corregidos

| # | Severidad | Defecto | Corrección |
|---|---|---|---|
| 1 | Crítica | Los hidden tests se copiaban al workspace donde Claude CLI trabajaba (CONTROL y fallback) con `--dangerously-skip-permissions`: Claude podía leerlos. Además, con esa opción podía leer el repositorio entero (incluidos `tasks/*/hidden`). | El workspace contiene solo `project/`. Se puntúa en un directorio aparte con los ficheros producidos y los tests **originales**, visibles y hidden. Claude se ejecuta con `--permission-mode acceptEdits --permission-prompts none --allowedTools "Bash(python -m pytest:*)"`. Comprobado con Claude real: no puede leer un fichero canario fuera de su workspace (`Read` y `Bash` denegados). |
| 2 | Crítica | El Developer (Groq) recibía solo `goal.md`, sin el código del workspace; el Reviewer recibía `goal.md` y Patch A, pero no el workspace. El protocolo dice "Clean Initial Workspace → Developer" y "Reviewer inspects spec + Patch A + workspace". Claude, en cambio, ve el workspace. | Developer y Reviewer reciben el contenido de todos los ficheros del workspace inicial (lo mismo que ve Claude) y el nombre del fichero objetivo. Contrato de salida: el contenido completo del fichero en un bloque ```python. |
| 3 | Alta | Un error del proveedor (429, 503, timeout) abortaba la campaña sin registrar nada; la fiabilidad estaba fija en 100 %. | Un reintento tras 60 s con el mismo modelo. Si vuelve a fallar, la run se registra con `infra_failure` y, sin Patch B, se escala a Claude. La fiabilidad se calcula como las runs sin fallo de infraestructura entre 12. |
| 4 | Alta | El veto de seguridad era siempre `False` y no había veto de regresión. | Vetos relativos a CONTROL, por tarea. Seguridad: el artefacto final de TREATMENT tiene más hallazgos estáticos bloqueantes que el de CONTROL. Regresión: CONTROL pasa los tests visibles y TREATMENT no. |
| 5 | Alta | El análisis contaba como "Free Team Full Pass" un hidden full pass aunque la run se hubiera escalado; aceptaba ledgers incompletos. | Full Pass exige hidden full pass **y** que no haya escalado (como dice el protocolo: "without Claude escalation"). Con una matriz distinta de las 12 runs programadas, el resultado es `INCOMPLETE`. |
| 6 | Media | El hard cap de Claude se reiniciaba en cada proceso: al reanudar desde el ledger se podían superar las 12 invocaciones. | El contador parte de la suma de `claude_calls` del ledger. |
| 7 | Media | La clave de Gemini iba en la URL (`?key=`). El cargador de `.env` no quitaba las comillas y dejaba que el entorno del sistema pisara el `.env`. | La clave va en la cabecera `x-goog-api-key`. `.env` manda y se quitan las comillas. La campaña se niega a ejecutarse si `GEMINI_FREE_API_KEY` coincide con `GEMINI_API_KEY` o `GOOGLE_API_KEY`. El harness no lee la clave de pago en ningún otro sitio. |
| 8 | Media | pytest sin timeout (T6 es de concurrencia); los errores de colección no contaban en la proporción. | Timeout de 120 s; `passed / (passed + failed + error)`. |
| 9 | Media | `qwen/qwen3.8-27b` puede devolver un bloque `<think>`; el extractor podía coger código de dentro del razonamiento. `max_tokens` 4096 podía truncar. | Se eliminan los bloques `<think>` antes de extraer; `max_tokens` 8192; se registra `finish_reason`. |
| 10 | Media | Claude CLI sin modelo fijado; no se registraban el código de salida, el coste ni el modelo; timeout de 300 s. | `--model claude-opus-5-5`, `--output-format json` (se registran modelo, turnos, coste y errores) y timeout de 900 s. |
| 11 | Baja | `tests/test_b3_harness.py` tenía un test de la regla de decisión vacío (`pass`). | 25 tests: aislamiento, paridad, puntuación offline, gate solo visible, hard cap tras un reinicio, scorer a prueba de manipulación, ausencia de ruta a Gemini Paid, modelos, respuestas mal formadas y la regla de decisión en 9 escenarios. |

### Revisión independiente de Codex (solo lectura) y correcciones

| Hallazgo de Codex | Decisión |
|---|---|
| HIGH: el uso de Claude solo se registraba en el ledger después de la run; si el proceso moría tras invocarlo, al reiniciar se podían superar las 12 invocaciones | Corregido: cada invocación se reserva en `claude_invocations.jsonl` (con fsync) **antes** de lanzar Claude. Test de reinicio |
| HIGH: `Bash(python -m pytest:*)` dejaba a Claude ejecutar `pytest <ruta absoluta>` sobre los hidden tests del repositorio | Corregido: solo órdenes exactas (`python -m pytest [-q\|-v] [test_visible.py]` y la forma `rtk pytest`, que es como las reescribe el hook local de RTK). Comprobado con Claude real: dentro del workspace se permite y con una ruta de fuera se deniega |
| HIGH: los tests visibles y los hidden compartían el directorio de puntuación; el código ejecutado por los visibles podía reescribir `test_hidden.py` | Corregido: un directorio limpio por suite. Test con un parche que intenta reescribir el hidden test |
| HIGH: el safety check no puede demostrar que la clave gratuita pertenece a un proyecto sin facturación | Aceptado: la API no lo expone. La campaña exige `run --confirm-gemini-free-unbilled` (confirmación explícita del usuario en AI Studio) y rechaza una clave igual a la de pago |
| MEDIUM: un `choices: []` de Groq lanzaba `IndexError` sin capturar | Corregido: una respuesta mal formada es un fallo del proveedor (reintento y registro). Test |
| MEDIUM: el estado inicial pasa los tests visibles | Coincide con este hallazgo de diseño. Pendiente de decisión del usuario |
| MEDIUM: T4, el goal permite omitir `address` y el hidden test lo indexa | Confirmado. Defecto de la tarea: pendiente de decisión del usuario |
| MEDIUM: T5, el goal dice "10 % de `item_cost`" y el test usa `item_cost - discount` | Confirmado. Defecto de la tarea: pendiente de decisión del usuario |

Codex confirmó como correctos:
- CONTROL y fallback con una copia nueva del proyecto y el mismo goal;
- Developer y Reviewer con el código del workspace;
- Free Team puntuado antes del fallback;
- escalado decidido solo por el resultado visible y la existencia de un parche;
- clave gratuita en cabecera, sin ruta a la de pago;
- umbrales de la sección 6 intactos.

## Enmienda A2 (autorizada por el usuario, 0/12 runs)

Se añade un único test visible por tarea, derivado de `goal.md`. Ni los hidden tests ni las soluciones de referencia cambian.

| Tarea | Test visible nuevo (requisito público) | Lo que solo cubre el hidden | Nueva `naive` (arreglo parcial) |
|---|---|---|---|
| T1 | `test_failed_commit_does_not_keep_new_items`: tras un commit fallido, una clave nueva no queda en memoria | restaurar el valor previo de una clave sobrescrita y no tocar otra | borra las claves añadidas, pero no restaura las sobrescritas |
| T2 | `test_window_is_anchored_on_the_latest_timestamp`: la ventana se ancla en el timestamp máximo, no en el último evento llegado | un evento tardío fuera de la ventana se excluye; lista vacía; límite exacto | ancla bien, pero considera recientes todos los eventos llegados después del máximo |
| T3 | `test_role_containing_the_required_role_is_not_enough`: el ejemplo `admin_guest` del goal no concede `admin` | otras inyecciones (`admin_read`, `superadmin`); `roles` como cadena | coincidencia exacta en listas, pero una cadena `roles` sigue coincidiendo por subcadena |
| T4 | `test_null_address_columns_give_no_address`: columnas NULL (`None`) dan `address` igual a `None` y la clave se mantiene | campos ausentes; cadenas vacías | trata como ausentes `None` y la ausencia, pero no `""` |
| T5 | `test_vip_discount_is_applied_before_tax`: VIP sin descuento explícito (50, 20 %), descuento antes del impuesto | la combinación del descuento explícito con el VIP (base del 10 %) | 10 % calculado sobre `item_cost`, ignorando el descuento explícito |
| T6 | `test_renewing_a_long_expired_lease_fails`: renovar mucho después de expirar lanza `LockExpiredError` | la expiración no cambia; límite exacto `current_time == expiration_time` | `>` en vez de `>=` (válido en el instante exacto) |

**Especificaciones:**
- **T4:** la clave `address` está siempre presente; vale `None` cuando los tres campos faltan, son `None` o son `""`. Coincide con el hidden test y la referencia.
- **T5:** el VIP es el 10 % de `item_cost - discount`, antes del impuesto; `discount_applied` es la suma de los dos descuentos. Es la semántica de la referencia y del hidden test. Se elige porque el comentario del código original ya decía "pre-tax net cost" y porque así hay un único criterio de descuento sobre el precio real. No añade dificultad: el goal la explica completa.

**Validación de A2** (`scripts/b3_validate_tasks.py`, `TASK_VALIDATION.json`): tests superados / total de cada suite.

| Tarea | Inicial visible | Inicial hidden | Referencia visible | Referencia hidden | Naive visible | Naive hidden |
|---|---|---|---|---|---|---|
| T1 | 2/3 **FAIL** | 0/1 | 3/3 PASS | 1/1 PASS | 3/3 PASS | 0/1 **FAIL** |
| T2 | 1/2 **FAIL** | 1/2 | 2/2 PASS | 2/2 PASS | 2/2 PASS | 1/2 **FAIL** |
| T3 | 1/2 **FAIL** | 0/2 | 2/2 PASS | 2/2 PASS | 2/2 PASS | 1/2 **FAIL** |
| T4 | 1/2 **FAIL** | 0/2 | 2/2 PASS | 2/2 PASS | 2/2 PASS | 1/2 **FAIL** |
| T5 | 1/2 **FAIL** | 0/2 | 2/2 PASS | 2/2 PASS | 2/2 PASS | 1/2 **FAIL** |
| T6 | 1/2 **FAIL** | 0/2 | 2/2 PASS | 2/2 PASS | 2/2 PASS | 1/2 **FAIL** |

En T2, un primer intento de `naive` (límite inferior exclusivo) fallaba también el test visible original, que ya cubre ese límite. Se cambió por otro arreglo parcial antes de dar la tarea por buena.

**Incidente (2026-10-07):** durante la verificación, un comando lanzó por error `b3_harness.py run --confirm-gemini-free-unbilled`.
- **Qué pasó:** el harness abortó antes de cualquier run porque los ficheros congelados tenían cambios sin commitear. No se creó ledger, ni reservas de Claude, ni artefactos: B3 sigue en 0/12.
- **Llamadas probables:** el safety check iba antes de esa comprobación, así que probablemente se hizo 1 llamada a Groq y 1 a Gemini Free (de un "pong"). Claude solo recibió `--version`. Gemini Paid, 0.
- **Corrección:** `run` comprueba ahora el estado congelado antes de leer credenciales o llamar a ningún proveedor. Hay un test que lo cubre.

## Revisión final de Codex (tras A2) y correcciones

- **Prompt y salida:** `codex/final_review_prompt.md` y `codex/final_review_round1.md`.
- **Veredicto:** NOT READY, con 3 defectos. Los puntos 1 (validez de T1–T6), 2 (consistencia de T4/T5) y 6 (regla de decisión) salieron OK.

| Defecto de Codex | Corrección |
|---|---|
| D1 HIGH, Claude: podía editar `test_visible.py` para que leyera los hidden tests del repositorio y ejecutarlo con el `pytest` permitido | Claude ya no ejecuta nada: sin reglas `Bash`, solo leer y editar dentro de su workspace (simétrico con el Free Team, que tampoco ejecuta código). Comprobado con Claude real: corrige un fichero y el intento de ejecutar código se deniega |
| D1 HIGH, puntuación: el código evaluado corría en el host con red, acceso al disco y las variables de entorno con secretos | pytest se ejecuta dentro del sandbox Docker validado (`--network none`, solo el directorio de puntuación montado, sin entorno del host). El backend de procesos queda solo para los tests del harness, y también limpia el entorno. Tests: sin secretos heredados, y puntuación real en Docker sin red |
| D2 HIGH: al reiniciar, se aceptaba un HEAD nuevo y se mezclaban resultados de dos freezes | `campaign.json` fija la identidad del freeze antes de la primera llamada y cada reinicio debe coincidir. Si hay ledger o reservas sin `campaign.json`, el harness se niega a continuar. Test |
| D3 MEDIUM: las dependencias del scorer quedaban fuera del freeze | El freeze incluye `ai_lab/` y `docker/`, y el id de la imagen de puntuación |

Siguiendo la instrucción del usuario ("UNA revisión final"), estas correcciones no se han vuelto a pasar por Codex. Las cubren los tests nuevos y las comprobaciones con Claude real y Docker real.

## Intento 1 abortado y reinicio limpio (2026-10-08)

- **Ejecución autorizada:** la autorizó el usuario sobre el freeze `8b31de0`, tras confirmar explícitamente que el proyecto de `GEMINI_FREE_API_KEY` no tiene facturación.
- **Qué pasó:** se registraron 3 runs.
  - **b3_run_01 (CONTROL T1) y b3_run_03 (CONTROL T2): fallos de infraestructura.** El harness invocaba `claude` desde Python, y Windows (CreateProcess, que solo busca `.exe`) encontraba `~/.local/bin/claude.exe` 2.1.140. Esa versión rechaza las opciones congeladas y sale con código 1 en 0,9 s.
  - **b3_run_02 (TREATMENT T1): válida.** Free Team en PASS en el visible gate, hidden 1,00 y sin escalado.
- **Causa:** las comprobaciones manuales usaban otra instalación (npm, 2.1.283), y el safety check solo hacía `claude --version`: aceptó la 2.1.140 sin comprobar versión ni opciones. Es un defecto del harness, no de los proveedores.
- **Parada:** la campaña se detuvo a mano durante b3_run_04, que no llegó a registrarse.
  - Consumo: 2 reservas de Claude sin trabajo real y las llamadas a Groq y Gemini Free de b3_run_02 y del inicio de b3_run_04.
  - Gemini Paid: 0.
- **Decisión del usuario:** reinicio limpio con un freeze nuevo. El intento 1 se archiva completo en `attempts/attempt1_8b31de0/` (campaign.json, ledger, reservas, artefactos y log) y **queda fuera del análisis**. El resultado observado de b3_run_02 queda documentado aquí.
- **Correcciones del harness:**
  - Claude CLI por ruta explícita (`CLAUDE_EXE`, versión `CLAUDE_VERSION` 2.1.283);
  - el safety check comprueba la versión y hace una invocación real con las opciones congeladas (fuera del límite de 12);
  - un fallo de Claude se registra como fallo de infraestructura y detiene la campaña.
- **Lo que no cambia:** tareas, prompts, modelos, puntuación, calendario y regla de decisión.

## Hallazgo de diseño (resuelto por A2)

**En las 6 tareas, el proyecto inicial sin modificar ya pasa `test_visible.py`** (T1 2/2, T2–T6 1/1). Los bugs solo los detectan los hidden tests. Consecuencias:

- el visible gate no puede detectar un Free Team que deja el bug sin arreglar: solo escala si un parche rompe lo que ya funcionaba;
- "Claude avoided" queda alto por construcción, y el fallback a Claude casi nunca se ejercitará;
- la calidad sí se mide: "tasks lost" y "Free Team Full Pass" dependen de los hidden tests.

El validador original no comprobaba que el estado inicial fallara los tests visibles (B1 sí lo exigía). Ahora lo registra en `TASK_VALIDATION.json` (`initial_visible`). Cambiar los tests visibles sería rediseñar las tareas, y eso queda fuera de esta auditoría.

## Safety check (sondas mínimas)

| Componente | Resultado |
|---|---|
| Groq `qwen/qwen3.8-27b` | PASS: HTTP 200 en 0,3 s, `finish_reason stop`, `model qwen/qwen3.8-27b` |
| Gemini Free: autenticación con `GEMINI_FREE_API_KEY` | PASS: la lista de modelos devuelve HTTP 200 por el endpoint nativo (`x-goog-api-key`) y por el compatible con OpenAI (Bearer); `gemini-3.8-flash` aparece en la lista |
| Gemini Free: generación con `gemini-3.8-flash` | **FAIL**: 3 intentos sin respuesta (timeouts de 60, 120 y 90 s, por los dos endpoints). Una sonda de diagnóstico a otro modelo con la misma clave respondió al momento (404 "no longer available to new users"), así que la clave y el proyecto funcionan y el problema es la generación de `gemini-3.8-flash` |
| Claude CLI 2.1.283 | PASS con las opciones exactas del harness: `claude-opus-5-5`, 1 turno |
| Aislamiento de Claude | PASS: no puede leer un fichero fuera de su workspace |
| Gemini Paid | 0 llamadas. `GEMINI_API_KEY` no se ha usado en ninguna sonda |

No se ha propuesto la enmienda A2: `gemini-3.8-flash` sigue existiendo (no hay retirada del proveedor), pero no responde. Sustituirlo cambiaría el Reviewer sin cumplir la condición de indisponibilidad declarada.
