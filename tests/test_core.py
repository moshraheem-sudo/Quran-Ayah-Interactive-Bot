import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from PIL import Image

from bot.card import generate_ayah_card
from bot.config import load_reciters
import random
from bot.publisher import advance_cursor, build_rotation_pool, next_reciter_after, select_reciter_candidates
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

    def test_rotation_pool_spaces_duplicate_reciter_styles(self):
        catalog = load_reciters(Path(__file__).resolve().parents[1] / "config" / "reciters.json")
        pool = build_rotation_pool(catalog)
        self.assertEqual(len(pool), len(catalog))
        idx_a = pool.index("husary_128")
        idx_b = pool.index("husary_muallim_128")
        self.assertGreater(abs(idx_a - idx_b), 1)

    def test_rotation_advances_without_repeating_last_reciter(self):
        catalog = load_reciters(Path(__file__).resolve().parents[1] / "config" / "reciters.json")
        state = {"last_published": {"reciter_id": "alafasy_128"}}
        candidates, is_rotating = select_reciter_candidates(catalog, "rotate", state)
        self.assertTrue(is_rotating)
        self.assertNotEqual(candidates[0], "alafasy_128")
        self.assertEqual(candidates[-1], "alafasy_128")
        pool = build_rotation_pool(catalog)
        next_id = next_reciter_after(pool, candidates[0])
        self.assertNotEqual(next_id, candidates[0])

    def test_rotation_honors_saved_next_reciter_and_pool_filter(self):
        catalog = load_reciters(Path(__file__).resolve().parents[1] / "config" / "reciters.json")
        state = {"next_reciter_id": "fares_abbad_64", "last_published": {"reciter_id": "abdulbasit_murattal_192"}}
        pool_filter = ("abdulbasit_murattal_192", "fares_abbad_64", "maher_almuaiqly_128")
        candidates, is_rotating = select_reciter_candidates(catalog, "rotate", state, pool_ids=pool_filter)
        self.assertTrue(is_rotating)
        self.assertEqual(candidates[0], "fares_abbad_64")
        self.assertEqual(set(candidates), set(pool_filter))

    def test_random_mode_avoids_repeating_previous_reciter_first(self):
        catalog = load_reciters(Path(__file__).resolve().parents[1] / "config" / "reciters.json")
        state = {"last_published": {"reciter_id": "abdulbasit_murattal_192"}}
        candidates, is_rotating = select_reciter_candidates(catalog, "random", state, rng=random.Random(42))
        self.assertTrue(is_rotating)
        self.assertNotEqual(candidates[0], "abdulbasit_murattal_192")
        self.assertEqual(candidates[-1], "abdulbasit_murattal_192")

    def test_pinned_reciter_id_returns_single_candidate(self):
        catalog = load_reciters(Path(__file__).resolve().parents[1] / "config" / "reciters.json")
        candidates, is_rotating = select_reciter_candidates(catalog, "fares_abbad_64", {})
        self.assertFalse(is_rotating)
        self.assertEqual(candidates, ["fares_abbad_64"])

    def test_compact_card_is_landscape_and_themes_rotate(self):
        from bot.card import THEMES
        from bot.publisher import next_theme_index

        short_ayah = Ayah(1, 1, 1, "بِسْمِ اللَّهِ الرَّحْمَٰنِ الرَّحِيمِ", "سُورَةُ ٱلْفَاتِحَةِ", "Al-Fatiha", 7)
        with TemporaryDirectory() as folder:
            out_a = Path(folder) / "card-a.png"
            out_b = Path(folder) / "card-b.png"
            generate_ayah_card(short_ayah, "مشاري بن راشد العفاسي", out_a, theme_index=0, channel_handle="@Ayat_iiq")
            generate_ayah_card(short_ayah, "عبد الباسط عبد الصمد", out_b, theme_index=1, channel_handle="@Ayat_iiq")
            with Image.open(out_a) as img_a, Image.open(out_b) as img_b:
                self.assertEqual(img_a.size, (900, 900))
                self.assertEqual(img_b.size, (900, 900))
                self.assertNotEqual(img_a.getpixel((10, 10)), img_b.getpixel((10, 10)))

        self.assertGreaterEqual(len(THEMES), 6)
        self.assertEqual(next_theme_index({"published_count": 1}), 1 % len(THEMES))
        self.assertEqual(next_theme_index({"next_theme_index": 3}), 3)

    def test_long_ayah_card_is_generated_without_exceeding_canvas(self):
        long_text = " ".join(["يَا أَيُّهَا الَّذِينَ آمَنُوا"] * 90)
        ayah = Ayah(282, 2, 282, long_text, "سُورَةُ البَقَرَةِ", "Al-Baqara", 286)
        with TemporaryDirectory() as folder:
            output = Path(folder) / "long-ayah.png"
            generate_ayah_card(ayah, "مشاري بن راشد العفاسي", output, theme_index=2)
            with Image.open(output) as image:
                self.assertEqual(image.size, (864, 1152))
                self.assertEqual(image.format, "PNG")

    def test_sanitize_arabic_ui_text_replaces_missing_font_punctuation(self):
        from bot.card import _sanitize_arabic_ui_text

        self.assertEqual(_sanitize_arabic_ui_text("محمود خليل الحصري (المرتل)"), "محمود خليل الحصري «المرتل»")
        self.assertEqual(_sanitize_arabic_ui_text("قارئ — رواية - حفص • عاصم"), "قارئ، رواية، حفص، عاصم")

    def test_all_themes_and_long_footer_render_cleanly(self):
        from bot.card import THEMES

        ayah = Ayah(2, 1, 2, "ٱلْحَمْدُ لِلَّهِ رَبِّ ٱلْعَـٰلَمِينَ", "سُورَةُ ٱلْفَاتِحَةِ", "Al-Fatiha", 7)
        with TemporaryDirectory() as folder:
            for idx, theme in enumerate(THEMES):
                out = Path(folder) / f"{idx:02d}-{theme.name}.png"
                generate_ayah_card(
                    ayah,
                    "محمود خليل الحصري (المرتل)",
                    out,
                    theme_index=idx,
                    channel_handle="@Quran_Ayah_Channel_Official",
                )
                with Image.open(out) as image:
                    self.assertEqual(image.size, (900, 900))
                    self.assertEqual(image.format, "PNG")

    def test_varied_permutation_covers_entire_quran_and_repeats(self):
        from bot.publisher import TOTAL_QURAN_AYAHS, varied_global_ayah_number

        cycle_one = [varied_global_ayah_number(i) for i in range(TOTAL_QURAN_AYAHS)]
        self.assertEqual(len(set(cycle_one)), TOTAL_QURAN_AYAHS)
        self.assertEqual(min(cycle_one), 1)
        self.assertEqual(max(cycle_one), TOTAL_QURAN_AYAHS)
        # Consecutive posts should jump across the Quran instead of going ayah-by-ayah.
        self.assertGreater(abs(cycle_one[1] - cycle_one[0]), 100)
        # Cycle 2 starts cleanly with a valid ayah in a shifted order.
        cycle_two_start = varied_global_ayah_number(TOTAL_QURAN_AYAHS)
        self.assertTrue(1 <= cycle_two_start <= TOTAL_QURAN_AYAHS)
        self.assertNotEqual(cycle_two_start, cycle_one[0])

    def test_format_ayah_caption_anchors_rtl_and_splits_very_long_ayah(self):
        from bot.telegram_client import format_ayah_caption

        short_ayah = Ayah(1, 1, 1, "بِسْمِ ٱللَّهِ ٱلرَّحْمَـٰنِ ٱلرَّحِيمِ", "سُورَةُ ٱلْفَاتِحَةِ", "Al-Fatiha", 7)
        photo_caption, full_msg, inline = format_ayah_caption(short_ayah, "مشاري <العفاسي>")
        self.assertTrue(inline)
        self.assertEqual(photo_caption, full_msg)
        self.assertIn("\u200f﴿", photo_caption)
        self.assertNotIn("القارئ:", photo_caption)
        self.assertIn("@Ayat_iiq", photo_caption)
        self.assertNotIn("@AuataiQ_bot", photo_caption)
        self.assertNotIn("\u06dd", photo_caption)
        self.assertIn(" ١ ﴾", photo_caption)

        long_ayah = Ayah(282, 2, 282, "أ" * 1050, "سُورَةُ البَقَرَةِ", "Al-Baqara", 286)
        photo_caption, full_msg, inline = format_ayah_caption(long_ayah, "عبد الباسط عبد الصمد")
        self.assertFalse(inline)
        self.assertLessEqual(len(photo_caption), 980)
        self.assertGreater(len(full_msg), 1000)

    def test_quran_cycle_restarts_after_an_nas(self):
        last_ayah = Ayah(6236, 114, 6, "نَصّ", "الناس", "An-Naas", 6)
        self.assertEqual(advance_cursor(last_ayah), {"surah": 1, "ayah": 1})


    def test_weighted_batch_reciters_distribution(self):
        from bot.publisher import PRIORITY_ABDULBASIT, PRIORITY_MINSHAWI, _build_weighted_batch_reciters

        catalog = load_reciters(Path(__file__).resolve().parents[1] / "config" / "reciters.json")
        schedule = _build_weighted_batch_reciters(catalog, 20, {})
        self.assertEqual(len(schedule), 20)
        self.assertEqual(schedule.count(PRIORITY_MINSHAWI), 5)
        self.assertEqual(schedule.count(PRIORITY_ABDULBASIT), 5)
        others = [r for r in schedule if r not in (PRIORITY_MINSHAWI, PRIORITY_ABDULBASIT)]
        self.assertEqual(len(others), 10)
        # Ensure consecutive items are never identical.
        for a, b in zip(schedule, schedule[1:]):
            self.assertNotEqual(a, b)


if __name__ == "__main__":
    unittest.main()
