import json

from typer.testing import CliRunner

from pamyat.cli import app

runner = CliRunner()

TELEGRAM = {
    "messages": [
        {"from": "Ahmed", "date": "2024-06-01T09:00:00", "text": "work travel plan"},
        {"from": "Omar", "date": "2024-06-02T09:00:00", "text": "work budget"},
        {"from": "Omar", "date": "2024-06-03T09:00:00", "text": "work travel late"},
    ]
}


def _import_sample(tmp_path):
    whatsapp = tmp_path / "chat.txt"
    whatsapp.write_text(
        "01/05/2024, 09:00 - Ahmed: travel early\n"
        "10/05/2024, 15:30 - Sara: travel middle\n"
        "20/05/2024, 18:00 - Ahmed: travel late weekend\n",
        encoding="utf-8",
    )
    telegram = tmp_path / "telegram.json"
    telegram.write_text(json.dumps(TELEGRAM), encoding="utf-8")
    args = ["--db", str(tmp_path / "p.db")]
    first = runner.invoke(app, [*args, "import", str(whatsapp), "--chat", "Trip"])
    assert first.exit_code == 0, first.output
    second = runner.invoke(app, [*args, "import", str(telegram), "--chat", "Work"])
    assert second.exit_code == 0, second.output
    return args


def _json(result):
    assert result.exit_code == 0, result.output
    return json.loads(result.stdout)


def test_cli_context_json_human_and_errors(tmp_path):
    chat = tmp_path / "chat.txt"
    chat.write_text(
        "01/05/2024, 09:00 - Ahmed: first\n"
        "01/05/2024, 09:01 - Sara: second\n"
        "01/05/2024, 09:02 - Ahmed: third target\n"
        "01/05/2024, 09:03 - Sara: fourth\n"
        "01/05/2024, 09:04 - Ahmed: fifth\n",
        encoding="utf-8",
    )
    args = ["--db", str(tmp_path / "p.db")]
    assert runner.invoke(app, [*args, "import", str(chat), "--chat", "Team"]).exit_code == 0

    found = _json(runner.invoke(app, [*args, "search", "target", "--mode", "fts", "--json"]))
    target_id = found["results"][0]["id"]

    payload = _json(runner.invoke(app, [*args, "context", str(target_id), "--json"]))
    assert payload["platform"] == "whatsapp"
    assert payload["chat_id"] == "Team"
    assert payload["message"]["text"] == "third target"
    assert [item["text"] for item in payload["before"]] == ["first", "second"]
    assert [item["text"] for item in payload["after"]] == ["fourth", "fifth"]

    narrow = _json(
        runner.invoke(
            app, [*args, "context", str(target_id), "--before", "1", "--after", "1", "--json"]
        )
    )
    assert [item["text"] for item in narrow["before"]] == ["second"]
    assert [item["text"] for item in narrow["after"]] == ["fourth"]

    human = runner.invoke(app, [*args, "context", str(target_id), "--before", "1", "--after", "1"])
    assert human.exit_code == 0, human.output
    assert "Chat: whatsapp / Team" in human.output
    assert "→" in human.output
    assert "third target" in human.output
    assert "second" in human.output and "fourth" in human.output
    assert "first" not in human.output and "fifth" not in human.output

    search_human = runner.invoke(app, [*args, "search", "target", "--mode", "fts"])
    assert search_human.exit_code == 0, search_human.output
    assert f"#{target_id}" in search_human.output

    missing = runner.invoke(app, [*args, "context", "999999"])
    assert missing.exit_code == 1
    assert "Message 999999 not found." in missing.output
    assert "Traceback" not in missing.output

    too_wide = runner.invoke(app, [*args, "context", str(target_id), "--before", "51"])
    assert too_wide.exit_code != 0
    negative = runner.invoke(app, [*args, "context", str(target_id), "--after", "-1"])
    assert negative.exit_code != 0
    zero = runner.invoke(app, [*args, "context", "0"])
    assert zero.exit_code != 0


def test_cli_people_json_filters_and_human_output(tmp_path):
    args = _import_sample(tmp_path)

    payload = _json(runner.invoke(app, [*args, "people", "--json"]))
    assert payload["total"] == 3
    assert [person["sender"] for person in payload["people"]] == ["Ahmed", "Omar", "Sara"]
    ahmed = payload["people"][0]
    assert ahmed == {
        "sender": "Ahmed",
        "messages": 3,
        "chats": 2,
        "platforms": ["telegram", "whatsapp"],
        "first_at": "2024-05-01T09:00:00",
        "last_at": "2024-06-01T09:00:00",
    }

    work = _json(runner.invoke(app, [*args, "people", "--chat", "Work", "--json"]))
    assert work["total"] == 2
    assert [(p["sender"], p["messages"], p["platforms"]) for p in work["people"]] == [
        ("Omar", 2, ["telegram"]),
        ("Ahmed", 1, ["telegram"]),
    ]

    telegram = _json(runner.invoke(app, [*args, "people", "--platform", "telegram", "--json"]))
    assert telegram == work

    ranged = _json(
        runner.invoke(
            app,
            [
                *args,
                "people",
                "--since",
                "2024-05-02",
                "--until",
                "2024-06-30",
                "--json",
            ],
        )
    )
    by_sender = {person["sender"]: person["messages"] for person in ranged["people"]}
    assert by_sender == {"Ahmed": 2, "Omar": 2, "Sara": 1}

    limited = _json(runner.invoke(app, [*args, "people", "--limit", "1", "--json"]))
    assert limited["total"] == 3
    assert [person["sender"] for person in limited["people"]] == ["Ahmed"]

    human = runner.invoke(app, [*args, "people", "--limit", "1"])
    assert human.exit_code == 0, human.output
    assert "People: 3 (showing the top 1)" in human.output
    assert "Ahmed" in human.output

    empty = runner.invoke(app, [*args, "people", "--chat", "Missing"])
    assert empty.exit_code == 0, empty.output
    assert "No people found." in empty.output
    empty_json = _json(runner.invoke(app, [*args, "people", "--chat", "Missing", "--json"]))
    assert empty_json == {"total": 0, "people": []}


