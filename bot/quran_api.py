"""Quran text retrieval and EveryAyah per-verse audio URL generation."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any
from urllib.parse import quote

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry


@dataclass(frozen=True)
class Ayah:
    global_number: int
    surah_number: int
    ayah_number: int
    text: str
    surah_name: str
    surah_english_name: str
    surah_ayah_count: int


def build_ayah_audio_url(base_url: str, surah_number: int, ayah_number: int) -> str:
    """Match Quran-Tajweed's ReciterInfo.buildAyahUrl() filename convention."""
    if not 1 <= surah_number <= 114:
        raise ValueError("Surah number must be between 1 and 114")
    if ayah_number < 1:
        raise ValueError("Ayah number must be positive")
    base = base_url.rstrip("/") + "/"
    return f"{base}{surah_number:03d}{ayah_number:03d}.mp3"


def build_api_ayah_url(api_base: str, surah_number: int, ayah_number: int, edition: str) -> str:
    """Build the documented Al-Quran Cloud GET /ayah/{surah}:{ayah}/{edition} URL."""
    edition_path = quote(edition, safe=".-_")
    return f"{api_base.rstrip('/')}/ayah/{surah_number}:{ayah_number}/{edition_path}"


def build_api_global_ayah_url(api_base: str, global_number: int, edition: str) -> str:
    """Build the documented Al-Quran Cloud GET /ayah/{global_number}/{edition} URL."""
    edition_path = quote(edition, safe=".-_")
    return f"{api_base.rstrip('/')}/ayah/{global_number}/{edition_path}"


def parse_ayah_payload(payload: dict[str, Any]) -> Ayah:
    if payload.get("code") != 200 or not isinstance(payload.get("data"), dict):
        raise ValueError(f"Quran API returned an unexpected response: {payload.get('status', payload)}")
    data = payload["data"]
    surah = data.get("surah") or {}
    text = str(data.get("text") or "").strip()
    if not text:
        raise ValueError("Quran API returned an empty ayah text")
    return Ayah(
        global_number=int(data.get("number", 0)),
        surah_number=int(surah.get("number", 0)),
        ayah_number=int(data.get("numberInSurah", 0)),
        text=text,
        surah_name=str(surah.get("name") or ""),
        surah_english_name=str(surah.get("englishName") or ""),
        surah_ayah_count=int(surah.get("numberOfAyahs", 0)),
    )


