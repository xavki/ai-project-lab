# Contrato Plan → Reviewer → EvaluationEngine (criterios de aceptación)

Estado: **versión 2** (`review_schema_version: 2`). Código: `ai_lab/planning/roadmap.py` (IDs), `ai_lab/agents/reviewer.py` (esquema y parser), `ai_lab/evaluation/criteria.py` (emparejamiento).

## 1. IDs estables de los criterios

- **Formato:** `phase-<NN>-c<MM>`, por ejemplo `phase-04-c07`.
  - `<NN>` es el número con el que empieza el id de la fase (`04-tareas…` → `phase-04`). Si el id de la fase no empieza por un número, se usa el id completo.
  - `<MM>` sale de un **contador por fase** (`criteria_seq`) que se guarda con el plan y **solo crece**.
- **Asignación:** un criterio recibe ID una sola vez, cuando no tiene. Los IDs existentes **no cambian nunca**: ni al editar el texto, ni al reordenar, ni al insertar criterios. Un ID eliminado no se reutiliza. Un ID duplicado (por ejemplo, al copiar y pegar a mano) se sustituye por uno nuevo en la segunda aparición.
- **Formato en JSON** (`.project/roadmap.json` y el estado): cada criterio es un objeto, así el ID viaja con su texto si editas o reordenas a mano:

  ```json
  "acceptance_criteria": [{"id": "phase-04-c01", "text": "..."}, {"text": "criterio nuevo, aún sin id"}],
  "criteria_seq": 1
  ```

  También se aceptan cadenas simples, que es el formato de los planes anteriores. Reciben ID al cargarse.
- **Persistencia:**
  - La asignación es **determinista**: el mismo plan guardado produce siempre los mismos IDs nuevos.
  - Se persiste de forma **atómica** con `StateStore.save` (archivo temporal + `os.replace`) **antes** de ejecutar ninguna fase, y por tanto antes de llamar al Reviewer.
  - Lugares donde se asigna y persiste:
    - `plan()`, al crear el plan;
    - `run()`, cuando se ha editado `roadmap.json` a mano;
    - `_execute()`, para estados antiguos: resume o un plan guardado antes de que existieran los IDs.
  - Si el proceso cae entre la asignación y el guardado, la ejecución siguiente vuelve a calcular **los mismos** IDs (test `test_8_…crash…`).
- **Trazabilidad:** el ID aparece en:
  - el plan (`roadmap.json`, estado);
  - el brief de la fase que reciben el Developer, el Reviewer y Security (`- [phase-04-c03] texto`);
  - los ítems del check `requirements` del EvaluationEngine (`id`, `matched_by`);
  - `VERIFICATION.md` (`- [x] [phase-04-c03] texto - evidence: …`).

## 2. Respuesta del Reviewer (v2)

```json
{
  "review_schema_version": 2,
  "approved": true,
  "score": 8,
  "summary": "…",
  "issues": [{"severity": "high", "category": "bug", "file": "…", "line": 1, "description": "…", "suggested_fix": "…"}],
  "tests": {"passed": true, "failed": [], "missing": []},
  "criteria": [{"id": "phase-04-c03", "met": true, "evidence": "test_x in tests/test_y.py"}]
}
```

| Campo | Valores | Notas |
|---|---|---|
| `review_schema_version` | `2` | Se acepta el entero o la cadena `"2"`. Si falta: formato legacy. Cualquier otro valor: se registra (evento `review_schema_unknown` y aviso en la consola) y se trata como legacy, sin romper la fase |
| `criteria[].id` | ID del brief | Obligatorio en v2 |
| `criteria[].criterion` | texto | Opcional en v2: si falta, el orquestador rellena el texto a partir del ID |
| `criteria[].met` | `true/false`; también `yes/sí/si/no` | Cualquier otro valor → `null`: no determinado, `UNAVAILABLE`, nunca `false` en silencio (`docs/LANGUAGE_AUDIT.md` 2.3) |
| `issues[].severity` | `critical/high/medium/low`, y sus equivalentes en español | Un valor desconocido → `invalid`, con el valor original (ver H2 en `docs/AUDIT.md`) |

## 3. Emparejamiento (`ai_lab/evaluation/criteria.py`)

1. **v2, por ID:** cada criterio de la fase se busca por su ID. Si el Reviewer traduce o reformula el texto pero conserva el ID, se empareja.
2. **v2, respaldo por texto:** si un criterio de la fase no aparece por ID, se intenta por **texto normalizado**. Cuando empareja así, el check lo registra (`<id>: not matched by id; matched by normalized text`), y también los IDs devueltos que la fase no tiene.
3. **Adaptador legacy** (sin `review_schema_version`, o con una versión desconocida): solo texto normalizado; los IDs que traiga la respuesta no se usan.
4. **Normalización:** sin distinguir mayúsculas ni tildes, sin comillas ni backticks, espacios colapsados y sin puntuación final (`.;:`). Nada más difuso: dos entradas del Reviewer con el mismo texto normalizado se consideran ambiguas y no se usan.
5. **Sin emparejamiento fiable** → el criterio queda `UNAVAILABLE` ("not assessed by the reviewer (no match by id or text)"). **Nunca `PASS`.** En `VERIFICATION.md` aparece como `NOT ASSESSED` (antes se marcaba como cumplido si la fase terminaba).

Las entradas del Reviewer que no corresponden a ningún criterio de la fase se muestran en `VERIFICATION.md` como `(not in the plan)`. Son informativas y no cuentan.

## 4. Compatibilidad

- **Estados y `roadmap.json` antiguos** (criterios como cadenas): siguen cargando, y los IDs se asignan y persisten una vez.
- **Respuestas legacy de modelos o scripts antiguos:** siguen funcionando con el adaptador por texto. El caso real de `projecto_prueba` (un criterio reformulado) queda en 3 `PASS` + 1 `UNAVAILABLE` en lugar de un falso `PASS`; con IDs, 4 de 4.
- **Decisión legacy (`evaluator.evaluate`):** sigue usando los criterios que el Reviewer marca como `met: false` (`unmet_criteria`), ahora mostrados con su ID.
