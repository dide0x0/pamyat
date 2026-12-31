# MCP setup

`pamyat mcp` starts a local [Model Context Protocol](https://modelcontextprotocol.io) server over stdio. MCP clients such as Cursor, Claude Desktop, and other local agents can then search imported chats, including OCR text from screenshots imported with the `screenshot` platform. Chat data stays on this device. Summaries and task extraction still talk only to local Ollama.

## Install the MCP extra

```bash
pip install "pamyat[mcp]"
```

From a source checkout:

```bash
pip install -e ".[mcp]"
```

The default database is `~/.pamyat/pamyat.db`. `--db` is a global option, so it must come **before** the `mcp` subcommand:

```bash
pamyat --db /path/to/pamyat.db mcp
```

`pamyat mcp --db /path/to/pamyat.db` is not accepted.

## Client configuration

Each client starts the same command. Use the full path to `pamyat` if the client does not inherit your shell `PATH`.

### Cursor

Project config: `.cursor/mcp.json`. Global config: `~/.cursor/mcp.json`.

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

With a custom database:

```json
{
  "mcpServers": {
    "pamyat": {
      "command": "pamyat",
      "args": ["--db", "/path/to/pamyat.db", "mcp"]
    }
  }
}
```

### Claude Desktop

- macOS: `~/Library/Application Support/Claude/claude_desktop_config.json`
- Windows: `%APPDATA%\Claude\claude_desktop_config.json`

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

On Windows, if the database is not the default, use a path Claude can read and keep `--db` before `mcp`:

```json
{
  "mcpServers": {
    "pamyat": {
      "command": "pamyat",
      "args": ["--db", "C:\\Users\\you\\pamyat.db", "mcp"]
    }
  }
}
```

Restart the client after saving the file.

## Tools

| Tool | Arguments | What it returns |
|---|---|---|
| `search_chats` | `query` (required); `mode` (`hybrid`, `fts`, or `semantic`, default `hybrid`); `chat`; `sender`; `platform` (`whatsapp`, `telegram`, `discord`, `signal`, `slack`, or `screenshot`); `since`; `until` (`YYYY-MM-DD`, inclusive); `limit` (1–100, default 10) | Matching messages, same shape as `pamyat search --json` |
| `list_chats` | none | Imported chats with platform, message count, and first/last timestamps |
| `chat_stats` | none | Message, chat, and embedding counts |
| `message_context` | `message_id` (required); `before` (0–50, default 2); `after` (0–50, default 2) | One message with its neighbors from the same chat and platform, same shape as `pamyat context --json` |
| `list_people` | `chat`; `platform` (`whatsapp`, `telegram`, `discord`, `signal`, `slack`, or `screenshot`); `since`; `until`; `limit` (1–500, default 50) | `total` plus senders ranked by message count with chats, platforms, and first/last timestamps |
| `topic_timeline` | `chat`; `platform` (`whatsapp`, `telegram`, `discord`, `signal`, `slack`, or `screenshot`); `since`; `until`; `gap_hours` (default 6); `limit` (1–200, default 20) | Chronological topic bursts with keywords and participants. No model or network. |
| `summarize_chat` | `chat`; `last`; `model` | Arabic summary from local Ollama, using the fixed sections |
| `extract_tasks` | `chat`; `last`; `model` | Commitments as a `tasks` list with who, what, and when, from local Ollama |

`chat` is the chat name shown by `list_chats`. `sender` is the exact sender name.

`search_chats` accepts the same inline syntax as the CLI: `from:`, `chat:` / `in:`,
`platform:`, `since:`, and `until:` (Arabic `من:`, `في:`, `منصة:`, `منذ:`, `حتى:`),
`"quoted phrases"`, and `-word` / `-"phrase"` exclusions. An inline filter and its
argument must agree; conflicting values return a tool error. A query made only of filters
or exclusions lists matching messages newest first and does not load the embedding model.

## If the MCP extra is missing

Without the extra, `pamyat mcp` exits with:

```text
Error: MCP support is not installed. Install it with: pip install 'pamyat[mcp]'
```

Install the extra into the same Python environment that provides the `pamyat` command the client launches, then restart the client. `pamyat doctor` also reports whether MCP support is installed.
