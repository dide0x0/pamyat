from datetime import datetime

import pytest

from pamyat.index.indexer import embed_pending
from pamyat.models import Message
from pamyat.search import vector
from pamyat.search.query import parse_query
from pamyat.search.service import run_search
from pamyat.storage import connect, insert_message


@pytest.fixture
def db(tmp_path):
    conn = connect(tmp_path / "syntax.db")
    yield conn
    conn.close()


def _add(
    conn,
    sender,
    text,
    when,
    *,
    chat="Team",
    platform="whatsapp",
):
    insert_message(conn, Message(platform, chat, sender, when, text))


def _ids(results):
    return {hit.message["id"] for hit in results.hits}


def _seed(conn):
    _add(conn, "Ahmed", "travel plan early", datetime(2024, 5, 1, 9, 0))
    _add(conn, "Sara", "travel budget review", datetime(2024, 5, 10, 9, 0))
    _add(
        conn,
        "Ahmed",
        "project travel late",
        datetime(2024, 5, 15, 9, 0),
        platform="telegram",
    )
    _add(conn, "Ahmed", "weekend travel with Sara", datetime(2024, 5, 20, 9, 0), chat="Friends")
    _add(conn, "Sara", "travel plan notes", datetime(2024, 5, 25, 9, 0), chat="Friends")
    conn.commit()
    return {
        row["text"]: row["id"]
        for row in conn.execute("SELECT id, text FROM messages").fetchall()
    }


def test_parse_query_defaults_and_plain_text():
    parsed = parse_query("  hello world  ")
    assert parsed.raw == "  hello world  "
    assert parsed.text == "hello world"
    assert parsed.phrases == []
    assert parsed.exclude == []
    assert parsed.sender is None
    assert parsed.chat is None
    assert parsed.platform is None
    assert parsed.since is None
    assert parsed.until is None
    assert parsed.has_terms
    assert not parsed.has_filters
    assert parsed.semantic_text == "hello world"


def test_parse_query_operators_phrases_and_exclusions():
    parsed = parse_query(
        'from:Ahmed chat:"Team Alpha" platform:Slack since:2024-05-01 '
        'until:2024-05-31 "exact words" -spam -"bad phrase" report'
    )
    assert parsed.sender == "Ahmed"
    assert parsed.chat == "Team Alpha"
    assert parsed.platform == "slack"
    assert parsed.since == "2024-05-01"
    assert parsed.until == "2024-05-31"
    assert parsed.text == "report"
    assert parsed.phrases == ["exact words"]
    assert parsed.exclude == ["spam", "bad phrase"]
    assert parsed.has_terms
    assert parsed.has_filters
    assert parsed.semantic_text == "report exact words"


def test_parse_query_arabic_operators_and_in_operator():
    parsed = parse_query('من:أحمد في:"فريق العمل" منذ:2024-01-01 حتى:2024-02-01 تقرير')
    assert parsed.sender == "أحمد"
    assert parsed.chat == "فريق العمل"
    assert parsed.since == "2024-01-01"
    assert parsed.until == "2024-02-01"
    assert parsed.text == "تقرير"

    other = parse_query("in:general platform:telegram")
    assert other.chat == "general"
    assert other.platform == "telegram"
    assert not other.has_terms
    assert other.has_filters


def test_parse_query_filter_only_and_exclusion_only():
    only_filter = parse_query("from:Ahmed")
    assert only_filter.text == ""
    assert only_filter.sender == "Ahmed"
    assert not only_filter.has_terms
    assert only_filter.has_filters
    assert only_filter.semantic_text == ""

    only_exclude = parse_query("-spam")
    assert only_exclude.exclude == ["spam"]
    assert not only_exclude.has_terms
    assert not only_exclude.has_filters

    same_twice = parse_query("from:Ahmed from:Ahmed hi")
    assert same_twice.sender == "Ahmed"
    assert same_twice.text == "hi"


