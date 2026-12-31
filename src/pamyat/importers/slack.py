"""Slack workspace export parser.

A Slack export has a ``users.json`` file plus one folder per channel with one
JSON file per day. The importer accepts the workspace export folder, a single
channel folder, or one daily JSON file. User mentions, channel links, links,
and HTML entities are cleaned into readable text.
"""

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

_DAILY_JSON_RE = re.compile(r"^\d{4}-\d{2}-\d{2}\.json$")
_USER_RE = re.compile(r"<@([UW][A-Z0-9]+)(?:\|([^>]*))?>")
_CHANNEL_RE = re.compile(r"<#([CG][A-Z0-9]+)(?:\|([^>]*))?>")
_LINK_RE = re.compile(r"<((?:https?|mailto|tel):[^|>]+)(?:\|([^>]*))?>", re.IGNORECASE)
_SPECIAL_RE = re.compile(r"<!([^|>]+)(?:\|([^>]*))?>")
_ALLOWED_SUBTYPES = frozenset({None, "thread_broadcast", "bot_message", "file_share", "me_message"})


def _load_json(path: Path) -> Any:
    try:
        return json.loads(read_text_auto(path))
    except (ValueError, OSError):
        return None


def _clean_text(
    raw: Any, users: dict[str, str], channels: dict[str, str]
) -> str:
    if not isinstance(raw, str):
        return ""
    text = html_lib.unescape(raw)

    def user(match: re.Match[str]) -> str:
        user_id, label = match.group(1), match.group(2)
        name = users.get(user_id)
        if not name:
            name = label.strip().lstrip("@") if label and label.strip() else user_id
        return f"@{name}"

    def channel(match: re.Match[str]) -> str:
        channel_id, label = match.group(1), match.group(2)
        name = channels.get(channel_id)
        if not name:
            name = label.strip().lstrip("#") if label and label.strip() else channel_id
        return f"#{name}"

    def link(match: re.Match[str]) -> str:
        url, label = match.group(1), match.group(2)
        label = label.strip() if label else ""
        if url.lower().startswith("mailto:") and not label:
            return url[len("mailto:") :]
        if label and label != url:
            return f"{label} ({url})"
        return url

    def special(match: re.Match[str]) -> str:
        raw = match.group(1) or ""
        label = (match.group(2) or "").strip()
        if raw.lower().startswith("date"):
            return label
        name = (label or raw).strip().lstrip("@!")
        return f"@{name}" if name else ""

    text = _USER_RE.sub(user, text)
    text = _CHANNEL_RE.sub(channel, text)
    text = _LINK_RE.sub(link, text)
    text = _SPECIAL_RE.sub(special, text)
    return text.strip()


def _block_text(value: Any) -> str:
    """Collect readable text from Slack Block Kit structures."""
    parts: list[str] = []

    def visit(item: Any) -> None:
        if isinstance(item, str):
            if item.strip():
                parts.append(item.strip())
            return
        if isinstance(item, list):
            for nested in item:
                visit(nested)
            return
        if not isinstance(item, dict):
            return
        for key in ("text", "fallback", "plain_text", "alt_text"):
            nested = item.get(key)
            if isinstance(nested, str) and nested.strip():
                parts.append(nested.strip())
            elif isinstance(nested, dict):
                visit(nested)
        for key in ("elements", "fields", "blocks", "accessory"):
            nested = item.get(key)
            if nested is not None:
                visit(nested)

    visit(value)
    return html_lib.unescape(" ".join(parts).strip())




def _display_name(user: dict[str, Any]) -> str:
    profile = user.get("profile") if isinstance(user.get("profile"), dict) else {}
    for value in (
        profile.get("display_name"),
        profile.get("real_name"),
        user.get("real_name"),
        user.get("name"),
        user.get("id"),
    ):
        if isinstance(value, str) and value.strip():
            return value.strip()
    return "unknown"


def _sender(item: dict[str, Any], users: dict[str, str]) -> str:
    user_id = item.get("user")
    if isinstance(user_id, str) and user_id in users:
        return users[user_id]
    username = item.get("username")
    if isinstance(username, str) and username.strip():
        return username.strip()
    bot_profile = item.get("bot_profile")
    if isinstance(bot_profile, dict):
        name = bot_profile.get("name")
        if isinstance(name, str) and name.strip():
            return name.strip()
    if isinstance(user_id, str) and user_id.strip():
        return user_id.strip()
    bot_id = item.get("bot_id")
    if isinstance(bot_id, str) and bot_id.strip():
        return bot_id.strip()
    return "unknown"


