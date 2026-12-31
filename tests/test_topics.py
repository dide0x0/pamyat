from datetime import datetime

import pytest

from pamyat.models import Message
from pamyat.storage import connect, insert_message
from pamyat.topics import build_timeline


@pytest.fixture
def db(tmp_path):
    conn = connect(tmp_path / "topics.db")
    yield conn
    conn.close()


def _add(conn, sender, text, when, *, chat="Team", platform="whatsapp"):
    insert_message(conn, Message(platform, chat, sender, when, text))


def test_timeline_empty_database_and_single_message_shape(db):
    assert build_timeline(db) == {"topics": [], "total": 0}

    _add(db, "أحمد", "مرحبا", datetime(2024, 5, 1, 9, 0))
    assert build_timeline(db) == {
        "topics": [
            {
                "platform": "whatsapp",
                "chat_id": "Team",
                "start": "2024-05-01T09:00:00",
                "end": "2024-05-01T09:00:00",
                "messages": 1,
                "participants": ["أحمد"],
                "keywords": [],
                "first_sender": "أحمد",
                "first_message": "مرحبا",
            }
        ],
        "total": 1,
    }


def test_timeline_groups_by_quiet_gap_and_chat(db):
    _add(db, "Ahmed", "travel plans discuss flight", datetime(2024, 5, 1, 9, 0))
    _add(db, "Sara", "flight tickets booking", datetime(2024, 5, 1, 9, 5))
    _add(db, "Ahmed", "hotel booking later", datetime(2024, 5, 1, 15, 6))
    _add(db, "Omar", "other chat topic", datetime(2024, 5, 1, 9, 2), chat="Other")

    payload = build_timeline(db)
    assert payload["total"] == 3
    topics = payload["topics"]
    assert [topic["start"] for topic in topics] == sorted(
        topic["start"] for topic in topics
    )

    team = [topic for topic in topics if topic["chat_id"] == "Team"]
    assert len(team) == 2
    assert team[0]["start"] == "2024-05-01T09:00:00"
    assert team[0]["end"] == "2024-05-01T09:05:00"
    assert team[0]["messages"] == 2
    assert team[0]["participants"] == ["Ahmed", "Sara"]
    assert team[0]["keywords"][0] == "flight"
    assert team[1]["start"] == "2024-05-01T15:06:00"
    assert team[1]["messages"] == 1
    assert team[1]["first_message"] == "hotel booking later"

    other = [topic for topic in topics if topic["chat_id"] == "Other"]
    assert other[0]["messages"] == 1
    assert other[0]["first_sender"] == "Omar"


def test_timeline_exact_gap_stays_in_same_topic(db):
    _add(db, "A", "project budget review", datetime(2024, 5, 1, 9, 0))
    _add(db, "B", "project budget approved", datetime(2024, 5, 1, 15, 0))
    _add(db, "A", "project budget update", datetime(2024, 5, 1, 21, 0, 1))

    payload = build_timeline(db)
    assert [topic["messages"] for topic in payload["topics"]] == [2, 1]


def test_timeline_gap_option_changes_boundaries(db):
    _add(db, "A", "project budget review", datetime(2024, 5, 1, 9, 0))
    _add(db, "B", "project budget approved", datetime(2024, 5, 1, 9, 45))

    assert [topic["messages"] for topic in build_timeline(db)["topics"]] == [2]
    shorter = build_timeline(db, gap_hours=0.5)
    assert [topic["messages"] for topic in shorter["topics"]] == [1, 1]
    assert shorter["total"] == 2


def test_timeline_keywords_normalize_arabic_and_skip_fillers(db):
    _add(db, "أحمد", "اتفقنا على موعد السفر يوم الخميس", datetime(2024, 5, 1, 9, 0))
    _add(db, "سارة", "تمام تمام، السفر قريب وموعد السفر مهم", datetime(2024, 5, 1, 9, 1))
    _add(db, "خالد", "هههههه 😂", datetime(2024, 5, 1, 9, 2))

    topic = build_timeline(db)["topics"][0]
    assert topic["messages"] == 3
    assert topic["participants"] == ["أحمد", "سارة", "خالد"]
    assert topic["keywords"] == ["السفر", "موعد", "اتفقنا", "قريب", "مهم"]
    assert "تمام" not in topic["keywords"]
    assert "هههههه" not in topic["keywords"]
    assert topic["first_sender"] == "أحمد"
    assert topic["first_message"] == "اتفقنا على موعد السفر يوم الخميس"


