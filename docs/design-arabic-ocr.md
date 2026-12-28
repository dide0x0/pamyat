# Design: Arabic OCR for chat screenshots

> Design only — no code. Tracks issue #40 (and #33).
> Status: draft. 100% local by default.

## Goal

Convert screenshot images of chats (WhatsApp / Telegram / Discord / Signal /
SMS) into text messages that pamyat can import and search, without sending
images off the device.

## Non-goals

- No cloud OCR by default (opt-in only, explicit flag).
- No perfect layout reconstruction; best-effort text.
- No handwriting recognition in v1.

## Open questions (from issue #40) — decisions

| Question | Decision |
|---|---|
| Engine | Pluggable; Surya as the high-accuracy extra, Tesseract as the always-available CPU fallback (see §Engine). |
| Output format | Plain text to stdout by default; new `screenshot` importer for files. Reusing the WhatsApp `.txt` format is supported via `--format whatsapp` for compatibility, but is not the default because OCR cannot recover real timestamps/senders reliably. |
| Bubble detection / sender | Deferred to v2; v1 treats the whole image (or each detected text block) as one message. |
| Timestamps | From file mtime or EXIF `DateTimeOriginal`; if absent, require `--date`. Never fabricate. |
| Performance | Batch, cache by image hash, progress bar. |

## Engine selection

Accuracy numbers below are from a verified benchmark of **printed Arabic pages**
(source: arelion.dev/arabic-ocr, tested 2026-10-07, updated 2026-11-30).
Chat screenshots are digital captures, not printed pages; these numbers are
**indicative only** and must be re-measured on a screenshot set before any
accuracy claim is published (see §Testing).

| Engine | CER on 44 real pages | Seconds / page | Device | License / cost |
|---|---|---|---|---|
| Surya 0.22 | 3.9% | 14.7 | GPU (≈2 GB) | Free for research, personal use, and startups under $5M funding/revenue (verify before redistribution) |
| Apple Live Text | 5.0% | 0.3 | Apple Neural Engine | macOS/iOS only |
| Apple Vision | 8.1% | 0.5 | Apple Neural Engine | macOS/iOS only |
| EasyOCR 1.7 | 18.7% | 3.6 | CPU/GPU | Open source |
| Tesseract 5.5 (ara) | 19.7% | 0.8 | CPU | Open source |
| PaddleOCR 3.7 | 33.5% | 16.0 | CPU/GPU | Open source |

### Recommendation

- **High-accuracy extra** (`pamyat[ocr]`): Surya. Best CER on Arabic print (3.9%),
  but needs a GPU to be practical and a heavier install.
- **Always-available fallback**: Tesseract (`ara` + `ara+eng` for mixed text).
  CPU-only, fast (0.8 s/page), small dependency, works everywhere.
- **Platform-only bonus**: Apple Vision / Live Text on macOS, behind a flag.
  Not the default because it is not portable.
- **Optional cloud extra** (`pamyat[ocr-cloud]`): Gemini 3.x Flash ≈ 0.3 cents/page
  (verified source: arelion.dev/arabic-ocr). Off by default; requires an explicit
  flag and network; images leave the device.
- PaddleOCR / EasyOCR remain optional third engines for users who already have
  them; they are not recommended defaults for Arabic.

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
- `--engine {auto,surya,tesseract,apple,cloud}` (default `auto`).
- Exit non-zero with a readable message if no engine is available.

### `screenshot` importer

- Accepts image files (`.png`, `.jpg`, `.jpeg`, `.webp`, `.tif`).
- Creates one message per image (or per detected text block in v2).
- `timestamp` = EXIF `DateTimeOriginal` → file mtime → `--date` → error.
- `sender` = `OCR` (v1); bubble-based attribution is v2.
- `text` = normalized via the existing `normalize_for_search` (Arabic
  normalization + stemming already in `textnorm.py`).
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
- Typical cost: Surya ≈ 15 s/page on an Apple M5 Pro (verified); Tesseract ≈ 0.8 s/page (verified, scans).

## Accuracy targets

- Metric: character error rate (CER) and word error rate (WER) vs. manual
  transcription.
- Target (v1): ≤ 10% CER on clean digital screenshots of Arabic chat UI for the
  chosen default engine on the user's machine.
- Surya 3.9% / Tesseract 19.7% are verified on **printed pages only**
  (UNVERIFIED for the screenshot domain until measured).
- Low-confidence results (engine confidence < 0.8, or empty output) are flagged
  in the imported message metadata.

## Cost (per 1,000 images)

| Engine | Cost | Notes |
|---|---|---|
| Surya (local) | $0 (weights free under the stated license terms) | Needs GPU; ≈ 15 s/page (verified, scans) |
| Tesseract (local) | $0 | CPU; ≈ 0.8 s/page (verified, scans) |
| Apple Vision (local, macOS) | $0 | ≈ 0.5 s/page (verified, scans) |
| Gemini 3.8 Flash (cloud, opt-in) | ≈ $3 | 0.3 cents/page (verified) |
| Azure Document Intelligence (cloud, opt-in) | ≈ $10 | UNVERIFIED — seen in search results, not read in full this session |

## Privacy

- No network access in the default path.
- Cloud engines are a separate optional extra and require an explicit flag;
  the user is warned that images leave the device.
- OCR results are stored locally in the existing SQLite database.

## Dependencies

- Core install stays light: no OCR dependency by default.
- `pamyat[ocr]` → Surya (+ torch). Heavy; documented.
- `pamyat[ocr-tesseract]` → pytesseract wrapper (still needs the system binary).
- `pamyat[ocr-cloud]` → http client for the chosen cloud provider.
- Tesseract system binary is documented as a prerequisite, not auto-installed.

## Storage changes (design only)

- New table `ocr_cache(image_sha256, engine, engine_version, text, created_at)`.
- New importer `screenshot` registered alongside `telegram`, `whatsapp`, etc.
- `messages.source = 'screenshot'`.
- No changes to FTS schema; extracted text flows through existing
  `normalize_for_search` and `messages_fts`.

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

- Benchmark numbers are for **printed pages**, not chat screenshots; treat as
  indicative (UNVERIFIED for the screenshot domain).
- Surya license terms must be re-checked before any redistribution or hosted use.
- GPU availability varies; CPU fallback (Tesseract) is much less accurate on
  photos (38.1% CER on single-page photos in the verified benchmark).
- Bubble/sender attribution and timestamp recovery from UI are hard; v1 keeps
  them minimal and honest.

## Sources (verified in this session)

- arelion.dev/arabic-ocr — "Arabic OCR in the UAE: 14 engines, Gemini first on
  scans", Antonin Ribeaud, published 2026-10-07, updated 2026-11-30. Read via
  `read_url` on 2026-12-28. Provides the CER/speed/license numbers above.
- arelion.dev/guides/surya-ocr-arabic — Surya on Arabic (referenced; not read
  in full this session) — CLAIMED until read.
- Cloud cost (Azure DI ≈ $10/1,000) — CLAIMED/UNVERIFIED (seen in search
  results only).
