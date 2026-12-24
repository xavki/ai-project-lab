# AI Project Lab — Informe de cierre

- **Fecha:** 2026-12-20
- **Veredicto:** **CONDITIONAL CLOSE**. Todo el cierre técnico está hecho; quedan pendientes acciones externas que solo puede hacer el usuario (§6).
- **Etiquetas:** **[V]** = verificado; **[S]** = suposición.

## 1. Motivos del cierre

1. **La premisa de valor no se validó [V]:**
   - B1 NO-GO;
   - B2 NO-GO (0 % de reducción de llamadas de pago);
   - B3 UNCLEAR (N=6; Gemini Free con HTTP 429 en 4 de 6 tareas).

   La recomendación final de B3 es usar Claude directamente («Claude Direct / Premium Simple»).
2. **Las capacidades locales no aportaron:** las de Ollama (H7) no cumplieron los criterios **[V]**.
3. **El último trabajo convertía el orquestador en un envoltorio de un solo proveedor [V]:** todos los roles en Claude CLI, sin fallbacks y sin Reviewer. Para eso, usar Claude Code directamente es más simple.
4. **Utilidad práctica insuficiente** para justificar su mantenimiento (decisión del usuario).

## 2. Funcionalidades y limitaciones

| Funcionalidad | Estado | Limitación |
|---|---|---|
| Bucle Planner → Developer → tests → git → Reviewer → Security | Completa, con tests | Monolito en `loop.py` (1171 LOC). Riesgos R8 (estado entre Developer y tests) y R14 (logs sin rotación) sin resolver |
| Planificación por fases (GSD), Graphify/repo map, RTK, skills/ECC | Completa | Depende de herramientas externas opcionales |
| Proveedores (Claude CLI, Gemini CLI, OpenAI-compatible, Ollama) y ProviderChain | Completa | Las capas gratuitas fallan por cuota (B3) |
| Seguridad (escáner, agente con evidencia, redacción, política de comandos) | Completa | La redacción es por patrones. En el sandbox `process` no hay aislamiento |
| UI web y servidor MCP (solo lectura) | Completa | R9: los trabajos mueren con el proceso |
| Varios proyectos, métricas | Completa | — |
| Sandbox Docker endurecido | Completo (9/9 tests reales) | Opcional; por defecto se usa `process` |
| EvaluationEngine, patches/rollback, tool calling, cliente MCP, contexto `hybrid` | Implementados pero **desactivados** | Sin validar para activarlos |
| Capacidades Ollama | Implementadas pero **desactivadas** | H7 no cumplió criterios |
| Perfil `premium` + `NoReviewAgent` + `resolve_claude` | **Incompleto** | Solo está en la rama local `wip/premium-profile`. Rompe 10 tests; no tiene tests propios ni documentación |

## 3. Validación técnica final [V]

| Comprobación | Resultado |
|---|---|
| **pytest final sobre `master`** (árbol del commit de archivo, sin el perfil `premium`) | **753 passed, 11 skipped** en 481,33 s. **Sin regresiones** respecto a HEAD `b7932b5` (753/11) |
| pytest sobre el perfil `premium` (antes del cierre, hoy en `wip/premium-profile`) | 10 failed, 743 passed, 11 skipped. Causa: el cambio de perfil por defecto y las 2 versiones instaladas de Claude CLI |
| Omitidos (11) | 9 de Docker real y 1 de `b3_harness` (daemon parado durante la ejecución); 1 de symlinks (Windows) |
| Gasto | Ninguno. Los tests usan un `.env` temporal y los proveedores simulados con mocks |
| ruff / mypy en `master` | **69 / 60**, igual que la línea base |
| `compileall`, `--help` | rc=0 |
| `git fsck --full` | Sin errores |

**Fallos registrados (solo en `wip/premium-profile`):**

- `test_capabilities::test_configured_fallback_is_used_when_ollama_fails`
- `test_loop`: 4 tests
- `test_phase2::test_missing_planner_falls_back_to_single_phase`
- `test_phase4::test_mcp_start_run_reports_progress_and_errors`
- `test_provider_boundary::test_end_to_end_every_provider_boundary`
- `test_provider_timeouts::test_chain_failure_keeps_the_original_exceptions`
- `test_providers::test_role_config_and_fallbacks`

No se han corregido, por decisión de alcance.

## 4. Acciones de cierre ejecutadas (2026-12-20, autorizadas por el usuario)

