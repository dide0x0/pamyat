"""Local topic timeline: split chats into bursts and label them with keywords.

No model, embedding, or network is needed. Topics are contiguous bursts per chat
separated by a quiet gap, labelled with readable keywords, participants, and the
first message.
"""

from __future__ import annotations

import math
import re
import sqlite3
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from .importers import PLATFORMS
from .search.service import normalize_date_range
from .textnorm import normalize_arabic, surface_tokens

DEFAULT_GAP_HOURS = 6.0
DEFAULT_LIMIT = 20
MAX_LIMIT = 200
KEYWORD_COUNT = 5

_ARABIC_STOPWORDS = (
    # Pronouns, demonstratives, and question words.
    "انا", "نحن", "انت", "انتي", "انتم", "انتن", "هو", "هي", "هما", "هم", "هن",
    "هذا", "هذه", "هؤلاء", "ذلك", "تلك", "اولئك", "هنا", "هناك",
    "الذي", "التي", "الذين", "اللاتي", "اللواتي", "اللي",
    "ما", "ماذا", "من", "متى", "اين", "كيف", "لماذا", "ليش", "ليه", "هل", "كم",
    "اي", "ايه", "اية", "ايش", "شو", "وش", "ويش", "وين", "فين", "شلون", "ازاي", "امتى",
    "به", "بها", "بهم", "له", "لها", "لهم", "لهن", "منه", "منها", "منهم", "عليه",
    "عليها", "عليهم", "فيه", "فيها", "فيهم", "اليه", "اليها", "اليهم", "معنا",
    "معكم", "معه", "معها", "لنا", "لك", "لكم", "لي", "بك", "بكم",
    # Prepositions, particles, and conjunctions.
    "في", "على", "الى", "عن", "مع", "حتى", "منذ", "مذ", "عند", "لدي", "بين",
    "خلال", "بعد", "قبل", "تحت", "فوق", "حول", "دون", "بدون", "ضد", "نحو", "عبر",
    "او", "ام", "ثم", "بل", "لكن", "لا", "لم", "لن", "ان", "انه", "انها", "انهم",
    "انك", "كان", "كانت", "كانوا", "يكون", "تكون", "سوف", "قد", "لقد", "ربما",
    "ايضا", "كذلك", "فقط", "جدا", "كل", "بعض", "جميع", "غير", "مثل", "كما",
    "حين", "عندما", "اذا", "اذ", "لو", "لولا", "اما", "الا", "سوى", "بلى", "نعم",
    "كلا", "يا", "ولا", "وهو", "وهي", "وهم", "وهذا", "وهذه", "وهناك", "وفي", "ومن",
    "وعن", "ولم", "ولن", "وقد", "وان", "وانه", "فلا", "فهو", "فهي", "فهذا", "فهذه",
    # Fillers, greetings, and chat acknowledgements.
    "اهلا", "مرحبا", "مرحبتين", "هلا", "صباح", "مساء", "خير", "نور", "شباب",
    "شبابي", "جماعه", "تمام", "طيب", "خلاص", "اوكي", "اوك", "اوكيه", "حسنا",
    "حاضر", "ماشي", "زين", "كويس", "كويسه", "ممتاز", "رائع", "جميل", "عظيم",
    "شكرا", "عفوا", "العفو", "معليش", "معلش", "اسف", "اسفه", "اسفين", "بصراحه",
    "صراحه", "بالمناسبه", "بخصوص", "بشان", "بالنسبه", "خاصه", "يعني", "زي", "كده",
    "كذا", "هيك", "هكذا", "برضه", "برضو", "كمان", "ايوه", "اجل", "طبعا", "اكيد",
    "بالتاكيد", "بس", "بعدين", "شوي", "شويه", "وايد", "كتير", "كثير", "مره", "مرة",
    "حيل", "مو", "مش", "ماني", "مب", "لست", "لسنا", "نفس", "شي", "شيء", "اشياء",
    "حاجه", "حاجات", "امور", "امر",
    # Common chat verbs and address words.
    "عندي", "عندك", "عنده", "عندها", "عندهم", "معي", "معك", "ابغي", "ابغى", "ودي",
    "عايز", "عاوز", "اريد", "بدي", "كيفك", "كيفكم", "اخبارك", "شخبارك", "عساك",
    "عساكم", "سمحت", "سمحتي", "فضلك",
    # Religious and courtesy expressions.
    "انشالله", "باذن", "الله", "والله", "بالله", "لله", "تالله", "شاء", "سبحان",
    "الحمد", "يارب", "ربنا", "يالله", "يلا", "هيا",
    # Generic time words and weekdays.
    "الان", "الحين", "دلوقتي", "هسع", "حاليا", "حالا", "قريبا", "لاحقا", "اليوم",
    "امس", "غدا", "بكره", "يوم", "ايام", "اسبوع", "شهر", "سنه", "ساعه", "ساعات",
    "دقيقه", "ثانيه", "لحظه", "السبت", "الاحد", "الاثنين", "الثلاثاء", "الاربعاء",
    "الخميس", "الجمعة",
)

