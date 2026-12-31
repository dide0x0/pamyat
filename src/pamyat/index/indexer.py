"""Import chats into SQLite and build the hybrid index."""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from pathlib import Path

from ..importers import iter_messages
from ..importers.screenshot import ScreenshotImporter
from ..ocr import IMAGE_SUFFIXES, OcrEngine
from ..search import vector as vector_store
from ..storage import insert_message
from .embedder import Embedder


@dataclass(slots=True)
class ImportSummary:
    imported: int
    duplicates: int
    files: int = 1


def index_file(
    conn: sqlite3.Connection,
    path: Path | str,
    platform: str = "auto",
    chat_id: str | None = None,
    *,
    ocr_engine: OcrEngine | None = None,
) -> ImportSummary:
    """Import one exported chat and add FTS rows. Embeddings are added later."""
    path = Path(path)
    is_screenshot = (
        path.is_file() and path.suffix.lower() in IMAGE_SUFFIXES
        if platform in ("auto", "")
        else platform.lower() == "screenshot"
    )
    if is_screenshot:
        messages = ScreenshotImporter(engine=ocr_engine, cache=conn).parse(
            path, chat_id=chat_id
        )
    else:
        messages = iter_messages(path, platform=platform, chat_id=chat_id)
    imported = 0
    duplicates = 0
    for message in messages:
        message.source_file = str(path)
        if insert_message(conn, message):
            imported += 1
        else:
            duplicates += 1
    conn.commit()
    return ImportSummary(imported=imported, duplicates=duplicates)


def embed_pending(
    conn: sqlite3.Connection,
    embedder: Embedder,
    reset: bool = False,
    batch_size: int = 64,
) -> int:
    """Embed messages that have no vector yet. Return the number embedded."""
    vector_store.ensure_space(
        conn,
        embedder.dim,
        reset=reset,
        backend=embedder.name,
        model=getattr(embedder, "model_name", embedder.name),
    )
    cursor = conn.execute(
        """
        SELECT m.id, m.sender, m.text
        FROM messages m
        LEFT JOIN message_vectors v ON v.message_id = m.id
        WHERE v.message_id IS NULL
        ORDER BY m.id
        """
    )
    total = 0
    while True:
        chunk = cursor.fetchmany(batch_size)
        if not chunk:
            break
        texts = [f"{row['sender']}: {row['text']}" for row in chunk]
        vectors = embedder.embed(texts)
        vector_store.add_many(
            conn,
            [row["id"] for row in chunk],
            list(vectors),
            batch_size=batch_size,
        )
        conn.commit()
        total += len(chunk)
    return total
