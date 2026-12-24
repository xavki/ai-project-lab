# AI Project Lab — Auditoría de seguridad

- **Fecha:** 2026-12-20
- **Modo:** solo lectura. No se ha rotado, borrado ni modificado nada.
- **Credenciales:** se muestran redactadas (prefijo + longitud).
- **Etiquetas:** **[V]** = verificado; **[S]** = suposición.

## Resumen

| Severidad | Hallazgo |
|---|---|
| **MEDIA** | 3 claves de API vivas en `.env` (solo en local, nunca subidas a git) |
| **BAJA** (mitigada) | 2 JSON versionados y ya subidos a `origin` con un volcado del entorno del proceso, con datos personales y de cuenta. **Anonimizados en la versión final**, junto con otros 56 JSON de B1 con el entorno del host. El historial anterior no se ha reescrito |
| BAJA | `filelock 4.0.7` con CVE conocidas en el `.venv` (solo como dependencia transitiva de pip-audit) |
| BAJA | Email corporativo `x.martinez@…` como autor de los 101 commits |
| INFO | La ruta `C:\Users\Usuario` aparece en 118 archivos versionados (evidencias de benchmark) |
| NINGUNA | Credenciales en el historial de git, en archivos versionados, en `.env.example` o en directorios ignorados |

## 1. Credenciales en `.env` [V]

`.env` está en `.gitignore` y `git log --all -- .env` no devuelve nada: **nunca se ha versionado**.

| Variable | Proveedor | Valor (redactado) | Exclusiva del proyecto |
|---|---|---|---|
| `GEMINI_API_KEY` | Google AI Studio / Cloud | `AQ.A…` (53) | Sí: el valor no aparece en ningún otro proyecto |
| `GEMINI_FREE_API_KEY` | Google AI Studio | `AQ.A…` (53), distinta de la anterior | Sí |
| `GROQ_API_KEY` | Groq | `gsk_…` (56) | Sí |

- Estas claves están vacías: `ROUTER`, `LITELLM`, `OPENROUTER`, `CEREBRAS`, `MISTRAL` y `GITHUB_MODELS`.
- No hay claves de Anthropic ni de OpenAI.
- Claude y Gemini CLI usan la sesión OAuth personal del usuario (`*_CLI_USE_API_KEY=false`).

**Acción (pendiente de autorización):** revocar las 3 claves en sus consolas. Ver [INFRASTRUCTURE_CLEANUP](INFRASTRUCTURE_CLEANUP.md).

## 2. Historial de git y archivos versionados [V]

- Se buscaron los 3 valores exactos del `.env` en `git log -p --all`, en los mensajes de commit y en todo el árbol: **0 coincidencias**.
- Patrones buscados: `sk-ant`, `sk-proj`, `AKIA`, `gsk_`, `-----BEGIN`, `password=`, `token=` y `api_key=`.
  - Solo aparecen datos de prueba falsos en `tests/` y la clave de ejemplo de la documentación de AWS (`AKIAIOSFODNN7EXAMPLE`) en `docs/benchmarks/h7/fixtures`.
  - No aparece ningún `ghp_`, `gho_`, `github_pat_`, `xox*` ni `AIza`.
- `.env.example`: todos los valores de clave están vacíos.
- **Volcado de entorno versionado.** Está en el commit `7bb9fcb`, que ya está en `origin/master`.
  - Archivos:
    - `docs/benchmarks/b1/pilot/T5-control-r1-a1-20261005T131628Z-pilot.json`
    - `docs/benchmarks/b1/pilot/T5-treatment-r1-a1-20261005T131643Z-pilot.json`
  - Contienen: `CLAUDE_CODE_USER_EMAIL` (Gmail personal), `CLAUDE_CODE_ACCOUNT_UUID`, `CLAUDE_CODE_ORGANIZATION_UUID`, `CLAUDE_CODE_SESSION_ID`, `CLAUDE_CODE_OAUTH_SCOPES`, `COMPUTERNAME`, `USERDOMAIN` y `USERNAME`.
  - **No contienen** tokens OAuth ni claves de API.
  - Riesgo bajo mientras el repo siga privado.
  - **Resuelto en la versión final (2026-12-20), con autorización del usuario:**
    - Se anonimizó `effective_config` en los **58** JSON versionados de `docs/benchmarks/b1/`: los 4 de `pilot/` y los 54 de `runs/`. Además de los 2 señalados al principio, los otros 56 tenían el entorno del host con menos datos: `COMPUTERNAME`, `LOGONSERVER`, rutas y metadatos de sesión de Antigravity.
    - Se conservaron las 57 claves de configuración del proyecto (las definidas en `.env.example`). Los valores de las 99 variables del entorno del sistema se sustituyeron por `<redacted:host-env>`: 3.782 valores en total. Se mantuvieron las claves, la estructura y todos los campos de resultados. El ledger no guarda hashes de estos archivos, así que la trazabilidad de los veredictos no cambia.
    - Comprobación posterior sobre los archivos versionados: 0 coincidencias del email, de los UUID de cuenta, organización y sesión, de `XAVI` y de `conversationId`.
    - **No** se reescribió el historial, tal como pidió el usuario. Los commits anteriores siguen conteniendo los datos originales, tanto en el repo privado como en el bundle de backup. Riesgo bajo mientras el repo sea privado. Para eliminarlos del todo habría que usar `git filter-repo` y hacer force-push; no se hará sin una nueva autorización.
  - Las rutas `C:\Users\Usuario\…` siguen en los valores de configuración del proyecto. `Usuario` es un nombre de cuenta genérico, no un dato personal identificativo.

