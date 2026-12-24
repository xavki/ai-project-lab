# Benchmarks

Cuatro experimentos con criterios de decisión escritos antes de medir. Cada carpeta contiene el protocolo o los criterios, las tareas, la evidencia de cada ejecución y el informe.

| | Pregunta | Diseño | Veredicto | Informe |
|---|---|---|---|---|
| **H7** | ¿Ayudan las capacidades auxiliares con un modelo local (Ollama)? | 4 tareas, 24 ejecuciones | 2 no cumplen criterios, 2 con evidencia insuficiente | [report.md](h7/report.md) |
| **B1** | ¿Un Reviewer premium mejora a un Developer barato? | 8 tareas × 3 repeticiones × 2 brazos | **NO-GO** | [REPORT.md](b1/REPORT.md) |
| **B2** | ¿Local primero y escalado de pago ahorra llamadas? | 6 tareas × 2 repeticiones × 2 brazos | **NO-GO** | [REPORT.md](b2/REPORT.md) |
| **B3** | ¿Un equipo de capas gratuitas evita llamadas al modelo premium? | 6 tareas emparejadas | **UNCLEAR** | [RESULTS.md](b3/RESULTS.md) |

## Cómo leer los resultados

- **Son evidencia de ingeniería, no conclusiones generales.** Las muestras son pequeñas y las tareas, cortas.
- **B1 tuvo efecto techo:** el Developer solo ya cumplía el 100 % de los requisitos, así que no había margen de mejora que medir.
- **B2 empató en un nivel bajo:** los dos brazos pasaron el 33,3 % de las pruebas ocultas. La igualdad de calidad no significa buena calidad.
- **B3 quedó condicionado por la cuota:** 4 de las 6 tareas escalaron por errores HTTP 429, no porque un parche fallara.
- Ningún experimento demuestra que los modelos gratuitos superen a los de pago.

## Reproducibilidad

- Los scripts de análisis (`scripts/b1_analyze.py`, `scripts/b2_analyze.py`, `scripts/b3_analyze.py`) trabajan sobre la evidencia guardada.
- Volver a lanzar las campañas requiere cuentas propias en los proveedores y puede tener coste.
- **Identificadores de commit:** los protocolos e informes citan commits del historial de desarrollo, que no se publica. Se conservan tal cual porque forman parte de la evidencia congelada, pero no se resuelven en este repositorio.
- De los JSON de B1 se eliminaron las variables de entorno de la máquina que había guardado el harness. Los resultados no se modificaron.
