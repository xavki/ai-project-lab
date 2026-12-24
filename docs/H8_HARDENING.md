# H8: hardening de seguridad y fiabilidad

Corrige problemas **reales del producto** que encontró el benchmark H7 (`docs/benchmarks/h7/report.md`). No busca mejorar los resultados de Ollama.

- **Sin cambios de activación:** ninguna capacidad de Ollama se activa, el EvaluationEngine no pasa a ser la autoridad y no cambian los proveedores.
- **Regresión:** cada cambio va en su propio commit y pasa `scripts/check.py` con el `.venv` activado y sin activar.

| # | Commit | Problema |
|---|---|---|
| H8.1 | `a05874b` security: harden URL credential redaction | El redactor no ocultaba una contraseña dentro de una URL |
| H8.2 | `73279de` security: detect common API key patterns | El escáner no detectaba `PAYMENT_API_KEY = "..."` |
| H8.3 | `7e6704c` orchestrator: run deterministic security checks even when review rejects | La seguridad solo se ejecutaba si el Reviewer aprobaba |
| H8.4 | `f0a90b1` orchestrator: never complete phase on empty developer response | Una respuesta vacía del Developer se trataba como un no-op |
| H8.5/H8.6 | `1f0aef9` research: clarify schema v2 structure | El ejemplo del esquema de Research mostraba `{}` en los campos anidados |
| Revisión | `8883c60` orchestrator: make security independent of the review verdict | La matriz Reviewer × Security y la regla de cierre (sustituye la parte "aplazada" de `7e6704c`) |
| Revisión | `96cb74f` security: redact every prompt at the provider boundary | Redacción en la frontera única hacia todos los proveedores; encontró un camino sin cubrir |
| Revisión | `e3ae91e` security: close independent-review findings on redaction and scanning | Hallazgos de la revisión independiente (Codex): logs, estado, MCP, asignaciones anotadas, ReDoS |
| Revisión | `4ad678a` security: never let an agent write the redaction placeholder into files | Una reescritura podía escribir `[REDACTED]` sobre el valor real (implementado por Codex, revisado por Claude) |
| Revisión | `58fa547` tests: pin the research prompt contract and the developer retry routes | Tests A/B de Research y las dos rutas del Developer |

