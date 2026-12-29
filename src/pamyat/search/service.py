"""High-level search service used by the CLI and tests."""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass, field
from datetime import date
from typing import Any

from ..importers import PLATFORMS
from ..index.embedder import Embedder
from ..storage import fetch_messages
from . import fts, vector
from .hybrid import rrf
from .query import parse_query

MODES = ("hybrid", "fts", "semantic")


def normalize_date(value: str | None, flag: str) -> str | None:
    """Validate a YYYY-MM-DD bound and return it in canonical form."""
    if value is None:
        return None
    try:
        return date.fromisoformat(value).isoformat()
    except ValueError:
        raise ValueError(f"Invalid {flag} date: {value!r}. Expected YYYY-MM-DD.") from None


def normalize_date_range(
    since: str | None, until: str | None
) -> tuple[str | None, str | None]:
    """Validate search date bounds and make sure they are in order."""
    since = normalize_date(since, "--since")
    until = normalize_date(until, "--until")
    if since and until and since > until:
        raise ValueError(f"--since ({since}) must not be after --until ({until}).")
    return since, until


@dataclass(slots=True)
class SearchHit:
    message: sqlite3.Row
    score: float
    rank: int


@dataclass(slots=True)
class SearchResults:
    hits: list[SearchHit] = field(default_factory=list)
    warning: str | None = None


def hit_to_dict(hit: SearchHit) -> dict[str, Any]:
    """Serialize a search hit for ``--json`` output and MCP tools."""
    message = hit.message
    return {
        "id": message["id"],
        "rank": hit.rank,
        "score": round(hit.score, 6),
        "platform": message["platform"],
        "chat_id": message["chat_id"],
        "sender": message["sender"],
        "timestamp": message["timestamp"],
        "text": message["text"],
    }


