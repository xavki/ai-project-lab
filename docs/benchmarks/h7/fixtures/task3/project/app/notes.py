"""Notes owned by users."""


def create_note(conn, owner: str, title: str, body: str = "") -> int:
    cur = conn.execute("INSERT INTO notes(owner, title, body) VALUES (?, ?, ?)", (owner, title, body))
    return cur.lastrowid


def list_notes(conn, owner: str) -> list[tuple]:
    return conn.execute("SELECT id, title FROM notes WHERE owner = ? ORDER BY id", (owner,)).fetchall()
