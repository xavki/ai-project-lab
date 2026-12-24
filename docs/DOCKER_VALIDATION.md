# Validación del sandbox Docker (v3 C2)

## Resultado actual: VALIDADO con Docker real (2026-10-06, commit base `89a55cd`)

**Alcance validado:** AI Project Lab se ejecuta en el host; Docker aísla, de forma opcional (`SANDBOX_BACKEND=docker`), los comandos y tests que ejecutan los agentes. La aplicación no está contenerizada.

Entorno: Windows 11 Pro, Docker Desktop con backend WSL 2 (distro Ubuntu, WSL versión 2), Docker Engine 29.8.2 (`OSType: linux`), 12 CPU. Python del host 3.14.0.

### 1. Imagen

`python -m ai_lab sandbox build` construyó `ai-lab-sandbox:latest` desde `docker/sandbox.Dockerfile` (base `python:3.12.15-slim-bookworm@sha256:54c85f3c…`). Herramientas dentro de la imagen (salida real):

```text
Python 3.12.15
v18.20.4          (node)
9.2.0             (npm)
git version 2.39.5
pytest 9.1.1
ruff 0.16.9
mypy 2.3.1 (compiled: yes)
Config.User: 1000:1000
```

### 2. Tests reales: 9/9 pasan, ninguno saltado

```text
$ python -m pytest tests/test_docker_real.py -v -rs -p no:cacheprovider
tests/test_docker_real.py::test_workspace_is_mounted_and_writable PASSED
tests/test_docker_real.py::test_filesystem_isolation_and_user PASSED
tests/test_docker_real.py::test_no_network_by_default PASSED
tests/test_docker_real.py::test_timeout_kills_container_and_children PASSED
tests/test_docker_real.py::test_node_and_npm_inside_container PASSED
tests/test_docker_real.py::test_git_metadata_is_read_only_inside_the_container PASSED
tests/test_docker_real.py::test_secret_files_are_hidden_inside_the_container PASSED
tests/test_docker_real.py::test_root_filesystem_is_read_only_with_writable_tmp PASSED
tests/test_docker_real.py::test_pytest_runs_inside_the_container PASSED
============================== 9 passed in 24.06s ==============================
```

### 3. Sonda manual con el `docker run` que genera el sandbox

Workspace temporal con espacios en la ruta, un `.git` con `config` y un `.env` con un valor de prueba. Comando generado (real):

```text
docker run --rm --init --name ai-lab-<id> --network none --cpus 2 --memory 2g --pids-limit 512
  --cap-drop ALL --security-opt no-new-privileges --user 1000:1000 --read-only
  --tmpfs /tmp:rw,nosuid,nodev,exec,size=512m,mode=1777 -e HOME=/tmp
  -v 'C:\...\ai lab probe <id>:/workspace' -v 'C:\...\ai lab probe <id>\.git:/workspace/.git:ro'
  -v C:\...\Temp\ai-lab-sandbox-masks\empty-file:/workspace/.env:ro -w /workspace
  -e PYTHONUTF8=1 -e PYTHONIOENCODING=utf-8 -e CI=1 -e NO_COLOR=1 -e PYTHONDONTWRITEBYTECODE=1
  ai-lab-sandbox:latest python probe.py
```

Salida dentro del contenedor (real):

```text
id 1000 1000
.env content '' | write EROFS
.env.example 'GEMINI_API_KEY=\n'
.git/config write EROFS | hook EROFS
root write EROFS | /tmp write WRITABLE | workspace write WRITABLE
HOME /tmp | secrets in env ['GPG_KEY']
CapEff: 0000000000000000
NoNewPrivs: 1
network BLOCKED OSError
exit 0
```

Y en el host después: el `.env` conserva su valor y `.git/config` no ha cambiado. `docker ps -a --filter ancestor=ai-lab-sandbox:latest` no muestra ningún contenedor (no quedan huérfanos).

`GPG_KEY` viene de la imagen oficial de Python: es la huella pública de la clave con la que se firma el código fuente de Python, no un secreto. Ninguna variable del host se reenvía.

### Qué queda validado

