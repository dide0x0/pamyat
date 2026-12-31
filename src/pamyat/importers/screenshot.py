"""Chat screenshot importer backed by local OCR."""

from __future__ import annotations

import hashlib
import sqlite3
from collections.abc import Iterator
from datetime import date, datetime
from pathlib import Path

from .. import ocr
from ..models import Message
from .base import BaseImporter

_EXIF_IFD_TAG = 0x8769
_EXIF_DATETIME_TAG = 0x9003


def _parse_exif_datetime_text(raw: str) -> datetime | None:
    value = raw.strip()
    for candidate in (value, value[:19]):
        try:
            return datetime.strptime(candidate, "%Y:%m:%d %H:%M:%S")
        except ValueError:
            continue
    return None


def _read_tiff_ascii(
    tiff: bytes, value_field: bytes, count: int, endian: str
) -> str:
    if count <= 4:
        raw = value_field[:count]
    else:
        offset = int.from_bytes(value_field, endian)
        if offset < 0 or offset + count > len(tiff):
            return ""
        raw = tiff[offset : offset + count]
    return raw.split(b"\x00", 1)[0].decode("ascii", errors="ignore").strip()


def _parse_tiff_datetime(tiff: bytes) -> datetime | None:
    if len(tiff) < 8:
        return None
    order = tiff[:2]
    if order == b"II":
        endian = "little"
    elif order == b"MM":
        endian = "big"
    else:
        return None
    if int.from_bytes(tiff[2:4], endian) != 42:
        return None

    queue = [int.from_bytes(tiff[4:8], endian)]
    visited: set[int] = set()
    raw_values: list[str] = []
    while queue:
        offset = queue.pop(0)
        if offset in visited or offset < 8 or offset + 2 > len(tiff):
            continue
        visited.add(offset)
        count = int.from_bytes(tiff[offset : offset + 2], endian)
        if count > 512:
            continue
        pos = offset + 2
        for _ in range(count):
            if pos + 12 > len(tiff):
                break
            tag = int.from_bytes(tiff[pos : pos + 2], endian)
            typ = int.from_bytes(tiff[pos + 2 : pos + 4], endian)
            num = int.from_bytes(tiff[pos + 4 : pos + 8], endian)
            value_field = tiff[pos + 8 : pos + 12]
            pos += 12
            if typ == 4 and num == 1:
                if tag == _EXIF_IFD_TAG:
                    queue.append(int.from_bytes(value_field, endian))
                continue
            if tag == _EXIF_DATETIME_TAG and typ == 2 and num > 0:
                raw_values.append(_read_tiff_ascii(tiff, value_field, num, endian))

    for raw in raw_values:
        parsed = _parse_exif_datetime_text(raw)
        if parsed is not None:
            return parsed
    return None


def _parse_exif_datetime(data: bytes) -> datetime | None:
    """Read JPEG EXIF DateTimeOriginal without third-party dependencies."""
    if len(data) < 4 or data[:2] != b"\xff\xd8":
        return None
    pos = 2
    size = len(data)
    while pos + 4 <= size:
        if data[pos] != 0xFF:
            return None
        marker = data[pos + 1]
        if marker == 0xFF:
            pos += 1
            continue
        if marker in (0xD8, 0xD9) or 0xD0 <= marker <= 0xD7:
            pos += 2
            continue
        if marker == 0xDA:
            return None
        length = int.from_bytes(data[pos + 2 : pos + 4], "big")
        if length < 2 or pos + 2 + length > size:
            return None
        payload = data[pos + 4 : pos + 2 + length]
        if marker == 0xE1 and payload.startswith(b"Exif\x00\x00"):
            parsed = _parse_tiff_datetime(payload[6:])
            if parsed is not None:
                return parsed
        pos += 2 + length
    return None


def read_exif_datetime(path: Path | str) -> datetime | None:
    """Return EXIF DateTimeOriginal from a JPEG image, or None."""
    try:
        data = Path(path).read_bytes()
    except OSError:
        return None
    return _parse_exif_datetime(data)


def resolve_timestamp(image: Path | str, day: date | None = None) -> datetime:
    """Pick a message time: EXIF, then file mtime; *day* overrides the date."""
    path = Path(image)
    base = read_exif_datetime(path)
    if base is None:
        base = datetime.fromtimestamp(path.stat().st_mtime)
    base = base.replace(microsecond=0)
    if day is not None:
        base = datetime.combine(day, base.time())
    return base


def format_whatsapp(text: str, timestamp: datetime, sender: str = "OCR") -> str:
    """Format OCR text as a synthetic WhatsApp export line plus continuations."""
    lines = text.strip().splitlines() or [""]
    header = f"[{timestamp.strftime('%d/%m/%Y, %H:%M')}] {sender}: {lines[0].strip()}".rstrip()
    return "\n".join([header, *[line.strip() for line in lines[1:]]]) + "\n"


class ScreenshotImporter(BaseImporter):
    """One image becomes one text message produced by local OCR."""

    platform = "screenshot"

    def __init__(
        self,
        engine: ocr.OcrEngine | None = None,
        cache: sqlite3.Connection | None = None,
    ) -> None:
        self._engine = engine
        self._cache = cache

    def parse(self, path: Path, chat_id: str | None = None) -> Iterator[Message]:
        path = Path(path)
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        result = ocr.run_ocr(
            path, engine=self._engine, conn=self._cache, digest=digest
        )
        text = result.text.strip()
        if not text:
            return
        timestamp = resolve_timestamp(path)
        yield Message(
            platform=self.platform,
            chat_id=chat_id or path.stem,
            sender="OCR",
            timestamp=timestamp,
            text=text,
            source_file=str(path),
            fingerprint_key=(
                f"{digest}\x1f{result.engine}\x1f{result.engine_version}"
            ),
        )