| # | Acción | Resultado |
|---|---|---|
| 1 | Conservar el perfil `premium` | Rama **local** `wip/premium-profile`, commit `df9f815`. No se sube a GitHub |
| 2 | Dejar `master` limpio | `master` no tiene cambios en `ai_lab/`. El diff también queda en `docs/audit/UNCOMMITTED_WORK.diff` |
| 3 | Anonimizar los datos personales de los JSON de benchmark | Se tocaron los 58 JSON de B1 (4 de `pilot/` y 54 de `runs/`) y se redactaron 3.782 valores del entorno del host. **No se reescribió el historial.** Detalle en [SECURITY_AUDIT](SECURITY_AUDIT.md) §2 |
| 4 | README e informes | Aviso de discontinuación en el README y los 5 informes de `docs/audit/` actualizados |
| 5 | Revisar docs y diffs | 0 credenciales y 0 identificadores personales en los archivos versionados, en `docs/audit/` y en el diff WIP |
| 6 | Pruebas finales sobre `master` | 753 passed, 11 skipped (§3) |
| 7 | Commit final y tag | Commit «docs: discontinue AI Project Lab…» en `master` y tag anotado `archive/2026-12-20` |
| 8 | Backup actualizado | Ver §5 |
| 9 | Push | Solo `master` y el tag `archive/2026-12-20` a `origin` (repo privado), tras revisar el diff saliente. La rama WIP no se sube |
| 10 | Eliminar `.venv` y cachés | `.venv`, `.mypy_cache`, `.ruff_cache`, `.pytest_cache`, `.coverage`, `__pycache__/`, `*.egg-info` y `bash.exe.stackdump`. Medido antes de borrar: **130.477.354 bytes (~124 MiB)** |
| 11 | Eliminar la rama redundante | `product/phase0-1-premium-docker` (0 commits exclusivos respecto a `master`) |
| 12 | Imagen Docker | `ai-lab-sandbox` **no existe**, ni su base. No había nada que borrar. Docker Desktop se arrancó solo para comprobarlo y se volvió a parar |
| 13–17 | Restricciones | No se tocó Docker Desktop (configuración), Ollama, los CLI ni otros proyectos. **`.env` se conserva** hasta que el usuario confirme que ha revocado las claves. No se ha migrado nada ni se ha borrado el repo de GitHub |

**Se conservan en local:** `.env`, `workspace/`, `state/`, `logs/` (datos de ejecución, no regenerables) y `.git`.

## 5. Copia de seguridad (sin credenciales)

**Ubicación:** `C:\Users\Usuario\Desktop\projectos\ai-project-lab-archive-20261220\`

| Archivo | Contenido |
|---|---|
| `ai-project-lab-history.bundle` | `git bundle --all`: `master` con el commit final, el tag `archive/2026-12-20`, los tags anteriores y `wip/premium-profile` |
| `ai-project-lab-worktree.tar.gz` | Archivos versionados del estado final de `master`; no incluye ningún archivo ignorado |
| `SHA256SUMS.txt` | Hashes SHA-256 de los dos archivos anteriores |

**Verificación:**

- `git bundle verify`.
- Restauración de prueba con `git clone` en un directorio temporal y comprobación de ramas y tag.
- `sha256sum -c`.
- Búsqueda de los 3 valores de clave del `.env` en el tar: 0 coincidencias.

Los hashes son los de `SHA256SUMS.txt`. Este informe va dentro del propio bundle, así que no puede contener su hash.

**Exclusiones:** `.env`, `.venv/`, `logs/`, `state/`, `workspace/` y las cachés.

**Nota:** el bundle conserva el historial anterior al cierre, incluidos los JSON de B1 sin anonimizar (email y UUID de cuenta, sin tokens). No contiene ninguna credencial.

**Restauración:**

```bash
git clone ai-project-lab-history.bundle ai-project-lab
cd ai-project-lab
git branch -a
git tag
```

## 6. Pendiente: acciones manuales del usuario

Estado **CONDITIONAL CLOSE** hasta completar:

1. **Comprobar la facturación** del proyecto de Google Cloud asociado a `GEMINI_API_KEY`.
2. **Revocar** `GEMINI_API_KEY` y `GEMINI_FREE_API_KEY` (aistudio.google.com/apikey) y `GROQ_API_KEY` (console.groq.com/keys).
3. **Archivar el repo** `xavki/ai-project-lab` en GitHub (Settings → Archive this repository) **después** del push.
4. Revisar las GitHub Apps del repo (Settings → Integrations; no se pudo comprobar).
5. Confirmar la revocación para que se pueda borrar el `.env` local.

Opcional, solo con una nueva autorización: purgar del historial los JSON de B1 sin anonimizar (`git filter-repo` + force-push).

Con los pasos 1–3 hechos, el estado pasa a **READY TO CLOSE / CLOSED**.

## 7. Lecciones aprendidas

1. **Pre-registrar la decisión antes de medir** dio un cierre limpio y sin sesgo. Fijar protocolo, regla GO/NO-GO, ledger y revisión independiente es la práctica más reutilizable del proyecto.
2. **Validar la premisa antes de construir.** Se hicieron cuatro fases y unas 10.000 LOC antes del primer benchmark de valor (B1).
3. **Las capas gratuitas no son infraestructura.** Las cuotas (HTTP 429) dejaron la fiabilidad en el 66,7 % en B3.
4. **Las funciones desactivadas por defecto se acumulan.** Seis quedaron construidas sin llegar a activarse.
5. **La seguridad bien aislada se puede reutilizar.** `secret_guard`, `command_policy`, `workspace` y `sandbox` sobreviven al proyecto.
6. **Los volcados completos de `os.environ` en evidencias filtran datos personales.** Un harness debe guardar solo una lista blanca de configuración.
7. **Tener varias instalaciones del mismo CLI rompe la reproducibilidad.**

## 8. Veredicto

**CONDITIONAL CLOSE.**

**Cierre técnico completado [V]:**

- código e historial conservados;
- WIP en una rama local;
- `master` en verde;
- datos personales anonimizados en la versión final;
- backup verificado y restaurable;
- espacio liberado;
- ningún proceso ni coste activo verificado.

**Pendiente (externo):** comprobar la facturación de Google, revocar las 3 claves y archivar el repo en GitHub.
