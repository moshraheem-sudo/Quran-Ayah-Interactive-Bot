# Data and code attribution

This project is a new Telegram publishing utility. It does not copy the Android application or its audio player implementation.

## Quran-Tajweed reference

The per-ayah audio URL convention and reciter metadata are adapted from:
- Repository: https://github.com/moshraheem-sudo/Quran-Tajweed
- Model: `app/src/main/java/com/example/qurancore/model/QuranModels.kt` (`ReciterInfo.buildAyahUrl`)
- Reciter catalog: `shared/data/reciters.json`
- Data/source manifest: `shared/data/data_manifest.json`

The referenced project identifies EveryAyah.com as its per-ayah audio source and Al-Quran Cloud's `quran-tajweed` edition as its source dataset. This publisher uses the plain Uthmani text edition (`quran-uthmani`) to avoid embedding Tajweed annotation markers in Telegram messages.

## Quran text

Text is requested from Al-Quran Cloud's public API:
- Documentation: https://alquran.cloud/api
- Endpoint pattern: `GET /v1/ayah/{surah}:{ayah}/{edition}`
- Edition: `quran-uthmani`

## Audio

Per-ayah audio URLs are generated from the EveryAyah.com archive pattern using the reciter subfolder and six-digit filename `SSSAAA.mp3`. Reciter audio rights and any commercial-use terms remain subject to the respective rights holders and archive terms.

## Telegram

Posting uses the Telegram Bot API (`sendPhoto`, `sendMessage`, and `sendAudio`): https://core.telegram.org/bots/api

## Font

The GitHub Actions workflow installs Noto fonts from the Ubuntu package repository. The font is not vendored in this repository; consult the font package's license for redistribution terms if you later bundle it.
