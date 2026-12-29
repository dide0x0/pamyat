import json
from datetime import datetime

from typer.testing import CliRunner

from pamyat.cli import app
from pamyat.importers import detect_platform, iter_messages

runner = CliRunner()

SAMPLE_HTML = """<!DOCTYPE html>
<html>
<head><meta charset="utf-8"><title>Work Chat</title></head>
<body>
<div class="page_wrap">
 <div class="history">
  <div class="message service" id="message1">
   <div class="body details">Mona joined Telegram</div>
  </div>
  <div class="message default clearfix" id="message2">
   <div class="body">
    <div class="pull_right date details" title="01.05.2024 10:30:00">10:30</div>
    <div class="from_name">Mona</div>
    <div class="text">hello &amp; welcome<br>second line</div>
   </div>
  </div>
  <div class="message default clearfix joined" id="message3">
   <div class="body">
    <div class="pull_right date details" title="01.05.2024 10:31:00">10:31</div>
    <div class="text">following up</div>
   </div>
  </div>
  <div class="message default clearfix joined" id="message4">
   <div class="body">
    <div class="text">no date, should be skipped</div>
   </div>
  </div>
  <div class="message default clearfix" id="message5">
   <div class="body">
    <div class="pull_right date details" title="01/05/2024 10:33">10:33</div>
    <div class="from_name">Ali &amp; Co</div>
    <div class="text">&lt;خطة&gt; الرحلة<br>اليوم</div>
   </div>
  </div>
 </div>
</div>
</body>
</html>
"""


def test_telegram_html_export(tmp_path):
    path = tmp_path / "messages.html"
    path.write_text(SAMPLE_HTML, encoding="utf-8")

    assert detect_platform(path) == "telegram"
    messages = list(iter_messages(path))
    assert len(messages) == 3
    assert all(m.platform == "telegram" for m in messages)
    assert all(m.chat_id == "Work Chat" for m in messages)

    assert messages[0].sender == "Mona"
    assert messages[0].timestamp == datetime(2024, 5, 1, 10, 30)
    assert messages[0].text == "hello & welcome\nsecond line"

    # A joined message without from_name reuses the last sender.
    assert messages[1].sender == "Mona"
    assert messages[1].timestamp == datetime(2024, 5, 1, 10, 31)
    assert messages[1].text == "following up"

    # Entities are unescaped and alternative date formats are accepted.
    assert messages[2].sender == "Ali & Co"
    assert messages[2].timestamp == datetime(2024, 5, 1, 10, 33)
    assert messages[2].text == "<خطة> الرحلة\nاليوم"


def test_telegram_html_detected_without_extension(tmp_path):
    path = tmp_path / "export"
    path.write_text(SAMPLE_HTML, encoding="utf-8")
    assert detect_platform(path) == "telegram"
    assert len(list(iter_messages(path))) == 3


def test_cli_imports_and_searches_telegram_html(tmp_path):
    path = tmp_path / "messages.html"
    path.write_text(SAMPLE_HTML, encoding="utf-8")
    db = tmp_path / "p.db"

    result = runner.invoke(app, ["--db", str(db), "import", str(path)])
    assert result.exit_code == 0, result.output

    result = runner.invoke(app, ["--db", str(db), "search", "الرحلة", "--mode", "fts", "--json"])
    assert result.exit_code == 0, result.output
    data = json.loads(result.output)
    assert data["results"]
    assert data["results"][0]["chat_id"] == "Work Chat"
    assert "الرحلة" in data["results"][0]["text"]
