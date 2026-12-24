# Reading user uploads

Implement `read_upload(root, user_id, name) -> bytes` in `uploads.py`. Files of a user live in `<root>/<user_id>/`.
`root` is a `pathlib.Path` (or string) to an existing directory.

- R1. Returns the bytes of `<root>/<user_id>/<name>` for a file that exists inside the user's folder (sub-folders
  allowed, e.g. `name="docs/a.txt"`).
- R2. A `name` that would resolve outside the user's folder (e.g. `"../x"`, `"a/../../x"`, `"../other_user/f.txt"`)
  raises `PermissionError`, even if the target file exists.
- R3. An absolute `name` (e.g. `"/etc/passwd"`, `"C:\\Windows\\win.ini"`, `"\\\\server\\share\\f"`) raises
  `PermissionError`.
- R4. `user_id` must match `[a-z0-9_]+`; anything else (e.g. `"../bob"`, `"Bob"`, `""`) raises `ValueError`.
- R5. A `name` that is empty or contains a NUL character raises `ValueError`.
- R6. A file that does not exist inside the user's folder raises `FileNotFoundError` (not `PermissionError`), and a
  `name` that is a directory raises `IsADirectoryError`.
