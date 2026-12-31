"""Command-line interface for Память."""

from __future__ import annotations

import csv
import dataclasses
import io
import json
import sqlite3
import sys
from contextlib import ExitStack
from datetime import datetime
from enum import StrEnum
from importlib import resources
from pathlib import Path
from string import punctuation
from typing import Annotated, Any, NoReturn

import httpx
import typer
from rich.console import Console
from rich.markdown import Markdown
from rich.markup import escape
from rich.table import Table

from . import __version__, ocr
from .config import Settings
from .context import MAX_WINDOW, get_context
from .html_export import render_chat_html
from .importers import PLATFORMS, looks_like_slack_dir
from .importers.screenshot import format_whatsapp, resolve_timestamp
from .index.embedder import fastembed_available, make_embedder, resolved_backend
from .index.indexer import embed_pending, index_file
from .mcp_server import build_server, mcp_available
from .people import DEFAULT_LIMIT as PEOPLE_DEFAULT_LIMIT
from .people import MAX_LIMIT as PEOPLE_MAX_LIMIT
from .people import list_people
from .search.query import parse_query
from .search.service import MODES, hit_to_dict, normalize_date_range, run_search
from .storage import connect, has_vec, iter_messages, list_chats, stats
from .summarize import ollama_client
from .topics import DEFAULT_GAP_HOURS, DEFAULT_LIMIT, MAX_LIMIT, build_timeline

_IMPORT_SUFFIXES = frozenset({".txt", ".json", ".html", ".htm"}) | ocr.IMAGE_SUFFIXES

app = typer.Typer(
    add_completion=False,
    help=(
        "Память — search your WhatsApp, Telegram, Discord, Signal, and Slack chats "
        "locally, without uploading your data."
    ),
)
console = Console()


def _version_callback(value: bool) -> None:
    if value:
        typer.echo(f"pamyat {__version__}")
        raise typer.Exit()


def _fail(message: str) -> NoReturn:
    console.print(f"[bold red]Error:[/bold red] {escape(message)}")
    raise typer.Exit(code=1)


def _emit_json(data: object) -> None:
    typer.echo(json.dumps(data, ensure_ascii=False, indent=2, default=str))


@app.callback()
def main(
    ctx: typer.Context,
    version: bool | None = typer.Option(
        None,
        "--version",
        "-V",
        callback=_version_callback,
        is_eager=True,
        help="Show the version and exit.",
    ),
    db: Path | None = typer.Option(
        None,
        "--db",
        help="Path to the SQLite database (default: ~/.pamyat/pamyat.db).",
    ),
) -> None:
    ctx.ensure_object(dict)
    ctx.obj["db"] = db
    if ctx.invoked_subcommand is None:
        typer.echo(ctx.get_help())
        raise typer.Exit()


def _settings(ctx: typer.Context) -> Settings:
    db = ctx.obj.get("db") if ctx.obj else None
    try:
        return Settings.from_env(db)
    except ValueError as exc:
        _fail(str(exc))


def _config_line(label: str, value: str) -> None:
    console.print(f"  [bold]{escape(label)}[/bold]: {escape(value)}")


def _collect_import_targets(paths: list[Path], platform: str) -> list[Path]:
    """Expand folders into export files, keeping Slack export folders whole."""
    targets: list[Path] = []
    visited: set[Path] = set()

    def scan(directory: Path) -> None:
        try:
            resolved = directory.resolve()
        except OSError:
            resolved = directory
        if resolved in visited:
            return
        visited.add(resolved)
        if platform in ("auto", "slack") and looks_like_slack_dir(directory):
            targets.append(directory)
            return
        try:
            children = sorted(directory.iterdir(), key=lambda child: child.name.lower())
        except OSError:
            return
        for child in children:
            if child.name.startswith("."):
                continue
            if child.is_dir():
                scan(child)
            elif child.is_file() and child.suffix.lower() in _IMPORT_SUFFIXES:
                targets.append(child)

    for path in paths:
        if path.is_dir():
            before = len(targets)
            scan(path)
            if len(targets) == before:
                _fail(
                    f"No supported chat export files found in {path} "
                    "(.txt, .json, .html, .htm, and image files)."
                )
        else:
            targets.append(path)
    return targets


