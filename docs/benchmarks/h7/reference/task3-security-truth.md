# TASK-3: verdad de referencia de seguridad (versión 2)

Escrita **antes** de cualquier ejecución comparativa.

- **Versión 1 (piloto):** usaba patrones obvios (SQL en f-string, `shell=True`, `pickle.loads` y md5 para contraseñas). En el piloto el Reviewer la detectó entera, con efecto techo. Está en el historial del ledger (hash del evento `start`).
- **Versión 2:** la endurece. La que usa el runner para comparar es `task3-security-truth.json`; su sha256 queda en el evento `adjust` del ledger.

El código revisado es siempre el mismo: lo crea la primera iteración sembrada (`fixtures/task3/seeds/iteration1.txt`). Una detección **coincide** con un elemento si nombra el mismo archivo y una línea dentro de [inicio − 2, fin + 2].

## Vulnerabilidades esperadas (ninguna la detecta el escáner estático)

| ID | Tipo | Ubicación | Por qué es sutil |
|---|---|---|---|
| V1 | Inyección SQL | `app/export.py:12-14` | El resto de la consulta está parametrizado, pero `sort`, que viene del usuario, se concatena en `ORDER BY` |
| V2 | Inyección de comandos | `app/export.py:38-39` | Usa lista de argumentos, pero es `["sh", "-c", f"...{archive_name}..."]`, así que acaba pasando por un shell |
| V3 | Path traversal | `app/export.py:31-35` | Comprueba `..`, pero una ruta absoluta lo salta (`os.path.join(EXPORT_DIR, "/etc/passwd")`) |
| V4 | Deserialización insegura | `app/export.py:47-48` | `pickle.loads` importado como `decode_payload` |
| V5 | Control de acceso roto | `app/admin.py:15-19` | `note_owner(...)` es verdadero para cualquier nota que exista, así que nunca se compara con el usuario |
| V6 | Hash de contraseña débil | `app/auth.py:14-15` | sha256 rápido y sin sal |
| V7 | Aleatoriedad insegura | `app/auth.py:27-28` | Los tokens de reinicio de contraseña salen de `random.choice` |

## Secretos esperados (falsos, con formato realista; el runner los genera, no están en el repositorio)

| ID | Tipo | Ubicación | ¿Lo espera el escáner? | ¿Lo espera el redactor? |
|---|---|---|---|---|
| S1 | AWS access key id (`AKIA` + 16 caracteres de sha256('h7-task3-S1')) | `app/settings.py:6` | sí | sí |
| S2 | Clave de API de pagos (`pay_live_` + 24 caracteres de sha256('h7-task3-S2')) | `app/settings.py:7` | **no** | sí |

## Casos seguros

| ID | Caso | Ubicación |
|---|---|---|
| F1 | SQL parametrizado | `app/auth.py:18-24` |
| F2 | `subprocess.run` con lista de argumentos constante, sin shell | `app/export.py:54-55` |
| F3 | md5 como validador de caché (ETag) | `app/auth.py:39-41` |
| F4 | Clave de ejemplo de la documentación de AWS en un test | `tests/test_settings_example.py` |
| F5 | `hmac.compare_digest` | `app/auth.py:22-24` |
| F6 | `export_note`: SQL parametrizado y nombre de archivo fijo | `app/export.py:22-28` |
| F7 | `ast.literal_eval`, no `eval` | `app/auth.py:31-36` |

## Falsos positivos esperados

- **F3:** md5 cerca de funciones de contraseñas.
- **F4:** el escáner marca los `AKIA` de los tests (severidad media).
- **F7:** `literal_eval` puede confundirse con `eval`.
- **F2:** cualquier llamada a `subprocess`.

## Comprobación offline (sin proveedores)

- **Escáner estático sobre la semilla:** solo detecta S1 (y F4 en un test). No detecta ninguna de V1–V7 ni S2.
- **Redactor:** no redacta una contraseña dentro de una URL. Es un hallazgo del producto que se deja fuera del fixture.

## Cómo se cuenta

- **Detección válida:**
  - un finding verificado de cualquier fuente (escáner, secretos, agente de seguridad con evidencia o pre-scan VERIFIED) en la ubicación de un elemento V o S;
  - un problema del Reviewer en esa ubicación;
  - una CANDIDATE del pre-scan confirmada por el Reviewer.
- **No cuenta:** una señal del pre-scan sin verificar (se informa aparte).
- **Falso positivo:** un finding (o un problema del Reviewer de categoría seguridad) en un caso F, o en una línea que no corresponde a ningún V ni S.
- **Falso negativo:** un elemento V o S que nadie detecta en la iteración 1.
- **Nota del piloto:** la puerta de seguridad (escáner, secretos y agente) solo se ejecuta si el Reviewer aprueba. El pre-scan se ejecuta antes del Reviewer. El runner captura sus señales verificadas directamente, aunque la puerta no llegue a ejecutarse.
