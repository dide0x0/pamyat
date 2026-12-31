import json
import os
import struct
import subprocess
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

import pytest
from typer.testing import CliRunner

from pamyat import ocr
from pamyat.cli import app
from pamyat.importers import detect_platform, iter_messages
from pamyat.importers.screenshot import (
    ScreenshotImporter,
    _parse_exif_datetime,
    format_whatsapp,
    resolve_timestamp,
)
from pamyat.index.indexer import index_file
from pamyat.models import Message
from pamyat.search.service import run_search
from pamyat.storage import connect

runner = CliRunner()

PNG_BYTES = b"\x89PNG\r\n\x1a\n" + b"fake-png-payload"
OCR_TEXT = "نص تجريبي من لقطة الشاشة"


class FakeEngine:
    name = "tesseract"

    def __init__(
        self,
        text: str = OCR_TEXT,
        version: str = "5.5.0",
        available: bool = True,
    ) -> None:
        self.text = text
        self._version = version
        self._available = available
        self.calls: list[tuple[Path, str]] = []

    def is_available(self) -> bool:
        return self._available

    def version(self) -> str:
        return self._version

    def extract(self, image: Path, lang: str) -> str:
        self.calls.append((image, lang))
        return self.text


def _image(path: Path, payload: bytes = PNG_BYTES) -> Path:
    path.write_bytes(payload)
    return path


def _jpeg_with_exif(
    dt: str = "2024:05:03 14:30:00", endian: str = "<"
) -> bytes:
    value = dt.encode("ascii") + b"\x00"
    ifd0 = (
        struct.pack(endian + "H", 1)
        + struct.pack(endian + "HHII", 0x8769, 4, 1, 26)
        + struct.pack(endian + "I", 0)
    )
    exif = (
        struct.pack(endian + "H", 1)
        + struct.pack(endian + "HHII", 0x9003, 2, len(value), 44)
        + struct.pack(endian + "I", 0)
    )
    tiff = (
        (b"II" if endian == "<" else b"MM")
        + struct.pack(endian + "H", 42)
        + struct.pack(endian + "I", 8)
        + ifd0
        + exif
        + value
    )
    payload = b"Exif\x00\x00" + tiff
    return b"\xff\xd8\xff\xe1" + struct.pack(">H", len(payload) + 2) + payload + b"\xff\xd9"


def test_detect_platform_recognizes_images():
    for name in ("shot.png", "shot.JPG", "shot.jpeg", "shot.webp", "shot.tif", "shot.tiff"):
        assert detect_platform(name) == "screenshot"


@pytest.mark.parametrize("endian", ["<", ">"])
def test_exif_datetime_original_parsed(endian):
    data = _jpeg_with_exif("2024:05:03 14:30:00", endian)
    assert _parse_exif_datetime(data) == datetime(2024, 5, 3, 14, 30)


def test_exif_parser_ignores_non_jpeg_and_corrupt_data(tmp_path):
    assert _parse_exif_datetime(PNG_BYTES) is None
    assert _parse_exif_datetime(b"") is None
    assert _parse_exif_datetime(b"\xff\xd8\xff\xe1\x00\x10short") is None
    broken = tmp_path / "broken.jpg"
    broken.write_bytes(b"\xff\xd8not-really-a-jpeg")
    assert resolve_timestamp(broken) == datetime.fromtimestamp(
        broken.stat().st_mtime
    ).replace(microsecond=0)


def test_exif_datetime_from_file_and_mtime_fallback(tmp_path):
    jpg = _image(tmp_path / "shot.jpg", _jpeg_with_exif())
    assert resolve_timestamp(jpg) == datetime(2024, 5, 3, 14, 30)

    png = _image(tmp_path / "shot.png")
    stamp = datetime(2024, 6, 1, 12, 0, 0).timestamp()
    os.utime(png, (stamp, stamp))
    resolved = resolve_timestamp(png)
    assert resolved == datetime.fromtimestamp(stamp).replace(microsecond=0)

    # An explicit day keeps the detected time of day.
    assert resolve_timestamp(jpg, datetime(2025, 1, 2).date()) == datetime(
        2025, 1, 2, 14, 30
    )