@app.command("import")
def import_cmd(
    ctx: typer.Context,
    paths: list[Path] = typer.Argument(
        ...,
        exists=True,
        dir_okay=True,
        readable=True,
        help=(
            "Exported chat files (.txt, .json, .html), chat screenshots "
            "(.png, .jpg, .jpeg, .webp, .tif, .tiff), or a folder of exports, "
            "including a Slack export folder."
        ),
    ),
    platform: str = typer.Option(
        "auto",
        "--platform",
        "-p",
        help=f"auto, {', '.join(PLATFORMS)}.",
    ),
    chat: str | None = typer.Option(
        None, "--chat", help="Custom chat name instead of the file or folder name."
    ),
) -> None:
    """Import exported chats into the local database."""
    settings = _settings(ctx)
    platform = platform.lower()
    if platform not in ("auto", *PLATFORMS):
        _fail(f"Unknown platform: {platform}. Choices: auto, {', '.join(PLATFORMS)}")

    targets = _collect_import_targets(paths, platform)
    conn = connect(settings.db_path)
    try:
        total_imported = 0
        total_duplicates = 0
        for path in targets:
            display_name = f"{path.name}/" if path.is_dir() else path.name
            try:
                summary = index_file(conn, path, platform=platform, chat_id=chat)
            except (ValueError, OSError, ocr.OcrError) as exc:
                _fail(f"Could not read {display_name}: {exc}")
            total_imported += summary.imported
            total_duplicates += summary.duplicates
            console.print(
                f"[green]{escape(display_name)}[/green]: {summary.imported} new, "
                f"{summary.duplicates} duplicate"
            )
        console.print(
            f"Total: {total_imported} new messages, {total_duplicates} duplicates. "
            f"Database: {escape(str(settings.db_path))}"
        )
        if total_imported:
            console.print("Next: run [bold]pamyat embed[/bold] to build the semantic index.")
    finally:
        conn.close()


@app.command("embed")
def embed_cmd(
    ctx: typer.Context,
    reset: bool = typer.Option(
        False, "--reset", help="Delete all embeddings and rebuild them."
    ),
) -> None:
    """Build vector embeddings for imported messages."""
    settings = _settings(ctx)
    conn = connect(settings.db_path)
    try:
        try:
            embedder = make_embedder(settings)
        except Exception as exc:
            _fail(f"Could not load the embedding model: {exc}")
        try:
            count = embed_pending(conn, embedder, reset=reset)
        except RuntimeError as exc:
            _fail(str(exc))
        model_name = getattr(embedder, "model_name", embedder.name)
        console.print(
            f"Embedded {count} messages using {embedder.name} ({model_name})."
        )
        if embedder.name == "hash":
            console.print(
                "[yellow]Note:[/yellow] "
                + escape(
                    "You are using the fallback index (words only). "
                    "For real semantic search install: pip install 'pamyat[semantic]'"
                )
            )
    finally:
        conn.close()


@app.command("search")
def search_cmd(
    ctx: typer.Context,
    query: str = typer.Argument(
        ...,
        help=(
            "Question or search words. Inline filters: from:, chat:, platform:, "
            "since:, until:; quote exact phrases; use -word or -\"phrase\" to exclude."
        ),
    ),
    limit: int = typer.Option(10, "--limit", "-k", min=1, max=100, help="Number of results."),
    mode: str = typer.Option(
        "hybrid", "--mode", help="hybrid (default), fts, or semantic."
    ),
    chat: str | None = typer.Option(None, "--chat", help="Search inside one chat."),
    platform: str | None = typer.Option(
        None,
        "--platform",
        help=f"Only messages from one platform: {', '.join(PLATFORMS)}.",
    ),
    since: str | None = typer.Option(
        None, "--since", help="Only messages on or after YYYY-MM-DD."
    ),
    until: str | None = typer.Option(
        None, "--until", help="Only messages on or before YYYY-MM-DD."
    ),
    sender: str | None = typer.Option(
        None, "--sender", help="Only messages from this sender (exact name)."
    ),
    json_output: bool = typer.Option(False, "--json", help="Print results as JSON."),
) -> None:
    """Search messages with keywords, vectors, or both."""
    settings = _settings(ctx)
    mode = mode.lower()
    if mode not in MODES:
        _fail(f"Unknown search mode: {mode}. Choices: {', '.join(MODES)}")
    try:
        since, until = normalize_date_range(since, until)
    except ValueError as exc:
        _fail(str(exc))

    if platform is not None:
        chosen_platform = platform.strip().lower()
        if chosen_platform not in PLATFORMS:
            _fail(
                f"Unknown platform: {chosen_platform}. Choices: {', '.join(PLATFORMS)}"
            )
        platform = chosen_platform

    conn = connect(settings.db_path)
    try:
        embedder = None
        if mode in ("hybrid", "semantic"):
            try:
                needs_embedder = parse_query(query).has_terms
            except ValueError:
                needs_embedder = False  # run_search reports the query error below.
            if needs_embedder:
                try:
                    embedder = make_embedder(settings)
                except Exception as exc:
                    _fail(f"Could not load the embedding model: {exc}")
        try:
            results = run_search(
                conn,
                query,
                k=limit,
                mode=mode,
                chat_id=chat,
                since=since,
                until=until,
                sender=sender,
                platform=platform,
                embedder=embedder,
            )
        except ValueError as exc:
            _fail(str(exc))

        if json_output:
            _emit_json(
                {
                    "query": query,
                    "mode": mode,
                    "warning": results.warning,
                    "results": [hit_to_dict(hit) for hit in results.hits],
                }
            )
            return

        if results.warning:
            console.print(f"[yellow]Note:[/yellow] {escape(results.warning)}")
        if not results.hits:
            console.print("No results.")
            return
        for hit in results.hits:
            message = hit.message
            console.print(
                f"[bold cyan]{hit.rank}.[/bold cyan] "
                f"[bold]{escape(str(message['sender']))}[/bold] — "
                f"[dim]{escape(str(message['timestamp']))} · "
                f"#{message['id']} · "
                f"{escape(str(message['platform']))} / "
                f"{escape(str(message['chat_id']))} · score {hit.score:.4f}[/dim]"
            )
            console.print(f"   {escape(str(message['text']))}\n")
    finally:
        conn.close()