_ENGLISH_STOPWORDS = (
    "a", "an", "the", "and", "or", "but", "if", "then", "else", "so", "because",
    "as", "of", "to", "in", "on", "at", "for", "from", "by", "with", "about",
    "into", "over", "after", "before", "up", "down", "out", "off", "again",
    "here", "there", "when", "where", "why", "how", "what", "which", "who",
    "whom", "whose", "this", "that", "these", "those", "i", "me", "my", "mine",
    "myself", "you", "your", "yours", "yourself", "yourselves", "he", "him",
    "his", "himself", "she", "her", "hers", "herself", "it", "its", "itself",
    "we", "us", "our", "ours", "ourselves", "they", "them", "their", "theirs",
    "themselves", "am", "is", "are", "was", "were", "be", "been", "being",
    "have", "has", "had", "having", "do", "does", "did", "doing", "will",
    "would", "shall", "should", "can", "could", "may", "might", "must", "not",
    "no", "nor", "yes", "yeah", "yep", "nah", "ok", "okay", "k", "hi", "hello",
    "hey", "please", "pls", "plz", "thanks", "thank", "thx", "sorry", "just",
    "very", "too", "also", "only", "even", "still", "already", "yet", "ever",
    "never", "always", "sometimes", "maybe", "perhaps", "well", "really",
    "actually", "basically", "literally", "like", "lol", "lmao", "rofl", "haha",
    "hahaha", "hmm", "umm", "uh", "oh", "ah", "wow", "bye", "goodbye", "good",
    "morning", "night", "evening", "afternoon", "today", "tomorrow", "yesterday",
    "now", "later", "soon", "day", "days", "week", "weeks", "month", "months",
    "year", "years", "hour", "hours", "minute", "minutes", "second", "seconds",
    "time", "monday", "tuesday", "wednesday", "thursday", "friday", "saturday",
    "sunday", "january", "february", "march", "april", "may", "june", "july",
    "august", "september", "october", "november", "december", "im", "ive",
    "dont", "cant", "wont", "didnt", "doesnt", "isnt", "arent", "wasnt",
    "werent", "thats", "whats", "lets", "youre", "theyre",
)

_RAW_STOPWORDS = _ARABIC_STOPWORDS + _ENGLISH_STOPWORDS
_STOPWORDS = frozenset(normalize_arabic(word) for word in _RAW_STOPWORDS)

_ARTICLE_PREFIXES = ("وال", "فال", "بال", "كال", "لل", "ال")
_SINGLE_PREFIXES = ("و", "ف")
_LAUGH_RE = re.compile(r"^(?:ه+[اه]*|(?:ها)+|(?:ha)+h?|(?:he)+h?|lo+l+|lmao+|rofl+|kek+w*)$")


def _article_strip(token: str) -> str:
    for prefix in _ARTICLE_PREFIXES:
        if token.startswith(prefix) and len(token) - len(prefix) >= 3:
            return token[len(prefix) :]
    return token


_STOP_STEMS = frozenset(_article_strip(word) for word in _STOPWORDS)


def _topic_key(canonical: str) -> str | None:
    """Return the grouping key for one normalized word, or None for fillers."""
    if len(canonical) < 2 or canonical.isdigit():
        return None
    if len(set(canonical)) == 1 or _LAUGH_RE.match(canonical):
        return None
    if canonical in _STOPWORDS:
        return None
    key = _article_strip(canonical)
    if key == canonical and canonical[:1] in _SINGLE_PREFIXES and len(canonical) >= 4:
        rest = canonical[1:]
        if len(rest) >= 3:
            key = rest
    if len(key) < 2 or key.isdigit() or key in _STOPWORDS or key in _STOP_STEMS:
        return None
    return key


def _topic_terms(text: str) -> list[tuple[str, str]]:
    """Return (grouping key, readable surface) pairs for one message."""
    terms: list[tuple[str, str]] = []
    for surface in surface_tokens(text):
        key = _topic_key(normalize_arabic(surface))
        if key is not None:
            terms.append((key, surface))
    return terms


@dataclass(slots=True)
class Topic:
    platform: str
    chat_id: str
    start: str
    end: str
    messages: int
    participants: list[str]
    keywords: list[str]
    first_sender: str
    first_message: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "platform": self.platform,
            "chat_id": self.chat_id,
            "start": self.start,
            "end": self.end,
            "messages": self.messages,
            "participants": list(self.participants),
            "keywords": list(self.keywords),
            "first_sender": self.first_sender,
            "first_message": self.first_message,
        }


