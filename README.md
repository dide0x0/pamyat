# Память

[![CI](https://github.com/dide0x0/pamyat/actions/workflows/ci.yml/badge.svg)](https://github.com/dide0x0/pamyat/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/dide0x0/pamyat?color=2dd4bf)](https://github.com/dide0x0/pamyat/releases)
[![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-3776ab.svg)](pyproject.toml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

[العربية](README.ar.md) · **English**

![Память — search your WhatsApp, Telegram, Discord, and Signal chats locally](docs/assets/banner.svg)

> **Search years of WhatsApp, Telegram, Discord, and Signal chats in natural language — without your data leaving your device.**

**Память** (Russian for "memory") is a fully local command-line tool. It imports chat exports from WhatsApp, Telegram, Discord, and Signal, builds a hybrid index (keywords + semantic) inside one SQLite file, and answers your questions in natural language. Use it from the terminal, or connect local agents through the built-in MCP server. No account, no API, no keys, and no connection outside your device.

```bash
pip install https://github.com/dide0x0/pamyat/releases/latest/download/pamyat-0.6.0-py3-none-any.whl
pamyat demo
```

`pamyat demo` builds a sample database in seconds and answers a first question — with no setup.

![pamyat demo terminal output](docs/assets/demo.svg)

---

## The problem

- Literal search gets lost among thousands of messages: you type one word and cannot find what you need.
- Natural questions like "When did we agree on the travel date?" or "What did Ahmed promise about the project?" get no answer from traditional search.
- Most tools upload your chats to the cloud.
- Existing tools are either for one system (macOS) or do not combine WhatsApp, Telegram, Discord, and Signal with good Arabic support.

**Память** solves all of this in one light tool: export file + SQLite + hybrid search + local summaries.

## Features

| Feature | Description |
|---|---|
| Flexible import | WhatsApp `.txt` (Android and iOS, Arabic/English, multi-line messages), Telegram `.json`, Discord (DiscordChatExporter JSON), and Signal Desktop `.txt` |
| Hybrid search | FTS5 (BM25) + vectors (`sqlite-vec` or a portable fallback) + RRF fusion; optional `--since` / `--until` date range and `--sender` in every mode |
| Topic timeline | `pamyat topics` splits each chat into bursts separated by quiet gaps and labels every topic with keywords, participants, message count, and its first message; optional `--chat`, `--platform`, `--since` / `--until`, `--gap`, and `--limit` |
| Natural language search | "موعد السفر" or "وعود أحمد" with context, date, and sender |
| Arabic dialects | Keyword search expands common dialect words and phrases ("ابغى" → "أريد", "شلون" → "كيف", "وين" → "أين", "شو" → "ماذا") |
| Arabic summaries | Through local Ollama (`granite3.2:8b`) with fixed, skimmable Arabic sections |
| Commitment extraction | "Who promised what and when" as a structured JSON array |
| 100% local | No network except `localhost` for Ollama, and `pamyat doctor` checks that |
| Fallback index | Works fully without model downloads: word and n-gram matching with one command |
| JSON | `--json` for every command that fits integration and automation |
| Local agents (MCP) | `pamyat mcp` serves search, chats, summaries, and tasks to MCP clients over stdio through the optional `pamyat[mcp]` extra |

## Quick start

### 1. Install

The package is on the GitHub releases page. Install the latest wheel:

```bash
# Core (light)
pip install https://github.com/dide0x0/pamyat/releases/latest/download/pamyat-0.6.0-py3-none-any.whl

# Real semantic search + sqlite-vec
pip install "pamyat[semantic] @ https://github.com/dide0x0/pamyat/releases/latest/download/pamyat-0.6.0-py3-none-any.whl"
```

Or install straight from source:

```bash
git clone https://github.com/dide0x0/pamyat.git
pip install "./pamyat[semantic]"
```

Requires Python 3.11 or newer. The core depends only on `typer`, `rich`, and `httpx`. A PyPI release is planned; once it is out, `pip install pamyat` will be enough.

### 2. Try it in 30 seconds

```bash
pamyat demo
```

It imports two sample chats (WhatsApp and Telegram), builds the index, and prints the best results for the question "موعد السفر".

### 3. Import your chats

**WhatsApp:** From the app: open the chat → menu → "More" → "Export chat" → "Without media". You get a `.txt` file.

**Telegram (Telegram Desktop):** Settings → Privacy and Security → "Export my data" → select "Chats" → JSON. You get a `result.json` file.

**Discord:** Use [DiscordChatExporter](https://github.com/Tyrrrz/DiscordChatExporter) (GUI or CLI) to export a channel as JSON. You get a `.json` file.

**Signal (Signal Desktop):** Open the chat → menu → "Export chat" to save it as a `.txt` file.

```bash
pamyat import chat.txt
pamyat import result.json --chat "فريق العمل"
pamyat import general.json --platform discord
pamyat import signal-chat.txt
pamyat import *.txt --platform whatsapp
```

Import is safe to repeat: importing the same file again adds no duplicate messages.

### 4. Build the semantic index

```bash
pamyat embed
```

- With `[semantic]`: uses `fastembed` and the `intfloat/multilingual-e5-small` model (384 dimensions). The model is downloaded once, then works without a network.
- Without it: uses the `hash` fallback index (words + letters) at once.

### 5. Ask

```bash
pamyat search "متى اتفقنا على موعد السفر؟"
pamyat search "وعود أحمد" --chat "العمل" --limit 5
pamyat search "خطة التسويق" --mode semantic
pamyat search "تقرير المشروع" --since 2024-05-01 --until 2024-05-31
pamyat search "موعد السفر" --sender "أحمد"
pamyat search "التقرير" --json
```

`--since` and `--until` take `YYYY-MM-DD`, include both boundary days, and work with `--mode`, `--chat`, `--limit`, and `--json`. `--sender` takes the full name as search results show it, and works with all of these. The same date bounds work with `pamyat export`, for example `pamyat export --chat "Team" --since 2024-05-01 --until 2024-05-31 --format csv`.

### 6. See topics over time

```bash
pamyat topics
pamyat topics --chat "رحلة العمل" --gap 12
pamyat topics --since 2024-05-01 --until 2024-05-31 --json
```

`pamyat topics` groups each chat into topics: bursts of messages separated by more than `--gap` quiet hours (default 6). Every topic shows its time span, participants, top keywords, and first message. Use `--limit` to keep the latest topics (default 20), and `--platform` with `--chat`, `--since`, and `--until` to narrow the timeline. It runs fully offline, with no model or Ollama.

### 7. Summarize and extract commitments (optional, through Ollama)

```bash
# Install Ollama from https://ollama.com, then:
ollama pull granite3.2:8b

pamyat summarize --chat "رحلة العمل"
pamyat summarize --last 100 --json
pamyat tasks --chat "فريق العمل"
```

Summaries use fixed Arabic sections (`ملخص`, `القرارات`, `الوعود والالتزامات`, `المواعيد`, `نقاط مفتوحة`) and skip empty ones.

Example `tasks` output:

```json
[
  { "who": "أحمد", "what": "حجز تذاكر الطيران", "when": "اليوم" },
  { "who": "سارة", "what": "تجديد جوازات السفر", "when": "قبل يوم الثلاثاء" }
]
```

### 8. Use from local agents (optional, MCP)

`pamyat mcp` runs a local [Model Context Protocol](https://modelcontextprotocol.io) server over stdio so MCP clients such as Claude Desktop, Cursor, or other local agents can search your chats and ask for summaries:

```bash
pip install "pamyat[mcp] @ https://github.com/dide0x0/pamyat/releases/latest/download/pamyat-0.6.0-py3-none-any.whl"
pamyat mcp
```

Example client configuration (if you do not use the default database, put `"--db", "/path/to/pamyat.db"` before `"mcp"` in `args`):

```json
{
  "mcpServers": {
    "pamyat": {
      "command": "pamyat",
      "args": ["mcp"]
    }
  }
}
```

The server exposes `search_chats`, `list_chats`, `chat_stats`, `topic_timeline`, `summarize_chat`, and `extract_tasks`. Search and topics run locally like the rest of the CLI; summaries and tasks still go only to local Ollama.

See [MCP setup](docs/mcp.md) for Cursor and Claude Desktop configuration, including `--db` before `mcp`, the tool arguments, and the missing-extra error.

## Commands

| Command | Purpose |
|---|---|
| `pamyat demo` | Instant trial with bundled data |
| `pamyat import PATH...` | Import WhatsApp, Telegram, Discord, or Signal files |
| `pamyat embed [--reset]` | Build or rebuild embeddings |
| `pamyat search QUERY` | Hybrid/literal/semantic search with `--chat`, `--sender`, `--since`, `--until`, `--limit`, and `--json` |
| `pamyat topics [--chat NAME] [--platform PLATFORM] [--since YYYY-MM-DD] [--until YYYY-MM-DD] [--gap HOURS] [--limit N] [--json]` | Topic timeline: bursts of messages with keywords, participants, and first message |
| `pamyat summarize` | Summarize a chat in Arabic |
| `pamyat tasks` | Extract commitments as JSON |
| `pamyat chats` | List chats and message counts |
| `pamyat export --chat "Team" --format md [--platform PLATFORM] [--since YYYY-MM-DD] [--until YYYY-MM-DD] [--output FILE]` | Export one chat to stdout or a file (`md`, `json`, or `csv`) |
| `pamyat stats` | Database statistics |
| `pamyat doctor` | Check the local setup and optional parts |
| `pamyat mcp` | Serve search, chats, topics, summaries, and tasks to local agents over MCP (stdio); needs `pamyat[mcp]` |
| `pamyat --version` | Show the version |

Global option: `--db PATH` to choose the database file (default `~/.pamyat/pamyat.db`).

## Privacy

- Storage is local in one SQLite file: `~/.pamyat/pamyat.db`.
- No code sends data to an external server.
- `PAMYAT_OLLAMA_URL`, `PAMYAT_EMBED_MODEL`, and other settings only allow `localhost` / `127.0.0.1` / `::1` addresses.
- `fastembed` may download the model once from the internet on first use; after that it works locally. To block any connection, use `PAMYAT_EMBED_BACKEND=hash`.
- `pamyat doctor` shows the state of Ollama, sqlite-vec, and the model, and connects to no non-local address.
- `.db` files are excluded in `.gitignore`. Do not share your database.

More details in [docs/privacy.md](docs/privacy.md).

## Why not whatsapp-total-recall?

| | Память | whatsapp-total-recall |
|---|---|---|
| System | Windows / macOS / Linux | macOS only |
| Source | Official export file | Direct database reading |
| Platforms | WhatsApp + Telegram + Discord + Signal | WhatsApp |
| Search | Hybrid (keywords + semantic) | Limited literal/semantic |
| Summaries | Local through Ollama | Not mentioned |
| Arabic | Arabic normalization and dialect variants for search | Not optimized |

## How it works

```
┌─────────────────────────────────────────┐
│              User interfaces            │
│  CLI (Typer) │ Tauri App │ MCP Server   │
└──────────────────┬──────────────────────┘
                   │
┌──────────────────▼──────────────────────┐
│              Service layer              │
│ Importer │ Indexer │ Searcher │ Summ.   │
└──────────────────┬──────────────────────┘
                   │
┌──────────────────▼──────────────────────┐
│        One SQLite file (pamyat.db)      │
│ messages │ FTS5 │ vec0 │ summaries      │
└─────────────────────────────────────────┘
```

1. **Importer** turns the file into `Message(platform, chat_id, sender, timestamp, text)` and removes duplicates with a SHA-256 fingerprint.
2. **FTS5 index** stores normalized text (removes diacritics and unifies alef, yaa, and taa marbuta) and expands common dialect words and phrases in the query ("ابغى" → "أريد", "شلون" → "كيف", "وش صار" → "ماذا حدث"), so it finds "احمد" and "أحمد", "موعدُ" and "موعد" alike.
3. **Semantic index** stores one vector per message in `sqlite-vec` (`vec0`) with a portable copy in `message_vectors`.
4. **Hybrid search** merges the FTS5 ranking and the KNN ranking through Reciprocal Rank Fusion: `Σ 1/(60 + rank)`.
5. **Summaries** send the chat text to local Ollama only, asking for the fixed Arabic sections.
6. **Topic timeline** splits each chat at quiet gaps and labels each burst with its most common keywords, participants, and first message.

Details in [docs/architecture.md](docs/architecture.md).

## Tech stack

| Layer | Choice |
|---|---|
| Language | Python 3.11+ |
| CLI | `typer` + `rich` |
| Database | SQLite + FTS5 + `sqlite-vec` (optional) |
| Embeddings | `multilingual-e5-small` through `fastembed` (optional) + built-in `hash` fallback |
| Summaries | Ollama + `granite3.2:8b` |
| Local agents | MCP over stdio (optional `mcp` extra) |
| Interface later | Tauri v2 + `tauri-plugin-sql` |

## Settings

| Variable | Default | Meaning |
|---|---|---|
| `PAMYAT_DB` | `~/.pamyat/pamyat.db` | Database path |
| `PAMYAT_EMBED_BACKEND` | `auto` | `auto`, `fastembed`, or `hash` |
| `PAMYAT_EMBED_MODEL` | `intfloat/multilingual-e5-small` | Embedding model (alternatives: `intfloat/multilingual-e5-large` or `BAAI/bge-m3`) |
| `PAMYAT_OLLAMA_URL` | `http://localhost:11434` | Local Ollama address only |
| `PAMYAT_OLLAMA_MODEL` | `granite3.2:8b` | Summary model (lighter alternative: `granite3.2:2b`) |

> If you change the model or backend after building embeddings, run `pamyat embed --reset`. The tool refuses to mix vectors from different models and tells you so.

## Development

```bash
git clone https://github.com/dide0x0/pamyat.git
cd pamyat
python -m venv .venv
source .venv/bin/activate   # on Windows: .venv\Scripts\activate
pip install -e ".[dev]"
pytest
```

The project tests need no internet, no Ollama, and no `sqlite-vec`; all of them run with the built-in fallback. The MCP tests in `tests/test_mcp.py` need the optional SDK and are skipped without it; install `-e ".[dev,mcp]"` to run them too.

### Project layout

```
pamyat/
├── pyproject.toml
├── README.md
├── LICENSE
├── CONTRIBUTING.md
├── src/pamyat/
│   ├── cli.py              # Typer commands
│   ├── config.py           # Settings and localhost checks
│   ├── mcp_server.py       # MCP server for local agents
│   ├── models.py           # Message
│   ├── storage.py          # SQLite + sqlite-vec loading
│   ├── textnorm.py         # Shared Arabic normalization
│   ├── topics.py           # Local topic timeline and keywords
│   ├── data/               # Sample chats
│   ├── importers/
│   │   ├── base.py
│   │   ├── whatsapp.py
│   │   ├── telegram.py
│   │   ├── discord.py
│   │   └── signal.py
│   ├── index/
│   │   ├── schema.sql
│   │   ├── embedder.py
│   │   └── indexer.py
│   ├── search/
│   │   ├── fts.py
│   │   ├── vector.py
│   │   ├── hybrid.py
│   │   └── service.py
│   └── summarize/
│       └── ollama_client.py
├── tests/
└── docs/
```

## Roadmap

- [x] WhatsApp, Telegram, Discord, and Signal importers + FTS5 + hybrid search + RRF
- [x] Arabic summaries and commitment extraction through Ollama
- [x] `demo` and `doctor` commands and tests
- [x] Arabic dialect and spelling variants in keyword search
- [x] Search date filters and structured Arabic summary sections
- [x] Sender filter, CSV export, and export `--since`/`--until` date filters
- [x] MCP server to use Память from local agents
- [x] Topic timeline
- [ ] Arabic OCR for screenshots (optional)
- [ ] Tauri v2 desktop interface
- [ ] PyPI release

## Contributing

Contributions are welcome. Read [CONTRIBUTING.md](CONTRIBUTING.md).
Look for open [good first issues](https://github.com/dide0x0/pamyat/labels/good%20first%20issue), or open a discussion with an idea for search, summaries, or a new importer.

Questions and ideas are welcome in [Discussions](https://github.com/dide0x0/pamyat/discussions).
For common questions, see the [FAQ](docs/faq.md).

## Contributors

Thanks to everyone who has contributed:

- [@kr1shhna](https://github.com/kr1shhna) — the `pamyat export` command
- [@k9ddo](https://github.com/k9ddo) — export `--output` and `--platform` options, the Discord and Signal importers, Arabic dialect search, and `search --since`/`--until` date filters
- [@iam-shivanshu](https://github.com/iam-shivanshu) — fixed-section Arabic summary prompt
- [@Song-d-s](https://github.com/Song-d-s) — importer edge-case tests
- [@Kartikey22196](https://github.com/Kartikey22196) — `search --sender` filter and SQL-side search filtering
- [@moaedsamer](https://github.com/moaedsamer) — CSV export for `pamyat export`
- [@maxlongartist](https://github.com/maxlongartist) — `--since`/`--until` date filters for `pamyat export`

## License

MIT — see [LICENSE](LICENSE).
