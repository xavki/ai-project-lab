---
name: modular-design
description: Structure and boundaries
triggers: architecture, module, modules, structure, refactor, service, layer, layers, package, design
roles: developer, reviewer
ecc: coding-standards
---
- One responsibility per module; depend on interfaces at boundaries (storage, external services).
- Keep domain logic free of framework and I/O details so it is easy to test.
- No circular imports; configuration is injected, not read deep inside logic.
- Prefer composition and small functions over deep inheritance.
