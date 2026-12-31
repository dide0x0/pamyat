# FAQ

### Does Память send my chats anywhere?

No. Everything is stored in one SQLite file on your device. The tool only contacts
`localhost` (for Ollama summaries), apart from the one-time embedding model download when
you install the `[semantic]` extra. Screenshot OCR runs the local `tesseract` binary and
never uses a cloud OCR service. See [privacy.md](privacy.md).

### Which WhatsApp exports work?

The `.txt` export from Android and iOS, with or without media. Arabic and English date
formats are supported, including ص/م and AM/PM, 12-hour and 24-hour clocks, and
multi-line messages. The file must be exported **without** media for the text to be clean.

### How do I export from Telegram?

Use Telegram Desktop: Settings → Advanced → Export Telegram data → select "Chats" →
format JSON or HTML. Both work for exported chats. Then run:

```bash
pamyat import result.json
pamyat import messages.html
```

### How do I export from Discord?

Use [DiscordChatExporter](https://github.com/Tyrrrz/DiscordChatExporter) (GUI or CLI) and
export the channel as JSON. Then run:

```bash
pamyat import general.json
```

Messages with empty content (attachments or embeds only) and system events are skipped.

### How do I export from Signal?

Use Signal Desktop: open the chat → menu → "Export chat" to save the conversation as a
`.txt` file. Then run:

```bash
pamyat import signal-chat.txt
```

Each line starts with `[YYYY-MM-DD, HH:MM:SS] Sender: text`, and this is detected
automatically. System lines without a sender are skipped, and following lines are joined
to the previous message.

### How do I export from Slack?

Workspace menu → Tools & settings → Workspace settings → Import/Export Data → Export →
choose a date range. Unzip the download. The folder with `users.json`, `channels.json`,
and the channel folders is the export. You can import the whole workspace export, one
channel folder, or one daily `.json` file:

```bash
pamyat import slack-export/
pamyat import slack-export/general/
pamyat import slack-export/general/2024-05-01.json
```

User mentions and channel links become readable (`@name`, `#channel`), links keep their
labels, HTML entities are decoded, and join/leave and other system events are skipped.
Timestamps are stored in UTC. A folder of mixed exports also imports in one command:

```bash
pamyat import exports/
```

Hidden entries are skipped, Slack export folders are kept whole, and other folders are
scanned for `.txt`, `.json`, `.html`, `.htm`, and image files (`.png`, `.jpg`, `.jpeg`,
`.webp`, `.tif`, `.tiff`).

### Can I import chat screenshots?

Yes, with fully local OCR. Install [Tesseract](https://github.com/tesseract-ocr/tesseract)
and its Arabic language data (`ara`, plus `eng` for mixed text), and make sure `tesseract`
is on `PATH`. Check with `pamyat doctor`, which shows an `OCR (Tesseract)` line. Then
import image files or a folder that contains them:

```bash
pamyat import screenshot.png --chat "فريق العمل"
pamyat ocr screenshot.png --lang ara+eng
pamyat ocr screenshot.png --format whatsapp --date 2025-01-15
```

Each image becomes one message with platform `screenshot` and sender `OCR`. The timestamp
comes from JPEG EXIF `DateTimeOriginal`, falling back to the file modification time; the
chat name is the file name (or `--chat`). Results are cached in the database by image hash,
Tesseract version, and language, so re-importing the same image skips OCR, and importing
the same image again adds no duplicate. `pamyat ocr` supports `--json`, and
`--format whatsapp` prints a synthetic WhatsApp-style line (with `--date` to override the
date) that the WhatsApp importer can read back. Nothing is sent to a cloud OCR service.

### Does OCR need internet or an API key?

No. OCR runs the local `tesseract` binary on your machine. Images and extracted text stay
on your device, and the only network free path is the same as the rest of the tool: no
network for OCR, only `localhost` for Ollama summaries/tasks and an optional one-time
`fastembed` model download.

### Why does search not find a word with a different form?

The FTS index normalizes diacritics and common letter variants (أ/ا، ى/ي، ة/ه), expands
common dialect words and phrases ("ابغى" → "أريد", "اللي" → "الذي", "شلون" → "كيف", "شو" → "ماذا"),
and stores a light stem for each Arabic word. Common prefixes and suffixes are stripped, so
"التقرير" and "تقرير" match, as do "المعلمين" and "معلمة". Ambiguous words such as `إيه`
("yes") and `هواية` ("hobby") stay literal instead of expanding. Stems are conservative:
words that only share letters but have different roots, such as "كتاب" and "كتب", stay
separate. The semantic index (with `pamyat embed` and the `semantic` extra) handles meaning
better. Semantic search works fully offline after the model is downloaded once.

### How do I limit search to a date range?

Use `--since YYYY-MM-DD` and `--until YYYY-MM-DD`. Both bounds are inclusive, and they work in
hybrid, `fts`, and `semantic` modes, with `--chat`, `--platform`, `--sender`, `--limit`,
and `--json`:

```bash
pamyat search "تقرير المشروع" --chat "فريق العمل" --since 2024-05-01 --until 2024-05-31
```

### How do I search one person's messages?

Use `--sender` with the full name as search results show it:

```bash
pamyat search "موعد السفر" --sender "أحمد"
```

You can also write `from:"أحمد"` in the query itself.

### How do I search one platform only?

Use `--platform` with `whatsapp`, `telegram`, `discord`, `signal`, `slack`, or
`screenshot`, or write the filter in the query:

```bash
pamyat search "deploy" --platform slack
pamyat search "deploy platform:slack"
pamyat search "موعد السفر" --platform screenshot
```

### Can I put filters directly in the search query?

Yes. Inline filters work in hybrid, `fts`, and `semantic` modes and match the flags:

```bash
pamyat search 'موعد السفر from:أحمد since:2024-05-01'
pamyat search '"خطة التسويق" -مسودة' --chat "فريق العمل"
pamyat search 'platform:slack from:Ahmed deploy'
```

- `from:NAME` (Arabic `من:`), `chat:NAME` / `in:NAME` (`في:`), `platform:NAME` (`منصة:`),
  `since:` (`منذ:`), and `until:` (`حتى:`).
- Quote values with spaces, for example `from:"Ahmed Ali"`.
- `"exact phrase"` matches consecutive words; `-word` or `-"phrase"` excludes messages.
- An inline filter and its flag must agree. Conflicting values stop with a clear error.
- A query made only of filters or exclusions lists matching messages, newest first, and
  does not load the embedding model.

### How do I read the messages around a search hit?

Search results in the terminal show a `#id` next to each message; the same `id` appears in
`--json` output. Pass it to `pamyat context`:

```bash
pamyat context 42 --before 3 --after 3
```

It prints the message (marked `→`) with up to `--before` and `--after` neighbors from the
same chat on the same platform. The default is 2 on each side and the maximum is 50.
`--json` returns `platform`, `chat_id`, `message`, `before`, and `after`.

### How do I see who is most active in my archive?

`pamyat people` ranks senders by message count and shows each person's chat count,
platforms, and first/last message dates:

```bash
pamyat people
pamyat people --chat "فريق العمل" --since 2024-05-01
pamyat people --platform slack --limit 20 --json
```

It accepts `--chat`, `--platform`, `--since`, `--until`, `--limit` (default 50, maximum
500), and `--json`. The `total` field counts all matching people before the limit.

### How do I see a chat's topics over time?

Use `pamyat topics`. It splits each chat into bursts separated by quiet gaps and labels each topic with keywords, participants, and the first message:

```bash
pamyat topics --chat "رحلة العمل"
pamyat topics --gap 12 --limit 10 --json
```

`--gap` is the number of quiet hours that starts a new topic (default 6), and `--limit` keeps the latest topics (default 20). `--chat`, `--platform`, `--since`, and `--until` narrow the timeline. It runs locally with no Ollama, embedding model, or network.

### Can I export a chat to CSV?

Yes. Use `--format csv` with `pamyat export`, and `--output` / `-o` to write a file:

```bash
pamyat export --chat "Team" --format csv -o team.csv
```

The file has `timestamp,sender,text` columns in chronological order, with standard CSV quoting.

### Can I export a chat as an HTML page?

Yes. Use `--format html` to write one self-contained page:

```bash
pamyat export --chat "فريق العمل" --format html -o team.html
```

The page has inline CSS, no scripts, and no external resources, so it opens and prints
offline. Arabic chats use a right-to-left layout, and each sender name and message body
uses `dir="auto"` so mixed Arabic and English lines stay readable. Every value from the
archive is HTML-escaped.

### Can I export only part of a chat by date?

Yes. `pamyat export` accepts the same inclusive `--since YYYY-MM-DD` and `--until YYYY-MM-DD` bounds as search, in Markdown, JSON, CSV, and HTML, and together with `--platform` and `--output`:

```bash
pamyat export --chat "Team" --since 2024-05-01 --until 2024-05-31 --format md -o may.md
```

If no messages fall inside the range, the command exits with an error before writing any output file.

### Can local agents use Память?

Yes, through MCP. Install the extra and start the stdio server:

```bash
pip install "pamyat[mcp]"
pamyat mcp
```

Point your MCP client at the command `pamyat` with argument `mcp`, and add `--db PATH` before `mcp` if your database is not the default. The server offers `search_chats`, `list_chats`, `chat_stats`, `message_context`, `list_people`, `topic_timeline`, `summarize_chat`, and `extract_tasks`. `search_chats` accepts the same inline query syntax and `platform` filter as the CLI. Summaries and tasks still use local Ollama only.

### Do I need Ollama?

Only for `pamyat summarize` and `pamyat tasks`. Import, search, context, people, topics,
and export work without it.
If you use Ollama, pull the model first:

```bash
ollama pull granite3.2:8b
```

### Why do summaries come out in Arabic?

Summaries and tasks are designed for Arabic chats. `pamyat summarize` asks for five fixed
sections (`ملخص`, `القرارات`, `الوعود والالتزامات`, `المواعيد`, `نقاط مفتوحة`), skips empty
ones, and keeps names and dates as written. To change that, edit the prompt
in `src/pamyat/summarize/ollama_client.py`.

### What if I change the embedding model?

Run `pamyat embed --reset` after changing `PAMYAT_EMBED_MODEL` or the backend. The tool
refuses to mix vectors from different models and shows a clear message.

### Is there a real semantic model without internet?

Install `"[semantic]"` once, run `pamyat embed` while online (the model downloads once),
then everything works offline. For a fully offline setup from the first minute, use
`PAMYAT_EMBED_BACKEND=hash`.

### Can I use my own data to test?

Yes, but keep a copy. A simple test is to export one small chat and run:

```bash
pamyat --db test.db import chat.txt
pamyat --db test.db embed
pamyat --db test.db search "..."
```

Delete `test.db` when you are done.

For install and first-run problems, see [Troubleshooting](troubleshooting.md).