| Garantía | Evidencia |
|---|---|
| Solo el workspace montado; el sistema de ficheros del host no es visible | tests 1 y 2 |
| Usuario sin privilegios (uid 1000) | test 2, sonda (`id 1000 1000`) |
| Sin red por defecto | test 3, sonda |
| Timeout: se matan el contenedor y sus hijos, sin contenedores huérfanos | test 4, `docker ps -a` vacío |
| Node y npm dentro del contenedor | test 5 |
| `.git` en solo lectura; el del host queda intacto | test 6, sonda (`EROFS`) |
| `.env` tapado (vacío y de solo lectura); el del host queda intacto; `.env.example` visible | test 7, sonda |
| Raíz de solo lectura (`EROFS`) con `/tmp` escribible | test 8, sonda |
| pytest funciona con la raíz de solo lectura | test 9 |
| `--cap-drop ALL` y `no-new-privileges` efectivos | sonda (`CapEff 0`, `NoNewPrivs 1`) |
| Rutas de Windows con espacios y montajes anidados o de un solo fichero | sonda |

### Qué no se ha validado

- Docker en un host Linux o macOS nativo (en ellos el usuario por defecto es el uid:gid de quien ejecuta el lab). Solo se ha probado Docker Desktop en Windows con WSL 2.
- Un `NETWORK_ENABLED=true` real (red `bridge`); solo está comprobado el argumento generado.
- Imágenes propias distintas de `ai-lab-sandbox` y `SANDBOX_READ_ONLY_ROOT=false`.
- Una ejecución completa del orquestador con `SANDBOX_BACKEND=docker` y proveedores reales (necesitaría llamadas a modelos, fuera de esta validación).

## Historial

### 2026-09-30: NO VALIDADO. Docker no estaba disponible en esta máquina

Salida real de la comprobación:

```text
$ docker --version
bash: docker: command not found
$ where docker
INFORMACIÓN: no se pudo encontrar ningún archivo para los patrones dados.
$ ls "C:/Program Files/Docker"
ls: cannot access '/c/Program Files/Docker': No such file or directory
$ wsl --status
El Subsistema de Windows para Linux no está instalado. Para instalar, ejecute "wsl.exe --install".
```

No se ha simulado ninguna validación. El modo `process` (el predeterminado) sigue siendo el que se usa y está probado.

### Revalidación, Bloque V (2026-09-30, commit `c6a0b2c`)

La situación no ha cambiado: Docker sigue **sin estar instalado**. Salida real:

```text
$ which docker
which: no docker in (...PATH completo, sin ninguna carpeta de Docker...)
$ docker --version
bash: docker: command not found
$ ls "C:/Program Files/Docker"
ls: cannot access 'C:/Program Files/Docker': No such file or directory
$ Get-Service 'com.docker*','docker*'
(sin resultados: no hay ningún servicio de Docker)
$ wsl.exe --status
El Subsistema de Windows para Linux no está instalado. Para instalar, ejecute "wsl.exe --install".
$ .venv\Scripts\python -m pytest tests -m docker -q -rs
SKIPPED [5] tests\test_docker_real.py: Docker is not installed or its daemon is not running
5 skipped, 319 deselected
```

**Estado: NO VALIDADO.** No se ha comprobado nada de lo siguiente: creación de contenedores, montaje del workspace, aislamiento de filesystem y de red, usuario, procesos hijos, timeout, terminación, limpieza, npm/node ni contenedores huérfanos. Para validarlo hacen falta WSL 2 y Docker Desktop (sección "Cómo completar la validación"). El modo `process` no se ha modificado.

### Endurecimiento del sandbox (2026-10-05): seguía NO VALIDADO (validado después, ver arriba)

**Alcance oficial:** AI Project Lab se ejecuta en el host; Docker solo aísla, de forma opcional, los comandos y tests que ejecutan los agentes. No se contenedoriza la aplicación ni hay `docker-compose`.

Cambios en `ai_lab/execution/sandbox.py` y `docker/sandbox.Dockerfile`:

- `.git` del workspace montado en **solo lectura** (`-v <ws>/.git:/workspace/.git:ro`). Si `.git` es un enlace (symlink o junction, dentro o fuera del workspace), el comando se rechaza.
- Ficheros y carpetas secretos del workspace (los mismos patrones que la guarda de ficheros protegidos: `.env`, `*.pem`, `credentials`, `.npmrc`...) tapados con un **marcador vacío de solo lectura**. Si uno es un enlace, el comando se rechaza. No se buscan dentro de `node_modules`, `.venv`, cachés ni carpetas de build.
- **Raíz de solo lectura** (`--read-only`) con `tmpfs` en `/tmp` (`HOME=/tmp`); se puede desactivar con `SANDBOX_READ_ONLY_ROOT=false`.
- `--user` forzado también para imágenes propias: el uid:gid de quien ejecuta el lab en Linux/macOS, `1000:1000` en Windows o si el lab corre como root. `SANDBOX_USER` solo admite un uid numérico distinto de 0.
- Se mantienen `--network none`, `--init`, `--cap-drop ALL`, `no-new-privileges` y los límites de CPU, memoria y PIDs.
- Imagen fijada: `python:3.12.15-slim-bookworm@sha256:54c85f3c…` y `pytest==9.1.1`, `ruff==0.16.9`, `mypy==2.3.1`.
- `.dockerignore` en `docker/` (el contexto de build: no se envía nada salvo el Dockerfile) y en la raíz (por si alguien usa la raíz como contexto).

