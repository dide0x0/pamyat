from datetime import datetime

import pytest

from pamyat.context import MAX_WINDOW, get_context
from pamyat.models import Message
from pamyat.storage import connect, insert_message


@pytest.fixture
def db(tmp_path):
    conn = connect(tmp_path / "context.db")
    yield conn
    conn.close()


def _add(conn, sender, text, when, *, chat="Team", platform="whatsapp"):
    insert_message(conn, Message(platform, chat, sender, when, text))


def test_context_returns_neighbors_in_order_within_chat(db):
    _add(db, "Ahmed", "first", datetime(2024, 5, 1, 9, 0))
    _add(db, "Sara", "second", datetime(2024, 5, 1, 9, 1))
    _add(db, "Ahmed", "target", datetime(2024, 5, 1, 9, 2))
    _add(db, "Sara", "fourth", datetime(2024, 5, 1, 9, 3))
    _add(db, "Ahmed", "fifth", datetime(2024, 5, 1, 9, 4))
    # Same chat name on another platform must not leak into the window.
    _add(db, "Omar", "other platform", datetime(2024, 5, 1, 9, 2), platform="telegram")
    # A different chat on the same platform must not leak either.
    _add(db, "Omar", "other chat", datetime(2024, 5, 1, 9, 2), chat="Random")
    db.commit()

    target = db.execute("SELECT id FROM messages WHERE text = 'target'").fetchone()["id"]
    payload = get_context(db, target, before=2, after=2)

    assert payload["platform"] == "whatsapp"
    assert payload["chat_id"] == "Team"
    assert set(payload["message"]) == {
        "id",
        "platform",
        "chat_id",
        "sender",
        "timestamp",
        "text",
    }
    assert payload["message"]["id"] == target
    assert payload["message"]["text"] == "target"
    assert [item["text"] for item in payload["before"]] == ["first", "second"]
    assert [item["text"] for item in payload["after"]] == ["fourth", "fifth"]
    assert payload["before"][1]["sender"] == "Sara"
    assert payload["after"][0]["timestamp"] == "2024-05-01T09:03:00"


def test_context_window_edges_and_zero_window(db):
    for index in range(5):
        _add(db, "Ahmed", f"m{index}", datetime(2024, 5, 1, 9, index))
    db.commit()
    ids = [row["id"] for row in db.execute("SELECT id FROM messages ORDER BY id")]

    first = get_context(db, ids[0], before=2, after=1)
    assert first["before"] == []
    assert [item["text"] for item in first["after"]] == ["m1"]

    last = get_context(db, ids[-1], before=1, after=5)
    assert [item["text"] for item in last["before"]] == ["m3"]
    assert last["after"] == []

    only = get_context(db, ids[2], before=0, after=0)
    assert only["before"] == []
    assert only["after"] == []
    assert only["message"]["text"] == "m2"


def test_context_orders_same_timestamp_by_id(db):
    same = datetime(2024, 5, 1, 9, 0)
    _add(db, "Ahmed", "a", same)
    _add(db, "Sara", "b", same)
    _add(db, "Omar", "c", same)
    db.commit()
    ids = [row["id"] for row in db.execute("SELECT id FROM messages ORDER BY id")]

    middle = get_context(db, ids[1], before=1, after=1)
    assert [item["text"] for item in middle["before"]] == ["a"]
    assert [item["text"] for item in middle["after"]] == ["c"]

    first = get_context(db, ids[0], before=1, after=5)
    assert first["before"] == []
    assert [item["text"] for item in first["after"]] == ["b", "c"]


def test_context_validation(db):
    _add(db, "Ahmed", "only", datetime(2024, 5, 1, 9, 0))
    db.commit()
    message_id = db.execute("SELECT id FROM messages").fetchone()["id"]

    with pytest.raises(ValueError, match="not found"):
        get_context(db, message_id + 100)
    with pytest.raises(ValueError, match="positive integer"):
        get_context(db, 0)
    with pytest.raises(ValueError, match="positive integer"):
        get_context(db, -3)
    with pytest.raises(ValueError, match="positive integer"):
        get_context(db, True)
    with pytest.raises(ValueError, match="between 0 and"):
        get_context(db, message_id, before=-1)
    with pytest.raises(ValueError, match="between 0 and"):
        get_context(db, message_id, before=MAX_WINDOW + 1)
    with pytest.raises(ValueError, match="between 0 and"):
        get_context(db, message_id, after=MAX_WINDOW + 1)
    with pytest.raises(ValueError, match="between 0 and"):
        get_context(db, message_id, after="2")

    allowed = get_context(db, message_id, before=MAX_WINDOW, after=MAX_WINDOW)
    assert allowed["message"]["text"] == "only"
