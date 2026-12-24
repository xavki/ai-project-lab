# Auditoría de idioma de los agentes (Etapa 1)

## Conclusión final (auditoría cerrada)

- **Decisión:** no se implementa ninguna capa de idioma. Las instrucciones internas ya están en inglés, y el ahorro estimado de traducir el resto está por debajo del 2 % (sección 3.4).
- **Qué no se hace:** no hay `AGENT_LANGUAGE`, `USER_LANGUAGE` ni `UI_LANGUAGE`; no se traducen prompts, plan ni payload.
- **Qué no cambia:** el idioma actual de la CLI, la interfaz, las plantillas y los documentos generados.
- **Qué sí se corrige** (Bloque H), porque son problemas de corrección y seguridad y no de idioma:
  - la normalización de severidades (2.2);
  - la normalización de `met` (2.3);
  - los criterios con ID estable (2.1, 2.4);
  - el estado estructurado de RTK y ECC en la UI (2.5).
- **Mejoras futuras** anotadas en `docs/AUDIT.md`:
  - `USER_LANGUAGE` / `UI_LANGUAGE`;
  - activación de skills por metadatos en lugar de palabras clave en inglés (2.6).
- La sección 4 ("Plan para la Etapa 2") se conserva como registro de la propuesta; **no se ejecutó**.

Estado del código auditado: commit `c720801`. En esta etapa no se ha cambiado código de producción:
solo se añaden este documento, `docs/language_baseline/*.json` y la opción `--by-language` de
`scripts/context_baseline.py`, que es un script de medición.

## 0. Resumen

- **Las instrucciones ya están en inglés.** Los prompts de sistema, las reglas, las skills, ECC, el protocolo de herramientas, las cabeceras de contexto y los mensajes que el orquestador reinyecta están en inglés. En la medición, el 0,1 % de sus caracteres es español: son palabras sueltas dentro de ejemplos.
- **El español que llega a los modelos no son instrucciones.** Viene de dos sitios:
  1. el **plan que genera el Planner**, que escribe en el idioma de tu objetivo (español) y se reinyecta al Developer, al Reviewer y a Security;
  2. el **payload**: tu objetivo y el código o los documentos del proyecto cuando están en español.
- **El comportamiento actual es mixto.** Las instrucciones están en inglés y el plan en español. El resumen del Developer sale unas veces en inglés y otras en español. El Reviewer responde en inglés, pero copia en español los criterios de aceptación.
- **El ahorro posible con `AGENT_LANGUAGE=en` es pequeño.** No se puede ahorrar traduciendo instrucciones, porque ya están en inglés. Lo único que puede cambiar es el texto generado (el plan): el **4,2 %** del contexto en `projecto_prueba` y el **7,5 %** en `project`. El ahorro estimado total queda **por debajo del 2 %** (sección 3.4), muy lejos del 10 %.
- Hay **dependencias de idioma reales** en los parsers. No esperan palabras en español; el problema es que **comparan texto libre o valores enumerados** que un modelo puede traducir. La más grave puede **rebajar un hallazgo `critical` a `medium` sin avisar** si el modelo escribe la severidad en español (sección 2).

## 1. Inventario (1.1)

Leyenda:
- **Tipo**: I = instrucciones (texto escrito por AI Project Lab); G = generado por un modelo y reinyectado en otro; P = payload (nunca se traduce).
- **Reinyecta**: si el texto vuelve a entrar en otro modelo.
- **Texto libre / Estructurado**: de qué depende quien lo consume.

### 1.1.1 Hacia los modelos