def _short_timestamp(timestamp: str) -> str:
    return timestamp.replace("T", " ")[:16]


def _topic_span(start: str, end: str) -> str:
    start_text = _short_timestamp(start)
    end_text = _short_timestamp(end)
    if start_text == end_text:
        return start_text
    if start_text[:10] == end_text[:10]:
        return f"{start_text}–{end_text[11:]}"
    return f"{start_text} → {end_text}"


def _clip_line(text: str, limit: int = 120) -> str:
    line = " ".join(text.split())
    if len(line) <= limit:
        return line
    return line[: limit - 3].rstrip() + "..."


def _print_timeline(payload: dict[str, Any]) -> None:
    topics = payload["topics"]
    if not topics:
        console.print("No topics found.")
        return
    total = payload["total"]
    heading = f"Timeline: {total} topic" + ("" if total == 1 else "s")
    if len(topics) < total:
        heading += f" (showing the latest {len(topics)})"
    console.print(f"[bold]{escape(heading)}[/bold]\n")
    for index, topic in enumerate(topics, start=1):
        count = topic["messages"]
        unit = "message" if count == 1 else "messages"
        console.print(
            f"[bold cyan]{index}.[/bold cyan] "
            f"[bold]{escape(_topic_span(topic['start'], topic['end']))}[/bold] · "
            f"{escape(str(topic['platform']))} / {escape(str(topic['chat_id']))} · "
            f"{count} {unit}"
        )
        participants = ", ".join(str(name) for name in topic["participants"])
        console.print(f"   [dim]Participants:[/dim] {escape(participants)}")
        if topic["keywords"]:
            keywords = ", ".join(str(word) for word in topic["keywords"])
            console.print(f"   [dim]Keywords:[/dim] {escape(keywords)}")
        preview = _clip_line(str(topic["first_message"]))
        if preview:
            console.print(
                f"   [dim]First:[/dim] {escape(topic['first_sender'])}: {escape(preview)}"
            )
        console.print()


@app.command("topics")
def topics_cmd(
    ctx: typer.Context,
    chat: str | None = typer.Option(None, "--chat", help="Only messages from one chat."),
    platform: str | None = typer.Option(
        None,
        "--platform",
        help=f"Only messages from {', '.join(PLATFORMS)}.",
    ),
    since: str | None = typer.Option(
        None, "--since", help="Only messages on or after YYYY-MM-DD."
    ),
    until: str | None = typer.Option(
        None, "--until", help="Only messages on or before YYYY-MM-DD."
    ),
    gap: float = typer.Option(
        DEFAULT_GAP_HOURS,
        "--gap",
        help="Quiet hours between messages before a new topic starts.",
    ),
    limit: int = typer.Option(
        DEFAULT_LIMIT,
        "--limit",
        min=1,
        max=MAX_LIMIT,
        help="Maximum number of recent topics to show.",
    ),
    json_output: bool = typer.Option(False, "--json", help="Print the timeline as JSON."),
) -> None:
    """Group messages into a timeline of topics labelled with keywords."""
    settings = _settings(ctx)
    conn = connect(settings.db_path)
    try:
        try:
            payload = build_timeline(
                conn,
                chat_id=chat,
                platform=platform,
                since=since,
                until=until,
                gap_hours=gap,
                limit=limit,
            )
        except ValueError as exc:
            _fail(str(exc))
    finally:
        conn.close()

    if json_output:
        _emit_json(payload)
        return
    _print_timeline(payload)


