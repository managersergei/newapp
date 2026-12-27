from __future__ import annotations

import logging
from pathlib import Path
from typing import Optional

import httpx

from app.config import GENERATED_MEDIA_DIR, settings

logger = logging.getLogger(__name__)

STT_INBOX_DIR = GENERATED_MEDIA_DIR / "stt_inbox"
STT_INBOX_DIR.mkdir(parents=True, exist_ok=True)


async def _resolve_tg_file_path(bot_token: str, file_id: str) -> Optional[str]:
    """Calls Telegram getFile to retrieve the file_path for later download."""
    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await client.post(
                f"https://api.telegram.org/bot{bot_token}/getFile",
                json={"file_id": file_id},
            )
            if resp.status_code != 200:
                return None
            data = resp.json()
            if not data.get("ok"):
                return None
            return data.get("result", {}).get("file_path")
    except Exception as exc:
        logger.warning("STT getFile failed: %s", exc)
        return None


async def _download_tg_file(bot_token: str, file_path: str, dest: Path) -> bool:
    try:
        async with httpx.AsyncClient(timeout=60.0) as client:
            resp = await client.get(f"https://api.telegram.org/file/bot{bot_token}/{file_path}")
            if resp.status_code != 200 or len(resp.content) < 128:
                return False
            dest.write_bytes(resp.content)
            return True
    except Exception as exc:
        logger.warning("STT download failed: %s", exc)
        return False


async def _transcribe_whisper_compatible(audio_path: Path, lang_hint: str = "") -> Optional[str]:
    """Send the OGG/OPUS blob to any OpenAI-Whisper compatible endpoint (Groq, OpenAI, OpenRouter)."""
    if not settings.stt_api_url or not settings.stt_api_key:
        return None
    headers = {"Authorization": f"Bearer {settings.stt_api_key}"}
    data = {
        "model": settings.stt_model,
        "response_format": "json",
    }
    if lang_hint:
        # Normalize common codes (Telegram sends like "ru", "en-US")
        iso = lang_hint.split("-")[0].lower()
        if iso in {"ru", "en", "uk", "be", "kk", "de", "es", "fr", "it", "pt", "pl", "tr"}:
            data["language"] = iso

    try:
        async with httpx.AsyncClient(timeout=60.0) as client:
            with audio_path.open("rb") as fh:
                files = {"file": (audio_path.name, fh, "audio/ogg")}
                resp = await client.post(settings.stt_api_url, headers=headers, data=data, files=files)
                if resp.status_code != 200:
                    logger.warning("STT API %s returned %s", settings.stt_api_url, resp.status_code)
                    return None
                payload = resp.json()
                return (payload.get("text") or "").strip() or None
    except Exception as exc:
        logger.warning("STT transcription failed: %s", exc)
        return None


async def transcribe_telegram_voice(
    file_id: str,
    bot_token: str,
    lang_hint: str = "",
) -> str:
    """
    Incoming voice-from-user pipeline:
    1. Resolve the Telegram file_path (falls back to empty string in dry / blocked network mode).
    2. Download the OGG/OPUS blob.
    3. Transcribe via a Whisper-compatible endpoint if configured.
    4. Return the transcript or a graceful empty string so callers can continue gracefully.
    """
    if not bot_token or "PLACEHOLDER" in bot_token or "REPLACE" in bot_token:
        return ""

    file_path = await _resolve_tg_file_path(bot_token, file_id)
    if not file_path:
        return ""

    dest = STT_INBOX_DIR / f"{file_id}.ogg"
    ok = await _download_tg_file(bot_token, file_path, dest)
    if not ok:
        return ""

    transcript = await _transcribe_whisper_compatible(dest, lang_hint=lang_hint)
    try:
        dest.unlink(missing_ok=True)
    except Exception:
        pass
    return transcript or ""
