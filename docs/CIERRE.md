# Cierre del proyecto

AI Project Lab se cerró en diciembre de 2026. Este documento resume por qué, qué quedó funcionando, qué no llegó a validarse y qué se aprendió.

## Por qué se cerró

El proyecto partía de una hipótesis: *un equipo de agentes orquestado, apoyado en modelos gratuitos o baratos, puede acercarse a la calidad de un modelo premium con menos coste*. Se midió con benchmarks de protocolo prerregistrado, y no se confirmó:

| Benchmark | Pregunta | Resultado |
|---|---|---|
| [B1](benchmarks/b1/REPORT.md) | ¿Añadir un Reviewer premium mejora a un Developer barato? | **NO-GO**: 0,0 pp de mejora y el doble de tiempo |
| [B2](benchmarks/b2/REPORT.md) | ¿Empezar por un modelo local y escalar al de pago ahorra llamadas? | **NO-GO**: 0 % de llamadas evitadas |
| [B3](benchmarks/b3/RESULTS.md) | ¿Un equipo de capas gratuitas evita llamadas al modelo premium? | **UNCLEAR**: 2 de 6 tareas; las cuotas gratuitas fallaron en las otras 4 |

Las capacidades auxiliares con un modelo local ([H7](benchmarks/h7/report.md)) tampoco cumplieron sus criterios.

Sin esa ventaja, usar directamente un asistente de código es más simple que mantener un orquestador. La decisión fue cerrar y documentar, no buscar otra justificación.

**Lo que estos resultados no dicen:** no demuestran que los modelos gratuitos superen a los de pago, ni que la orquestación multiagente no sirva en general. Las muestras son pequeñas (8, 6 y 6 tareas), las tareas son cortas y en B1 hubo efecto techo: el modelo base ya resolvía el 100 %.

## Estado final

**Completo y activo por defecto**

- Bucle Planner → Developer → tests → git → Reviewer → Security, con reanudación, parada y simulación.
- Planificación por fases con criterios de aceptación.
- Proveedores intercambiables con fallback.
- Interfaz web, CLI, servidor MCP de solo lectura, varios proyectos y métricas.

**Completo y opcional**

- Sandbox Docker, validado con Docker real en Windows + WSL 2 ([detalle](DOCKER_VALIDATION.md)).

**Implementado, pero desactivado por defecto** (sin evidencia suficiente para activarlo)

- `EvaluationEngine` como autoridad: funciona en modo sombra.
- Edición por patches, llamadas a herramientas, contexto `hybrid` y cliente MCP.
- Capacidades auxiliares con Ollama.

## Limitaciones conocidas

- Con el sandbox `process`, el predeterminado, no hay aislamiento real: el código generado corre con los permisos del usuario.
- `orchestrator/loop.py` concentra demasiada lógica (más de 1.100 líneas). Es la principal deuda técnica.
- Los trabajos lanzados desde la UI o MCP mueren con el proceso; se recuperan con `resume`.
- Si el proceso cae entre el Developer y los tests, se pierde el registro de esa iteración.
- Los logs no rotan.
- La redacción de secretos funciona por patrones: no detecta un secreto con un nombre neutro.
- El sandbox no se ha validado en Linux ni macOS nativos.

## Aprendizajes

1. **Validar la premisa antes de construir.** El primer benchmark de valor llegó después de unas 10.000 líneas de código. Debió ser lo primero.
2. **Prerregistrar la decisión.** Congelar protocolo, umbrales y regla GO/NO-GO antes de medir evitó reinterpretar los resultados.
3. **Las capas gratuitas no son infraestructura.** En B3, los errores HTTP 429 dejaron la fiabilidad en el 66,7 %.
4. **Un «no evaluado» no es un «correcto».** Separar `PASS`, `FAIL`, `SKIPPED` y `UNAVAILABLE` destapó aprobaciones que no lo eran.
5. **La seguridad debe ser determinista y tener una sola frontera.** Redactar en el único punto de salida hacia los modelos cubrió caminos que las redacciones parciales dejaban abiertos.
6. **Lo desactivado por defecto se acumula.** Varias funciones se construyeron sin llegar a activarse.
7. **Las evidencias también filtran datos.** Un harness de benchmarks debe guardar una lista blanca de configuración, nunca el entorno completo.

## Piezas con valor propio

| Módulo | Para qué sirve |
|---|---|
| `ai_lab/secret_guard.py` | archivos protegidos y redacción de secretos |
| `ai_lab/execution/command_policy.py` | política ALLOW / DENY / ASK para comandos propuestos por un modelo |
| `ai_lab/execution/workspace.py` | confinamiento de rutas, symlinks incluidos |
| `ai_lab/execution/sandbox.py` | `docker run` endurecido para código no confiable |
| `ai_lab/mcp_client.py` | cliente MCP por stdio, solo con la biblioteca estándar |
| [`docs/benchmarks/`](benchmarks/README.md) | metodología: protocolo congelado, ledger y regla de decisión |
