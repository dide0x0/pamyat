"""MCP server that exposes Память to local agents over stdio.

Run it with ``pamyat mcp``. The server is a thin wrapper around the same
local search, storage, and Ollama helpers as the CLI: messages stay on this
device, and summaries only talk to the configured loopback Ollama address.
"""

from __future__ import annotations

import importlib.util
import sqlite3
import threading
from collections.abc import Callable
from typing import Any

from .config import Settings
from .context import get_context
from .importers import PLATFORMS
from .index.embedder import make_embedder
from .people import DEFAULT_LIMIT as PEOPLE_DEFAULT_LIMIT
from .people import list_people as query_people
from .search.query import parse_query
from .search.service import MODES, hit_to_dict, normalize_date_range, run_search
from .storage import connect, has_vec
from .storage import list_chats as query_chats
from .storage import stats as query_stats
from .summarize import ollama_client
from .topics import DEFAULT_GAP_HOURS, DEFAULT_LIMIT, build_timeline

SERVER_INSTRUCTIONS = (
    "Память is a local, private archive of the user's imported WhatsApp, Telegram, "
    "Discord, Signal, Slack, and screenshot OCR messages. Start with list_chats to "
    "see what is available, "
    "then use search_chats to find messages by topic, sender, chat, platform, or date "
    "range. Queries also accept inline filters such as from:NAME, chat:NAME, "
    "platform:slack, since:YYYY-MM-DD, until:YYYY-MM-DD, quoted phrases, and -word "
    "exclusions. Use message_context with a search result id to read the messages "
    "around it, list_people to see who is most active, and topic_timeline to see how "
    "topics in a chat unfold over time. summarize_chat and extract_tasks use a local "
    "Ollama model and may be slow or unavailable if Ollama is not running. All chat "
    "data stays on this device."
)

TOOL_NAMES = (
    "search_chats",
    "list_chats",
    "chat_stats",
    "message_context",
    "list_people",
    "topic_timeline",
    "summarize_chat",
    "extract_tasks",
)


def mcp_available() -> bool:
    """Return True when the optional MCP SDK is installed."""
    try:
        return importlib.util.find_spec("mcp") is not None
    except (ImportError, ValueError):
        return False


def _load_mcp() -> tuple[type, type[Exception]]:
    try:
        from mcp.server.mcpserver import MCPServer
        from mcp.server.mcpserver.exceptions import ToolError
    except ImportError:
        try:
            from mcp.server.fastmcp import FastMCP as MCPServer
            from mcp.server.fastmcp.exceptions import ToolError
        except ImportError as exc:
            raise RuntimeError(
                "MCP support is not installed. Install it with: pip install 'pamyat[mcp]'"
            ) from exc
    return MCPServer, ToolError