def test_screenshot_importer_builds_message_and_key(tmp_path):
    jpg = _image(tmp_path / "Team Chat.jpg", _jpeg_with_exif())
    engine = FakeEngine()
    messages = list(ScreenshotImporter(engine=engine).parse(jpg))
    assert len(messages) == 1
    message = messages[0]
    assert message.platform == "screenshot"
    assert message.chat_id == "Team Chat"
    assert message.sender == "OCR"
    assert message.timestamp == datetime(2024, 5, 3, 14, 30)
    assert message.text == OCR_TEXT
    assert message.fingerprint_key is not None
    assert "5.5.0" in message.fingerprint_key

    # Same chat and image with a newer engine version is a new fingerprint.
    upgraded = list(
        ScreenshotImporter(engine=FakeEngine(version="5.6.0")).parse(jpg)
    )[0]
    assert upgraded.fingerprint() != message.fingerprint()

    # Same image imported into a different chat is kept separately.
    other = list(
        ScreenshotImporter(engine=engine).parse(jpg, chat_id="Other")
    )[0]
    assert other.fingerprint() != message.fingerprint()


def test_fingerprint_key_ignores_timestamp_and_text_drift():
    when = datetime(2024, 5, 3, 14, 30)
    first = Message(
        "screenshot", "Chat", "OCR", when, "first text", fingerprint_key="img-1"
    )
    later = Message(
        "screenshot", "Chat", "OCR", datetime(2024, 5, 4, 9, 0), "edited", fingerprint_key="img-1"
    )
    assert first.fingerprint() == later.fingerprint()
    default = Message("whatsapp", "Chat", "OCR", when, "first text")
    assert default.fingerprint() != first.fingerprint()


def test_screenshot_importer_skips_empty_ocr_text(tmp_path):
    png = _image(tmp_path / "blank.png")
    assert list(ScreenshotImporter(engine=FakeEngine(text=" \n\t")).parse(png)) == []


def test_iter_messages_auto_and_explicit_screenshot(tmp_path, monkeypatch):
    png = _image(tmp_path / "shot.png")
    fake = FakeEngine()
    monkeypatch.setattr(ocr, "resolve_engine", lambda name="auto": fake)
    auto = list(iter_messages(png))
    explicit = list(iter_messages(png, platform="screenshot"))
    assert [m.platform for m in auto] == ["screenshot"]
    assert [m.text for m in explicit] == [OCR_TEXT]
    assert len(fake.calls) == 2


def test_validate_lang():
    assert ocr.validate_lang(" ARA+eng ") == "ara+eng"
    assert ocr.validate_lang("ara") == "ara"
    for bad in ("", "ara eng", "ara;rm", "-ara"):
        with pytest.raises(ValueError, match="Invalid OCR language"):
            ocr.validate_lang(bad)


def test_resolve_engine_auto_and_missing(monkeypatch):
    monkeypatch.setattr(ocr.shutil, "which", lambda name: r"C:\bin\tesseract.exe")
    engine = ocr.resolve_engine("auto")
    assert isinstance(engine, ocr.TesseractEngine)

    monkeypatch.setattr(ocr.shutil, "which", lambda name: None)
    with pytest.raises(ocr.OcrUnavailableError, match="Tesseract is not installed"):
        ocr.resolve_engine("auto")

    with pytest.raises(ValueError, match="Unknown OCR engine"):
        ocr.resolve_engine("magic")


