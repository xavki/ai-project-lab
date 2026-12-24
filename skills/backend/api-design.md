---
name: api-design
description: HTTP/REST API design
triggers: api, rest, endpoint, endpoints, http, crud, route, routes
roles: developer, reviewer
ecc: api-design
---
- Resource-oriented URLs (`/projects/{id}/tasks`), correct verbs and status codes (201 create, 204 delete, 400/422 validation, 404 missing, 409 conflict).
- Validate request bodies with schemas; return one consistent error shape.
- Paginate list endpoints; never return unbounded collections.
- Thin handlers: parsing and validation in the route, logic in a service layer, persistence in a repository.
- Test each endpoint for success, validation error and not-found cases.
