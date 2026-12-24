# O3: contexto con y sin Debug / Security pre-scan

## Cómo reproducirlo

```bash
.venv\Scripts\python scripts\context_baseline.py --project projecto_prueba --o3 docs/o3/debug_sample_projecto_prueba.json docs/o3/precheck_sample_projecto_prueba.json
```

- **Resultado guardado:** `docs/o3/context_comparison_projecto_prueba.json`. Dos repeticiones dieron una salida idéntica.
- **Método:** el mismo que en O2. No se llama a ningún modelo; el contexto se construye con las funciones del bucle (`ContextBuilder`, `ReviewerAgent` capturado); tokens **estimados** (caracteres / 4).
- **Muestras:** Ollama no está instalado, así que son respuestas **escritas a mano** con código real de `projecto_prueba` (fase 04):
  - **Debug:** 2 citas reales y 1 inventada, que el verificador rechaza.
  - **Pre-scan:** 1 señal real, promovida a finding `low`, y 1 inventada (`eval(...)` crítica), que queda como señal no verificada y **no bloquea**.
- **Lo que mide:** el coste de contexto del mecanismo, no la calidad de un modelo.

## Resultados

| Mensaje de usuario | Sin la capacidad | Con la capacidad |
|---|---|---|
| Developer, legacy, con Debug (hipótesis de 1.328 caracteres) | 60.063 | 60.063 (**+0**: desplaza contenido de archivos, porque el mensaje está en su tope) |
| Developer, hybrid, con Debug | 13.753 | 15.083 (**+1.330; +9,7 %**) |
| Reviewer, con señales del pre-scan (sección de 740 caracteres) | 49.761 | 50.503 (**+742; +1,5 %**) |

## Lectura honesta

- **Ninguna de las dos capacidades ahorra contexto.**
  - Debug añade un 9,7 % al Developer en hybrid y, en legacy, desplaza contenido de archivos.
  - El pre-scan añade un 1,5 % al Reviewer.
  - Solo compensarían si mejoran la calidad (fallos resueltos antes, hallazgos reales encontrados), y eso requiere ejecuciones con Ollama real.
- **La medición encontró un error real, ya corregido** (commit `f1d3cb4`). En modo hybrid, `build_hybrid` descartaba `debug_hypotheses`, así que las hipótesis nunca llegaban al Developer. Un test cubre ahora los dos modos.
