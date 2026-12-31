"""Local-only OCR engines for chat screenshots.

Every engine runs on the local machine and calls no network service. The
built-in Tesseract engine drives the system ``tesseract`` binary directly, so
the core install stays dependency-free; images with no local engine fail with
an install hint instead of falling back to a cloud OCR service.
"""

from __future__ import annotations

import hashlib
import re
import shutil
import sqlite3
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

IMAGE_SUFFIXES = frozenset({".png", ".jpg", ".jpeg", ".webp", ".tif", ".tiff"})
DEFAULT_LANG = "ara"
ENGINE_CHOICES = ("auto", "tesseract")
TESSERACT_TIMEOUT_SECONDS = 120

_LANG_RE = re.compile(r"^[a-z][a-z0-9_+-]*(?:\+[a-z][a-z0-9_-]*)*$")
_TESSERACT_VERSION_RE = re.compile(r"tesseract\s+([0-9][0-9A-Za-z.+-]*)", re.IGNORECASE)

TESSERACT_INSTALL_HINT = (
    "Tesseract is not installed. Install it with Arabic language data. "
    "Windows: https://github.com/UB-Mannheim/tesseract/wiki (add it to PATH); "
    "macOS: brew install tesseract tesseract-lang; "
    "Debian/Ubuntu: sudo apt install tesseract-ocr tesseract-ocr-ara. "
    "Память never sends images to a cloud OCR service."
)


class OcrError(RuntimeError):
    """Raised when local OCR fails."""


class OcrUnavailableError(OcrError):
    """Raised when no local OCR engine is available."""


@dataclass(frozen=True, slots=True)
class OcrResult:
    text: str
    engine: str
    engine_version: str
    lang: str
    cached: bool = False


class OcrEngine(Protocol):
    name: str

    def is_available(self) -> bool: ...

    def version(self) -> str: ...

    def extract(self, image: Path, lang: str) -> str: ...


class TesseractEngine:
    """Run the system ``tesseract`` binary as a local subprocess."""

    name = "tesseract"

    def __init__(self, binary: str | None = None) -> None:
        self._binary = binary
        self._version: str | None = None

    def _find_binary(self) -> str | None:
        if self._binary:
            if Path(self._binary).exists():
                return self._binary
            return shutil.which(self._binary)
        return shutil.which("tesseract")

    def is_available(self) -> bool:
        return self._find_binary() is not None

    def version(self) -> str:
        if self._version is not None:
            return self._version
        binary = self._find_binary()
        if binary is None:
            return "unknown"
        try:
            completed = subprocess.run(
                [binary, "--version"],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=15,
                check=False,
            )
        except (OSError, subprocess.SubprocessError):
            return "unknown"
        output = f"{completed.stdout}\n{completed.stderr}"
        match = _TESSERACT_VERSION_RE.search(output)
        self._version = match.group(1) if match else "unknown"
        return self._version

    def extract(self, image: Path, lang: str) -> str:
        binary = self._find_binary()
        if binary is None:
            raise OcrUnavailableError(TESSERACT_INSTALL_HINT)
        command = [binary, str(image), "stdout", "-l", lang, "--psm", "6"]
        try:
            completed = subprocess.run(
                command,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=TESSERACT_TIMEOUT_SECONDS,
                check=False,
            )
        except FileNotFoundError as exc:
            raise OcrUnavailableError(TESSERACT_INSTALL_HINT) from exc
        except subprocess.TimeoutExpired as exc:
            raise OcrError(
                f"Tesseract timed out after {TESSERACT_TIMEOUT_SECONDS}s on {image.name}."
            ) from exc
        except (OSError, subprocess.SubprocessError) as exc:
            raise OcrError(f"Tesseract could not read {image.name}: {exc}") from exc
        if completed.returncode != 0:
            lines = (completed.stderr or completed.stdout or "").strip().splitlines()
            reason = lines[-1] if lines else f"exit code {completed.returncode}"
            raise OcrError(f"Tesseract failed on {image.name}: {reason}")
        return completed.stdout


