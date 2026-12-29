# Design: Arabic OCR for chat screenshots

> Design note only — no code is implemented yet.
> Status: proposed, not scheduled. 100% local: no cloud OCR.

## Goal

Convert screenshot images of chats (WhatsApp / Telegram / Discord / Signal /
Slack / SMS) into text messages that pamyat can import and search, without
sending images off the device.

## Non-goals

- No cloud OCR, no network calls, and no optional extra that uploads images.
  This matches the project's privacy promise and `CONTRIBUTING.md`.
- No perfect layout reconstruction; best-effort text only.
- No handwriting recognition in v1.

## Open questions (from issue #40) — decisions

| Question | Decision |
|---|---|
| Engine | Pluggable local engines: Tesseract as the always-available CPU fallback, Surya as an optional high-accuracy extra, and Apple Vision on macOS behind an extra. |
| Output format | Plain text to stdout by default; new `screenshot` importer for files. Reusing the WhatsApp `.txt` format is supported via `--format whatsapp` for compatibility, but is not the default because OCR cannot recover real timestamps/senders reliably. |
| Bubble detection / sender | Deferred to v2; v1 treats the whole image (or each detected text block) as one message. |
| Timestamps | From file mtime or EXIF `DateTimeOriginal`; if absent, require `--date`. Never fabricate. |
| Performance | Batch, cache by image hash, progress bar. |

## Engine selection

Every engine runs on the local machine. Accuracy on Arabic chat screenshots
depends on the engine and on image quality, so measure it on a screenshot set
before publishing any accuracy claim.

| Engine | Runs on | License / notes |
|---|---|---|
| Tesseract 5 (`ara`) | CPU, all platforms | Open source (Apache-2.0); needs the system binary and `tesseract-lang` |
| Surya | GPU preferred | Check the license terms before use or redistribution; heavier install (torch) |
| Apple Vision / Live Text | macOS | Platform only, behind an extra |
| EasyOCR / PaddleOCR | CPU or GPU | Optional third engines; not recommended defaults for Arabic |

### Recommendation

- **Always-available fallback** (`pamyat[ocr-tesseract]`): Tesseract (`ara` +
  `ara+eng` for mixed text). CPU-only, small dependency, works everywhere.
- **High-accuracy extra** (`pamyat[ocr]`): Surya, when a usable GPU is present.
  Still fully local at runtime.
- **Platform-only bonus**: Apple Vision / Live Text on macOS, behind a flag.
  Not the default because it is not portable.
- No cloud engine.

### Auto-selection order

1. If `pamyat[ocr]` (Surya) is installed **and** a usable GPU is detected → Surya.
2. Else if the `tesseract` binary is on `PATH` → Tesseract.
3. Else if running on macOS and the Vision extra is installed → Apple Vision.
4. Else → error with an install hint (`pip install 'pamyat[ocr]'` or
   `brew/apt install tesseract tesseract-lang-ara`).

## Output format

### `pamyat ocr <image>`

- Prints extracted text to stdout (UTF-8), one text block per detected region,
  in reading order.
- `--lang` (default `ara`; allow `ara+eng`).
- `--format {text,whatsapp}` (default `text`). `whatsapp` emits best-effort
  `[date, time] Sender: text` lines using `--date` / file mtime; clearly marked
  as synthetic.
- `--date YYYY-MM-DD` (optional; defaults to file mtime).
- `--engine {auto,tesseract,surya,apple}` (default `auto`).
- Exit non-zero with a readable message if no engine is available.

### `screenshot` importer

- Accepts image files (`.png`, `.jpg`, `.jpeg`, `.webp`, `.tif`).
- Creates one message per image (or per detected text block in v2).
- `timestamp` = EXIF `DateTimeOriginal` → file mtime → `--date` → error.
- `sender` = `OCR` (v1); bubble-based attribution is v2.
- `text` = normalized via the existing `normalize_for_search` (Arabic
  normalization in `textnorm.py`).
- `fingerprint` = SHA-256(image bytes) + engine + engine version, so re-import
  is idempotent.

## Bubble detection / sender attribution (v2, not v1)

Best-effort, heuristic only:

- Use OCR bounding boxes; group by vertical position.
- Right-aligned cluster → `me`; left-aligned cluster → other party.
- Header region (top of screenshot) may contain the chat title; not a sender.
- Never overwrite a user-confirmed sender. Mark confidence in metadata.

## Timestamp parsing

- Prefer EXIF `DateTimeOriginal` (local time, stored as naive ISO).
- Fall back to file mtime.
- If neither is plausible, require `--date`.
- Platform-specific UI timestamps (e.g. "Yesterday 14:30") are **not** parsed in v1.

## Performance

- Process images in batches; show progress (count + ETA).
- Cache results by `SHA-256(image) + engine + version` in a small SQLite table
  (`ocr_cache`) to skip re-runs.
- Limit parallelism to CPU count / 2 for CPU engines; GPU engines run serially.

## Accuracy targets

- Metric: character error rate (CER) and word error rate (WER) vs. manual
  transcription.
- Target (v1): ≤ 10% CER on clean digital screenshots of Arabic chat UI for the
  chosen default engine on the user's machine.
- Low-confidence results (engine confidence < 0.8, or empty output) are flagged
  in the imported message metadata.
- No accuracy number should be published until it is measured on a committed
  set of synthetic Arabic screenshots.

## Privacy

- No network access in any OCR path.
- Images and OCR results stay on the device; extracted text is stored in the
  existing SQLite database.

## Dependencies

- Core install stays light: no OCR dependency by default.
- `pamyat[ocr]` → Surya (+ torch). Heavy; documented.
- `pamyat[ocr-tesseract]` → pytesseract wrapper (still needs the system binary).
- Tesseract system binary is documented as a prerequisite, not auto-installed.

## Storage changes (design only)

- New table `ocr_cache(image_sha256, engine, engine_version, text, created_at)`.
- New importer `screenshot` registered alongside `telegram`, `whatsapp`, etc.
- Message `platform` = `screenshot`.
- Extracted text flows through the existing `normalize_for_search` and
  `stem_text` pipeline into `messages_fts` (including the `stems` column); no
  FTS schema changes are needed.

## Testing

- Unit tests under `tests/` only:
  - Format conversion (`text` ↔ `whatsapp`).
  - Importer idempotency (fingerprint).
  - Auto-selection logic with mocked engine availability.
- A small, committed set of synthetic Arabic chat screenshots (generated, not
  real user data) for smoke tests.
- Accuracy eval (CER/WER) is a manual/optional harness, not part of CI, because
  it needs heavy models and ground truth.

## Risks and limitations

- No public benchmark for Arabic chat screenshots is known; measure on your own
  synthetic set before making claims.
- Surya license terms must be checked before any redistribution or hosted use.
- GPU availability varies; the CPU fallback (Tesseract) is less accurate on
  photos than on clean digital screenshots.
- Bubble/sender attribution and timestamp recovery from UI are hard; v1 keeps
  them minimal and honest.

## References

- [arelion.dev/arabic-ocr](https://arelion.dev/arabic-ocr) — third-party
  benchmark of printed Arabic pages, not chat screenshots. Treat its numbers as
  indicative and re-measure before using them in project docs.
