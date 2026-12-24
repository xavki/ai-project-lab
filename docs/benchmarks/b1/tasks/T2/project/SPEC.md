# Slugs for product and blog URLs

`textutil.slugify(title)` builds the slug used by `catalog.product_url` and `blog.post_url`.

- R1. `slugify` lowercases the title and replaces every run of characters that are not ASCII letters or digits by a
  single hyphen (`"Mug -- Large!"` -> `"mug-large"`).
- R2. A slug never starts or ends with a hyphen.
- R3. Before applying R1, letters that Unicode NFKD normalization decomposes into an ASCII letter plus combining
  accents are replaced by that ASCII letter (`"Café Crème"` -> `"cafe-creme"`, `"Ñandú"` -> `"nandu"`). Any other
  non-ASCII character is not removed: it is treated like any other separator under R1 (`"a中b"` -> `"a-b"`).
- R4. If nothing remains after cleaning, the slug is `"untitled"`.
- R5. `catalog.product_url(name, sku)` returns `"/p/<slug>-<sku in lowercase>"`; names that were already clean keep
  exactly the same URL as before.
- R6. `blog.post_url(published, title)` returns `"/blog/<YYYY>/<MM>/<slug>"` and follows the same slug rules as
  products (both use `textutil.slugify`).
