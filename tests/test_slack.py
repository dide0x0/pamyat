import json
from datetime import datetime

import pytest
from typer.testing import CliRunner

from pamyat.cli import app
from pamyat.importers import detect_platform, iter_messages

runner = CliRunner()


def _write(path, content):
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(content, str):
        path.write_text(content, encoding="utf-8")
    else:
        path.write_text(json.dumps(content, ensure_ascii=False), encoding="utf-8")


def _workspace(tmp_path):
    workspace = tmp_path / "slack-export"
    _write(
        workspace / "users.json",
        [
            {"id": "U1", "name": "ahmed", "profile": {"display_name": "Ahmed"}},
            {"id": "U2", "name": "sara", "real_name": "Sara Ali"},
        ],
    )
    _write(
        workspace / "channels.json",
        [{"id": "C1", "name": "general"}, {"id": "C2", "name": "random"}],
    )
    _write(
        workspace / "general" / "2024-05-01.json",
        [
            {
                "type": "message",
                "user": "U1",
                "text": "Hello <@U2> &amp; welcome to <#C1|general>",
                "ts": "1714557600.000100",
            },
            {
                "type": "message",
                "subtype": "channel_join",
                "user": "U2",
                "text": "<@U2> joined the channel",
                "ts": "1714557610.000000",
            },
            {
                "type": "message",
                "subtype": "thread_broadcast",
                "user": "U1",
                "text": "Thread reply <https://example.com|Example>",
                "ts": "1714557620.000000",
                "thread_ts": "1714557600.000100",
            },
            {
                "type": "message",
                "user": "U2",
                "text": "hidden message",
                "hidden": True,
                "ts": "1714557630.000000",
            },
            {
                "type": "message",
                "user": "U2",
                "text": "<!here> ping <!date^123^{date}|May 1> <mailto:a@b.com>",
                "ts": "1714557640.000000",
            },
        ],
    )
    _write(
        workspace / "general" / "2024-05-02.json",
        [
            {
                "type": "message",
                "subtype": "bot_message",
                "bot_id": "B1",
                "username": "buildbot",
                "text": "Build green",
                "ts": "1714644000.000000",
            }
        ],
    )
    _write(
        workspace / "random" / "2024-05-01.json",
        [
            {
                "type": "message",
                "user": "U2",
                "text": "Random note",
                "ts": "1714557700.000000",
            }
        ],
    )
    return workspace


def test_detect_slack_workspace_channel_and_daily_file(tmp_path):
    workspace = _workspace(tmp_path)
    assert detect_platform(workspace) == "slack"
    assert detect_platform(workspace / "general") == "slack"
    assert detect_platform(workspace / "general" / "2024-05-01.json") == "slack"


def test_slack_workspace_import_cleans_mentions_and_skips_noise(tmp_path):
    workspace = _workspace(tmp_path)
    messages = list(iter_messages(workspace))

    assert [(m.chat_id, m.sender, m.text) for m in messages] == [
        ("general", "Ahmed", "Hello @Sara Ali & welcome to #general"),
        (
            "general",
            "Ahmed",
            "Thread reply Example (https://example.com)",
        ),
        ("general", "Sara Ali", "@here ping May 1 a@b.com"),
        ("general", "buildbot", "Build green"),
        ("random", "Sara Ali", "Random note"),
    ]
    assert all(m.platform == "slack" for m in messages)
    assert messages[0].timestamp == datetime(2024, 5, 1, 10, 0, 0)
    assert messages[1].timestamp == datetime(2024, 5, 1, 10, 0, 20)
    assert messages[2].timestamp == datetime(2024, 5, 1, 10, 0, 40)
    assert messages[3].timestamp == datetime(2024, 5, 2, 10, 0, 0)
    assert messages[4].timestamp == datetime(2024, 5, 1, 10, 1, 40)


