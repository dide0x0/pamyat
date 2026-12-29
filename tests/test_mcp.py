import asyncio
import json
import os
import sys
from pathlib import Path

import pytest

from pamyat.config import Settings
from pamyat.index.embedder import make_embedder
from pamyat.index.indexer import embed_pending, index_file
from pamyat.mcp_server import (
    TOOL_NAMES,
    EmbedderCache,
    build_server,
    chat_stats,
    extract_tasks,
    list_chats,
    list_people,
    message_context,
    search_messages,
    summarize_chat,
    topic_timeline,
)
from pamyat.storage import connect
from pamyat.summarize import ollama_client

CHAT_TEXT = (
    "01/05/2024, 09:00 - Ahmed: travel early\n"
    "10/05/2024, 15:30 - Sara: travel middle\n"
    "20/05/2024, 18:00 - Ahmed: travel late\n"
)


@pytest.fixture
def settings(tmp_path, monkeypatch):
    monkeypatch.setenv("PAMYAT_EMBED_BACKEND", "hash")
    config = Settings.from_env(tmp_path / "mcp.db")
    chat = tmp_path / "chat.txt"
    chat.write_text(CHAT_TEXT, encoding="utf-8")
    conn = connect(config.db_path)
    try:
        index_file(conn, chat, platform="whatsapp", chat_id="Team")
        embed_pending(conn, make_embedder(config))
    finally:
        conn.close()
    return config


def test_mcp_search_messages_matches_cli_json_shape(settings):
    payload = search_messages(settings, "travel", sender=" Ahmed ")
    assert payload["query"] == "travel"
    assert payload["mode"] == "hybrid"
    assert payload["warning"] is None
    assert {row["text"] for row in payload["results"]} == {"travel early", "travel late"}
    row = payload["results"][0]
    assert set(row) == {
        "id",
        "rank",
        "score",
        "platform",
        "chat_id",
        "sender",
        "timestamp",
        "text",
    }
    assert row["chat_id"] == "Team"
    assert row["platform"] == "whatsapp"
    assert row["sender"] == "Ahmed"


def test_mcp_search_messages_filters_and_validation(settings):
    fts = search_messages(
        settings,
        "travel",
        mode="fts",
        chat="Team",
        since="2024-05-10",
        until="2024-05-20",
    )
    assert {row["text"] for row in fts["results"]} == {"travel middle", "travel late"}

    semantic = search_messages(settings, "travel", mode="semantic", sender="Sara")
    assert [row["text"] for row in semantic["results"]] == ["travel middle"]

    empty = search_messages(settings, "travel", sender="Omar")
    assert empty["results"] == []

    with pytest.raises(ValueError, match="must not be empty"):
        search_messages(settings, "   ")
    with pytest.raises(ValueError, match="limit"):
        search_messages(settings, "travel", limit=0)
    with pytest.raises(ValueError, match="Invalid --since"):
        search_messages(settings, "travel", since="2024-99-99")
    with pytest.raises(ValueError, match="must not be after"):
        search_messages(settings, "travel", since="2024-05-20", until="2024-05-01")
    with pytest.raises(ValueError, match="Unknown search mode"):
        search_messages(settings, "travel", mode="magic")


def test_mcp_search_inline_syntax_and_platform(settings):
    inline = search_messages(settings, "travel from:Ahmed since:2024-05-10")
    assert [row["text"] for row in inline["results"]] == ["travel late"]

    excluded = search_messages(settings, "travel -late", mode="fts")
    assert {row["text"] for row in excluded["results"]} == {"travel early", "travel middle"}

    by_platform = search_messages(settings, "travel platform:whatsapp", mode="fts")
    assert len(by_platform["results"]) == 3

    only_sara = search_messages(settings, "from:Sara", mode="fts")
    assert [row["text"] for row in only_sara["results"]] == ["travel middle"]
    assert only_sara["warning"] is None

    with pytest.raises(ValueError, match="Sender is given twice"):
        search_messages(settings, "travel from:Ahmed", sender="Sara")
    with pytest.raises(ValueError, match="Unknown platform"):
        search_messages(settings, "travel", platform="fax")
    with pytest.raises(ValueError, match="Unknown platform"):
        search_messages(settings, "travel platform:fax")
    with pytest.raises(ValueError, match="Unclosed quote"):
        search_messages(settings, 'travel "late')