Comprobación de Docker en esta fecha (salida real):

```text
$ which docker
which: no docker in (...)
$ docker --version
bash: docker: command not found
$ ls "C:/Program Files/Docker"
ls: cannot access 'C:/Program Files/Docker': No such file or directory
$ wsl.exe --status
El Subsistema de Windows para Linux no está instalado. Para instalar, ejecute "wsl.exe --install".
```

**Estado: NO VALIDADO.** Los cambios están probados solo sobre el comando `docker run` generado (`tests/test_docker_sandbox_hardening.py`). Los tests reales, ahora 9, siguen saltándose solos.

## Tests sin Docker (simulaciones del comando generado)

| Aspecto | Cómo | Test |
|---|---|---|
| Argumentos de aislamiento de `docker run` (`--network none`, `--cap-drop ALL`, `no-new-privileges`, límites de CPU, memoria y procesos, solo el workspace montado, sin secretos del host) | comprobación del `argv` generado | `test_docker_sandbox_isolation_flags` |
| RTK no se aplica dentro del contenedor | terminal con un RTK simulado | `test_sandbox_selection_and_rtk_bypass` |
| Docker ausente con `SANDBOX_BACKEND=docker` → error de configuración claro | `shutil.which` simulado | idem |
| **Nuevo en C2:** al agotarse el tiempo se ejecuta `docker kill <nombre>` del contenedor | subprocess simulado | `test_docker_timeout_kills_named_container` |
| **Nuevo (2026-10-05):** `.git` en solo lectura, secretos tapados (no los `.example`, no dentro de dependencias), `.git` o secretos enlazados rechazados, raíz de solo lectura con `tmpfs`, usuario no root, ajustes `SANDBOX_READ_ONLY_ROOT` y `SANDBOX_USER` (uid 0, `00` y nombres rechazados) | `argv` generado | `tests/test_docker_sandbox_hardening.py` |

**Fallo de diseño encontrado y corregido en esta revisión:** matar el proceso cliente `docker run` (lo que hace el timeout del árbol de procesos) **no detiene el contenedor**, que habría quedado huérfano. Ahora cada contenedor tiene un nombre único (`ai-lab-<id>`) y el terminal ejecuta `docker kill` sobre él al agotarse el tiempo. Solo está verificado con simulaciones.

## Tests reales (`tests/test_docker_real.py`)

Los tests reales existen en `tests/test_docker_real.py` con `@pytest.mark.docker` y **se saltan solos** si no hay un demonio Docker operativo (`conftest.py`: `pytest_configure` registra el marker y `pytest_collection_modifyitems` los salta). Cubren:

1. creación del contenedor y montaje del workspace (lectura y escritura);
2. aislamiento: usuario no root y sistema de archivos del host no visible;
3. sin red por defecto (una petición HTTPS debe fallar);
4. timeout con procesos hijos: el contenedor y sus hijos mueren y **no quedan contenedores huérfanos**;
5. `npm test` / node dentro del contenedor;
6. `.git` no se puede modificar desde el contenedor (ni hooks ni `config`) y el del host queda intacto;
7. un `.env` del workspace se ve vacío y no se puede escribir; el del host queda intacto;
8. la raíz es de solo lectura (`EROFS`, no un simple permiso denegado) y `/tmp` se puede escribir;
9. `pytest` funciona dentro del contenedor con la raíz de solo lectura.

Con Docker disponible pasan los 9 (salida en "Resultado actual", arriba). Sin un demonio Docker operativo se siguen saltando solos.

## Cómo repetir la validación

1. Instala WSL 2 y Docker Desktop (en una terminal de administrador: `wsl --install`, reinicia; después instala Docker Desktop desde https://www.docker.com/products/docker-desktop/ con el backend WSL 2 y arráncalo). Comprueba que `docker info` responde.
2. Construye la imagen:

   ```bash
   python -m ai_lab sandbox build
   ```

3. Ejecuta los tests reales (ninguno debe salir `SKIPPED`):

   ```bash
   python -m pytest tests/test_docker_real.py -v -rs
   ```

4. Actualiza este documento con la salida real.
