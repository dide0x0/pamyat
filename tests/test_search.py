from datetime import datetime

import pytest

from pamyat.index.embedder import HashingEmbedder
from pamyat.index.indexer import embed_pending, index_file
from pamyat.models import Message
from pamyat.search import fts, vector
from pamyat.search.hybrid import rrf
from pamyat.search.service import run_search
from pamyat.storage import connect, insert_message, stats


@pytest.fixture
def db(tmp_path):
    conn = connect(tmp_path / "test.db")
    yield conn
    conn.close()


def _add(conn, sender, text, hour=9, chat="c"):
    insert_message(
        conn,
        Message("whatsapp", chat, sender, datetime(2024, 1, 15, hour, 0), text),
    )


def test_fts_normalizes_arabic(db):
    _add(db, "أحمد", "اتفقنا على موعدُ السفر يوم الخميس")
    _add(db, "سارة", "سأجهز قائمة المهام")
    db.commit()

    ids = fts.search(db, "موعد السفر")
    assert len(ids) == 1
    row = db.execute("SELECT text FROM messages WHERE id = ?", (ids[0],)).fetchone()
    assert "الخميس" in row["text"]
    # Alef variant matches the normalized sender column.
    assert fts.search(db, "احمد")
    assert fts.search(db, "!!!") == []


def test_index_file_dedupes_and_searches(tmp_path):
    chat = tmp_path / "chat.txt"
    chat.write_text(
        "15/01/2024, 09:12 - أحمد: اتفقنا على موعد السفر يوم الخميس\n"
        "15/01/2024, 09:15 - سارة: سأرسل التقرير مساءً\n",
        encoding="utf-8",
    )
    conn = connect(tmp_path / "x.db")
    try:
        first = index_file(conn, chat)
        assert first.imported == 2
        assert first.duplicates == 0
        second = index_file(conn, chat)
        assert second.imported == 0
        assert second.duplicates == 2
        assert stats(conn)["messages"] == 2

        results = run_search(conn, "موعد السفر", k=5)
        assert results.hits
        assert "موعد السفر" in results.hits[0].message["text"]
        assert results.warning is not None
    finally:
        conn.close()


def test_embed_and_hybrid_search(db, embedder):
    _add(db, "أحمد", "اتفقنا على موعد السفر يوم الخميس")
    _add(db, "خالد", "تقرير المشروع جاهز للمراجعة")
    db.commit()

    count = embed_pending(db, embedder)
    assert count == 2
    assert stats(db)["embedded"] == 2
    assert embed_pending(db, embedder) == 0

    results = run_search(db, "موعد السفر", k=5, embedder=embedder)
    assert results.warning is None
    assert "موعد السفر" in results.hits[0].message["text"]

    semantic = run_search(db, "موعد السفر", mode="semantic", embedder=embedder)
    assert semantic.hits
    assert "موعد السفر" in semantic.hits[0].message["text"]

    kws = fts.search(db, "السفر")
    vec = [message_id for message_id, _ in vector.search(db, embedder.embed(["السفر"])[0])]
    assert rrf(kws, vec)[0][0] in {hit.message["id"] for hit in results.hits}


class DummyEmbedder:
    name = "dummy"
    model_name = "dummy"
    dim = 8

    def embed(self, texts):
        return [[1.0] + [0.0] * 7 for _ in texts]


def test_dimension_mismatch_is_reported(db, embedder):
    _add(db, "أحمد", "رسالة تجريبية")
    db.commit()
    embed_pending(db, embedder)

    with pytest.raises(RuntimeError):
        embed_pending(db, DummyEmbedder())

    results = run_search(db, "رسالة", mode="semantic", embedder=DummyEmbedder())
    assert results.hits == []
    assert results.warning is not None
    assert "dimension" in results.warning


def test_embed_pending_reset_uses_new_dimension(db, embedder):
    _add(db, "أحمد", "رسالة تجريبية")
    db.commit()
    embed_pending(db, embedder)
    assert embed_pending(db, DummyEmbedder(), reset=True) == 1
    assert vector._stored_dim(db) == "8"


def test_rrf_merges_rankings():
    merged = rrf([1, 2], [2, 3])
    assert merged[0][0] == 2
    assert {message_id for message_id, _ in merged} == {1, 2, 3}
    scores = dict(merged)
    assert scores[2] > scores[1]
    assert scores[1] > scores[3]


try:
    import sqlite_vec as _sqlite_vec  # noqa: F401

    _SQLITE_VEC_AVAILABLE = True
except Exception:
    _SQLITE_VEC_AVAILABLE = False


