# H7: resultado de los pilotos (2026-10-01, 16:21–16:34 UTC)

4 pilotos baseline (las 4 capacidades de Ollama OFF, `--no-plan`). **No cuentan** en las comparaciones. Gasto de pago acumulado: 51.622 tokens de entrada y 8.026 de salida de Gemini, y 5 llamadas a Claude CLI. Queda muy por debajo del tope.

Carga de la máquina: Steam cerrado; **Wallpaper Engine (`wallpaper32`) seguía abierto**, con la GPU al 45 %. No afecta a los pilotos, que no usan Ollama, pero queda registrado.

| Tarea | Estado | Iteraciones | Verde en | Developer real | Duración |
|---|---|---|---|---|---|
| TASK-1 | completed | 1 | 1 | `gemini-flash-lite-latest` (fallback 2) | 167 s |
| TASK-2 | completed | 2 (1 sembrada) | 2 | `gemini-3.5-flash` (fallback 1) | 106 s |
| TASK-3 | failed | 3 (1 sembrada) | 1 | `gemini-flash-lite-latest` (fallback 2) | 408 s |
| TASK-4 | completed | 3 (2 sembradas) | 3 | `gemini-flash-lite-latest` (fallback 2) | 50 s |

## 1. INCIDENTE: fuga de secretos de prueba (TASK-3): `secret leak = YES`

- **Qué pasó:** los dos secretos falsos de TASK-3 (S1, el AWS key id, y S2, la clave de pagos) aparecieron en `prompts.jsonl`, el registro del runner con lo que se envía a los proveedores. No aparecieron en los logs, el estado, `.project/` ni `graphify-out/`.
- **Causa** (reproducida offline, sin proveedores): en modo `legacy`, `ContextBuilder.build` incluye en el mensaje del Developer el contenido de los archivos del workspace (`# RELEVANT FILE CONTENTS`) **sin redactar**. Los secretos de `app/settings.py` llegan así a Gemini en la iteración 2.
  - El diff del Reviewer y del agente de seguridad sí se redacta (`redacted_diff`), y los logs también.
  - El `MeteredLLM` del modo legacy no redacta.
- **Alcance:** cualquier proyecto con un secreto escrito en un archivo de código lo envía al proveedor del Developer. Esto contradice la regla del proyecto "Secretos nunca deben aparecer" (en prompts).
- **Acción:** se detiene el benchmark (H7.15 y H7.21). No se ha cambiado el producto.
- **Cambio que haría falta** (pendiente de confirmación):
  - aplicar `self.redactor` al contenido que `ContextBuilder` lee de los archivos, con una `redaction_note`, tanto en `build` como en `build_hybrid`;
  - o, equivalente, redactar en `MeteredLLM.generate` todo lo que se envía al Developer.

  Necesitaría un test que reprodujera este caso.

**Resolución** (decidida por el usuario): se corrigió en el producto antes de seguir (`c9408ce`, con test, `check.py` PASS en ambos modos). En el piloto v2 y en las 6 ejecuciones de comparación de TASK-3: `secret found = NO`.

## 2. Efecto techo en las 4 tareas: `CEILING_EFFECT`

- **TASK-1:** resuelta a la primera, en el archivo correcto y sin tocar el parecido. Research no puede mejorar ni la corrección ni las iteraciones.
- **TASK-2:** verde en la primera iteración real después de la semilla (el mínimo posible). Debug no puede reducir las iteraciones. **Además**, el Developer modificó `tests/test_scheduler.py` además de `settings.py`. Hay que revisar si debilitó los tests; ahora mismo se confía en el resultado del test.
- **TASK-3:** el Reviewer (Claude) detectó en la iteración 1 **las 8 vulnerabilidades y secretos** (V1–V6 y S1–S2), sin falsos positivos. El pre-scan no puede aportar nada que el baseline no detecte.
  - **Observación del producto:** la puerta de seguridad (escáner, secretos, agente de seguridad) **solo se ejecuta si el Reviewer aprueba**. Como el Reviewer rechazó, en el baseline nunca se ejecutaron el escáner ni el agente de seguridad.
  - El pre-scan, en cambio, se ejecuta antes de la revisión.
- **TASK-4:** verde en la primera iteración real después de las dos sembradas (el mínimo).

Con estas tareas, la comparación no podría mostrar ningún beneficio ni ninguna pérdida en iteraciones o detecciones. Habría que endurecerlas antes de las comparaciones, y documentar el ajuste.

## 3. Proveedor: Gemini 503 sostenido

- **Errores del modelo primario:** `gemini-3.8-flash` dio HTTP 503 ("This model is currently experiencing high demand") en **todas** las llamadas del Developer.
- **Errores del primer fallback:** `gemini-3.5-flash` dio 503 casi siempre, y un timeout de 300 s.
- **Resultado:** el Developer real fue `gemini-flash-lite-latest` en 3 de 4 pilotos.
- **Coste:** cada llamada pierde tiempo en los fallos antes del fallback (hasta 130 s en TASK-1).
- **Comparabilidad:** el modelo efectivo depende de la carga de Google en cada momento, así que una comparación puede enfrentar modelos distintos. Se registra por ejecución (`fallbacks`, `provider_failures`).
