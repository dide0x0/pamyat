# Handoff

Notes for whoever runs Память next — a co-maintainer, a future me after a long
break, or the person who takes the project over. Everything here is about the
project, nothing here is private.

## What the project is

A local-only command-line tool. It imports chat exports from WhatsApp, Telegram,
Discord, and Signal into one SQLite file, then answers questions in Arabic with a
hybrid keyword + semantic index. Remote calls are limited to `localhost` (Ollama)
and the one-time embedding model download.

- Language: Python 3.11+, `src/` layout, `typer` CLI, no web framework.
- Storage: SQLite + FTS5, optional `sqlite-vec`, optional `fastembed`.
- Entry points: `src/pamyat/cli.py`, plus `mcp_server.py` for the MCP server.
- Tests: `pytest`, no network, no Ollama, no `sqlite-vec` needed.

## State at 0.6.0

- Four importers: WhatsApp `.txt`, Telegram `.json`, Discord, Signal.
- Search: `fts`, `semantic`, and `hybrid` (RRF), with `--chat`, `--platform`,
  `--sender`, `--since`, `--until`.
- `topics`, `export` (md/json/csv), `summarize`, `tasks`, `chats`, `stats`,
  `doctor`, `demo`, `mcp`.
- CI runs the tests on Linux with Python 3.11, 3.12, 3.13, plus a job with the
  `mcp` extra. Both jobs are required by habit, not enforced by a branch rule.
- Releases: tag `vX.Y.Z`, notes in `CHANGELOG.md`, then publish a GitHub release.
  `.github/workflows/publish.yml` builds and uploads to PyPI through the Trusted
  Publisher registered for `pamyat` (owner `dide0x0`, repo `pamyat`, workflow
  `publish.yml`, environment `pypi`). No token is stored. 0.6.1 was the first
  release published this way.
- Known gaps: Arabic OCR for screenshots and a desktop interface.

## Making a release

1. Bump `version` in `pyproject.toml` and `__version__` in `src/pamyat/__init__.py`
   (they must match; the publish workflow refuses a tag that disagrees).
2. Add a `CHANGELOG.md` section with the date and the user-visible changes.
3. Run `pytest` and `ruff check .` locally.
4. Commit, tag `vX.Y.Z`, push the tag, then publish a GitHub release from it.
5. The release triggers `publish.yml`, which uploads to PyPI. Confirm the
   `publish` job went green and that the version shows on pypi.org/project/pamyat/.
   Only if the publisher is missing, fall back to `python -m build` and attach the
   wheel and sdist to the release by hand.

## Where the credentials live

No secrets are stored in the repository. The things that matter are outside it:

- The GitHub account and its email address.
- The PyPI project (`pamyat`) and its Trusted Publisher entry, if publishing is on.
- Any local `.db` files and chat exports. Those are user data and never leave the
  machine that made them.

## Succession

The goal is simple: the project should outlive one account. Do these in order.

1. **Add a second admin.** Repository → Settings → Collaborators → add a person
   with the Admin role. Confirm they can push to `main`, edit settings, create a
   release, and see the Actions tab. Do not rely on a single owner.
2. **Move the repository to an organization.** Create an organization with at
   least two owners, transfer the repository (Settings → General → Danger Zone →
   Transfer), and keep the redirect. Then re-add the collaborator, the topics, the
   labels, the Discussions categories, and the Actions environment `pypi`. Update
   the links in `README.md`, `pyproject.toml`, `docs/`, and the badge URLs.
3. **Register a GitHub successor.** Account settings → Successor → add the
   username. GitHub asks the successor to confirm. This covers account-level
   control if the account cannot be recovered.
4. **Keep the email reachable.** The account email is the root of account
   recovery. Keep the mailbox alive, keep 2FA backup codes somewhere offline, and
   keep a recovery code set that is not on the same device as the phone.
5. **Re-register PyPI publishing.** A Trusted Publisher is tied to the repository
   path (`owner/repo`) and the environment name (`pypi`). After a transfer, add a
   new publisher on PyPI for the new path, and delete the old one.
6. **Write down the location of everything.** Handoff notes, passwords, and
   recovery codes should live in a password manager the successor can open. This
   file is the part of that record that can be public.

After steps 1 and 3, the project can continue without the current owner. After
step 2, it does not depend on one account at all.

## Open work, in the order I would do it

1. A Windows CI job: the importers are tested for CRLF and path handling by hand
   right now.
3. Arabic OCR for screenshots, if the model story becomes simple enough.
4. A small desktop shell, only if it does not add a second source of truth.

Smaller, well-scoped tasks are labeled `good first issue` in the issues list.
