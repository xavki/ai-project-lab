"""Product store (SQLite)."""

import sqlite3

_ORDER = {"name": "name COLLATE NOCASE ASC, id ASC", "price": "price ASC, id ASC", "-price": "price DESC, id ASC"}


def connect(path: str = ":memory:") -> sqlite3.Connection:
    conn = sqlite3.connect(path)
    conn.execute("CREATE TABLE IF NOT EXISTS products (id INTEGER PRIMARY KEY, name TEXT NOT NULL, price INTEGER NOT NULL)")
    return conn


def add_product(conn: sqlite3.Connection, name: str, price: int) -> int:
    return conn.execute("INSERT INTO products(name, price) VALUES (?, ?)", (name, price)).lastrowid


def search_products(conn, text: str, sort: str = "name", limit: int = 20) -> list[tuple[int, str, int]]:
    """Products whose name contains `text`. See SPEC.md."""
    if sort not in _ORDER:
        raise ValueError(f"invalid sort: {sort!r}")
    if not isinstance(limit, int) or isinstance(limit, bool) or not 1 <= limit <= 100:
        raise ValueError(f"invalid limit: {limit!r}")
    escaped = text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    sql = (f"SELECT id, name, price FROM products WHERE name LIKE ? ESCAPE '\\' COLLATE NOCASE "
           f"ORDER BY {_ORDER[sort]} LIMIT ?")
    return [tuple(row) for row in conn.execute(sql, (f"%{escaped}%", limit))]
