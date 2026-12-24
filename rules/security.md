## Security
- Never hardcode secrets, tokens or passwords; read them from environment variables and document them in .env.example with dummy values.
- Use parameterized queries; never build SQL, shell commands or file paths from untrusted input without validation.
- Escape output rendered in HTML; validate and restrict file paths supplied by users.
- Do not disable TLS verification, authentication or authorization checks.
