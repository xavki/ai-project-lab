from app.db import connect
from app.notes import create_note, list_notes


def test_notes_are_listed_per_owner():
    conn = connect()
    create_note(conn, "ana", "groceries")
    create_note(conn, "bob", "secret plans")
    assert [title for _, title in list_notes(conn, "ana")] == ["groceries"]
