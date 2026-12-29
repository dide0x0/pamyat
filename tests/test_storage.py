import sqlite3

from pamyat.models import Message
from pamyat.storage import connect, fetch_messages, insert_message


def test_fetch_messages_keeps_input_order(tmp_path):
    conn = connect(tmp_path / "p.db")
    try:
        insert_message(conn, Message("whatsapp", "c", "أحمد", __import__("datetime").datetime(2024, 1, 15, 9, 0), "m1"))
        insert_message(conn, Message("whatsapp", "c", "سارة", __import__("datetime").datetime(2024, 1, 15, 9, 1), "m2"))
        conn.commit()
        ids = [2, 1]
        result = fetch_messages(conn, ids)
        assert list(result.keys()) == [2, 1]
    finally:
        conn.close()