def validate_lang(lang: str) -> str:
    """Normalize and validate a Tesseract language list such as ``ara+eng``."""
    cleaned = lang.strip().lower()
    if not _LANG_RE.match(cleaned):
        raise ValueError(
            f"Invalid OCR language: {lang!r}. Use Tesseract codes such as 'ara' or 'ara+eng'."
        )
    return cleaned


def resolve_engine(name: str = "auto") -> OcrEngine:
    """Pick a local OCR engine. Never falls back to a network service."""
    choice = (name or "auto").strip().lower()
    if choice not in ENGINE_CHOICES:
        raise ValueError(
            f"Unknown OCR engine: {name}. Choices: {', '.join(ENGINE_CHOICES)}"
        )
    engine = TesseractEngine()
    if choice == "tesseract":
        return engine
    if engine.is_available():
        return engine
    raise OcrUnavailableError(TESSERACT_INSTALL_HINT)


def _ensure_available(engine: OcrEngine) -> None:
    if engine.is_available():
        return
    if engine.name == "tesseract":
        raise OcrUnavailableError(TESSERACT_INSTALL_HINT)
    raise OcrUnavailableError(f"OCR engine '{engine.name}' is not available on this machine.")


def engine_status() -> tuple[bool, str]:
    """Report whether the default local OCR engine is usable (for doctor)."""
    engine = TesseractEngine()
    if not engine.is_available():
        return False, "Tesseract not found (optional; needed for screenshot OCR)"
    version = engine.version()
    detail = "Tesseract installed" if version == "unknown" else f"Tesseract {version}"
    return True, f"{detail} (local; Arabic via 'ara', mixed via 'ara+eng')"


def clean_text(raw: str) -> str:
    """Normalize line endings and trim trailing spaces from engine output."""
    text = raw.replace("\r\n", "\n").replace("\r", "\n")
    return "\n".join(line.rstrip() for line in text.split("\n")).strip()


def image_sha256(path: Path | str) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def cache_get(
    conn: sqlite3.Connection,
    digest: str,
    engine: str,
    engine_version: str,
    lang: str,
) -> str | None:
    row = conn.execute(
        "SELECT text FROM ocr_cache WHERE image_sha256 = ? AND engine = ? "
        "AND engine_version = ? AND lang = ?",
        (digest, engine, engine_version, lang),
    ).fetchone()
    return row[0] if row is not None else None


def cache_put(
    conn: sqlite3.Connection,
    digest: str,
    engine: str,
    engine_version: str,
    lang: str,
    text: str,
) -> None:
    conn.execute(
        "INSERT OR REPLACE INTO ocr_cache "
        "(image_sha256, engine, engine_version, lang, text) VALUES (?, ?, ?, ?, ?)",
        (digest, engine, engine_version, lang, text),
    )
    conn.commit()


def run_ocr(
    path: Path | str,
    *,
    engine: OcrEngine | None = None,
    engine_name: str = "auto",
    lang: str = DEFAULT_LANG,
    conn: sqlite3.Connection | None = None,
    digest: str | None = None,
) -> OcrResult:
    """Extract text from one image with a local engine.

    With *conn*, results are cached by image hash, engine, engine version, and
    language so re-importing a screenshot does not run OCR again. Callers that
    already hashed the image can pass *digest* to avoid reading it twice.
    """
    image = Path(path)
    clean_lang = validate_lang(lang)
    chosen = engine if engine is not None else resolve_engine(engine_name)
    _ensure_available(chosen)
    digest = digest or image_sha256(image)
    version = chosen.version()
    if conn is not None:
        cached = cache_get(conn, digest, chosen.name, version, clean_lang)
        if cached is not None:
            return OcrResult(cached, chosen.name, version, clean_lang, cached=True)
    text = clean_text(chosen.extract(image, clean_lang))
    if conn is not None:
        cache_put(conn, digest, chosen.name, version, clean_lang, text)
    return OcrResult(text, chosen.name, version, clean_lang)
