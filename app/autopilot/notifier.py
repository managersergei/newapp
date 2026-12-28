"""Daily owner notifier: morning Telegram message with yesterday's numbers.

Sends through the brand bot (`BRAND_TG_BOT_TOKEN`) to the owner's chat
(`OWNER_TG_CHAT_ID`). When either is empty, records a `dry_run` publication
with the message that would have been sent.
"""
from __future__ import annotations

import logging
from typing import Any

import httpx

from app.config import settings
from app.db import (
    farm_queue_stats,
    get_dashboard_stats,
    get_growth_stats,
    list_autopilot_runs,
    list_intent_leads,
    record_autopilot_publication,
)


logger = logging.getLogger("connectica.notifier")
TELEGRAM_API = "https://api.telegram.org"
HTTP_TIMEOUT_SECONDS = 10.0


def _lines(items: list[dict[str, Any]], prefix: str) -> list[str]:
    out = []
    for item in items[:5]:
        when = item.get("finished_at") or item.get("started_at") or 0
        out.append(f"{prefix} {item.get('subsystem')}: {item.get('summary') or 'ok'} (ts={when})")
    return out


async def _compose_owner_digest() -> str:
    dash = await get_dashboard_stats()
    growth = await get_growth_stats()
    queue = await farm_queue_stats()
    runs = await list_autopilot_runs(limit=20)
    hot_leads = [lead for lead in await list_intent_leads(min_score=75, limit=10)]
    lines = [
        "Connectica autopilot — утренний дайджест",
        "",
        f"Комнаты: {dash['events_rooms']} всего, активных публичных {growth['rooms_public']}",
        f"Горячие лиды (score >= 75): {dash['intent_leads_hot']} всего, "
        f"новых за сутки видно в таблице, последние {len(hot_leads)} в пульте",
        f"B2B организаторы: {dash['b2b_organizers']} (из них со статусом «договорились/постер размещён»: {growth['b2b_live']})",
        f"Паки для аккаунтов: {dash['account_packs']}",
        f"Воронка: просмотры {growth['views']} → переходы {growth['joins']} "
        + (f"(CR {growth['cr']})" if growth.get('cr') is not None else "") +
        f", регистраций в боте: {growth['registered']}",
        "",
        f"Ферма задач: всего {queue.get('total', 0)}, очередь {queue.get('queued', 0)}, "
        f"в работе {queue.get('in_progress', 0)}, готово {queue.get('done', 0)}, ошибок {queue.get('failed', 0)}",
    ]
    if runs:
        lines.append("")
        lines.append("Последние запуски автопилота:")
        for run in runs[:7]:
            lines.append(f"- {run['subsystem']}: {run['status']} — {run['summary']}")
    return "\n".join(lines)


async def send_daily_owner_digest() -> dict[str, Any]:
    """Send the morning digest to the owner's Telegram, or dry-run it."""
    text = await _compose_owner_digest()
    token = (settings.BRAND_TG_BOT_TOKEN or "").strip()
    chat_id = (settings.OWNER_TG_CHAT_ID or "").strip()
    if not token or not chat_id:
        reason = "OWNER_TG_CHAT_ID или BRAND_TG_BOT_TOKEN не задан — dry-run"
        await record_autopilot_publication(
            channel="telegram_owner",
            kind="daily_digest",
            target=chat_id or "unset",
            status="dry_run",
            detail=reason,
        )
        return {"status": "dry_run", "summary": reason, "text": text}
    try:
        async with httpx.AsyncClient(timeout=HTTP_TIMEOUT_SECONDS) as client:
            response = await client.post(
                f"{TELEGRAM_API}/bot{token}/sendMessage",
                json={"chat_id": chat_id, "text": text, "disable_web_page_preview": True},
            )
            response.raise_for_status()
            answer = response.json()
    except httpx.HTTPError as exc:
        detail = f"{type(exc).__name__}: {exc}"
        await record_autopilot_publication(
            channel="telegram_owner",
            kind="daily_digest",
            target=chat_id,
            status="failed",
            detail=detail,
        )
        return {"status": "failed", "summary": detail, "text": text}
    message_id = str((answer.get("result") or {}).get("message_id") or "")
    await record_autopilot_publication(
        channel="telegram_owner",
        kind="daily_digest",
        target=chat_id,
        status="sent",
        reference=message_id,
    )
    return {"status": "sent", "summary": f"отправлено, message_id={message_id}"}