| Origen → destino | Función | Idioma actual | Tipo | Reinyecta | Consumidor depende de |
|---|---|---|---|---|---|
| `agents/planner.py` `SYSTEM_PROMPT` → Planner | instrucciones y esquema JSON | inglés | I | - | - |
| `agents/developer.py` `SYSTEM_PROMPT` (+ `PATCH_PROMPT`) → Developer | instrucciones y protocolo `<<<FILE/DELETE/COMMAND/PATCH>>>` | inglés | I | - | tokens del protocolo |
| `agents/reviewer.py` `SYSTEM_PROMPT` → Reviewer | instrucciones y esquema JSON | inglés | I | - | - |
| `agents/security.py` `SYSTEM_PROMPT` → Security | instrucciones y esquema JSON | inglés | I | - | - |
| `rules/*.md` → los cuatro agentes | reglas del proyecto | inglés | I | - | - |
| `skills/*/*.md` + ECC (`skills/__init__.py`) → Developer, Reviewer, Security | skills y reglas por lenguaje | inglés | I | - | selección por palabras clave (2.8) |
| `tools/protocol.py` → Developer (hybrid) | protocolo de herramientas, cierre por `MAX_TOOL_CALLS` | inglés | I | sí | JSON de llamadas |
| `tools/base.py` `<tool_result … trusted="false">` → Developer (hybrid) | resultado de herramienta envuelto | envoltorio inglés + **contenido tal cual** | I + P | sí | estructura del envoltorio |
| `secret_guard.redaction_note` → modelo | aviso de redacción | inglés | I | sí | - |
| `orchestrator/context.py` cabeceras `# GOAL`, `# CURRENT PHASE`, `# CONTEXT NOTE`… → Developer | andamiaje del contexto | inglés | I | - | - |
| Objetivo del usuario (`state.goal`) → todos | objetivo | **idioma del usuario** (hoy español); se pasa literal | P | sí | - |
| Plan (`roadmap`: summary, requisitos, fases, criterios, tareas) → Developer, Reviewer y Security (`phase.brief`, `roadmap.overview`) | plan | **español** (sigue al objetivo) | G | sí | **texto de los criterios** (2.1) |
| `Feedback.review_summary` / `review_issues` (`loop._feedback_from_review`) → Developer | feedback del Reviewer | inglés (medido en ejecuciones reales) | G | sí | campos JSON |
| `Feedback.test_failures` / `test_output` → Developer | fallos y salida de tests | salida de la herramienta, tal cual | P | sí | - |
| `Feedback.notes` (`loop.py:428`, `:807`) → Developer | "Your previous reply was not in the required format…", "Missing tests: …" | inglés + texto del modelo | I (+G) | sí | - |
| `agents/base.py:53` → mismo agente | reintento por formato ("Your reply could not be processed…") | inglés | I | sí | - |
| `loop.py:748` `# PATCH REPAIR` → Developer | ronda de reparación de patches | inglés + contenido del archivo | I + P | sí | sha256 y bloques SEARCH/REPLACE |
| Diff (`redacted_diff`) → Reviewer y Security | cambios de la fase | payload tal cual (redactado) | P | sí | - |
| Pistas estáticas (`scanner`) → Security | `[severity] file:line rule: evidence` | inglés + evidencia literal | I + P | sí | - |
| Resultado de Graphify o repomap → Planner y Developer | contexto estructural | payload (identificadores y rutas); la pregunta a Graphify sale del plan, en español | P | sí | - |
| Salida de RTK → Developer | salida de comandos comprimida | payload tal cual | P | sí | - |
| Resultados del cliente MCP → Developer (hybrid) | herramientas externas | payload tal cual, `trusted="false"` | P | sí | - |

### 1.1.2 Salidas de los modelos

| Agente | Salida | Idioma observado | Consumidor |
|---|---|---|---|
| Planner | JSON con summary, requisitos, fases, criterios, tareas, riesgos y supuestos | **español** en las dos ejecuciones reales | orquestador, `.project/*.md`, UI y el resto de agentes |
| Developer | línea `SUMMARY:` + bloques con código | `SUMMARY`: **mixto** (inglés en las 6 iteraciones de `projecto_prueba`; español en `project`); código y comentarios según el proyecto | estado, commits, UI |
| Reviewer | JSON con approved, score, summary, issues, tests y criteria | summary, issues y evidence en **inglés**; `criteria[].criterion` **copia en español** el criterio del plan | evaluador, motor, VERIFICATION.md, feedback |
| Security | JSON con summary y findings | no hay hallazgos guardados para verificarlo; el esquema está en inglés | puerta de seguridad, VERIFICATION.md |

