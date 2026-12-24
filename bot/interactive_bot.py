"""Interactive user-facing Telegram bot for browsing reciters, riwayat, full surah audio, Quran reading, and search.

This module is strictly opt-in and completely isolated from the scheduled channel publisher (`bot/publisher.py`).
It NEVER sends messages to `TELEGRAM_CHAT_ID` and NEVER modifies `data/state.json`.
Run manually with:
    python -m bot.interactive_bot
"""

from __future__ import annotations

import html
import json
import logging
import os
import re
import time
from pathlib import Path
from typing import Any

import requests
from dotenv import load_dotenv

from bot.quran_api import Ayah, QuranApiClient, build_ayah_audio_url, build_full_surah_audio_url

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env")

logging.basicConfig(
    level=os.getenv("LOG_LEVEL", "INFO").upper(),
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("quran_interactive_bot")

DEFAULT_LIBRARY_PATH = ROOT / "config" / "reciters_library.json"
RLM = "\u200f"
MAX_TELEGRAM_TEXT = 3800
SURAHS_PER_PAGE = 12
QUICK_SURAHS: tuple[tuple[int, str], ...] = (
    (1, "الفاتحة"),
    (2, "البقرة"),
    (18, "الكهف"),
    (36, "يس"),
    (55, "الرحمن"),
    (56, "الواقعة"),
    (67, "الملك"),
    (112, "الإخلاص"),
)

_AYAH_REF_RE = re.compile(r"^\s*(\d{1,3})\s*[:\-/\s]\s*(\d{1,3})\s*$")


def _esc(value: str) -> str:
    return html.escape(value, quote=True)


def load_reciters_library(path: Path = DEFAULT_LIBRARY_PATH) -> list[dict[str, Any]]:
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, list) or not data:
        raise ValueError(f"Reciters library in {path} must be a non-empty list")
    return data


def find_riwaya(library: list[dict[str, Any]], riwaya_id: str) -> tuple[dict[str, Any], dict[str, Any]] | None:
    for reciter in library:
        for riwaya in reciter.get("riwayat", []):
            if riwaya.get("id") == riwaya_id:
                return reciter, riwaya
    return None


def parse_ayah_reference(text: str) -> tuple[int, int] | None:
    """Parse inputs like '2:255' or '18 10' into (surah, ayah)."""
    match = _AYAH_REF_RE.match(text or "")
    if not match:
        return None
    surah, ayah = int(match.group(1)), int(match.group(2))
    if 1 <= surah <= 114 and ayah >= 1:
        return surah, ayah
    return None


def chunk_surah_text(surah_name: str, ayahs: list[Ayah], max_chars: int = MAX_TELEGRAM_TEXT) -> list[str]:
    """Split a full surah into nicely formatted RTL Telegram messages strictly under max_chars."""
    header = f"{RLM}📖 <b>{_esc(surah_name)}</b>\n{'━' * 22}\n"
    pages: list[str] = []
    current = header
    for ayah in ayahs:
        line = f"{RLM}{_esc(ayah.text)} ﴿{ayah.ayah_number}﴾\n"
        if len(current) + len(line) > max_chars and current != header:
            pages.append(current.rstrip())
            current = f"{RLM}📖 <b>{_esc(surah_name)}</b> (تابع)\n{'━' * 22}\n{line}"
        else:
            current += line
    if current.strip():
        pages.append(current.rstrip())
    return pages


