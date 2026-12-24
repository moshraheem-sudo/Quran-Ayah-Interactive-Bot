import unittest
from pathlib import Path

from bot.interactive_bot import (
    DEFAULT_LIBRARY_PATH,
    InteractiveQuranBot,
    chunk_surah_text,
    find_riwaya,
    load_reciters_library,
    parse_ayah_reference,
)
from bot.quran_api import Ayah, build_full_surah_audio_url


class InteractiveBotTests(unittest.TestCase):
    def test_reciters_library_includes_abdulbasit_riwayat(self):
        library = load_reciters_library(DEFAULT_LIBRARY_PATH)
        self.assertGreaterEqual(len(library), 10)
        abdulbasit = next(r for r in library if r["id"] == "abdulbasit")
        self.assertGreaterEqual(len(abdulbasit["riwayat"]), 3)
        labels = " ".join(rw["label"] for rw in abdulbasit["riwayat"])
        self.assertIn("المجود", labels)
        self.assertIn("المرتل", labels)
        self.assertIn("ورش", labels)

        found = find_riwaya(library, "abdulbasit_mujawwad")
        self.assertIsNotNone(found)
        assert found is not None
        reciter, riwaya = found
        self.assertEqual(reciter["id"], "abdulbasit")
        self.assertTrue(riwaya["fullSurahBaseUrl"].startswith("https://"))

    def test_full_surah_audio_url_format(self):
        self.assertEqual(
            build_full_surah_audio_url("https://server7.mp3quran.net/basit", 1),
            "https://server7.mp3quran.net/basit/001.mp3",
        )
        self.assertEqual(
            build_full_surah_audio_url("https://server7.mp3quran.net/basit/", 114),
            "https://server7.mp3quran.net/basit/114.mp3",
        )

    def test_parse_ayah_reference(self):
        self.assertEqual(parse_ayah_reference("2:255"), (2, 255))
        self.assertEqual(parse_ayah_reference("18 10"), (18, 10))
        self.assertEqual(parse_ayah_reference("114-6"), (114, 6))
        self.assertIsNone(parse_ayah_reference("الحمد لله"))
        self.assertIsNone(parse_ayah_reference("115:1"))

    def test_chunk_surah_text_respects_telegram_limit(self):
        ayahs = [
            Ayah(i, 2, i, f"آية رقم {i} " + ("وَاللَّهُ عَلِيمٌ حَكِيمٌ " * 12), "سُورَةُ البَقَرَةِ", "Al-Baqara", 40)
            for i in range(1, 41)
        ]
        pages = chunk_surah_text("سُورَةُ البَقَرَةِ", ayahs, max_chars=1200)
        self.assertGreater(len(pages), 1)
        for page in pages:
            self.assertLessEqual(len(page), 1200)
            self.assertIn("سُورَةُ البَقَرَةِ", page)

    def test_main_menu_and_reciter_callback_data_under_64_bytes(self):
        bot = InteractiveQuranBot(bot_token="dummy-token-for-unit-test", library_path=DEFAULT_LIBRARY_PATH)
        try:
            _, kb = bot._main_menu_payload()
            for row in kb["inline_keyboard"]:
                for btn in row:
                    if "callback_data" in btn:
                        self.assertLessEqual(len(btn["callback_data"].encode("utf-8")), 64)
            rec_kb = bot._reciters_keyboard()
            for row in rec_kb["inline_keyboard"]:
                for btn in row:
                    if "callback_data" in btn:
                        self.assertLessEqual(len(btn["callback_data"].encode("utf-8")), 64)
        finally:
            bot.close()


if __name__ == "__main__":
    unittest.main()