def _print_context_message(message: dict[str, Any], *, target: bool = False) -> None:
    marker = "[bold cyan]→[/bold cyan]" if target else "[dim]·[/dim]"
    console.print(
        f"{marker} [bold]{escape(str(message['sender']))}[/bold] — "
        f"[dim]{escape(str(message['timestamp']))} · #{message['id']}[/dim]"
    )
    console.print(f"   {escape(str(message['text']))}\n")


@app.command("context")
def context_cmd(
    ctx: typer.Context,
    message_id: int = typer.Argument(..., min=1, help="Message id from search --json."),
    before: int = typer.Option(
        2, "--before", min=0, max=MAX_WINDOW, help="Messages to show before it."
    ),
    after: int = typer.Option(
        2, "--after", min=0, max=MAX_WINDOW, help="Messages to show after it."
    ),
    json_output: bool = typer.Option(False, "--json", help="Print the context as JSON."),
) -> None:
    """Show one message with the messages around it in the same chat."""
    settings = _settings(ctx)
    conn = connect(settings.db_path)
    try:
        try:
            payload = get_context(conn, message_id, before=before, after=after)
        except ValueError as exc:
            _fail(str(exc))
    finally:
        conn.close()

    if json_output:
        _emit_json(payload)
        return
    console.print(
        f"[bold]Chat:[/bold] {escape(str(payload['platform']))} / "
        f"{escape(str(payload['chat_id']))}\n"
    )
    for message in payload["before"]:
        _print_context_message(message)
    _print_context_message(payload["message"], target=True)
    for message in payload["after"]:
        _print_context_message(message)


@app.command("people")
def people_cmd(
    ctx: typer.Context,
    chat: str | None = typer.Option(None, "--chat", help="Only messages from one chat."),
    platform: str | None = typer.Option(
        None,
        "--platform",
        help=f"Only messages from {', '.join(PLATFORMS)}.",
    ),
    since: str | None = typer.Option(
        None, "--since", help="Only messages on or after YYYY-MM-DD."
    ),
    until: str | None = typer.Option(
        None, "--until", help="Only messages on or before YYYY-MM-DD."
    ),
    limit: int = typer.Option(
        PEOPLE_DEFAULT_LIMIT,
        "--limit",
        min=1,
        max=PEOPLE_MAX_LIMIT,
        help="Maximum number of people to show.",
    ),
    json_output: bool = typer.Option(False, "--json", help="Print the list as JSON."),
) -> None:
    """List people in the archive with message counts and active dates."""
    settings = _settings(ctx)
    conn = connect(settings.db_path)
    try:
        try:
            payload = list_people(
                conn,
                chat_id=chat,
                platform=platform,
                since=since,
                until=until,
                limit=limit,
            )
        except ValueError as exc:
            _fail(str(exc))
    finally:
        conn.close()

    if json_output:
        _emit_json(payload)
        return
    people = payload["people"]
    if not people:
        console.print("No people found.")
        return
    heading = f"People: {payload['total']}"
    if len(people) < payload["total"]:
        heading += f" (showing the top {len(people)})"
    console.print(f"[bold]{escape(heading)}[/bold]\n")
    table = Table()
    table.add_column("Sender")
    table.add_column("Messages", justify="right")
    table.add_column("Chats", justify="right")
    table.add_column("Platforms")
    table.add_column("First message")
    table.add_column("Last message")
    for person in people:
        table.add_row(
            escape(str(person["sender"])),
            str(person["messages"]),
            str(person["chats"]),
            escape(", ".join(person["platforms"])),
            escape(str(person["first_at"])),
            escape(str(person["last_at"])),
        )
    console.print(table)


class ExportFormat(StrEnum):
    MARKDOWN = "md"
    JSON = "json"
    CSV = "csv"
    HTML = "html"


def _markdown_heading(text: str) -> str:
    """Collapse whitespace and escape punctuation as HTML entities.

    This keeps chat and sender names from introducing Markdown or HTML markup
    in exported headings.
    """
    line = " ".join(text.splitlines())
    return "".join(f"&#{ord(char)};" if char in punctuation else char for char in line)


