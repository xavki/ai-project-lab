# Validaciones del Bloque V (2026-09-30)

Regla aplicada: lo que no se pudo probar de verdad en esta máquina figura como **NO VALIDADO**, con el motivo. No se editó `.env`: la configuración de prueba se pasó siempre como variables de proceso.

**Copia de seguridad previa:** `<home>\ai-lab-backups\2026-09-30_171018`. Contiene:
- `.project` de `projecto_prueba` y de `project`;
- `state/runtime.json`;
- `state/projects/projecto_prueba`.

Al terminar el bloque se comprobó que esos directorios siguen **idénticos** a la copia: ninguna validación escribió en ellos.

## Resumen

| Área | Estado | Cómo |
|---|---|---|
| Docker sandbox (V1) | **NO VALIDADO** | Docker y WSL no están instalados; los 5 tests `docker` se saltan (`docs/DOCKER_VALIDATION.md`) |
| Patch Editing, casos deterministas (V2) | validado (simulado) | `tests/test_patches.py` + `tests/test_patch_validation.py` |
| Patch Editing con un modelo real (V2) | **validado, 1 ejecución** | proyecto nuevo `patchval`, Gemini Flash Lite (Developer) + Claude CLI (Reviewer) |
| MCP Client (V3) | validado **solo con un servidor simulado** | `tests/test_mcp_client.py`; **con un servidor real de terceros: NO VALIDADO** (no hay ninguno configurado) |
| Dependency Audit, pip-audit (V4) | **validado de verdad**, con red | proyecto nuevo `depaudit` con `requests==2.19.1`; se encontró y se corrigió un falso PASS |
| EvaluationEngine (V5) | informe (el motor sigue en sombra) | `docs/EVALUATION_DISCREPANCIES.md` |
| Regresión (V6) | ver abajo | suite + comprobaciones manuales |

## V2. Patch Editing

**Casos deterministas** (respuestas simuladas):

| Caso | Test |
|---|---|
| CREATE + MODIFY + DELETE en una iteración | `test_create_modify_delete_in_one_iteration_one_checkpoint` |
| patch válido y edición CRLF | `test_parse_and_apply`, `test_crlf_files_and_path_guard` |
| ambiguo, no encontrado, SEARCH vacío | `test_bad_search_blocks_are_rejected_without_changes` |
| archivo modificado externamente / hash incompatible / sin hash | `test_externally_modified_file_is_rejected` |
| reintento (una ronda de reparación) | `test_failed_patch_gets_one_repair_then_visible_error` |
| respaldo a escritura completa (FILE en la iteración siguiente) y fallo visible | idem |
| Git protegiendo el trabajo pendiente (commit o refuse) y `restore_to` | `test_pending_work_is_protected_or_refused`, `test_restore_to_checkpoint_keeps_history` |
| un solo checkpoint por iteración | `test_several_patches_one_checkpoint_per_iteration` |
| snapshot **antes de la primera mutación** | `test_pre_checkpoint_is_taken_before_the_first_mutation_and_protects_user_work` |
| **sin snapshot si la iteración no modifica nada** | `test_no_checkpoint_when_the_iteration_modifies_nothing` |
| edición externa mientras el modelo trabaja: no se pierde ni se pisa | `test_external_modification_is_never_overwritten_silently` |

**Problema encontrado y corregido:** el snapshot se creaba aunque la respuesta del Developer no modificara nada, lo que añadía un commit extra con el árbol sucio. Solo afecta con `PATCH_EDITING_ENABLED=true`, que está desactivado por defecto.

**Ejecución real** (`workspace/patchval`, variables de proceso `PATCH_EDITING_ENABLED=true` y `SECURITY_REVIEW=off`, `--no-plan`):
- **ProviderChain:** `gemini-3.8-flash` y `gemini-3.5-flash` respondieron **HTTP 503** (alta demanda); el Developer pasó solo a `gemini-flash-lite-latest`.
- **Patches:** el modelo envió **2 PATCH** (`inventory.py` de 2.705 caracteres y `test_inventory.py`) y **no reescribió el archivo**. Los dos se aplicaron a la primera (`1 edit(s) applied`), con un diff mínimo y correcto (`remove_item` lanza `ValueError`).
- **Resultado:** tests en verde a través de RTK, Reviewer (Claude CLI) aprobado y fase completada en 1 iteración.
- **Detalle pendiente:** el snapshot previo "protegió" `.graphifyignore`, que crea la propia integración de Graphify y no es trabajo del usuario, lo que añadió un commit extra. No se ha corregido. Podría excluirse igual que `.project/`.
- Solo es **1 ejecución**: prueba que el flujo funciona con un modelo pequeño real, no que sea fiable a gran escala.

## V3. MCP Client (servidor simulado `tests/fake_mcp_server.py`)

Probado:
- conexión y handshake;
- descubrimiento y allowlist (solo las herramientas permitidas: `2/9 tool(s) allowed`);
- herramienta inexistente, tanto local (`UNKNOWN_TOOL`) como en el servidor (error JSON-RPC → `MCP_ERROR`), y el cliente sigue funcionando después;
- herramienta que devuelve un error (`isError` → `MCP_ERROR`);
- timeout (`UNAVAILABLE`);
- servidor que no arranca (se omite y los demás funcionan);
- herramienta privilegiada denegada sin autorización;
- salida tratada como dato no fiable: la salida hostil no puede cerrar el sobre `tool_result` ni provoca la ejecución de nada;
- redacción de secretos;
- truncado de salidas enormes (500.000 caracteres);
- **servidor que muere a mitad de sesión:** la llamada falla rápido con `UNAVAILABLE`, sin colgarse. **No hay reconexión dentro de la sesión**: la recuperación ocurre en la siguiente ejecución, que vuelve a conectar (test incluido).

