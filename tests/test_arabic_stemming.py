import sqlite3
from datetime import datetime

import pytest

from pamyat.models import Message
from pamyat.search import fts
from pamyat.search.fts import build_match_query
from pamyat.storage import connect, insert_message
from pamyat.textnorm import stem_arabic_token, stem_text


@pytest.fixture
def db(tmp_path):
    conn = connect(tmp_path / "stems.db")
    yield conn
    conn.close()


def _add(conn, sender, text, hour=9):
    insert_message(
        conn,
        Message("whatsapp", "c", sender, datetime(2024, 1, 15, hour, 0), text),
    )


def _texts(conn, ids):
    if not ids:
        return set()
    placeholders = ",".join("?" for _ in ids)
    return {
        row["text"]
        for row in conn.execute(
            f"SELECT text FROM messages WHERE id IN ({placeholders})", ids
        )
    }


def test_stem_arabic_token_is_conservative():
    assert stem_arabic_token("التقرير") == "تقرير"
    assert stem_arabic_token("تقرير") == "تقرير"
    assert stem_arabic_token("المعلمين") == "معلم"
    assert stem_arabic_token("معلمة") == "معلم"
    # Short words and non-Arabic words are left alone.
    assert stem_arabic_token("من") == "من"
    assert stem_arabic_token("report") == "report"
    # Letters that only look like a suffix are not stripped.
    assert stem_arabic_token("كتاب") == "كتاب"
    assert stem_arabic_token("كتب") == "كتب"


def test_stem_text_joins_stemmed_tokens():
    assert stem_text("التقارير الجديدة") == "تقارير جديد"


def test_build_match_query_always_searches_stems():
    assert 'stems : "تقرير"' in build_match_query("تقرير")
    match = build_match_query("التقرير")
    assert '"التقرير"' in match
    assert 'stems : "تقرير"' in match


def test_fts_stemming_matches_both_directions(db):
    _add(db, "أحمد", "التقرير جاهز للمراجعة", hour=9)
    _add(db, "سارة", "تقرير المشروع جاهز", hour=10)
    _add(db, "خالد", "التقارير القديمة وصلت", hour=11)
    _add(db, "منى", "كتب أحمد الدرس", hour=12)
    db.commit()

    expected = {"التقرير جاهز للمراجعة", "تقرير المشروع جاهز"}
    # The bare stem finds the definite-article form and the reverse.
    assert _texts(db, fts.search(db, "تقرير")) == expected
    assert _texts(db, fts.search(db, "التقرير")) == expected
    # Plural "تقارير" is a different stem from "تقرير".
    assert _texts(db, fts.search(db, "التقارير")) == {"التقارير القديمة وصلت"}
    assert _texts(db, fts.search(db, "تقرير")) == expected
    # A word that shares letters but not a stem must not match.
    assert fts.search(db, "كتاب") == []
    assert fts.search(db, "الميزانية") == []


def test_migrate_fts_adds_and_populates_stems(tmp_path):
    path = tmp_path / "old.db"
    old = sqlite3.connect(path)
    old.executescript(
        """
        CREATE TABLE messages (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            platform    TEXT NOT NULL,
            chat_id     TEXT NOT NULL,
            sender      TEXT NOT NULL,
            timestamp   TEXT NOT NULL,
            text        TEXT NOT NULL,
            source_file TEXT,
            fingerprint TEXT NOT NULL UNIQUE,
            imported_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
        );
        CREATE VIRTUAL TABLE messages_fts USING fts5(
            text, sender, chat_id, tokenize='unicode61 remove_diacritics 2'
        );
        """
    )
    old.execute(
        "INSERT INTO messages (platform, chat_id, sender, timestamp, text, fingerprint) "
        "VALUES ('whatsapp', 'c', 'أحمد', '2024-01-15T09:00:00', 'التقرير جاهز', 'fp1')"
    )
    old.execute(
        "INSERT INTO messages_fts (rowid, text, sender, chat_id) "
        "VALUES (1, 'التقرير جاهز', 'احمد', 'c')"
    )
    old.commit()
    old.close()

    conn = connect(path)
    try:
        cols = [row["name"] for row in conn.execute("PRAGMA table_info(messages_fts)")]
        assert "stems" in cols
        row = conn.execute("SELECT stems FROM messages_fts WHERE rowid = 1").fetchone()
        assert row["stems"] == "تقرير جاهز"
        assert fts.search(conn, "تقرير") == [1]
        assert fts.search(conn, "التقرير") == [1]
    finally:
        conn.close()
