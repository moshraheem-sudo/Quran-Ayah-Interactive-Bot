# ناشر آيات القرآن الكريم إلى تيليغرام

بوت Python ينشر دفعة من **5 آيات قرآنية في كل تشغيل** (كل 10 دقائق افتراضياً)، مع بطاقة PNG أفقية مدمجة تظهر كاملة وواضحة داخل تيليغرام بألوان متجددة تلقائياً، والنص القرآني بالرسم العثماني، وتسجيل MP3 مستقل لكل آية مع التنويع التلقائي بين القرّاء الـ 15.

## ما الذي يفعله؟

- يجلب النص وبيانات السورة والآية من Al-Quran Cloud API، بإصدار `quran-uthmani`.
- يبني رابط الصوت وفق النمط الموجود في مشروع [Quran-Tajweed](https://github.com/moshraheem-sudo/Quran-Tajweed):
  `https://everyayah.com/data/{reciter-folder}/{SSS}{AAA}.mp3`
- يحمّل ملف MP3 ويتحقق من أنه ملف صوتي حقيقي وأقل من حد Telegram البالغ 50 MB، مع بديل احتياطي تلقائي في حال تعذّر تحميل ملف قارئ معين.
- ينشئ بطاقة قرآنية عربية **أفقية مدمجة** (`1200×675` للآيات العادية و`1200×760` للطويلة) تظهر **كاملة بدون اقتصاص** داخل تيليغرام على الهاتف والحاسوب، ويبدّل تلقائياً بين **10 تصاميم لونية متجددة** (8 داكنة هادئة: الزمردي، الكحلي، البرغندي، التركواز، العنبر، الزيتوني، النيلي، الفحمي + تصميمين فاتحين: الرق الدافئ واللؤلؤي) مع 3 أنماط للزخارف الجانبية.
- ينسّق منشور تيليغرام بشكل جميل داخل أقواس قرآنية `﴿ ... ﴾` مع اسم السورة ورقم الآية واسم القارئ، ثم يرسل التلاوة الصوتية كردّ مرتبط بالمنشور.
- يحفظ موضع النشر والقارئ واللون التالي في `data/state.json` بعد كل آية تنجح، لمنع التكرار تماماً.
- ينشر **5 آيات كل 10 دقائق** تلقائياً عبر GitHub Actions (قابل للتعديل عبر متغير `BATCH_SIZE`).

## مصادر البيانات والصوت

**النص:** `GET https://api.alquran.cloud/v1/ayah/{surah}:{ayah}/quran-uthmani` — لا يحتاج مفتاح API.

**الصوت:** ملفات EveryAyah.com مقسمة آيةً بآية. يتكون اسم الملف من رقم السورة بثلاث خانات ثم رقم الآية بثلاث خانات، مثل `001001.mp3` و`002255.mp3`.

**قائمة القرّاء:** مقتبسة بياناتياً من `shared/data/reciters.json` في مشروع Quran-Tajweed، مع الاحتفاظ بمعرّفات القرّاء ومجلدات EveryAyah وأسمائهم.

## الإعداد على GitHub

1. أنشئ بوتاً من [@BotFather](https://t.me/BotFather)، وأضفه مشرفاً إلى قناة تيليغرام مع صلاحية **Post Messages**.
2. في مستودع [`Quran-Ayah-Telegram-Bot`](https://github.com/moshraheem-sudo/Quran-Ayah-Telegram-Bot) افتح **Settings → Secrets and variables → Actions → New repository secret** وأضف:

   | Secret | القيمة |
   |---|---|
   | `TELEGRAM_BOT_TOKEN` | رمز البوت من BotFather |
   | `TELEGRAM_CHAT_ID` | `@ChannelUsername` للقناة العامة، أو المعرّف الرقمي `-100...` للقناة الخاصة |

3. (اختياري) من **Settings → Secrets and variables → Actions → Variables** يمكنك ضبط:
   - `RECITER_ID`: الافتراضي **`rotate`** للتنويع التلقائي بين جميع القرّاء الـ 15 بدون تكرار قارئ مرتين متتاليتين (مع المباعدة تلقائياً بين روايتي الحصري). كما يدعم **`random`** (عشوائي بدون تكرار متتالي) أو تثبيت معرّف قارئ محدد مثل `abdulbasit_murattal_192`.
   - `RECITER_POOL`: (اختياري) قائمة معرّفات مفصولة بفاصلة لتحديد قرّاء معينين فقط للتنويع بينهم.
   - `BATCH_SIZE`: (اختياري) عدد الآيات المتتالية في كل تشغيل؛ الافتراضي **`5`**.
   - `CHANNEL_HANDLE`: (اختياري) معرّف القناة المعروض أسفل البطاقة (يؤخذ تلقائياً من `TELEGRAM_CHAT_ID` إذا بدأ بـ `@`).
4. صلاحية **Read and write permissions** مفعّلة في **Settings → Actions → General → Workflow permissions** حتى يحفظ GitHub Actions موضع الآية في `data/state.json`.
5. افتح **Actions → Publish Quran Ayah to Telegram → Run workflow** لتجربة أول نشر (يمكن تفعيل خيار `dry_run` للتجربة بدون إرسال إلى تيليغرام). بعد إضافة أسرار تيليغرام سيعمل تلقائياً كل 10 دقائق.

> لا تضع `TELEGRAM_BOT_TOKEN` داخل ملفات المشروع أو في commits. استخدم GitHub Secrets فقط.

## القرّاء المتاحون

راجع `config/reciters.json` (جميعهم 15 قارئاً مفعّلين في وضع التنويع التلقائي `rotate`). أمثلة على المعرّفات:

- `alafasy_128` — مشاري بن راشد العفاسي
- `husary_128` — محمود خليل الحصري (المرتل)
- `husary_muallim_128` — الحصري (المصحف المعلم)
- `abdulbasit_murattal_192` — عبد الباسط عبد الصمد
- `minshawi_murattal_128` — محمد صديق المنشاوي
- `fares_abbad_64` — فارس عباد
- `maher_almuaiqly_128` — ماهر المعيقلي

## التشغيل محلياً

يتطلب Python 3.11 أو أحدث، ووجود خط عربي مثل Noto Naskh Arabic.

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
# املأ TELEGRAM_BOT_TOKEN و TELEGRAM_CHAT_ID داخل .env
python -m bot.publisher
```

توليد البطاقة وفحص المصدرين دون إرسال شيء إلى تيليغرام:

```bash
python -m bot.publisher --dry-run
```

نشر آية محددة لمرة واحدة، دون تغيير المؤشر التلقائي:

```bash
python -m bot.publisher --surah 2 --ayah 255
```

## تخصيص الجدولة والقارئ

- غيّر cron في `.github/workflows/publish-ayah.yml` لتعديل تكرار النشر.
- غيّر متغير Actions `RECITER_ID` لاختيار قارئ مختلف.
- يبدأ المؤشر من الفاتحة 1:1 ويتقدم آيةً آية حتى الناس 114:6، ثم يبدأ دورة جديدة من البداية.
- المدخلات اليدوية `surah` و`ayah` في `workflow_dispatch` تنشر آية محددة دون تغيير مؤشر القراءة المستمر.

## الاختبارات

```bash
python -m unittest discover -s tests -v
```

## ملاحظات مهمة

- API النص مصدره Al-Quran Cloud، ويستخدم الرسم العثماني `quran-uthmani`. يوصى بمراجعة النصوص القرآنية من جهة علمية موثوقة قبل الاعتماد العام.
- ملفات الصوت مستضافة على EveryAyah.com. تحقق من شروط الإتاحة وحقوق إعادة النشر لكل قارئ، ولا سيما عند الاستخدام التجاري.
- يتطلب البوت اتصالاً بالإنترنت إلى Al-Quran Cloud وEveryAyah وTelegram.