def _build_topic(rows: list[sqlite3.Row]) -> Topic:
    senders: Counter[str] = Counter()
    term_count: Counter[str] = Counter()
    doc_freq: Counter[str] = Counter()
    surfaces: dict[str, Counter[str]] = {}
    first_seen: dict[str, int] = {}
    order = 0
    for row in rows:
        senders[row["sender"]] += 1
        seen: set[str] = set()
        for key, surface in _topic_terms(row["text"]):
            term_count[key] += 1
            if key not in surfaces:
                surfaces[key] = Counter()
                first_seen[key] = order
                order += 1
            surfaces[key][surface] += 1
            if key not in seen:
                doc_freq[key] += 1
                seen.add(key)
    ranked = sorted(
        term_count,
        key=lambda key: (-doc_freq[key], -term_count[key], first_seen[key]),
    )
    keywords = [
        min(surfaces[key].items(), key=lambda item: (-item[1], len(item[0])))[0]
        for key in ranked[:KEYWORD_COUNT]
    ]
    first = rows[0]
    last = rows[-1]
    return Topic(
        platform=first["platform"],
        chat_id=first["chat_id"],
        start=first["timestamp"],
        end=last["timestamp"],
        messages=len(rows),
        participants=[sender for sender, _count in senders.most_common()],
        keywords=keywords,
        first_sender=first["sender"],
        first_message=first["text"],
    )


def _select_rows(
    conn: sqlite3.Connection,
    chat_id: str | None,
    platform: str | None,
    since: str | None,
    until: str | None,
    max_rows: int = 100_000,
    **kwargs: object,
) -> object:
    """Stream matching rows (up to ``max_rows``) in chronological order."""
    if "max_messages" in kwargs:
        max_rows = int(kwargs["max_messages"])  # type: ignore[arg-type]
    if "row_limit" in kwargs:
        max_rows = int(kwargs["row_limit"])  # type: ignore[arg-type]
    clauses: list[str] = []
    params: list[object] = []
    if chat_id:
        clauses.append("chat_id = ?")
        params.append(chat_id)
    if platform:
        clauses.append("platform = ?")
        params.append(platform)
    if since:
        clauses.append("substr(timestamp, 1, 10) >= ?")
        params.append(since)
    if until:
        clauses.append("substr(timestamp, 1, 10) <= ?")
        params.append(until)
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    params.append(max_rows)
    return conn.execute(
        f"SELECT id, platform, chat_id, sender, timestamp, text FROM messages {where} "
        "ORDER BY timestamp, id LIMIT ?",
        params,
    )


def build_timeline(
    conn: sqlite3.Connection,
    *,
    chat_id: str | None = None,
    platform: str | None = None,
    since: str | None = None,
    until: str | None = None,
    gap_hours: float = DEFAULT_GAP_HOURS,
    limit: int = DEFAULT_LIMIT,
    max_rows: int = 100_000,
    max_messages: int | None = None,
    **kwargs: object,
) -> dict[str, Any]:
    """Build a chronological topic timeline from stored messages."""
    since, until = normalize_date_range(since, until)
    if chat_id is not None:
        chat_id = chat_id.strip() or None
    if platform is not None:
        platform = platform.strip().lower()
        if platform not in PLATFORMS:
            raise ValueError(
                f"Unknown platform: {platform}. Choices: {', '.join(PLATFORMS)}"
            )
    if not math.isfinite(gap_hours) or gap_hours <= 0:
        raise ValueError("gap must be greater than 0.")
    if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= MAX_LIMIT:
        raise ValueError(f"limit must be between 1 and {MAX_LIMIT}.")

    if max_messages is not None:
        max_rows = max_messages
    if "row_limit" in kwargs:
        max_rows = int(kwargs["row_limit"])  # type: ignore[arg-type]
    rows = _select_rows(conn, chat_id, platform, since, until, max_rows=max_rows)
    groups: dict[tuple[str, str], list[sqlite3.Row]] = {}
    for row in rows:
        groups.setdefault((row["platform"], row["chat_id"]), []).append(row)

    gap = timedelta(hours=gap_hours)
    topics: list[Topic] = []
    for group_rows in groups.values():
        current: list[sqlite3.Row] = []
        previous: datetime | None = None
        for row in group_rows:
            try:
                timestamp = datetime.fromisoformat(row["timestamp"])
            except ValueError:
                # Skip rows with corrupt timestamps instead of crashing.
                continue
            if current and previous is not None and timestamp - previous > gap:
                topics.append(_build_topic(current))
                current = []
            current.append(row)
            previous = timestamp
        if current:
            topics.append(_build_topic(current))

    topics.sort(key=lambda topic: (topic.start, topic.end, topic.platform, topic.chat_id))
    total = len(topics)
    selected = topics[-limit:]
    return {"topics": [topic.to_dict() for topic in selected], "total": total}
