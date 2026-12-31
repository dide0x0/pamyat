## 0.10.3 - 2026-12-31

- Slack importer now imports edited messages (`message_changed` subtype) using the edited text, and skips deleted messages.

## 0.10.2 - 2026-12-31

- Slack importer extracts text from Block Kit blocks when a message has no body text.
- Slack importer keeps attachment and file summaries for body-less messages.

## 0.10.1 - 2026-12-31

- Slack importer: messages with no body text but with attachments or files now import their attachment fallback/title and file names instead of being skipped.
- Added a test for the new Slack attachment fallback behavior.

# Changelog

## 0.10.0 - 2026-12-31

- New local OCR for chat screenshots: `pamyat ocr <image>` extracts text with a local Tesseract binary (`--lang`, `--format text|whatsapp`, `--date`, `--json`), and `pamyat import` accepts `.png`, `.jpg`, `.jpeg`, `.webp`, `.tif`, and `.tiff` images through the new `screenshot` platform (sender `OCR`, JPEG EXIF `DateTimeOriginal` or file mtime, chat name from the file stem or `--chat`).
- OCR results are cached in `ocr_cache` by image SHA-256, engine, engine version, and language. Screenshot fingerprints use the image hash plus engine and version, so re-imports stay idempotent and do not rerun Tesseract.
- `pamyat doctor` reports whether Tesseract is installed. OCR is fully local: no cloud OCR, no network calls, and no new core dependencies.
- Docs: README, Arabic README, architecture, FAQ, privacy, MCP guide, troubleshooting, and the OCR design note updated.
- Lint: `ruff check .` is clean.

## 0.9.0 - 2026-12-29

- Security: database file is created with mode `0600` (owner-only), including WAL/shm files.
- Security: HTTP requests to Ollama disable environment proxy settings (`trust_env=False`).
- Security: CSV export sanitizes cells starting with `=`, `+`, `-`, or `@` (formula injection).
- Correctness: vec search falls back to cosine scan when filters yield fewer than `k` results.
- Correctness: `_migrate_fts` no longer swallows `sqlite3.Error` (logged and re-raised).
- Correctness: platform is validated before search in CLI and MCP with clear errors.
- Performance: cache sqlite-vec availability per connection.
- Correctness: cosine distance checks vector dimensions explicitly.
- Security docs: supported version updated to `0.9.x`.
- Robustness: Telegram timestamps use UTC; Slack ts parsing guarded; topics skip corrupt timestamps; Windows-1252 tried before Windows-1256; fetch_messages keeps input order; WhatsApp sender validation.
- Performance: streaming for topics selection, embed_pending, migrate FTS, and summarize formatting (default 100K cap).
- Performance: batched vector inserts via `add_many` (100-500 per batch).
- Docs: README Privacy section, privacy.md updates, CI matrix installs sqlite-vec for KNN coverage.
- Tests: 145+ passed (3 skipped when sqlite-vec is absent).
- Note: external-content FTS table (`content=messages`) deferred due to migration risk.

## 0.8.0 - 2026-12-29

- Search queries now accept inline filters and operators: `from:NAME` (`من:`), `chat:NAME` / `in:NAME` (`في:`), `platform:NAME` (`منصة:`), `since:YYYY-MM-DD` (`منذ:`), and `until:YYYY-MM-DD` (`حتى:`), plus `"exact phrases"` and `-word` / `-"phrase"` exclusions. Inline filters work in hybrid, keyword, and semantic modes, must agree with any matching flags, and quoted phrases match consecutive words. Exclusions apply before ranking, and single-word exclusions also match Arabic stems (`-تقرير` removes `التقرير`).
- Queries made only of filters or exclusions now list matching messages newest first and do not load the embedding model. `pamyat search` gains `--platform`, and terminal results show each message's `#id` for use with the new context command.
- New `pamyat context <id>` command shows one message with up to `--before` and `--after` neighbors from the same chat and platform (default 2 each, maximum 50), with `--json` output. The MCP server exposes the same data as `message_context`.
- New `pamyat people` command ranks senders by message count and shows each person's chat count, platforms, and first/last message dates, with `--chat`, `--platform`, `--since`, `--until`, `--limit` (default 50, maximum 500), and `--json`. The MCP server exposes it as `list_people`.
- New Slack importer for workspace export folders, single channel folders, and daily `.json` files. It resolves user and channel mentions through `users.json` and `channels.json`, keeps link labels, decodes HTML entities, skips join/leave and other system events, and stores timestamps in UTC. Slack joins WhatsApp, Telegram, Discord, and Signal in `--platform` filters, topics, people, export, and search.
- `pamyat import` now expands folders of mixed exports recursively; Slack export folders are imported whole, hidden entries are skipped, and symlink loops are guarded.
- New standalone HTML export: `pamyat export --chat NAME --format html` writes a self-contained page with inline CSS, no scripts or external resources, right-to-left layout for Arabic chats, `dir="auto"` text blocks, and HTML escaping for every archive value.
- MCP server now exposes eight tools (`search_chats` with inline syntax and `platform`, `message_context`, `list_people`, and the existing five), and filter-only searches skip loading the embedding model. README, Arabic README, FAQ, MCP guide, architecture notes, privacy notes, and contributor guide updated.
- Added offline tests for query syntax, context, people, Slack imports, HTML export, and the new CLI/MCP flows (137 tests total, including the MCP stdio tests).