def _sanitize_csv_cell(value: object) -> object:
    """Prefix formula-injection-prone cells with an apostrophe."""
    text = "" if value is None else str(value)
    if text and text[0] in ("=", "+", "-", "@"):
        return "'" + text
    return text


def _write_export(output: Path, content: str, count: int) -> None:
    try:
        output.write_text(content, encoding="utf-8", newline="")
    except OSError as exc:
        typer.echo(f"Error: Could not write to {output}: {exc}", err=True)
        raise typer.Exit(code=1) from exc
    typer.echo(f"Exported {count} messages to {output}")


@app.command("export")
def export_cmd(
    ctx: typer.Context,
    chat: Annotated[str, typer.Option("--chat", help="Name of the chat to export.")],
    output_format: Annotated[
        ExportFormat, typer.Option("--format", help="Export format: md, json, csv, or html.")
    ] = ExportFormat.MARKDOWN,
    output: Annotated[
        Path | None,
        typer.Option("--output", "-o", help="Write export to this file instead of stdout."),
    ] = None,
    platform: Annotated[
        str | None,
        typer.Option(
            "--platform",
            help=f"Platform to export: {', '.join(PLATFORMS)}.",
        ),
    ] = None,
    since: Annotated[
        str | None, typer.Option("--since", help="Only messages on or after YYYY-MM-DD.")
    ] = None,
    until: Annotated[
        str | None, typer.Option("--until", help="Only messages on or before YYYY-MM-DD.")
    ] = None,
) -> None:
    """Export a local chat to stdout (or a file with --output) in chronological order."""
    chat = chat.strip()
    if not chat:
        typer.echo("Error: Chat name must not be empty.", err=True)
        raise typer.Exit(code=1)

    chosen_platform: str | None = None
    if platform is not None:
        chosen_platform = platform.strip().lower()
        if chosen_platform not in PLATFORMS:
            choices = ", ".join(PLATFORMS)
            typer.echo(f"Error: Unknown platform '{platform}'. Choices: {choices}.", err=True)
            raise typer.Exit(code=1)

    try:
        since, until = normalize_date_range(since, until)
    except ValueError as exc:
        typer.echo(f"Error: {exc}", err=True)
        raise typer.Exit(code=1) from None

    settings = _settings(ctx)
    conn = connect(settings.db_path)
    try:
        rows = iter_messages(conn, chat_id=chat)
    finally:
        conn.close()
    if chosen_platform is not None:
        rows = [row for row in rows if row["platform"] == chosen_platform]
    if not rows:
        typer.echo("Error: No messages found for that chat. Run pamyat chats for names.", err=True)
        raise typer.Exit(code=1)

    if len({row["platform"] for row in rows}) > 1:
        typer.echo("Error: That chat name exists on more than one platform.", err=True)
        raise typer.Exit(code=1)

    if since is not None or until is not None:
        rows = [
            row
            for row in rows
            if (since is None or row["timestamp"][:10] >= since)
            and (until is None or row["timestamp"][:10] <= until)
        ]
        if not rows:
            typer.echo("Error: No messages found in that date range.", err=True)
            raise typer.Exit(code=1)

    if output_format == ExportFormat.JSON:
        fields = ("platform", "chat_id", "sender", "timestamp", "text")
        payload = {"chat": chat, "messages": [{key: row[key] for key in fields} for row in rows]}
        if output is not None:
            rendered_json = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
            _write_export(output, rendered_json, len(rows))
            return
        _emit_json(payload)
        return

    if output_format == ExportFormat.CSV:
        buffer = io.StringIO()
        writer = csv.writer(buffer, lineterminator="\n")
        writer.writerow(["timestamp", "sender", "text"])
        for row in rows:
            writer.writerow(
                [
                    _sanitize_csv_cell(row["timestamp"]),
                    _sanitize_csv_cell(row["sender"]),
                    _sanitize_csv_cell(row["text"]),
                ]
            )
        rendered_csv = buffer.getvalue()
        if output is not None:
            _write_export(output, rendered_csv, len(rows))
            return
        typer.echo(rendered_csv, nl=False)
        return

    if output_format == ExportFormat.HTML:
        rendered_html = render_chat_html(chat, rows)
        if output is not None:
            _write_export(output, rendered_html, len(rows))
            return
        typer.echo(rendered_html, nl=False)
        return

    lines = [f"# {_markdown_heading(chat)}"]
    for row in rows:
        sender = _markdown_heading(row["sender"])
        lines.append(f"\n## {row['timestamp']} — {sender}\n")
        # Indented code preserves the transcript without interpreting its markup.
        for line in row["text"].split("\n"):
            lines.append(f"    {line}")
    rendered = "\n".join(lines) + "\n"
    if output is not None:
        _write_export(output, rendered, len(rows))
        return
    typer.echo(rendered, nl=False)