### 1.1.3 Lo que lees tú (no vuelve a los modelos)

| Componente | Idioma actual |
|---|---|
| Mensajes de la CLI (`cli.py`, `out()` del bucle: `[1/6] Research…`, `APPROVED`, resume, stop, multiproyecto) | inglés |
| Confirmaciones `[y/N]` (`loop.py:74`, `cli.py:206`) | pregunta en inglés; aceptan `y/yes/s/si/sí` |
| Logs (`observability.py`, JSONL por evento) | nombres de evento en inglés + payload tal cual |
| Mensajes de ProviderChain, RTK, sandbox, Graphify y MCP (estado y errores) | inglés; van a la consola o a los logs, **no** al contexto de los agentes |
| `.project/ROADMAP.md`, `PLAN.md`, `REQUIREMENTS.md`, `CONTEXT.md` | cabeceras en inglés + contenido del Planner en **español** |
| `.project/phases/*/VERIFICATION.md`, `.project/REPORT.md`, `STATE.md` | plantilla en inglés + criterios en español + evidencia del Reviewer en inglés |
| Interfaz web (`ui/static/index.html`) | **español** (`lang="es"`, etiquetas, `STATUS_ES`). Consola en directo y errores del servidor en inglés; configuración mostrada a partir de cadenas de estado en inglés |
| Servidor MCP (`mcp_server.py`): descripciones y respuestas | inglés |
| README, `.env.example`, `docs/*.md` | español |

### 1.1.4 Idioma efectivo por agente y ruta

| Agente o ruta | Instrucciones | Payload que recibe | Lo que genera | Efectivo |
|---|---|---|---|---|
| Planner | inglés | objetivo en español + estructura | español | **mixto** |
| Developer | inglés | objetivo y plan en español + código + salida de tests en inglés | código; `SUMMARY` mixto | **mixto** |
| Reviewer | inglés | objetivo y plan en español + diff | inglés, criterios copiados en español | **mixto** |
| Security | inglés | objetivo y plan en español + diff | inglés (según el esquema; sin muestras) | **mixto** |
| Orquestador → modelo (reintentos, notas, patch repair, protocolo de herramientas, redacción) | inglés | - | - | inglés |
| CLI, logs, MCP server | inglés | - | - | inglés |
| Interfaz web | español | - | - | **español** (+ consola en inglés) |
| Documentos generados | plantilla en inglés | - | contenido en español (plan) e inglés (review) | **mixto** |

## 2. Dependencias de idioma en el código (1.2)

No hay ningún parser que espere palabras en español. He buscado `aprobado`, `rechazado`, `éxito`, `fallo`, `omitido`, `no disponible`, `completado`, `fase`, `pruebas`, `seguridad`, `pendiente`… en `ai_lab/**/*.py` y no hay ninguna coincidencia. En la interfaz aparecen solo como texto que se muestra (`Aprobar`, `Rechazar`, `STATUS_ES`). Las dependencias reales son de otro tipo: **comparaciones de texto libre o de valores enumerados que un modelo puede traducir**. Están ordenadas por gravedad.