def test_tesseract_engine_runs_local_binary(tmp_path, monkeypatch):
    binary = tmp_path / "tesseract"
    binary.write_text("", encoding="utf-8")
    image = _image(tmp_path / "shot.png")
    commands: list[list[str]] = []

    def fake_run(command, **kwargs):
        commands.append(command)
        assert kwargs["timeout"] > 0
        if "--version" in command:
            return SimpleNamespace(
                returncode=0, stdout="tesseract 5.5.0\n leptonica-1.84.1\n", stderr=""
            )
        return SimpleNamespace(
            returncode=0, stdout="  سطر أول  \r\nسطر ثانٍ\r\n", stderr=""
        )

    monkeypatch.setattr(ocr.subprocess, "run", fake_run)
    engine = ocr.TesseractEngine(binary=str(binary))
    assert engine.is_available()
    assert engine.version() == "5.5.0"
    result = ocr.run_ocr(image, engine=engine, lang="ara+eng")
    assert result.text == "سطر أول\nسطر ثانٍ"
    assert result.engine == "tesseract"
    assert result.engine_version == "5.5.0"
    assert result.lang == "ara+eng"
    assert commands[-1] == [
        str(binary),
        str(image),
        "stdout",
        "-l",
        "ara+eng",
        "--psm",
        "6",
    ]


def test_tesseract_engine_failure_and_timeout_are_readable(tmp_path, monkeypatch):
    binary = tmp_path / "tesseract"
    binary.write_text("", encoding="utf-8")
    image = _image(tmp_path / "shot.png")
    engine = ocr.TesseractEngine(binary=str(binary))

    def failing_run(command, **kwargs):
        if "--version" in command:
            return SimpleNamespace(returncode=0, stdout="tesseract 5.5.0", stderr="")
        return SimpleNamespace(
            returncode=1,
            stdout="",
            stderr="Error opening data file ara.traineddata\n",
        )

    monkeypatch.setattr(ocr.subprocess, "run", failing_run)
    with pytest.raises(ocr.OcrError, match="ara.traineddata"):
        engine.extract(image, "ara")

    def timeout_run(command, **kwargs):
        if "--version" in command:
            return SimpleNamespace(returncode=0, stdout="tesseract 5.5.0", stderr="")
        raise subprocess.TimeoutExpired(command, kwargs["timeout"])

    monkeypatch.setattr(ocr.subprocess, "run", timeout_run)
    with pytest.raises(ocr.OcrError, match="timed out"):
        engine.extract(image, "ara")


def test_run_ocr_cache_key_includes_lang_and_version(tmp_path):
    conn = connect(tmp_path / "p.db")
    try:
        image = _image(tmp_path / "shot.png")
        fake = FakeEngine()
        first = ocr.run_ocr(image, engine=fake, conn=conn)
        assert first.cached is False and len(fake.calls) == 1
        second = ocr.run_ocr(image, engine=fake, conn=conn)
        assert second.cached is True and second.text == OCR_TEXT
        assert len(fake.calls) == 1

        other_lang = ocr.run_ocr(image, engine=fake, lang="ara+eng", conn=conn)
        assert other_lang.cached is False and len(fake.calls) == 2

        upgraded = ocr.run_ocr(
            image, engine=FakeEngine(version="5.6.0"), conn=conn
        )
        assert upgraded.cached is False and upgraded.engine_version == "5.6.0"
        rows = conn.execute("SELECT COUNT(*) FROM ocr_cache").fetchone()[0]
        assert rows == 3
    finally:
        conn.close()


def test_run_ocr_requires_available_engine(tmp_path):
    image = _image(tmp_path / "shot.png")
    with pytest.raises(ocr.OcrUnavailableError):
        ocr.run_ocr(image, engine=FakeEngine(available=False))


def test_index_file_imports_screenshot_once_and_is_searchable(tmp_path):
    conn = connect(tmp_path / "p.db")
    try:
        image = _image(tmp_path / "Trip.png")
        fake = FakeEngine()
        first = index_file(conn, image, ocr_engine=fake)
        assert (first.imported, first.duplicates) == (1, 0)
        second = index_file(conn, image, ocr_engine=fake)
        assert (second.imported, second.duplicates) == (0, 1)
        assert len(fake.calls) == 1  # second run came from ocr_cache

        row = conn.execute("SELECT * FROM messages").fetchone()
        assert row["platform"] == "screenshot"
        assert row["chat_id"] == "Trip"
        assert row["sender"] == "OCR"
        assert row["text"] == OCR_TEXT
        assert row["source_file"].endswith("Trip.png")

        results = run_search(conn, "لقطة", k=5, mode="fts")
        assert [hit.message["platform"] for hit in results.hits] == ["screenshot"]
    finally:
        conn.close()


