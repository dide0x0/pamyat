# Architecture

## Principle

Few layers, one responsibility per layer, and one SQLite file. Adding a new platform means adding one new importer file, not a rewrite.

## Overview

```
CLI (Typer) + MCP server (mcp_server.py, stdio)
   │
   ├── import  → importers/ → storage.insert_message → messages + messages_fts
   ├── embed   → index/embedder → index/indexer → message_vectors (+ vec_messages)
   ├── search  → search/fts + search/vector → search/hybrid (RRF)
   ├── topics  → topics.py → per-chat quiet-gap bursts → keywords/participants
   ├── summarize/tasks → summarize/ollama_client → localhost Ollama
   ├── export  → storage.iter_messages → platform + date filters → md/json/csv
   └── demo/doctor/chats/stats → storage
```

## Database

One file: `pamyat.db` (default in `~/.pamyat/`).

| Table | Purpose |
|---|---|
| `messages` | Original messages + unique fingerprint + indexes on `chat_id` and `timestamp` |
| `messages_fts` | FTS5 on text, sender, chat, and light stems after Arabic normalization |
| `message_vectors` | Portable copy of the vectors (BLOB float32) |
| `vec_messages` | `vec0` table from `sqlite-vec` when available (created automatically) |
| `meta` | Vector dimension, backend, and model name |

### Why a separate FTS5 with normalized text?

FTS5 with `remove_diacritics 2` removes diacritics, but it does not unify "أحمد/احمد", "سنة/سنه", or "مستشفى/مستشفي". So we normalize the text and the query with the same function `normalize_for_search`:

- Remove diacritics, tatweel, and invisible characters.
- Unify `أ إ آ ٱ` to `ا`, `ى/ئ` to `ي`, `ؤ` to `و`, and `ة` to `ه`.
- Lowercase letters.

The query is built from normalized words in quotes joined by `OR`, ranked by `bm25()`. Before building it, a small curated table maps common dialect words and phrases to their standard equivalents (`ابغى` → `أريد`, `اللي` → `الذي`, `شلون` → `كيف`, `شو` → `ماذا`, `وش صار` → `ماذا حدث`). Ambiguous words such as `ابي`, `إيه`, and `هواية` are left literal because they also match other common meanings (`أبي`, "yes", "hobby"). The expansion happens at query time only, so stored messages and embeddings do not change and no re-import is needed.

Each FTS row also stores a light stem in a `stems` column (`textnorm.stem_arabic_token`). The definite article `ال` and common suffixes (`ات`, `ون`, `ين`, `ها`, `هم`, `نا`, `كم`, `تم`, `تن`, `ة`, and short pronoun endings) are stripped conservatively. Queries search both the normalized text and the stems, so "التقرير" and "تقرير" match. Tokens already covered by a phrase expansion stay whole, so "وش صار" does not also match a lone "صار". Older databases get the `stems` column and a repopulated FTS table automatically on connect (`storage._migrate_fts`).

### Why two vector tables?

- `vec_messages` is faster and smaller when `sqlite-vec` is installed.
- `message_vectors` makes sure the tool works without the extension (cosine search in Python), and is also used to find which messages need embedding.

When a vector is added, a copy is written to both tables. On search, `vec0` is used if present, otherwise the portable scan. The `float32` format is standard in both cases.

### Protection against mixing models

Stored in `meta`:

- `embed_dim`: vector dimension.
- `embed_backend`: `hash` or `fastembed`.
- `embed_model`: model name.

If you try to add vectors with a different dimension, backend, or model, `embed_pending` refuses the operation with a clear message that asks for `pamyat embed --reset`. In search mode, a warning appears and only FTS results are used instead of mixing incompatible vectors.

## Hybrid search

1. **FTS5**: the best `candidate_limit = max(k*5, 50)` messages by BM25.
2. **Vectors**: the nearest `candidate_limit` messages to the query vector.
3. **RRF**: `score(id) = Σ 1/(60 + rank)` across both lists.
4. **Display**: the top `k` results with the original message data.

RRF needs no normalization of BM25 scores or distances, so it works with any backend (`vec0` with L2 distance or portable cosine).

When you pass `--chat`, `--sender`, `--since`, or `--until`, both lists are filtered before fusion. The keyword query filters in SQL. Date bounds are inclusive, comparing the `YYYY-MM-DD` prefix of the stored ISO timestamp, and are parsed by the shared `normalize_date_range` helper that `search`, `export`, and the MCP `search_chats` tool all use. Filtered `vec0` queries over-fetch candidates so the top `k` results still have enough headroom after filtering.

## Topic timeline

`pamyat topics` (and the MCP `topic_timeline` tool) builds a read-only timeline from `messages`; nothing new is stored and no model or network is used.

