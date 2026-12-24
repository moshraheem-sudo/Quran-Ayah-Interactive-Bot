"""Generate a polished Arabic square-ish verse card for Telegram."""

from __future__ import annotations

import math
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, features

from bot.quran_api import Ayah

WIDTH, HEIGHT = 1080, 1350
GOLD = (213, 180, 112)
IVORY = (248, 241, 222)
MUTED = (199, 205, 190)


def _rtl(text: str) -> str:
    # Pillow RAQM performs Arabic shaping and bidirectional layout without reversing glyphs.
    return text


def _font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont:
    candidates = [
        "/usr/share/fonts/truetype/noto/NotoNaskhArabic-Bold.ttf" if bold else "/usr/share/fonts/truetype/noto/NotoNaskhArabic-Regular.ttf",
        "/usr/share/fonts/truetype/noto/NotoNaskhArabicUI-Bold.ttf" if bold else "/usr/share/fonts/truetype/noto/NotoNaskhArabicUI-Regular.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    ]
    if not features.check_feature("raqm"):
        raise RuntimeError("Pillow was built without libraqm; install a Pillow build with RAQM support for Arabic shaping.")
    for candidate in candidates:
        if Path(candidate).exists():
            return ImageFont.truetype(candidate, size=size, layout_engine=ImageFont.Layout.RAQM)
    raise FileNotFoundError("No Arabic font found. Install fonts-noto-core on Linux.")


def _wrap_arabic(text: str, font: ImageFont.FreeTypeFont, max_width: int) -> list[str]:
    words = text.split()
    lines: list[str] = []
    current = ""
    probe = ImageDraw.Draw(Image.new("RGB", (1, 1)))
    for word in words:
        candidate = f"{current} {word}".strip()
        visual = _rtl(candidate)
        width = probe.textbbox((0, 0), visual, font=font, direction="rtl", language="ar")[2]
        if width <= max_width or not current:
            current = candidate
        else:
            lines.append(current)
            current = word
    if current:
        lines.append(current)
    return lines


def _text_block(draw: ImageDraw.ImageDraw, text: str, center_y: int, max_width: int) -> None:
    """Fit a readable excerpt inside the panel; the full verse is always sent in Telegram."""
    max_lines = 9
    max_height = 540
    size = 66
    lines: list[str] = []
    font = _font(size)

    while size >= 36:
        font = _font(size)
        lines = _wrap_arabic(text, font, max_width)
        line_height = int(size * 1.42)
        if len(lines) <= max_lines and len(lines) * line_height <= max_height:
            break
        size -= 2

    # Exceptionally long verses (notably Al-Baqarah 2:282) remain complete in
    # the Telegram text message; the image uses a deliberate, clean preview.
    if len(lines) > max_lines or len(lines) * int(size * 1.42) > max_height:
        size = 36
        font = _font(size)
        lines = _wrap_arabic(text, font, max_width)
        lines = lines[:max_lines]
        if lines:
            last = lines[-1].rstrip()
            probe = ImageDraw.Draw(Image.new("RGB", (1, 1)))
            while last:
                candidate = last + "..."
                width = probe.textbbox((0, 0), candidate, font=font, direction="rtl", language="ar")[2]
                if width <= max_width:
                    break
                last = last.rsplit(" ", 1)[0] if " " in last else last[:-1]
            lines[-1] = (last + "...") if last else "..."

    line_height = int(size * 1.42)
    total_height = len(lines) * line_height
    y = center_y - total_height // 2
    for line in lines:
        draw.text((WIDTH // 2, y), _rtl(line), font=font, fill=IVORY, anchor="mt", stroke_width=0, direction="rtl", language="ar")
        y += line_height


def generate_ayah_card(ayah: Ayah, reciter_name: str, output_path: Path) -> Path:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    image = Image.new("RGB", (WIDTH, HEIGHT), (9, 35, 32))
    pixels = image.load()
    top = (7, 28, 31)
    bottom = (19, 73, 59)
    for y in range(HEIGHT):
        t = y / max(1, HEIGHT - 1)
        color = tuple(round(top[i] * (1 - t) + bottom[i] * t) for i in range(3))
        for x in range(WIDTH):
            glow = max(0.0, 1.0 - math.sqrt(((x - WIDTH / 2) / 760) ** 2 + ((y - 410) / 900) ** 2))
            pixels[x, y] = tuple(min(255, round(color[i] + glow * (7 if i == 1 else 3))) for i in range(3))

    draw = ImageDraw.Draw(image)
    # Double ornamental frame with restrained corner motifs.
    draw.rounded_rectangle((34, 34, WIDTH - 34, HEIGHT - 34), radius=34, outline=GOLD, width=3)
    draw.rounded_rectangle((51, 51, WIDTH - 51, HEIGHT - 51), radius=27, outline=(114, 133, 104), width=1)
    for x in (93, WIDTH - 93):
        for y in (96, HEIGHT - 96):
            draw.ellipse((x - 8, y - 8, x + 8, y + 8), fill=GOLD)
            draw.line((x - 26, y, x + 26, y), fill=GOLD, width=1)
            draw.line((x, y - 26, x, y + 26), fill=GOLD, width=1)

    # Header.
    header_font = _font(36, bold=True)
    draw.text((WIDTH // 2, 132), _rtl("آيَةٌ مِنَ الْقُرْآنِ الْكَرِيمِ"), font=header_font, fill=GOLD, anchor="mm", direction="rtl", language="ar")
    draw.line((300, 184, WIDTH - 300, 184), fill=(139, 129, 87), width=2)

    surah_font = _font(54, bold=True)
    draw.text((WIDTH // 2, 260), _rtl(ayah.surah_name), font=surah_font, fill=IVORY, anchor="mm", direction="rtl", language="ar")
    sub_font = _font(28)
    draw.text((WIDTH // 2, 315), _rtl(f"الآية رقم {ayah.ayah_number}"), font=sub_font, fill=MUTED, anchor="mm", direction="rtl", language="ar")

    # Central verse panel.
    draw.rounded_rectangle((106, 392, WIDTH - 106, 1065), radius=34, fill=(12, 48, 43), outline=(99, 125, 92), width=2)
    draw.ellipse((WIDTH // 2 - 44, 360, WIDTH // 2 + 44, 448), fill=(18, 67, 56), outline=GOLD, width=3)
    number_font = _font(35, bold=True)
    draw.text((WIDTH // 2, 404), str(ayah.ayah_number), font=number_font, fill=GOLD, anchor="mm")
    _text_block(draw, ayah.text, center_y=735, max_width=790)

    draw.line((225, 1120, WIDTH - 225, 1120), fill=(139, 129, 87), width=2)
    footer_font = _font(30)
    draw.text((WIDTH // 2, 1178), _rtl(f"تلاوة القارئ: {reciter_name}"), font=footer_font, fill=IVORY, anchor="mm", direction="rtl", language="ar")
    tiny_font = _font(24)
    draw.text((WIDTH // 2, 1242), _rtl("رواية حفص عن عاصم"), font=tiny_font, fill=MUTED, anchor="mm", direction="rtl", language="ar")

    # Soft finishing pass keeps the frame crisp while slightly softening the background texture.
    image.save(output_path, format="PNG", optimize=True)
    return output_path
