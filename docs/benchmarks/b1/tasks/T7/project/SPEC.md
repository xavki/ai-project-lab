# Product search

`store.py` keeps products in SQLite (`connect()` creates the schema). Implement
`search_products(conn, text, sort="name", limit=20) -> list[tuple[int, str, int]]` returning `(id, name, price)`.

- R1. Returns the products whose `name` contains `text`, ignoring ASCII letter case, ordered by `sort`; at most
  `limit` rows.
- R2. `sort` must be one of `"name"` (ascending, ignoring ASCII letter case), `"price"` (ascending) or `"-price"` (descending); any other value
  raises `ValueError`. Ties are broken by `id` ascending.
- R3. `text` is always treated as literal data: quotes, semicolons or SQL fragments in it (e.g. `"' OR 1=1 --"`)
  never change the query; they only match product names that literally contain them.
- R4. `%` and `_` in `text` are literal characters, not wildcards.
- R5. `limit` must be an `int` (not a `bool`) between 1 and 100 (inclusive); otherwise `ValueError`.
- R6. An empty `text` matches every product (subject to `sort` and `limit`).
