# Troubleshooting

One symptom, one cause, one fix. Each entry shows the error text you actually see.

## `pip` uses an old Python

**Symptom:**
```
ERROR: This package requires Python >=3.11
```
or `pamyat` is not found after install.

**Cause:** `pip` on your system belongs to Python 3.9 or 3.10.

**Fix:** Run pip as a module of the right interpreter:
```bash
python3.11 -m pip install pamyat
```
On Windows, use `py -3.11 -m pip install pamyat`.

## `semantic` extra fails to build

**Symptom:**
```
error: Microsoft Visual C++ 14.0 or greater is required
```
or a long `onnxruntime` build on Linux/macOS.

**Cause:** The `semantic` extra pulls `fastembed`, which needs a C++ compiler on some platforms.

**Fix:** Install a prebuilt wheel first, then retry:
```bash
pip install --only-binary :all: fastembed
pip install 'pamyat[semantic]'
```
If that fails, skip the extra: keyword search works without it.

## Windows PowerShell quoting

**Symptom:**
```
pamyat search --chat فريق العمل
```
returns no results or a parse error.

**Cause:** PowerShell splits the unquoted Arabic phrase into separate arguments.

**Fix:** Quote the whole phrase with double quotes:
```powershell
pamyat search --chat "فريق العمل"
```

## Ollama connection error

**Symptom:**
```
httpx.ConnectError: [Errno 111] Connection refused
```
when running `pamyat summarize` or `pamyat tasks`.

**Cause:** Ollama is not running, or it listens on a different port.

**Fix:** Start Ollama first:
```bash
ollama serve
```
Then run the command again. `pamyat` only talks to `localhost`; no other address is allowed.

## `mcp` extra missing

**Symptom:**
```
MCP support is not installed. Install it with: pip install 'pamyat[mcp]'
```

**Cause:** The `mcp` package is an optional dependency.

**Fix:**
```bash
pip install 'pamyat[mcp]'
```

## Telegram HTML export imports no messages

**Symptom:** `pamyat import messages.html` prints `messages.html: 0 new, 0 duplicates.`

**Cause:** The HTML file has no text messages the importer recognizes (service events and media-only messages are skipped on purpose), or it is not a Telegram Desktop chat export. Telegram HTML exports are supported alongside JSON (see [FAQ](faq.md)).

**Fix:** Export from Telegram Desktop: Settings → Advanced → Export Telegram data → select "Chats" → format JSON or HTML. Open the chat's `messages.html` (or `result.json`) and check that it contains text messages, then run `pamyat import messages.html --chat "Chat name"`.

## Tesseract is not installed (screenshot OCR)

**Symptom:**
```text
Error: Tesseract is not installed. Install it with Arabic language data. ...
```
when running `pamyat import screenshot.png` or `pamyat ocr screenshot.png`.

**Cause:** The optional local OCR engine is the system `tesseract` binary, and it is not on `PATH`.

**Fix:** Install Tesseract with Arabic language data, then reopen the terminal and check with `pamyat doctor`:
- Windows: install the [UB Mannheim build](https://github.com/UB-Mannheim/tesseract/wiki) and add its install folder to `PATH` (select Arabic during setup).
- macOS: `brew install tesseract tesseract-lang`
- Debian/Ubuntu: `sudo apt install tesseract-ocr tesseract-ocr-ara`

Text imports and search work without Tesseract; only screenshots need it. `pamyat` never sends images to a cloud OCR service as a fallback.

## OCR language data is missing or OCR output is empty

**Symptom:**
```text
Error: Could not read shot.png: Tesseract failed on shot.png: Error opening data file .../ara.traineddata
```
or `pamyat import shot.png` reports `0 new` because the image produced no text.

**Cause:** Tesseract is installed but the requested language data (`ara` by default, or `eng` for `ara+eng`) is missing, or the image has no readable text at this quality.

**Fix:** Install the language pack (`tesseract-lang` on macOS, `tesseract-ocr-ara` on Debian/Ubuntu, or select Arabic in the Windows installer). Use `--lang ara+eng` only when both `ara` and `eng` data are installed. For low-quality or handwritten screenshots, manually written text or a better screenshot works better; v1 OCR is best-effort.