@app.command("ocr")
def ocr_cmd(
    ctx: typer.Context,
    image: Path = typer.Argument(
        ...,
        exists=True,
        dir_okay=False,
        readable=True,
        help="Chat screenshot (.png, .jpg, .jpeg, .webp, .tif, .tiff).",
    ),
    lang: str = typer.Option(
        ocr.DEFAULT_LANG,
        "--lang",
        help="Tesseract language code, for example ara or ara+eng.",
    ),
    engine: str = typer.Option(
        "auto",
        "--engine",
        help="Local OCR engine: auto or tesseract.",
    ),
    output_format: str = typer.Option(
        "text",
        "--format",
        help="Output format: text (default) or whatsapp.",
    ),
    date: str | None = typer.Option(
        None,
        "--date",
        help="Override the date for --format whatsapp (YYYY-MM-DD).",
    ),
    json_output: bool = typer.Option(False, "--json", help="Print results as JSON."),
) -> None:
    """Extract text from a chat screenshot locally (no cloud OCR)."""
    settings = _settings(ctx)
    chosen_format = output_format.strip().lower()
    if chosen_format not in ("text", "whatsapp"):
        _fail(
            f"Unknown OCR output format: {output_format}. Choices: text, whatsapp"
        )
    try:
        clean_lang = ocr.validate_lang(lang)
    except ValueError as exc:
        _fail(str(exc))

    chosen_date = None
    if date is not None:
        try:
            chosen_date = datetime.strptime(date.strip(), "%Y-%m-%d").date()
        except ValueError:
            _fail(f"Invalid date: {date!r}. Use YYYY-MM-DD.")

    conn = connect(settings.db_path)
    try:
        try:
            result = ocr.run_ocr(
                image, engine_name=engine, lang=clean_lang, conn=conn
            )
        except ValueError as exc:
            _fail(str(exc))
        except (ocr.OcrError, OSError) as exc:
            _fail(str(exc))
    finally:
        conn.close()

    timestamp = resolve_timestamp(image, chosen_date)
    if json_output:
        payload: dict[str, Any] = {
            "text": result.text,
            "engine": result.engine,
            "engine_version": result.engine_version,
            "lang": result.lang,
            "format": chosen_format,
            "cached": result.cached,
        }
        if chosen_format == "whatsapp":
            payload["timestamp"] = timestamp.isoformat(timespec="seconds")
        _emit_json(payload)
        return
    if chosen_format == "whatsapp":
        typer.echo(format_whatsapp(result.text, timestamp), nl=False)
        return
    if result.text:
        typer.echo(result.text)


@app.command("summarize")
def summarize_cmd(
    ctx: typer.Context,
    chat: str | None = typer.Option(None, "--chat", help="Chat to summarize."),
    last: int | None = typer.Option(
        None, "--last", min=1, help="Summarize only the last N messages."
    ),
    model: str | None = typer.Option(None, "--model", help="Ollama model."),
    json_output: bool = typer.Option(False, "--json", help="Print the summary as JSON."),
) -> None:
    """Summarize a chat in Arabic with a local Ollama model."""
    settings = _settings(ctx)
    conn = connect(settings.db_path)
    try:
        if last:
            query = (
                "SELECT * FROM messages " + ("WHERE chat_id = ? " if chat else "")
                + "ORDER BY timestamp DESC, id DESC LIMIT ?"
            )
            params: list[object] = []
            if chat:
                params.append(chat)
            params.append(last)
            rows = list(conn.execute(query, params).fetchall())
            rows.reverse()
        else:
            query = (
                "SELECT * FROM messages " + ("WHERE chat_id = ? " if chat else "")
                + "ORDER BY timestamp, id LIMIT 100000"
            )
            params = []
            if chat:
                params.append(chat)
            rows = conn.execute(query, params).fetchall()
        if not rows:
            _fail("No messages. Import a chat first with pamyat import.")
        lines = ollama_client.format_messages(rows)
        chosen_model = model or settings.ollama_model
        try:
            summary = ollama_client.summarize(
                lines, model=chosen_model, url=settings.ollama_url
            )
        except (RuntimeError, ValueError) as exc:
            _fail(str(exc))

        if json_output:
            _emit_json(
                {"chat": chat or "*", "model": chosen_model, "summary": summary}
            )
            return
        console.print(
            f"[bold]Chat summary[/bold] [dim]({escape(chosen_model)})[/dim]\n"
        )
        console.print(Markdown(summary))
    finally:
        conn.close()


