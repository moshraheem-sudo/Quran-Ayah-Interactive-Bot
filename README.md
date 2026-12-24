# ناشر وبوت آيات القرآن الكريم إلى تيليغرام

مشروع Python لنشر آيات القرآن الكريم تلقائياً إلى قناة تيليغرام **آيات القرآن الكريم** (`@Ayat_iiq`) كل 10 دقائق، مع بطاقة PNG جميلة بألوان متجددة، والنص القرآني بالرسم العثماني، وتلاوة MP3 مستقلة لكل آية بتنويع تلقائي بين القرّاء الـ 15، إضافةً إلى وحدة بوت تفاعلي (`@AuataiQ_bot`) لتصفح القراء والروايات والسور والبحث.

## ما الذي يفعله المشروع؟

### 1. النشر التلقائي إلى القناة (`bot/publisher.py`)
- يجلب النص وبيانات السورة والآية من [Al-Quran Cloud API](https://alquran.cloud/api) بإصدار `quran-uthmani`.
- يبني رابط الصوت وفق نمط EveryAyah.com:
  `https://everyayah.com/data/{reciter-folder}/{SSS}{AAA}.mp3`
- يحمّل ملف MP3 ويتحقق من سلامته وحجمه (أقل من 50 MB) مع بديل احتياطي تلقائي في حال تعذّر التحميل.
- ينشئ بطاقة قرآنية عربية متناسقة ويبدّل تلقائياً بين **10 تصاميم لونية متجددة**.
- ينسّق منشور تيليغرام بشكل مرتب داخل أقواس قرآنية `﴿ ... ﴾` مع اسم السورة ورقم الآية ومعرّف القناة `@Ayat_iiq` ومعرّف البوت `@AuataiQ_bot` (ويظهر اسم القارئ على المقطع الصوتي فقط بدون تكراره في نص الآية).
- يحفظ موضع النشر والقارئ واللون التالي في `data/state.json` بعد كل آية تنجح لمنع التكرار.
- يعمل بانتظام كل **10 دقائق** عبر **GitHub Actions + `cron-job.org`**.

### 2. البوت التفاعلي (`bot/interactive_bot.py`) — اختياري ومستقل عن القناة
- معزول تماماً عن قناة `@Ayat_iiq` ولا يغيّر `data/state.json`.
- يتيح عبر قائمة `/start`:
  - **القراء والروايات (`config/reciters_library.json`):** اختيار القارئ ثم الرواية (مثل عبد الباسط: مجود / مرتل حفص / ورش، الحصري، المنشاوي، وغيرهم).
  - **تلاوات صوتية كاملة أو آية محددة** مع رابط تحميل MP3 مباشر.
  - **قراءة المصحف الشريف كاملاً** داخل البوت مقسماً تلقائياً إلى صفحات.
  - **البحث عن آية قرآنية** بالكلمات العربية أو برقم السورة والآية مثل `2:255`.

## الإعداد على GitHub

1. في مستودع [`Quran-Ayah-Interactive-Bot`](https://github.com/moshraheem-sudo/Quran-Ayah-Interactive-Bot) افتح **Settings → Secrets and variables → Actions** وأضف:

   | Secret | القيمة |
   |---|---|
   | `TELEGRAM_BOT_TOKEN` | رمز البوت من `@BotFather` |
   | `TELEGRAM_CHAT_ID` | `@Ayat_iiq` (أو المعرّف الرقمي `-100...` للقناة الخاصة) |

2. المتغيرات الاختيارية (**Variables**):
   - `CHANNEL_HANDLE`: `@Ayat_iiq`
   - `RECITER_ID`: الافتراضي `rotate` (أو `random` أو معرّف قارئ محدد من `config/reciters.json`).
   - `BATCH_SIZE`: عدد الآيات في كل تشغيل (الافتراضي `10`).
   - `PUBLISH_ORDER`: الافتراضي `varied` (أو `sequential`).
3. فعّل **Read and write permissions** في **Settings → Actions → General → Workflow permissions** ليحفظ GitHub Actions مؤشر `data/state.json`.

> لا تضع أي توكن (`TELEGRAM_BOT_TOKEN` أو GitHub PAT) داخل الكود أو ملفات المستودع؛ استخدم GitHub Secrets فقط.

## الجدولة الدقيقة كل 10 دقائق (`cron-job.org`)

لتفادي تأخير جدولة GitHub Actions الافتراضية، يمكنك تفعيل مهمة `POST` كل 10 دقائق في `cron-job.org`:

- **URL:**
  `https://api.github.com/repos/moshraheem-sudo/Quran-Ayah-Interactive-Bot/actions/workflows/publish-ayah.yml/dispatches`
- **Headers:**
  - `Accept`: `application/vnd.github+json`
  - `Authorization`: `Bearer <FINE_GRAINED_GITHUB_TOKEN>` (بصلاحية `Actions: Read and write` فقط)
  - `User-Agent`: `cron-job-org`
  - `Content-Type`: `application/json`
- **Body:** `{"ref":"main"}`

## التشغيل المحلي والاختبارات

```bash
pip install -r requirements.txt
# تشغيل نشر تجريبي بدون إرسال إلى تيليغرام
python -m bot.publisher --dry-run

# تشغيل الاختبارات
python -m unittest discover -s tests -v
```

لتشغيل البوت التفاعلي على أي سيرفر خارج الشبكات التي تحجب `api.telegram.org`:

```bash
python -m bot.interactive_bot
```

## مصادر البيانات

- **النصوص القرآنية:** Al-Quran Cloud API (`quran-uthmani`).
- **التلاوات الفردية:** EveryAyah.com.
- **التلاوات الكاملة للسور (في البوت التفاعلي):** mp3quran.net.