def test_slack_channel_folder_and_single_file_parse(tmp_path):
    workspace = _workspace(tmp_path)

    channel_messages = list(iter_messages(workspace / "general"))
    assert len(channel_messages) == 4
    assert {m.chat_id for m in channel_messages} == {"general"}

    single = list(iter_messages(workspace / "general" / "2024-05-01.json"))
    assert [m.text for m in single] == [
        "Hello @Sara Ali & welcome to #general",
        "Thread reply Example (https://example.com)",
        "@here ping May 1 a@b.com",
    ]
    assert {m.chat_id for m in single} == {"general"}

    custom = list(
        iter_messages(workspace / "general" / "2024-05-02.json", chat_id="Custom")
    )
    assert [m.chat_id for m in custom] == ["Custom"]


def test_slack_cleaning_fallback_names_and_bots(tmp_path):
    workspace = tmp_path / "workspace"
    _write(workspace / "users.json", [{"id": "U1", "name": "mona"}])
    _write(
        workspace / "ops" / "2024-05-01.json",
        [
            {
                "type": "message",
                "user": "U9",
                "text": (
                    "Hi <@U9|mystery> <@U8> <#C9|ops> <#C8> "
                    "<https://example.org> <https://example.org|Docs> "
                    "a &lt; b &amp; c"
                ),
                "ts": "1714557600.000000",
            },
            {
                "type": "message",
                "bot_id": "B7",
                "subtype": "bot_message",
                "text": "bot without username",
                "ts": "1714557601.000000",
            },
            {"type": "message", "user": "U1", "text": "", "ts": "1714557602.000000"},
            {"type": "message", "user": "U1", "text": "no ts"},
            {"type": "message", "user": "U1", "text": "bad ts", "ts": "oops"},
            {"type": "message", "user": "U1", "text": "join", "subtype": "channel_join"},
            {"type": "message", "subtype": "tombstone", "text": "removed"},
            {"type": "not_message", "user": "U1", "text": "ignored", "ts": "1714557603"},
            "not an object",
        ],
    )
    _write(workspace / "ops" / "2024-05-02.json", "{broken json")
    _write(workspace / "ops" / "2024-05-03.json", {"not": "a list"})

    messages = list(iter_messages(workspace))
    assert [(m.sender, m.text) for m in messages] == [
        (
            "U9",
            "Hi @mystery @U8 #ops #C8 https://example.org Docs (https://example.org) "
            "a < b & c",
        ),
        ("B7", "bot without username"),
    ]


def test_slack_missing_directory_raises(tmp_path):
    with pytest.raises(FileNotFoundError, match="File not found"):
        list(iter_messages(tmp_path / "missing"))


def test_cli_import_folder_with_slack_workspace_and_whatsapp(tmp_path):
    exports = tmp_path / "exports"
    workspace = _workspace(exports)
    (exports / "chat.txt").write_text(
        "15/01/2024, 09:00 - Ahmed: hello from WhatsApp\n", encoding="utf-8"
    )

    args = ["--db", str(tmp_path / "p.db")]
    result = runner.invoke(app, [*args, "import", str(exports)])
    assert result.exit_code == 0, result.output
    assert "slack-export/" in result.output
    assert "chat.txt:" in result.output
    assert "Total: 6 new messages, 0 duplicates" in result.output

    chats_res = runner.invoke(app, [*args, "chats", "--json"])
    assert chats_res.exit_code == 0, chats_res.output
    chats = {
        (row["platform"], row["chat_id"]): row["messages"]
        for row in json.loads(chats_res.stdout)
    }
    assert chats == {
        ("slack", "general"): 4,
        ("slack", "random"): 1,
        ("whatsapp", "chat"): 1,
    }

    again = runner.invoke(app, [*args, "import", str(exports)])
    assert again.exit_code == 0, again.output
    assert "Total: 0 new messages, 6 duplicates" in again.output

    search_res = runner.invoke(
        app,
        [*args, "search", "build platform:slack", "--mode", "fts", "--json"],
    )
    assert search_res.exit_code == 0, search_res.output
    results = json.loads(search_res.stdout)["results"]
    assert [row["text"] for row in results] == ["Build green"]
    assert results[0]["platform"] == "slack"
    assert results[0]["chat_id"] == "general"

    single_db = ["--db", str(tmp_path / "single.db")]
    single = runner.invoke(
        app,
        [*single_db, "import", str(workspace / "general" / "2024-05-01.json")],
    )
    assert single.exit_code == 0, single.output
    assert "3 new" in single.output
    single_chats = json.loads(
        runner.invoke(app, [*single_db, "chats", "--json"]).stdout
    )
    assert [(row["platform"], row["chat_id"], row["messages"]) for row in single_chats] == [
        ("slack", "general", 3)
    ]