1. Rows are filtered in SQL by `--chat`, `--platform`, and the inclusive `--since` / `--until` bounds, then grouped per `(platform, chat_id)` in chronological order.
2. Within each chat, consecutive messages stay in the same topic while the quiet gap between them is at most `--gap` hours (default 6). A larger gap starts a new topic, so topics never mix chats.
3. Each topic records its start/end timestamps, message count, participants (most frequent senders first), first sender, first message, and up to five keywords ranked by how many messages contain them.
4. Keywords are normalized with the shared Arabic rules (alef/yaa/taa marbuta variants and diacritics), then grouped across common prefixes (`ال`, `وال`, `فال`, `بال`, `كال`, `لل`, and leading `و`/`ف` when the rest is long enough) so `السفر` and `سفر` count as one keyword. The most frequent readable spelling is shown. Arabic and English stop words, fillers, pure numbers, laughs, and repeated-character tokens are skipped.
5. Topics from all selected chats are merged in chronological order. `--limit` keeps the latest topics (default 20, max 200), while `total` still reports how many were found.

## Embeddings

- **Default semantic:** `fastembed` with `intfloat/multilingual-e5-small` (384 dimensions). It supports Arabic and multiple languages.
- **Fallback `hash`:** stable hashing (BLAKE2b) of message words, word letter trigrams, and word bigrams into a 384-dimension vector, then L2 normalization. It needs no download and no network, and fits fast search for shared vocabulary. It does not understand synonyms, so it is not a replacement for the multilingual model for real semantic search.

The embedded text is `"{sender}: {text}"` so that searches like "وعود أحمد" get stronger.

## Import

- **WhatsApp:** automatic detection of the Android format (`date - sender: text`) and the iOS format (`[date] sender: text`). It supports `ص/م` and `AM/PM`, seconds, and multiple date formats, joins following lines as a continuation of the previous message, and skips system messages.
- **Telegram:** Desktop JSON (a list of messages or an object with `messages`), plain text or a list of parts, skips service messages and messages with no text. Desktop HTML exports (`messages.html`) are also parsed: service messages are skipped, `joined` messages reuse the previous sender, `<br>` becomes a newline, HTML entities are unescaped, and the chat name comes from `<title>` (or `--chat`).
- **Discord:** DiscordChatExporter JSON. A JSON file with a `channel` object next to `messages` is detected as Discord instead of Telegram. Keeps `Default` and `Reply` messages with text, uses the author's nickname when present (falling back to the username), and skips system events and attachment-only messages.
- **Signal:** Signal Desktop plain-text export (`[YYYY-MM-DD, HH:MM:SS] Sender: text`). A `.txt` file whose first lines match that header is detected as Signal instead of WhatsApp. Joins following lines as a continuation of the previous message and skips system lines without a sender.
- **Fingerprint:** SHA-256 over `(platform, chat_id, sender, timestamp, text)`. Re-importing does not repeat messages.

## Summaries

`summarize/ollama_client.py` checks that the address is local, then sends:

```json
{ "model": "granite3.2:8b", "prompt": "...", "stream": false }
```

to `POST /api/generate`. The summary prompt asks for fixed Arabic sections in order (`ملخص`, `القرارات`, `الوعود والالتزامات`, `المواعيد`, `نقاط مفتوحة`), tells the model to skip empty sections and not invent information, and includes one short example. Texts longer than 12,000 characters are clipped from the start (we keep the newest part) to avoid exceeding the context. Task extraction asks for pure JSON, cleans Markdown fences, and if parsing fails shows a clear error instead of crashing.

## MCP server

`pamyat mcp` starts a Model Context Protocol server over stdio using the optional `mcp` SDK (`pip install 'pamyat[mcp]'`). It is a thin wrapper around the same functions as the CLI, and binds the current `Settings` (database path, embedding backend, local Ollama URL) once at startup.

| Tool | Backed by | Purpose |
|---|---|---|
| `search_chats` | `search/service.run_search` | Keyword, semantic, or hybrid search with the same `chat`, `sender`, `since`, `until`, and `limit` filters; returns the same shape as `pamyat search --json` |
| `list_chats` | `storage.list_chats` | Chats with platform, message count, and first/last timestamps |
| `chat_stats` | `storage.stats` | Database statistics and whether `sqlite-vec` is active |
| `topic_timeline` | `topics.build_timeline` | Per-chat topic bursts with keywords and participants; same filters plus `gap_hours` and `limit`, returning the same shape as `pamyat topics --json` |
| `summarize_chat` | `summarize/ollama_client` | Fixed-section Arabic summary through local Ollama |
| `extract_tasks` | `summarize/ollama_client` | Commitments as `who` / `what` / `when` tasks through local Ollama |

The embedding model is loaded once per server process and reused across searches; `topic_timeline` needs no model at all. Validation errors and local Ollama failures come back as MCP tool errors with a readable message instead of crashing the server. No chat data leaves the device; only the loopback Ollama URL is contacted, and only when a summary or task tool is called.

## Growth direction

- OCR: an optional local-only stage before import that extracts text from screenshots. See [design-arabic-ocr.md](design-arabic-ocr.md).
- A desktop shell is not planned for now (Tauri v2 was closed as not planned in #41).