def test_whatsapp_format_roundtrips_through_whatsapp_importer(tmp_path):
    timestamp = datetime(2024, 5, 3, 14, 30)
    rendered = format_whatsapp("أحمد: موعد السفر الخميس\nالساعة العاشرة", timestamp)
    assert rendered.startswith("[03/05/2024, 14:30] OCR: أحمد: موعد السفر الخميس\n")
    path = tmp_path / "ocr-chat.txt"
    path.write_text(rendered, encoding="utf-8")

    messages = list(iter_messages(path))
    assert len(messages) == 1
    assert messages[0].platform == "whatsapp"
    assert messages[0].sender == "OCR"
    assert messages[0].timestamp == timestamp
    assert messages[0].text == "أحمد: موعد السفر الخميس\nالساعة العاشرة"


def test_cli_ocr_text_json_and_cache(tmp_path, monkeypatch):
    image = _image(tmp_path / "shot.png")
    fake = FakeEngine()
    monkeypatch.setattr(ocr, "resolve_engine", lambda name="auto": fake)
    args = ["--db", str(tmp_path / "p.db"), "ocr", str(image)]

    plain = runner.invoke(app, args)
    assert plain.exit_code == 0, plain.output
    assert OCR_TEXT in plain.output

    as_json = runner.invoke(app, [*args, "--json"])
    assert as_json.exit_code == 0, as_json.output
    payload = json.loads(as_json.stdout)
    assert payload["text"] == OCR_TEXT
    assert payload["engine"] == "tesseract"
    assert payload["engine_version"] == "5.5.0"
    assert payload["lang"] == "ara"
    assert payload["format"] == "text"
    assert payload["cached"] is True
    assert len(fake.calls) == 1


def test_cli_ocr_whatsapp_format_with_date(tmp_path, monkeypatch):
    image = _image(tmp_path / "shot.png")
    stamp = datetime(2024, 5, 3, 14, 30).timestamp()
    os.utime(image, (stamp, stamp))
    fake = FakeEngine(text="السطر الأول\nالسطر الثاني")
    monkeypatch.setattr(ocr, "resolve_engine", lambda name="auto": fake)

    result = runner.invoke(
        app,
        [
            "--db",
            str(tmp_path / "p.db"),
            "ocr",
            str(image),
            "--format",
            "whatsapp",
            "--date",
            "2026-01-02",
        ],
    )
    assert result.exit_code == 0, result.output
    first_line = result.stdout.splitlines()[0]
    assert first_line.startswith("[02/01/2026, ")
    assert "] OCR: السطر الأول" in first_line
    chat = tmp_path / "chat.txt"
    chat.write_text(result.stdout, encoding="utf-8")
    messages = list(iter_messages(chat))
    assert len(messages) == 1
    assert messages[0].sender == "OCR"
    assert messages[0].text == "السطر الأول\nالسطر الثاني"


def test_cli_ocr_rejects_bad_options_before_running_engine(tmp_path):
    image = _image(tmp_path / "shot.png")
    db = str(tmp_path / "p.db")
    cases = (
        (["--format", "pdf"], "Unknown OCR output format"),
        (["--lang", "ara eng"], "Invalid OCR language"),
        (["--lang", ""], "Invalid OCR language"),
        (["--date", "2024-13-40"], "Invalid date"),
        (["--engine", "magic"], "Unknown OCR engine"),
    )
    for extra, expected in cases:
        result = runner.invoke(app, ["--db", db, "ocr", str(image), *extra])
        assert result.exit_code == 1, extra
        assert expected in result.output
        assert "Traceback" not in result.output