def test_parse_query_handles_escaped_quotes_and_plain_colons():
    parsed = parse_query(r'from:"Ahmed \"Ali\"" time:10:30')
    assert parsed.sender == 'Ahmed "Ali"'
    assert parsed.text == "time:10:30"
    assert parsed.has_filters


@pytest.mark.parametrize(
    ("query", "message"),
    [
        ('"unclosed', "Unclosed quote"),
        ('""', "Empty quoted phrase"),
        ("from:", "Missing value"),
        ('chat:"   "', "Missing value"),
        ("-from:Ahmed hi", "cannot be negated"),
        ("platform:sms hi", "Unknown platform"),
        ("since:2024-99-99 hi", "Invalid date"),
        ("until:not-a-date hi", "Invalid date"),
        ("since:2024-05-20 until:2024-05-01 hi", "must not be after"),
        ("from:Ahmed from:Sara hi", "given twice"),
    ],
)
def test_parse_query_errors(query, message):
    with pytest.raises(ValueError, match=message):
        parse_query(query)


@pytest.mark.parametrize("mode", ["fts", "semantic", "hybrid"])
def test_inline_filters_match_explicit_arguments_in_all_modes(db, embedder, mode):
    ids = _seed(db)
    embed_pending(db, embedder)

    inline = run_search(
        db,
        "travel from:Ahmed chat:Team platform:whatsapp since:2024-05-01 until:2024-05-10",
        mode=mode,
        embedder=embedder,
    )
    explicit = run_search(
        db,
        "travel",
        mode=mode,
        sender="Ahmed",
        chat_id="Team",
        platform="whatsapp",
        since="2024-05-01",
        until="2024-05-10",
        embedder=embedder,
    )
    assert _ids(inline) == _ids(explicit) == {ids["travel plan early"]}

    telegram = run_search(db, "travel platform:telegram", mode=mode, embedder=embedder)
    assert _ids(telegram) == {ids["project travel late"]}

    arabic_chat = run_search(
        db, "travel في:Team منصة:whatsapp", mode=mode, embedder=embedder
    )
    assert _ids(arabic_chat) == {
        ids["travel plan early"],
        ids["travel budget review"],
    }
    arabic_sender = run_search(
        db, "travel من:Ahmed منصة:whatsapp", mode=mode, embedder=embedder
    )
    assert _ids(arabic_sender) == {
        ids["travel plan early"],
        ids["weekend travel with Sara"],
    }


@pytest.mark.parametrize("mode", ["fts", "semantic", "hybrid"])
def test_inline_and_explicit_filters_must_agree(db, embedder, mode):
    _seed(db)
    embed_pending(db, embedder)

    same = run_search(
        db,
        "travel from:Ahmed platform:whatsapp",
        mode=mode,
        sender="Ahmed",
        platform="whatsapp",
        embedder=embedder,
    )
    assert same.hits

    with pytest.raises(ValueError, match="Sender is given twice"):
        run_search(db, "travel from:Ahmed", mode=mode, sender="Sara", embedder=embedder)
    with pytest.raises(ValueError, match="Platform is given twice"):
        run_search(
            db,
            "travel platform:telegram",
            mode=mode,
            platform="whatsapp",
            embedder=embedder,
        )
    with pytest.raises(ValueError, match="Chat is given twice"):
        run_search(db, "travel chat:Team", mode=mode, chat_id="Friends", embedder=embedder)
    with pytest.raises(ValueError, match="Since is given twice"):
        run_search(
            db,
            "travel since:2024-05-01",
            mode=mode,
            since="2024-05-02",
            embedder=embedder,
        )


@pytest.mark.parametrize("mode", ["fts", "semantic", "hybrid"])
def test_exclusions_work_in_all_modes(db, embedder, mode):
    ids = _seed(db)
    embed_pending(db, embedder)

    results = run_search(db, "travel -weekend", mode=mode, embedder=embedder)
    found = _ids(results)
    assert ids["weekend travel with Sara"] not in found
    assert ids["travel plan early"] in found
    assert ids["project travel late"] in found

    phrase = run_search(db, 'travel -"with sara"', mode=mode, embedder=embedder)
    assert ids["weekend travel with Sara"] not in _ids(phrase)

    with pytest.raises(ValueError, match="cannot be negated"):
        run_search(db, "travel -from:Sara", mode=mode, embedder=embedder)