**NO VALIDADO:** ningún servidor MCP real de terceros. Tampoco se probó el cliente dentro de una ejecución real del Developer en modo hybrid.

Aparte, se probó el **servidor MCP** de AI Project Lab por stdio real (`ai-lab mcp`): `initialize`, `tools/list` (12 herramientas), `get_status` y `list_projects`.

## V4. Dependency Audit

- `pip-audit` 2.10.1 está instalado en el `.venv` y añadido a los extras `[dev]`. `find_tool` lo resuelve desde el `.venv`.
- El proyecto de prueba es `workspace/depaudit` (`requirements.txt`: `requests==2.19.1`).

| Caso | Resultado real |
|---|---|
| sin dependencias | `SKIPPED` → el motor da `UNAVAILABLE` (nunca PASS) |
| sin red (`DEP_AUDIT_NETWORK` no definido) | `UNAVAILABLE` ("needs network access…") → motor `UNAVAILABLE` |
| herramienta ausente (intérprete sin pip-audit y nada en el PATH) | `SKIPPED` ("pip-audit is not installed") → motor `UNAVAILABLE` |
| con red (`DEP_AUDIT_NETWORK=true` como variable de proceso) | **antes de la corrección: `PASS` con 0 vulnerabilidades (FALSO).** Después: `FAIL`, 37 vulnerabilidades (PYSEC-2018-28/CVE-2018-18074, PYSEC-2023-74/CVE-2023-32681…) |
| comparación con la línea base | las 37 pasan a preexistentes → la auditoría no bloquea (comportamiento diseñado) |
| integración con el EvaluationEngine | `dependencies=FAIL` → check `security` en `FAIL` |

**Problema encontrado y corregido (grave):**
- **Qué pasaba:** el terminal recortaba toda salida a 20.000 caracteres, cortando por el medio. El JSON de pip-audit (unos 20.031) quedaba cortado, y `_json_payload` aceptaba el primer fragmento JSON que conseguía leer, que no tenía `dependencies`. El resultado era "0 vulnerabilidades" y **PASS**.
- **Corrección:**
  - la salida `raw` (legible por máquina) ya no se recorta por el medio (límite de seguridad de 5 MB);
  - los parsers exigen la clave principal del informe; si no está, la auditoría queda `UNAVAILABLE`.
- Hay tests de regresión que fallan sin la corrección.

Un `SKIPPED` o `UNAVAILABLE` nunca se ha convertido en `PASS` en ninguno de los casos.

## V6. Regresión

- **Suite:** `scripts/check.py` da PASS con el entorno activado y sin activarlo: **330 passed, 6 skipped** (los 6 omitidos: los 5 tests de Docker, que no está instalado, y 1 de enlaces simbólicos, que Windows no permite crear sin permisos); ruff 67 (base 69); mypy 60 (base 60). Al empezar el Bloque H eran 239 passed; no hay ninguna regresión.
- **Comprobado de verdad en esta máquina:**
  - **CLI:** `projects list`, `status` (incluido el estado `interrupted` de `projecto_prueba`) y `run` con varios proyectos (`-p patchval`);
  - **multiproyecto:** 4 proyectos listados, cada uno con su estado;
  - **ProviderChain:** fallback real ante un 503;
  - **Graphify:** en el paso de research de la ejecución real;
  - **RTK:** `pytest` y `ruff` envueltos por RTK, con los tests en verde usando el intérprete del `.venv`;
  - **servidor MCP:** por stdio;
  - **interfaz web:** navegador, chips de configuración y sin errores en consola (Bloque H).
- **Solo por la suite** (no se ejecutaron a mano para no tocar `projecto_prueba`): `resume`, `stop`, `rollback`.
- **Sandbox:** el modo `process` se ha usado de verdad en todas las ejecuciones; **Docker: NO VALIDADO**.
- **Seguridad:**
  - 0 secretos en los commits del bloque (escaneo con `Redactor`);
  - ni `.env`, ni `projects.json`, ni `mcp_servers.json` están en git;
  - escáner estático sobre `ai_lab/`: 1 hallazgo "high" que es el propio escáner detectándose en sus reglas (falso positivo), y avisos `innerHTML` anteriores en la UI, que pasan por `esc()`.

## Limpieza posterior (Etapa E0, 2026-09-30)

Los proyectos temporales `patchval` y `depaudit` se crearon solo para estas validaciones y se han **eliminado**. Esto borró:
- `workspace/patchval` y `workspace/depaudit`, cada uno con su propio repositorio git interno;
- `state/projects/patchval`;
- `logs/projects/patchval` y `logs/projects/depaudit`.

No existía ningún registro en `projects.json`. Todas esas rutas están ignoradas por Git, así que la historia del repositorio no cambia.

- **Evidencia:** queda en este documento, en `docs/EVALUATION_DISCREPANCIES.md` y en los commits del Bloque V.
- **Copia completa** (103 archivos, verificada idéntica antes de borrar): `<home>\ai-lab-backups\2026-09-30_194850_e0_test_projects`.
- **Ninguna dependencia:** ningún test ni fixture depende de estos proyectos. `project` y `projecto_prueba` no se han tocado.