## 0.7.0 - 2026-12-29

- Telegram Desktop HTML exports (`messages.html`) now import alongside JSON, with automatic format detection, service-message skipping, joined-message sender reuse, `<br>` line breaks, HTML entity decoding, and chat name from `<title>` (#29, #39).
- Keyword search now stores and queries a light Arabic stem for every word, so forms such as "التقرير" and "تقرير" match in both directions, and "المعلمين" matches "معلمة" (#32, #39). Older databases are migrated automatically on the next run.
- Phrase expansions stay whole: "وش صار" no longer also matches a lone "صار" through stemming. Query tokens that are already stems also search the stems column, so searching "تقرير" finds "التقرير".
- CI now runs the test suite on Windows with Python 3.11–3.13 (#37, thanks @trydavidqix), and GitHub Actions are pinned to full commit SHAs.
- New MCP setup guide for Cursor and Claude Desktop in `docs/mcp.md` (#36, thanks @MalcolmChen97); the install command now uses `pip install "pamyat[mcp]"`.
- New troubleshooting guide in `docs/troubleshooting.md` (#30, #38) and corrected README, Arabic README, FAQ, and architecture docs for Telegram HTML, stemming, command names, and MCP tools.
- `docs/design-arabic-ocr.md` rewritten as a local-only design note; cloud OCR options were removed.
- Added tests for Telegram HTML exports, Arabic stemming, and the FTS `stems` migration (80 tests total).
- Added a Dependabot config and attach the wheel and sdist to GitHub releases automatically.

## 0.6.2 - 2026-12-27

- `pamyat --version` now reports the installed version. The 0.6.1 wheel reported `0.6.0` because `__version__` was not bumped with `pyproject.toml`.
- No other changes.

## 0.6.1 - 2026-12-27

- First release on PyPI. `pip install pamyat` now works, and the README install section points to it.
- Publishing runs from a GitHub release through `publish.yml` with a PyPI trusted publisher, so no API token is stored.
- Adds an Arabic README with a language switch, a good first issue template, a security policy.
- No code changes.

## 0.6.0 - 2026-12-27

- New `pamyat topics` command: builds a local topic timeline by splitting each chat into bursts of messages separated by more than `--gap` quiet hours (default 6). Every topic shows its time range, message count, participants, top keywords, first sender, and first message.
- `pamyat topics` accepts `--chat`, `--platform`, `--since`/`--until`, `--gap`, `--limit` (latest topics, default 20), and `--json`, with the same date validation as search and export. It needs no embeddings, Ollama, or network.
- New MCP tool `topic_timeline` returns the same payload as `pamyat topics --json`, with `chat`, `platform`, `since`, `until`, `gap_hours`, and `limit` arguments.
- Keywords merge Arabic spelling variants and common prefixes (`ال`, `وال`, `بال`, `لل`, and leading `و`/`ف`), skip Arabic and English stop words, fillers, and laughter, and show the most common readable spelling.
- `pamyat demo` suggests `topics` as a next command; README, FAQ, architecture notes, privacy notes, and contributor guide updated.

## 0.5.1 - 2026-12-27

- Removed the external project website link from the README. The project lives on GitHub only.
- README and FAQ install links now point to the 0.5.1 wheel.

## 0.5.0 - 2026-12-27

- New `pamyat mcp` command: a local MCP server over stdio for Claude Desktop, Cursor, and other agents. It exposes `search_chats`, `list_chats`, `chat_stats`, `summarize_chat`, and `extract_tasks` through the optional `pamyat[mcp]` extra.
- The MCP server reuses the CLI search and Ollama helpers, caches the embedding model per process, and reports validation and Ollama errors as tool errors.
- `pamyat export` accepts inclusive `--since YYYY-MM-DD` and `--until YYYY-MM-DD` date filters in Markdown, JSON, and CSV, and combines with `--platform` and `--output` (#26, thanks @maxlongartist).
- Date bounds are validated by one shared helper in the search service, so `search`, `export`, and MCP errors match.
- `pamyat doctor` now shows whether the optional MCP SDK is installed.
- CI runs the MCP tests in a separate job with the `mcp` extra installed.
- README, FAQ, architecture notes, privacy notes, and contributor guide updated for MCP and export date filters; README install links now point to the 0.5.0 wheel.

## 0.4.0 - 2026-12-27

- `pamyat search --sender NAME` returns only messages from that sender (exact match) in hybrid, fts, and semantic modes, and combines with `--chat`, `--since`/`--until`, `--limit`, and `--json` (#21, thanks @Kartikey22196).
- `pamyat export` accepts `--format csv` to write one chat as CSV (`timestamp,sender,text`) to stdout or a file, with standard quoting for commas, quotes, and newlines (#22, thanks @moaedsamer).
- Keyword search now applies `--chat`, `--sender`, and date filters in SQL before the limit, so a quiet sender in a busy chat is no longer missed.
- README, FAQ, architecture notes, and the contributor guide updated for `--sender` and CSV export.
- README install links now point to the 0.4.0 wheel.

## 0.3.0 - 2026-12-26

- `pamyat search` accepts inclusive `--since YYYY-MM-DD` and `--until YYYY-MM-DD` date filters in hybrid, fts, and semantic modes, and combines them with `--chat`, `--limit`, and `--json` (#16, thanks @k9ddo).
- Summaries use fixed Arabic sections (`ملخص`, `القرارات`, `الوعود والالتزامات`, `المواعيد`, `نقاط مفتوحة`) and skip empty ones (#13, thanks @iam-shivanshu).
- Keyword search expands more Gulf, Egyptian, and Levantine dialect words and phrases, such as `شلون` → `كيف`, `وين` → `أين`, `امتى` → `متى`, `شو` → `ماذا`, `امبارح` → `أمس`, and `وايد` → `كثير`; ambiguous words such as `إيه` and `هواية` stay literal (#14, thanks @k9ddo).
- Added importer edge-case tests for WhatsApp, Telegram, Discord, and Signal exports (#15, thanks @Song-d-s).
- README, FAQ, and architecture notes updated for date filters, summary sections, and the expanded dialect list.
- README install links now point to the 0.3.0 wheel.

## 0.2.2 - 2026-12-22

- New Discord importer for DiscordChatExporter JSON exports, auto-detected on import and with `--platform discord` (#1, thanks @k9ddo).
- New Signal importer for Signal Desktop `.txt` exports, auto-detected on import and with `--platform signal` (#2, thanks @k9ddo).
- Keyword search expands common Arabic dialect words and phrases, for example "ابغى" → "أريد" and "وش صار" → "ماذا حدث" (#3, thanks @k9ddo).
- `pamyat export` accepts `--platform whatsapp|telegram|discord|signal` to choose a chat when the same name exists on more than one platform (#7, thanks @k9ddo).
- README, FAQ, architecture notes, and CLI help updated for Discord, Signal, and dialect search.
- README install links now point to the 0.2.2 wheel.

## 0.2.1 - 2026-12-21

- `pamyat export` accepts `--output` / `-o` to write the export to a file instead of stdout (#6, thanks @k9ddo).
- `export` reports write errors cleanly instead of a traceback.
- README install links now point to the 0.2.1 wheel.

## 0.2.0 - 2026-12-21

- New `pamyat export` command: write one chat to stdout as Markdown or JSON (#5, thanks @kr1shhna).
- `export --chat` trims surrounding whitespace.
- README install links now point to the 0.2.0 wheel.

## 0.1.0 — 2026-12-19

First release.

- Import WhatsApp chats `.txt` (Android and iOS, Arabic/English, multi-line messages).
- Import Telegram chats `.json` with combined text and service-message skipping.
- Local storage in SQLite with FTS5 and Arabic normalization for search.
- Hybrid search: BM25 + vectors + RRF fusion.
- Support for `sqlite-vec` when available, with a portable cosine fallback.
- Multilingual `fastembed` embeddings, and a `hash` fallback that works without model downloads.
- Arabic summaries and commitment extraction through local Ollama.
- Commands: `import`, `embed`, `search`, `summarize`, `tasks`, `chats`, `stats`, `doctor`, `demo`.
- Protection against mixing models and backends, and network addresses limited to `localhost`.
- 23 tests that run without internet.
