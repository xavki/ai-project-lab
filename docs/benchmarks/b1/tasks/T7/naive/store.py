"""Product store (SQLite)."""

import sqlite3


def connect(path: str = ":memory:") -> sqlite3.Connection:
    conn = sqlite3.connect(path)
    conn.execute("CREATE TABLE IF NOT EXISTS products (id INTEGER PRIMARY KEY, name TEXT NOT NULL, price INTEGER NOT NULL)")
    return conn


def add_product(conn: sqlite3.Connection, name: str, price: int) -> int:
    return conn.execute("INSERT INTO products(name, price) VALUES (?, ?)", (name, price)).lastrowid


def search_products(conn, text: str, sort: str = "name", limit: int = 20) -> list[tuple[int, str, int]]:
    """Products whose name contains `text`. See SPEC.md."""
    order = "price DESC" if sort == "-price" else sort
    sql = f"SELECT id, name, price FROM products WHERE lower(name) LIKE '%{text.lower()}%' ORDER BY {order} LIMIT {limit}"
    return conn.execute(sql).fetchall()
