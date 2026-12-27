from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any, Dict, List, Optional

import httpx

from app.config import settings

logger = logging.getLogger(__name__)


class NativeTelegramClient:
    """
    Zero-dependency async Telegram Bot API 7.11+ client over httpx.
    Supports sendPaidMedia (Stars/XTR), createInvoiceLink, sendInvoice, answerPreCheckoutQuery,
    sendVoice (.ogg Opus), sendPhoto, setMyCommands, setChatMenuButton, and getUpdates polling.
    """

    def __init__(self, token: Optional[str] = None) -> None:
        self.token = token or settings.bot_token
        self.base_url = f"https://api.telegram.org/bot{self.token}"
        self._client = httpx.AsyncClient(timeout=35.0)
        self.outbox_log: List[Dict[str, Any]] = []

    @property
    def is_dry_mode(self) -> bool:
        return not settings.has_real_bot_token

    async def close(self) -> None:
        await self._client.aclose()

    async def call(self, method: str, payload: Dict[str, Any]) -> Any:
        if self.is_dry_mode:
            entry = {"method": method, "payload": payload}
            self.outbox_log.append(entry)
            return {"ok": True, "dry_run": True, **entry}

        resp = await self._client.post(f"{self.base_url}/{method}", json=payload)
        resp.raise_for_status()
        data = resp.json()
        if not data.get("ok"):
            raise RuntimeError(f"Telegram API {method} failed: {data}")
        return data["result"]

    async def send_message(
        self,
        chat_id: int,
        text: str,
        reply_markup: Optional[Dict[str, Any]] = None,
    ) -> Any:
        body: Dict[str, Any] = {"chat_id": chat_id, "text": text}
        if reply_markup:
            body["reply_markup"] = reply_markup
        return await self.call("sendMessage", body)

    async def send_chat_action(self, chat_id: int, action: str) -> None:
        await self.call("sendChatAction", {"chat_id": chat_id, "action": action})

    async def answer_callback_query(self, callback_query_id: str, text: str = "", show_alert: bool = False) -> Any:
        return await self.call(
            "answerCallbackQuery",
            {"callback_query_id": callback_query_id, "text": text, "show_alert": show_alert},
        )

    async def answer_pre_checkout_query(
        self, pre_checkout_query_id: str, ok: bool = True, error_message: str = ""
    ) -> Any:
        body: Dict[str, Any] = {"pre_checkout_query_id": pre_checkout_query_id, "ok": ok}
        if not ok and error_message:
            body["error_message"] = error_message
        return await self.call("answerPreCheckoutQuery", body)

    async def send_photo_file(
        self,
        chat_id: int,
        photo_path: str | Path,
        caption: str = "",
        reply_markup: Optional[Dict[str, Any]] = None,
    ) -> Any:
        p = Path(photo_path)
        if self.is_dry_mode:
            entry = {"method": "sendPhoto", "chat_id": chat_id, "photo": str(p), "caption": caption}
            self.outbox_log.append(entry)
            return entry

        data: Dict[str, Any] = {"chat_id": str(chat_id), "caption": caption}
        if reply_markup:
            data["reply_markup"] = json.dumps(reply_markup)
        with p.open("rb") as fh:
            resp = await self._client.post(
                f"{self.base_url}/sendPhoto",
                data=data,
                files={"photo": (p.name, fh, "image/jpeg")},
            )
        resp.raise_for_status()
        return resp.json()["result"]

    async def send_voice_file(self, chat_id: int, ogg_path: str | Path, caption: str = "") -> Any:
        p = Path(ogg_path)
        if self.is_dry_mode:
            entry = {"method": "sendVoice", "chat_id": chat_id, "voice": str(p), "caption": caption}
            self.outbox_log.append(entry)
            return entry

        data: Dict[str, Any] = {"chat_id": str(chat_id)}
        if caption:
            data["caption"] = caption
        with p.open("rb") as fh:
            resp = await self._client.post(
                f"{self.base_url}/sendVoice",
                data=data,
                files={"voice": (p.name, fh, "audio/ogg")},
            )
        resp.raise_for_status()
        return resp.json()["result"]

    async def send_video_note_file(
        self,
        chat_id: int,
        mp4_path: str | Path,
        length: int = 360,
        duration: int = 4,
    ) -> Any:
        """sendVideoNote: Telegram-native round 360x360 MP4 H.264 bubble."""
        p = Path(mp4_path)
        if self.is_dry_mode:
            entry = {"method": "sendVideoNote", "chat_id": chat_id, "video_note": str(p)}
            self.outbox_log.append(entry)
            return entry

        data: Dict[str, Any] = {"chat_id": str(chat_id), "length": str(length), "duration": str(duration)}
        with p.open("rb") as fh:
            resp = await self._client.post(
                f"{self.base_url}/sendVideoNote",
                data=data,
                files={"video_note": (p.name, fh, "video/mp4")},
            )
        resp.raise_for_status()
        return resp.json()["result"]

    async def send_paid_media_photo(
        self,
        chat_id: int,
        star_count: int,
        photo_path: str | Path,
        payload: str,
        caption: str = "",
    ) -> Any:
        p = Path(photo_path)
        if self.is_dry_mode:
            entry = {
                "method": "sendPaidMedia",
                "chat_id": chat_id,
                "star_count": star_count,
                "photo": str(p),
                "payload": payload,
                "caption": caption,
            }
            self.outbox_log.append(entry)
            return entry

        media_manifest = [{"type": "photo", "media": "attach://paid_photo_0"}]
        form_data = {
            "chat_id": str(chat_id),
            "star_count": str(star_count),
            "payload": payload,
            "caption": caption,
            "media": json.dumps(media_manifest),
        }
        with p.open("rb") as fh:
            resp = await self._client.post(
                f"{self.base_url}/sendPaidMedia",
                data=form_data,
                files={"paid_photo_0": (p.name, fh, "image/jpeg")},
            )
        resp.raise_for_status()
        return resp.json()["result"]

    async def create_stars_invoice_link(
        self,
        title: str,
        description: str,
        payload: str,
        star_amount: int,
    ) -> str:
        if self.is_dry_mode:
            return f"https://t.me/${payload}"
        res = await self.call(
            "createInvoiceLink",
            {
                "title": title,
                "description": description,
                "payload": payload,
                "provider_token": "",
                "currency": "XTR",
                "prices": [{"label": title, "amount": star_amount}],
            },
        )
        return str(res)

    async def get_updates(self, offset: int = 0, timeout: int = 25) -> List[Dict[str, Any]]:
        if self.is_dry_mode:
            return []
        res = await self.call(
            "getUpdates",
            {
                "offset": offset,
                "timeout": timeout,
                "allowed_updates": [
                    "message",
                    "callback_query",
                    "pre_checkout_query",
                    "purchased_paid_media",
                ],
            },
        )
        return list(res or [])