def test_cli_people_validation_errors(tmp_path):
    args = ["--db", str(tmp_path / "p.db")]
    cases = (
        (["--platform", "sms"], "Unknown platform"),
        (["--since", "2024-99-99"], "Invalid --since"),
        (["--until", "not-a-date"], "Invalid --until"),
        (["--since", "2024-06-01", "--until", "2024-05-01"], "must not be after"),
    )
    for options, message in cases:
        result = runner.invoke(app, [*args, "people", *options])
        assert result.exit_code == 1, (options, result.output)
        assert message in result.output
        assert "Traceback" not in result.output

    okay_empty = runner.invoke(app, [*args, "people", "--json"])
    assert okay_empty.exit_code == 0, okay_empty.output
    assert json.loads(okay_empty.stdout) == {"total": 0, "people": []}


def test_filter_only_search_skips_embedding_model(tmp_path, monkeypatch):
    args = _import_sample(tmp_path)

    def broken(settings):
        raise RuntimeError("model unavailable")

    monkeypatch.setattr("pamyat.cli.make_embedder", broken)
    result = runner.invoke(app, [*args, "search", "from:Sara", "--json"])
    assert result.exit_code == 0, result.output
    payload = json.loads(result.stdout)
    assert payload["warning"] is None
    assert [row["text"] for row in payload["results"]] == ["travel middle"]

    failed = runner.invoke(app, [*args, "search", "travel", "--json"])
    assert failed.exit_code == 1
    assert "Could not load the embedding model: model unavailable" in failed.output


def test_cli_search_inline_syntax_platform_and_errors(tmp_path, monkeypatch):
    monkeypatch.setenv("PAMYAT_EMBED_BACKEND", "hash")
    args = _import_sample(tmp_path)
    assert runner.invoke(app, [*args, "embed"]).exit_code == 0

    inline = _json(
        runner.invoke(
            app,
            [
                *args,
                "search",
                "travel from:Ahmed platform:whatsapp -early",
                "--mode",
                "fts",
                "--json",
            ],
        )
    )
    assert inline["warning"] is None
    assert [row["text"] for row in inline["results"]] == ["travel late weekend"]

    agree = _json(
        runner.invoke(
            app,
            [
                *args,
                "search",
                "travel platform:whatsapp",
                "--platform",
                "whatsapp",
                "--mode",
                "fts",
                "--json",
            ],
        )
    )
    assert {row["text"] for row in agree["results"]} == {
        "travel early",
        "travel middle",
        "travel late weekend",
    }

    telegram = _json(
        runner.invoke(
            app,
            [*args, "search", "travel", "--platform", "telegram", "--mode", "fts", "--json"],
        )
    )
    assert {row["text"] for row in telegram["results"]} == {
        "work travel plan",
        "work travel late",
    }
    assert all(row["platform"] == "telegram" for row in telegram["results"])

    filter_only = _json(
        runner.invoke(app, [*args, "search", "from:Sara", "--mode", "fts", "--json"])
    )
    assert filter_only["warning"] is None
    assert [row["text"] for row in filter_only["results"]] == ["travel middle"]

    human = runner.invoke(
        app, [*args, "search", "travel from:Ahmed", "--mode", "fts"]
    )
    assert human.exit_code == 0, human.output
    assert "Ahmed" in human.output
    assert "#" in human.output
    assert "Sara" not in human.output

    errors = (
        (["search", "travel from:Ahmed", "--sender", "Sara"], "Sender is given twice"),
        (
            ["search", "travel platform:telegram", "--platform", "whatsapp"],
            "Platform is given twice",
        ),
        (["search", "travel platform:fax"], "Unknown platform"),
        (["search", "travel", "--platform", "fax"], "Unknown platform"),
        (["search", 'travel "unclosed'], "Unclosed quote"),
        (["search", "travel -from:Ahmed"], "cannot be negated"),
        (["search", "travel since:2024-99-99"], "Invalid date"),
    )
    for command, message in errors:
        result = runner.invoke(app, [*args, *command])
        assert result.exit_code == 1, (command, result.output)
        assert message in result.output
        assert "Traceback" not in result.output