| # | Archivo · función | Texto esperado | Por qué depende del idioma | Qué pasa si el modelo cambia de idioma | Propuesta |
|---|---|---|---|---|---|
| 2.1 | `evaluation/engine.py` · `_requirements` | `criteria[].criterion` **idéntico** al texto de `phase.acceptance_criteria` | se empareja por texto exacto; el criterio está en el idioma del Planner | Si el Reviewer traduce o reformula el criterio, cada criterio pasa a `UNAVAILABLE` ("not assessed"). Con el motor activo y `EVAL_ALLOW_UNVERIFIED=requirements` se aceptaría **sin verificar sin avisar**. Ya ocurre hoy: en `projecto_prueba` it4 solo 3 de 4 criterios coinciden | **eliminar la dependencia**: IDs `AC-1…` en el brief y en el esquema del Reviewer, con emparejamiento por texto como respaldo |
| 2.2 | `agents/reviewer.py` · `parse_review` (severity, category) y `agents/security.py` · `parse_security` | `critical/high/medium/low`, categorías en inglés | valores enumerados en inglés; cualquier otro valor se convierte **sin avisar** en `medium` / `maintainability` / `other` | Si el modelo escribe `"crítica"` o `"alta"`, un hallazgo crítico **deja de bloquear** en `evaluator.evaluate` y en la puerta de seguridad | **aceptar ambos idiomas** (sinónimos en español) y **registrar** cualquier valor desconocido en vez de rebajarlo en silencio |
| 2.3 | `agents/reviewer.py` · `parse_review` (`met`, `approved`) | JSON `true/false` o las cadenas `"true"/"false"` | `met: "sí"` se convierte en `False`; `approved: "sí"` provoca un reintento | Un criterio cumplido se cuenta como **no cumplido** y la fase se bloquea | aceptar `sí/si/yes/verdadero/falso/no`; si el valor es desconocido, `None` (no evaluado) |
| 2.4 | `planning/artifacts.py` · `write_verification` | la misma comparación exacta que 2.1 | igual que 2.1 | En VERIFICATION.md la casilla usa `phase.status` y el criterio del Reviewer aparece duplicado como "extra". Solo afecta a la presentación | se resuelve con los IDs de 2.1 |
| 2.5 | `ui/static/index.html:448` | `c.rtk.startsWith("enabled")`, `c.skills.includes("ECC")` | depende de cadenas de estado en inglés (`RtkOptimizer.status`, `Guidance.status`) | Si se traducen los mensajes de estado (`USER_LANGUAGE`), la UI muestra `rtk off` y "nativas" **sin error** | exponer campos estructurados (`rtk_enabled`, `ecc`) en la API de configuración |
| 2.6 | `skills/registry.py` · `select` | disparadores en inglés (`database`, `security`, `test`, `user`…) | se buscan palabras del objetivo y del brief (en español) | Las tareas en español no activan skills como `sql-databases` ("base de datos") o `secure-coding` ("usuario", "contraseña"). Si el plan pasa a inglés, **cambian las skills elegidas** y con ellas el tamaño del contexto | aceptar disparadores en ambos idiomas (lista en el frontmatter), o medir con la selección fijada |
| 2.7 | `orchestrator/loop.py:502` | razones del motor que empiezan por `security` | depende del formato `f"{check.name}: …"` del motor (nombre estructurado) | solo se rompe si se traducen las razones del motor | **no traducir** las razones internas; mejor comparar por `check.name` |
| 2.8 | `agents/developer.py` · `SUMMARY_RE` | `SUMMARY:` | token del protocolo | Con `RESUMEN:` el resumen queda vacío y se usa `update <archivos>`; no se rompe | token del protocolo: no se traduce |
| 2.9 | `agents/developer.py` · `BLOCK_RE`, `editing/patches.py` | `<<<FILE:`, `PATCH>>>`, `SEARCH/REPLACE` | tokens del protocolo | no dependen del idioma | no se traducen nunca |
| 2.10 | `agents/security.py` · evidencia | cita literal del diff | payload | Si el modelo traduce un comentario que está en español en el código, el hallazgo se descarta (comportamiento correcto) | sin cambio |
| 2.11 | `planning/roadmap.py` · `slugify` | ids de fase derivados del título | el idioma del título cambia el id (`04-tareas-diarias…`) | Solo afecta a planes nuevos; `resume` usa los ids ya guardados | sin cambio; documentarlo |
| 2.12 | `loop.py:74`, `cli.py:206` (confirmaciones) | `y/yes/s/si/sí` | ya aceptan los dos idiomas | - | sin cambio |
| 2.13 | Tests | 94 aserciones del tipo `"texto" in …` en 18 archivos, la mayoría sobre mensajes en inglés | verifican los mensajes actuales | con `AGENT_LANGUAGE=current` siguen siendo válidas | mantenerlas; añadir tests específicos para `en` |