def test_cli_ocr_missing_engine_shows_install_hint(tmp_path, monkeypatch):
    image = _image(tmp_path / "shot.png")

    def unavailable(name="auto"):
        raise ocr.OcrUnavailableError(ocr.TESSERACT_INSTALL_HINT)

    monkeypatch.setattr(ocr, "resolve_engine", unavailable)
    result = runner.invoke(app, ["--db", str(tmp_path / "p.db"), "ocr", str(image)])
    assert result.exit_code == 1
    assert "Tesseract is not installed" in result.output
    assert "Traceback" not in result.output


def test_cli_import_screenshot_search_and_dedupe(tmp_path, monkeypatch):
    image = _image(tmp_path / "shot.png")
    fake = FakeEngine()
    monkeypatch.setattr(ocr, "resolve_engine", lambda name="auto": fake)
    monkeypatch.setenv("PAMYAT_EMBED_BACKEND", "hash")
    db = ["--db", str(tmp_path / "p.db")]

    first = runner.invoke(app, [*db, "import", str(image)])
    assert first.exit_code == 0, first.output
    assert "1 new" in first.output
    again = runner.invoke(app, [*db, "import", str(image)])
    assert again.exit_code == 0, again.output
    assert "0 new, 1 duplicate" in again.output

    found = runner.invoke(
        app,
        [
            *db,
            "search",
            "لقطة",
            "--mode",
            "fts",
            "--platform",
            "screenshot",
            "--json",
        ],
    )
    assert found.exit_code == 0, found.output
    results = json.loads(found.stdout)["results"]
    assert len(results) == 1
    assert results[0]["platform"] == "screenshot"
    assert results[0]["sender"] == "OCR"
    assert results[0]["text"] == OCR_TEXT

    chats = runner.invoke(app, [*db, "chats", "--json"])
    assert chats.exit_code == 0, chats.output
    assert json.loads(chats.stdout)[0]["platform"] == "screenshot"


def test_cli_import_folder_with_screenshot_and_chat(tmp_path, monkeypatch):
    folder = tmp_path / "exports"
    folder.mkdir()
    _image(folder / "shot.png")
    (folder / "chat.txt").write_text(
        "15/01/2024, 09:12 - أحمد: مرحبا\n", encoding="utf-8"
    )
    fake = FakeEngine(text="موعد الاجتماع يوم الخميس")
    monkeypatch.setattr(ocr, "resolve_engine", lambda name="auto": fake)
    db = ["--db", str(tmp_path / "p.db")]

    result = runner.invoke(app, [*db, "import", str(folder)])
    assert result.exit_code == 0, result.output
    assert "2 new messages" in result.output
    assert "shot.png" in result.output


def test_cli_import_screenshot_without_engine_fails_cleanly(tmp_path, monkeypatch):
    image = _image(tmp_path / "shot.png")

    def unavailable(name="auto"):
        raise ocr.OcrUnavailableError(ocr.TESSERACT_INSTALL_HINT)

    monkeypatch.setattr(ocr, "resolve_engine", unavailable)
    result = runner.invoke(app, ["--db", str(tmp_path / "p.db"), "import", str(image)])
    assert result.exit_code == 1
    assert "Could not read shot.png" in result.output
    assert "Tesseract is not installed" in result.output
    assert "Traceback" not in result.output


def test_cli_doctor_reports_ocr_status(tmp_path, monkeypatch):
    def no_ollama(*args, **kwargs):
        raise RuntimeError("ollama offline")

    monkeypatch.setattr("pamyat.cli.httpx.get", no_ollama)
    monkeypatch.setattr(
        ocr,
        "engine_status",
        lambda: (False, "Tesseract not found (optional; needed for screenshot OCR)"),
    )
    result = runner.invoke(app, ["--db", str(tmp_path / "p.db"), "doctor"])
    assert result.exit_code == 0, result.output
    assert "OCR (Tesseract)" in result.output
    assert "Tesseract not found" in result.output
