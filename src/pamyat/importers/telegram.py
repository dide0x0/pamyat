"""Telegram Desktop JSON or HTML export parser."""

from __future__ import annotations

import html as html_lib
import json
import re
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from ..models import Message
from .base import BaseImporter, read_text_auto


def _extract_text(value: Any) -> str:
    if isinstance(value, str):
        return value
    if isinstance(value, list):
        parts: list[str] = []
        for segment in value:
            if isinstance(segment, str):
                parts.append(segment)
            elif isinstance(segment, dict):
                text = segment.get("text")
                if isinstance(text, str):
                    parts.append(text)
        return "".join(parts)
    return ""


def _parse_timestamp(item: dict[str, Any]) -> datetime | None:
    raw = item.get("date")
    if isinstance(raw, str) and raw:
        try:
            return datetime.fromisoformat(raw.replace("Z", "+00:00")).replace(tzinfo=None)
        except ValueError:
            pass
    unix = item.get("date_unixtime")
    if unix is not None:
        try:
            return datetime.fromtimestamp(int(unix), tz=UTC).replace(tzinfo=None)
        except (ValueError, TypeError, OSError):
            return None
    return None


_HTML_DATE_FORMATS = (
    "%d.%m.%Y %H:%M:%S",
    "%d.%m.%Y %H:%M",
    "%d/%m/%Y %H:%M:%S",
    "%d/%m/%Y %H:%M",
    "%Y-%m-%d %H:%M:%S",
    "%Y-%m-%dT%H:%M:%S",
)


def _parse_html_date(raw: str | None) -> datetime | None:
    if not raw:
        return None
    raw = raw.strip()
    for fmt in _HTML_DATE_FORMATS:
        try:
            return datetime.strptime(raw, fmt)
        except ValueError:
            pass
    try:
        return datetime.fromisoformat(raw.replace("Z", "+00:00")).replace(tzinfo=None)
    except ValueError:
        return None


def _strip_tags(value: str) -> str:
    value = re.sub(r"<br\s*/?>", "\n", value, flags=re.IGNORECASE)
    value = re.sub(r"<[^>]+>", "", value)
    return html_lib.unescape(value).strip()


def _split_message_divs(html: str) -> list[tuple[str, str]]:
    results: list[tuple[str, str]] = []
    pattern = re.compile(r'<div\b[^>]*\bclass="[^"]*\bmessage\b[^"]*"[^>]*>', re.IGNORECASE)
    for match in pattern.finditer(html):
        start = match.end()
        depth = 1
        j = start
        n = len(html)
        while j < n and depth > 0:
            next_open = html.find("<div", j)
            next_close = html.find("</div>", j)
            if next_close == -1:
                break
            if next_open != -1 and next_open < next_close:
                depth += 1
                j = next_open + 4
            else:
                depth -= 1
                j = next_close + 6
        inner = html[start : j - 6] if depth == 0 else html[start:]
        results.append((match.group(0), inner))
    return results


class TelegramImporter(BaseImporter):
    platform = "telegram"

    def parse(self, path: Path, chat_id: str | None = None) -> Iterator[Message]:
        text = read_text_auto(path)
        stripped = text.lstrip().lower()
        is_html = path.suffix.lower() in (".html", ".htm")
        if is_html or stripped.startswith("<!doctype") or stripped.startswith("<html"):
            yield from self._parse_html(text, path, chat_id)
            return

        data = json.loads(text)
        if isinstance(data, dict):
            default_chat = str(data.get("name") or Path(path).stem)
            items = data.get("messages", [])
        elif isinstance(data, list):
            default_chat = Path(path).stem
            items = data
        else:
            return
        chat = chat_id or default_chat

        for item in items:
            if not isinstance(item, dict):
                continue
            message_type = item.get("type")
            if message_type not in (None, "message"):
                continue
            sender = item.get("from") or item.get("from_id")
            if not sender:
                continue
            body = _extract_text(item.get("text")).strip()
            if not body:
                continue
            timestamp = _parse_timestamp(item)
            if timestamp is None:
                continue
            yield Message(
                platform=self.platform,
                chat_id=chat,
                sender=str(sender),
                timestamp=timestamp,
                text=body,
                source_file=str(path),
            )

    def _parse_html(self, html: str, path: Path, chat_id: str | None) -> Iterator[Message]:
        title_match = re.search(r"<title[^>]*>(.*?)</title>", html, re.IGNORECASE | re.DOTALL)
        default_chat = (
            html_lib.unescape(title_match.group(1).strip()) if title_match else Path(path).stem
        )
        chat = chat_id or default_chat or Path(path).stem

        last_sender: str | None = None
        for attrs, inner in _split_message_divs(html):
            class_match = re.search(r'class="([^"]*)"', attrs)
            classes = class_match.group(1).split() if class_match else []
            if "service" in classes:
                continue

            date_raw: str | None = None
            dm = re.search(r'class="[^"]*date[^"]*details[^"]*"[^>]*title="([^"]*)"', inner)
            if not dm:
                dm = re.search(r'title="([^"]*)"[^>]*class="[^"]*date[^"]*details[^"]*"', inner)
            if dm:
                date_raw = dm.group(1)
            timestamp = _parse_html_date(date_raw)
            if timestamp is None:
                continue

            fm = re.search(r'<div class="from_name">(.*?)</div>', inner, re.DOTALL)
            sender = _strip_tags(fm.group(1)) if fm else None
            if not sender:
                if "joined" in classes and last_sender:
                    sender = last_sender
                else:
                    continue
            last_sender = sender

            text_matches = re.findall(r'<div class="text">(.*?)</div>', inner, re.DOTALL)
            text = "\n".join(_strip_tags(match) for match in text_matches).strip()
            if not text:
                continue

            yield Message(
                platform=self.platform,
                chat_id=chat,
                sender=str(sender),
                timestamp=timestamp,
                text=text,
                source_file=str(path),
            )