## 3. Medición: línea base (1.3)

**Método (el mismo que se usará en la Etapa 2):**
- `.venv\Scripts\python scripts\context_baseline.py --project <p> --by-language` reconstruye los prompts exactos sin llamar a ningún modelo.
- `estimated_context_tokens = caracteres / 4`. **Es una estimación, no son tokens reales del proveedor.**
- **Idioma por línea**: votación por palabras vacías de cada idioma (las letras acentuadas cuentan como español); las líneas sin señal (código, rutas) cuentan como "neutral".
- **Clasificación por bloque**: `instructions` (traducible), `generated` (plan y feedback que genera un modelo) y `payload` (no traducible). Solo se parte en las cabeceras que escribe AI Project Lab.
- **Contexto medido:**
  - commit `c720801`;
  - configuración leída del `.env` real, sin escribir en él: `ECC_ENABLED=true`, `ECC_SKILLS=append`, `ECC_RULES=true`, `GRAPHIFY_ENABLED=true`, `SKILLS_MAX_CHARS=6000`, `MAX_CONTEXT_CHARS=60000`, `CONTEXT_MODE=legacy`;
  - estado actual de cada proyecto (fase, diff y feedback guardados). Los datos completos están en `docs/language_baseline/*.json`.
- Para comparar en la Etapa 2 hay que **no ejecutar esos proyectos entre medición y medición**, o restaurar su estado.
- **Reproducibilidad (comprobada con 4 repeticiones):**
  - `projecto_prueba` da exactamente los mismos caracteres en cada ejecución: es la **referencia principal**.
  - En `project`, la consulta a Graphify devuelve un texto ligeramente distinto en cada ejecución: el Planner varía entre 8.407 y 8.487 caracteres y el Developer entre 27.062 y 27.142 (±0,3 % del total). Para `project`, la Etapa 2 comparará la mediana de 5 ejecuciones; cualquier diferencia menor que ese ruido no es atribuible al idioma.

### 3.1 `projecto_prueba` (fase `04-tareas-diarias-y-recordatorios`, 55 archivos, diff de 42.070 caracteres)

| Agente | Mensajes | Caracteres | Tokens estimados | Instrucciones | Generado | Payload | % español total |
|---|---|---|---|---|---|---|---|
| Planner | 2 | 8.797 | 2.199 | 2.232 (25,4 %, 0,0 % es) | 0 | 6.565 (74,6 %, 1,6 % es) | 1,2 % |
| Developer | 2 | 75.069 | 18.767 | 15.231 (20,3 %, 0,1 % es) | 2.955 (3,9 %, 95,6 % es) | 56.882 (75,8 %, 1,7 % es) | 5,0 % |
| Reviewer | 2 | 61.031 | 15.258 | 15.057 (24,7 %, 0,1 % es) | 2.696 (4,4 %, 96,3 % es) | 43.278 (70,9 %, 3,4 % es) | 6,7 % |
| Security | 2 | 53.047 | 13.262 | 8.153 (15,4 %, 0,0 % es) | 2.696 (5,1 %, 96,3 % es) | 42.198 (79,5 %, 3,4 % es) | 7,6 % |
| **Total** | 8 | **197.943** | **49.486** | 40.673 (20,5 %) | 8.347 (4,2 %) | 148.923 (75,2 %) | |

### 3.2 `project` (fase `01-foundation…`, 12 archivos, diff de 26.627 caracteres; el propio proyecto tiene documentación en español)

