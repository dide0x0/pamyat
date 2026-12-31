# بالعربية

[English](README.md) · **العربية**

[![CI](https://github.com/dide0x0/pamyat/actions/workflows/ci.yml/badge.svg)](https://github.com/dide0x0/pamyat/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/dide0x0/pamyat?color=2dd4bf)](https://github.com/dide0x0/pamyat/releases)
[![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-3776ab.svg)](pyproject.toml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

**Память** (بالروسية: ذاكرة) أداة سطر أوامر تعمل محليًا بالكامل. تستورد محادثاتك من واتساب وتيليجرام وديسكورد وسيجنال وسلاك (ولقطات الشاشة عبر OCR محلي)، وتبني فهرسًا هجينًا (كلمات مفتاحية + معنى) داخل ملف SQLite واحد، ثم تجيب عن أسئلتك بالعربية. لا حساب، ولا مفتاح API، ولا تغادر بيانات محادثاتك جهازك.

```bash
pip install pamyat
pamyat demo
```

`pamyat demo` يبني قاعدة بيانات تجريبية في ثوانٍ ويجيب عن أول سؤال، دون أي إعداد.

## المشكلة

- البحث الحرفي يضيع بين آلاف الرسائل: تكتب كلمة واحدة ولا تجد ما تريد.
- الأسئلة الطبيعية مثل «متى اتفقنا على موعد السفر؟» أو «ماذا وعد أحمد؟» لا تجد جوابًا في البحث التقليدي.
- معظم الأدوات ترفع محادثاتك إلى السحابة.
- الأدوات الموجودة إما لنظام واحد أو لا تجمع واتساب وتيليجرام وديسكورد وسيجنال وسلاك بدعم عربي جيد.

## ما تقدمه

| الميزة | الوصف |
|---|---|
| استيراد مرن | واتساب `.txt` (أندرويد وآيفون، عربي وإنجليزي، رسائل متعددة الأسطر)، وتيليجرام `.json` و`.html`، وديسكورد، وسيجنال، وسلاك (مجلد مساحة العمل أو قناة واحدة أو ملف يومي JSON). واستيراد مجلد يضم صادرات مختلطة بأمر واحد |
| OCR للقطات الشاشة | استيراد لقطات شاشة المحادثات (`.png` و`.jpg` و`.jpeg` و`.webp` و`.tif` و`.tiff`) عبر Tesseract محلي، أو تشغيل `pamyat ocr <image>` لطباعة النص أو أسطر بأسلوب واتساب. تُخزَّن النتائج في كاش، ولا تغادر الصور جهازك |
| بحث هجين | FTS5 (BM25) + متجهات (`sqlite-vec` أو بديل محمول) + دمج RRF، مع `--chat` و`--platform` و`--sender` و`--since`/`--until` في كل الأوضاع |
| صيغة الاستعلام | عوامل داخل النص: `from:` و`chat:`/`in:` و`platform:` و`since:` و`until:` (وبالعربية: `من:` و`في:` و`منصة:` و`منذ:` و`حتى:`)، وعبارات بين علامتي اقتباس، واستثناء بـ `-كلمة` أو `-"عبارة"` |
| سياق الرسالة | `pamyat context <id>` يعرض الرسالة مع ما قبلها وما بعدها في المحادثة نفسها |
| الأشخاص | `pamyat people` يرتب المرسلين حسب عدد الرسائل مع المحادثات والمنصات وأول وآخر تاريخ |
| خط زمني للمواضيع | `pamyat topics` يقسم المحادثة إلى فترات متصلة ويستخرج الكلمات المفتاحية |
| تصدير | `pamyat export` بصيغة Markdown أو JSON أو CSV أو صفحة HTML مستقلة (تدعم الاتجاه من اليمين إلى اليسار وتعمل دون اتصال) مع نفس المرشحات |
| ملخصات عربية | عبر Ollama محلي ونموذج `granite3.2:8b` |
| استخراج الوعود | «من وعد بماذا ومتى» كمصفوفة JSON منظمة |
| وكلاء محليون | `pamyat mcp` يشغّل خادم Model Context Protocol عبر stdio للبحث والسياق والأشخاص والمحادثات والمواضيع والملخصات والوعود |
| محلي 100% | لا تخرج بيانات محادثاتك من جهازك: الاتصال فقط بـ `localhost` لأجل Ollama، مع تنزيل واحد لنموذج التضمين إن ثبّت `[semantic]` |

## البدء السريع

### 1. التثبيت

```bash
# الأساسي (خفيف)
pip install pamyat

# البحث الدلالي الحقيقي مع sqlite-vec
pip install "pamyat[semantic]"

# خادم MCP
pip install "pamyat[mcp]"
```

راجع [إعداد MCP](docs/mcp.md) لأمثلة Cursor وClaude Desktop، وموضع `--db` قبل `mcp`.

أو من المصدر:

```bash
git clone https://github.com/dide0x0/pamyat.git
pip install "./pamyat[semantic]"
```

يتطلب Python 3.11 أو أحدث. الأساسيات تعتمد على `typer` و`rich` و`httpx` فقط.

### 2. جرّبها في 30 ثانية

```bash
pamyat demo
```

يستورد محادثتين تجريبيتين، يبني الفهرس، ويطبع أفضل النتائج للسؤال «موعد السفر».

### 3. استورد محادثاتك

**واتساب:** من التطبيق: افتح المحادثة ← القائمة ← «المزيد» ← «تصدير المحادثة» ← «بدون وسائط». تحصل على ملف `.txt`.

**تيليجرام (سطح المكتب):** الإعدادات ← متقدم ← «تصدير بيانات تيليجرام» ← اختر «المحادثات» ← JSON أو HTML. تحصل على `result.json` أو `messages.html`، وكلاهما مدعوم.

**ديسكورد:** استخدم [DiscordChatExporter](https://github.com/Tyrrrz/DiscordChatExporter) لتصدير القناة بصيغة JSON.

**سيجنال (سطح المكتب):** افتح المحادثة ← القائمة ← «تصدير المحادثة» لتحفظها ملف `.txt`.

**سلاك:** قائمة مساحة العمل ← الأدوات والإعدادات ← إعدادات مساحة العمل ← استيراد/تصدير البيانات ← تصدير ← اختر المدة الزمنية. فك ضغط الملف؛ المجلد الذي يحتوي `users.json` و`channels.json` ومجلدات القنوات هو التصدير. استورد المجلد كاملًا، أو مجلد قناة واحدة إن أردت.

**لقطات الشاشة:** ثبّت [Tesseract](https://github.com/tesseract-ocr/tesseract) مع بيانات اللغة العربية (`ara`، و`eng` إن أردت النص المختلط `ara+eng`) وتأكد أن `tesseract` على `PATH`. مثلًا: نسخة [UB Mannheim](https://github.com/UB-Mannheim/tesseract/wiki) على Windows، أو `brew install tesseract tesseract-lang` على macOS، أو `sudo apt install tesseract-ocr tesseract-ocr-ara` على Debian/Ubuntu. بعدها استورد الصور مباشرة؛ ويعرض `pamyat doctor` حالة المحرك.

```bash
pamyat import chat.txt
pamyat import result.json --chat "فريق العمل"
pamyat import messages.html --chat "فريق العمل"
pamyat import general.json --platform discord
pamyat import signal-chat.txt
pamyat import slack-export/
pamyat import exports/          # أي مجلد صادرات، حتى لو جمع منصات مختلفة
pamyat import *.txt --platform whatsapp
pamyat import screenshot.png --chat "فريق العمل"
pamyat ocr screenshot.png --lang ara+eng
pamyat ocr screenshot.png --format whatsapp --date 2025-01-15
```

الاستيراد آمن للتكرار: الملف نفسه لا يضيف رسائل مكررة. في سلاك تتحول الإشارات مثل `<@U123>` وروابط القنوات إلى أسماء مقروءة (`@name` و`#channel`)، وتبقى الروابط بتسمياتها، وتُتجاهل رسائل الانضمام والمغادرة، والرسائل التي تحمل فقط مرفقًا أو ملفًا تحتفظ بملخص المرفق أو اسم الملف. تُخزَّن أوقات سلاك بتوقيت UTC. كل لقطة شاشة تصبح رسالة واحدة مرسلها `OCR`، ووقتها من EXIF `DateTimeOriginal` (أو وقت تعديل الملف)، واسم محادثتها اسم الملف (أو `--chat`). تُخزَّن نتائج OCR في كاش داخل قاعدة البيانات، فلا يعيد الاستيراد تشغيل Tesseract للصورة نفسها؛ وإصدار محرك أحدث أو `--lang` مختلف يُعامل كبصمة جديدة. يُتجاهل النص الفارغ من OCR.

### 4. ابنِ الفهرس الدلالي

```bash
pamyat embed
```

- مع `[semantic]`: يستخدم `fastembed` ونموذج `intfloat/multilingual-e5-small`. يُنزّل النموذج مرة واحدة ثم يعمل دون شبكة.
- بدونه: يستخدم فهرس `hash` (كلمات وحروف) فورًا.

### 5. اسأل

```bash
pamyat search "متى اتفقنا على موعد السفر؟"
pamyat search "وعود أحمد" --chat "العمل" --limit 5
pamyat search "خطة التسويق" --mode semantic
pamyat search "التقرير" --since 2025-01-01 --sender "سارة" --json
pamyat search "موعد السفر" --platform whatsapp
```

`--since` و`--until` يقبلان `YYYY-MM-DD` ويشملان الطرفين، ويعملان مع `--mode` و`--chat` و`--platform` و`--sender` و`--limit` و`--json`. و`--sender` يأخذ الاسم الكامل كما يظهر في النتائج. و`--platform` يقبل `whatsapp` أو `telegram` أو `discord` أو `signal` أو `slack` أو `screenshot`.

ويمكنك وضع المرشحات داخل الاستعلام مباشرة:

```bash
pamyat search 'موعد السفر from:أحمد since:2024-05-01'
pamyat search '"خطة التسويق" -مسودة' --chat "العمل"
pamyat search 'platform:slack from:Ahmed deploy' --limit 5
pamyat search 'from:Sara until:2024-05-31' --json
```

- العوامل: `from:NAME` و`chat:NAME` (أو `in:NAME`) و`platform:NAME` و`since:YYYY-MM-DD` و`until:YYYY-MM-DD`. وبالعربية أيضًا: `من:` و`في:` و`منصة:` و`منذ:` و`حتى:`.
- ضع القيم التي فيها مسافات بين علامتي اقتباس، مثل `from:"Ahmed Ali"`.
- `"عبارة حرفية"` تجد الكلمات متجاورة، و`-كلمة` أو `-"عبارة"` تستثني الرسائل المطابقة.
- يجب أن يتفق العامل داخل النص مع الخيار المقابل له؛ إذا اختلفت القيمتان يتوقف الأمر برسالة واضحة بدل التخمين.
- الاستعلام المكوَّن من عوامل أو استثناءات فقط يعرض الرسائل المطابقة من الأحدث إلى الأقدم.
- تعمل الصيغة في الأوضاع `hybrid` و`fts` و`semantic`. الاستثناءات تُطبَّق على نتائج الكلمات والمتجهات قبل الترتيب، والعبارات الحرفية يطابقها البحث الكلمي كلمة بكلمة.

نتائج البحث في الطرفية تعرض `#id` لكل رسالة، لتتمريره إلى `pamyat context`.

### 6. اقرأ سياق النتيجة واعرف من في الأرشيف

```bash
pamyat context 42 --before 3 --after 3
pamyat people --chat "فريق العمل"
pamyat people --platform slack --since 2024-05-01 --json
```

`pamyat context` يطبع رسالة واحدة مع ما يصل إلى `--before` و`--after` رسالة مجاورة لها في المحادثة نفسها وعلى المنصة نفسها (الافتراضي 2 لكل جهة، والحد الأقصى 50). يقبل المعرّف من `search --json` أو `#id` الظاهر في النتائج.

`pamyat people` يرتب المرسلين حسب عدد الرسائل ويعرض عدد المحادثات والمنصات وأول وآخر تاريخ. يقبل `--chat` و`--platform` و`--since` و`--until` و`--limit` (الافتراضي 50، والحد الأقصى 500) و`--json`.

### 7. المواضيع والتصدير

```bash
pamyat topics --chat "رحلة العمل" --json
pamyat export --chat "العمل" --format md
pamyat export --chat "فريق العمل" --format html -o team.html
pamyat export --chat "Team" --since 2024-05-01 --until 2024-05-31 --format csv
```

`pamyat export` يصدّر محادثة واحدة بترتيبها الزمني بصيغة Markdown (الافتراضية) أو JSON أو CSV أو HTML. تصدير HTML صفحة واحدة مستقلة بأنماط CSS مضمّنة، تتجه من اليمين إلى اليسار للمحادثات العربية، مع `dir="auto"` للرسائل المختلطة، ودون أي سكربتات أو موارد خارجية. افتحها في أي متصفح أو اطبعها؛ تعمل دون اتصال.

### 8. الملخصات والوعود (اختياري، عبر Ollama)

```bash
ollama pull granite3.2:8b
pamyat summarize --chat "رحلة العمل"
pamyat tasks --chat "فريق العمل"
```

## الأوامر

| الأمر | الغرض |
|---|---|
| `pamyat demo` | تجربة فورية ببيانات مرفقة |
| `pamyat import PATH...` | استيراد ملفات أو لقطات شاشة أو مجلدات صادرات، ومنها مجلد تصدير سلاك |
| `pamyat ocr IMAGE` | استخراج النص من لقطة شاشة محليًا (نص عادي أو صيغة واتساب، مع `--json`) |
| `pamyat embed [--reset]` | بناء المتجهات أو إعادة بنائها |
| `pamyat search QUERY` | بحث هجين أو حرفي أو دلالي، مع خيارات أو عوامل داخل النص |
| `pamyat context ID` | عرض رسالة مع ما قبلها وما بعدها في المحادثة نفسها |
| `pamyat people` | قائمة المرسلين حسب عدد الرسائل وتواريخ نشاطهم |
| `pamyat topics` | خط زمني للمواضيع |
| `pamyat export` | تصدير النتائج md/json/csv/html |
| `pamyat summarize` | تلخيص محادثة بالعربية |
| `pamyat tasks` | استخراج الوعود كـ JSON |
| `pamyat chats` | عرض المحادثات وعدد الرسائل |
| `pamyat stats` | إحصاءات قاعدة البيانات |
| `pamyat mcp` | خادم MCP عبر stdio |
| `pamyat doctor` | فحص الإعداد والأجزاء الاختيارية |
| `pamyat --version` | رقم الإصدار |

خيار عام: `--db PATH` لاختيار ملف قاعدة البيانات (الافتراضي `~/.pamyat/pamyat.db`).

## الخصوصية

- التخزين محلي في ملف واحد: `~/.pamyat/pamyat.db`.
- لا يوجد كود يرسل بياناتك إلى خادم خارجي.
- `PAMYAT_OLLAMA_URL` وغيره من الإعدادات تقبل `localhost` و`127.0.0.1` و`::1` فقط.
- `fastembed` قد ينزّل النموذج مرة واحدة عند أول استخدام. لمنع أي اتصال: `PAMYAT_EMBED_BACKEND=hash`.
- OCR لقطات الشاشة يشغّل ملف `tesseract` المحلي فقط؛ لا تُرسل الصور إلى خدمة OCR سحابية، ويُخزَّن النص المستخرج في قاعدة بياناتك فقط.
- `pamyat doctor` يعرض حالة Ollama و`sqlite-vec` والنموذج ومحرك OCR.
- ملفات `.db` مستثناة في `.gitignore`. لا تشارك قاعدة بياناتك.

تفاصيل أكثر في [docs/privacy.md](docs/privacy.md).
لمشاكل التثبيت والتشغيل، راجع [Troubleshooting](docs/troubleshooting.md).

## كيف تعمل

1. المستورد يحوّل الملف إلى `Message(platform, chat_id, sender, timestamp, text)` ويحذف التكرار ببصمة SHA-256. ولقطات الشاشة تمر أولًا عبر Tesseract محلي، وتُخزَّن نتائجها في كاش حسب بصمة الصورة وإصدار المحرك واللغة.
2. محلل الاستعلام يفصل العوامل داخل النص والعبارات الحرفية والاستثناءات، ويتحقق من اتفاقها مع الخيارات قبل البحث.
3. فهرس FTS5 يخزّن نصًا موحّدًا وجذوعًا مبسّطة للكلمات، فيجد «احمد» و«أحمد» و«موعدُ» و«موعد» و«التقرير» و«تقرير» سواء.
4. الفهرس الدلالي يخزّن متجهًا لكل رسالة في `sqlite-vec` مع نسخة محمولة.
5. البحث الهجين يدمج ترتيب FTS5 وترتيب KNN عبر `Σ 1/(60 + rank)`.
6. الملخصات ترسل نص المحادثة إلى Ollama المحلي فقط.

## التطوير

```bash
git clone https://github.com/dide0x0/pamyat.git
cd pamyat
python -m venv .venv
source .venv/bin/activate   # على ويندوز: .venv\Scripts\activate
pip install -e ".[dev]"
pytest
```

اختبارات المشروع لا تحتاج إنترنت ولا Ollama ولا `sqlite-vec`.

اقرأ [CONTRIBUTING.md](CONTRIBUTING.md)، ثم افتح مسألة أو نقاشًا بفكرة للبحث أو الملخصات أو مستورد جديد.

## الرخصة

MIT — انظر [LICENSE](LICENSE).