## 3. Datos locales no versionados [V]

Se revisaron `logs/` (118 KB), `state/` (180 KB), `workspace/` (2,6 MB), `.claude/` (solo `launch.json`), `bash.exe.stackdump`, `.coverage` y `docs/audit/UNCOMMITTED_WORK.diff`:

- ningún patrón de token;
- ninguna clave del `.env`;
- ningún volcado de entorno;
- 8 archivos con rutas de usuario o con email (informativo).

Los repos de `workspace/*/.git` no tienen remotos. `mcp_servers.json` no existe; solo está la plantilla `.example`.

## 4. Dependencias [V, pip-audit 2.10.1 local]

- Runtime: ninguna dependencia.
- En el `.venv` de desarrollo:
  - `filelock 4.0.7`: 41 CVE, corregidas en 4.3.0;
  - `certifi 2026.7.22`: 2 avisos.
- Impacto práctico nulo en un proyecto archivado **[S]**. El `.venv` no se incluye en el backup y se puede borrar.

## 5. Integraciones y permisos

| Elemento | Estado | Acción |
|---|---|---|
| 2 claves de Google (`AQ.A…`) | Vivas, exclusivas [V] | Revocar |
| Clave de Groq (`gsk_…`) | Viva, exclusiva [V] | Revocar |
| Repo GitHub `xavki/ai-project-lab` | Privado. Sin webhooks, sin deploy keys, sin secrets de Actions, sin workflows. Único colaborador: `xavki` [V] | Archivar (reversible) o borrar, según decida el usuario |
| GitHub Apps instaladas en el repo | No comprobado: la API devolvió 404 | Revisar en Settings → Integrations |
| Token de `gh` CLI | Global del usuario, no del proyecto [V] | No tocar |
| OAuth de Claude y Gemini CLI | Personal y compartido con otros proyectos [S] | No tocar |
| Servidores MCP | Ninguno configurado [V] | Nada |

## 6. Postura de seguridad del código [V, según `SECURITY.md` y `H8_HARDENING.md`]

**Defensas:**

- Guarda de workspace: bloquea rutas absolutas, UNC, `..`, symlinks y `.git/`.
- `secret_guard`: bloquea `.env*`, claves privadas, `.npmrc` y `.netrc`.
- Redacción de secretos en la frontera hacia los proveedores, en logs, en estado y en los argumentos MCP.
- Política de comandos ALLOW/DENY/ASK sin shell.
- Una fase solo se cierra con review PASS y security PASS; un resultado UNAVAILABLE no cuenta como PASS.
- MCP de solo lectura por defecto.
- Docker endurecido (`--cap-drop ALL`, red `none`, raíz de solo lectura, usuario no root).

**Límites reconocidos por el propio proyecto:**

- Con el sandbox `process` no hay aislamiento real.
- El código generado puede abrir conexiones de red.
- La redacción por patrones no detecta secretos con nombre neutro.

Estos límites dejan de importar si el proyecto no se vuelve a ejecutar.

## Conclusión

No hay credenciales filtradas en git. El riesgo pendiente es **externo**: 3 claves vivas que hay que revocar. El volcado de entorno de los JSON de `pilot` es un asunto de privacidad de prioridad baja; solo hay que actuar si el repo se va a conservar o publicar.
