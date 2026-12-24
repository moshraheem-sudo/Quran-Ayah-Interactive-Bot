"""Environment configuration for the Quran Ayah Publisher."""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env")


@dataclass(frozen=True)
class Settings:
    bot_token: str
    chat_id: str
    reciter_id: str
    quran_api_base: str = "https://api.alquran.cloud/v1"
    quran_edition: str = "quran-uthmani"
    request_timeout: int = 25
    audio_timeout: int = 60
    telegram_timeout: int = 90
    delay_between_posts: float = 2.0
    reciters_path: Path = ROOT / "config" / "reciters.json"
    state_path: Path = ROOT / "data" / "state.json"
    output_dir: Path = ROOT / "build"
    reciter_pool: tuple[str, ...] = ()
    batch_size: int = 10
    delay_between_ayahs: float = 2.0
    channel_handle: str = ""
    publish_order: str = "varied"
    extra_chat_ids: tuple[str, ...] = ()

    @classmethod
    def from_environment(cls, require_telegram: bool = True) -> "Settings":
        token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
        chat_id = os.getenv("TELEGRAM_CHAT_ID", "").strip()
        if require_telegram and (not token or not chat_id):
            raise ValueError(
                "Set TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID in GitHub Secrets or .env."
            )
        reciter_id = os.getenv("RECITER_ID", "rotate").strip() or "rotate"
        raw_pool = os.getenv("RECITER_POOL", "").strip()
        reciter_pool = tuple(item.strip() for item in raw_pool.split(",") if item.strip())
        raw_extra = os.getenv("EXTRA_CHAT_IDS", "").strip()
        extra_chat_ids = tuple(
            item.strip()
            for item in raw_extra.split(",")
            if item.strip() and item.strip() != chat_id
        )
        batch_size = max(1, min(30, int(os.getenv("BATCH_SIZE", "10"))))
        channel_handle = os.getenv("CHANNEL_HANDLE", "").strip() or (chat_id if chat_id.startswith("@") else "")
        publish_order = (os.getenv("PUBLISH_ORDER", "varied").strip().lower() or "varied")
        settings = cls(
            bot_token=token,
            chat_id=chat_id,
            reciter_id=reciter_id,
            quran_api_base=os.getenv("QURAN_API_BASE", "https://api.alquran.cloud/v1").rstrip("/"),
            quran_edition=os.getenv("QURAN_EDITION", "quran-uthmani").strip(),
            request_timeout=int(os.getenv("REQUEST_TIMEOUT", "25")),
            audio_timeout=int(os.getenv("AUDIO_TIMEOUT", "60")),
            telegram_timeout=int(os.getenv("TELEGRAM_TIMEOUT", "90")),
            delay_between_posts=float(os.getenv("DELAY_BETWEEN_POSTS", "1.2")),
            reciters_path=Path(os.getenv("RECITERS_PATH", str(ROOT / "config" / "reciters.json"))),
            state_path=Path(os.getenv("STATE_PATH", str(ROOT / "data" / "state.json"))),
            output_dir=Path(os.getenv("OUTPUT_DIR", str(ROOT / "build"))),
            reciter_pool=reciter_pool,
            batch_size=batch_size,
            delay_between_ayahs=float(os.getenv("DELAY_BETWEEN_AYAHS", "2.0")),
            channel_handle=channel_handle,
            publish_order=publish_order,
            extra_chat_ids=extra_chat_ids,
        )
        return settings


def load_reciters(path: Path) -> dict[str, dict[str, str]]:
    """Load the reciter catalog adapted from Quran-Tajweed/shared/data/reciters.json."""
    raw = json.loads(path.read_text(encoding="utf-8"))
    reciters = {item["id"]: item for item in raw}
    if not reciters:
        raise ValueError(f"No reciters were found in {path}")
    return reciters
