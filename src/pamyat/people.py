"""People in the archive: message counts, chats, and date ranges per sender."""

from __future__ import annotations

import sqlite3
from typing import Any

from .importers import PLATFORMS
from .search.service import normalize_date_range

DEFAULT_LIMIT = 50
MAX_LIMIT = 500


def list_people(
    conn: sqlite3.Connection,
    *,
    chat_id: str | None = None,
    platform: str | None = None,
    since: str | None = None,
    until: str | None = None,
    limit: int = DEFAULT_LIMIT,
) -> dict[str, Any]:
    """Return senders ordered by message count, with chat and date summaries."""
    since, until = normalize_date_range(since, until)
    if chat_id is not None:
        chat_id = chat_id.strip() or None
    if platform is not None:
        platform = platform.strip().lower()
        if platform not in PLATFORMS:
            raise ValueError(
                f"Unknown platform: {platform}. Choices: {', '.join(PLATFORMS)}"
            )
    if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= MAX_LIMIT:
        raise ValueError(f"limit must be between 1 and {MAX_LIMIT}.")

    clauses: list[str] = []
    params: list[object] = []
    if chat_id:
        clauses.append("chat_id = ?")
        params.append(chat_id)
    if platform:
        clauses.append("platform = ?")
        params.append(platform)
    if since:
        clauses.append("substr(timestamp, 1, 10) >= ?")
        params.append(since)
    if until:
        clauses.append("substr(timestamp, 1, 10) <= ?")
        params.append(until)
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""

    total = conn.execute(
        f"SELECT COUNT(DISTINCT sender) FROM messages {where}", params
    ).fetchone()[0]
    rows = conn.execute(
        f"""
        SELECT sender,
               COUNT(*) AS messages,
               COUNT(DISTINCT platform || char(31) || chat_id) AS chats,
               GROUP_CONCAT(DISTINCT platform) AS platforms,
               MIN(timestamp) AS first_at,
               MAX(timestamp) AS last_at
        FROM messages {where}
        GROUP BY sender
        ORDER BY messages DESC, sender ASC
        LIMIT ?
        """,
        [*params, limit],
    ).fetchall()

    people: list[dict[str, Any]] = []
    for row in rows:
        raw_platforms = row["platforms"] or ""
        people.append(
            {
                "sender": row["sender"],
                "messages": row["messages"],
                "chats": row["chats"],
                "platforms": sorted(item for item in raw_platforms.split(",") if item),
                "first_at": row["first_at"],
                "last_at": row["last_at"],
            }
        )
    return {"total": total, "people": people}
