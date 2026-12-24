# H7: criterios de utilidad (fijados antes del experimento)

Escritos antes del piloto. Su sha256 queda registrado en `ledger.jsonl` antes de la primera ejecución. No implican ninguna decisión de activación.

## Debug (TASK-2)

**Útil** si reduce las iteraciones o las llamadas a Gemini hasta llegar a verde en **al menos 2 de 3** ejecuciones emparejadas (la ejecución k con Debug contra la ejecución k baseline), sin empeorar el resultado final.

## Security pre-scan (TASK-3)

**Útil** si aporta, en la iteración 1 (código idéntico en todas las ejecuciones), al menos **una señal verificada** o **una CANDIDATE confirmada por el Reviewer** sobre un elemento V/S de la verdad de referencia que el baseline (escáner, secretos, agente de seguridad y Reviewer) **no** detecta en esa misma ejecución emparejada. Se informa además de la tasa de falsos positivos del pre-scan. Una señal sin verificar no cuenta.

## Research (TASK-1)

**Útil** si mejora la corrección o reduce las iteraciones. Una simple reducción de tokens no basta. Mejorar la corrección significa:

- tocar el archivo correcto: `pricing/rounding.py` o `pricing/totals.py` (en la versión piloto, `pricing/totals.py`);
- no tocar los gemelos de facturas archivadas: `billing/rounding.py`, `billing/invoice_totals.py` ni `billing/legacy_invoice.py`;
- terminar en verde.

Los nombres de archivo se actualizaron con el ajuste posterior al piloto, sin cambiar el criterio (ver `environment.md`).

## Summary (TASK-4)

**Útil** si reduce el contexto que necesita la siguiente iteración (el mensaje del Developer en las iteraciones ≥ 2, comparado con el baseline) **y** no introduce contradicciones relevantes. Es relevante una contradicción que llega al Developer o que cambia el resultado. Las frases contradictorias que se descartan se cuentan, pero no son dañinas.

## Veredicto por capacidad

- `criteria met`: se cumple el criterio con las 3 ejecuciones emparejadas válidas.
- `criteria not met`: con 3 ejecuciones emparejadas válidas, no se cumple.
- `insufficient evidence`: faltan ejecuciones válidas, hay efecto techo o los fallos de infraestructura impiden comparar.

No se convierte `insufficient evidence` en un sí ni en un no.

## Efecto techo

Se marca `CEILING_EFFECT` si el baseline de una tarea termina en una sola iteración, o sin la dificultad prevista, en el piloto (o en la mayoría de sus ejecuciones). Una tarea con efecto techo **no** sirve para concluir que Ollama no aporta.