class SlackImporter(BaseImporter):
    platform = "slack"

    def _candidate_roots(self, path: Path) -> list[Path]:
        if path.is_dir():
            return [path, path.parent]
        return [path.parent, path.parent.parent]

    def _load_users(self, path: Path) -> dict[str, str]:
        for root in self._candidate_roots(path):
            users_file = root / "users.json"
            if not users_file.is_file():
                continue
            data = _load_json(users_file)
            if not isinstance(data, list):
                continue
            users: dict[str, str] = {}
            for item in data:
                if isinstance(item, dict) and isinstance(item.get("id"), str):
                    users[item["id"]] = _display_name(item)
            if users:
                return users
        return {}

    def _load_channels(self, path: Path) -> dict[str, str]:
        for name in ("channels.json", "groups.json"):
            for root in self._candidate_roots(path):
                channel_file = root / name
                if not channel_file.is_file():
                    continue
                data = _load_json(channel_file)
                if not isinstance(data, list):
                    continue
                channels: dict[str, str] = {}
                for item in data:
                    if not isinstance(item, dict):
                        continue
                    channel_id = item.get("id")
                    channel_name = item.get("name") or item.get("name_normalized")
                    if isinstance(channel_id, str) and isinstance(channel_name, str):
                        channels[channel_id] = channel_name
                if channels:
                    return channels
        return {}

    @staticmethod
    def _daily_files(directory: Path) -> list[Path]:
        try:
            return sorted(
                (
                    entry
                    for entry in directory.iterdir()
                    if entry.is_file() and _DAILY_JSON_RE.match(entry.name)
                ),
                key=lambda entry: entry.name,
            )
        except OSError:
            return []

    def _parse_file(
        self,
        file: Path,
        chat_id: str,
        users: dict[str, str],
        channels: dict[str, str],
    ) -> Iterator[Message]:
        data = _load_json(file)
        if not isinstance(data, list):
            return
        for item in data:
            if not isinstance(item, dict):
                continue
            if item.get("type") != "message":
                continue
            # Slack records edits as ``message_changed`` events: the wrapper is
            # usually hidden and carries the edited content in a nested
            # ``message`` object, so unwrap it and import that version. Deleted
            # messages are skipped.
            if item.get("subtype") == "message_changed":
                nested = item.get("message")
                if not isinstance(nested, dict):
                    continue
                original_ts = item.get("ts")
                item = dict(nested)
                if item.get("ts") is None and original_ts is not None:
                    item["ts"] = original_ts
            elif item.get("subtype") == "message_deleted":
                continue
            if item.get("hidden"):
                continue
            if item.get("subtype") not in _ALLOWED_SUBTYPES:
                continue
            try:
                seconds = float(item.get("ts"))
            except (TypeError, ValueError, OverflowError, OSError):
                continue
            text = _clean_text(item.get("text"), users, channels)
            if not text:
                # Fall back to attachment/file summaries when a message has no
                # body text (common for file shares and link unfurls).
                parts = []
                attachments = item.get("attachments")
                if isinstance(attachments, list):
                    for attachment in attachments:
                        if not isinstance(attachment, dict):
                            continue
                        for key in ("fallback", "title", "pretext", "text"):
                            value = attachment.get(key)
                            if isinstance(value, str) and value.strip():
                                parts.append(html_lib.unescape(value.strip()))
                                break
                files = item.get("files")
                if isinstance(files, list):
                    for file_info in files:
                        if not isinstance(file_info, dict):
                            continue
                        for key in ("title", "name", "mimetype"):
                            value = file_info.get(key)
                            if isinstance(value, str) and value.strip():
                                parts.append(html_lib.unescape(value.strip()))
                                break
                if not parts:
                    blocks = item.get("blocks")
                    block_summary = _clean_text(_block_text(blocks), users, channels)
                    if block_summary:
                        parts.append(block_summary)
                text = " ".join(parts).strip()
            if not text:
                continue
            try:
                timestamp = datetime.fromtimestamp(seconds, tz=UTC).replace(
                    tzinfo=None, microsecond=0
                )
            except (ValueError, OverflowError, OSError):
                continue
            yield Message(
                platform="slack",
                chat_id=chat_id,
                sender=_sender(item, users),
                timestamp=timestamp,
                text=text,
            )

    def parse(self, path: Path, chat_id: str | None = None) -> Iterator[Message]:
        path = Path(path)
        if not path.exists():
            raise FileNotFoundError(f"File not found: {path}")
        users = self._load_users(path)
        channels = self._load_channels(path)

        if path.is_file():
            channel = chat_id or path.parent.name
            yield from self._parse_file(path, channel, users, channels)
            return

        day_files = self._daily_files(path)
        if day_files:
            channel = chat_id or path.name
            for file in day_files:
                yield from self._parse_file(file, channel, users, channels)
            return

        for child in sorted(path.iterdir(), key=lambda entry: entry.name.lower()):
            if not child.is_dir():
                continue
            channel = chat_id or child.name
            for file in self._daily_files(child):
                yield from self._parse_file(file, channel, users, channels)
