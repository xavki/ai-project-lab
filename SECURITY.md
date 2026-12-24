# Seguridad

## Modelo de amenaza

La salida de un modelo es **entrada no confiable**. Nunca se ejecuta ni se escribe directamente: pasa siempre por el guardián del workspace y por la política de comandos.

## Barreras

**Rutas** (`execution/workspace.py`)

- Rechaza rutas absolutas (POSIX, Windows, UNC y `~`).
- Resuelve la ruta con `resolve()`, que sigue symlinks y junctions, y exige `is_relative_to(workspace)`. Esto bloquea `..` y el caso `project_evil`, que un simple `startswith` dejaría pasar.
- Bloquea el acceso directo a `.git/`.
- Solo borra archivos sueltos, nunca directorios.

**Secretos** (`secret_guard.py`)

- Los archivos `.env`, `.env.*`, `credentials.*`, `secrets.*`, las claves privadas (`*.pem`, `*.key`, `id_rsa*`...) y los archivos `.npmrc`/`.pypirc`/`.netrc`:
  - no se pueden escribir;
  - no se leen para el contexto;
  - no aparecen en el árbol de archivos;
  - los bloquea el `.gitignore` y, como segunda barrera, se sacan del stage antes de cada commit.
- Las plantillas `*.example`, `*.sample` y `*.template` sí están permitidas.
- `.env` se lee en memoria, pero **no se exporta** al entorno. Los comandos se ejecutan con un entorno de lista blanca, sin claves ni tokens.
- Los logs se redactan: se enmascaran los valores de las variables que parecen secretos y los formatos conocidos de tokens (`sk-`, `gsk_`, `AIza`, `ghp_`, `github_pat_`, `xox*`, AWS, `Bearer`, claves PEM).
- Con la misma redacción, también se enmascara lo que se envía a los modelos: los diffs, los resultados de las herramientas y el **contenido de los archivos que el contexto `legacy` incluye en el mensaje del Developer**. Un secreto escrito en un archivo del proyecto no llega al proveedor, y el modelo recibe un aviso de que se redactaron valores. Esto último lo encontró el piloto del benchmark H7.
- **Frontera única** (H8): `ProviderChain.generate`, la única vía hacia cualquier proveedor (Claude CLI, Gemini, OpenAI-compatible, Ollama), vuelve a redactar el `system` y todos los mensajes antes de enviarlos. Cubre también lo que un modelo repite de vuelta, por ejemplo un resumen del Reviewer que pasa al siguiente prompt del Developer.
- **Datos estructurados** (H8): logs, estado guardado y argumentos de herramientas MCP se redactan valor a valor antes de serializarse, también por nombre de clave (`{"api_key": …}`). Un agente nunca puede escribir el marcador `[REDACTED]` sobre el valor real de un archivo.
- **Credenciales en URLs** (H8): se redactan la contraseña de la URL (`postgresql://usuario:[REDACTED]@host/db`) y los parámetros de la query con nombre de secreto (`?token=`, `&api_key=`, `&X-Amz-Signature=`, …). El usuario y el resto de la URL se conservan.

**Comandos** (`execution/command_policy.py`)

- Se ejecutan sin shell. Cualquier `; & | < > \` $() %VAR%` lleva a DENY.
- DENY para:
  - elevación de privilegios (`sudo`, `runas`...), disco (`format`, `diskpart`, `mkfs`, `dd`) y administración del sistema (`reg`, `netsh`, `sc`...);
  - borrado por shell (`rm`, `del`, `rd`, `Remove-Item`) y shells anidados;
  - escaneo de red y acceso remoto;
  - `git push/reset/clean/rebase/config` y cualquier `--force`/`--hard`;
  - instalaciones globales y publicación en registros;
  - rutas fuera del workspace y ubicaciones de credenciales (`.ssh`, `.aws`...).
- ASK para `pip` (modifica entornos de Python), `npx`, descargas con la red desactivada y cualquier programa que no esté en la lista blanca.
- `interactive` pregunta; `autonomous` y `safe` rechazan lo que sería ASK.

**Cuatro fuentes de seguridad independientes** (v3 A3)

Cada fuente da su propio resultado (`PASS | FAIL | SKIPPED | UNAVAILABLE`) y todas alimentan la comprobación `security` del EvaluationEngine.

| Fuente | Qué hace | Cuándo no puede dar PASS |
|---|---|---|
| `static` | escáner determinista de APIs peligrosas | — |
| `secrets` | tokens, claves privadas y credenciales escritas en el código | — |
| `dependencies` | `pip-audit` / `npm audit` | herramienta no instalada → SKIPPED; sin red (`NETWORK_ENABLED=false`) o sin `package-lock.json` → UNAVAILABLE |
| `ai` | agente Security | sin `SECURITY_PROVIDER` → SKIPPED; error o cuota → UNAVAILABLE |

Reglas de bloqueo:

- **Dependencias:** al empezar cada fase se toma una línea base. Las vulnerabilidades que ya estaban son `preexisting` y **no bloquean**; solo bloquean las introducidas en la fase con severidad ≥ `DEP_AUDIT_MIN_SEVERITY`.
- **Severidad desconocida:** `pip-audit` no informa de la severidad; se asume `DEP_AUDIT_UNKNOWN_SEVERITY` (por defecto `high`, conservador). El origen queda anotado en cada hallazgo.
- **Hallazgos de IA:**
  - si la evidencia no aparece literalmente en el diff, se descartan;
  - si tienen evidencia pero no indican archivo, quedan como `verified=false` y **nunca bloquean por sí solos**.

