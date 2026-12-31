"""Shared importer helpers."""

from __future__ import annotations

import json
import re
from abc import ABC, abstractmethod
from collections.abc import Iterator
from pathlib import Path

from ..models import Message
from ..ocr import IMAGE_SUFFIXES

_ENCODINGS = ("utf-8-sig", "utf-8", "cp1252", "cp1256", "latin-1")
_DAILY_JSON_RE = re.compile(r"^\d{4}-\d{2}-\d{2}\.json$")
_SLACK_META_FILES = ("users.json", "channels.json", "groups.json")


class BaseImporter(ABC):
    platform: str

    @abstractmethod
    def parse(self, path: Path, chat_id: str | None = None) -> Iterator[Message]:
        """Yield messages from one exported file."""


def read_text_auto(path: Path | str) -> str:
    """Read an export with the first encoding that decodes it fully."""
    data = Path(path).read_bytes()
    for encoding in _ENCODINGS:
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="replace")


def looks_like_slack_dir(path: Path | str) -> bool:
    """Return True when *path* looks like a Slack export folder."""
    path = Path(path)
    if not path.is_dir():
        return False
    try:
        entries = list(path.iterdir())
    except OSError:
        return False
    names = {entry.name.lower() for entry in entries}
    if any(name in names for name in _SLACK_META_FILES):
        return True
    if any(entry.is_file() and _DAILY_JSON_RE.match(entry.name) for entry in entries):
        return True
    for entry in entries:
        if not entry.is_dir():
            continue
        try:
            if any(
                child.is_file() and _DAILY_JSON_RE.match(child.name)
                for child in entry.iterdir()
            ):
                return True
        except OSError:
            continue
    return False


def _looks_like_slack_messages(data: object) -> bool:
    if not isinstance(data, list):
        return False
    for item in data[:20]:
        if (
            isinstance(item, dict)
            and "ts" in item
            and "date" not in item
            and ("user" in item or "subtype" in item or "bot_id" in item)
        ):
            return True
    return False


def _detect_json_platform(path: Path) -> str:
    try:
        data = json.loads(read_text_auto(path))
    except (ValueError, OSError):
        return "telegram"
    if isinstance(data, dict) and isinstance(data.get("channel"), dict) and "messages" in data:
        return "discord"
    if _looks_like_slack_messages(data):
        return "slack"
    return "telegram"


_SIGNAL_HEADER_RE = re.compile(r"^\[\d{4}-\d{2}-\d{2},\s*\d{2}:\d{2}:\d{2}\]\s+")


def _detect_txt_platform(path: Path) -> str:
    try:
        text = read_text_auto(path)
    except OSError:
        return "whatsapp"
    for raw_line in text.splitlines()[:20]:
        line = raw_line.strip()
        if not line:
            continue
        if _SIGNAL_HEADER_RE.match(line):
            return "signal"
    return "whatsapp"


def detect_platform(path: Path | str) -> str:
    """Guess the platform from the path extension and content."""
    path = Path(path)
    if path.is_dir():
        if looks_like_slack_dir(path):
            return "slack"
        raise ValueError(
            f"Unsupported directory: {path.name}. Import chat export files directly, "
            "or point to a Slack export folder."
        )
    suffix = path.suffix.lower()
    if suffix in IMAGE_SUFFIXES:
        return "screenshot"
    if suffix in (".html", ".htm"):
        return "telegram"
    if suffix == ".json":
        return _detect_json_platform(path)
    if suffix == ".txt":
        return _detect_txt_platform(path)
    try:
        raw = read_text_auto(path)
    except OSError:
        return "whatsapp"
    stripped = raw.lstrip().lower()
    if stripped.startswith("<!doctype") or stripped.startswith("<html"):
        return "telegram"
    try:
        data = json.loads(raw)
    except (ValueError, OSError):
        return "whatsapp"
    if isinstance(data, dict) and isinstance(data.get("channel"), dict) and "messages" in data:
        return "discord"
    if isinstance(data, dict) and "messages" in data:
        return "telegram"
    if isinstance(data, list):
        if _looks_like_slack_messages(data):
            return "slack"
        return "telegram"
    return "whatsapp"
