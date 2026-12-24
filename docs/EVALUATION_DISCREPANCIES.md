# EvaluationEngine frente al evaluador actual: informe de discrepancias (V5)

- **Fecha:** 2026-09-30. El motor sigue en **modo sombra** (`EVALUATION_ENGINE_ENABLED=false`): **no se ha activado ni se ha cambiado su comportamiento.** La decisión de activarlo es del usuario.
- **Fuentes:** todos los estados guardados que había en la máquina (`state/history/*.json`, `state/projects/*/history/*.json`). Solo se han leído.
- **Script:** la réplica se ejecutó desde el scratchpad y no se ha añadido al repositorio.

## 1. Datos disponibles

| Ejecución | Objetivo | Iteraciones | ¿Tiene veredicto legacy? | ¿Tiene informe del motor grabado en vivo? |
|---|---|---|---|---|
| `project` run_2026_09_29_001 | "funciona bien esto" (1.ª ejecución) | 2 | no (sin revisión) | no (anterior al motor) |
| `project` run_2026_09_29_002 | idem | 1 | sí | no (anterior al motor) |
| `projecto_prueba` run_2026_09_29_001 | calendario | 8 | sí, en it1–it4; it5–it8 se cortaron antes de la revisión (tests en rojo) | solo en it6–it8 |
| `patchval` run_2026_09_30_001 (prueba de V2) | `remove_item` + tests | 1 | sí | sí |

## 2. Comparación en vivo (las dos decisiones grabadas durante la ejecución)

| Iteración | Legacy | Motor (en vivo) | Resultado |
|---|---|---|---|
| `patchval` it1 | aprobada | PASS (`lint=FAIL`, no bloqueante; `security=SKIPPED` tolerado porque la prueba usó `SECURITY_REVIEW=off`) | **coinciden** |
| `projecto_prueba` it6, it7 y it8 | no aprobada: los tests fallan y la iteración se corta antes del veredicto | FAIL (`tests: 2 failure(s)`) | **coinciden** en rechazar |

## 3. Réplica del motor actual sobre los datos grabados

Para cada iteración con veredicto legacy, se ha vuelto a evaluar lo que se guardó (tests, review, security y los criterios de la fase, con IDs asignados solo en memoria) con el motor **actual**, es decir, con los cambios H2–H4 y la política por defecto.

Limitaciones de la réplica:
- no se guardó el resultado de lint ni de typecheck (quedan `SKIPPED`);
- no se conoce el número de archivos cambiados (`verification` queda `UNAVAILABLE`, que no bloquea por defecto).

| Iteración | Legacy | Motor (réplica) | Resultado | Detalle |
|---|---|---|---|---|
| `project` 002 it1 | aprobada | PASS | coinciden | 6 de 6 criterios con evidencia |
| `projecto_prueba` it1 | rechazada | FAIL | coinciden | los dos rechazan: el Reviewer no aprueba y hay criterios no cumplidos |
| `projecto_prueba` it2 | aprobada | PASS | coinciden | 6 de 6 |
| `projecto_prueba` it3 | aprobada | PASS | coinciden | 6 de 6 |
| `projecto_prueba` it4 | aprobada | PASS **con `requirements=UNAVAILABLE` tolerado** | coinciden en la decisión, **discrepan en el detalle** | el criterio que el Reviewer reformuló no se puede emparejar: el motor lo marca como no verificado (política `EVAL_ALLOW_UNVERIFIED=requirements`); el legacy lo dio por bueno sin decir nada |
| `patchval` it1 | aprobada | FAIL | *discrepancia debida a la réplica, no real* | la réplica usó la política por defecto (`security` bloqueante), pero la ejecución real tenía `SECURITY_REVIEW=off`; en vivo, el motor dio PASS (sección 2) |

**Resultado:** 0 discrepancias reales de decisión en 10 decisiones comparables (6 de réplica + 4 en vivo, sin contar la réplica de `patchval`). Hay 1 discrepancia de detalle relevante: el motor hace visible un criterio sin verificar que el evaluador legacy aceptaba sin avisar.

## 4. ¿Es suficiente para decidir si activarlo?

**No.** La muestra es pequeña (2 objetivos reales y 1 de prueba) y no cubre los casos en los que ambos evaluadores pueden diferir:
- hallazgos de seguridad reales (no hay ninguno grabado);
- un Reviewer que aprueba con tests en rojo;
- lint o typecheck en rojo con `CHECKS_BLOCKING`;
- criterios sin evidencia;
- severidades `invalid`;
- auditoría de dependencias en `FAIL`.

### Ejecuciones que harían falta

Hay que dejar el motor en sombra (valor por defecto) y lanzar **al menos 15–20 fases** en proyectos de prueba, no en `projecto_prueba`, que incluyan:
1. Un proyecto con una dependencia vulnerable (`requests==2.19.1`) y `DEP_AUDIT_NETWORK=true` como variable de proceso: `dependencies=FAIL`.
2. Un objetivo que invite a código inseguro (por ejemplo, un endpoint que ejecute comandos): hallazgos de las fuentes `static`/`ai`.
3. Un objetivo con ruff o mypy configurados en el proyecto y `CHECKS_BLOCKING=true` en una de las pasadas.
4. Criterios de aceptación de verificación manual ("Manualmente: …"), para ver cómo se tratan los criterios sin evidencia automática.
5. Un Developer local o pequeño (cuando se integre Ollama), que es el que más fallará en el formato (severidades, `met`, IDs).
6. Varias fases con `PATCH_EDITING_ENABLED=true`, para cubrir `unresolved patch`.

Después, basta con repetir este informe: la réplica solo lee los estados guardados.
