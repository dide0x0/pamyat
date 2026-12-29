"""Message context: one target message with its neighbors in the same chat."""

from __future__ import annotations

import sqlite3
from typing import Any

MAX_WINDOW = 50


def _message_dict(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "id": row["id"],
        "platform": row["platform"],
        "chat_id": row["chat_id"],
        "sender": row["sender"],
        "timestamp": row["timestamp"],
        "text": row["text"],
    }


def get_context(
    conn: sqlite3.Connection,
    message_id: int,
    before: int = 2,
    after: int = 2,
) -> dict[str, Any]:
    """Return the message with up to *before* and *after* neighbors in its chat.

    Messages are ordered by ``(timestamp, id)`` and matched on both platform
    and chat name, so identical chat names on different platforms stay apart.
    """
    if isinstance(message_id, bool) or not isinstance(message_id, int) or message_id < 1:
        raise ValueError("message_id must be a positive integer.")
    for name, value in (("before", before), ("after", after)):
        if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value <= MAX_WINDOW:
            raise ValueError(f"{name} must be between 0 and {MAX_WINDOW}.")

    target = conn.execute("SELECT * FROM messages WHERE id = ?", (message_id,)).fetchone()
    if target is None:
        raise ValueError(f"Message {message_id} not found.")

    platform = target["platform"]
    chat_id = target["chat_id"]
    timestamp = target["timestamp"]
    before_rows = conn.execute(
        """
        SELECT * FROM messages
        WHERE platform = ? AND chat_id = ?
          AND (timestamp < ? OR (timestamp = ? AND id < ?))
        ORDER BY timestamp DESC, id DESC
        LIMIT ?
        """,
        (platform, chat_id, timestamp, timestamp, target["id"], before),
    ).fetchall()
    before_rows.reverse()
    after_rows = conn.execute(
        """
        SELECT * FROM messages
        WHERE platform = ? AND chat_id = ?
          AND (timestamp > ? OR (timestamp = ? AND id > ?))
        ORDER BY timestamp, id
        LIMIT ?
        """,
        (platform, chat_id, timestamp, timestamp, target["id"], after),
    ).fetchall()

    return {
        "platform": platform,
        "chat_id": chat_id,
        "message": _message_dict(target),
        "before": [_message_dict(row) for row in before_rows],
        "after": [_message_dict(row) for row in after_rows],
    }
