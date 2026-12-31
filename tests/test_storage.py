import os
import sqlite3
import sys

import pytest

from pamyat.models import Message
from pamyat.storage import _migrate_fts, connect, fetch_messages, insert_message


@pytest.mark.skipif(sys.platform == "win32", reason="chmod 0600 is POSIX-only")
def test_connect_sets_db_permissions_0600(tmp_path):
    db = tmp_path / "p.db"
    conn = connect(db)
    try:
        mode = os.stat(db).st_mode & 0o777
        assert mode == 0o600
    finally:
        conn.close()


class _FakeResult:
    def __init__(self, rows):
        self._rows = rows

    def fetchall(self):
        return self._rows


def test_migrate_fts_does_not_swallow_errors():
    class FailingConn:
        def execute(self, sql, *params):
            if "PRAGMA table_info" in sql:
                return _FakeResult([(0, "text")])
            if "DROP TABLE" in sql:
                raise sqlite3.Error("drop failed")
            return _FakeResult([])

        def commit(self):
            pass

    conn = FailingConn()
    with pytest.raises(sqlite3.Error):
        _migrate_fts(conn)  # type: ignore[arg-type]


def test_fetch_messages_keeps_input_order(tmp_path):
    conn = connect(tmp_path / "p.db")
    try:
        when = __import__("datetime").datetime(2024, 1, 15, 9, 0)
        insert_message(conn, Message("whatsapp", "c", "أحمد", when, "m1"))
        insert_message(conn, Message("whatsapp", "c", "سارة", when.replace(minute=1), "m2"))
        conn.commit()
        ids = [2, 1]
        result = fetch_messages(conn, ids)
        assert list(result.keys()) == [2, 1]
    finally:
        conn.close()
