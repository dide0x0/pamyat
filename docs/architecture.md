# Architecture

## Principle

Few layers, one responsibility per layer, and one SQLite file. Adding a new platform means adding one new importer file, not a rewrite.

## Overview

```
CLI (Typer) + MCP server (mcp_server.py, stdio)
   │
   ├── import  → importers/ (files, Slack folders, or screenshots via ocr.py) → storage.insert_message → messages + messages_fts
   ├── ocr     → ocr.py → local Tesseract binary or OcrEngine → text / WhatsApp-format output
   ├── embed   → index/embedder → index/indexer → message_vectors (+ vec_messages)
   ├── search  → search/query → search/fts + search/vector → search/hybrid (RRF)
   ├── context → context.py → same-chat neighbors from storage
   ├── people  → people.py → per-sender counts from storage
   ├── topics  → topics.py → per-chat quiet-gap bursts → keywords/participants
   ├── summarize/tasks → summarize/ollama_client → localhost Ollama
   ├── export  → storage.iter_messages → platform + date filters → md/json/csv/html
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
| `ocr_cache` | Local OCR results keyed by image SHA-256, engine, engine version, and language |
| `meta` | Vector dimension, backend, and model name |

### Why a separate FTS5 with normalized text?

FTS5 with `remove_diacritics 2` removes diacritics, but it does not unify "أحمد/احمد", "سنة/سنه", or "مستشفى/مستشفي". So we normalize the text and the query with the same function `normalize_for_search`:

- Remove diacritics, tatweel, and invisible characters.
- Unify `أ إ آ ٱ` to `ا`, `ى/ئ` to `ي`, `ؤ` to `و`, and `ة` to `ه`.
- Lowercase letters.

The query is built from normalized words in quotes joined by `OR`, ranked by `bm25()`. Before building it, a small curated table maps common dialect words and phrases to their standard equivalents (`ابغى` → `أريد`, `اللي` → `الذي`, `شلون` → `كيف`, `شو` → `ماذا`, `وش صار` → `ماذا حدث`). Ambiguous words such as `ابي`, `إيه`, and `هواية` are left literal because they also match other common meanings (`أبي`, "yes", "hobby"). The expansion happens at query time only, so stored messages and embeddings do not change and no re-import is needed.

Each FTS row also stores a light stem in a `stems` column (`textnorm.stem_arabic_token`). The definite article `ال` and common suffixes (`ات`, `ون`, `ين`, `ها`, `هم`, `نا`, `كم`, `تم`, `تن`, `ة`, and short pronoun endings) are stripped conservatively. Queries search both the normalized text and the stems, so "التقرير" and "تقرير" match. Tokens already covered by a phrase expansion stay whole, so "وش صار" does not also match a lone "صار". Older databases get the `stems` column and a repopulated FTS table automatically on connect (`storage._migrate_fts`).

## Query syntax

`search/query.py` parses one raw search string into free text, quoted phrases, exclusions, and filters (`sender`, `chat`, `platform`, `since`, `until`). English and Arabic operator names (`from:` / `من:`, `chat:` / `in:` / `في:`, `platform:` / `منصة:`, `since:` / `منذ:`, `until:` / `حتى:`) map to the same fields. Values with spaces can be quoted, with backslash escapes inside quotes. Duplicate filters are allowed only when they carry the same value; an invalid platform, date, quote, or negated filter raises `ValueError` with a readable message.

`search/service.run_search` merges inline filters with the explicit arguments. If the two disagree, it raises `ValueError` instead of guessing; the CLI and MCP tools show that message directly. Filters actually applied are passed to both FTS and vector search.

- **Words and phrases:** free words run through the usual FTS expansion and stemming. A quoted phrase becomes an FTS `text : "..."` branch that requires consecutive normalized tokens. For semantic search, free words and quoted phrases are joined into the text sent to the embedder; operators and exclusions are left out.
- **Exclusions:** `-word` and `-"phrase"` become an FTS expression joined to the positive query with `NOT`. Single-word exclusions match the text column or the stems column, so `-تقرير` also removes `التقرير`. For semantic candidates, ids matched by the same exclusion expression are dropped before fusion. When exclusions are present, both keyword and vector searches over-fetch candidates (`max(k * 10, 100)`).
- **Filter-only queries:** a query without free words or phrases but with filters and/or exclusions skips the index entirely and lists matching messages newest first (`ORDER BY timestamp DESC, id DESC`). The embedding model is not loaded for this path.

## Why two vector tables?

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

1. **FTS5**: the best `candidate_limit = max(k*5, 50)` messages by BM25, or `max(k*10, 100)` when exclusions are present.
2. **Vectors**: the nearest `candidate_limit` messages to the query vector.
3. **RRF**: `score(id) = Σ 1/(60 + rank)` across both lists.
4. **Display**: the top `k` results with the original message data.

RRF needs no normalization of BM25 scores or distances, so it works with any backend (`vec0` with L2 distance or portable cosine).

When you pass `--chat`, `--platform`, `--sender`, `--since`, or `--until` (or the same inline filters), both lists are filtered before fusion. The keyword query filters in SQL. Date bounds are inclusive, comparing the `YYYY-MM-DD` prefix of the stored ISO timestamp, and are parsed by the shared `normalize_date_range` helper that `search`, `people`, `topics`, `export`, and the MCP tools all use. Filtered `vec0` queries over-fetch candidates so the top `k` results still have enough headroom after filtering.

## Context and people

`context.get_context(conn, message_id, before=2, after=2)` reads the target row, then fetches up to `before` and `after` neighbors with the same `(platform, chat_id)` ordered by `(timestamp, id)`. It validates a positive integer id and a window from 0 to 50, and raises a readable error when the message does not exist. Identical chat names on different platforms never share a window. The payload has `platform`, `chat_id`, `message`, `before`, and `after`, and is reused by `pamyat context --json` and the MCP `message_context` tool.

`people.list_people(conn, chat_id=..., platform=..., since=..., until=..., limit=...)` groups messages by sender with optional filters and inclusive date bounds. It returns `total` (distinct senders before the limit) and rows sorted by message count and then sender name. Each row has `sender`, `messages`, `chats` (distinct platform + chat pairs), sorted `platforms`, `first_at`, and `last_at`. Limits range from 1 to 500 (default 50). `pamyat people` and the MCP `list_people` tool share this function.

## HTML export

`html_export.render_chat_html(chat, rows)` renders one chat as a single self-contained page: inline CSS, no scripts, no external resources, and `html.escape` on every value that comes from the archive. `looks_rtl` selects `lang="ar" dir="rtl"` when the chat name contains Arabic letters or when Arabic characters make up at least half of the sender and message text; otherwise the page is `lang="en" dir="ltr"`. Every sender name and message body keeps `dir="auto"`, so mixed Arabic and English lines read correctly in either layout. The header shows the message count, time range, and platforms. `pamyat export --format html` writes the page to stdout or to `--output`.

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

The CLI resolves folder arguments before importing: a folder that looks like a Slack export is kept whole, while any other folder is scanned recursively for `.txt`, `.json`, `.html`, `.htm`, and image files (`.png`, `.jpg`, `.jpeg`, `.webp`, `.tif`, `.tiff`). Hidden entries are skipped, resolved paths are tracked to avoid symlink loops, and a folder with no supported files fails with a clear message.

- **WhatsApp:** automatic detection of the Android format (`date - sender: text`) and the iOS format (`[date] sender: text`). It supports `ص/م` and `AM/PM`, seconds, and multiple date formats, joins following lines as a continuation of the previous message, and skips system messages.
- **Telegram:** Desktop JSON (a list of messages or an object with `messages`), plain text or a list of parts, skips service messages and messages with no text. Desktop HTML exports (`messages.html`) are also parsed: service messages are skipped, `joined` messages reuse the previous sender, `<br>` becomes a newline, HTML entities are unescaped, and the chat name comes from `<title>` (or `--chat`).
- **Discord:** DiscordChatExporter JSON. A JSON file with a `channel` object next to `messages` is detected as Discord instead of Telegram. Keeps `Default` and `Reply` messages with text, uses the author's nickname when present (falling back to the username), and skips system events and attachment-only messages.
- **Signal:** Signal Desktop plain-text export (`[YYYY-MM-DD, HH:MM:SS] Sender: text`). A `.txt` file whose first lines match that header is detected as Signal instead of WhatsApp. Joins following lines as a continuation of the previous message and skips system lines without a sender.
- **Slack:** workspace export folder (`users.json`, `channels.json` or `groups.json`, and one folder per channel with daily `YYYY-MM-DD.json` files), a single channel folder, or one daily JSON file. A plain JSON list whose first records look like Slack messages (a `ts` field, no `date`, plus `user`, `subtype`, or `bot_id`) is detected as Slack. Folder detection accepts Slack meta files or daily JSON files one or two levels deep. User mentions resolve to display names from `users.json` (falling back to the mention label or id), channel links become `#name`, links keep their labels as `label (url)`, `mailto:` links without a label show the address, date specials use their label, and HTML entities are decoded. Messages keep subtypes `thread_broadcast`, `bot_message`, `file_share`, and `me_message`; joins, leaves, and other system events are skipped, as are hidden, empty, or timestamp-less messages. Sender falls back from the user's display name to the message `username`, `bot_profile.name`, user id, `bot_id`, then `unknown`. Unix timestamps are stored as naive UTC to the second. The chat name defaults to the channel folder name and can be overridden with `--chat`.
- **Screenshot (local OCR):** `.png`, `.jpg`, `.jpeg`, `.webp`, `.tif`, and `.tiff` images are detected by suffix or `--platform screenshot`. `ScreenshotImporter` runs local Tesseract through `ocr.py` (no network), producing one message per image with `sender="OCR"`, `chat_id` = `--chat` or the file stem, and timestamp from JPEG EXIF `DateTimeOriginal` or file mtime. Empty OCR output is skipped. Results are cached in `ocr_cache` by image SHA-256, engine, engine version, and language, so re-importing the same image does not run Tesseract again. The fingerprint uses the image hash plus engine and version instead of OCR text, keeping re-imports idempotent even if OCR output changes slightly. `pamyat ocr <image>` exposes the same engine directly with text/WhatsApp output and `--json`.
- **Fingerprint:** SHA-256 over `(platform, chat_id, sender, timestamp, text)`, or over `(platform, chat_id, image hash + engine + engine version)` for screenshots. Re-importing does not repeat messages.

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
| `search_chats` | `search/service.run_search` | Keyword, semantic, or hybrid search with inline query syntax and `chat`, `sender`, `platform`, `since`, `until`, and `limit` filters; returns the same shape as `pamyat search --json` |
| `list_chats` | `storage.list_chats` | Chats with platform, message count, and first/last timestamps |
| `chat_stats` | `storage.stats` | Database statistics and whether `sqlite-vec` is active |
| `message_context` | `context.get_context` | One message with its before/after neighbors in the same chat and platform; same shape as `pamyat context --json` |
| `list_people` | `people.list_people` | Senders ranked by message count with chats, platforms, and first/last timestamps; supports `chat`, `platform`, `since`, `until`, and `limit` |
| `topic_timeline` | `topics.build_timeline` | Per-chat topic bursts with keywords and participants; same filters plus `gap_hours` and `limit`, returning the same shape as `pamyat topics --json` |
| `summarize_chat` | `summarize/ollama_client` | Fixed-section Arabic summary through local Ollama |
| `extract_tasks` | `summarize/ollama_client` | Commitments as `who` / `what` / `when` tasks through local Ollama |

The embedding model is loaded once per server process and reused across searches; `message_context`, `list_people`, `list_chats`, `chat_stats`, and `topic_timeline` need no model, and filter-only searches skip it. Validation errors and local Ollama failures come back as MCP tool errors with a readable message instead of crashing the server. No chat data leaves the device; only the loopback Ollama URL is contacted, and only when a summary or task tool is called.

## Growth direction

- OCR: local Tesseract support for screenshots is implemented (`pamyat ocr` and the `screenshot` importer). Additional local engines (Surya, Apple Vision), bubble/sender attribution, and accuracy evaluation remain future work; see [design-arabic-ocr.md](design-arabic-ocr.md).
- A desktop shell is not planned for now (Tauri v2 was closed as not planned in #41).
