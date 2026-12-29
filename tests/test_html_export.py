import pytest
from typer.testing import CliRunner

from pamyat.cli import app
from pamyat.html_export import looks_rtl, render_chat_html

runner = CliRunner()


def _rows():
    return [
        {
            "platform": "whatsapp",
            "chat_id": "فريق العمل",
            "sender": "أحمد",
            "timestamp": "2024-05-01T09:12:00",
            "text": "مرحبا <script>alert('x')</script>\nسطر ثانٍ & \"اقتباس\"",
        },
        {
            "platform": "whatsapp",
            "chat_id": "فريق العمل",
            "sender": "Sara",
            "timestamp": "2024-05-01T09:15:00",
            "text": "English line",
        },
    ]


def test_render_html_arabic_is_rtl_and_escapes_everything():
    html = render_chat_html("فريق <العمل>", _rows())

    assert html.startswith("<!DOCTYPE html>\n")
    assert '<html lang="ar" dir="rtl">' in html
    assert "<title>فريق &lt;العمل&gt; — Память</title>" in html
    assert '<h1 dir="auto">فريق &lt;العمل&gt;</h1>' in html
    assert "2 messages" in html
    assert "2024-05-01T09:12:00" in html
    assert "2024-05-01T09:15:00" in html
    assert "whatsapp" in html
    assert '<time class="time" datetime="2024-05-01T09:12:00">2024-05-01 09:12:00</time>' in html
    assert "&lt;script&gt;alert(&#x27;x&#x27;)&lt;/script&gt;" in html
    assert "<script" not in html.lower()
    assert "&amp; &quot;اقتباس&quot;" in html
    assert "مرحبا &lt;script&gt;" in html
    assert "\nسطر ثانٍ" in html
    assert html.count('<div class="text" dir="auto">') == 2
    assert "http://" not in html and "https://" not in html
    assert "<link" not in html
    assert "src=" not in html


def test_render_html_english_is_ltr_and_single_message_wording():
    rows = [
        {
            "platform": "telegram",
            "chat_id": "Team",
            "sender": "Ahmed",
            "timestamp": "2024-05-01T09:12:00",
            "text": "plain text",
        }
    ]
    html = render_chat_html("Team", rows)
    assert '<html lang="en" dir="ltr">' in html
    assert "1 message · 2024-05-01T09:12:00 → 2024-05-01T09:12:00 · telegram" in html
    assert "1 messages" not in html

    # An English chat with an Arabic message stays LTR overall, but text blocks
    # keep dir="auto" so the Arabic lines still render right to left.
    mixed = render_chat_html(
        "Team",
        [
            {
                "platform": "whatsapp",
                "chat_id": "Team",
                "sender": "Ahmed",
                "timestamp": "2024-05-01T09:12:00",
                "text": "short Arabic: سلام",
            }
        ],
    )
    assert '<html lang="en" dir="ltr">' in mixed
    assert 'dir="auto"' in mixed


def test_render_html_rejects_empty_rows_and_rtl_detection():
    with pytest.raises(ValueError, match="No messages"):
        render_chat_html("Team", [])
    assert looks_rtl("فريق", _rows())
    english_only = [
        {
            "platform": "whatsapp",
            "chat_id": "Team",
            "sender": "Ahmed",
            "timestamp": "2024-05-01T09:12:00",
            "text": "hello",
        }
    ]
    assert not looks_rtl("Team", english_only)


def test_cli_export_html_stdout_and_file(tmp_path):
    chat = tmp_path / "chat.txt"
    chat.write_text(
        "15/01/2024, 09:12 - أحمد: أول رسالة <b>مهمة</b>\n"
        "15/01/2024, 09:15 - سارة: second line\n",
        encoding="utf-8",
    )
    args = ["--db", str(tmp_path / "p.db")]
    imported = runner.invoke(app, [*args, "import", str(chat), "--chat", "فريق العمل"])
    assert imported.exit_code == 0, imported.output

    result = runner.invoke(
        app, [*args, "export", "--chat", "فريق العمل", "--format", "html"]
    )
    assert result.exit_code == 0, result.output
    assert '<html lang="ar" dir="rtl">' in result.stdout
    assert "&lt;b&gt;مهمة&lt;/b&gt;" in result.stdout
    assert "<b>مهمة</b>" not in result.stdout
    assert "أول رسالة" in result.stdout
    assert "second line" in result.stdout
    assert result.stdout.index("أول رسالة") < result.stdout.index("second line")

    out = tmp_path / "team.html"
    file_res = runner.invoke(
        app,
        [
            *args,
            "export",
            "--chat",
            "فريق العمل",
            "--format",
            "html",
            "-o",
            str(out),
        ],
    )
    assert file_res.exit_code == 0, file_res.output
    assert out.is_file()
    assert file_res.stdout.strip() == f"Exported 2 messages to {out}"
    assert out.read_text(encoding="utf-8") == result.stdout

    missing = tmp_path / "missing.html"
    bad = runner.invoke(
        app,
        [*args, "export", "--chat", "Missing", "--format", "html", "-o", str(missing)],
    )
    assert bad.exit_code == 1
    assert bad.stdout == ""
    assert "No messages" in bad.stderr
    assert not missing.exists()
