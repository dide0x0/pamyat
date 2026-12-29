"""Full-text search with SQLite FTS5 (BM25 ranking)."""

from __future__ import annotations

import sqlite3
from collections.abc import Sequence

from ..textnorm import normalize_arabic, stem_arabic_token, tokenize

# Curated normalized Arabic dialect/spelling groups.
# "ابي" is intentionally excluded because it normalizes identically to "أبي" (my father).
# "إيه" is excluded from the "what" group because it also means "yes", and "هواية"
# is excluded from the "a lot" group because it also means "hobby". Both stay literal.
_SYNONYM_GROUPS: tuple[tuple[str, ...], ...] = (
    ("ابغي", "ودي", "عايز", "اريد"),
    ("اللي", "الذي", "التي"),
    ("الحين", "دلوقتي", "هسع", "الان"),
    ("ليش", "ليه", "لماذا"),
    ("شيء", "شي"),
    ("مسوول", "مسيول"),
    ("كيف", "شلون", "ازاي", "كيفاش"),
    ("اين", "وين", "فين"),
    ("متى", "امتى", "إيمتى", "وقتاش"),
    ("ماذا", "شو", "إيش"),
    ("امس", "امبارح", "البارحة"),
    ("كثير", "وايد", "كتير"),
)

_PHRASE_GROUPS: tuple[tuple[str, ...], ...] = (
    ("وش صار", "ايش صار", "ويش صار", "ماذا حدث", "ماذا حصل"),
    ("كيف حالك", "شو أخبارك", "وش أخبارك", "عامل إيه"),
)


def _build_lookup(groups: tuple[tuple[str, ...], ...]) -> dict[str, tuple[str, ...]]:
    lookup: dict[str, tuple[str, ...]] = {}
    for group in groups:
        normalized = tuple(dict.fromkeys(normalize_arabic(item) for item in group))
        for item in normalized:
            existing = lookup.get(item, ())
            lookup[item] = tuple(dict.fromkeys((*existing, *normalized)))
    return lookup


_TOKEN_SYNONYMS = _build_lookup(_SYNONYM_GROUPS)
_PHRASE_SYNONYMS = _build_lookup(_PHRASE_GROUPS)


def _quote(term: str) -> str:
    return '"' + term.replace('"', '""') + '"'


def _expand_terms(tokens: list[str]) -> tuple[list[str], list[str]]:
    """Return expanded text terms and the tokens that were not phrase-matched."""
    terms: list[str] = []
    stem_tokens: list[str] = []
    seen: set[str] = set()

    def add(term: str) -> None:
        if term not in seen:
            seen.add(term)
            terms.append(term)

    i = 0
    while i < len(tokens):
        matched_phrase = False
        if i + 1 < len(tokens):
            pair = f"{tokens[i]} {tokens[i + 1]}"
            if pair in _PHRASE_SYNONYMS:
                for variant in _PHRASE_SYNONYMS[pair]:
                    add(variant)
                i += 2
                matched_phrase = True
        if matched_phrase:
            continue
        token = tokens[i]
        for variant in _TOKEN_SYNONYMS.get(token, (token,)):
            add(variant)
        stem_tokens.append(token)
        i += 1
    return terms, stem_tokens


def _phrase_branch(phrase: str) -> str | None:
    tokens = tokenize(phrase)
    if not tokens:
        return None
    return "text : " + _quote(" ".join(tokens))


def _exclusion_branches(exclude: Sequence[str]) -> list[str]:
    """Build FTS branches that match messages containing excluded words or phrases."""
    branches: list[str] = []
    seen: set[str] = set()
    for item in exclude:
        tokens = tokenize(item)
        if not tokens:
            continue
        if len(tokens) == 1:
            # Match the normalized word or its light stem, so excluding "تقرير"
            # also excludes "التقرير".
            branch = "{text stems} : " + _quote(tokens[0])
        else:
            branch = "text : " + _quote(" ".join(tokens))
        if branch not in seen:
            seen.add(branch)
            branches.append(branch)
    return branches


def exclusion_expression(exclude: Sequence[str]) -> str | None:
    """Return an FTS5 MATCH expression matching excluded messages, or None."""
    branches = _exclusion_branches(exclude)
    if not branches:
        return None
    return " OR ".join(f"({branch})" for branch in branches)


def build_match_query(
    query: str,
    *,
    phrases: Sequence[str] = (),
    exclude: Sequence[str] = (),
) -> str | None:
    """Turn a natural query into a safe FTS5 OR query with quoted tokens.

    Terms match the normalized text columns. Stemmed forms of the same tokens
    are added as ``stems : "..."`` branches so a query finds words with a
    different but related Arabic form. Tokens already covered by a phrase
    expansion stay whole, so "وش صار" does not also match a lone "صار".
    Quoted phrases require consecutive words in the message text, and excluded
    words or phrases are removed with ``NOT``.
    """
    branches: list[str] = []
    seen: set[str] = set()

    def add(branch: str) -> None:
        if branch not in seen:
            seen.add(branch)
            branches.append(branch)

    tokens = tokenize(query)
    if tokens:
        terms, stem_tokens = _expand_terms(tokens)
        for term in terms:
            add(_quote(term))
        for token in stem_tokens:
            # Always query the stems column, including when the query token is
            # already a stem, so "تقرير" also finds "التقرير".
            stem = stem_arabic_token(token)
            if stem:
                add("stems : " + _quote(stem))
    for phrase in phrases:
        branch = _phrase_branch(phrase)
        if branch is not None:
            add(branch)
    if not branches:
        return None
    positive = " OR ".join(branches)
    negative = exclusion_expression(exclude)
    if negative is not None:
        return f"({positive}) NOT ({negative})"
    return positive


def excluded_ids(conn: sqlite3.Connection, exclude: Sequence[str]) -> set[int]:
    """Return message ids matched by the exclusion terms."""
    expression = exclusion_expression(exclude)
    if expression is None:
        return set()
    try:
        rows = conn.execute(
            "SELECT rowid FROM messages_fts WHERE messages_fts MATCH ?",
            (expression,),
        ).fetchall()
    except sqlite3.OperationalError:
        return set()
    return {row[0] for row in rows}


def search(
    conn: sqlite3.Connection,
    query: str,
    limit: int = 50,
    chat_id: str | None = None,
    since: str | None = None,
    until: str | None = None,
    sender: str | None = None,
    platform: str | None = None,
    phrases: Sequence[str] = (),
    exclude: Sequence[str] = (),
) -> list[int]:
    """Return matching message ids, best BM25 score first."""
    match = build_match_query(query, phrases=phrases, exclude=exclude)
    if match is None:
        return []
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
    if sender:
        clauses.append("sender = ?")
        params.append(sender)
    # Filter before the limit, or a quiet sender in a busy chat is never found.
    # The "+" makes SQLite run MATCH once instead of once per allowed row.
    where = (
        f"AND +rowid IN (SELECT id FROM messages WHERE {' AND '.join(clauses)})"
        if clauses
        else ""
    )
    try:
        rows = conn.execute(
            f"""
            SELECT rowid FROM messages_fts
            WHERE messages_fts MATCH ? {where}
            ORDER BY bm25(messages_fts)
            LIMIT ?
            """,
            (match, *params, limit),
        ).fetchall()
    except sqlite3.OperationalError:
        return []
    return [row[0] for row in rows]