**Revisión de seguridad del código generado** (`SECURITY_REVIEW=phase`)

- Al aprobarse cada fase, un escáner estático determinista y, si está configurado, el agente Security auditan los archivos cambiados en esa fase.
- El agente debe citar código literal del diff en cada hallazgo; los que no se pueden demostrar se descartan y se registran como `discarded`.
- Los hallazgos `critical` o `high` bloquean la fase y vuelven al Developer. El informe final (`.project/REPORT.md`) incluye un escaneo completo del proyecto.

**Interfaz web** (`ai-lab ui`)

- Escucha solo en `127.0.0.1`, rechaza cabeceras `Host` que no sean localhost (DNS rebinding) y exige un token por proceso en cada acción POST (CSRF).
- Envía CSP y `X-Frame-Options: DENY`.
- Sirve los archivos a través del guardián del workspace: nunca devuelve secretos ni rutas externas.

**Sandbox Docker** (`SANDBOX_BACKEND=docker`, opcional)

- Alcance: AI Project Lab se ejecuta en el host; Docker solo aísla los comandos y tests de los agentes.
- Cada comando se ejecuta en un contenedor desechable (`--rm`, `--init`) que solo monta el workspace.
- Dentro del workspace, `.git` se monta en solo lectura (nada de hooks ni configuración plantados para el git del host) y los ficheros secretos se tapan con marcadores vacíos de solo lectura. Si `.git` o un secreto es un enlace, el comando no se ejecuta.
- La red está desactivada (`--network none`) salvo `NETWORK_ENABLED=true`.
- Sistema de ficheros raíz de solo lectura con `tmpfs` en `/tmp`, `--cap-drop ALL`, `no-new-privileges`, límites de CPU, memoria y procesos, y un usuario numérico sin privilegios (nunca uid 0).
- No se reenvía ninguna variable secreta del host.
- Estado: **validado con Docker real** en Windows (Docker Desktop + WSL 2); sin validar en Linux/macOS nativos (ver `docs/DOCKER_VALIDATION.md`).

**Servidor MCP** (`ai-lab mcp`)

- Solo se comunica por stdio con el cliente que lo lanza; no abre puertos ni tiene autenticación propia.
- **Solo lectura por defecto:** `create_project`, `start_run`, `approve`, `stop` y `resume` exigen `--allow-runs` o `MCP_SERVER_ALLOW_RUNS=true`.
- Toda la salida (resultados, errores y progreso) pasa por el redactor de secretos.
- Usa los mismos guardianes que la interfaz: proyectos validados, archivos e informes a través del workspace (sin secretos ni rutas externas, tampoco vía symlinks) y modos validados. `approve` solo acepta un booleano JSON.
- Con ejecuciones permitidas, trabaja por defecto en modo `autonomous`: los comandos que requerirían aprobación se rechazan, salvo que el cliente use el modo `interactive` y la herramienta `approve`.

**Cliente MCP** (`MCP_CLIENT_ENABLED=true`, opcional)

- Solo el Developer recibe las herramientas externas, y solo las de la allowlist; son privilegiadas salvo las declaradas `read_only`.
- En `dry-run` y `safe` las privilegiadas se deniegan siempre, antes de mirar `TOOL_AUTO_APPROVE`.
- El proceso del servidor externo recibe un entorno mínimo: no hereda las API keys del host.
- Plazo absoluto por petición; al terminar la ejecución se cierra el servidor y sus procesos hijos.

**Directorios reservados**

- `.project/` (plan, estado y verificaciones) y `graphify-out/` solo los escribe el orquestador. Un agente no puede reescribir su propio plan ni sus verificaciones.

**Integraciones**

- Graphify se ejecuta solo por su vía sin LLM y con el entorno depurado, así que no recibe API keys.
- RTK solo envuelve comandos ya aprobados por la política. Su reescritura se acepta únicamente si es un filtro de la misma herramienta con los mismos argumentos; de lo contrario se ejecuta el comando original.

**Git**

- `GitManager` no tiene métodos de push, reset ni clean.
- Los commits usan `--no-verify` para que ningún hook ejecute código fuera de la política.

## Límites conocidos

- El aislamiento es **a nivel de proceso**. El código que genera el agente y que ejecutan los tests (por ejemplo `pytest`) corre con los permisos de tu usuario. **No es una frontera de seguridad contra código malicioso.** Para objetivos no confiables, ejecuta AI Project Lab dentro de una VM, de WSL2 o de un contenedor. Para aislamiento real usa `SANDBOX_BACKEND=docker`.
- `NETWORK_ENABLED=false` controla los comandos de instalación, pero no impide que el código generado abra conexiones.

## Reportar un problema

El proyecto está finalizado y archivado: no recibe parches de seguridad ni admite issues nuevos. Si reutilizas parte del código, revisa los límites anteriores y haz tu propia evaluación antes de usarlo con entradas no confiables.
