import csv
import io
import json

from typer.testing import CliRunner

from pamyat.cli import app

runner = CliRunner()


def test_cli_import_embed_search(tmp_path, monkeypatch):
    monkeypatch.setenv("PAMYAT_EMBED_BACKEND", "hash")
    chat = tmp_path / "chat.txt"
    chat.write_text(
        "15/01/2024, 09:12 - أحمد: اتفقنا على موعد السفر يوم الخميس\n"
        "15/01/2024, 09:15 - سارة: سأرسل التقرير مساءً\n",
        encoding="utf-8",
    )
    db = tmp_path / "p.db"

    result = runner.invoke(app, ["--db", str(db), "import", str(chat)])
    assert result.exit_code == 0, result.output
    assert "2" in result.output

    result = runner.invoke(app, ["--db", str(db), "embed"])
    assert result.exit_code == 0, result.output

    result = runner.invoke(app, ["--db", str(db), "search", "موعد السفر", "--json"])
    assert result.exit_code == 0, result.output
    data = json.loads(result.output)
    assert data["results"]
    assert "موعد السفر" in data["results"][0]["text"]
    assert data["warning"] is None

    result = runner.invoke(app, ["--db", str(db), "chats", "--json"])
    assert result.exit_code == 0, result.output
    chats = json.loads(result.output)
    assert chats[0]["messages"] == 2


def test_cli_search_rejects_unknown_mode(tmp_path):
    db = tmp_path / "p.db"
    result = runner.invoke(app, ["--db", str(db), "search", "test", "--mode", "magic"])
    assert result.exit_code == 1


def test_cli_search_prints_bracketed_text(tmp_path, monkeypatch):
    monkeypatch.setenv("PAMYAT_EMBED_BACKEND", "hash")
    chat = tmp_path / "chat.txt"
    chat.write_text(
        "15/01/2024, 09:12 - أحمد: [صورة] التقرير جاهز للمراجعة\n", encoding="utf-8"
    )
    db = tmp_path / "p.db"
    assert runner.invoke(app, ["--db", str(db), "import", str(chat)]).exit_code == 0
    result = runner.invoke(app, ["--db", str(db), "search", "التقرير", "--mode", "fts"])
    assert result.exit_code == 0, result.output
    assert "[صورة]" in result.output