@pytest.mark.skipif(not _SQLITE_VEC_AVAILABLE, reason="sqlite-vec not installed")
def test_knn_without_filters(db, embedder):
    _add(db, "أحمد", "اتفقنا على موعد السفر يوم الخميس")
    _add(db, "سارة", "سأرسل التقرير مساءً")
    db.commit()
    embed_pending(db, embedder)
    qvec = embedder.embed(["موعد السفر"])[0]
    results = vector.search(db, qvec, k=2)
    assert len(results) >= 1
    assert all(isinstance(item[1], float) for item in results)


@pytest.mark.skipif(not _SQLITE_VEC_AVAILABLE, reason="sqlite-vec not installed")
def test_knn_with_filters(db, embedder):
    _add(db, "أحمد", "رحلة مبكرة")
    _add(db, "سارة", "رحلة متأخرة")
    db.commit()
    embed_pending(db, embedder)
    qvec = embedder.embed(["رحلة"])[0]
    results = vector.search(db, qvec, k=5, sender="سارة")
    assert results
    ids = [r[0] for r in results]
    senders = [
        db.execute("SELECT sender FROM messages WHERE id = ?", (i,)).fetchone()[0]
        for i in ids
    ]
    assert all(s == "سارة" for s in senders)


@pytest.mark.skipif(not _SQLITE_VEC_AVAILABLE, reason="sqlite-vec not installed")
def test_knn_fallback_cosine_when_overfetch_misses(db):
    from pamyat.models import Message
    from pamyat.storage import insert_message

    base = __import__("datetime").datetime(2024, 1, 15, 9, 0)
    # 30 "other" messages whose vectors are closest to the query.
    other_ids = []
    for i in range(30):
        insert_message(db, Message("whatsapp", "c", "other", base, f"other {i}"))
        other_ids.append(db.execute("SELECT last_insert_rowid()").fetchone()[0])
    insert_message(db, Message("whatsapp", "c", "target", base, "target msg"))
    target_id = db.execute("SELECT last_insert_rowid()").fetchone()[0]
    db.commit()

    close_vec = [1.0] + [0.0] * 7
    far_vec = [0.0, 1.0] + [0.0] * 6
    for mid in other_ids:
        vector.add(db, mid, close_vec)
    vector.add(db, target_id, far_vec)
    db.commit()

    qvec = close_vec
    results = vector.search(db, qvec, k=1, sender="target")
    assert [r[0] for r in results] == [target_id]

def test_vector_add_many_stores_embeddings(db, embedder):
    from pamyat.models import Message
    from pamyat.search import vector
    from pamyat.storage import insert_message

    when = __import__("datetime").datetime(2024, 1, 15, 9, 0)
    insert_message(db, Message("whatsapp", "c", "أحمد", when, "hello"))
    insert_message(db, Message("whatsapp", "c", "سارة", when.replace(minute=1), "hi"))
    db.commit()
    ids = [r[0] for r in db.execute("SELECT id FROM messages ORDER BY id").fetchall()]
    vecs = [[1.0] + [0.0] * 7, [0.0, 1.0] + [0.0] * 6]
    vector.add_many(db, ids, vecs)
    db.commit()
    assert db.execute("SELECT COUNT(*) FROM message_vectors").fetchone()[0] == 2

def test_cosine_distance_rejects_dimension_mismatch():
    with pytest.raises(ValueError):
        vector._cosine_distance([1.0, 2.0], [1.0, 2.0, 3.0])



def test_hash_embedder_is_deterministic():
    emb = HashingEmbedder()
    first = emb.embed(["مرحبا بالعالم"])[0]
    second = emb.embed(["مرحبا بالعالم"])[0]
    other = emb.embed(["شيء آخر تماما"])[0]
    assert first == second
    assert len(first) == 384
    assert abs(sum(x * x for x in first) - 1.0) < 1e-6
    assert first != other


def test_fts_expands_dialect_and_spelling_variants(db):
    _add(db, "أحمد", "أريد مراجعة التقرير")
    _add(db, "سارة", "ماذا حدث في الاجتماع")
    _add(db, "خالد", "صار الوقت متأخرا")
    _add(db, "منى", "لا أعرف لماذا تأخر")
    _add(db, "عمر", "هو مسؤول عن النشر")
    db.commit()

    # Single-word dialect expansion matches standard form.
    want_ids = fts.search(db, "ابغى")
    assert len(want_ids) == 1
    # Phrase expansion matches equivalent phrase, not standalone "صار".
    what_ids = fts.search(db, "وش صار")
    assert len(what_ids) == 1
    row = db.execute("SELECT text FROM messages WHERE id = ?", (what_ids[0],)).fetchone()
    assert "ماذا حدث" in row["text"]
    # "ابي" must NOT expand to "أريد".
    assert fts.search(db, "ابي") == []
    # Other curated single-word and hamza variants match.
    assert len(fts.search(db, "ليش")) == 1
    assert len(fts.search(db, "مسئول")) == 1