def test_quoted_phrase_requires_consecutive_words_fts(db):
    _add(db, "Ahmed", "we agreed on travel plan today", datetime(2024, 5, 1, 9, 0))
    _add(db, "Ahmed", "travel is cheap, plan later", datetime(2024, 5, 2, 9, 0))
    _add(db, "Sara", "اتفقنا على موعد السفر يوم الخميس", datetime(2024, 5, 3, 9, 0))
    _add(db, "Sara", "موعدنا غدا، السفر متعب", datetime(2024, 5, 4, 9, 0))
    db.commit()

    english = run_search(db, '"travel plan"', mode="fts")
    assert {hit.message["text"] for hit in english.hits} == {
        "we agreed on travel plan today"
    }

    arabic = run_search(db, '"موعد السفر"', mode="fts")
    assert {hit.message["text"] for hit in arabic.hits} == {
        "اتفقنا على موعد السفر يوم الخميس"
    }


def test_exclusion_uses_arabic_stems_and_phrases(db):
    _add(db, "أحمد", "التقرير جاهز", datetime(2024, 5, 1, 9, 0))
    _add(db, "سارة", "التقرير مسودة أولية", datetime(2024, 5, 2, 9, 0))
    _add(db, "خالد", "تقرير المشروع النهائي", datetime(2024, 5, 3, 9, 0))
    db.commit()

    results = run_search(db, "تقرير -مسودة", mode="fts")
    assert {hit.message["text"] for hit in results.hits} == {
        "التقرير جاهز",
        "تقرير المشروع النهائي",
    }

    # Excluding the bare stem also excludes the definite form "التقرير".
    no_definite = run_search(db, "تقرير -تقرير", mode="fts")
    assert no_definite.hits == []


def test_filter_only_queries_list_latest_matching_messages(db, embedder):
    _seed(db)
    embed_pending(db, embedder)

    for mode in ("fts", "semantic", "hybrid"):
        results = run_search(db, "from:Ahmed platform:whatsapp", mode=mode, embedder=embedder)
        assert [hit.message["text"] for hit in results.hits] == [
            "weekend travel with Sara",
            "travel plan early",
        ]
        assert results.warning is None

    limited = run_search(db, "from:Ahmed", k=1)
    assert [hit.message["text"] for hit in limited.hits] == ["weekend travel with Sara"]
    assert limited.hits[0].rank == 1

    excluded = run_search(db, "chat:Friends -weekend")
    assert [hit.message["text"] for hit in excluded.hits] == ["travel plan notes"]

    no_excluded = run_search(db, "-travel")
    assert no_excluded.hits == []

    with pytest.raises(ValueError, match="must not be empty"):
        run_search(db, "   ")


def test_invalid_platform_argument_and_query_errors(db):
    with pytest.raises(ValueError, match="Unknown platform"):
        run_search(db, "travel", platform="sms")
    with pytest.raises(ValueError, match="Unclosed quote"):
        run_search(db, 'travel "plan')
    with pytest.raises(ValueError, match="Invalid date"):
        run_search(db, "travel since:2024-13-01")


def test_vector_filter_ids_supports_platform(db, embedder):
    ids = _seed(db)
    embed_pending(db, embedder)
    all_ids = list(ids.values())

    telegram = {ids["project travel late"]}
    assert vector._filter_ids(db, all_ids, None, None, None, None, "telegram") == telegram
    assert vector._filter_ids(db, all_ids, "Friends", None, None, None, "whatsapp") == {
        ids["weekend travel with Sara"],
        ids["travel plan notes"],
    }
    assert vector._filter_ids(db, all_ids, None, None, None, "Ahmed", "telegram") == telegram
    assert vector._filter_ids(db, all_ids, None, None, None, None, None) == set(all_ids)