def test_cli_demo(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("PAMYAT_EMBED_BACKEND", "hash")
    result = runner.invoke(app, ["demo"])
    assert result.exit_code == 0, result.output
    assert (tmp_path / "pamyat-demo.db").exists()
    assert "موعد السفر" in result.output
    assert "topics" in result.output


def test_cli_export_one_chat(tmp_path):
    chat = tmp_path / "chat.txt"
    chat.write_text(
        "15/01/2024, 09:15 - Sara: أتفقنا [details]\n"
        "15/01/2024, 09:12 - Ahmed: First message\n",
        encoding="utf-8",
    )
    other = tmp_path / "other.txt"
    other.write_text("15/01/2024, 09:11 - Ahmed: unrelated chat\n", encoding="utf-8")
    args = ["--db", str(tmp_path / "p.db")]
    for path, name in [(chat, "Team"), (other, "Other")]:
        result = runner.invoke(app, [*args, "import", str(path), "--chat", name])
        assert result.exit_code == 0, result.output

    result = runner.invoke(app, [*args, "export", "--chat", "Team", "--format", "json"])
    assert result.exit_code == 0, result.output
    report = json.loads(result.stdout)
    assert report["chat"] == "Team"
    assert [m["sender"] for m in report["messages"]] == ["Ahmed", "Sara"]
    assert report["messages"][1]["text"] == "أتفقنا [details]"
    assert report["messages"][0]["timestamp"] == "2024-01-15T09:12:00"
    assert report["messages"][0]["platform"] == "whatsapp"
    assert "source_file" not in report["messages"][0]

    for options in ([], ["--format", "md"]):
        result = runner.invoke(app, [*args, "export", "--chat", "Team", *options])
        assert result.exit_code == 0, result.output
        assert result.stdout.startswith("# Team\n")
        assert "Ahmed" in result.stdout and "Sara" in result.stdout
        assert "2024-01-15T09:12:00" in result.stdout
        assert result.stdout.index("First message") < result.stdout.index("أتفقنا [details]")
        assert "unrelated chat" not in result.stdout


def test_cli_export_errors_do_not_mix_with_exported_data(tmp_path):
    args = ["--db", str(tmp_path / "p.db"), "export"]
    for options, message in (
        (["--chat", "Missing", "--format", "json"], "No messages"),
        (["--chat", "Missing", "--format", "xml"], "Invalid value"),
        (["--chat", ""], "Chat name must not be empty"),
        ([], "Missing option"),
    ):
        result = runner.invoke(app, [*args, *options])
        assert result.exit_code != 0
        assert result.stdout == ""
        assert message in result.stderr


def test_cli_export_rejects_a_name_shared_by_two_platforms(tmp_path):
    whatsapp = tmp_path / "whatsapp.txt"
    whatsapp.write_text("15/01/2024, 09:12 - Ahmed: WhatsApp only\n", encoding="utf-8")
    telegram = tmp_path / "telegram.json"
    telegram.write_text(
        json.dumps({
            "messages": [{"from": "Sara", "date": "2024-01-15T09:15:00", "text": "Telegram only"}]
        }),
        encoding="utf-8",
    )
    args = ["--db", str(tmp_path / "p.db")]
    for path in (whatsapp, telegram):
        result = runner.invoke(app, [*args, "import", str(path), "--chat", "Team"])
        assert result.exit_code == 0, result.output

    result = runner.invoke(app, [*args, "export", "--chat", "Team", "--format", "json"])
    assert result.exit_code == 1
    assert result.stdout == ""
    assert "more than one platform" in result.stderr

    tg = runner.invoke(
        app,
        [*args, "export", "--chat", "Team", "--platform", "telegram", "--format", "json"],
    )
    assert tg.exit_code == 0, tg.output
    data = json.loads(tg.stdout)
    assert [m["text"] for m in data["messages"]] == ["Telegram only"]
    assert all(m["platform"] == "telegram" for m in data["messages"])

    bad = runner.invoke(
        app,
        [*args, "export", "--chat", "Team", "--platform", "sms", "--format", "json"],
    )
    assert bad.exit_code == 1
    assert bad.stdout == ""
    assert "Unknown platform" in bad.stderr

    missing = runner.invoke(
        app,
        [*args, "export", "--chat", "Team", "--platform", "whatsapp", "--format", "md"],
    )
    assert missing.exit_code == 0, missing.output
    assert "WhatsApp only" in missing.stdout
    assert "Telegram only" not in missing.stdout


def test_cli_export_markdown_escapes_markup_in_headings(tmp_path):
    chat = tmp_path / "chat.txt"
    chat.write_text(
        "15/01/2024, 09:12 - *Sara*: ## not a heading\n"
        "<b>raw</b>\n"
        "15/01/2024, 09:13 - Ahmed: plain text\n",
        encoding="utf-8",
    )
    args = ["--db", str(tmp_path / "p.db")]
    name = "*Team* <b>"
    result = runner.invoke(app, [*args, "import", str(chat), "--chat", name])
    assert result.exit_code == 0, result.output

    result = runner.invoke(app, [*args, "export", "--chat", f"  {name}  "])
    assert result.exit_code == 0, result.output
    assert result.stdout.startswith("# &#42;Team&#42; &#60;b&#62;\n")
    assert "## 2024-01-15T09:12:00 — &#42;Sara&#42;" in result.stdout
    assert "    ## not a heading" in result.stdout
    assert "    <b>raw</b>" in result.stdout
    assert "*Team*" not in result.stdout


def test_export_output_option_writes_file_and_skips_on_error(tmp_path):
    chat = tmp_path / "chat.txt"
    chat.write_text(
        "15/01/2024, 09:12 - Sara: Hello team\n"
        "15/01/2024, 09:13 - Ahmed: Hi Sara\n",
        encoding="utf-8",
    )
    args = ["--db", str(tmp_path / "p.db")]
    imported = runner.invoke(app, [*args, "import", str(chat), "--chat", "Team"])
    assert imported.exit_code == 0, imported.output

    md_out = tmp_path / "team.md"
    result = runner.invoke(
        app, [*args, "export", "--chat", "Team", "--format", "md", "--output", str(md_out)]
    )
    assert result.exit_code == 0, result.output
    assert md_out.is_file()
    assert "# Team" in md_out.read_text(encoding="utf-8")
    assert "# Team" not in result.stdout

    json_out = tmp_path / "team.json"
    result = runner.invoke(
        app, [*args, "export", "--chat", "Team", "--format", "json", "-o", str(json_out)]
    )
    assert result.exit_code == 0, result.output
    assert json_out.is_file()
    assert '"chat": "Team"' in json_out.read_text(encoding="utf-8")

    missing_out = tmp_path / "should_not_exist.json"
    bad = runner.invoke(
        app, [*args, "export", "--chat", "NoSuchChat", "--output", str(missing_out)]
    )
    assert bad.exit_code == 1
    assert not missing_out.exists()

    unwritable = tmp_path / "missing_dir" / "team.md"
    failed_write = runner.invoke(app, [*args, "export", "--chat", "Team", "-o", str(unwritable)])
    assert failed_write.exit_code == 1
    assert "Could not write to" in failed_write.stderr


def test_cli_export_csv_header_order_quoting_and_output(tmp_path):
    chat = tmp_path / "chat.txt"
    chat.write_text(
        '15/01/2024, 09:15 - Sara: Said "hello, team"\n'
        "line two of message\n"
        "15/01/2024, 09:12 - أحمد: أول رسالة، مع فاصلة, و \"اقتباس\"\n",
        encoding="utf-8",
    )
    telegram = tmp_path / "telegram.json"
    telegram.write_text(
        json.dumps(
            {
                "messages": [
                    {
                        "from": "Omar",
                        "date": "2024-01-15T10:00:00",
                        "text": "Telegram, \"quoted\"\nsecond line",
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    args = ["--db", str(tmp_path / "p.db")]
    assert runner.invoke(app, [*args, "import", str(chat), "--chat", "Team"]).exit_code == 0

    stdout_res = runner.invoke(app, [*args, "export", "--chat", "Team", "--format", "csv"])
    assert stdout_res.exit_code == 0, stdout_res.output
    parsed_stdout = list(csv.reader(io.StringIO(stdout_res.stdout)))
    assert parsed_stdout == [
        ["timestamp", "sender", "text"],
        ["2024-01-15T09:12:00", "أحمد", 'أول رسالة، مع فاصلة, و "اقتباس"'],
        ["2024-01-15T09:15:00", "Sara", 'Said "hello, team"\nline two of message'],
    ]

    csv_out = tmp_path / "team.csv"
    file_res = runner.invoke(
        app, [*args, "export", "--chat", "Team", "--format", "csv", "-o", str(csv_out)]
    )
    assert file_res.exit_code == 0, file_res.output
    assert csv_out.is_file()
    assert "Exported 2 messages" in file_res.stdout
    with csv_out.open("r", encoding="utf-8", newline="") as handle:
        parsed_file = list(csv.reader(handle))
    assert parsed_file == parsed_stdout
    assert csv_out.read_text(encoding="utf-8") == stdout_res.stdout

    # With a second platform sharing the chat name, --platform selects the right one.
    assert runner.invoke(app, [*args, "import", str(telegram), "--chat", "Team"]).exit_code == 0
    ambiguous = runner.invoke(app, [*args, "export", "--chat", "Team", "--format", "csv"])
    assert ambiguous.exit_code == 1
    assert ambiguous.stdout == ""
    assert "more than one platform" in ambiguous.stderr

    tg_res = runner.invoke(
        app,
        [*args, "export", "--chat", "Team", "--platform", "telegram", "--format", "csv"],
    )
    assert tg_res.exit_code == 0, tg_res.output
    assert list(csv.reader(io.StringIO(tg_res.stdout))) == [
        ["timestamp", "sender", "text"],
        ["2024-01-15T10:00:00", "Omar", 'Telegram, "quoted"\nsecond line'],
    ]


def test_cli_search_rejects_unknown_platform(tmp_path):
    args = ["--db", str(tmp_path / "p.db")]
    res = runner.invoke(app, [*args, "search", "hello", "--platform", "nope"])
    assert res.exit_code != 0
    assert "Unknown platform" in (res.stdout + res.stderr)


def test_cli_export_csv_sanitizes_formula_cells(tmp_path):
    chat = tmp_path / "chat.txt"
    chat.write_text(
        "15/01/2024, 09:12 - =cmd: =1+1\n"
        "15/01/2024, 09:15 - Sara: +sum(A1)\n"
        "15/01/2024, 09:16 - @evil: @mention\n",
        encoding="utf-8",
    )
    args = ["--db", str(tmp_path / "p.db")]
    assert runner.invoke(app, [*args, "import", str(chat), "--chat", "Team"]).exit_code == 0
    res = runner.invoke(app, [*args, "export", "--chat", "Team", "--format", "csv"])
    assert res.exit_code == 0, res.output
    rows = list(csv.reader(__import__("io").StringIO(res.stdout)))
    assert rows[1][1].startswith("'")
    assert rows[1][2].startswith("'")
    assert rows[2][2].startswith("'")
    assert rows[3][2].startswith("'")


def test_cli_export_date_range_all_formats(tmp_path):
    chat = tmp_path / "chat.txt"
    chat.write_text(
        "01/05/2024, 09:00 - Ahmed: travel early\n"
        "10/05/2024, 15:30 - Sara: travel middle\n"
        "20/05/2024, 18:00 - Omar: travel late\n",
        encoding="utf-8",
    )
    args = ["--db", str(tmp_path / "p.db")]
    assert runner.invoke(app, [*args, "import", str(chat), "--chat", "Team"]).exit_code == 0
    bounded = [
        *args, "export", "--chat", "Team",
        "--since", "2024-05-01", "--until", "2024-05-10",
    ]

    json_res = runner.invoke(app, [*bounded, "--format", "json"])
    assert json_res.exit_code == 0, json_res.output
    json_rows = json.loads(json_res.stdout)["messages"]
    assert [row["text"] for row in json_rows] == ["travel early", "travel middle"]

    csv_res = runner.invoke(app, [*bounded, "--format", "csv"])
    assert csv_res.exit_code == 0, csv_res.output
    assert list(csv.reader(io.StringIO(csv_res.stdout))) == [
        ["timestamp", "sender", "text"],
        ["2024-05-01T09:00:00", "Ahmed", "travel early"],
        ["2024-05-10T15:30:00", "Sara", "travel middle"],
    ]

    md_res = runner.invoke(app, [*bounded, "--format", "md"])
    assert md_res.exit_code == 0, md_res.output
    assert "travel early" in md_res.stdout and "travel middle" in md_res.stdout
    assert "travel late" not in md_res.stdout


def test_cli_export_date_validation_and_empty_range(tmp_path):
    chat = tmp_path / "chat.txt"
    chat.write_text("10/05/2024, 15:30 - Sara: travel middle\n", encoding="utf-8")
    args = ["--db", str(tmp_path / "p.db")]
    assert runner.invoke(app, [*args, "import", str(chat), "--chat", "Team"]).exit_code == 0

    bad_cases = (
        (["--since", "2024-99-99"], "Invalid --since"),
        (["--until", "not-a-date"], "Invalid --until"),
        (["--since", "2024-05-20", "--until", "2024-05-01"], "must not be after"),
    )
    for date_options, message in bad_cases:
        result = runner.invoke(app, [*args, "export", "--chat", "Team", *date_options])
        assert result.exit_code == 1
        assert result.stdout == ""
        assert message in result.stderr
        assert "Traceback" not in result.stderr

    output = tmp_path / "empty.json"
    empty = runner.invoke(
        app,
        [
            *args, "export", "--chat", "Team", "--format", "json",
            "--since", "2024-05-01", "--until", "2024-05-09",
            "--output", str(output),
        ],
    )
    assert empty.exit_code == 1
    assert empty.stdout == ""
    assert "No messages found in that date range" in empty.stderr
    assert not output.exists()


def test_cli_export_platform_with_date_range(tmp_path):
    whatsapp = tmp_path / "whatsapp.txt"
    whatsapp.write_text(
        "01/05/2024, 09:00 - Ahmed: wa early\n"
        "20/05/2024, 18:00 - Ahmed: wa late\n",
        encoding="utf-8",
    )
    telegram = tmp_path / "telegram.json"
    telegram.write_text(
        json.dumps({
            "messages": [
                {"from": "Sara", "date": "2024-05-05T09:00:00", "text": "tg early"},
                {"from": "Sara", "date": "2024-05-25T09:00:00", "text": "tg late"},
            ]
        }),
        encoding="utf-8",
    )
    args = ["--db", str(tmp_path / "p.db")]
    for path in (whatsapp, telegram):
        assert runner.invoke(app, [*args, "import", str(path), "--chat", "Team"]).exit_code == 0

    result = runner.invoke(
        app,
        [
            *args, "export", "--chat", "Team", "--platform", "telegram",
            "--since", "2024-05-01", "--until", "2024-05-10", "--format", "json",
        ],
    )
    assert result.exit_code == 0, result.output
    data = json.loads(result.stdout)
    assert [row["text"] for row in data["messages"]] == ["tg early"]
    assert all(row["platform"] == "telegram" for row in data["messages"])


def test_cli_search_date_range_and_validation(tmp_path, monkeypatch):
    monkeypatch.setenv("PAMYAT_EMBED_BACKEND", "hash")
    chat = tmp_path / "chat.txt"
    chat.write_text(
        "01/05/2024, 09:00 - Ahmed: travel early\n"
        "10/05/2024, 15:30 - Sara: travel middle\n"
        "20/05/2024, 18:00 - Omar: travel late\n",
        encoding="utf-8",
    )
    db = tmp_path / "p.db"
    assert runner.invoke(app, ["--db", str(db), "import", str(chat)]).exit_code == 0
    assert runner.invoke(app, ["--db", str(db), "embed"]).exit_code == 0

    res = runner.invoke(
        app,
        [
            "--db", str(db), "search", "travel",
            "--since", "2024-05-01", "--until", "2024-05-10", "--json",
        ],
    )
    assert res.exit_code == 0, res.output
    texts = {row["text"] for row in json.loads(res.output)["results"]}
    assert texts == {"travel early", "travel middle"}

    bad_date = runner.invoke(app, ["--db", str(db), "search", "travel", "--since", "2024-99-99"])
    assert bad_date.exit_code == 1
    assert "Invalid --since" in bad_date.output

    bad_range = runner.invoke(
        app,
        ["--db", str(db), "search", "travel", "--since", "2024-05-20", "--until", "2024-05-01"],
    )
    assert bad_range.exit_code == 1
    assert "must not be after" in bad_range.output


def test_cli_search_sender(tmp_path, monkeypatch):
    monkeypatch.setenv("PAMYAT_EMBED_BACKEND", "hash")
    chat = tmp_path / "chat.txt"
    chat.write_text(
        "01/05/2024, 09:00 - Ahmed: travel early\n"
        "10/05/2024, 15:30 - Sara: travel middle\n"
        "20/05/2024, 18:00 - Ahmed: travel late\n",
        encoding="utf-8",
    )
    args = ["--db", str(tmp_path / "p.db")]
    assert runner.invoke(app, [*args, "import", str(chat)]).exit_code == 0
    assert runner.invoke(app, [*args, "embed"]).exit_code == 0

    res = runner.invoke(
        app,
        [*args, "search", "travel", "--sender", "Ahmed", "--until", "2024-05-10", "--json"],
    )
    assert res.exit_code == 0, res.output
    assert [row["text"] for row in json.loads(res.output)["results"]] == ["travel early"]

    none = runner.invoke(app, [*args, "search", "travel", "--sender", "Omar"])
    assert none.exit_code == 0, none.output
    assert "No results." in none.output


def test_cli_topics_json_and_human_output(tmp_path):
    chat = tmp_path / "chat.txt"
    chat.write_text(
        "15/01/2024, 09:12 - أحمد: متى موعد السفر؟\n"
        "15/01/2024, 09:15 - سارة: موعد السفر يوم الخميس\n"
        "15/01/2024, 18:40 - أحمد: [bold]بخصوص المشروع[/bold] جاهز التقرير\n",
        encoding="utf-8",
    )
    db = tmp_path / "p.db"
    imported = runner.invoke(app, ["--db", str(db), "import", str(chat), "--chat", "رحلة العمل"])
    assert imported.exit_code == 0, imported.output

    json_res = runner.invoke(app, ["--db", str(db), "topics", "--json"])
    assert json_res.exit_code == 0, json_res.output
    payload = json.loads(json_res.stdout)
    assert payload["total"] == 2
    first, second = payload["topics"]
    assert first["platform"] == "whatsapp"
    assert first["chat_id"] == "رحلة العمل"
    assert first["start"] == "2024-01-15T09:12:00"
    assert first["end"] == "2024-01-15T09:15:00"
    assert first["messages"] == 2
    assert first["participants"] == ["أحمد", "سارة"]
    assert first["keywords"][:2] == ["موعد", "السفر"]
    assert first["first_sender"] == "أحمد"
    assert first["first_message"] == "متى موعد السفر؟"
    assert second["messages"] == 1
    assert second["start"] == "2024-01-15T18:40:00"
    assert second["first_message"] == "[bold]بخصوص المشروع[/bold] جاهز التقرير"

    human = runner.invoke(app, ["--db", str(db), "topics"])
    assert human.exit_code == 0, human.output
    assert "Timeline: 2 topics" in human.output
    assert "2024-01-15 09:12–09:15" in human.output
    assert "whatsapp / رحلة العمل · 2 messages" in human.output
    assert "Participants: أحمد, سارة" in human.output
    assert "Keywords: موعد, السفر" in human.output
    assert "First: أحمد: متى موعد السفر؟" in human.output
    assert "[bold]بخصوص المشروع[/bold] جاهز التقرير" in human.output


def test_cli_topics_options_and_empty_result(tmp_path):
    chat = tmp_path / "chat.txt"
    chat.write_text(
        "01/05/2024, 09:00 - Ahmed: alpha launch plan\n"
        "01/05/2024, 09:10 - Sara: alpha launch review\n"
        "10/05/2024, 09:00 - Ahmed: budget report ready\n",
        encoding="utf-8",
    )
    other = tmp_path / "other.json"
    other.write_text(
        json.dumps(
            {
                "messages": [
                    {
                        "from": "Omar",
                        "date": "2024-05-05T09:00:00",
                        "text": "telegram budget report",
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    args = ["--db", str(tmp_path / "p.db")]
    assert runner.invoke(app, [*args, "import", str(chat), "--chat", "Team"]).exit_code == 0
    assert runner.invoke(app, [*args, "import", str(other), "--chat", "Team"]).exit_code == 0

    platform_res = runner.invoke(
        app, [*args, "topics", "--chat", "Team", "--platform", "telegram", "--json"]
    )
    assert platform_res.exit_code == 0, platform_res.output
    assert json.loads(platform_res.stdout)["total"] == 1

    ranged = runner.invoke(
        app,
        [
            *args, "topics",
            "--chat", "Team", "--platform", "whatsapp",
            "--since", "2024-05-01", "--until", "2024-05-01", "--json",
        ],
    )
    assert ranged.exit_code == 0, ranged.output
    ranged_payload = json.loads(ranged.stdout)
    assert ranged_payload["total"] == 1
    assert ranged_payload["topics"][0]["messages"] == 2

    tight = runner.invoke(
        app, [*args, "topics", "--chat", "Team", "--gap", "0.1", "--json"]
    )
    assert tight.exit_code == 0, tight.output
    assert json.loads(tight.stdout)["total"] == 4

    limited = runner.invoke(app, [*args, "topics", "--limit", "2", "--json"])
    assert limited.exit_code == 0, limited.output
    limited_payload = json.loads(limited.stdout)
    assert limited_payload["total"] == 3
    assert [topic["start"][:10] for topic in limited_payload["topics"]] == [
        "2024-05-05",
        "2024-05-10",
    ]

    truncated = runner.invoke(app, [*args, "topics", "--limit", "2"])
    assert truncated.exit_code == 0, truncated.output
    assert "Timeline: 3 topics (showing the latest 2)" in truncated.output

    empty = runner.invoke(app, [*args, "topics", "--chat", "Missing"])
    assert empty.exit_code == 0, empty.output
    assert "No topics found." in empty.output

    empty_json = runner.invoke(app, [*args, "topics", "--chat", "Missing", "--json"])
    assert empty_json.exit_code == 0, empty_json.output
    assert json.loads(empty_json.stdout) == {"topics": [], "total": 0}


def test_cli_topics_validation_errors(tmp_path):
    args = ["--db", str(tmp_path / "p.db")]
    cases = (
        (["--since", "2024-99-99"], "Invalid --since"),
        (["--until", "not-a-date"], "Invalid --until"),
        (["--since", "2024-05-20", "--until", "2024-05-01"], "must not be after"),
        (["--gap", "0"], "gap must be greater than 0"),
        (["--gap", "-2"], "gap must be greater than 0"),
        (["--platform", "sms"], "Unknown platform"),
    )
    for options, message in cases:
        result = runner.invoke(app, [*args, "topics", *options])
        assert result.exit_code == 1, (options, result.output)
        assert message in result.output
        assert "Traceback" not in result.output

    too_many = runner.invoke(app, [*args, "topics", "--limit", "0"])
    assert too_many.exit_code != 0