(Antes de H8, durante el piloto de H7: `c9408ce` *security: redact file contents in the Developer's legacy context*. Verificado que está en la base de H8: `git merge-base --is-ancestor c9408ce HEAD`.)

## H8.1: credenciales dentro de URLs

- **Causa:** `Redactor` solo reconocía tokens con formato conocido y asignaciones con nombre de secreto. En `DATABASE_URL = "postgresql://usuario:clave@host/db"` el nombre no parece un secreto, así que la contraseña pasaba en claro.
- **Antes:** la contraseña llegaba en claro a los logs y al contexto del Developer. También a los prompts de Gemini, Claude y Ollama si estaba en un diff o en la salida de los tests.
- **Ahora** (en el mismo `Redactor`, no hay un sistema nuevo):
  - **Contraseña de la URL** (`scheme://usuario:clave@host`, también con usuario vacío, `redis://:clave@host`): se redacta → `scheme://usuario:[REDACTED]@host`.
  - **Parámetros de la query con un segmento de nombre de secreto** (`token`, `access_token`, `api_key`, `client_secret`, `password`, `X-Amz-Signature`, `sig`, `credential`, `auth`…): se redacta su valor. Varios secretos en la misma URL se redactan todos.
  - **Se conserva:** el usuario solo (`https://usuario@host`), `host:puerto`, y los nombres que solo contienen la palabra sin ser un segmento (`author`, `design`, `pagetoken`).
- **Tests:** `tests/test_url_redaction.py`, 18 tests.
  - Unitarios: usuario y contraseña, token como contraseña, token en la query, URL sin credenciales, usuario sin contraseña, varios secretos, ya redactado.
  - Logs, contexto del Developer, salida de las herramientas.
  - Integración de extremo a extremo: con Developer y Reviewer simulados, y Research y Summary con Ollama simulado, el secreto no aparece en ningún prompt de ningún modelo, ni en los logs, el estado o `ITERATION_SUMMARY.md`.

## H8.2: detección de `*_API_KEY`, `*_TOKEN`, `*_SECRET`, `*_PASSWORD`

- **Causa:** la regla `hardcoded-credential` exigía un límite de palabra antes de la palabra secreta (`\bapi_?key\b`). En `PAYMENT_API_KEY` el `_` es parte de la palabra, así que no coincidía. Tampoco coincidían `SECRET_KEY` ni `AWS_SECRET_ACCESS_KEY`.
- **Ahora:**
  - **Nombre:** la palabra secreta tiene que **terminar** el nombre: `*_API_KEY`, `*_API_TOKEN`, `*_SECRET`, `*_SECRET_KEY`, `*_ACCESS_KEY`, `*_PASSWORD`, `*_TOKEN`, y también claves JSON como `"api_key": "..."`. Por eso no son credenciales `TOKEN_ALPHABET`, `max_tokens` ni `password_hint`.
  - **Valor:** tiene que ser un literal de 8 caracteres o más y no un marcador evidente: `${VAR}`, `<your-key>`, `changeme`, `example`, `dummy`, `xxxx`, un único carácter repetido o `[REDACTED]`.
  - **Comentarios:** siguen fuera de las reglas, como antes. Los tokens con formato conocido sí se detectan también en comentarios.
  - **Nueva regla `url-credential`:** una contraseña real dentro de una URL. `${DB_PASSWORD}` y `[REDACTED]` no cuentan.
  - **Bloqueo:** ambas son reglas de secretos (`SECRET_RULES`) y bloquean. En tests y documentación tienen severidad `low` y no bloquean, como antes.
- **Hallazgo durante H8.2:** el `Redactor` tampoco ocultaba los secretos en estilo JSON (`"api_key": "..."`), porque había una comilla entre el nombre y los dos puntos. La evidencia del escáner, los logs y los prompts los guardaban en claro. Corregido en el mismo commit.
- **Tests:** `tests/test_secret_scanner.py`, 28 tests.
  - `PAYMENT_API_KEY`, `STRIPE_API_KEY`, `DATABASE_PASSWORD`, `SECRET_KEY`, `AWS_SECRET_ACCESS_KEY` y JSON.
  - Valores que claramente no son secretos, variables vacías, marcadores, comentarios, URLs y secretos ya redactados.
  - En tests y documentación: se informa, pero no bloquea.
  - La evidencia sale redactada.

## H8.3: la seguridad ya no depende de que el Reviewer apruebe

> **Actualizado por `8883c60`** (ver "Revisión de H8" más abajo). El "aplazamiento" del agente de seguridad con IA y el estado `SKIPPED (partial)` que se describen aquí **ya no existen**: la seguridad completa (también el agente con IA) se ejecuta siempre que los tests pasan, sea cual sea el veredicto del Reviewer.

- **Antes:** la puerta de seguridad completa (escáner, secretos, dependencias y agente de seguridad con IA) solo se ejecutaba si el veredicto aprobaba.
  - Con el Reviewer en contra, un `shell=True` o una clave en el código **ni se registraba ni llegaba al Developer** como feedback.
  - El EvaluationEngine veía la seguridad como "no ejecutada".
  - En H7 (TASK-3) el escáner y el agente nunca llegaron a ejecutarse en la iteración 1.
- **Ahora** (cambio mínimo en `loop.py`):
  - Con `SECURITY_REVIEW=phase`, la puerta se ejecuta **en toda iteración que llega a revisión**.
  - Las fuentes deterministas (escáner, secretos, dependencias) y el pre-scan verificado cuentan siempre, y sus findings bloqueantes llegan al Developer.
  - El **agente de seguridad con IA** (de pago) solo se ejecuta cuando todo lo demás pasa; si no, queda registrado como fuente `SKIPPED` con `deferred: true`. Así no se gasta cuota en trabajo que va a cambiar de todas formas.
  - `EvaluationEngine._security`: si hay una fuente aplazada, el check de seguridad es `SKIPPED (partial)`, **nunca PASS**. Un FAIL determinista sigue siendo FAIL.
  - Un Reviewer que rechaza sigue siendo un fallo; un Reviewer que aprueba nunca se salta la seguridad.
  - Los escáneres no se duplican.
  - Si los tests fallan, la iteración sigue cortándose antes de la revisión, como antes.
- **Tests:** `tests/test_security_gate_flow.py`, 7 tests de integración con el orquestador:
  1. Reviewer aprueba → se ejecutan todas las fuentes;
  2. Reviewer rechaza → las fuentes deterministas se ejecutan y se registran, el finding llega al Developer, el agente con IA queda aplazado y la seguridad nunca da PASS;
  3. Security FAIL → la fase no se aprueba aunque el Reviewer apruebe;
  4. Security UNAVAILABLE → respeta `SECURITY_REQUIRED` (si es `false`, continúa; si es `true`, da error);
  5. el EvaluationEngine recibe el resultado real (estado y fuentes).

## H8.4: una respuesta vacía del Developer nunca es un éxito

- **Antes:** una respuesta con `SUMMARY` pero sin bloques se aplicaba como un no-op.
  - Seguían los tests y la revisión: un Reviewer podía aprobar trabajo sin cambios y la fase se completaba.
  - Solo dos respuestas vacías **seguidas** paraban la fase (`MAX_EMPTY_ITERATIONS`).
  - Una respuesta ilegible pasaba a la iteración siguiente.
- **Ahora:**
  - Una respuesta vacía (sin bloques FILE/PATCH/DELETE/COMMAND) o ilegible es `invalid_agent_response`.
  - Se reintenta **en la misma iteración** hasta `DEVELOPER_INVALID_RETRIES` veces (por defecto 1; está en `.env.example`), con una nota que le dice al modelo por qué.
  - Si sigue inutilizable, la fase pasa a `failed` (`invalid_agent_response: …`) sin llegar a los tests ni a la revisión.
  - Cada intento queda registrado en `record["developer_retries"]` y en el evento `developer_invalid_response`, con proveedor, modelo, iteración, reintento y motivo.
  - Los fallbacks de `ProviderChain` se aplican a cada intento.
  - Las respuestas válidas no cambian. En dry-run se acepta cualquier respuesta que se pueda leer, porque solo se imprime el plan.
- **Tests:** `tests/test_developer_invalid_response.py`, 7 tests:
  - vacía una vez → reintento → continúa;
  - vacía dos veces → falla sin tests ni revisión;
  - ilegible y después válida → continúa;
  - **nunca completa la fase por una respuesta vacía**, aunque los tests ya estén en verde y haya un APPROVE disponible;
  - el fallback de proveedor funciona y se registra;
  - se respeta el límite (0 y 2).
- **Test adaptado:** `tests/test_patch_validation.py::test_no_checkpoint_when_the_iteration_modifies_nothing`. La respuesta vacía ahora se reintenta dentro de la misma iteración. Se mantiene lo que el test protege: ninguna instantánea para una respuesta vacía, y exactamente una cuando hay cambios.

## H8.5 / H8.6: el contrato del esquema v2 de Research

- **Causa:** `WorkerSchema.instructions()` generaba el ejemplo a partir de los tipos, y para los campos `dict` mostraba `{}`. El modelo veía `"observed": {}` y `"inferred": {}` sin subclaves mientras el texto del prompt las describía. En H7, qwen2.5-coder:7b falló en 5 de 5 (`inferred` como lista u `observed` incompleto).
- **Ahora:**
  - `WorkerSchema` acepta un `example` opcional que se muestra en lugar del ejemplo plano.
  - Research muestra la estructura v2 completa: `observed` (files, symbols, dependencies, architecture, evidence), `inferred` (architecture, dependencies, risks), `unknown` y `questions`.
  - **No se relaja el validador:**
    - la v1 y las versiones desconocidas se rechazan;
    - `{}` en un campo obligatorio se rechaza;
    - una lista donde va un objeto se rechaza;
    - no hay coerción silenciosa.
  - Los demás workers mantienen sus instrucciones.
- **Tests:** `tests/test_research_schema_v2.py`, 15 tests:
  - esquema completo, campos anidados y arrays vacíos;
  - tipos incorrectos y campos que faltan;
  - versiones 1, 2, `"2"` (texto) y 3;
  - JSON válido con estructura incorrecta;
  - respuesta que usa `{}`;
  - el propio ejemplo nuevo es una respuesta válida;
  - Summary conserva su ejemplo.
- **No validado con un modelo real.** No se afirma que Research funcione ahora con qwen2.5-coder:7b: eso se medirá en H7.1.

## Revisión de H8: correcciones posteriores

### Vulnerabilidad descubierta durante H8: secretos en estilo JSON

Mientras se escribían los tests de H8.2 apareció que el `Redactor` **no** ocultaba los secretos en estilo JSON o dict (`"api_key": "…"`, `{'password': '…'}`). El patrón de asignación no admitía una comilla entre el nombre y los dos puntos. Esos valores llegaban en claro a la evidencia del escáner (que se guarda en el estado y en `VERIFICATION.md`), a los logs y a los prompts.

- Se corrigió en `73279de`.
- Queda cubierto por `tests/test_secret_scanner.py::test_json_style_secrets_are_redacted_in_evidence_and_logs`.
- Además, `e3ae91e` añade la redacción por nombre de clave en estructuras (`Redactor.value`), probada en `tests/test_structured_redaction.py`.

### Security × Reviewer: la matriz completa (`8883c60`)

- **Regla de cierre:** una fase cierra **solo** si la revisión es PASS **y** la seguridad es PASS.
- **Seguridad independiente:** se ejecuta completa, también el agente con IA, sea cual sea el veredicto del Reviewer.
- **Security UNAVAILABLE:** una fuente **requerida** (escáner estático, secretos, agente con IA si está configurado) no pudo ejecutarse. Nunca es PASS.
  - No son requeridas: la auditoría de dependencias (UNAVAILABLE por configuración cuando no hay red) y el pre-scan de Ollama (orientativo).
  - Las severidades no reconocidas mantienen su regla de H2.
- **Reviewer UNAVAILABLE:** el proveedor está caído o la respuesta no se puede usar. La seguridad y la evaluación se ejecutan y se registran igualmente.
  - Proveedor caído: la ejecución termina en `error` (falla rápido).
  - Respuesta inutilizable: se reintenta en la iteración siguiente.
- **Tests:** `tests/test_security_gate_flow.py`, 25 casos.
  - Las **9 combinaciones** explícitas Reviewer {PASS, FAIL, UNAVAILABLE} × Security {PASS, FAIL, UNAVAILABLE}.
  - Propiedades:
    - UNAVAILABLE nunca es PASS, y FAIL tampoco;
    - un hallazgo estático real llega a la evaluación aunque el Reviewer falle;
    - un Reviewer FAIL no borra un Security PASS;
    - un Reviewer UNAVAILABLE no impide ejecutar la seguridad;
    - no se cierra sin review PASS, ni sin security PASS;
    - el cierre exige ambas señales.
  - Configuración: `SECURITY_REQUIRED=true` aborta, y una corrección permite cerrar en la iteración siguiente.

### `c9408ce` en la base, con los contextos legacy e hybrid protegidos

- `git merge-base --is-ancestor c9408ce HEAD` confirma que la corrección del piloto de H7 está en la historia de H8.
- **Legacy:** `tests/test_context_redaction.py` (el contenido de los archivos se redacta, y el sha256 mostrado es el del archivo real) y `tests/test_provider_boundary.py::test_end_to_end_every_provider_boundary`.
- **Hybrid:** `tests/test_provider_boundary.py::test_hybrid_context_tool_reads_are_redacted` (no se envía contenido de archivos por adelantado; lo que el Developer lee con herramientas llega redactado).

### Auditoría de fronteras hacia proveedores externos

`ProviderChain.generate` es la **única** vía por la que cualquier agente o capacidad llega a un proveedor. Desde `96cb74f` redacta ahí el `system` y todos los mensajes, además de la redacción propia de cada camino. La única llamada directa a un proveedor fuera de la cadena es `ai-lab doctor` (`health()`), que no envía contenido del proyecto.

| Proveedor / camino | Contenido del workspace que puede llevar | Estado |
|---|---|---|
| Developer (Gemini API vía OpenAI-compatible; fallback `claude_cli`) | archivos (legacy), resultados de herramientas (hybrid), diff, salida de tests, feedback del Reviewer y de seguridad, notas de Research y Summary | PROTEGIDO (por camino + frontera) |
| Reviewer (Claude CLI) | diff, salida de tests, lista de archivos, señales del pre-scan con su código | PROTEGIDO (por camino + frontera) |
| Agente de seguridad (Gemini API) | diff, pistas del escáner (evidencia redactada) | PROTEGIDO (por camino + frontera) |
| Planner (Claude CLI) | objetivo, nombres de archivos, estructura de Graphify y del repo map | PROTEGIDO (frontera; sin contenido de archivos) |
| Ollama (Research, Debug, Pre-scan, Summary) | secciones de contexto de `Capability.run` | PROTEGIDO (por sección + frontera; payload HTTP probado) |
| Gemini CLI y otros OpenAI-compatible (Groq, OpenRouter…) | los mismos contenidos que el rol que los use | PROTEGIDO (frontera) |
| **Eco de un modelo** (p. ej. el resumen del Reviewer) que vuelve al siguiente prompt del Developer | lo que el modelo devuelva | PROTEGIDO (frontera). **Era un hueco** antes de `96cb74f`; lo reproduce el test de extremo a extremo |
| Servidores MCP (herramientas externas) | argumentos generados por el modelo | PROTEGIDO desde `e3ae91e` (`Redactor.value` de los argumentos) |
| Logs (`EventLog`), estado (`state/`), `ITERATION_SUMMARY.md`, `VERIFICATION.md` | respuestas, errores, findings | LOCAL; redactado valor a valor (`e3ae91e`) |
| Auditoría de dependencias (`pip-audit` / `npm audit`) | nombres y versiones de paquetes (solo con `NETWORK_ENABLED=true`) | sin secretos; desactivado por defecto |
| Graphify | se ejecuta en local con entorno saneado | sin envío externo |

**Pendiente** (límites, no fugas conocidas): los secretos que la redacción por patrones no reconoce (ver "Riesgos que quedan"). El valor exacto de las variables del `.env` siempre se redacta.

**Los tests de secretos comprueban lo que recibe el proveedor**, no una función aislada:

- en `tests/test_provider_boundary.py`, proveedores stub detrás de la `ProviderChain` real (Developer, Reviewer, Security) y el payload HTTP de Ollama;
- en `tests/test_url_redaction.py` (de extremo a extremo), los prompts que reciben los modelos del Developer y del Reviewer, el payload HTTP de Ollama, los logs, el estado y `ITERATION_SUMMARY.md`.

### Escape hatches del operador (desactivados por defecto)

La regla "solo se cierra con review PASS y security PASS" se cumple con la configuración por defecto. Tres ajustes **explícitos** del operador la relajan, y quedan documentados en lugar de eliminados:

- `SECURITY_REVIEW=off`: sin puerta de seguridad.
- `EVAL_BLOCKING` (con el EvaluationEngine activo): puede excluir `review` o `security` de los checks que bloquean.
- `EVAL_ALLOW_UNVERIFIED=security,review`: acepta findings o issues con severidad no reconocida.

Ninguno se activa por defecto y todos se registran en el informe de evaluación.

### Revisión independiente (Codex)

Una revisión de solo lectura hecha por Codex CLI intentó romper las garantías G1–G4. De sus 10 hallazgos:

| Destino | Hallazgos |
|---|---|
| Corregidos en `e3ae91e` | estado sin redactar, logs (escapado JSON), argumentos MCP, asignaciones anotadas, ReDoS medido (de 4 s a 3 ms) |
| Corregido en `4ad678a` | escritura de `[REDACTED]` sobre el valor real |
| Documentados como límites | valores cortos, con espacios o multilínea |
| Documentados como escape hatches | `EVAL_BLOCKING` y `EVAL_ALLOW_UNVERIFIED` |
| Descartado como fallo | el fallback tras un error del proveedor durante el reintento de una respuesta vacía. Es la ruta 1, prevista: un fallo del proveedor activa el fallback; una respuesta vacía, nunca |

## Contratos modificados

- **`Redactor.apply`:** redacta más cosas: contraseñas en URLs, parámetros sensibles de la query y secretos en estilo JSON. Las salidas que contenían esos valores ahora llevan `[REDACTED]`.
- **`SecurityScanner`:**
  - `hardcoded-credential` tiene un patrón nuevo (la palabra tiene que terminar el nombre, y se ignoran los marcadores);
  - regla nueva `url-credential`;
  - `SECRET_RULES` incluye `url-credential`;
  - `URL_PATTERNS` y `PLACEHOLDER` son públicos.
- **Orquestador:**
  - `record["security"]` existe en toda iteración que llega a revisión, con `status` PASS / FAIL / UNAVAILABLE.
  - Reviewer no disponible: `record["review_unavailable"]` (`kind`, `reason`) y evento `review_unavailable`. Si el proveedor está caído, la ejecución termina en `error` después de registrar seguridad y evaluación.
  - `MAX_EMPTY_ITERATIONS` desaparece; lo sustituyen `DEVELOPER_INVALID_RETRIES` y `stop_reason = "invalid_agent_response: …"`.
  - Campo nuevo `record["developer_retries"]` y evento nuevo `developer_invalid_response`.
- **Veredicto legacy (`evaluate`):** parámetro nuevo `security_unavailable`. Si una fuente requerida no pudo ejecutarse, la fase nunca se aprueba, y esto no se puede desactivar con `EVAL_ALLOW_UNVERIFIED`.
- **EvaluationEngine:**
  - `REQUIRED_SECURITY_SOURCES` (`static`, `secrets`, `ai`) y `unavailable_sources()`;
  - una fuente requerida que no pudo ejecutarse deja `security` en UNAVAILABLE;
  - `review` puede ser UNAVAILABLE.
- **`ProviderChain`:** redacta `system` y todos los mensajes antes de llamar a cualquier proveedor.
- **`Redactor.value()`:** redacta estructuras (dict/list) valor a valor, también por nombre de clave. Lo usan `EventLog`, `StateStore` (que acepta un `Redactor`) y las llamadas a herramientas MCP.
- **`Workspace.write_file`:** rechaza (con `SandboxError`) las escrituras de agentes que introducen más `[REDACTED]` de los que ya había.
- **`WorkerSchema`:** campo opcional `example`.

## Riesgos que quedan

- **Redacción por patrones:** un secreto con un nombre neutro y sin formato conocido (`CONFIG = "a8f…"`) no se reconoce. Es la limitación de siempre: solo los valores del `.env` se redactan por su valor exacto.
- **Comentarios:** la regla `hardcoded-credential` sigue sin mirarlos. Un secreto real escrito en un comentario solo se detecta si tiene un formato de token conocido.
- **Falsos negativos por marcador:** `PLACEHOLDER` considera marcador cualquier valor que contenga `example` o `dummy`. Una clave real con esas letras no se marcaría.
- **Respuestas vacías y coste:** cada reintento es una llamada de pago más (como máximo `DEVELOPER_INVALID_RETRIES` por iteración). Una fase que antes seguía tras una respuesta vacía ahora puede fallar antes, que es lo que se busca, pero cambia los resultados frente a H7.
- **Coste de la seguridad independiente:** el agente de seguridad con IA (Gemini) se ejecuta también cuando el Reviewer rechaza: una llamada de pago más por iteración rechazada.
- **Proveedor de seguridad caído:** con `SECURITY_REQUIRED=false` y el agente de seguridad caído (los 503 de Gemini eran frecuentes en H7), la fase **no cierra**: se reintenta en la siguiente iteración y falla al llegar al límite. Es el precio de "Security UNAVAILABLE nunca es PASS".
- **Valores de secreto que no se reconocen** (límites documentados): valores de menos de 6 caracteres en el redactor y de 8 en el escáner; valores con espacios; literales multilínea; valores por defecto dentro de una llamada (`os.getenv("X", "valor")`).
- **Redacción de más:** el redactor también enmascara algunos literales que no son secretos (`TOKEN_ALPHABET = "…"`). La guarda de `[REDACTED]` impide que eso corrompa el archivo real, pero el Developer puede necesitar más iteraciones para editar cerca de esas líneas. Además, un agente no puede escribir documentación **nueva** que contenga el texto literal `[REDACTED]`.
- **Research:** el ejemplo nuevo puede mejorar el cumplimiento del contrato, pero no está demostrado.

## Preparación de H7.1 (sin ejecutar)

H7.1 repetirá **solo** Research (TASK-1) y Security pre-scan (TASK-3), con las mismas reglas del benchmark. Debug y Summary no se repiten.

- **Runner:**
  - `scripts/h7_benchmark.py adjust "H7.1: ..."` antes de empezar: registra los hashes y hace que la campaña cuente desde cero sobre esta versión.
  - Después, `scripts/h7_benchmark.py campaign --tasks task1,task3` ejecuta solo esas dos tareas, intercaladas.
- **Research:** comprobar primero, con un piloto, si qwen2.5-coder:7b produce respuestas v2 válidas con el ejemplo nuevo.
- **Security:** con H8.3, en TASK-3 el escáner, los secretos y el pre-scan se registran también cuando el Reviewer rechaza. El efecto techo del Reviewer (9 de 9) sigue siendo probable: la verdad de referencia v2 se mantiene, y habrá que decidir si hace falta una v3 más difícil.
- **Línea base nueva:** los resultados de H7 se midieron sin H8. H7.1 tiene que usar baselines nuevos sobre esta versión, no los de H7.