def test_timeline_merges_arabic_spelling_and_prefix_variants(db):
    _add(db, "أحمد", "تقرير المشروع جاهز", datetime(2024, 5, 1, 9, 0))
    _add(db, "سارة", "أرسل التقرير للمشروع غدا", datetime(2024, 5, 1, 9, 5))

    topic = build_timeline(db)["topics"][0]
    assert topic["keywords"] == ["تقرير", "المشروع", "جاهز", "أرسل"]
    assert topic["keywords"].count("تقرير") == 1


def test_timeline_skips_english_stopwords(db):
    _add(
        db,
        "Ahmed",
        "the project is ready and the team is ready for review",
        datetime(2024, 5, 1, 9, 0),
    )

    keywords = build_timeline(db)["topics"][0]["keywords"]
    assert keywords[0] == "ready"
    assert {"the", "is", "and", "for"}.isdisjoint(keywords)
    assert {"project", "team", "review"}.issubset(keywords)


def test_timeline_filters_by_chat_platform_and_dates(db):
    _add(db, "Ahmed", "alpha launch plan", datetime(2024, 5, 1, 9, 0), platform="whatsapp")
    _add(db, "Sara", "alpha launch status", datetime(2024, 5, 10, 9, 0), platform="whatsapp")
    _add(db, "Omar", "alpha launch telegram", datetime(2024, 5, 5, 9, 0), platform="telegram")
    _add(
        db,
        "Mona",
        "alpha launch other chat",
        datetime(2024, 5, 5, 9, 0),
        chat="Other",
        platform="whatsapp",
    )

    everything = build_timeline(db)
    assert everything["total"] == 4

    team = build_timeline(db, chat_id=" Team ")
    assert team["total"] == 3
    assert {topic["platform"] for topic in team["topics"]} == {"whatsapp", "telegram"}

    telegram = build_timeline(db, chat_id="Team", platform="TELEGRAM")
    assert telegram["total"] == 1
    assert telegram["topics"][0]["first_message"] == "alpha launch telegram"

    ranged = build_timeline(db, since="2024-05-05", until="2024-05-10")
    assert ranged["total"] == 3
    assert {topic["first_message"] for topic in ranged["topics"]} == {
        "alpha launch status",
        "alpha launch telegram",
        "alpha launch other chat",
    }

    assert build_timeline(db, chat_id="Missing") == {"topics": [], "total": 0}
    assert build_timeline(db, since="2024-06-01") == {"topics": [], "total": 0}


def test_timeline_limit_keeps_most_recent_topics_in_order(db):
    for day in range(1, 5):
        _add(db, "Ahmed", f"project update day{day}", datetime(2024, 5, day, 9, 0))

    payload = build_timeline(db, limit=2)
    assert payload["total"] == 4
    assert [topic["start"][:10] for topic in payload["topics"]] == [
        "2024-05-03",
        "2024-05-04",
    ]




def test_select_rows_streams_with_limit(db):
    from datetime import datetime, timedelta

    from pamyat.models import Message
    from pamyat.storage import insert_message
    from pamyat.topics import _select_rows

    base = datetime(2024, 1, 1, 0, 0)
    for i in range(5):
        when = base + timedelta(minutes=i)
        insert_message(db, Message("whatsapp", "c", "أحمد", when, f"msg {i}"))
    db.commit()
    rows = list(_select_rows(db, "c", None, None, None, max_rows=3))
    assert len(rows) == 3

def test_timeline_skips_corrupt_timestamps(db):
    from datetime import datetime

    from pamyat.models import Message
    from pamyat.storage import insert_message

    insert_message(db, Message("whatsapp", "c", "أحمد", datetime(2024, 1, 15, 9, 0), "hello"))
    db.execute("UPDATE messages SET timestamp = 'not-a-date' WHERE id = 1")
    db.commit()
    payload = __import__("pamyat.topics", fromlist=["build_timeline"]).build_timeline(db)
    assert payload["topics"] == []
    assert payload["total"] == 0

def test_timeline_validation_errors(db):
    with pytest.raises(ValueError, match="Invalid --since"):
        build_timeline(db, since="2024-99-99")
    with pytest.raises(ValueError, match="must not be after"):
        build_timeline(db, since="2024-05-20", until="2024-05-01")
    with pytest.raises(ValueError, match="Unknown platform"):
        build_timeline(db, platform="sms")
    for gap in (0, -1, float("nan")):
        with pytest.raises(ValueError, match="gap must be greater than 0"):
            build_timeline(db, gap_hours=gap)
    for limit in (0, 201, True):
        with pytest.raises(ValueError, match="limit must be between 1 and 200"):
            build_timeline(db, limit=limit)