| Agente | Caracteres | Tokens estimados | Instrucciones | Generado | Payload |
|---|---|---|---|---|---|
| Planner | 8.454 | 2.114 | 2.232 (26,4 %) | 0 | 6.222 (73,6 %, 35,1 % es) |
| Developer | 27.109 | 6.777 | 11.623 (42,9 %) | 2.805 (10,3 %, 96,4 % es) | 12.681 (46,8 %, 31,7 % es) |
| Reviewer | 41.098 | 10.274 | 11.525 (28,0 %) | 2.671 (6,5 %) | 26.902 (65,5 %, 50,9 % es) |
| Security | 31.337 | 7.834 | 1.999 (6,4 %) | 2.671 (8,5 %) | 26.667 (85,1 %, 51,3 % es) |
| **Total** | **107.998** | **27.000** | 27.379 (25,4 %, 0,1 % es) | 8.147 (7,5 %, 96,3 % es) | 72.472 (67,1 %, 46,3 % es) |

### 3.3 Bloques principales (`projecto_prueba`)

| Bloque | Tipo | Caracteres | Idioma |
|---|---|---|---|
| system: skills + ECC (Developer y Reviewer) | I | 12.218 cada uno | inglés 66 %, neutral 34 % |
| system: prompt base | I | 1.272–1.602 | inglés |
| system: reglas | I | 425–1.377 | inglés |
| user: `CURRENT PHASE` (plan) | G | 2.696 | español 96 % |
| user: `ROADMAP` | G | 259 | español 88 % |
| user: `GOAL` | P | 108 | español 99 % |
| user: `RELEVANT FILE CONTENTS` | P | 46.713 | código (64 % neutral) |
| user: `DIFF` / `DIFF TO AUDIT` | P | 42.082 | código (39 % neutral, 58 % inglés) |
| user: `STRUCTURAL CONTEXT` (graphify) | P | 5.388 | identificadores |

### 3.4 Ahorro máximo posible

- **Instrucciones traducibles:** 20–25 % del contexto, pero ya están en inglés (0,1 % en español). **Traducirlas no ahorra nada.**
- **Texto generado (plan):** 4,2 % (`projecto_prueba`) y 7,5 % (`project`) del contexto. Es lo único que cambiaría con `AGENT_LANGUAGE=en`.
  - Hipótesis que habrá que medir, no un dato: un texto en inglés equivalente suele tener un 10–20 % menos de caracteres que en español.
  - Con esa hipótesis, el ahorro estimado es de **0,4 %–1,5 % del contexto total**.
  - En tokens reales podría ser algo mayor, porque los tokenizadores BPE suelen partir más el español. El estimador por caracteres **no puede verlo**; si algún proveedor devuelve `provider_tokens`, se registrarán aparte.
- **Payload (67–75 %):** no se traduce nunca. Queda fuera del ahorro.
- **Conclusión:** el ahorro de tokens estará **muy por debajo del 10 %**. El beneficio posible de `AGENT_LANGUAGE=en` es de **fiabilidad**, no de tokens:
  - un idioma coherente para los modelos pequeños y locales;
  - valores enumerados y criterios en el mismo idioma que el esquema;
  - skills que se activan con palabras en inglés.

## 4. Plan para la Etapa 2

### 4.1 Riesgos, de más a menos grave