def _clean(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = value.strip()
    return cleaned or None


class EmbedderCache:
    """Load the embedding model once per server process."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._embedder: Any = None
        self._lock = threading.Lock()

    def get(self) -> Any:
        if self._embedder is None:
            with self._lock:
                if self._embedder is None:
                    self._embedder = make_embedder(self._settings)
        return self._embedder


def search_messages(
    settings: Settings,
    query: str,
    *,
    mode: str = "hybrid",
    chat: str | None = None,
    sender: str | None = None,
    platform: str | None = None,
    since: str | None = None,
    until: str | None = None,
    limit: int = 10,
    embedder_factory: Callable[[], Any] | None = None,
) -> dict[str, Any]:
    """Search imported messages; same payload shape as ``pamyat search --json``."""
    if not query or not query.strip():
        raise ValueError("Search query must not be empty.")
    if not 1 <= limit <= 100:
        raise ValueError("limit must be between 1 and 100.")
    mode = mode.strip().lower()
    if mode not in MODES:
        raise ValueError(f"Unknown search mode: {mode}. Choices: {', '.join(MODES)}")
    since, until = normalize_date_range(since, until)

    platform = _clean(platform)
    if platform is not None:
        platform = platform.strip().lower()
        if platform not in PLATFORMS:
            raise ValueError(
                f"Unknown platform: {platform}. Choices: {', '.join(PLATFORMS)}"
            )

    conn = connect(settings.db_path)
    try:
        embedder = None
        if mode in ("hybrid", "semantic"):
            try:
                needs_embedder = parse_query(query).has_terms
            except ValueError:
                needs_embedder = False  # run_search reports the query error below.
            if needs_embedder:
                try:
                    embedder = (
                        embedder_factory()
                        if embedder_factory is not None
                        else make_embedder(settings)
                    )
                except Exception as exc:
                    raise RuntimeError(f"Could not load the embedding model: {exc}") from exc
        results = run_search(
            conn,
            query,
            k=limit,
            mode=mode,
            chat_id=_clean(chat),
            since=since,
            until=until,
            sender=_clean(sender),
            platform=_clean(platform),
            embedder=embedder,
        )
    finally:
        conn.close()
    return {
        "query": query,
        "mode": mode,
        "warning": results.warning,
        "results": [hit_to_dict(hit) for hit in results.hits],
    }


def list_chats(settings: Settings) -> dict[str, Any]:
    """Return imported chats with message counts and first/last timestamps."""
    conn = connect(settings.db_path)
    try:
        rows = query_chats(conn)
    finally:
        conn.close()
    return {"chats": [dict(row) for row in rows]}


def chat_stats(settings: Settings) -> dict[str, Any]:
    """Return database statistics, including whether sqlite-vec is active."""
    conn = connect(settings.db_path)
    try:
        data: dict[str, Any] = dict(query_stats(conn))
        data["sqlite_vec"] = has_vec(conn)
    finally:
        conn.close()
    data["db"] = str(settings.db_path)
    return data


def message_context(
    settings: Settings,
    message_id: int,
    *,
    before: int = 2,
    after: int = 2,
) -> dict[str, Any]:
    """Return one message with its neighboring messages in the same chat."""
    conn = connect(settings.db_path)
    try:
        return get_context(conn, message_id, before=before, after=after)
    finally:
        conn.close()


def list_people(
    settings: Settings,
    *,
    chat: str | None = None,
    platform: str | None = None,
    since: str | None = None,
    until: str | None = None,
    limit: int = PEOPLE_DEFAULT_LIMIT,
) -> dict[str, Any]:
    """Return senders in the archive ordered by message count."""
    conn = connect(settings.db_path)
    try:
        return query_people(
            conn,
            chat_id=_clean(chat),
            platform=_clean(platform),
            since=since,
            until=until,
            limit=limit,
        )
    finally:
        conn.close()


def topic_timeline(
    settings: Settings,
    *,
    chat: str | None = None,
    platform: str | None = None,
    since: str | None = None,
    until: str | None = None,
    gap_hours: float = DEFAULT_GAP_HOURS,
    limit: int = DEFAULT_LIMIT,
) -> dict[str, Any]:
    """Group imported messages into topics; same shape as ``pamyat topics --json``."""
    conn = connect(settings.db_path)
    try:
        return build_timeline(
            conn,
            chat_id=_clean(chat),
            platform=_clean(platform),
            since=since,
            until=until,
            gap_hours=gap_hours,
            limit=limit,
        )
    finally:
        conn.close()


def _format_chat(conn: sqlite3.Connection, chat: str | None, last: int | None) -> list[str]:
    if last is not None and last < 1:
        raise ValueError("last must be at least 1.")
    max_rows = 100_000
    if last is not None:
        query = (
            "SELECT * FROM messages " + ("WHERE chat_id = ? " if chat else "")
            + "ORDER BY timestamp DESC, id DESC LIMIT ?"
        )
        params: list[object] = []
        if chat:
            params.append(chat)
        params.append(last)
        rows = list(conn.execute(query, params).fetchall())
        rows.reverse()
    else:
        query = (
            "SELECT * FROM messages " + ("WHERE chat_id = ? " if chat else "")
            + "ORDER BY timestamp, id LIMIT ?"
        )
        params = []
        if chat:
            params.append(chat)
        params.append(max_rows)
        rows = conn.execute(query, params).fetchall()
    if not rows:
        raise ValueError("No messages. Import a chat first with pamyat import.")
    return ollama_client.format_messages(rows)


def summarize_chat(
    settings: Settings,
    *,
    chat: str | None = None,
    last: int | None = None,
    model: str | None = None,
) -> dict[str, Any]:
    """Summarize a chat in Arabic with local Ollama."""
    chat = _clean(chat)
    chosen_model = _clean(model) or settings.ollama_model
    conn = connect(settings.db_path)
    try:
        lines = _format_chat(conn, chat, last)
    finally:
        conn.close()
    summary = ollama_client.summarize(lines, model=chosen_model, url=settings.ollama_url)
    return {"chat": chat or "*", "model": chosen_model, "summary": summary}


def extract_tasks(
    settings: Settings,
    *,
    chat: str | None = None,
    last: int | None = None,
    model: str | None = None,
) -> dict[str, Any]:
    """Extract commitments and promises from a chat with local Ollama."""
    chat = _clean(chat)
    chosen_model = _clean(model) or settings.ollama_model
    conn = connect(settings.db_path)
    try:
        lines = _format_chat(conn, chat, last)
    finally:
        conn.close()
    tasks = ollama_client.extract_tasks(lines, model=chosen_model, url=settings.ollama_url)
    return {"chat": chat or "*", "model": chosen_model, "tasks": tasks}


def build_server(settings: Settings) -> Any:
    """Create the MCP server with Память tools bound to ``settings``."""
    MCPServer, ToolError = _load_mcp()
    server = MCPServer("pamyat", instructions=SERVER_INSTRUCTIONS)
    embedders = EmbedderCache(settings)

    def run_tool(fn: Callable[..., Any], *args: Any, **kwargs: Any) -> Any:
        try:
            return fn(*args, **kwargs)
        except (ValueError, RuntimeError, OSError, sqlite3.Error) as exc:
            raise ToolError(str(exc)) from None

    @server.tool(name="search_chats")
    def _search_chats(
        query: str,
        mode: str = "hybrid",
        chat: str | None = None,
        sender: str | None = None,
        platform: str | None = None,
        since: str | None = None,
        until: str | None = None,
        limit: int = 10,
    ) -> dict[str, Any]:
        """Search imported chats for messages matching a natural-language query.

        Inline query syntax works too: from:NAME, chat:NAME, platform:NAME,
        since:YYYY-MM-DD, until:YYYY-MM-DD, "quoted phrases", and -word to
        exclude. Filters in the query must agree with the arguments.

        Args:
            query: Words or a question, in Arabic or English, with optional inline filters.
            mode: "hybrid" (default, keywords and semantics), "fts" (keywords
                only), or "semantic".
            chat: Only search inside this chat name, as shown by list_chats.
            sender: Only messages from this exact sender name.
            platform: Only messages from whatsapp, telegram, discord, signal,
                slack, or screenshot.
            since: Inclusive start date in YYYY-MM-DD format.
            until: Inclusive end date in YYYY-MM-DD format.
            limit: Maximum number of results, from 1 to 100.
        """
        return run_tool(
            search_messages,
            settings,
            query,
            mode=mode,
            chat=chat,
            sender=sender,
            platform=platform,
            since=since,
            until=until,
            limit=limit,
            embedder_factory=embedders.get,
        )

    @server.tool(name="list_chats")
    def _list_chats() -> dict[str, Any]:
        """List imported chats with platform, message count, and first/last timestamps."""
        return run_tool(list_chats, settings)

    @server.tool(name="chat_stats")
    def _chat_stats() -> dict[str, Any]:
        """Show database statistics: message, chat, and embedding counts."""
        return run_tool(chat_stats, settings)

    @server.tool(name="message_context")
    def _message_context(
        message_id: int,
        before: int = 2,
        after: int = 2,
    ) -> dict[str, Any]:
        """Show one message with the messages before and after it in the same chat.

        Use an id from a search_chats result to read the surrounding conversation.

        Args:
            message_id: Message id from a search_chats result.
            before: Number of earlier messages to include, from 0 to 50.
            after: Number of later messages to include, from 0 to 50.
        """
        return run_tool(message_context, settings, message_id, before=before, after=after)

    @server.tool(name="list_people")
    def _list_people(
        chat: str | None = None,
        platform: str | None = None,
        since: str | None = None,
        until: str | None = None,
        limit: int = PEOPLE_DEFAULT_LIMIT,
    ) -> dict[str, Any]:
        """List people in the archive with message counts, chats, and active dates.

        Args:
            chat: Only count messages from this chat name, as shown by list_chats.
            platform: Only count messages from whatsapp, telegram, discord,
                signal, slack, or screenshot.
            since: Inclusive start date in YYYY-MM-DD format.
            until: Inclusive end date in YYYY-MM-DD format.
            limit: Maximum number of people to return, from 1 to 500.
        """
        return run_tool(
            list_people,
            settings,
            chat=chat,
            platform=platform,
            since=since,
            until=until,
            limit=limit,
        )

    @server.tool(name="topic_timeline")
    def _topic_timeline(
        chat: str | None = None,
        platform: str | None = None,
        since: str | None = None,
        until: str | None = None,
        gap_hours: float = DEFAULT_GAP_HOURS,
        limit: int = DEFAULT_LIMIT,
    ) -> dict[str, Any]:
        """Group messages into a chronological topic timeline with keywords and participants.

        Each topic is a burst of messages in one chat separated by more than
        gap_hours of quiet. No model or network is needed.

        Args:
            chat: Only use messages from this chat name, as shown by list_chats.
            platform: Only use messages from whatsapp, telegram, discord,
                signal, slack, or screenshot.
            since: Inclusive start date in YYYY-MM-DD format.
            until: Inclusive end date in YYYY-MM-DD format.
            gap_hours: Quiet hours between messages before a new topic starts (default 6).
            limit: Maximum number of recent topics to return, from 1 to 200.
        """
        return run_tool(
            topic_timeline,
            settings,
            chat=chat,
            platform=platform,
            since=since,
            until=until,
            gap_hours=gap_hours,
            limit=limit,
        )

    @server.tool(name="summarize_chat")
    def _summarize_chat(
        chat: str | None = None,
        last: int | None = None,
        model: str | None = None,
    ) -> dict[str, Any]:
        """Summarize a chat in Arabic with local Ollama using fixed sections.

        Args:
            chat: Chat name to summarize; omit to summarize all imported chats.
            last: Only summarize the last N messages.
            model: Ollama model name; defaults to the configured model.
        """
        return run_tool(summarize_chat, settings, chat=chat, last=last, model=model)

    @server.tool(name="extract_tasks")
    def _extract_tasks(
        chat: str | None = None,
        last: int | None = None,
        model: str | None = None,
    ) -> dict[str, Any]:
        """Extract commitments and promises from a chat as tasks with who, what, and when.

        Uses local Ollama and returns a "tasks" list.

        Args:
            chat: Chat name to analyze; omit to analyze all imported chats.
            last: Only analyze the last N messages.
            model: Ollama model name; defaults to the configured model.
        """
        return run_tool(extract_tasks, settings, chat=chat, last=last, model=model)

    return server
