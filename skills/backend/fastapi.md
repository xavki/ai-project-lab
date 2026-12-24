---
name: fastapi
description: FastAPI service patterns
triggers: fastapi, uvicorn, pydantic, starlette
roles: developer, reviewer
ecc: fastapi-patterns
---
- Pydantic models for request and response (`response_model`), with separate create/update/read schemas.
- Dependencies (`Depends`) for database sessions, settings and auth; override them in tests.
- `TestClient` (or `httpx.AsyncClient`) in tests, with an isolated database (temporary SQLite file or in-memory).
- An app factory (`create_app()`) so each test gets a fresh app; settings from environment variables.
- Do not block the event loop inside `async def` routes; use sync routes for blocking I/O.
