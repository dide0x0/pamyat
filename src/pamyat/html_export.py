"""Standalone HTML export of one chat, with right-to-left support.

The page is self-contained: inline CSS, no scripts, no external resources, and
every value from the archive is escaped before it is written into the markup.
"""

from __future__ import annotations

import html
import re
from collections.abc import Sequence
from typing import Any

_ARABIC_RE = re.compile(r"[\u0600-\u06FF\u0750-\u077F\u08A0-\u08FF\uFB50-\uFDFF\uFE70-\uFEFF]")
_LATIN_RE = re.compile(r"[A-Za-z]")

_CSS = """\
:root { color-scheme: light dark; }
* { box-sizing: border-box; }
body {
  margin: 0;
  background: #f8fafc;
  color: #0f172a;
  font-family: "Segoe UI", Tahoma, "Noto Sans Arabic", "Geeza Pro", Arial, sans-serif;
  line-height: 1.65;
}
main { max-width: 820px; margin: 0 auto; padding: 32px 20px 64px; }
header { margin-bottom: 24px; }
h1 { margin: 0 0 6px; font-size: 1.6rem; }
.meta { margin: 0; color: #64748b; font-size: 0.9rem; }
ol { list-style: none; margin: 0; padding: 0; }
li {
  margin: 0 0 12px;
  padding: 12px 16px;
  background: #ffffff;
  border: 1px solid #e2e8f0;
  border-radius: 12px;
}
.head { display: flex; flex-wrap: wrap; gap: 4px 12px; align-items: baseline; margin-bottom: 4px; }
.sender { font-weight: 600; }
.time { color: #64748b; font-size: 0.82rem; font-variant-numeric: tabular-nums; }
.text { white-space: pre-wrap; overflow-wrap: anywhere; }
@media (prefers-color-scheme: dark) {
  body { background: #0b1220; color: #e2e8f0; }
  li { background: #111a2e; border-color: #1f2a44; }
  .meta, .time { color: #94a3b8; }
}
"""


def _escape(value: object) -> str:
    return html.escape(str(value), quote=True)


def looks_rtl(chat: str, rows: Sequence[Any]) -> bool:
    """Return True for an Arabic chat name or mostly Arabic message text."""
    if _ARABIC_RE.search(chat):
        return True
    parts: list[str] = []
    for row in rows:
        parts.append(str(row["sender"]))
        parts.append(str(row["text"]))
    joined = "\n".join(parts)
    arabic = len(_ARABIC_RE.findall(joined))
    latin = len(_LATIN_RE.findall(joined))
    return arabic > 0 and arabic >= latin


def render_chat_html(chat: str, rows: Sequence[Any]) -> str:
    """Render chat messages as a standalone, print-friendly HTML page."""
    if not rows:
        raise ValueError("No messages to export.")
    rtl = looks_rtl(chat, rows)
    lang = "ar" if rtl else "en"
    direction = "rtl" if rtl else "ltr"
    count = len(rows)
    first = str(rows[0]["timestamp"])
    last = str(rows[-1]["timestamp"])
    platforms = sorted({str(row["platform"]) for row in rows})
    unit = "message" if count == 1 else "messages"
    meta = f"{count} {unit} · {first} → {last} · {', '.join(platforms)} · Память"

    items: list[str] = []
    for row in rows:
        timestamp = str(row["timestamp"])
        items.append(
            "    <li>\n"
            "      <div class=\"head\">"
            f"<span class=\"sender\" dir=\"auto\">{_escape(row['sender'])}</span>"
            f"<time class=\"time\" datetime=\"{_escape(timestamp)}\">"
            f"{_escape(timestamp.replace('T', ' '))}</time>"
            "</div>\n"
            f"      <div class=\"text\" dir=\"auto\">{_escape(row['text'])}</div>\n"
            "    </li>"
        )

    return (
        "<!DOCTYPE html>\n"
        f"<html lang=\"{lang}\" dir=\"{direction}\">\n"
        "<head>\n"
        "<meta charset=\"utf-8\">\n"
        "<meta name=\"viewport\" content=\"width=device-width, initial-scale=1\">\n"
        f"<title>{_escape(chat)} — Память</title>\n"
        "<style>\n"
        f"{_CSS}"
        "</style>\n"
        "</head>\n"
        "<body>\n"
        "<main>\n"
        "<header>\n"
        f"<h1 dir=\"auto\">{_escape(chat)}</h1>\n"
        f"<p class=\"meta\">{_escape(meta)}</p>\n"
        "</header>\n"
        "<ol>\n"
        + "\n".join(items)
        + "\n</ol>\n"
        "</main>\n"
        "</body>\n"
        "</html>\n"
    )
