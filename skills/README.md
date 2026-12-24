# Skills

AI Project Lab añade estas pautas al prompt de los agentes solo cuando son relevantes. Una skill se elige si alguno de sus `triggers` coincide con el objetivo, la fase actual, los problemas actuales o los nombres y extensiones de los archivos del proyecto.

Son independientes del modelo: funcionan igual con Claude, Gemini, Qwen, DeepSeek o cualquier otro proveedor.

## Formato

Cada skill es un archivo `.md` con un encabezado (frontmatter) como este:

```markdown
---
name: fastapi
description: FastAPI service patterns
triggers: fastapi, uvicorn, pydantic        # palabras clave, extensiones como `.py`, o `*`
roles: developer, reviewer                  # developer | reviewer | security
ecc: fastapi-patterns                       # opcional: skill de Everything Claude Code que la respalda
---
Contenido de la skill.
```

- `triggers`: una extensión como `.py` coincide con los archivos del proyecto. `*` es una coincidencia débil que se aplica siempre.
- `ecc`: si Everything Claude Code está instalado, su skill con ese nombre se añade a la nativa (`ECC_SKILLS=append`) o la sustituye (`ECC_SKILLS=prefer`). Sin ECC se usa solo el contenido nativo.

## Añadir las tuyas

Crea un `.md` en cualquier carpeta de categoría: `coding/`, `testing/`, `security/`, `backend/`, `frontend/`, `database/`, `debugging/`, `architecture/`, `documentation/`...
