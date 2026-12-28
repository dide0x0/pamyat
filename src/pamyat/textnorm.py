"""Text cleaning shared by importers, FTS, and the fallback embedder."""

from __future__ import annotations

import re
import unicodedata

_INVISIBLE = dict.fromkeys(
    [
        0x200B,
        0x200C,
        0x200D,
        0x200E,
        0x200F,
        0x202A,
        0x202B,
        0x202C,
        0x202D,
        0x202E,
        0x2066,
        0x2067,
        0x2068,
        0x2069,
        0xFEFF,
    ]
)

# Tashkeel, Quranic marks, and tatweel.
_DIACRITICS_RE = re.compile(r"[\u0610-\u061A\u064B-\u065F\u0670\u06D6-\u06ED\u0640]")
_TOKEN_RE = re.compile(r"[^\W_]+", re.UNICODE)

_ALEF = str.maketrans(
    {
        "أ": "ا",
        "إ": "ا",
        "آ": "ا",
        "ٱ": "ا",
        "ى": "ي",
        "ئ": "ي",
        "ؤ": "و",
        "ة": "ه",
    }
)


def clean_invisible(text: str) -> str:
    """Remove bidi control characters and other invisible marks."""
    return text.translate(_INVISIBLE)


def surface_form(text: str) -> str:
    """Remove invisible marks and diacritics while keeping the original spelling."""
    text = clean_invisible(text)
    text = unicodedata.normalize("NFKC", text)
    return _DIACRITICS_RE.sub("", text)


def normalize_arabic(text: str) -> str:
    """Normalize Arabic spelling variants and drop diacritics."""
    return surface_form(text).translate(_ALEF).lower()


def normalize_for_search(text: str) -> str:
    """Normalize text and collapse whitespace for indexing."""
    return re.sub(r"\s+", " ", normalize_arabic(text)).strip()


def tokenize(text: str) -> list[str]:
    """Split normalized text into Unicode word tokens."""
    normalized = normalize_arabic(text)
    return [token for token in _TOKEN_RE.findall(normalized) if token]


def surface_tokens(text: str) -> list[str]:
    """Split text into readable lowercase words without diacritics or invisible marks."""
    return _TOKEN_RE.findall(surface_form(text).lower())


_ARABIC_SUFFIXES = (
    "ات",
    "ون",
    "ين",
    "ان",
    "ها",
    "هم",
    "هن",
    "نا",
    "كم",
    "كن",
    "تم",
    "تن",
    "ة",
)


def _is_arabic_token(token: str) -> bool:
    return any("\u0600" <= ch <= "\u06FF" for ch in token)


def stem_arabic_token(token: str) -> str:
    """Light, conservative Arabic stemmer: strip the definite article and one suffix."""
    token = normalize_arabic(token).strip()
    if not token or not _is_arabic_token(token):
        return token
    if len(token) < 4:
        return token
    if token.startswith("ال") and len(token) - 2 >= 3:
        token = token[2:]
    stripped = False
    for suffix in _ARABIC_SUFFIXES:
        if len(suffix) >= 2 and token.endswith(suffix) and len(token) - len(suffix) >= 3:
            token = token[:-len(suffix)]
            stripped = True
            break
    if not stripped:
        for suffix in ("ه", "ي", "ك", "ا", "ن"):
            if token.endswith(suffix) and len(token) - 1 >= 3:
                token = token[:-1]
                break
    return token


def stem_text(text: str) -> str:
    """Stem every token in *text* (Arabic only) and join with spaces."""
    return " ".join(stem_arabic_token(tok) for tok in tokenize(text))


stem = stem_arabic_token
arabic_stem = stem_arabic_token
stem_arabic = stem_arabic_token
