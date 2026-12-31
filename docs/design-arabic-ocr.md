# Design: Arabic OCR for chat screenshots

> Status: v1 implemented with a local Tesseract engine (`pamyat ocr`,
> `screenshot` importer, and `ocr_cache`). Extra engines, bubble layout, and
> batch progress remain future work. 100% local: no cloud OCR.

## Goal

Convert screenshot images of chats (WhatsApp / Telegram / Discord / Signal /
Slack / SMS) into text messages that pamyat can import and search, without
sending images off the device.

## Non-goals

- No cloud OCR, no network calls, and no optional extra that uploads images.
  This matches the project's privacy promise and `CONTRIBUTING.md`.
- No perfect layout reconstruction; best-effort text only.
- No handwriting recognition in v1.

## Decisions

| Question | Decision |
|---|---|
| Engine | v1 runs the system `tesseract` binary directly through the `OcrEngine` protocol. Surya and Apple Vision remain future options behind extras, not implemented yet. |
| Output format | Plain text to stdout by default; new `screenshot` importer for files. Reusing the WhatsApp `.txt` format is supported via `--format whatsapp` for compatibility, but is not the default because OCR cannot recover real timestamps/senders reliably. |
| Bubble detection / sender | Deferred to v2; v1 treats the whole image as one message with sender `OCR`. |
| Timestamps | JPEG EXIF `DateTimeOriginal` first (pure-Python reader, no extra dependency), then file mtime. `--date YYYY-MM-DD` overrides the date for `pamyat ocr --format whatsapp`. Never fabricate. |
| Performance | Results are cached in `ocr_cache` by image hash, engine, engine version, and language; parallel batch processing and progress bars are future work. |

## Engine selection

Every engine runs on the local machine. Accuracy on Arabic chat screenshots
depends on the engine and on image quality, so no accuracy claim is published
until it is measured on a screenshot set.

| Engine | Runs on | Status | License / notes |
|---|---|---|---|
| Tesseract 5 (`ara`) | CPU, all platforms | Implemented | Open source (Apache-2.0); needs the system binary and language data such as `tesseract-lang` or `tesseract-ocr-ara` |
| Surya | GPU preferred | Not implemented | Check the license terms before use or redistribution; heavier install (torch) |
| Apple Vision / Live Text | macOS | Not implemented | Platform only, behind an extra |
| EasyOCR / PaddleOCR | CPU or GPU | Not implemented | Optional third engines; not recommended defaults for Arabic |

### v1 selection

- `--engine auto` (default): use the system `tesseract` binary when it is on
  `PATH`; otherwise fail with an install hint.
- `--engine tesseract`: use Tesseract or fail with the same hint.
- Unknown engine names fail before the image is read.
- No cloud engine and no fallback to a network service.

### Future auto-selection (not implemented)

1. If Surya is installed **and** a usable GPU is detected → Surya.
2. Else if `tesseract` is on `PATH` → Tesseract.
3. Else if running on macOS and Apple Vision is available → Apple Vision.
4. Else → error with an install hint.

## Output format

### `pamyat ocr <image>`

- Prints extracted text to stdout (UTF-8, cleaned line endings and trailing
  spaces). Tesseract runs with `--psm 6` and the output is best-effort text.
- `--lang` (default `ara`; accepts validated Tesseract language lists such as
  `ara+eng`; invalid values fail before OCR runs).
- `--format {text,whatsapp}` (default `text`). `whatsapp` emits best-effort
  `[DD/MM/YYYY, HH:MM] OCR: text` lines with continuation lines, using EXIF /
  file mtime and the optional date override.
- `--date YYYY-MM-DD` (optional; overrides the date while keeping the detected
  time of day).
- `--engine {auto,tesseract}` (default `auto`).
- `--json` prints text, engine, engine version, language, output format, cache
  flag, and (for `whatsapp`) the timestamp.
- Exit non-zero with a readable message if no engine is available, the image
  cannot be read, Tesseract fails, or Tesseract times out (120 seconds).
- OCR results are cached in the database named by `--db` / `PAMYAT_DB`
  (default `~/.pamyat/pamyat.db`).

### `screenshot` importer