def test_cli_import_empty_folder_fails_cleanly(tmp_path):
    empty = tmp_path / "empty"
    empty.mkdir()
    (empty / "notes.pdf").write_text("not a chat", encoding="utf-8")
    result = runner.invoke(app, ["--db", str(tmp_path / "p.db"), "import", str(empty)])
    assert result.exit_code == 1
    assert "No supported chat export files found" in result.output
    assert "Traceback" not in result.output


def test_slack_attachment_fallback_becomes_message(tmp_path):
    workspace = tmp_path / "workspace"
    workspace.mkdir(parents=True, exist_ok=True)
    (workspace / "users.json").write_text("[]", encoding="utf-8")
    (workspace / "general").mkdir(parents=True, exist_ok=True)
    import json

    (workspace / "general" / "2024-05-01.json").write_text(
        json.dumps(
            [
                {
                    "type": "message",
                    "user": "U1",
                    "text": "",
                    "ts": "1714557600.000000",
                    "attachments": [{"fallback": "Shared a file: report.pdf"}],
                    "files": [{"name": "report.pdf"}],
                }
            ]
        ),
        encoding="utf-8",
    )
    from pamyat.importers import iter_messages

    messages = list(iter_messages(workspace))
    assert len(messages) == 1
    assert "Shared a file: report.pdf" in messages[0].text
    assert "report.pdf" in messages[0].text


def test_slack_file_only_message_uses_file_name(tmp_path):
    workspace = tmp_path / "workspace"
    workspace.mkdir(parents=True, exist_ok=True)
    (workspace / "users.json").write_text("[]", encoding="utf-8")
    (workspace / "general").mkdir(parents=True, exist_ok=True)
    (workspace / "general" / "2024-05-01.json").write_text(
        json.dumps(
            [
                {
                    "type": "message",
                    "user": "U1",
                    "text": "   ",
                    "ts": "1714557600.000000",
                    "files": [{"title": "Budget", "name": "budget.xlsx"}],
                }
            ]
        ),
        encoding="utf-8",
    )
    from pamyat.importers import iter_messages

    messages = list(iter_messages(workspace))
    assert len(messages) == 1
    assert messages[0].text == "Budget"


def test_slack_block_text_fallback(tmp_path):
    workspace = tmp_path / "workspace"
    workspace.mkdir(parents=True, exist_ok=True)
    (workspace / "users.json").write_text("[]", encoding="utf-8")
    (workspace / "general").mkdir(parents=True, exist_ok=True)
    (workspace / "general" / "2024-05-01.json").write_text(
        json.dumps(
            [
                {
                    "type": "message",
                    "user": "U1",
                    "text": "",
                    "ts": "1714561200.000000",
                    "blocks": [
                        {
                            "type": "section",
                            "text": {"type": "mrkdwn", "text": "Deployed *v2*"},
                        }
                    ],
                }
            ]
        ),
        encoding="utf-8",
    )
    from pamyat.importers import iter_messages

    messages = list(iter_messages(workspace))
    assert len(messages) == 1
    assert messages[0].text == "Deployed *v2*"


def test_slack_message_changed_imports_edited_text(tmp_path):
    workspace = tmp_path / "workspace"
    workspace.mkdir(parents=True, exist_ok=True)
    (workspace / "users.json").write_text("[]", encoding="utf-8")
    (workspace / "general").mkdir(parents=True, exist_ok=True)
    import json

    (workspace / "general" / "2024-05-01.json").write_text(
        json.dumps(
            [
                {
                    "type": "message",
                    "subtype": "message_changed",
                    "hidden": True,
                    "ts": "1714557600.000000",
                    "message": {
                        "type": "message",
                        "user": "U1",
                        "text": "Edited body",
                        "ts": "1714557600.000000",
                    },
                }
            ]
        ),
        encoding="utf-8",
    )
    from pamyat.importers import iter_messages

    messages = list(iter_messages(workspace))
    assert len(messages) == 1
    assert messages[0].text == "Edited body"
