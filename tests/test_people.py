from datetime import datetime

import pytest

from pamyat.models import Message
from pamyat.people import list_people
from pamyat.storage import connect, insert_message


@pytest.fixture
def db(tmp_path):
    conn = connect(tmp_path / "people.db")
    yield conn
    conn.close()


def _add(conn, sender, text, when, *, chat="Team", platform="whatsapp"):
    insert_message(conn, Message(platform, chat, sender, when, text))


def _seed(conn):
    _add(conn, "Ahmed", "a1", datetime(2024, 5, 1, 9, 0))
    _add(conn, "Ahmed", "a2", datetime(2024, 5, 2, 9, 0), chat="Friends")
    _add(conn, "Ahmed", "a3", datetime(2024, 5, 3, 9, 0), platform="telegram", chat="Team")
    _add(conn, "Sara", "s1", datetime(2024, 6, 1, 9, 0))
    _add(conn, "Sara", "s2", datetime(2024, 6, 2, 9, 0), chat="Friends")
    _add(conn, "Omar", "o1", datetime(2024, 7, 1, 9, 0), platform="slack", chat="general")
    _add(conn, "Omar", "o2", datetime(2024, 7, 2, 9, 0), platform="slack", chat="general")
    _add(conn, "Omar", "o3", datetime(2024, 7, 3, 9, 0), platform="slack", chat="random")
    _add(conn, "Omar", "o4", datetime(2024, 7, 4, 9, 0), platform="slack", chat="general")
    conn.commit()


def test_list_people_counts_and_shape(db):
    assert list_people(db) == {"total": 0, "people": []}

    _seed(db)
    payload = list_people(db)
    assert payload["total"] == 3
    assert [person["sender"] for person in payload["people"]] == ["Omar", "Ahmed", "Sara"]

    omar = payload["people"][0]
    assert omar == {
        "sender": "Omar",
        "messages": 4,
        "chats": 2,
        "platforms": ["slack"],
        "first_at": "2024-07-01T09:00:00",
        "last_at": "2024-07-04T09:00:00",
    }
    ahmed = payload["people"][1]
    assert ahmed["messages"] == 3
    assert ahmed["chats"] == 3
    assert ahmed["platforms"] == ["telegram", "whatsapp"]
    assert ahmed["first_at"] == "2024-05-01T09:00:00"
    assert ahmed["last_at"] == "2024-05-03T09:00:00"
    sara = payload["people"][2]
    assert sara["messages"] == 2
    assert sara["chats"] == 2
    assert sara["platforms"] == ["whatsapp"]


def test_list_people_filters_and_limit(db):
    _seed(db)

    in_team = list_people(db, chat_id=" Team ")
    assert [person["sender"] for person in in_team["people"]] == ["Ahmed", "Sara"]
    assert in_team["total"] == 2
    assert in_team["people"][0]["messages"] == 2
    assert in_team["people"][0]["chats"] == 2
    assert in_team["people"][0]["platforms"] == ["telegram", "whatsapp"]

    slack_only = list_people(db, platform=" SLACK ")
    assert slack_only["total"] == 1
    assert slack_only["people"][0]["sender"] == "Omar"
    assert slack_only["people"][0]["messages"] == 4

    june = list_people(db, since="2024-06-01", until="2024-06-30")
    assert june["total"] == 1
    assert june["people"][0]["sender"] == "Sara"
    assert june["people"][0]["messages"] == 2

    limited = list_people(db, limit=1)
    assert limited["total"] == 3
    assert [person["sender"] for person in limited["people"]] == ["Omar"]

    empty_range = list_people(db, since="2025-01-01")
    assert empty_range == {"total": 0, "people": []}


def test_list_people_validation(db):
    with pytest.raises(ValueError, match="Unknown platform"):
        list_people(db, platform="sms")
    with pytest.raises(ValueError, match="Invalid --since"):
        list_people(db, since="2024-99-99")
    with pytest.raises(ValueError, match="Invalid --until"):
        list_people(db, until="yesterday")
    with pytest.raises(ValueError, match="must not be after"):
        list_people(db, since="2024-06-01", until="2024-05-01")
    with pytest.raises(ValueError, match="limit must be between"):
        list_people(db, limit=0)
    with pytest.raises(ValueError, match="limit must be between"):
        list_people(db, limit=501)
    with pytest.raises(ValueError, match="limit must be between"):
        list_people(db, limit=True)