def _clean_filter(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = value.strip()
    return cleaned or None


def _merge_filter(label: str, explicit: str | None, inline: str | None) -> str | None:
    if inline is None:
        return explicit
    if explicit is None:
        return inline
    if explicit == inline:
        return explicit
    raise ValueError(
        f"{label} is given twice with different values: "
        f"{explicit!r} as an argument and {inline!r} in the query. Keep only one."
    )


def _vector_warning(conn: sqlite3.Connection, embedder: Embedder) -> str | None:
    """Check that stored vectors were built with the current embedder."""
    if not vector._has_vectors(conn):
        return "No embeddings yet. Run 'pamyat embed' first."
    stored_dim = vector._stored_dim(conn)
    stored_backend, stored_model = vector.identity(conn)
    backend = embedder.name
    model = getattr(embedder, "model_name", backend)
    if stored_dim is not None and stored_dim != str(embedder.dim):
        return (
            f"Stored embeddings have dimension {stored_dim}, but the current model "
            f"has {embedder.dim}. Run 'pamyat embed --reset' or set PAMYAT_EMBED_MODEL."
        )
    if stored_backend is not None and stored_backend != backend:
        return (
            f"Stored embeddings use backend '{stored_backend}', but the current backend "
            f"is '{backend}'. Run 'pamyat embed --reset' or change PAMYAT_EMBED_BACKEND."
        )
    if stored_model is not None and stored_model != model:
        return (
            f"Stored embeddings use model '{stored_model}', but the current model is "
            f"'{model}'. Run 'pamyat embed --reset' or set PAMYAT_EMBED_MODEL."
        )
    return None


def _filter_clauses(
    *,
    chat_id: str | None,
    platform: str | None,
    sender: str | None,
    since: str | None,
    until: str | None,
) -> tuple[list[str], list[object]]:
    clauses: list[str] = []
    params: list[object] = []
    if chat_id:
        clauses.append("chat_id = ?")
        params.append(chat_id)
    if platform:
        clauses.append("platform = ?")
        params.append(platform)
    if sender:
        clauses.append("sender = ?")
        params.append(sender)
    if since:
        clauses.append("substr(timestamp, 1, 10) >= ?")
        params.append(since)
    if until:
        clauses.append("substr(timestamp, 1, 10) <= ?")
        params.append(until)
    return clauses, params


def _list_filtered(
    conn: sqlite3.Connection,
    *,
    k: int,
    chat_id: str | None,
    platform: str | None,
    sender: str | None,
    since: str | None,
    until: str | None,
    exclude: list[str],
) -> list[tuple[int, float]]:
    """Return the latest messages that match filters, newest first."""
    clauses, params = _filter_clauses(
        chat_id=chat_id, platform=platform, sender=sender, since=since, until=until
    )
    expression = fts.exclusion_expression(exclude)
    if expression is not None:
        clauses.append(
            "id NOT IN (SELECT rowid FROM messages_fts WHERE messages_fts MATCH ?)"
        )
        params.append(expression)
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    rows = conn.execute(
        f"SELECT id FROM messages {where} ORDER BY timestamp DESC, id DESC LIMIT ?",
        [*params, k],
    ).fetchall()
    return [(row[0], 1.0 / (60 + rank)) for rank, row in enumerate(rows, start=1)]


def _hits_from_ranked(
    conn: sqlite3.Connection, ranked: list[tuple[int, float]]
) -> list[SearchHit]:
    top = ranked[:]
    rows = fetch_messages(conn, [message_id for message_id, _score in top])
    return [
        SearchHit(message=rows[message_id], score=score, rank=rank)
        for rank, (message_id, score) in enumerate(top, start=1)
        if message_id in rows
    ]


def run_search(
    conn: sqlite3.Connection,
    query: str,
    *,
    k: int = 10,
    mode: str = "hybrid",
    chat_id: str | None = None,
    since: str | None = None,
    until: str | None = None,
    sender: str | None = None,
    platform: str | None = None,
    embedder: Embedder | None = None,
) -> SearchResults:
    """Run keyword, semantic, or hybrid search and return ranked messages.

    ``query`` may contain inline filters, quoted phrases, and exclusions; see
    :mod:`pamyat.search.query`. Filters given both in the query and as
    arguments must agree.
    """
    if mode not in MODES:
        raise ValueError(
            f"Unknown search mode: {mode!r}. Choose one of: {', '.join(MODES)}"
        )
    since, until = normalize_date_range(since, until)
    parsed = parse_query(query)

    explicit_platform = _clean_filter(platform)
    if explicit_platform is not None:
        explicit_platform = explicit_platform.lower()
        if explicit_platform not in PLATFORMS:
            raise ValueError(
                f"Unknown platform: {explicit_platform}. Choices: {', '.join(PLATFORMS)}"
            )

    chat_id = _merge_filter("Chat", _clean_filter(chat_id), parsed.chat)
    sender = _merge_filter("Sender", _clean_filter(sender), parsed.sender)
    platform = _merge_filter("Platform", explicit_platform, parsed.platform)
    since = _merge_filter("Since", since, parsed.since)
    until = _merge_filter("Until", until, parsed.until)
    since, until = normalize_date_range(since, until)

    has_filters = any(value is not None for value in (chat_id, platform, sender, since, until))
    if not parsed.has_terms:
        if not (parsed.exclude or has_filters):
            raise ValueError("Search query must not be empty.")
        combined = _list_filtered(
            conn,
            k=k,
            chat_id=chat_id,
            platform=platform,
            sender=sender,
            since=since,
            until=until,
            exclude=parsed.exclude,
        )
        return SearchResults(hits=_hits_from_ranked(conn, combined), warning=None)

    candidate_limit = max(k * 10, 100) if parsed.exclude else max(k * 5, 50)

    fts_ids: list[int] = []
    vec_ids: list[int] = []
    warning: str | None = None

    if mode in ("hybrid", "fts"):
        fts_ids = fts.search(
            conn,
            parsed.text,
            limit=candidate_limit,
            chat_id=chat_id,
            since=since,
            until=until,
            sender=sender,
            platform=platform,
            phrases=parsed.phrases,
            exclude=parsed.exclude,
        )

    if mode in ("hybrid", "semantic"):
        if embedder is None:
            warning = "Semantic search is disabled: no embedding model is configured."
        else:
            warning = _vector_warning(conn, embedder)
            if warning is None:
                query_vector = embedder.embed([parsed.semantic_text])[0]
                vec_ids = [
                    message_id
                    for message_id, _distance in vector.search(
                        conn,
                        query_vector,
                        k=candidate_limit,
                        chat_id=chat_id,
                        since=since,
                        until=until,
                        sender=sender,
                        platform=platform,
                    )
                ]
                if vec_ids and parsed.exclude:
                    excluded = fts.excluded_ids(conn, parsed.exclude)
                    if excluded:
                        vec_ids = [
                            message_id for message_id in vec_ids if message_id not in excluded
                        ]

    if mode == "fts":
        combined = rrf(fts_ids, [])
    elif mode == "semantic":
        combined = rrf([], vec_ids)
    else:
        combined = rrf(fts_ids, vec_ids)

    return SearchResults(hits=_hits_from_ranked(conn, combined[:k]), warning=warning)