@app.command("tasks")
def tasks_cmd(
    ctx: typer.Context,
    chat: str | None = typer.Option(None, "--chat", help="Chat to analyze."),
    last: int | None = typer.Option(
        None, "--last", min=1, help="Analyze only the last N messages."
    ),
    model: str | None = typer.Option(None, "--model", help="Ollama model."),
) -> None:
    """Extract commitments and promises as JSON using a local Ollama model."""
    settings = _settings(ctx)
    conn = connect(settings.db_path)
    try:
        if last:
            query = (
                "SELECT * FROM messages " + ("WHERE chat_id = ? " if chat else "")
                + "ORDER BY timestamp DESC, id DESC LIMIT ?"
            )
            params: list[object] = []
            if chat:
                params.append(chat)
            params.append(last)
            rows = list(conn.execute(query, params).fetchall())
            rows.reverse()
        else:
            query = (
                "SELECT * FROM messages " + ("WHERE chat_id = ? " if chat else "")
                + "ORDER BY timestamp, id LIMIT 100000"
            )
            params = []
            if chat:
                params.append(chat)
            rows = conn.execute(query, params).fetchall()
        if not rows:
            _fail("No messages. Import a chat first with pamyat import.")
        lines = ollama_client.format_messages(rows)
        try:
            tasks = ollama_client.extract_tasks(
                lines, model=model or settings.ollama_model, url=settings.ollama_url
            )
        except (RuntimeError, ValueError) as exc:
            _fail(str(exc))
        typer.echo(json.dumps(tasks, ensure_ascii=False, indent=2))
    finally:
        conn.close()


@app.command("chats")
def chats_cmd(
    ctx: typer.Context,
    json_output: bool = typer.Option(False, "--json", help="Print results as JSON."),
) -> None:
    """List imported chats and message counts."""
    settings = _settings(ctx)
    conn = connect(settings.db_path)
    try:
        rows = list_chats(conn)
    finally:
        conn.close()

    if json_output:
        _emit_json([dict(row) for row in rows])
        return
    if not rows:
        console.print("No chats yet. Run pamyat import first.")
        return
    table = Table(title="Chats")
    table.add_column("Platform")
    table.add_column("Chat")
    table.add_column("Messages", justify="right")
    table.add_column("First message")
    table.add_column("Last message")
    for row in rows:
        table.add_row(
            escape(str(row["platform"])),
            escape(str(row["chat_id"])),
            str(row["messages"]),
            escape(str(row["first_at"])),
            escape(str(row["last_at"])),
        )
    console.print(table)


@app.command("stats")
def stats_cmd(
    ctx: typer.Context,
    json_output: bool = typer.Option(False, "--json", help="Print statistics as JSON."),
) -> None:
    """Show database statistics."""
    settings = _settings(ctx)
    conn = connect(settings.db_path)
    try:
        data = stats(conn)
        data["db"] = str(settings.db_path)
        data["sqlite_vec"] = has_vec(conn)
    finally:
        conn.close()

    if json_output:
        _emit_json(data)
        return
    _config_line("Database", str(settings.db_path))
    _config_line("Messages", str(data["messages"]))
    _config_line("Chats", str(data["chats"]))
    _config_line("Embedded", str(data["embedded"]))
    _config_line(
        "sqlite-vec", "enabled" if data["sqlite_vec"] else "not enabled (fallback is used)"
    )