class InteractiveQuranBot:
    def __init__(
        self,
        bot_token: str,
        library_path: Path = DEFAULT_LIBRARY_PATH,
        quran_api_base: str = "https://api.alquran.cloud/v1",
        quran_edition: str = "quran-uthmani",
        timeout: int = 30,
    ):
        if not bot_token:
            raise ValueError("Set TELEGRAM_BOT_TOKEN in .env or environment variables.")
        self.bot_token = bot_token
        self.base_url = f"https://api.telegram.org/bot{bot_token}"
        self.timeout = timeout
        self.session = requests.Session()
        self.library = load_reciters_library(library_path)
        self.quran = QuranApiClient(quran_api_base, quran_edition, timeout=25)
        self._surah_list_cache: list[dict[str, Any]] | None = None
        self._surah_pages_cache: dict[int, list[str]] = {}
        # Lightweight per-user state (chat_id -> {"mode": "search"|"ayah_num", ...})
        self._user_state: dict[int, dict[str, Any]] = {}
        # Compact index mapping so callback_data stays well under Telegram's 64-byte limit
        self._riwaya_by_idx: list[tuple[dict[str, Any], dict[str, Any]]] = []
        self._riwaya_idx_map: dict[str, int] = {}
        for reciter in self.library:
            for riwaya in reciter.get("riwayat", []):
                idx = len(self._riwaya_by_idx)
                self._riwaya_by_idx.append((reciter, riwaya))
                self._riwaya_idx_map[riwaya["id"]] = idx

    def _call(self, method: str, data: dict[str, Any]) -> dict[str, Any] | list[Any]:
        url = f"{self.base_url}/{method}"
        response = self.session.post(url, json=data, timeout=self.timeout)
        payload = response.json()
        if not response.ok or not payload.get("ok"):
            raise RuntimeError(f"Telegram {method} failed ({response.status_code}): {payload.get('description')}")
        return payload["result"]

    def _send_message(
        self,
        chat_id: int,
        text: str,
        reply_markup: dict[str, Any] | None = None,
    ) -> None:
        data: dict[str, Any] = {
            "chat_id": chat_id,
            "text": text,
            "parse_mode": "HTML",
            "disable_web_page_preview": True,
        }
        if reply_markup:
            data["reply_markup"] = reply_markup
        self._call("sendMessage", data)

    def _edit_message(
        self,
        chat_id: int,
        message_id: int,
        text: str,
        reply_markup: dict[str, Any] | None = None,
    ) -> None:
        data: dict[str, Any] = {
            "chat_id": chat_id,
            "message_id": message_id,
            "text": text,
            "parse_mode": "HTML",
            "disable_web_page_preview": True,
        }
        if reply_markup:
            data["reply_markup"] = reply_markup
        try:
            self._call("editMessageText", data)
        except RuntimeError:
            self._send_message(chat_id, text, reply_markup)

    def _answer_callback(self, callback_id: str, text: str = "") -> None:
        try:
            self._call("answerCallbackQuery", {"callback_query_id": callback_id, "text": text})
        except RuntimeError:
            pass

    def _get_surahs(self) -> list[dict[str, Any]]:
        if self._surah_list_cache is None:
            self._surah_list_cache = self.quran.get_surah_list()
        return self._surah_list_cache

    def _get_surah_name(self, surah_number: int) -> str:
        for item in self._get_surahs():
            if int(item.get("number", 0)) == surah_number:
                return str(item.get("name") or f"سورة {surah_number}")
        return f"سورة {surah_number}"

    def _get_surah_pages(self, surah_number: int) -> list[str]:
        if surah_number not in self._surah_pages_cache:
            meta, ayahs = self.quran.get_surah_ayahs(surah_number)
            name = str(meta.get("name") or f"سورة {surah_number}")
            self._surah_pages_cache[surah_number] = chunk_surah_text(name, ayahs)
        return self._surah_pages_cache[surah_number]

    # ---------- Keyboards & Screens ----------

    def _main_menu_payload(self) -> tuple[str, dict[str, Any]]:
        text = (
            f"{RLM}🌙 <b>مرحباً بك في مكتبة القرآن الكريم التفاعلية</b>\n\n"
            f"{RLM}اختر ما تريد من القائمة أدناه:\n"
            f"{RLM}• تلاوات كاملة لجميع القراء مع اختيار الرواية (مجود / مرتل / حفص / ورش)\n"
            f"{RLM}• تشغيل أو تحميل السور والآيات صوتياً\n"
            f"{RLM}• قراءة المصحف الشريف كاملاً داخل البوت\n"
            f"{RLM}• البحث السريع عن أي آية قرآنية"
        )
        keyboard = {
            "inline_keyboard": [
                [{"text": "🎙 القراء والروايات (تلاوات صوتية)", "callback_data": "menu:reciters"}],
                [{"text": "📖 قراءة المصحف الشريف", "callback_data": "read:list:0"}],
                [
                    {"text": "🔎 البحث عن آية", "callback_data": "menu:search"},
                    {"text": "⭐ سور مختارة", "callback_data": "menu:quick"},
                ],
            ]
        }
        return text, keyboard

    def _reciters_keyboard(self) -> dict[str, Any]:
        rows: list[list[dict[str, str]]] = []
        row: list[dict[str, str]] = []
        for idx, reciter in enumerate(self.library):
            row.append({"text": f"🎙 {reciter['arabicName']}", "callback_data": f"rec:{idx}"})
            if len(row) == 2:
                rows.append(row)
                row = []
        if row:
            rows.append(row)
        rows.append([{"text": "🏠 القائمة الرئيسية", "callback_data": "menu:home"}])
        return {"inline_keyboard": rows}

    def _riwayat_payload(self, rec_idx: int) -> tuple[str, dict[str, Any]]:
        reciter = self.library[rec_idx]
        text = (
            f"{RLM}🎙 <b>{_esc(reciter['arabicName'])}</b>\n"
            f"{RLM}📍 {_esc(reciter.get('country', ''))}\n\n"
            f"{RLM}اختر الرواية أو نوع التلاوة:"
        )
        rows: list[list[dict[str, str]]] = []
        for riwaya in reciter.get("riwayat", []):
            r_idx = self._riwaya_idx_map[riwaya["id"]]
            rows.append([{"text": f"🎧 {riwaya['label']}", "callback_data": f"rw:{r_idx}:0"}])
        rows.append([{"text": "🔙 اختيار قارئ آخر", "callback_data": "menu:reciters"}])
        return text, {"inline_keyboard": rows}

    def _surah_list_keyboard(self, prefix: str, page: int, back_cb: str) -> dict[str, Any]:
        surahs = self._get_surahs()
        total_pages = max(1, (len(surahs) + SURAHS_PER_PAGE - 1) // SURAHS_PER_PAGE)
        page = max(0, min(page, total_pages - 1))
        chunk = surahs[page * SURAHS_PER_PAGE : (page + 1) * SURAHS_PER_PAGE]
        rows: list[list[dict[str, str]]] = []
        row: list[dict[str, str]] = []
        for item in chunk:
            num = int(item["number"])
            name = str(item.get("name", f"سورة {num}")).replace("سُورَةُ ", "").replace("سورة ", "")
            row.append({"text": f"{num}. {name}", "callback_data": f"{prefix}:{num}"})
            if len(row) == 3:
                rows.append(row)
                row = []
        if row:
            rows.append(row)
        nav: list[dict[str, str]] = []
        if page > 0:
            nav.append({"text": "⬅️ السابق", "callback_data": f"{prefix}_p:{page - 1}"})
        nav.append({"text": f"{page + 1}/{total_pages}", "callback_data": "noop"})
        if page < total_pages - 1:
            nav.append({"text": "التالي ➡️", "callback_data": f"{prefix}_p:{page + 1}"})
        rows.append(nav)
        rows.append([{"text": "🔙 رجوع", "callback_data": back_cb}])
        return {"inline_keyboard": rows}

    def _surah_actions_payload(self, r_idx: int, surah_number: int) -> tuple[str, dict[str, Any]]:
        reciter, riwaya = self._riwaya_by_idx[r_idx]
        surah_name = self._get_surah_name(surah_number)
        full_url = build_full_surah_audio_url(riwaya["fullSurahBaseUrl"], surah_number)
        text = (
            f"{RLM}📖 <b>{_esc(surah_name)}</b> (سورة رقم {surah_number})\n"
            f"{RLM}🎙 <b>القارئ:</b> {_esc(reciter['arabicName'])}\n"
            f"{RLM}🎶 <b>الرواية:</b> {_esc(riwaya['label'])}\n\n"
            f"{RLM}اختر الإجراء المطلوب:"
        )
        keyboard = {
            "inline_keyboard": [
                [{"text": "▶️ تشغيل / إرسال السورة كاملة (صوت)", "callback_data": f"play:{r_idx}:{surah_number}"}],
                [{"text": "⬇️ تحميل السورة MP3 مباشرة", "url": full_url}],
                [
                    {"text": "📖 قراءة السورة كاملة", "callback_data": f"rd:{surah_number}:0"},
                    {"text": "🎵 تشغيل آية محددة", "callback_data": f"ayask:{r_idx}:{surah_number}"},
                ],
                [{"text": "🔙 اختيار سورة أخرى", "callback_data": f"rw:{r_idx}:0"}],
            ]
        }
        return text, keyboard

    def _send_audio_or_link(
        self,
        chat_id: int,
        audio_url: str,
        title: str,
        performer: str,
        caption: str,
    ) -> None:
        try:
            self._call(
                "sendAudio",
                {
                    "chat_id": chat_id,
                    "audio": audio_url,
                    "title": title,
                    "performer": performer,
                    "caption": caption,
                    "parse_mode": "HTML",
                    "reply_markup": {"inline_keyboard": [[{"text": "⬇️ رابط التحميل المباشر MP3", "url": audio_url}]]},
                },
            )
        except RuntimeError as exc:
            logger.warning("Direct sendAudio failed for %s: %s", audio_url, exc)
            self._send_message(
                chat_id,
                f"{caption}\n\n{RLM}⚠️ تعذر إرسال الملف صوتياً مباشرة عبر تيليغرام (قد يكون حجمه أكبر من الحد المسموح)، يمكنك الاستماع والتحميل مباشرة من الرابط:",
                reply_markup={"inline_keyboard": [[{"text": "🎧 استماع / تحميل MP3", "url": audio_url}]]},
            )

    # ---------- Handlers ----------

    def handle_message(self, message: dict[str, Any]) -> None:
        chat_id = int(message["chat"]["id"])
        text = str(message.get("text") or "").strip()
        if not text:
            return

        if text.startswith("/start") or text.startswith("/menu"):
            self._user_state.pop(chat_id, None)
            msg, kb = self._main_menu_payload()
            self._send_message(chat_id, msg, kb)
            return

        if text.startswith("/search"):
            query = text.partition(" ")[2].strip()
            if query:
                self._perform_search(chat_id, query)
                return
            self._user_state[chat_id] = {"mode": "search"}
            self._send_message(chat_id, f"{RLM}🔎 أرسل كلمة أو عبارة من الآية للبحث، أو رقم السورة والآية مثل: <code>2:255</code>")
            return

        state = self._user_state.get(chat_id)
        if state and state.get("mode") == "ayah_num":
            if text.isdigit():
                ayah_num = int(text)
                r_idx = int(state["r_idx"])
                surah_num = int(state["surah"])
                self._user_state.pop(chat_id, None)
                self._send_single_ayah(chat_id, r_idx, surah_num, ayah_num)
                return
            self._send_message(chat_id, f"{RLM}يرجى إرسال رقم الآية فقط (مثال: <code>255</code>).")
            return

        # Default: treat free text or surah:ayah reference as a Quran search
        self._user_state.pop(chat_id, None)
        self._perform_search(chat_id, text)

    def _send_single_ayah(self, chat_id: int, r_idx: int, surah_num: int, ayah_num: int) -> None:
        reciter, riwaya = self._riwaya_by_idx[r_idx]
        try:
            ayah = self.quran.get_ayah(surah_num, ayah_num)
        except Exception:
            self._send_message(chat_id, f"{RLM}⚠️ لم يتم العثور على الآية {surah_num}:{ayah_num}.")
            return
        audio_url = build_ayah_audio_url(riwaya["ayahBaseUrl"], ayah.surah_number, ayah.ayah_number)
        caption = (
            f"{RLM}﴿ {_esc(ayah.text)} ﴾\n\n"
            f"{RLM}📖 <b>{_esc(ayah.surah_name)}</b> — الآية {ayah.ayah_number}\n"
            f"{RLM}🎙 <i>{_esc(reciter['arabicName'])} ({_esc(riwaya['label'])})</i>"
        )
        self._send_audio_or_link(
            chat_id,
            audio_url,
            title=f"{ayah.surah_name} — الآية {ayah.ayah_number}",
            performer=reciter["arabicName"],
            caption=caption[:1000],
        )

    def _perform_search(self, chat_id: int, query: str) -> None:
        ref = parse_ayah_reference(query)
        if ref is not None:
            surah_num, ayah_num = ref
            try:
                ayah = self.quran.get_ayah(surah_num, ayah_num)
            except Exception:
                self._send_message(chat_id, f"{RLM}⚠️ لم يتم العثور على الآية <code>{surah_num}:{ayah_num}</code>.")
                return
            self._show_ayah_search_result(chat_id, [ayah], query)
            return

        matches = self.quran.search_ayahs(query, limit=6)
        if not matches:
            self._send_message(
                chat_id,
                f"{RLM}لم يتم العثور على نتائج مطابقة لـ: <b>{_esc(query)}</b>\n{RLM}جرّب كلمة أبسط بدون تشكيل أو اكتب رقم السورة والآية مثل <code>2:255</code>.",
                reply_markup={"inline_keyboard": [[{"text": "🏠 القائمة الرئيسية", "callback_data": "menu:home"}]]},
            )
            return
        self._show_ayah_search_result(chat_id, matches, query)

    def _show_ayah_search_result(self, chat_id: int, matches: list[Ayah], query: str) -> None:
        lines = [f"{RLM}🔎 <b>نتائج البحث عن:</b> {_esc(query)}\n"]
        rows: list[list[dict[str, str]]] = []
        for idx, ayah in enumerate(matches, start=1):
            snippet = ayah.text if len(ayah.text) <= 180 else ayah.text[:177] + "..."
            lines.append(f"{RLM}{idx}. <b>{_esc(ayah.surah_name)}</b> ({ayah.surah_number}:{ayah.ayah_number})\n{RLM}﴿ {_esc(snippet)} ﴾\n")
            rows.append([
                {"text": f"📖 قراءة {ayah.surah_number}:{ayah.ayah_number}", "callback_data": f"rd:{ayah.surah_number}:0"},
                {"text": f"🎧 استماع {ayah.surah_number}:{ayah.ayah_number}", "callback_data": f"sa:0:{ayah.surah_number}:{ayah.ayah_number}"},
            ])
        rows.append([{"text": "🏠 القائمة الرئيسية", "callback_data": "menu:home"}])
        self._send_message(chat_id, "\n".join(lines)[:MAX_TELEGRAM_TEXT], {"inline_keyboard": rows})

    def handle_callback(self, callback: dict[str, Any]) -> None:
        cb_id = str(callback["id"])
        data = str(callback.get("data") or "")
        message = callback.get("message") or {}
        chat_id = int(message["chat"]["id"])
        message_id = int(message["message_id"])

        if data == "noop":
            self._answer_callback(cb_id)
            return

        if data == "menu:home":
            self._answer_callback(cb_id)
            self._user_state.pop(chat_id, None)
            msg, kb = self._main_menu_payload()
            self._edit_message(chat_id, message_id, msg, kb)
            return

        if data == "menu:reciters":
            self._answer_callback(cb_id)
            self._edit_message(chat_id, message_id, f"{RLM}🎙 <b>اختر القارئ للاستماع أو التحميل:</b>", self._reciters_keyboard())
            return

        if data == "menu:search":
            self._answer_callback(cb_id)
            self._user_state[chat_id] = {"mode": "search"}
            self._edit_message(
                chat_id,
                message_id,
                f"{RLM}🔎 <b>البحث في القرآن الكريم</b>\n\n{RLM}أرسل الآن أي كلمة أو جزء من آية (بدون تشكيل)، أو رقم السورة والآية مثل: <code>2:255</code>",
                {"inline_keyboard": [[{"text": "🏠 القائمة الرئيسية", "callback_data": "menu:home"}]]},
            )
            return

        if data == "menu:quick":
            self._answer_callback(cb_id)
            rows = []
            row = []
            for num, label in QUICK_SURAHS:
                row.append({"text": f"📖 {label}", "callback_data": f"rd:{num}:0"})
                if len(row) == 2:
                    rows.append(row)
                    row = []
            if row:
                rows.append(row)
            rows.append([{"text": "🏠 القائمة الرئيسية", "callback_data": "menu:home"}])
            self._edit_message(chat_id, message_id, f"{RLM}⭐ <b>سور مختارة للقراءة والاستماع:</b>", {"inline_keyboard": rows})
            return

        if data.startswith("rec:"):
            self._answer_callback(cb_id)
            rec_idx = int(data.split(":")[1])
            msg, kb = self._riwayat_payload(rec_idx)
            self._edit_message(chat_id, message_id, msg, kb)
            return

        if data.startswith("rw:"):
            self._answer_callback(cb_id)
            _, r_idx_s, page_s = data.split(":")
            r_idx, page = int(r_idx_s), int(page_s)
            reciter, riwaya = self._riwaya_by_idx[r_idx]
            kb = self._surah_list_keyboard(f"rs:{r_idx}", page, "menu:reciters")
            # Fix page callback prefix to route back into rw:
            for row in kb["inline_keyboard"]:
                for btn in row:
                    cb = btn.get("callback_data", "")
                    if cb.startswith(f"rs:{r_idx}_p:"):
                        btn["callback_data"] = f"rw:{r_idx}:{cb.rsplit(':', 1)[1]}"
            self._edit_message(
                chat_id,
                message_id,
                f"{RLM}🎙 <b>{_esc(reciter['arabicName'])}</b>\n{RLM}🎶 {_esc(riwaya['label'])}\n\n{RLM}اختر السورة:",
                kb,
            )
            return

        if data.startswith("rs:"):
            self._answer_callback(cb_id)
            _, r_idx_s, surah_s = data.split(":")
            msg, kb = self._surah_actions_payload(int(r_idx_s), int(surah_s))
            self._edit_message(chat_id, message_id, msg, kb)
            return

        if data.startswith("play:"):
            self._answer_callback(cb_id, "جاري تجهيز التلاوة...")
            _, r_idx_s, surah_s = data.split(":")
            r_idx, surah_num = int(r_idx_s), int(surah_s)
            reciter, riwaya = self._riwaya_by_idx[r_idx]
            surah_name = self._get_surah_name(surah_num)
            audio_url = build_full_surah_audio_url(riwaya["fullSurahBaseUrl"], surah_num)
            caption = (
                f"{RLM}🎧 <b>{_esc(surah_name)}</b> (كاملة)\n"
                f"{RLM}🎙 <b>القارئ:</b> {_esc(reciter['arabicName'])}\n"
                f"{RLM}🎶 <i>{_esc(riwaya['label'])}</i>"
            )
            self._send_audio_or_link(chat_id, audio_url, surah_name, reciter["arabicName"], caption)
            return

        if data.startswith("ayask:"):
            self._answer_callback(cb_id)
            _, r_idx_s, surah_s = data.split(":")
            self._user_state[chat_id] = {"mode": "ayah_num", "r_idx": int(r_idx_s), "surah": int(surah_s)}
            self._send_message(
                chat_id,
                f"{RLM}🎵 أرسل رقم الآية التي تريد تشغيلها من <b>{_esc(self._get_surah_name(int(surah_s)))}</b> (مثال: <code>1</code> أو <code>255</code>):",
            )
            return

        if data.startswith("sa:"):
            self._answer_callback(cb_id, "جاري إرسال الآية...")
            _, r_idx_s, surah_s, ayah_s = data.split(":")
            self._send_single_ayah(chat_id, int(r_idx_s), int(surah_s), int(ayah_s))
            return

        if data.startswith("read:list:"):
            self._answer_callback(cb_id)
            page = int(data.split(":")[2])
            kb = self._surah_list_keyboard("rds", page, "menu:home")
            for row in kb["inline_keyboard"]:
                for btn in row:
                    cb = btn.get("callback_data", "")
                    if cb.startswith("rds_p:"):
                        btn["callback_data"] = f"read:list:{cb.rsplit(':', 1)[1]}"
                    elif cb.startswith("rds:"):
                        btn["callback_data"] = f"rd:{cb.split(':')[1]}:0"
            self._edit_message(chat_id, message_id, f"{RLM}📖 <b>اختر السورة لقراءتها كاملة:</b>", kb)
            return

        if data.startswith("rd:"):
            self._answer_callback(cb_id)
            _, surah_s, page_s = data.split(":")
            surah_num, page = int(surah_s), int(page_s)
            pages = self._get_surah_pages(surah_num)
            page = max(0, min(page, len(pages) - 1))
            nav: list[dict[str, str]] = []
            if page > 0:
                nav.append({"text": "⬅️ الصفحة السابقة", "callback_data": f"rd:{surah_num}:{page - 1}"})
            if page < len(pages) - 1:
                nav.append({"text": "الصفحة التالية ➡️", "callback_data": f"rd:{surah_num}:{page + 1}"})
            rows: list[list[dict[str, str]]] = []
            if nav:
                rows.append(nav)
            rows.append([{"text": "🎧 استماع لهذه السورة", "callback_data": f"rs:0:{surah_num}"}])
            rows.append([
                {"text": "📖 قائمة السور", "callback_data": "read:list:0"},
                {"text": "🏠 الرئيسية", "callback_data": "menu:home"},
            ])
            page_info = f"\n\n{RLM}📄 صفحة {page + 1} من {len(pages)}" if len(pages) > 1 else ""
            self._edit_message(chat_id, message_id, pages[page] + page_info, {"inline_keyboard": rows})
            return

        self._answer_callback(cb_id)

    def register_commands(self) -> None:
        """Register the persistent bottom Menu commands in Telegram for this bot."""
        try:
            self._call(
                "setMyCommands",
                {
                    "commands": [
                        {"command": "start", "description": "القائمة الرئيسية: القراء والمصحف والبحث"},
                        {"command": "menu", "description": "عرض قائمة السور والقراء"},
                        {"command": "search", "description": "البحث عن آية قرآنية"},
                    ]
                },
            )
            logger.info("Registered Telegram bot menu commands.")
        except Exception as exc:
            logger.warning("Could not register bot commands: %s", exc)

    def process_pending_updates(self, max_seconds: int = 20) -> int:
        """Process currently queued Telegram updates once (for scheduled/cron runs)."""
        self.register_commands()
        deadline = time.monotonic() + max_seconds
        handled = 0
        offset = 0
        while time.monotonic() < deadline:
            updates = self._call("getUpdates", {"offset": offset, "timeout": 1, "limit": 50})
            if not isinstance(updates, list) or not updates:
                break
            for update in updates:
                offset = max(offset, int(update["update_id"]) + 1)
                try:
                    if "message" in update:
                        self.handle_message(update["message"])
                        handled += 1
                    elif "callback_query" in update:
                        self.handle_callback(update["callback_query"])
                        handled += 1
                except Exception as exc:
                    logger.exception("Error handling update %s: %s", update.get("update_id"), exc)
        if offset:
            # Acknowledge processed updates so they are not re-handled next run
            try:
                self._call("getUpdates", {"offset": offset, "timeout": 0, "limit": 1})
            except Exception:
                pass
        logger.info("Processed %d pending Telegram update(s).", handled)
        return handled

    def run_polling(self) -> None:
        self.register_commands()
        logger.info("Interactive Quran Bot started (long-polling, private user chats only).")
        offset = 0
        while True:
            try:
                updates = self._call("getUpdates", {"offset": offset, "timeout": 25})
                if isinstance(updates, list):
                    for update in updates:
                        offset = max(offset, int(update["update_id"]) + 1)
                        try:
                            if "message" in update:
                                self.handle_message(update["message"])
                            elif "callback_query" in update:
                                self.handle_callback(update["callback_query"])
                        except Exception as exc:
                            logger.exception("Error handling update %s: %s", update.get("update_id"), exc)
            except Exception as exc:
                logger.warning("Polling error: %s", exc)
                time.sleep(3)

    def close(self) -> None:
        self.quran.close()
        self.session.close()


def main() -> int:
    import argparse

    parser = argparse.ArgumentParser(description="Interactive Quran Telegram Bot")
    parser.add_argument("--once", action="store_true", help="Register menu commands, process pending updates once, and exit.")
    args = parser.parse_args()

    token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    bot = InteractiveQuranBot(
        bot_token=token,
        quran_api_base=os.getenv("QURAN_API_BASE", "https://api.alquran.cloud/v1").rstrip("/"),
        quran_edition=os.getenv("QURAN_EDITION", "quran-uthmani").strip(),
    )
    try:
        if args.once:
            bot.process_pending_updates()
        else:
            bot.run_polling()
    except KeyboardInterrupt:
        logger.info("Interactive Quran Bot stopped.")
    finally:
        bot.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
