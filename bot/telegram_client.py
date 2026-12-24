"""Telegram Bot API client: publish the verse card, full text, and MP3 as one linked set."""

from __future__ import annotations

import html
import json
import logging
import time
from pathlib import Path
from typing import Any

import requests

from bot.quran_api import Ayah

logger = logging.getLogger(__name__)


def _escape(value: str) -> str:
    return html.escape(value, quote=True)


def _to_arabic_indic(number: int) -> str:
    return str(number).translate(str.maketrans("0123456789", "٠١٢٣٤٥٦٧٨٩"))


def format_ayah_caption(ayah: Ayah, reciter_name: str) -> tuple[str, str, bool]:
    """Build (photo_caption, full_text_message, verse_in_caption) with RTL anchoring."""
    rlm = "\u200f"
    ayah_mark = f" \u06dd{_to_arabic_indic(ayah.ayah_number)}"
    verse_block = f"{rlm}﴿ {_escape(ayah.text)}{ayah_mark} ﴾"
    meta = f"{rlm}📖 <b>{_escape(ayah.surah_name)}</b>  •  الآية <b>{ayah.ayah_number}</b>"
    footer = (
        f"{rlm}📢 آيات القرآن الكريم  •  @Ayat_iiq\n"
        f"{rlm}#آيات_القرآن_الكريم"
    )
    full_message = f"{verse_block}\n\n{meta}\n{footer}"
    include_verse_in_caption = len(full_message) <= 980
    photo_caption = full_message if include_verse_in_caption else f"{meta}\n{footer}"
    return photo_caption, full_message, include_verse_in_caption


def _ok(response: requests.Response, action: str) -> dict[str, Any]:
    try:
        payload = response.json()
    except ValueError as exc:
        raise RuntimeError(f"Telegram {action} returned non-JSON HTTP {response.status_code}") from exc
    if not response.ok or not payload.get("ok"):
        description = payload.get("description", response.text[:300])
        raise RuntimeError(f"Telegram {action} failed ({response.status_code}): {description}")
    return payload["result"]


class TelegramClient:
    def __init__(self, bot_token: str, chat_id: str, timeout: int = 90, inter_message_delay: float = 1.2):
        self.bot_token = bot_token
        self.chat_id = chat_id
        self.timeout = timeout
        self.inter_message_delay = max(0.0, inter_message_delay)
        self.base_url = f"https://api.telegram.org/bot{bot_token}"
        self.session = requests.Session()
        self.session.headers.update({"User-Agent": "Quran-Ayah-Publisher/1.0"})

    def _post_json(self, method: str, data: dict[str, Any]) -> dict[str, Any]:
        url = f"{self.base_url}/{method}"
        for attempt in range(4):
            try:
                response = self.session.post(url, json=data, timeout=self.timeout)
                if response.status_code == 429:
                    payload = response.json()
                    retry_after = int(payload.get("parameters", {}).get("retry_after", 5))
                    time.sleep(min(retry_after + 1, 60))
                    continue
                if response.status_code >= 500 and attempt < 3:
                    time.sleep(2 ** attempt)
                    continue
                return _ok(response, method)
            except requests.RequestException:
                if attempt == 3:
                    raise
                time.sleep(2 ** attempt)
        raise RuntimeError(f"Telegram {method} exhausted its retry attempts")

    def verify_chat(self) -> None:
        result = self._post_json("getChat", {"chat_id": self.chat_id})
        logger.info("Telegram destination verified: %s (%s)", result.get("title") or result.get("username"), result.get("type"))

    def _post_file(
        self,
        method: str,
        file_field: str,
        file_path: Path,
        data: dict[str, Any],
        mime_type: str,
    ) -> dict[str, Any]:
        url = f"{self.base_url}/{method}"
        for attempt in range(4):
            try:
                with file_path.open("rb") as handle:
                    files = {file_field: (file_path.name, handle, mime_type)}
                    response = self.session.post(url, data=data, files=files, timeout=self.timeout)
                if response.status_code == 429:
                    payload = response.json()
                    retry_after = int(payload.get("parameters", {}).get("retry_after", 5))
                    time.sleep(min(retry_after + 1, 60))
                    continue
                if response.status_code >= 500 and attempt < 3:
                    time.sleep(2 ** attempt)
                    continue
                return _ok(response, method)
            except requests.RequestException:
                if attempt == 3:
                    raise
                time.sleep(2 ** attempt)
        raise RuntimeError(f"Telegram {method} exhausted its retry attempts")

    def publish_ayah(
        self,
        ayah: Ayah,
        reciter_name: str,
        card_path: Path,
        audio_path: Path,
    ) -> dict[str, int]:
        """Publish compact card first, full text when needed, then audio as a reply."""
        photo_caption, full_message, include_verse_in_caption = format_ayah_caption(ayah, reciter_name)
        photo = self._post_file(
            "sendPhoto",
            "photo",
            card_path,
            {"chat_id": self.chat_id, "caption": photo_caption, "parse_mode": "HTML"},
            "image/png",
        )
        photo_id = int(photo["message_id"])
        text_id = photo_id
        if self.inter_message_delay:
            time.sleep(self.inter_message_delay)

        if not include_verse_in_caption:
            text_message = self._post_json(
                "sendMessage",
                {
                    "chat_id": self.chat_id,
                    "text": full_message,
                    "parse_mode": "HTML",
                    "reply_parameters": {"message_id": photo_id},
                    "disable_web_page_preview": True,
                },
            )
            text_id = int(text_message["message_id"])
            if self.inter_message_delay:
                time.sleep(self.inter_message_delay)

        rlm = "\u200f"
        audio_caption = (
            f"{rlm}🎧 <b>تلاوة:</b> {_escape(ayah.surah_name)} — الآية {ayah.ayah_number}\n"
            f"{rlm}🎙 <i>{_escape(reciter_name)}</i>"
        )
        audio = self._post_file(
            "sendAudio",
            "audio",
            audio_path,
            {
                "chat_id": self.chat_id,
                "title": f"{ayah.surah_name} — الآية {ayah.ayah_number}",
                "performer": reciter_name,
                "caption": audio_caption,
                "parse_mode": "HTML",
                "reply_parameters": json.dumps({"message_id": text_id}),
            },
            "audio/mpeg",
        )
        audio_id = int(audio["message_id"])
        return {"photo_message_id": photo_id, "text_message_id": text_id, "audio_message_id": audio_id}

    def close(self) -> None:
        self.session.close()