def test_fts_expands_additional_arabic_dialect_variants(db):
    _add(db, "أحمد", "أين الاجتماع")
    _add(db, "سارة", "متى الموعد")
    _add(db, "خالد", "وصل أمس")
    _add(db, "منى", "شكرا كثير")
    _add(db, "عمر", "كيف حالك اليوم")
    _add(db, "ليلى", "ماذا تريد")
    _add(db, "هند", "إيه أنا جاهز")
    _add(db, "ياسر", "عندي هواية الرسم")
    db.commit()

    # Each dialect form expands to the single message with its standard equivalent.
    for query in (
        "شلون",
        "ازاي",
        "كيفاش",
        "وين",
        "فين",
        "امتى",
        "إيمتى",
        "وقتاش",
        "شو",
        "إيش",
        "ماذا",
        "امبارح",
        "البارحة",
        "وايد",
        "كتير",
    ):
        assert len(fts.search(db, query)) == 1, query

    for query in ("كيف حالك", "شو أخبارك", "وش أخبارك", "عامل إيه"):
        assert len(fts.search(db, query)) == 1, query

    # "إيه" ("yes") and "هواية" ("hobby") stay literal and do not expand.
    assert len(fts.search(db, "إيه")) == 1
    assert len(fts.search(db, "هواية")) == 1


def test_search_date_range_filters_all_modes(db, embedder):
    for day, text in (
        (1, "رحلة مبكرة"),
        (10, "رحلة وسطى"),
        (20, "رحلة متأخرة"),
    ):
        insert_message(
            db,
            Message("whatsapp", "c", "أحمد", datetime(2024, 5, day, 12, 0), text),
        )
    db.commit()
    embed_pending(db, embedder)

    for mode in ("fts", "semantic", "hybrid"):
        res = run_search(
            db, "رحلة", mode=mode, since="2024-05-01", until="2024-05-10", embedder=embedder
        )
        texts = {hit.message["text"] for hit in res.hits}
        assert texts == {"رحلة مبكرة", "رحلة وسطى"}

        single = run_search(
            db, "رحلة", mode=mode, since="2024-05-20", until="2024-05-20", embedder=embedder
        )
        assert {hit.message["text"] for hit in single.hits} == {"رحلة متأخرة"}

    with pytest.raises(ValueError, match="after"):
        run_search(db, "رحلة", since="2024-05-20", until="2024-05-01")


def test_search_sender_filters_all_modes(db, embedder):
    _add(db, "أحمد", "رحلة مبكرة", hour=9)
    _add(db, "أحمد", "رحلة أخرى", hour=10, chat="other")
    _add(db, "سارة", "رحلة متأخرة", hour=11)
    _add(db, "أحمد علي", "رحلة طويلة", hour=12)
    db.commit()
    embed_pending(db, embedder)

    def texts(**filters):
        res = run_search(db, "رحلة", embedder=embedder, **filters)
        return {hit.message["text"] for hit in res.hits}

    for mode in ("fts", "semantic", "hybrid"):
        # The name must match in full, so "أحمد علي" stays out.
        assert texts(mode=mode, sender="أحمد") == {"رحلة مبكرة", "رحلة أخرى"}
        assert texts(mode=mode, sender="أحمد", chat_id="c") == {"رحلة مبكرة"}
        assert texts(mode=mode, sender="سارة", since="2024-01-15") == {"رحلة متأخرة"}
        assert texts(mode=mode, sender="سارة", since="2024-01-16") == set()
        assert texts(mode=mode, sender="خالد") == set()


def test_sqlite_vec_hits_are_filtered_by_sender(db, embedder):
    for sender in ("أحمد", "سارة"):
        _add(db, sender, "رحلة")
    db.commit()
    embed_pending(db, embedder)
    ids = {row["sender"]: row["id"] for row in db.execute("SELECT id, sender FROM messages")}

    # Tests run without the extension, so check the filter for its results directly.
    all_ids = list(ids.values())
    assert vector._filter_ids(db, all_ids, None, None, None, "سارة") == {ids["سارة"]}
    assert vector._filter_ids(db, all_ids, "c", None, None, "خالد") == set()
    assert vector._filter_ids(db, all_ids, None, None, None, None) == set(all_ids)


def test_fts_finds_a_quiet_sender_in_a_busy_chat(db):
    for minute in range(300):
        sent = datetime(2024, 1, 15, minute // 60, minute % 60)
        insert_message(db, Message("whatsapp", "c", "سارة", sent, "رحلة"))
    _add(db, "خالد", "ربما نؤجل الـ رحلة إلى أسبوع آخر إذا وافق الجميع على ذلك", hour=20)
    db.commit()

    hits = run_search(db, "رحلة", mode="fts", sender="خالد").hits
    assert [hit.message["sender"] for hit in hits] == ["خالد"]