1. **(Alta, seguridad)** Severidades traducidas que se convierten en `medium` sin avisar (2.2): un hallazgo crítico dejaría de bloquear. Hay que corregirlo antes de cambiar el idioma de nada.
2. **(Alta, corrección)** Criterios emparejados por texto exacto (2.1): si cambia el idioma del plan o del Reviewer, el motor de evaluación se queda sin datos sin avisar. Ya falla en 1 de cada 4 criterios en un caso real.
3. **(Alta, expectativa)** El ahorro de tokens será menor del 2 % (3.4). Hay que decidir si la Etapa 2 sigue adelante por fiabilidad.
4. **(Media)** Con `AGENT_LANGUAGE=en`, el Planner escribiría el plan en inglés. Pero el plan también lo lees tú (`ROADMAP.md`, `PLAN.md`, UI), lo que choca con "el español solo para lo que yo leo". Decisión pendiente (4.3).
5. **(Media)** Conflicto de valores por defecto: hoy la CLI y los informes están en inglés y la UI en español. `USER_LANGUAGE=es` como valor por defecto **cambiaría** la CLI y el informe, y `UI_LANGUAGE=en` cambiaría la UI. Para reproducir el comportamiento actual harían falta `USER_LANGUAGE=current` (o `en`) y `UI_LANGUAGE=es`.
6. **(Media)** La UI depende de cadenas de estado en inglés (2.5).
7. **(Media, medición)** La selección de skills depende del idioma del texto (2.6). Si el plan pasa a inglés, pueden entrar otras skills y el tamaño cambiaría por eso, no por el idioma. La comparación debe informar de qué skills se eligen en cada medición.
8. **(Baja)** `met: "sí"` (2.3), el token `SUMMARY:` (2.8) y los ids de fase (2.11).

### 4.2 Commits propuestos (uno por cambio lógico)

1. `Add AGENT_LANGUAGE/USER_LANGUAGE/UI_LANGUAGE settings (defaults reproduce current behaviour)`: configuración y tests que usan `overrides` o `monkeypatch`, nunca el `.env` real.
2. `Accept Spanish enum values in review/security parsers; never silently downgrade severity` (2.2, 2.3): tests con respuestas en inglés y en español.
3. `Match acceptance criteria by id (AC-n) with text fallback` (2.1, 2.4): tests en ambos idiomas.
4. `AGENT_LANGUAGE=en: language policy block for generated text`: un bloque breve en el prompt de sistema: escribir en inglés el texto generado; copiar literalmente el objetivo, los criterios citados, el código y la salida de herramientas; no traducir nunca claves JSON, enums ni tokens del protocolo. Tests:
   - el objetivo llega intacto;
   - el payload no cambia;
   - los prompts están en inglés;
   - con `current`, los prompts son idénticos byte a byte.
5. `USER_LANGUAGE: localized CLI status lines and REPORT.md headings`: un catálogo pequeño en/es. Los logs y el feedback entre agentes siguen en inglés.
6. `UI_LANGUAGE: en/es catalog for the web UI; structured config fields`: además, comprobar en el navegador que no hay errores en consola en los dos idiomas.
7. `Test secret redaction with Spanish and English payloads`.
8. Medición final con el mismo método, el mismo estado y la misma configuración, informando de la selección de skills; documentación en README, `.env.example` y este documento.

### 4.3 Decisiones que necesito antes de la Etapa 2

1. **¿Seguimos?** El ahorro estimado es menor del 2 %. La justificación sería la fiabilidad.
2. **Idioma del plan con `AGENT_LANGUAGE=en`:**
   - (a) el plan pasa a inglés, incluidos los `.project/*.md` que lees;
   - (b) el Planner escribe en inglés y la UI o el informe muestran el plan tal cual (sin traducción, que costaría tokens);
   - (c) el plan sigue en el idioma del usuario y `en` solo afecta a los resúmenes, a la revisión y al feedback.
3. **Valores por defecto:** para no cambiar nada hoy, propongo `USER_LANGUAGE=current` (CLI y plantillas en inglés, como ahora) y `UI_LANGUAGE=es`. Pediste `USER_LANGUAGE=es` y la UI en inglés por defecto, pero eso cambiaría el comportamiento actual.
4. **Endurecer los parsers (commits 2 y 3) también con `current`:** es una corrección de seguridad, pero cambia el resultado cuando un modelo responde con enums en español. Recomiendo aplicarlo siempre, sin flag.
