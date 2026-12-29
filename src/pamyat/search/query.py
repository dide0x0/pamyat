"""Inline search query syntax: filters, exact phrases, and exclusions.

A query can mix free words with operators:

- ``from:NAME`` (Arabic ``من:NAME``) limits results to one sender.
- ``chat:NAME`` / ``in:NAME`` (Arabic ``في:NAME``) limits results to one chat.
- ``platform:NAME`` (Arabic ``منصة:NAME``) limits results to one platform.
- ``since:YYYY-MM-DD`` / ``until:YYYY-MM-DD`` (Arabic ``منذ:`` / ``حتى:``) set
  inclusive date bounds.
- ``"exact phrase"`` requires the words next to each other.
- ``-word`` or ``-"exact phrase"`` excludes matching messages.

Values with spaces can be quoted, for example ``from:"Ahmed Ali"``.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date

from ..importers import PLATFORMS

_OPERATORS: dict[str, str] = {
    "from": "sender",
    "من": "sender",
    "chat": "chat",
    "in": "chat",
    "في": "chat",
    "platform": "platform",
    "منصة": "platform",
    "since": "since",
    "منذ": "since",
    "until": "until",
    "حتى": "until",
}


@dataclass(slots=True)
class SearchQuery:
    """A parsed search query split into free text, phrases, and filters."""

    raw: str
    text: str
    phrases: list[str] = field(default_factory=list)
    exclude: list[str] = field(default_factory=list)
    sender: str | None = None
    chat: str | None = None
    platform: str | None = None
    since: str | None = None
    until: str | None = None

    @property
    def has_terms(self) -> bool:
        """Return True when there is free text or an exact phrase to match."""
        return bool(self.text or self.phrases)

    @property
    def has_filters(self) -> bool:
        return any(
            value is not None
            for value in (self.sender, self.chat, self.platform, self.since, self.until)
        )

    @property
    def semantic_text(self) -> str:
        """Text sent to the embedding model, without operators or exclusions."""
        parts: list[str] = []
        if self.text:
            parts.append(self.text)
        parts.extend(self.phrases)
        return " ".join(parts)


def _read_quoted(text: str, start: int) -> tuple[str, int]:
    """Read a quoted value starting at *start*; return its text and next index."""
    i = start + 1
    chars: list[str] = []
    while i < len(text):
        char = text[i]
        if char == "\\" and i + 1 < len(text):
            chars.append(text[i + 1])
            i += 2
            continue
        if char == '"':
            return "".join(chars), i + 1
        chars.append(char)
        i += 1
    raise ValueError("Unclosed quote in query.")


def _normalize_filter(field: str, value: str, prefix: str) -> str:
    if field == "platform":
        platform = value.lower()
        if platform not in PLATFORMS:
            raise ValueError(
                f"Unknown platform: {platform}. Choices: {', '.join(PLATFORMS)}"
            )
        return platform
    if field in ("since", "until"):
        try:
            return date.fromisoformat(value).isoformat()
        except ValueError:
            raise ValueError(
                f"Invalid date in {prefix}: {value!r}. Expected YYYY-MM-DD."
            ) from None
    return value


def parse_query(raw: str) -> SearchQuery:
    """Parse a raw search string into text, phrases, exclusions, and filters."""
    source = raw.strip()
    words: list[str] = []
    phrases: list[str] = []
    exclude: list[str] = []
    filters: dict[str, str] = {}
    i = 0
    length = len(source)

    while i < length:
        while i < length and source[i].isspace():
            i += 1
        if i >= length:
            break

        negate = False
        if source[i] == "-" and i + 1 < length and not source[i + 1].isspace():
            negate = True
            i += 1

        if source[i] == '"':
            value, i = _read_quoted(source, i)
            value = value.strip()
            if not value:
                raise ValueError("Empty quoted phrase in query.")
            if negate:
                exclude.append(value)
            else:
                phrases.append(value)
            continue

        start = i
        while i < length and not source[i].isspace() and source[i] != '"':
            i += 1
        word = source[start:i]
        if i < length and source[i] == '"':
            prefix, separator, rest = word.partition(":")
            if separator and not rest and prefix.lower() in _OPERATORS:
                quoted, i = _read_quoted(source, i)
                word = f"{prefix}:{quoted}"

        field: str | None = None
        value = word
        prefix = ""
        if ":" in word:
            prefix, _, rest = word.partition(":")
            mapped = _OPERATORS.get(prefix.lower())
            if mapped is not None:
                field = mapped
                value = rest.strip()

        if field is not None:
            if negate:
                raise ValueError(f"Filters cannot be negated: {word!r}.")
            if not value:
                raise ValueError(f"Missing value for {prefix}: in query.")
            normalized = _normalize_filter(field, value, prefix)
            if field in filters and filters[field] != normalized:
                raise ValueError(
                    f"Filter {prefix}: is given twice with different values: "
                    f"{filters[field]!r} and {normalized!r}."
                )
            filters[field] = normalized
            continue

        if negate:
            exclude.append(word)
        else:
            words.append(word)

    since = filters.get("since")
    until = filters.get("until")
    if since and until and since > until:
        raise ValueError(f"since ({since}) must not be after until ({until}).")

    return SearchQuery(
        raw=raw,
        text=" ".join(words),
        phrases=phrases,
        exclude=exclude,
        sender=filters.get("sender"),
        chat=filters.get("chat"),
        platform=filters.get("platform"),
        since=since,
        until=until,
    )
