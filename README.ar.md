# بالعربية

[English](README.md) · **العربية**

[![CI](https://github.com/dide0x0/pamyat/actions/workflows/ci.yml/badge.svg)](https://github.com/dide0x0/pamyat/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/dide0x0/pamyat?color=2dd4bf)](https://github.com/dide0x0/pamyat/releases)
[![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-3776ab.svg)](pyproject.toml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

**Память** (بالروسية: ذاكرة) أداة سطر أوامر تعمل محليًا بالكامل. تستورد محادثاتك من واتساب وتيليجرام وديسكورد وسيجنال، وتبني فهرسًا هجينًا (كلمات مفتاحية + معنى) داخل ملف SQLite واحد، ثم تجيب عن أسئلتك بالعربية. لا حساب، ولا مفتاح API، ولا اتصال خارج جهازك.

```bash
pip install https://github.com/dide0x0/pamyat/releases/latest/download/pamyat-0.6.0-py3-none-any.whl
pamyat demo
```

`pamyat demo` يبني قاعدة بيانات تجريبية في ثوانٍ ويجيب عن أول سؤال، دون أي إعداد.

## المشكلة

- البحث الحرفي يضيع بين آلاف الرسائل: تكتب كلمة واحدة ولا تجد ما تريد.
- الأسئلة الطبيعية مثل «متى اتفقنا على موعد السفر؟» أو «ماذا وعد أحمد؟» لا تجد جوابًا في البحث التقليدي.
- معظم الأدوات ترفع محادثاتك إلى السحابة.
- الأدوات الموجودة إما لنظام واحد أو لا تجمع المنصات الأربع بدعم عربي جيد.

## ما تقدمه

| الميزة | الوصف |
|---|---|
| استيراد مرن | واتساب `.txt` (أندرويد وآيفون، عربي وإنجليزي، رسائل متعددة الأسطر)، وتيليجرام `.json`، وديسكورد، وسيجنال |
| بحث هجين | FTS5 (BM25) + متجهات (`sqlite-vec` أو بديل محمول) + دمج RRF |
| صيغ الكلمات العربية | توحيد الهمزات والألف والياء والتاء المربوطة، وتجاهل التشكيل، مع لهجات خليجية ومصرية وشامية |
| مرشحات | حسب المحادثة والمنصة والمرسل والتاريخ (`--since` و`--until`) |
| خط زمني للمواضيع | `pamyat topics` يقسم المحادثة إلى فترات متصلة ويستخرج الكلمات المفتاحية |
| تصدير | `pamyat export` بصيغة Markdown أو JSON أو CSV مع نفس المرشحات |
| ملخصات عربية | عبر Ollama محلي ونموذج `granite3.2:8b` |
| استخراج الوعود | «من وعد بماذا ومتى» كمصفوفة JSON منظمة |
| وكلاء محليون | `pamyat mcp` يشغّل خادم Model Context Protocol عبر stdio |
| محلي 100% | لا اتصال خارج `localhost`، و`pamyat doctor` يتحقق من ذلك |

## البدء السريع

### 1. التثبيت

```bash
# الأساسي (خفيف)
pip install https://github.com/dide0x0/pamyat/releases/latest/download/pamyat-0.6.0-py3-none-any.whl

# البحث الدلالي الحقيقي مع sqlite-vec
pip install "pamyat[semantic] @ https://github.com/dide0x0/pamyat/releases/latest/download/pamyat-0.6.0-py3-none-any.whl"

# خادم MCP
pip install "pamyat[mcp] @ https://github.com/dide0x0/pamyat/releases/latest/download/pamyat-0.6.0-py3-none-any.whl"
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

**تيليجرام (سطح المكتب):** الإعدادات ← الخصوصية والأمان ← «تصدير بياناتي» ← اختر «المحادثات» ← JSON. تحصل على `result.json`.

```bash
pamyat import chat.txt
pamyat import result.json --chat "فريق العمل"
pamyat import *.txt --platform whatsapp
```

الاستيراد آمن للتكرار: الملف نفسه لا يضيف رسائل مكررة.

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
```

### 6. المواضيع والتصدير

```bash
pamyat topics --chat "رحلة العمل" --json
pamyat export --chat "العمل" --format md
```

### 7. الملخصات والوعود (اختياري، عبر Ollama)

```bash
ollama pull granite3.2:8b
pamyat summarize --chat "رحلة العمل"
pamyat tasks --chat "فريق العمل"
```

## الأوامر

| الأمر | الغرض |
|---|---|
| `pamyat demo` | تجربة فورية ببيانات مرفقة |
| `pamyat import PATH...` | استيراد ملفات واتساب/تيليجرام/ديسكورد/سيجنال |
| `pamyat embed [--reset]` | بناء المتجهات أو إعادة بنائها |
| `pamyat search QUERY` | بحث هجين أو حرفي أو دلالي |
| `pamyat topics` | خط زمني للمواضيع |
| `pamyat export` | تصدير النتائج md/json/csv |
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
- `pamyat doctor` يعرض حالة Ollama و`sqlite-vec` والنموذج.
- ملفات `.db` مستثناة في `.gitignore`. لا تشارك قاعدة بياناتك.

تفاصيل أكثر في [docs/privacy.md](docs/privacy.md).

## كيف تعمل

1. المستورد يحوّل الملف إلى `Message(platform, chat_id, sender, timestamp, text)` ويحذف التكرار ببصمة SHA-256.
2. فهرس FTS5 يخزّن نصًا موحّدًا، فيجد «احمد» و«أحمد» و«موعدُ» و«موعد» سواء.
3. الفهرس الدلالي يخزّن متجهًا لكل رسالة في `sqlite-vec` مع نسخة محمولة.
4. البحث الهجين يدمج ترتيب FTS5 وترتيب KNN عبر `Σ 1/(60 + rank)`.
5. الملخصات ترسل نص المحادثة إلى Ollama المحلي فقط.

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

اقرأ [CONTRIBUTING.md](CONTRIBUTING.md). القضايا المناسبة للبداية موسومة بـ[good first issue](https://github.com/dide0x0/pamyat/labels/good%20first%20issue).

## الرخصة

MIT — انظر [LICENSE](LICENSE).
