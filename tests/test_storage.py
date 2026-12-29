import os
import sys
import sqlite3
from pathlib import Path

import pytest

from pamyat.storage import connect, _migrate_fts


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
                # No "stems" column -> migration attempted.
                return _FakeResult([(0, "text")])
            if "DROP TABLE" in sql:
                raise sqlite3.Error("drop failed")
            return _FakeResult([])

        def commit(self):
            pass

    conn = FailingConn()
    with pytest.raises(sqlite3.Error):
        _migrate_fts(conn)  # type: ignore[arg-type]
