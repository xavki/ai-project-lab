# B3: resultados finales (2026-10-08)

**Veredicto (regla congelada, `PROTOCOL.md` §6): UNCLEAR.**

**Recomendación de arquitectura: Claude Direct / Premium Simple.** Se mantiene la arquitectura actual: no se alcanzó GO, así que no hay evidencia para adoptar Free-Team + fallback. Con esto se cierra la investigación; no hay más benchmarks.

| Elemento | Valor |
|---|---|
| Campaña | 12/12 runs, freeze `c3ce036` (identidad en `campaign.json`) |
| Intento 1 | abortado por un defecto del harness y archivado fuera del análisis (`attempts/attempt1_8b31de0/`, `AUDIT.md`) |
| Evidencias | `ledger.jsonl`, `runs/`, `claude_invocations.jsonl`, `campaign.json`, `campaign.log`, `REPORT.md` (generado por `scripts/b3_analyze.py`) |

N=6 tareas emparejadas: es evidencia exploratoria de ingeniería, no inferencia estadística fuerte.

## 1. Resultados observados

### Por tarea

| Tarea | CONTROL (hidden) | Free Team: visible gate | Free Team: hidden | ¿Escalado? | Motivo del escalado | TREATMENT final (hidden) |
|---|---|---|---|---|---|---|
| T1 | 100 % | PASS | 100 % | no | — | 100 % |
| T2 | 100 % | FAIL | 50 % | sí | Gemini Free HTTP 429 en los 2 intentos: no hubo Patch B | 100 % (Claude) |
| T3 | 100 % | FAIL | 0 % | sí | Gemini Free HTTP 429 en los 2 intentos | 100 % (Claude) |
| T4 | 100 % | FAIL | 0 % | sí | Gemini Free HTTP 429 en los 2 intentos | 100 % (Claude) |
| T5 | 100 % | FAIL | 0 % | sí | Gemini Free HTTP 429 en los 2 intentos | 100 % (Claude) |
| T6 | 100 % | PASS | 100 % | no | — | 100 % |

En T2–T5, las columnas del Free Team puntúan el workspace inicial: no se aplicó ningún parche porque el Reviewer no respondió.

### Métricas de la regla de decisión

| Métrica | Valor | GO exige |
|---|---|---|
| Tareas perdidas por TREATMENT frente a CONTROL | 0 / 6 | ≤ 1 |
| Free Team Full Pass (sin escalado) | **2 / 6** | ≥ 3 |
| Claude avoided | **2 / 6** (6 → 4 invocaciones) | ≥ 3 |
| Fiabilidad de infraestructura | **66,7 %** (4 fallos: T2–T5, Gemini Free 429) | ≥ 90 % |
| Vetos de seguridad o regresión | 0 | 0 |

- **No es NO-GO:** Full Pass y Claude avoided son 2, no ≤ 1, y no hay vetos.
- **No es GO:** Full Pass, Claude avoided y la fiabilidad están por debajo del umbral.
- Por tanto, **UNCLEAR**.

### Calidad final

- CONTROL: 100 % de los hidden tests en las 6 tareas.
- TREATMENT final: 100 % en las 6 tareas (2 del Free Team y 4 de Claude como fallback).
- Ningún hallazgo de seguridad bloqueante en ninguna rama.

### Latencia, consumo y coste

| | CONTROL | TREATMENT |
|---|---|---|
| Tiempo medio por run | 31,0 s | 87,0 s (incluye las esperas de 60 s antes de reintentar Gemini) |
| Invocaciones de Claude CLI | 6 | 4 |
| Coste de Claude (precio de lista declarado por la CLI; uso por suscripción) | 2,29 USD | 1,51 USD |
| Groq `qwen/qwen3.8-27b` | — | 6/6 llamadas correctas, latencia media 0,57 s, 3475 tokens de entrada y 1076 de salida |
| Gemini Free `gemini-3.8-flash` | — | 12 intentos, 2 correctos (latencia media 11,8 s) y 10 con HTTP 429; 1816 tokens de entrada y 404 de salida |
| Gemini Paid | 0 | 0 |

- Claude CLI: 10 de 12 invocaciones usadas, con una duración media de 28,2 s (de 22,5 a 32,5 s) y `claude-opus-5-5` en todas.
- Tiempo total de la campaña: 708 s.

### Incidencias de infraestructura

1. **Intento 1 (freeze `8b31de0`), abortado.** El harness invocaba una Claude CLI antigua (2.1.140) que rechazaba las opciones congeladas. Se archivó por decisión del usuario y se corrigió el harness. Detalle en `AUDIT.md`.
2. **Campaña válida.** Gemini Free devolvió **HTTP 429 en el primer intento de las 6 runs de TREATMENT**.
   - Se aplicó la única regla de recuperación prerregistrada: un reintento tras 60 s con el mismo modelo.
   - El reintento funcionó en T1 y T6; en T2–T5 volvió a dar 429. Esas runs se registraron como fallo de infraestructura y escalaron a Claude, según el protocolo.
   - El harness solo registra el código HTTP, así que no distingue el límite por minuto del diario.
   - No hubo fallos de Groq ni de Claude CLI.

## 2. Interpretación (no forma parte del veredicto)

- **El resultado UNCLEAR se debe sobre todo a la disponibilidad del free tier de Gemini, no a la calidad medida del Free Team.**
  - En las 2 tareas en las que el Free Team completó su flujo, pasó todos los tests visibles y hidden.
  - Las 4 escaladas se debieron a 429 del Reviewer, no a que el visible gate rechazara un parche.
- **Dato exploratorio, NO prerregistrado.** Se puntuó offline, con el mismo scorer en Docker y sin llamadas a modelos, el Patch A de Groq que quedó guardado en las 6 runs (`EXPLORATORY_PATCH_A.json`):
  - visibles: 6/6;
  - todos los hidden: 5/6; en T3, 0,5, el mismo caso de `roles` como cadena que falla la `naive`.

  Sugiere que el Developer gratuito es capaz en estas tareas. Pero no mide el flujo prerregistrado: el Reviewer podría haber mejorado o empeorado Patch A, y con N=6 no permite generalizar.
- **Calidad final:** el fallback a Claude funcionó como estaba diseñado (100 % en las 4 tareas escaladas). La arquitectura híbrida no perdió calidad; el problema es que, en estas condiciones, apenas ahorró invocaciones (2/6) y fue casi 3 veces más lenta por run.
- **Límites:**
  - tareas pequeñas (1–3 tests por suite);
  - un único reintento prerregistrado ante 429;
  - una sola ejecución por celda;
  - en este diseño, Claude no ejecuta código.
- **Conclusión práctica:** con las cuotas gratuitas actuales de Gemini, el Free Team no es operativamente fiable como primera línea. La regla congelada no permite elegirlo, así que se mantiene **Claude Direct / Premium Simple**.
