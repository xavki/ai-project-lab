# O2: contexto del Developer con y sin Research / ITERATION_SUMMARY

## Cómo reproducirlo

```bash
.venv\Scripts\python scripts\context_baseline.py --project projecto_prueba --o2 docs/o2/research_sample_projecto_prueba.json
```

- **Resultado guardado:** `docs/o2/context_comparison_projecto_prueba.json`. Dos repeticiones dieron una salida idéntica byte a byte.
- **Método:**
  - no se llama a ningún modelo;
  - el mensaje del Developer se construye con las mismas funciones que usa el bucle (`ContextBuilder.build` / `build_hybrid`), a partir del estado guardado de `projecto_prueba` (fase `04-tareas-diarias-y-recordatorios`);
  - los tokens son **estimados** (caracteres / 4), no tokens del proveedor;
  - el prompt de sistema no cambia con O2, así que solo se compara el mensaje de usuario.
- **Muestra de Research:** Ollama no está instalado, así que no hay una respuesta real. `research_sample_projecto_prueba.json` es una respuesta de ejemplo **escrita a mano** con datos reales del proyecto: 3 citas reales, 1 cita inventada y 1 archivo inexistente. Pasa por la tubería real (verificación de citas, límite `RESEARCH_MAX_CHARS=4000` y renderizado). **Esto mide el mecanismo y su coste de contexto, no la calidad de un modelo.**
- **Esquema v2 (H5):** la muestra se pasó al esquema v2 (observed / inferred / unknown) con el mismo contenido, más dos símbolos, una relación y una incógnita. Las cifras de abajo se midieron con la muestra v1; el renderizado v2 tiene otro tamaño y no se ha vuelto a medir.

## Resultados

| Mensaje de usuario del Developer | legacy | hybrid |
|---|---|---|
| Sin Research ni resumen | 60.063 caracteres (≈15.016 tokens estimados) | 13.753 (≈3.438) |
| Con Research | 60.065 (**+2**) | 15.617 (**+1.864; +13,6 %**) |
| Con ITERATION_SUMMARY | 60.065 (**+2**) | 15.160 (**+1.407; +10,2 %**) |

- **Research:**
  - la nota ocupa 1.862 caracteres;
  - 3 citas verificadas y 1 rechazada ("line range 90-92 does not exist"), que no llega al Developer;
  - 1 ruta inexistente descartada.
- **ITERATION_SUMMARY:** 1.405 caracteres, **frente a 87.774 caracteres de historial bruto** de la fase: diff de 42.070, logs de la fase 42.173 y salida de tests 3.529.

## Lectura honesta

- **Research no reduce el contexto; lo aumenta o lo desplaza:**
  - en **legacy** el mensaje ya está en su tope (`MAX_CONTEXT_CHARS=60000`): las notas **desplazan** ~1.860 caracteres de contenido de archivos, con el mismo total;
  - en **hybrid**, las notas se **suman**: +13,6 %.
- **Por qué podría compensar** es otra pregunta: la calidad de las notas (qué archivos señala, riesgos, citas verificadas). No se puede medir sin un modelo real y ejecuciones completas.
- **ITERATION_SUMMARY tampoco reduce el contexto del Developer actual**: se añade al feedback, que sigue siendo la fuente de verdad (+10,2 % en hybrid; en legacy desplaza contenido). Frente al historial bruto que condensa, ocupa **el 1,6 %**. Pero hoy el Developer no recibe ese historial bruto, así que eso **no es un ahorro real**: solo indica que, si algún día se quisiera darle historial, el resumen sería mucho más barato que los logs.
- **Ninguna de las dos capacidades se justifica por ahorro de contexto.** Solo tendrían sentido si mejoran la calidad (menos iteraciones o menos fallos), y eso requiere medirlo con Ollama real.
