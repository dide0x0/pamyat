# Contributing to Память

Thank you for your interest. The project is small and focused, and any clear, focused contribution is welcome.

## Development setup

```bash
git clone https://github.com/dide0x0/pamyat.git
cd pamyat
python -m venv .venv
source .venv/bin/activate   # on Windows: .venv\Scripts\activate
pip install -e ".[dev]"
pytest
```

- Python 3.11 or newer.
- Tests need no internet, no Ollama, and no `sqlite-vec`.
- The MCP tests in `tests/test_mcp.py` need the optional SDK and are skipped without it; use `pip install -e ".[dev,mcp]"` to run them too.
- To try the interface: `pamyat demo`, then `pamyat --db pamyat-demo.db search "ماذا وعد أحمد؟"` or `pamyat --db pamyat-demo.db topics`.

## Code rules

- Follow the style of the existing files: short functions, clear types, few useful comments.
- Do not add network access. Any new address must go through `ensure_local_url` or be fully local.
- Keep import safe to repeat: pass every message through `storage.insert_message`.
- Add at least one test for each new behavior.
- Run `pytest` before opening a pull request.
- Optional lint: `ruff check .`

## Adding a new platform

1. Create a file in `src/pamyat/importers/<platform>.py` that inherits from `BaseImporter`.
2. Turn each record into a `Message` and `yield` it.
3. Register the importer in `src/pamyat/importers/__init__.py`.
4. Add a small sample in the tests (no real personal data).
5. Update the features table in `README.md`.

## Ideas for a first contribution

Good first issues are opened with the `good first issue` label when available. If none are open, these are useful places to start:

- Add a test or fixture for a chat export edge case (no real personal data).
- Improve the docs for a workflow you use, such as exporting from Telegram as HTML or connecting an MCP client.
- Try `pamyat demo` and report a confusing message or a missing error hint.

## Reporting a bug

Include:

- Your operating system and Python version (`python --version`).
- The command you ran.
- The output of `pamyat doctor`.
- Is the problem in import, search, or summaries?

Do not attach real chats or a database file. Use `pamyat demo` or a made-up sample.

## Pull requests

- Keep each pull request focused on one goal.
- Explain "why" in the description, and add a before/after command example when needed.
- Make sure the tests pass.
