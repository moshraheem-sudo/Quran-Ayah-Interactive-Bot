import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from PIL import Image

from bot.card import generate_ayah_card
from bot.config import load_reciters
from bot.publisher import advance_cursor
from bot.quran_api import Ayah, build_ayah_audio_url, build_api_ayah_url, parse_ayah_payload


class QuranPublisherTests(unittest.TestCase):
    def test_everyayah_filename_pattern(self):
        self.assertEqual(
            build_ayah_audio_url("https://everyayah.com/data/Alafasy_128kbps/", 1, 1),
            "https://everyayah.com/data/Alafasy_128kbps/001001.mp3",
        )
        self.assertEqual(
            build_ayah_audio_url("https://everyayah.com/data/Alafasy_128kbps", 2, 255),
            "https://everyayah.com/data/Alafasy_128kbps/002255.mp3",
        )

    def test_api_url(self):
        self.assertEqual(
            build_api_ayah_url("https://api.alquran.cloud/v1", 2, 255, "quran-uthmani"),
            "https://api.alquran.cloud/v1/ayah/2:255/quran-uthmani",
        )

    def test_parse_ayah_payload(self):
        payload = {
            "code": 200,
            "status": "OK",
            "data": {
                "number": 1,
                "text": "بِسْمِ اللَّهِ الرَّحْمَٰنِ الرَّحِيمِ",
                "numberInSurah": 1,
                "surah": {"number": 1, "name": "سُورَةُ ٱلْفَاتِحَةِ", "englishName": "Al-Faatiha", "numberOfAyahs": 7},
            },
        }
        ayah = parse_ayah_payload(payload)
        self.assertEqual((ayah.surah_number, ayah.ayah_number), (1, 1))
        self.assertEqual(ayah.surah_ayah_count, 7)

    def test_cursor_moves_within_surah_and_between_surahs(self):
        fatiha_last = Ayah(7, 1, 7, "نَصّ", "الفاتحة", "Al-Fatiha", 7)
        self.assertEqual(advance_cursor(fatiha_last), {"surah": 2, "ayah": 1})
        baqarah_first = Ayah(8, 2, 1, "نَصّ", "البقرة", "Al-Baqara", 286)
        self.assertEqual(advance_cursor(baqarah_first), {"surah": 2, "ayah": 2})

    def test_reciter_catalog_contains_expected_sources(self):
        catalog = load_reciters(Path(__file__).resolve().parents[1] / "config" / "reciters.json")
        self.assertIn("alafasy_128", catalog)
        self.assertIn("husary_128", catalog)
        self.assertTrue(catalog["alafasy_128"]["baseUrl"].startswith("https://everyayah.com/data/"))

    def test_long_ayah_card_is_generated_without_exceeding_canvas(self):
        long_text = " ".join(["يَا أَيُّهَا الَّذِينَ آمَنُوا"] * 90)
        ayah = Ayah(282, 2, 282, long_text, "سُورَةُ البَقَرَةِ", "Al-Baqara", 286)
        with TemporaryDirectory() as folder:
            output = Path(folder) / "long-ayah.png"
            generate_ayah_card(ayah, "مشاري بن راشد العفاسي", output)
            with Image.open(output) as image:
                self.assertEqual(image.size, (1080, 1350))
                self.assertEqual(image.format, "PNG")

    def test_quran_cycle_restarts_after_an_nas(self):
        last_ayah = Ayah(6236, 114, 6, "نَصّ", "الناس", "An-Naas", 6)
        self.assertEqual(advance_cursor(last_ayah), {"surah": 1, "ayah": 1})


if __name__ == "__main__":
    unittest.main()