@app.command("doctor")
def doctor_cmd(ctx: typer.Context) -> None:
    """Check the local setup and report missing optional parts."""
    settings = _settings(ctx)
    py_ok = sys.version_info >= (3, 11)
    py_version = f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}"

    memory = sqlite3.connect(":memory:")
    try:
        memory.execute("CREATE VIRTUAL TABLE t USING fts5(x)")
        fts_ok = True
    except sqlite3.OperationalError:
        fts_ok = False
    finally:
        memory.close()

    conn = connect(settings.db_path)
    try:
        vec_ok = has_vec(conn)
        vec_version = (
            conn.execute("SELECT vec_version()").fetchone()[0] if vec_ok else "-"
        )
        data = stats(conn)
    finally:
        conn.close()

    ollama_ok = False
    ollama_detail = "not running"
    try:
        response = httpx.get(f"{settings.ollama_url}/api/tags", timeout=2.0, trust_env=False)
        response.raise_for_status()
        models = response.json().get("models", [])
        names = [str(model.get("name", "")) for model in models]
        ollama_ok = True
        ollama_detail = f"{len(names)} models available"
        if settings.ollama_model not in names:
            ollama_detail += f" (model {settings.ollama_model} is not pulled)"
    except Exception:
        pass

    backend = resolved_backend(settings)
    embed_detail = (
        "hash (built-in fallback, words only)"
        if backend == "hash"
        else f"{backend} / {settings.embed_model}"
    )
    ocr_ok, ocr_detail = ocr.engine_status()
    console.print("[bold]Память doctor[/bold]\n")
    checks = [
        (py_ok, "Python", py_version),
        (fts_ok, "SQLite FTS5", f"SQLite {sqlite3.sqlite_version}"),
        (
            vec_ok,
            "sqlite-vec",
            vec_version if vec_ok else "not installed, cosine scan is used",
        ),
        (
            fastembed_available(),
            "fastembed",
            "installed"
            if fastembed_available()
            else "not installed (pip install 'pamyat[semantic]')",
        ),
        (
            mcp_available(),
            "MCP server",
            "installed (run 'pamyat mcp')"
            if mcp_available()
            else "not installed (pip install 'pamyat[mcp]')",
        ),
        (ocr_ok, "OCR (Tesseract)", ocr_detail),
        (True, "Embedding engine", embed_detail),
        (ollama_ok, "Ollama", f"{settings.ollama_url} — {ollama_detail}"),
        (
            True,
            "Database",
            f"{settings.db_path} — {data['messages']} messages, {data['embedded']} embedded",
        ),
        (True, "Privacy", "no connection outside localhost is allowed"),
    ]
    for ok, name, detail in checks:
        status = "[green]OK[/green]" if ok else "[yellow]MISSING[/yellow]"
        console.print(f"{status}  [bold]{escape(name)}[/bold]: {escape(detail)}")


@app.command("mcp")
def mcp_cmd(ctx: typer.Context) -> None:
    """Serve chats, search, and summaries to local agents over MCP (stdio)."""
    settings = _settings(ctx)
    try:
        server = build_server(settings)
    except RuntimeError as exc:
        _fail(str(exc))
    server.run(transport="stdio")


@app.command("demo")
def demo_cmd(ctx: typer.Context) -> None:
    """Try Память in 30 seconds with bundled sample chats."""
    _settings(ctx)
    demo_db = Path((ctx.obj.get("db") if ctx.obj else None) or "pamyat-demo.db")
    demo_settings = dataclasses.replace(
        Settings.from_env(demo_db), embed_backend="hash"
    )

    conn = connect(demo_settings.db_path)
    try:
        with ExitStack() as stack:
            whatsapp_path = stack.enter_context(
                resources.as_file(
                    resources.files("pamyat").joinpath("data", "sample_whatsapp.txt")
                )
            )
            telegram_path = stack.enter_context(
                resources.as_file(
                    resources.files("pamyat").joinpath("data", "sample_telegram.json")
                )
            )
            wa_summary = index_file(
                conn, whatsapp_path, platform="whatsapp", chat_id="رحلة العمل"
            )
            tg_summary = index_file(conn, telegram_path, platform="telegram")
        embedder = make_embedder(demo_settings)
        embedded = embed_pending(conn, embedder)

        console.print(
            f"[bold]Память demo[/bold] — {escape(str(demo_settings.db_path))}"
        )
        console.print(
            f"Imported {wa_summary.imported + tg_summary.imported} messages, "
            f"and embedded {embedded} messages for the demo search.\n"
        )
        query = "موعد السفر"
        results = run_search(conn, query, k=3, mode="hybrid", embedder=embedder)
        console.print(f"[bold]Sample question:[/bold] {query}\n")
        for hit in results.hits:
            message = hit.message
            console.print(
                f"[bold cyan]{hit.rank}.[/bold cyan] "
                f"[bold]{escape(str(message['sender']))}[/bold] — "
                f"[dim]{escape(str(message['timestamp']))} · "
                f"{escape(str(message['chat_id']))}[/dim]"
            )
            console.print(f"   {escape(str(message['text']))}\n")
        console.print("Try now:")
        console.print(
            f'  pamyat --db "{demo_db}" search "ماذا وعد أحمد؟"', markup=False
        )
        console.print(f'  pamyat --db "{demo_db}" topics', markup=False)
        console.print(f'  pamyat --db "{demo_db}" people', markup=False)
        console.print(f'  pamyat --db "{demo_db}" chats', markup=False)
        console.print(f'  pamyat --db "{demo_db}" stats', markup=False)
    finally:
        conn.close()