def test_mcp_message_context_and_people(settings):
    found = search_messages(settings, "travel middle", mode="fts")
    target_id = found["results"][0]["id"]

    payload = message_context(settings, target_id, before=1, after=1)
    assert payload["platform"] == "whatsapp"
    assert payload["chat_id"] == "Team"
    assert payload["message"]["text"] == "travel middle"
    assert [item["text"] for item in payload["before"]] == ["travel early"]
    assert [item["text"] for item in payload["after"]] == ["travel late"]

    with pytest.raises(ValueError, match="not found"):
        message_context(settings, target_id + 999)
    with pytest.raises(ValueError, match="between 0 and"):
        message_context(settings, target_id, before=51)

    people = list_people(settings)
    assert people["total"] == 2
    assert [person["sender"] for person in people["people"]] == ["Ahmed", "Sara"]
    assert people["people"][0] == {
        "sender": "Ahmed",
        "messages": 2,
        "chats": 1,
        "platforms": ["whatsapp"],
        "first_at": "2024-05-01T09:00:00",
        "last_at": "2024-05-20T18:00:00",
    }
    filtered = list_people(settings, chat=" Team ", since="2024-05-02")
    assert [(p["sender"], p["messages"]) for p in filtered["people"]] == [
        ("Ahmed", 1),
        ("Sara", 1),
    ]
    assert list_people(settings, chat="Missing") == {"total": 0, "people": []}

    with pytest.raises(ValueError, match="Unknown platform"):
        list_people(settings, platform="sms")
    with pytest.raises(ValueError, match="Invalid --since"):
        list_people(settings, since="2024-99-99")
    with pytest.raises(ValueError, match="limit"):
        list_people(settings, limit=0)


def test_mcp_list_chats_and_stats(settings):
    assert list_chats(settings) == {
        "chats": [
            {
                "platform": "whatsapp",
                "chat_id": "Team",
                "messages": 3,
                "first_at": "2024-05-01T09:00:00",
                "last_at": "2024-05-20T18:00:00",
            }
        ]
    }
    data = chat_stats(settings)
    assert data["messages"] == 3
    assert data["chats"] == 1
    assert data["embedded"] == 3
    assert isinstance(data["sqlite_vec"], bool)
    assert data["db"] == str(settings.db_path)


def test_mcp_topic_timeline_shape_filters_and_validation(settings):
    payload = topic_timeline(settings)
    assert payload["total"] == 3
    assert [topic["start"][:10] for topic in payload["topics"]] == [
        "2024-05-01",
        "2024-05-10",
        "2024-05-20",
    ]
    first = payload["topics"][0]
    assert set(first) == {
        "platform",
        "chat_id",
        "start",
        "end",
        "messages",
        "participants",
        "keywords",
        "first_sender",
        "first_message",
    }
    assert first["platform"] == "whatsapp"
    assert first["chat_id"] == "Team"
    assert first["messages"] == 1
    assert first["participants"] == ["Ahmed"]
    assert first["first_message"] == "travel early"

    filtered = topic_timeline(
        settings, chat=" Team ", since="2024-05-10", until="2024-05-20"
    )
    assert filtered["total"] == 2
    assert [topic["first_message"] for topic in filtered["topics"]] == [
        "travel middle",
        "travel late",
    ]
    assert topic_timeline(settings, chat="Missing") == {"topics": [], "total": 0}

    with pytest.raises(ValueError, match="Invalid --since"):
        topic_timeline(settings, since="2024-99-99")
    with pytest.raises(ValueError, match="must not be after"):
        topic_timeline(settings, since="2024-05-20", until="2024-05-01")
    with pytest.raises(ValueError, match="Unknown platform"):
        topic_timeline(settings, platform="sms")
    with pytest.raises(ValueError, match="gap"):
        topic_timeline(settings, gap_hours=0)
    with pytest.raises(ValueError, match="limit"):
        topic_timeline(settings, limit=201)


def test_mcp_summarize_and_extract_tasks(settings, monkeypatch):
    calls = {}

    def fake_summarize(lines, model, url):
        calls["summarize"] = (lines, model, url)
        return "ملخص"

    def fake_extract(lines, model, url):
        calls["tasks"] = (lines, model, url)
        return [{"who": "أحمد", "what": "السفر", "when": "الخميس"}]

    monkeypatch.setattr(ollama_client, "summarize", fake_summarize)
    monkeypatch.setattr(ollama_client, "extract_tasks", fake_extract)

    result = summarize_chat(settings, chat=" Team ", last=2)
    assert result == {
        "chat": "Team",
        "model": settings.ollama_model,
        "summary": "ملخص",
    }
    lines, model, url = calls["summarize"]
    assert len(lines) == 2
    assert lines[0].endswith("travel middle")
    assert lines[1].endswith("travel late")
    assert model == settings.ollama_model
    assert url == settings.ollama_url

    tasks = extract_tasks(settings, chat="Team", model="custom:1b")
    assert tasks == {
        "chat": "Team",
        "model": "custom:1b",
        "tasks": [{"who": "أحمد", "what": "السفر", "when": "الخميس"}],
    }
    assert len(calls["tasks"][0]) == 3
    assert calls["tasks"][1] == "custom:1b"

    with pytest.raises(ValueError, match="last"):
        summarize_chat(settings, chat="Team", last=0)
    with pytest.raises(ValueError, match="No messages"):
        extract_tasks(settings, chat="Missing")