- Accepts image files (`.png`, `.jpg`, `.jpeg`, `.webp`, `.tif`, `.tiff`) by
  suffix or `--platform screenshot`; folders of mixed exports include them.
- Creates one message per image with `platform = "screenshot"`,
  `sender = "OCR"`, and `chat_id` = `--chat` or the file stem.
- `timestamp` = EXIF `DateTimeOriginal` (JPEG) → file mtime.
- `text` = cleaned OCR output (empty output is skipped), stored through the
  existing `storage.insert_message` path so Arabic normalization and light
  stems reach `messages_fts` unchanged.
- `fingerprint` = SHA-256 over platform, chat, and a key made of
  `sha256(image bytes) + engine + engine version`. Re-importing the same image
  is a duplicate even if the OCR text changes slightly; a newer engine version
  or a different chat is treated as a new message.
- Cache: `ocr_cache(image_sha256, engine, engine_version, lang, text,
  created_at)` skips Tesseract on re-import for the same image, engine version,
  and language.

## Bubble detection / sender attribution (v2, not v1)

Best-effort, heuristic only:

- Use OCR bounding boxes; group by vertical position.
- Right-aligned cluster → `me`; left-aligned cluster → other party.
- Header region (top of screenshot) may contain the chat title; not a sender.
- Never overwrite a user-confirmed sender. Mark confidence in metadata.

## Timestamp parsing

- Prefer JPEG EXIF `DateTimeOriginal` (local time, stored as naive ISO).
- Fall back to file mtime.
- `pamyat ocr --format whatsapp --date YYYY-MM-DD` overrides the date only.
- Platform-specific UI timestamps (e.g. "Yesterday 14:30") are **not** parsed
  in v1.

## Performance

- v1 caches results by `SHA-256(image) + engine + version + language` in
  `ocr_cache` to skip re-runs.
- Batch progress (count + ETA) and CPU/GPU parallelism are future work.

## Accuracy targets

- Metric: character error rate (CER) and word error rate (WER) vs. manual
  transcription.
- Target (v1): ≤ 10% CER on clean digital screenshots of Arabic chat UI for the
  chosen default engine on the user's machine. **Not measured yet.**
- No accuracy number should be published until it is measured on a committed
  set of synthetic Arabic screenshots.
- Confidence scoring and low-confidence flags are future work.

## Privacy

- No network access in any OCR path. Tesseract is a local subprocess.
- Images and OCR results stay on the device; extracted text is stored in the
  existing SQLite database (including the local OCR cache).

## Dependencies

- Core install stays light: no OCR Python dependency by default.
- Tesseract system binary and language data are a documented prerequisite, not
  auto-installed or downloaded by pamyat.
- `pamyat[ocr]` (Surya) and `pamyat[ocr-tesseract]` extras are not added yet.

## Storage changes (implemented)

- `ocr_cache(image_sha256, engine, engine_version, lang, text, created_at)`.
- New importer `screenshot` registered alongside `telegram`, `whatsapp`, etc.
- Message `platform` = `screenshot`; optional `fingerprint_key` on `Message`
  for image-based idempotency.
- Extracted text flows through the existing `insert_message` normalization and
  `stem_text` pipeline into `messages_fts` (including the `stems` column); no
  FTS schema changes are needed.

## Testing

- Unit tests in `tests/test_ocr.py` run offline and mock the Tesseract binary:
  - image detection, EXIF parser (both byte orders, mtime fallback), importer
    and fingerprint behavior, cache keys, missing/timeout/failure errors;
  - CLI `ocr` (text, JSON, WhatsApp format with `--date`, bad options, missing
    engine), `doctor` status, screenshot import/dedupe/search, and folder
    import;
  - WhatsApp format round-trips through the existing WhatsApp importer.
- No synthetic screenshot set is committed and no accuracy eval harness exists
  yet; a real Tesseract smoke test is manual.

## Risks and limitations

- No public benchmark for Arabic chat screenshots is known; measure on your own
  synthetic set before making claims.
- Tesseract accuracy on Arabic screenshots depends on image quality and on
  installed language data; v1 uses `--psm 6` (one text block) rather than
  layout/bubble analysis.
- Surya license terms must be checked before any future redistribution or
  hosted use.
- Bubble/sender attribution and timestamp recovery from UI are hard; v1 keeps
  them minimal and honest.