class QuranApiClient:
    def __init__(self, api_base: str, edition: str, timeout: int = 25):
        self.api_base = api_base.rstrip("/")
        self.edition = edition
        self.timeout = timeout
        self.session = requests.Session()
        retry = Retry(
            total=3,
            connect=3,
            read=2,
            status=3,
            backoff_factor=0.8,
            status_forcelist=(429, 500, 502, 503, 504),
            allowed_methods=frozenset({"GET"}),
            respect_retry_after_header=True,
        )
        adapter = HTTPAdapter(max_retries=retry)
        self.session.mount("https://", adapter)
        self.session.mount("http://", adapter)
        self.session.headers.update({
            "User-Agent": "Quran-Ayah-Publisher/1.0 (+https://github.com)",
            "Accept": "application/json",
        })

    def get_ayah(self, surah_number: int, ayah_number: int) -> Ayah:
        url = build_api_ayah_url(self.api_base, surah_number, ayah_number, self.edition)
        response = self.session.get(url, timeout=self.timeout)
        response.raise_for_status()
        ayah = parse_ayah_payload(response.json())
        if ayah.surah_number != surah_number or ayah.ayah_number != ayah_number:
            raise ValueError(
                f"API returned {ayah.surah_number}:{ayah.ayah_number} for requested {surah_number}:{ayah_number}"
            )
        if not ayah.surah_name or ayah.surah_ayah_count < ayah_number:
            raise ValueError("Quran API response is missing valid surah metadata")
        return ayah

    def get_ayah_by_number(self, global_number: int) -> Ayah:
        if not 1 <= global_number <= 6236:
            raise ValueError(f"Global ayah number must be between 1 and 6236, got {global_number}")
        url = build_api_global_ayah_url(self.api_base, global_number, self.edition)
        response = self.session.get(url, timeout=self.timeout)
        response.raise_for_status()
        ayah = parse_ayah_payload(response.json())
        if ayah.global_number != global_number:
            raise ValueError(f"API returned global ayah {ayah.global_number} for requested {global_number}")
        if not ayah.surah_name or ayah.surah_ayah_count < ayah.ayah_number:
            raise ValueError("Quran API response is missing valid surah metadata")
        return ayah

    def get_surah_list(self) -> list[dict[str, Any]]:
        """Fetch metadata for all 114 surahs from Al-Quran Cloud."""
        url = f"{self.api_base}/surah"
        response = self.session.get(url, timeout=self.timeout)
        response.raise_for_status()
        payload = response.json()
        if payload.get("code") != 200 or not isinstance(payload.get("data"), list):
            raise ValueError(f"Quran API returned an unexpected surah list: {payload.get('status', payload)}")
        return payload["data"]

    def get_surah_ayahs(self, surah_number: int) -> tuple[dict[str, Any], list[Ayah]]:
        """Fetch full surah metadata and all its ayahs in the configured edition."""
        if not 1 <= surah_number <= 114:
            raise ValueError("Surah number must be between 1 and 114")
        edition_path = quote(self.edition, safe=".-_")
        url = f"{self.api_base}/surah/{surah_number}/{edition_path}"
        response = self.session.get(url, timeout=self.timeout)
        response.raise_for_status()
        payload = response.json()
        if payload.get("code") != 200 or not isinstance(payload.get("data"), dict):
            raise ValueError(f"Quran API returned an unexpected surah response: {payload.get('status', payload)}")
        data = payload["data"]
        surah_name = str(data.get("name") or "")
        surah_english_name = str(data.get("englishName") or "")
        surah_ayah_count = int(data.get("numberOfAyahs", 0))
        raw_ayahs = data.get("ayahs") or []
        ayahs: list[Ayah] = []
        for item in raw_ayahs:
            text = str(item.get("text") or "").strip()
            if not text:
                continue
            ayahs.append(
                Ayah(
                    global_number=int(item.get("number", 0)),
                    surah_number=surah_number,
                    ayah_number=int(item.get("numberInSurah", 0)),
                    text=text,
                    surah_name=surah_name,
                    surah_english_name=surah_english_name,
                    surah_ayah_count=surah_ayah_count,
                )
            )
        return data, ayahs

    def search_ayahs(self, query: str, limit: int = 10) -> list[Ayah]:
        """Search Quran text via Al-Quran Cloud using quran-simple-clean for best Arabic matching."""
        cleaned = query.strip()
        if not cleaned:
            return []
        encoded = quote(cleaned, safe="")
        url = f"{self.api_base}/search/{encoded}/all/quran-simple-clean"
        response = self.session.get(url, timeout=self.timeout)
        if response.status_code == 404:
            return []
        response.raise_for_status()
        payload = response.json()
        if payload.get("code") != 200 or not isinstance(payload.get("data"), dict):
            return []
        matches = payload["data"].get("matches") or []
        results: list[Ayah] = []
        for item in matches[:limit]:
            surah = item.get("surah") or {}
            text = str(item.get("text") or "").strip()
            if not text:
                continue
            results.append(
                Ayah(
                    global_number=int(item.get("number", 0)),
                    surah_number=int(surah.get("number", 0)),
                    ayah_number=int(item.get("numberInSurah", 0)),
                    text=text,
                    surah_name=str(surah.get("name") or ""),
                    surah_english_name=str(surah.get("englishName") or ""),
                    surah_ayah_count=int(surah.get("numberOfAyahs", 0)),
                )
            )
        return results

    def close(self) -> None:
        self.session.close()


def build_full_surah_audio_url(base_url: str, surah_number: int) -> str:
    """Build a standard mp3quran.net full-surah MP3 URL (e.g. .../001.mp3)."""
    if not 1 <= surah_number <= 114:
        raise ValueError("Surah number must be between 1 and 114")
    base = base_url.rstrip("/") + "/"
    return f"{base}{surah_number:03d}.mp3"

