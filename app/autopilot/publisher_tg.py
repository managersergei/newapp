"""Publisher: brand Telegram channel. Dry-run without a bot token.

Posts the weekly city digest (`content_kit.build_channel_digest`) to the
Connectica brand channel. With an empty `BRAND_TG_BOT_TOKEN` / `BRAND_TG_CHANNEL`
the publisher records a `publication` row with status `dry_run` instead of
calling the Telegram API — so the autopilot keeps running on a fresh server
without any keys configured.
"""
from __future__ import annotations

import logging
from typing import Any, Optional

import httpx

from app.collectors.afisha_harvester import harvest_cities
from app.common import normalize_city
from app.config import settings
from app.db import (
    DEMO_EVENT_SOURCE,
    list_public_events,
    record_autopilot_publication,
)
from app.funnels.content_kit import build_channel_digest


logger = logging.getLogger("connectica.publisher_tg")

TELEGRAM_API = "https://api.telegram.org"
HTTP_TIMEOUT_SECONDS = 10.0


def _publisher_ready() -> tuple[bool, str]:
    token = (settings.BRAND_TG_BOT_TOKEN or "").strip()
    channel = (settings.BRAND_TG_CHANNEL or "").strip()
    if not token:
        return False, "BRAND_TG_BOT_TOKEN не задан — dry-run"
    if not channel:
        return False, "BRAND_TG_CHANNEL не задан — dry-run"
    return True, ""


async def _send_message(text: str, channel: str, token: str) -> dict[str, Any]:
    """Call Telegram sendMessage; returns the raw response payload."""
    url = f"{TELEGRAM_API}/bot{token}/sendMessage"
    async with httpx.AsyncClient(timeout=HTTP_TIMEOUT_SECONDS) as client:
        response = await client.post(
            url,
            json={
                "chat_id": channel,
                "text": text,
                "disable_web_page_preview": False,
                "parse_mode": "HTML",
            },
        )
        response.raise_for_status()
        return response.json()


def _digest_as_html(text: str) -> str:
    """Escape user-visible text for Telegram HTML parse mode, keep URLs plain."""
    # Telegram HTML mode: &lt; &gt; &amp; must be escaped; links as plain text are fine.
    return (
        text.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
    )


async def publish_city_digest(city: str) -> dict[str, Any]:
    """Build and send (or dry-run) the digest for one city."""
    city = normalize_city(city)
    events = [ev for ev in await list_public_events(city=city, limit=20)
              if ev.get("source") != DEMO_EVENT_SOURCE]
    digest = build_channel_digest(city, events)
    if not events:
        return {
            "city": city,
            "status": "skipped",
            "reason": "в городе пока нет реальных комнат, публиковать нечего",
            "events_count": 0,
        }
    ready, reason = _publisher_ready()
    text = _digest_as_html(digest["text"])
    if not ready:
        await record_autopilot_publication(
            channel="telegram_brand",
            kind="weekly_digest",
            target=(settings.BRAND_TG_CHANNEL or "unset"),
            status="dry_run",
            reference=f"city={city}",
            detail=reason,
        )
        return {"city": city, "status": "dry_run", "reason": reason, "events_count": len(events),
                "text": digest["text"]}
    try:
        answer = await _send_message(text, settings.BRAND_TG_CHANNEL.strip(),
                                      settings.BRAND_TG_BOT_TOKEN.strip())
        message_id = str((answer.get("result") or {}).get("message_id") or "")
        await record_autopilot_publication(
            channel="telegram_brand",
            kind="weekly_digest",
            target=settings.BRAND_TG_CHANNEL.strip(),
            status="sent",
            reference=message_id,
            detail=f"city={city}",
        )
        return {"city": city, "status": "sent", "message_id": message_id,
                "events_count": len(events)}
    except httpx.HTTPError as exc:
        detail = f"{type(exc).__name__}: {exc}"
        logger.warning("Telegram publish failed for %s: %s", city, detail)
        await record_autopilot_publication(
            channel="telegram_brand",
            kind="weekly_digest",
            target=settings.BRAND_TG_CHANNEL.strip(),
            status="failed",
            reference="",
            detail=detail,
        )
        return {"city": city, "status": "failed", "detail": detail, "events_count": len(events)}


async def publish_weekly_digest() -> dict[str, Any]:
    """Publish the weekly digest for every city the autopilot runs for."""
    cities = harvest_cities()
    results = [await publish_city_digest(city) for city in cities]
    sent = sum(1 for r in results if r["status"] == "sent")
    dry = sum(1 for r in results if r["status"] == "dry_run")
    skipped = sum(1 for r in results if r["status"] == "skipped")
    failed = sum(1 for r in results if r["status"] == "failed")
    return {
        "results": results,
        "summary": f"отправлено {sent}, dry-run {dry}, пропущено {skipped}, ошибок {failed}",
    }