def test_mcp_summarize_rejects_empty_database(tmp_path):
    config = Settings.from_env(tmp_path / "empty.db")
    with pytest.raises(ValueError, match="No messages"):
        summarize_chat(config)


def test_mcp_search_reports_missing_embedding_model(settings, monkeypatch):
    def broken(settings):
        raise RuntimeError("fastembed is not installed")

    monkeypatch.setattr("pamyat.mcp_server.make_embedder", broken)
    with pytest.raises(RuntimeError, match="Could not load the embedding model: fastembed"):
        search_messages(settings, "travel", mode="semantic")


def test_mcp_filter_only_search_skips_embedding_model(settings, monkeypatch):
    def broken(settings):
        raise RuntimeError("fastembed is not installed")

    monkeypatch.setattr("pamyat.mcp_server.make_embedder", broken)
    payload = search_messages(settings, "from:Sara")
    assert payload["warning"] is None
    assert [row["text"] for row in payload["results"]] == ["travel middle"]


def test_embedder_cache_reuses_one_instance(settings):
    cache = EmbedderCache(settings)
    first = cache.get()
    assert cache.get() is first
    assert first.name == "hash"


def test_cli_mcp_command_reports_missing_sdk(tmp_path, monkeypatch):
    from typer.testing import CliRunner

    from pamyat.cli import app

    def missing(settings):
        raise RuntimeError(
            "MCP support is not installed. Install it with: pip install 'pamyat[mcp]'"
        )

    monkeypatch.setattr("pamyat.cli.build_server", missing)
    result = CliRunner().invoke(app, ["--db", str(tmp_path / "p.db"), "mcp"])
    assert result.exit_code == 1
    assert "pamyat[mcp]" in result.output
    assert "Traceback" not in result.output


def _is_error(result) -> bool:
    return bool(getattr(result, "is_error", getattr(result, "isError", False)))


def test_mcp_server_registers_expected_tools(settings):
    pytest.importorskip("mcp")
    server = build_server(settings)

    async def list_names():
        tools = await server.list_tools()
        return {tool.name for tool in tools}

    assert asyncio.run(list_names()) == set(TOOL_NAMES)


def test_mcp_stdio_server_end_to_end(settings):
    pytest.importorskip("mcp")
    from mcp import ClientSession
    from mcp.client.stdio import StdioServerParameters, stdio_client

    root = Path(__file__).resolve().parents[1]
    env = dict(os.environ)
    env["PYTHONPATH"] = str(root / "src") + os.pathsep + env.get("PYTHONPATH", "")
    env["PAMYAT_EMBED_BACKEND"] = "hash"
    params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "pamyat", "--db", str(settings.db_path), "mcp"],
        env=env,
        cwd=str(root),
    )

    async def scenario():
        async with stdio_client(params) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                tools = await session.list_tools()
                assert {tool.name for tool in tools.tools} == set(TOOL_NAMES)

                result = await session.call_tool(
                    "search_chats", {"query": "travel", "sender": "Ahmed"}
                )
                assert not _is_error(result)
                payload = json.loads(result.content[0].text)
                assert {row["text"] for row in payload["results"]} == {
                    "travel early",
                    "travel late",
                }

                target_id = payload["results"][0]["id"]
                context = await session.call_tool(
                    "message_context", {"message_id": target_id, "before": 0, "after": 1}
                )
                assert not _is_error(context)
                context_payload = json.loads(context.content[0].text)
                assert context_payload["message"]["id"] == target_id

                people = await session.call_tool("list_people", {"chat": "Team"})
                assert not _is_error(people)
                people_payload = json.loads(people.content[0].text)
                assert people_payload["total"] == 2
                assert people_payload["people"][0]["sender"] == "Ahmed"

                chats = await session.call_tool("list_chats", {})
                assert not _is_error(chats)
                assert json.loads(chats.content[0].text)["chats"][0]["chat_id"] == "Team"

                timeline = await session.call_tool("topic_timeline", {"chat": "Team"})
                assert not _is_error(timeline)
                timeline_payload = json.loads(timeline.content[0].text)
                assert timeline_payload["total"] == 3
                assert timeline_payload["topics"][0]["first_message"] == "travel early"

                bad = await session.call_tool(
                    "search_chats", {"query": "travel", "since": "2024-99-99"}
                )
                assert _is_error(bad)
                assert "Invalid --since date" in bad.content[0].text

    asyncio.run(asyncio.wait_for(scenario(), timeout=60))
