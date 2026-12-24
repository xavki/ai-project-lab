---
name: secure-coding
description: Secure handling of input, secrets, auth and data
triggers: api, auth, login, password, token, jwt, session, user, users, upload, file, sql, database, web, http, endpoint, form, cookie, admin, payment
roles: developer, reviewer, security
ecc: security-review
---
- Validate and constrain every external input (type, length, format, range) at the boundary.
- SQL: parameterized queries or an ORM only, never string-built SQL. Shell: no `shell=True`; pass argument lists.
- Paths from users: resolve them and check they stay inside the allowed directory; never trust file names.
- Secrets only from environment variables, documented in `.env.example` with dummy values; never log them.
- Passwords: slow hash (argon2, bcrypt, scrypt), never plain text or fast hashes. Compare tokens in constant time.
- Web: escape output (no raw `innerHTML` / `dangerouslySetInnerHTML` with user data), CSRF protection for cookie auth, restrictive CORS.
- Authorization on every protected operation (check ownership, not just authentication).
- Do not disable TLS verification; do not expose stack traces or internal errors to clients.
