"""Fetch and publish the next Quran verse to a Telegram channel."""

from __future__ import annotations

import argparse
import json
import logging
import os
import random
import tempfile
import time
from collections import deque
from pathlib import Path
from typing import Any

import requests

from bot.card import THEMES, generate_ayah_card
from bot.config import Settings, load_reciters
from bot.quran_api import Ayah, QuranApiClient, build_ayah_audio_url
from bot.telegram_client import TelegramClient

logging.basicConfig(
    level=os.getenv("LOG_LEVEL", "INFO").upper(),
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("quran_ayah_publisher")
MAX_AUDIO_BYTES = 50 * 1024 * 1024
ROTATION_MODES = {"rotate", "auto", "random"}


def build_rotation_pool(
    reciters: dict[str, dict[str, Any]],
    pool_ids: tuple[str, ...] | list[str] | None = None,
) -> list[str]:
    """Return reciter IDs ordered so entries sharing the same mp3QuranId are spaced apart."""
    if pool_ids:
        unknown = [rid for rid in pool_ids if rid not in reciters]
        if unknown:
            raise ValueError(f"Unknown reciter ID(s) in RECITER_POOL: {', '.join(unknown)}")
        source_ids = list(dict.fromkeys(pool_ids))
    else:
        source_ids = list(reciters.keys())

    # Group by mp3QuranId (falls back to reciter id) and interleave round-robin
    # so different styles of the same reciter (e.g. Al-Husary Murattal/Muallim) aren't adjacent.
    buckets: dict[Any, deque[str]] = {}
    for rid in source_ids:
        key = reciters[rid].get("mp3QuranId", rid)
        buckets.setdefault(key, deque()).append(rid)

    ordered: list[str] = []
    while any(buckets.values()):
        for bucket in list(buckets.values()):
            if bucket:
                ordered.append(bucket.popleft())
    return ordered


def select_reciter_candidates(
    reciters: dict[str, dict[str, Any]],
    configured_reciter_id: str,
    state: dict[str, Any],
    pool_ids: tuple[str, ...] | list[str] | None = None,
    rng: random.Random | None = None,
) -> tuple[list[str], bool]:
    """Return (ordered candidate reciter IDs, is_rotating)."""
    mode = (configured_reciter_id or "rotate").strip().lower()
    if mode not in ROTATION_MODES:
        if configured_reciter_id not in reciters:
            raise ValueError(f"Unknown RECITER_ID '{configured_reciter_id}'. See config/reciters.json")
        return [configured_reciter_id], False

    pool = build_rotation_pool(reciters, pool_ids)
    last_published = state.get("last_published") or {}
    last_id = last_published.get("reciter_id")

    if mode == "random":
        chooser = rng or random.SystemRandom()
        others = [rid for rid in pool if rid != last_id]
        chooser.shuffle(others)
        if last_id in pool:
            others.append(last_id)
        return others, True

    next_id = state.get("next_reciter_id")
    if next_id in pool:
        start_idx = pool.index(next_id)
    elif last_id in pool:
        start_idx = (pool.index(last_id) + 1) % len(pool)
    else:
        start_idx = 0

    candidates = pool[start_idx:] + pool[:start_idx]
    if len(candidates) > 1 and candidates[0] == last_id:
        candidates = candidates[1:] + candidates[:1]
    return candidates, True


def next_reciter_after(pool: list[str], chosen_id: str) -> str:
    if not pool:
        return chosen_id
    if chosen_id in pool:
        return pool[(pool.index(chosen_id) + 1) % len(pool)]
    return pool[0]


def next_theme_index(state: dict[str, Any]) -> int:
    if "next_theme_index" in state:
        return int(state["next_theme_index"]) % len(THEMES)
    return int(state.get("published_count", 0)) % len(THEMES)


TOTAL_QURAN_AYAHS = 6236
# 2377 is coprime to 6236 (4 * 1559), so this modular permutation visits every ayah
# across all 114 surahs exactly once per cycle while dispersing consecutive posts widely.
_PERMUTATION_STEP = 2377


def varied_global_ayah_number(position: int) -> int:
    """Map an unbounded publish counter (0, 1, 2, ...) to a varied ayah (1..6236) with auto-repeat cycles."""
    pos = max(0, int(position))
    cycle = pos // TOTAL_QURAN_AYAHS
    step = pos % TOTAL_QURAN_AYAHS
    offset = (cycle * 199 + 73) % TOTAL_QURAN_AYAHS
    return ((_PERMUTATION_STEP * step + offset) % TOTAL_QURAN_AYAHS) + 1


def read_state(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {"schema_version": 1, "next": {"surah": 1, "ayah": 1}, "published_count": 0, "last_published": None}
    data = json.loads(path.read_text(encoding="utf-8"))
    nxt = data.get("next", {})
    surah, ayah = int(nxt.get("surah", 1)), int(nxt.get("ayah", 1))
    if not (1 <= surah <= 114 and ayah >= 1):
        raise ValueError(f"Invalid cursor in {path}: {surah}:{ayah}")
    return data


def advance_cursor(ayah: Ayah) -> dict[str, int]:
    if ayah.ayah_number < ayah.surah_ayah_count:
        return {"surah": ayah.surah_number, "ayah": ayah.ayah_number + 1}
    if ayah.surah_number < 114:
        return {"surah": ayah.surah_number + 1, "ayah": 1}
    # After An-Nas, start the next complete reading cycle from Al-Fatiha.
    return {"surah": 1, "ayah": 1}


def save_state(path: Path, state: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp_path = path.with_suffix(path.suffix + ".tmp")
    temp_path.write_text(json.dumps(state, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temp_path.replace(path)


def download_audio(url: str, destination: Path, timeout: int = 60) -> Path:
    """Download one per-ayah MP3; reject HTML/error pages and oversized files."""
    destination.parent.mkdir(parents=True, exist_ok=True)
    with requests.get(url, stream=True, timeout=(20, timeout), headers={"User-Agent": "Quran-Ayah-Publisher/1.0"}) as response:
        response.raise_for_status()
        content_type = response.headers.get("Content-Type", "").lower()
        content_length = int(response.headers.get("Content-Length", "0") or 0)
        if content_length > MAX_AUDIO_BYTES:
            raise ValueError(f"Audio file exceeds Telegram's 50 MB limit: {content_length} bytes")
        written = 0
        first_chunk = b""
        with destination.open("wb") as output:
            for chunk in response.iter_content(chunk_size=64 * 1024):
                if not chunk:
                    continue
                if not first_chunk:
                    first_chunk = chunk[:16]
                written += len(chunk)
                if written > MAX_AUDIO_BYTES:
                    raise ValueError("Audio file exceeded the 50 MB safety limit while downloading")
                output.write(chunk)
    if written < 128:
        destination.unlink(missing_ok=True)
        raise ValueError(f"Audio response is unexpectedly small ({written} bytes): {url}")
    if "text/html" in content_type or not (first_chunk.startswith(b"ID3") or first_chunk[:2] in (b"\xff\xfb", b"\xff\xf3", b"\xff\xf2", b"\xff\xfa")):
        destination.unlink(missing_ok=True)
        raise ValueError(f"The URL did not return an MP3 stream: {url}")
    logger.info("Downloaded audio file (%d bytes) from %s", written, url)
    return destination


def _publish_single(
    settings: Settings,
    reciters: dict[str, dict[str, Any]],
    quran: QuranApiClient,
    telegram: TelegramClient | None,
    state: dict[str, Any],
    dry_run: bool = False,
    manual_surah: int | None = None,
    manual_ayah: int | None = None,
    reciter_override: str | None = None,
    preview_name: str = "ayah-card-01.png",
) -> dict[str, Any]:
    configured_reciter = (reciter_override or settings.reciter_id or "rotate").strip()
    candidates, is_rotating = select_reciter_candidates(
        reciters,
        configured_reciter,
        state,
        pool_ids=settings.reciter_pool or None,
    )
    rotation_pool = build_rotation_pool(reciters, settings.reciter_pool or None) if is_rotating else []
    theme_idx = next_theme_index(state)
    theme_name = THEMES[theme_idx].name

    manual_mode = manual_surah is not None or manual_ayah is not None
    order_mode = (getattr(settings, "publish_order", "varied") or "varied").strip().lower()
    use_varied = (not manual_mode) and order_mode != "sequential"
    varied_pos = int(state.get("varied_position", state.get("published_count", 0)))

    if manual_mode:
        if manual_surah is None or manual_ayah is None:
            raise ValueError("Provide both --surah and --ayah, or neither")
        current_label = f"{manual_surah}:{manual_ayah}"
        logger.info(
            "Preparing manual ayah %s — theme: %s, reciter mode: %s (first candidate: %s)",
            current_label,
            theme_name,
            configured_reciter,
            candidates[0],
        )
        ayah = quran.get_ayah(manual_surah, manual_ayah)
    elif use_varied:
        target_global = varied_global_ayah_number(varied_pos)
        cycle_num = (varied_pos // TOTAL_QURAN_AYAHS) + 1
        logger.info(
            "Preparing varied ayah #%d (cycle %d, pos %d) — theme: %s, reciter mode: %s (first candidate: %s)",
            target_global,
            cycle_num,
            varied_pos,
            theme_name,
            configured_reciter,
            candidates[0],
        )
        ayah = quran.get_ayah_by_number(target_global)
    else:
        current = state["next"]
        logger.info(
            "Preparing ayah %d:%d — theme: %s, reciter mode: %s (first candidate: %s)",
            current["surah"],
            current["ayah"],
            theme_name,
            configured_reciter,
            candidates[0],
        )
        ayah = quran.get_ayah(current["surah"], current["ayah"])
    settings.output_dir.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(prefix="quran-ayah-") as temp_dir:
        temp_path = Path(temp_dir)
        chosen_reciter_id = ""
        reciter_name = ""
        audio_url = ""
        audio_path: Path | None = None
        last_error: Exception | None = None

        for candidate_id in candidates:
            candidate = reciters[candidate_id]
            candidate_url = build_ayah_audio_url(candidate["baseUrl"], ayah.surah_number, ayah.ayah_number)
            target_audio = temp_path / f"{ayah.surah_number:03d}{ayah.ayah_number:03d}.mp3"
            try:
                audio_path = download_audio(candidate_url, target_audio, settings.audio_timeout)
                chosen_reciter_id = candidate_id
                reciter_name = candidate["arabicName"]
                audio_url = candidate_url
                break
            except (requests.RequestException, ValueError) as exc:
                last_error = exc
                logger.warning("Failed to fetch audio for reciter '%s' (%s): %s", candidate_id, candidate_url, exc)
                continue

        if audio_path is None or not chosen_reciter_id:
            raise RuntimeError(f"Could not download audio for ayah {ayah.surah_number}:{ayah.ayah_number}") from last_error

        card_path = generate_ayah_card(
            ayah,
            reciter_name,
            temp_path / "ayah-card.png",
            theme_index=theme_idx,
            channel_handle=settings.channel_handle,
        )

        logger.info("Selected reciter: %s (%s) | Theme: %s", chosen_reciter_id, reciter_name, theme_name)
        logger.info("Audio source: %s", audio_url)

        if dry_run:
            preview = settings.output_dir / preview_name
            preview.write_bytes(card_path.read_bytes())
            logger.info("DRY RUN: generated card at %s", preview)
            # Advance only the in-memory copy so dry-run batches preview distinct ayahs, reciters & themes.
            state["next"] = advance_cursor(ayah)
            if use_varied:
                state["varied_position"] = varied_pos + 1
            state["next_theme_index"] = (theme_idx + 1) % len(THEMES)
            state["last_published"] = {"surah": ayah.surah_number, "ayah": ayah.ayah_number, "reciter_id": chosen_reciter_id}
            if is_rotating and configured_reciter.lower() != "random":
                state["next_reciter_id"] = next_reciter_after(rotation_pool, chosen_reciter_id)
            return state

        assert telegram is not None
        message_ids = telegram.publish_ayah(ayah, reciter_name, card_path, audio_path)
        for extra_chat_id in getattr(settings, "extra_chat_ids", ()):
            extra_client = TelegramClient(
                settings.bot_token,
                extra_chat_id,
                settings.telegram_timeout,
                inter_message_delay=settings.delay_between_posts,
            )
            try:
                extra_client.publish_ayah(ayah, reciter_name, card_path, audio_path)
                logger.info("Also published ayah %d:%d to extra chat %s", ayah.surah_number, ayah.ayah_number, extra_chat_id)
            except Exception as exc:
                logger.warning("Failed publishing to extra chat %s (main channel unaffected): %s", extra_chat_id, exc)
            finally:
                extra_client.close()

    # Advance and persist after each ayah so a later error never duplicates already-sent posts.
    if not manual_mode:
        state["next"] = advance_cursor(ayah)
        state["published_count"] = int(state.get("published_count", 0)) + 1
        if use_varied:
            state["varied_position"] = varied_pos + 1
            state["cycle"] = ((varied_pos + 1) // TOTAL_QURAN_AYAHS) + 1
        state["next_theme_index"] = (theme_idx + 1) % len(THEMES)
        if is_rotating and configured_reciter.lower() != "random":
            state["next_reciter_id"] = next_reciter_after(rotation_pool, chosen_reciter_id)
    state["last_published"] = {
        "global_number": ayah.global_number,
        "surah": ayah.surah_number,
        "ayah": ayah.ayah_number,
        "surah_name": ayah.surah_name,
        "reciter_id": chosen_reciter_id,
        "reciter_name": reciter_name,
        "theme": theme_name,
        "order_mode": "varied" if use_varied else ("manual" if manual_mode else "sequential"),
        "audio_url": audio_url,
        "message_ids": message_ids,
        "published_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }
    if not manual_mode:
        save_state(settings.state_path, state)
        logger.info(
            "Published ayah %d:%d (#%d) with %s (%s). Next pos: %s (next reciter: %s)",
            ayah.surah_number,
            ayah.ayah_number,
            ayah.global_number,
            chosen_reciter_id,
            theme_name,
            f"varied:{state.get('varied_position', 0)}" if use_varied else f"{state['next']['surah']}:{state['next']['ayah']}",
            state.get("next_reciter_id", configured_reciter),
        )
    else:
        logger.info("Published manual ayah %d:%d without changing the automatic cursor.", ayah.surah_number, ayah.ayah_number)
    return state


PRIORITY_MINSHAWI = "minshawi_murattal_128"
PRIORITY_ABDULBASIT = "abdulbasit_murattal_192"


def _build_weighted_batch_reciters(
    reciters: dict[str, dict[str, Any]],
    total: int,
    state: dict[str, Any],
    pool_ids: tuple[str, ...] | list[str] | None = None,
) -> list[str]:
    """Build an interleaved per-batch reciter list: 25% Minshawi, 25% Abdul Basit, 50% others."""
    if pool_ids or total < 4:
        return []
    if PRIORITY_MINSHAWI not in reciters or PRIORITY_ABDULBASIT not in reciters:
        return []
    others = [rid for rid in build_rotation_pool(reciters) if rid not in (PRIORITY_MINSHAWI, PRIORITY_ABDULBASIT)]
    if not others:
        return []

    n_minshawi = total // 4
    n_abdulbasit = total // 4
    n_others = total - n_minshawi - n_abdulbasit

    start_id = state.get("next_reciter_id")
    if start_id in others:
        start_idx = others.index(start_id)
    else:
        start_idx = int(state.get("published_count", 0)) % len(others)
    rotated_others = [others[(start_idx + i) % len(others)] for i in range(n_others)]

    # Interleave: Minshawi, Other, Abdul Basit, Other, ...
    result: list[str] = []
    mi = ai = oi = 0
    while len(result) < total:
        if mi < n_minshawi:
            result.append(PRIORITY_MINSHAWI)
            mi += 1
        if oi < len(rotated_others):
            result.append(rotated_others[oi])
            oi += 1
        if ai < n_abdulbasit:
            result.append(PRIORITY_ABDULBASIT)
            ai += 1
        if oi < len(rotated_others):
            result.append(rotated_others[oi])
            oi += 1
    return result[:total]


def publish_batch(
    settings: Settings,
    count: int | None = None,
    dry_run: bool = False,
    manual_surah: int | None = None,
    manual_ayah: int | None = None,
    reciter_override: str | None = None,
) -> int:
    reciters = load_reciters(settings.reciters_path)
    state = read_state(settings.state_path)
    manual_mode = manual_surah is not None or manual_ayah is not None
    total = 1 if manual_mode else max(1, min(30, count if count is not None else settings.batch_size))
    configured_mode = (reciter_override or settings.reciter_id or "rotate").strip().lower()
    batch_schedule: list[str] = []
    if not manual_mode and not reciter_override and configured_mode in ROTATION_MODES:
        batch_schedule = _build_weighted_batch_reciters(reciters, total, state, settings.reciter_pool or None)

    quran = QuranApiClient(settings.quran_api_base, settings.quran_edition, settings.request_timeout)
    telegram = None
    try:
        if not dry_run:
            telegram = TelegramClient(
                settings.bot_token,
                settings.chat_id,
                settings.telegram_timeout,
                inter_message_delay=settings.delay_between_posts,
            )
            telegram.verify_chat()

        for idx in range(total):
            preview_name = f"ayah-card-{idx + 1:02d}.png"
            slot_reciter = batch_schedule[idx] if idx < len(batch_schedule) else reciter_override
            state = _publish_single(
                settings=settings,
                reciters=reciters,
                quran=quran,
                telegram=telegram,
                state=state,
                dry_run=dry_run,
                manual_surah=manual_surah if manual_mode else None,
                manual_ayah=manual_ayah if manual_mode else None,
                reciter_override=slot_reciter,
                preview_name=preview_name,
            )
            if not dry_run and idx < total - 1 and settings.delay_between_ayahs > 0:
                time.sleep(settings.delay_between_ayahs)

        if dry_run:
            logger.info("DRY RUN completed for %d ayah(s); Telegram was not contacted and state.json was unchanged.", total)
        else:
            logger.info("Batch completed: published %d ayah(s).", total)
        return 0
    finally:
        quran.close()
        if telegram:
            telegram.close()


def publish_one(
    settings: Settings,
    dry_run: bool = False,
    manual_surah: int | None = None,
    manual_ayah: int | None = None,
    reciter_override: str | None = None,
) -> int:
    return publish_batch(
        settings,
        count=1,
        dry_run=dry_run,
        manual_surah=manual_surah,
        manual_ayah=manual_ayah,
        reciter_override=reciter_override,
    )


def main() -> int:
    parser = argparse.ArgumentParser(description="Publish a batch of Quran ayahs, compact cards, text, and recitations to Telegram.")
    parser.add_argument("--dry-run", action="store_true", help="Fetch data and generate cards without contacting Telegram or changing state.json")
    parser.add_argument("--surah", type=int, help="Optional manual surah number (requires --ayah)")
    parser.add_argument("--ayah", type=int, help="Optional manual ayah number (requires --surah)")
    parser.add_argument("--reciter", type=str, help="Optional reciter ID override (or 'rotate' / 'random')")
    parser.add_argument("--count", type=int, help="Number of sequential ayahs to publish in this run (default: BATCH_SIZE=5)")
    args = parser.parse_args()
    settings = Settings.from_environment(require_telegram=not args.dry_run)
    return publish_batch(
        settings,
        count=args.count,
        dry_run=args.dry_run,
        manual_surah=args.surah,
        manual_ayah=args.ayah,
        reciter_override=args.reciter,
    )


if __name__ == "__main__":
    raise SystemExit(main())
