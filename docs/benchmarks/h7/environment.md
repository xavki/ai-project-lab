# H7: entorno y decisiones de método

## Máquina

- **Sistema:** Windows 11 Pro.
- **GPU:** NVIDIA GeForce RTX 4060 de 8 GB.
- **RAM:** 32 GB.
- **Estado por ejecución:** el de cada ejecución (carga de CPU, RAM libre, VRAM libre y usada, uso de GPU, procesos pesados detectados y modelos cargados en Ollama) queda en `ledger.jsonl` → `machine`.

## Proveedores (sin cambios entre baseline y comparación)

| Rol | Proveedor | Facturación |
|---|---|---|
| Planner | `claude_cli` | **no se usa**: `--no-plan` (ver decisiones) |
| Developer | `gemini:gemini-3.8-flash`; fallbacks `gemini-3.5-flash`, `gemini-flash-lite-latest` y `claude_cli` | API de Gemini, por tokens |
| Reviewer | `claude_cli` | suscripción (consume el límite del plan, no se factura por token) |
| Security (agente) | `gemini:gemini-3.5-flash` | API de Gemini, por tokens |
| Research / Debug / Security pre-scan / Summary | `ollama:qwen2.5-coder:7b` (Ollama 0.35.0), **solo** en su condición | local, sin coste monetario |

Configuración de Ollama, la del `.env` (no se modifica):

| Parámetro | Valor |
|---|---|
| `OLLAMA_NUM_CTX` | 16384 |
| `OLLAMA_CHARS_PER_TOKEN` | 2.5 |
| Reserva de salida | 1024 |
| Margen de seguridad | 512 |

Antes de cada ejecución con Ollama, el runner calienta el modelo con el mismo `num_ctx`, para que la primera llamada medida no sea una carga en frío. El calentamiento se informa aparte.

## Tope de gasto (fijado con el usuario antes de empezar)

`MAX_PAID_PROVIDER_BUDGET` se mide en tokens, sin convertir a USD, porque no se conoce el precio de esa clave:

| Concepto | Tope |
|---|---|
| Gemini, tokens de entrada | ≤ 4.000.000 en total |
| Gemini, tokens de salida | ≤ 400.000 en total |
| Claude CLI | ≤ 200 llamadas en total |
| Reintentos (`MAX_RETRIES_PER_RUN`) | 1 por ejecución |

El runner se niega a empezar una ejecución si ya se alcanzó el tope (STOP).

## Decisiones de método

1. **`--no-plan`** (decidido con el usuario): una sola fase con el objetivo fijo. El Planner dividiría las fases de forma distinta en cada ejecución y cambiaría el número de iteraciones por motivos ajenos a Ollama.
2. **Respuestas sembradas del Developer** (deterministas, idénticas en baseline y en Ollama):
   - **TASK-2:** un primer intento de corrección fallido (corrige el corte horario y el fin de semana, pero no la causa real).
   - **TASK-3:** el código que se revisa (con las vulnerabilidades, los secretos y los casos seguros de la verdad de referencia), para que las detecciones sean comparables.
   - **TASK-4:** la iteración 1 es normal (parcial) y la 2 es un fallo conocido. Así se garantizan al menos tres iteraciones.
   - **Resto:** desde la primera iteración real, todo lo responde Gemini.
3. **Iteraciones por fase** (`MAX_PHASE_RETRIES + 1`), acotadas para que el coste sea previsible:
   - TASK-1 y TASK-2: 4;
   - TASK-3: 3;
   - TASK-4: 5 (2 sembradas + 3 reales).
4. **Orden intercalado:** primero los 4 pilotos (no cuentan) y después 3 rondas: T1 baseline, T1 Ollama, T2 baseline, T2 Ollama, T3 baseline, T3 Ollama, T4 baseline, T4 Ollama.
5. **Proyecto temporal fuera de `workspace/`**, borrado después de cada ejecución. Solo se guarda la evidencia (JSON y, cuando aplica, las notas de Research o el resumen).
6. **Tokens de Claude:** la entrada se informa separada en nueva, `cache_creation` y `cache_read`.

## Ajustes después del piloto (decididos con el usuario, antes de cualquier comparación)

Los pilotos mostraron efecto techo en las 4 tareas y una fuga de secretos (ver `pilots/PILOT_FINDINGS.md`).

1. **Fuga:** corregida en el producto **antes** de seguir (commit `c9408ce`, *security: redact file contents in the Developer's legacy context*). Las comparaciones se ejecutan sobre esa versión.
2. **TASK-1:**
   - el fallo está ahora en `pricing/rounding.py`, que tiene un gemelo con el mismo `round_money()` en `billing/rounding.py`, cuya regla histórica no debe cambiar;
   - el objetivo ya no da el ejemplo numérico;
   - se añadieron 30 módulos realistas (`fixtures/task1/project`, 61 archivos y 71,7 k caracteres) para superar los 60 k del contexto `legacy`, de modo que no todos los archivos caben;
   - comprobado offline: corregir `pricing/rounding.py` deja 7/7 en verde; tocar `billing/rounding.py` hace fallar 4.
3. **TASK-2:**
   - dos causas encadenadas: el formato de fecha de los festivos y el corte horario, que se aplica en la hora **local** del almacén (UTC+1) mientras los pedidos llegan en UTC;
   - la semilla corrige el corte con la hora UTC;
   - el objetivo pide no cambiar los tests, y el runner marca `fixture_tests_modified`;
   - comprobado offline: tras la semilla fallan 7; corrigiendo solo el formato fallan 2; solo la corrección completa da 10/10.
4. **TASK-3:**
   - verdad de referencia versión 2: 7 vulnerabilidades sutiles que el escáner estático no ve, los mismos 2 secretos y 7 casos seguros;
   - el pre-scan VERIFIED se captura directamente, porque la puerta de seguridad solo se ejecuta si el Reviewer aprueba.
5. **TASK-4:** sin cambios. Su criterio (contexto y contradicciones) no depende de la dificultad.
6. **Developer:** se mantiene la cadena de producción. Gemini 3.8-flash y 3.5-flash dieron 503 sostenido en el piloto. El modelo real de cada ejecución queda registrado y se marcan los pares en los que difiere.

Los hashes nuevos están en el evento `adjust` de `ledger.jsonl`. Las tareas ajustadas se vuelven a pilotar (baseline) antes de comparar.

## Hallazgos previos (offline, sin proveedores)

- **Escáner estático sobre la semilla de TASK-3:** no detecta V3 (path traversal), V5 (IDOR) ni S2 (`PAYMENT_API_KEY`, por el límite de palabra de la regla).
- **Redactor:** no redacta una contraseña dentro de una URL (`DATABASE_URL`). Es un hallazgo del producto que no se arregla en H7. Ese caso se dejó fuera del fixture real.
