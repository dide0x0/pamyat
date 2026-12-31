"""Importer registry."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

from ..models import Message
from .base import BaseImporter, detect_platform, looks_like_slack_dir, read_text_auto
from .discord import DiscordImporter
from .screenshot import ScreenshotImporter
from .signal import SignalImporter
from .slack import SlackImporter
from .telegram import TelegramImporter
from .whatsapp import WhatsAppImporter

_IMPORTERS: dict[str, BaseImporter] = {
    "whatsapp": WhatsAppImporter(),
    "telegram": TelegramImporter(),
    "discord": DiscordImporter(),
    "signal": SignalImporter(),
    "slack": SlackImporter(),
    "screenshot": ScreenshotImporter(),
}

PLATFORMS = tuple(_IMPORTERS)


def iter_messages(
    path: Path | str, platform: str = "auto", chat_id: str | None = None
) -> Iterator[Message]:
    """Parse an export file (or Slack export folder) with the right importer."""
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError(f"File not found: {path}")
    resolved = detect_platform(path) if platform in ("auto", "") else platform.lower()
    importer = _IMPORTERS.get(resolved)
    if importer is None:
        raise ValueError(
            f"Unsupported platform: {platform!r}. Choose one of: {', '.join(PLATFORMS)}"
        )
    yield from importer.parse(path, chat_id=chat_id)


__all__ = [
    "BaseImporter",
    "DiscordImporter",
    "PLATFORMS",
    "ScreenshotImporter",
    "SignalImporter",
    "SlackImporter",
    "TelegramImporter",
    "WhatsAppImporter",
    "detect_platform",
    "iter_messages",
    "looks_like_slack_dir",
    "read_text_auto",
]
