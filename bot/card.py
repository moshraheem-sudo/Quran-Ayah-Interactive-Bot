"""Generate compact, multi-theme Arabic Quran verse cards sized cleanly for Telegram."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont, features

from bot.quran_api import Ayah


@dataclass(frozen=True)
class CardTheme:
    name: str
    top: tuple[int, int, int]
    bottom: tuple[int, int, int]
    glow: tuple[int, int, int]
    panel: tuple[int, int, int]
    panel_border: tuple[int, int, int]
    accent: tuple[int, int, int]
    accent_soft: tuple[int, int, int]
    text: tuple[int, int, int]
    muted: tuple[int, int, int]
    glow_alpha: int = 48


# Ordered so every 5-ayah batch mixes jewel dark tones with a warm light card for variety.
THEMES: tuple[CardTheme, ...] = (
    CardTheme(
        name="emerald",
        top=(7, 34, 33),
        bottom=(18, 72, 58),
        glow=(40, 128, 102),
        panel=(10, 46, 41),
        panel_border=(96, 130, 105),
        accent=(222, 189, 118),
        accent_soft=(152, 134, 88),
        text=(249, 243, 228),
        muted=(194, 206, 194),
    ),
    CardTheme(
        name="sapphire",
        top=(10, 24, 52),
        bottom=(22, 52, 92),
        glow=(56, 108, 168),
        panel=(14, 34, 68),
        panel_border=(92, 126, 168),
        accent=(226, 194, 128),
        accent_soft=(144, 132, 98),
        text=(246, 244, 236),
        muted=(188, 203, 222),
    ),
    CardTheme(
        name="parchment",
        top=(247, 241, 228),
        bottom=(235, 225, 204),
        glow=(255, 250, 238),
        panel=(252, 248, 239),
        panel_border=(196, 174, 132),
        accent=(146, 106, 44),
        accent_soft=(186, 156, 104),
        text=(24, 52, 43),
        muted=(88, 96, 82),
        glow_alpha=70,
    ),
    CardTheme(
        name="burgundy",
        top=(44, 16, 28),
        bottom=(78, 28, 48),
        glow=(152, 62, 92),
        panel=(56, 22, 36),
        panel_border=(148, 92, 112),
        accent=(232, 192, 146),
        accent_soft=(158, 120, 104),
        text=(250, 241, 236),
        muted=(216, 192, 198),
    ),
    CardTheme(
        name="teal",
        top=(8, 36, 44),
        bottom=(18, 76, 86),
        glow=(44, 140, 152),
        panel=(12, 49, 58),
        panel_border=(88, 138, 146),
        accent=(228, 200, 142),
        accent_soft=(136, 132, 102),
        text=(246, 246, 240),
        muted=(188, 210, 212),
    ),
    CardTheme(
        name="amber",
        top=(42, 24, 18),
        bottom=(78, 44, 28),
        glow=(154, 96, 56),
        panel=(52, 30, 22),
        panel_border=(150, 112, 82),
        accent=(234, 196, 122),
        accent_soft=(166, 132, 86),
        text=(251, 242, 226),
        muted=(216, 196, 174),
    ),
    CardTheme(
        name="pearl",
        top=(238, 242, 247),
        bottom=(221, 229, 238),
        glow=(255, 255, 255),
        panel=(247, 249, 252),
        panel_border=(164, 180, 198),
        accent=(126, 98, 52),
        accent_soft=(154, 144, 122),
        text=(24, 38, 62),
        muted=(86, 100, 120),
        glow_alpha=75,
    ),
    CardTheme(
        name="olive",
        top=(26, 36, 20),
        bottom=(54, 70, 38),
        glow=(106, 132, 74),
        panel=(36, 48, 28),
        panel_border=(124, 138, 96),
        accent=(228, 198, 120),
        accent_soft=(154, 138, 90),
        text=(249, 244, 228),
        muted=(204, 212, 188),
    ),
    CardTheme(
        name="indigo",
        top=(24, 20, 52),
        bottom=(48, 38, 92),
        glow=(104, 88, 168),
        panel=(32, 28, 66),
        panel_border=(116, 108, 162),
        accent=(230, 200, 144),
        accent_soft=(146, 132, 110),
        text=(248, 245, 250),
        muted=(198, 196, 222),
    ),
    CardTheme(
        name="slate",
        top=(20, 26, 34),
        bottom=(42, 52, 66),
        glow=(86, 108, 132),
        panel=(28, 36, 46),
        panel_border=(106, 120, 138),
        accent=(220, 190, 126),
        accent_soft=(140, 128, 98),
        text=(248, 247, 242),
        muted=(194, 202, 212),
    ),
)

# Compact 1:1 square (and 3:4 for long ayahs) stays small, crisp, and uncropped inside Telegram.
COMPACT_WIDTH, COMPACT_HEIGHT = 900, 900
TALL_WIDTH, TALL_HEIGHT = 864, 1152


def select_theme(index: int | None = None) -> CardTheme:
    if index is None:
        return THEMES[0]
    return THEMES[index % len(THEMES)]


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


def _latin_font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont:
    candidates = [
        "/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/noto/NotoSans-Regular.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
    ]
    for candidate in candidates:
        if Path(candidate).exists():
            return ImageFont.truetype(candidate, size=size)
    return _font(size, bold=bold)


def _wrap_arabic(text: str, font: ImageFont.FreeTypeFont, max_width: int) -> list[str]:
    words = text.split()
    lines: list[str] = []
    current = ""
    probe = ImageDraw.Draw(Image.new("RGB", (1, 1)))
    for word in words:
        candidate = f"{current} {word}".strip()
        width = probe.textbbox((0, 0), candidate, font=font, direction="rtl", language="ar")[2]
        if width <= max_width or not current:
            current = candidate
        else:
            lines.append(current)
            current = word
    if current:
        lines.append(current)
    return lines


_TATWEEL = "\u0640"
_ARABIC_MARKS = set("\u0610\u0611\u0612\u0613\u0614\u0615\u0616\u0617\u0618\u0619\u061a\u064b\u064c\u064d\u064e\u064f\u0650\u0651\u0652\u0653\u0654\u0655\u0656\u0657\u0658\u0659\u065a\u065b\u065c\u065d\u065e\u065f\u0670\u06d6\u06d7\u06d8\u06d9\u06da\u06db\u06dc\u06df\u06e0\u06e1\u06e2\u06e3\u06e4\u06e7\u06e8\u06ea\u06eb\u06ec\u06ed")
_KASHIDA_AFTER = set("بتثجحخسشصضطظعغفقكلمنهيئ")
_ARABIC_LETTERS = _KASHIDA_AFTER | set("اأإآٱدذرزوؤةى")


def _justify_kashida_line(
    line: str,
    font: ImageFont.FreeTypeFont,
    target_width: int,
    max_per_line: int = 10,
) -> str:
    """Conservatively add tatweel (ـ) after valid dual-joining letters to gently justify a non-last line."""
    probe = ImageDraw.Draw(Image.new("RGB", (1, 1)))
    cur_w = probe.textbbox((0, 0), line, font=font, direction="rtl", language="ar")[2]
    if cur_w <= 0 or cur_w >= target_width - 4 or cur_w < int(target_width * 0.68):
        return line

    chars = list(line)
    slots: list[int] = []
    i = 0
    while i < len(chars):
        ch = chars[i]
        if ch in _KASHIDA_AFTER:
            j = i + 1
            while j < len(chars) and chars[j] in _ARABIC_MARKS:
                j += 1
            if j < len(chars) and chars[j] in _ARABIC_LETTERS:
                if not (ch == "ل" and chars[j] in "اأإآٱ"):
                    slots.append(j)
            i = j
            continue
        i += 1

    if not slots:
        return line

    slots = list(reversed(slots))
    counts = [0] * len(slots)
    added = 0
    while added < max_per_line:
        progressed = False
        for idx in range(len(slots)):
            if added >= max_per_line:
                break
            counts[idx] += 1
            out = chars[:]
            for s_pos, cnt in sorted(zip(slots, counts), key=lambda item: item[0], reverse=True):
                if cnt:
                    out.insert(s_pos, _TATWEEL * cnt)
            candidate = "".join(out)
            cand_w = probe.textbbox((0, 0), candidate, font=font, direction="rtl", language="ar")[2]
            if cand_w > target_width:
                counts[idx] -= 1
                continue
            added += 1
            progressed = True
            if cand_w >= target_width - 6:
                return candidate
        if not progressed:
            break

    out = chars[:]
    for s_pos, cnt in sorted(zip(slots, counts), key=lambda item: item[0], reverse=True):
        if cnt:
            out.insert(s_pos, _TATWEEL * cnt)
    return "".join(out)


def _sanitize_arabic_ui_text(text: str) -> str:
    """Replace punctuation missing from NotoNaskhArabic with native glyphs to avoid tofu boxes."""
    cleaned = (
        text.replace("(", "«")
        .replace(")", "»")
        .replace("[", "«")
        .replace("]", "»")
        .replace("{", "«")
        .replace("}", "»")
        .replace("—", "،")
        .replace("–", "،")
        .replace("-", "،")
        .replace("•", "،")
        .replace("·", "،")
    )
    cleaned = re.sub(r"\s+،", "،", cleaned)
    return re.sub(r"\s+", " ", cleaned).strip()


def _build_background(width: int, height: int, theme: CardTheme, variant: int) -> Image.Image:
    # Fast vertical gradient strip resized cleanly to the target canvas.
    strip = Image.new("RGB", (1, height))
    strip_pixels = strip.load()
    for y in range(height):
        t = y / max(1, height - 1)
        strip_pixels[0, y] = tuple(round(theme.top[i] * (1 - t) + theme.bottom[i] * t) for i in range(3))
    bg = strip.resize((width, height), resample=Image.Resampling.BILINEAR)

    # Soft radial ambient glow whose horizontal position shifts subtly across variants.
    glow_layer = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    glow_draw = ImageDraw.Draw(glow_layer)
    cx_options = (width // 2, int(width * 0.32), int(width * 0.68))
    cx = cx_options[variant % len(cx_options)]
    cy = int(height * 0.34)
    rx, ry = int(width * 0.44), int(height * 0.62)
    glow_draw.ellipse((cx - rx, cy - ry, cx + rx, cy + ry), fill=(*theme.glow, theme.glow_alpha))
    glow_layer = glow_layer.filter(ImageFilter.GaussianBlur(radius=90))

    return Image.alpha_composite(bg.convert("RGBA"), glow_layer).convert("RGB")


def _draw_diamond(draw: ImageDraw.ImageDraw, cx: int, cy: int, r: int, color: tuple[int, int, int]) -> None:
    draw.polygon([(cx, cy - r), (cx + r, cy), (cx, cy + r), (cx - r, cy)], fill=color)


def _draw_corner_ornament(
    draw: ImageDraw.ImageDraw,
    cx: int,
    cy: int,
    sx: int,
    sy: int,
    style: int,
    accent: tuple[int, int, int],
    accent_soft: tuple[int, int, int],
) -> None:
    """Draw one of three subtle geometric corner motifs to keep posts visually fresh."""
    mode = style % 3
    if mode == 0:
        _draw_diamond(draw, cx, cy, 7, accent)
        draw.line((cx - 18, cy, cx + 18, cy), fill=accent_soft, width=1)
        draw.line((cx, cy - 18, cx, cy + 18), fill=accent_soft, width=1)
    elif mode == 1:
        arm = 18
        draw.line((cx - sx * arm, cy, cx, cy), fill=accent, width=2)
        draw.line((cx, cy - sy * arm, cx, cy), fill=accent, width=2)
        _draw_diamond(draw, cx - sx * 7, cy - sy * 7, 4, accent_soft)
    else:
        draw.ellipse((cx - 9, cy - 9, cx + 9, cy + 9), outline=accent_soft, width=1)
        _draw_diamond(draw, cx, cy, 5, accent)


def _fit_verse_lines(text: str, max_width: int, max_height: int, max_lines: int) -> tuple[ImageFont.FreeTypeFont, list[str], int]:
    """Fit clean Quranic text inside the verse panel; exceptionally long ayahs show a clean excerpt."""
    font = _font(64)
    lines: list[str] = []
    size = 64
    line_mult = 1.48

    while size >= 30:
        font = _font(size)
        lines = _wrap_arabic(text, font, max_width)
        line_height = int(size * line_mult)
        if len(lines) <= max_lines and len(lines) * line_height <= max_height:
            return font, lines, line_height
        size -= 2

    # Very long ayahs (e.g. 2:282) keep a graceful excerpt on the card while the full ayah is sent in text.
    size = 30
    font = _font(size)
    line_height = int(size * line_mult)
    raw_lines = _wrap_arabic(text, font, max_width)[:max_lines]
    if raw_lines:
        last = raw_lines[-1].rstrip()
        probe = ImageDraw.Draw(Image.new("RGB", (1, 1)))
        while last:
            candidate = f"{last} ..."
            w = probe.textbbox((0, 0), candidate, font=font, direction="rtl", language="ar")[2]
            if w <= max_width:
                break
            last = last.rsplit(" ", 1)[0] if " " in last else last[:-1]
        raw_lines[-1] = f"{last} ..." if last else "..."
    return font, raw_lines, line_height


def _measure_rtl_pair(
    draw: ImageDraw.ImageDraw,
    right_text: str,
    left_text: str,
    font: ImageFont.FreeTypeFont,
    diamond_radius: int,
    gap: int,
) -> tuple[int, int, int]:
    r_box = draw.textbbox((0, 0), right_text, font=font, direction="rtl", language="ar")
    l_box = draw.textbbox((0, 0), left_text, font=font, direction="rtl", language="ar")
    r_w = r_box[2] - r_box[0]
    l_w = l_box[2] - l_box[0]
    total_w = r_w + gap + diamond_radius * 2 + gap + l_w
    return r_w, l_w, total_w


def _draw_rtl_pair(
    draw: ImageDraw.ImageDraw,
    center_x: int,
    center_y: int,
    right_text: str,
    left_text: str,
    font: ImageFont.FreeTypeFont,
    fill: tuple[int, int, int],
    diamond_color: tuple[int, int, int],
    diamond_radius: int = 5,
    gap: int = 24,
    right_edge: int | None = None,
) -> None:
    """Draw two RTL text segments with a crisp vector diamond between them."""
    _, l_w, total_w = _measure_rtl_pair(draw, right_text, left_text, font, diamond_radius, gap)
    if right_edge is not None:
        left_edge = right_edge - total_w
    else:
        left_edge = center_x - total_w // 2
        right_edge = left_edge + total_w
    diamond_x = left_edge + l_w + gap + diamond_radius

    draw.text((left_edge, center_y), left_text, font=font, fill=fill, anchor="lm", direction="rtl", language="ar")
    _draw_diamond(draw, diamond_x, center_y + 2, diamond_radius, diamond_color)
    draw.text((right_edge, center_y), right_text, font=font, fill=fill, anchor="rm", direction="rtl", language="ar")


def generate_ayah_card(
    ayah: Ayah,
    reciter_name: str,
    output_path: Path,
    theme_index: int | None = None,
    channel_handle: str = "",
) -> Path:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    resolved_index = ayah.global_number - 1 if theme_index is None else theme_index
    theme = select_theme(resolved_index)

    # Use slightly taller landscape only for longer ayahs while staying uncropped in Telegram.
    is_long = len(ayah.text) > 190
    width, height = (TALL_WIDTH, TALL_HEIGHT) if is_long else (COMPACT_WIDTH, COMPACT_HEIGHT)
    image = _build_background(width, height, theme, resolved_index)
    draw = ImageDraw.Draw(image)

    # Crisp double frame with comfortable safe margins (prevents cropping on Telegram mobile).
    outer_pad = 24
    inner_pad = 36
    draw.rounded_rectangle(
        (outer_pad, outer_pad, width - outer_pad, height - outer_pad),
        radius=26,
        outline=theme.accent,
        width=3,
    )
    draw.rounded_rectangle(
        (inner_pad, inner_pad, width - inner_pad, height - inner_pad),
        radius=20,
        outline=theme.accent_soft,
        width=1,
    )

    # Corner ornaments rotate subtly across posts to avoid visual monotony.
    corner_offset = 60
    corners = (
        (corner_offset, corner_offset, -1, -1),
        (width - corner_offset, corner_offset, 1, -1),
        (corner_offset, height - corner_offset, -1, 1),
        (width - corner_offset, height - corner_offset, 1, 1),
    )
    for cx, cy, sx, sy in corners:
        _draw_corner_ornament(draw, cx, cy, sx, sy, resolved_index, theme.accent, theme.accent_soft)

    # Sleek header row: Surah name ◆ Ayah number.
    surah_font = _font(36, bold=True)
    header_y = 86
    _draw_rtl_pair(
        draw,
        center_x=width // 2,
        center_y=header_y,
        right_text=_sanitize_arabic_ui_text(ayah.surah_name),
        left_text=f"الآية {ayah.ayah_number}",
        font=surah_font,
        fill=theme.accent,
        diamond_color=theme.accent,
        diamond_radius=5,
        gap=22,
    )

    # Divider with centered diamond motif under header.
    div_y = 128
    div_margin = 130
    draw.line((div_margin, div_y, width // 2 - 22, div_y), fill=theme.accent_soft, width=2)
    draw.line((width // 2 + 22, div_y, width - div_margin, div_y), fill=theme.accent_soft, width=2)
    _draw_diamond(draw, width // 2, div_y, 6, theme.accent)

    # Central verse panel filling the card cleanly with balanced breathing room.
    panel_top = 156
    panel_bottom = height - 108
    panel_left = 68
    panel_right = width - 68
    draw.rounded_rectangle(
        (panel_left, panel_top, panel_right, panel_bottom),
        radius=24,
        fill=theme.panel,
        outline=theme.panel_border,
        width=2,
    )

    max_lines = 10 if is_long else 7
    panel_height = panel_bottom - panel_top
    verse_max_width = (panel_right - panel_left) - 72
    font, lines, line_height = _fit_verse_lines(
        ayah.text,
        max_width=verse_max_width,
        max_height=panel_height - 56,
        max_lines=max_lines,
    )
    if len(lines) > 1:
        lines = [
            _justify_kashida_line(line, font, verse_max_width) if idx < len(lines) - 1 else line
            for idx, line in enumerate(lines)
        ]

    # Center vertically using actual rendered glyph bounds rather than nominal line_height.
    boxes = [
        draw.textbbox((0, 0), line, font=font, anchor="mt", direction="rtl", language="ar")
        for line in lines
    ]
    min_top = min(idx * line_height + box[1] for idx, box in enumerate(boxes))
    max_bottom = max(idx * line_height + box[3] for idx, box in enumerate(boxes))
    center_y = (panel_top + panel_bottom) // 2
    y = center_y - (min_top + max_bottom) // 2
    def _to_arabic_indic(num: int) -> str:
        return str(num).translate(str.maketrans("0123456789", "٠١٢٣٤٥٦٧٨٩"))

    def _draw_ayah_end_medallion(cx: int, cy: int, radius: int, label: str) -> None:
        # Subtle ornate rosette: outer ring + inner ring + 4 small cardinal petals + centered Arabic-Indic number.
        draw.ellipse((cx - radius, cy - radius, cx + radius, cy + radius), fill=theme.panel, outline=theme.accent, width=2)
        inner_r = max(4, radius - 4)
        draw.ellipse((cx - inner_r, cy - inner_r, cx + inner_r, cy + inner_r), outline=theme.accent_soft, width=1)
        petal = max(2, radius // 6)
        _draw_diamond(draw, cx, cy - radius - petal // 2, petal, theme.accent)
        _draw_diamond(draw, cx, cy + radius + petal // 2, petal, theme.accent)
        _draw_diamond(draw, cx - radius - petal // 2, cy, petal, theme.accent_soft)
        _draw_diamond(draw, cx + radius + petal // 2, cy, petal, theme.accent_soft)
        num_font_size = max(13, int(radius * (0.68 if len(label) >= 3 else 0.80)))
        num_font = _font(num_font_size, bold=True)
        draw.text((cx, cy), label, font=num_font, fill=theme.accent, anchor="mm", direction="rtl", language="ar")

    for idx, line in enumerate(lines):
        is_last_line = idx == len(lines) - 1
        line_box = boxes[idx]
        line_w = line_box[2] - line_box[0]
        line_h = line_box[3] - line_box[1]
        line_mid_y = y + (line_box[1] + line_box[3]) // 2
        if is_last_line and not line.endswith("..."):
            medallion_r = max(21, min(32, int(font.size * 0.62)))
            gap = 14
            # Shift the last line slightly right so text + medallion remain visually centered together.
            shift = (medallion_r * 2 + gap) // 2
            text_x = width // 2 + shift
            max_allowed_left = panel_left + 26 + medallion_r
            medallion_cx = max(max_allowed_left, text_x - line_w // 2 - gap - medallion_r)
            draw.text(
                (text_x, y),
                line,
                font=font,
                fill=theme.text,
                anchor="mt",
                direction="rtl",
                language="ar",
            )
            _draw_ayah_end_medallion(medallion_cx, line_mid_y, medallion_r, _to_arabic_indic(ayah.ayah_number))
        else:
            draw.text(
                (width // 2, y),
                line,
                font=font,
                fill=theme.text,
                anchor="mt",
                direction="rtl",
                language="ar",
            )
        y += line_height

    # Compact footer inside safe frame with collision-free spacing between reciter & handle.
    footer_y = height - 68
    clean_reciter = _sanitize_arabic_ui_text(reciter_name)
    right_label = f"تلاوة القارئ: {clean_reciter}"
    left_label = "رواية حفص عن عاصم"
    safe_left = panel_left + 20
    safe_right = panel_right - 20

    if channel_handle:
        handle_font = _latin_font(20, bold=True)
        h_box = draw.textbbox((0, 0), channel_handle, font=handle_font, anchor="lm")
        handle_w = h_box[2] - h_box[0]
        draw.text(
            (safe_left, footer_y),
            channel_handle,
            font=handle_font,
            fill=theme.accent,
            anchor="lm",
        )
        available_w = safe_right - (safe_left + handle_w + 36)
        chosen_font = _font(24)
        fits_pair = False
        for fsize in (24, 22, 20, 18):
            candidate_font = _font(fsize)
            _, _, pair_w = _measure_rtl_pair(draw, right_label, left_label, candidate_font, 4, 18)
            if pair_w <= available_w:
                chosen_font = candidate_font
                fits_pair = True
                break
        if fits_pair:
            _draw_rtl_pair(
                draw,
                center_x=0,
                center_y=footer_y,
                right_text=right_label,
                left_text=left_label,
                font=chosen_font,
                fill=theme.muted,
                diamond_color=theme.accent_soft,
                diamond_radius=4,
                gap=18,
                right_edge=safe_right,
            )
        else:
            fallback_font = _font(20)
            draw.text(
                (safe_right, footer_y),
                right_label,
                font=fallback_font,
                fill=theme.muted,
                anchor="rm",
                direction="rtl",
                language="ar",
            )
    else:
        footer_font = _font(24)
        _draw_rtl_pair(
            draw,
            center_x=width // 2,
            center_y=footer_y,
            right_text=right_label,
            left_text=left_label,
            font=footer_font,
            fill=theme.muted,
            diamond_color=theme.accent_soft,
            diamond_radius=4,
            gap=18,
        )

    image.save(output_path, format="PNG", optimize=True)
    return output_path
