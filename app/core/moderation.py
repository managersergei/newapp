"""Moderation queue for AI replies that trip the safety filter.

Flow:
    1. ``llm_router`` / ``safety_guard`` detects a blocked reply.
    2. Instead of delivering the raw text, we call :func:`enqueue_blocked_reply`
       which logs the (persona, user, blocked text, reason) tuple to
       ``data/moderation_queue.jsonl``.
    3. A safe in-character pivot line is returned, matching the user's language.
    4. Owner reviews the queue at ``/admin/moderation`` and resolves entries.

Never store minor-flag incidents here — those are hard-banned via
``safety_guard`` and already go to the ``safety_incidents`` DB table. This file
is for *soft* pivots (off-topic, tone drift, model refusal leak, etc).
"""

from __future__ import annotations

import asyncio
import json
import logging
import random
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from app.config import DATA_DIR

logger = logging.getLogger(__name__)

QUEUE_PATH: Path = DATA_DIR / "moderation_queue.jsonl"
RESOLVED_PATH: Path = DATA_DIR / "moderation_resolved.jsonl"
_lock = asyncio.Lock()


_PIVOT_RU = [
    "хм... давай сменим тему. расскажи, как твой день?",
    "мм, не хочется сейчас об этом. что у тебя нового?",
    "а давай я лучше расскажу, что сегодня вспомнила про нас...",
    "подожди, я отвлеклась. о чём ты сам хотел поговорить?",
]

_PIVOT_EN = [
    "mm... let's switch gears. how was your day, really?",
    "not in the mood for that right now. tell me something about you.",
    "actually — remind me what you were saying before?",
    "let's slow down for a sec. what's on your mind tonight?",
]


def _utcnow_iso() -> str:
    now = datetime.now(timezone.utc)
    return now.strftime("%Y-%m-%dT%H:%M:%S.") + f"{now.microsecond // 1000:03d}Z"


def _append_jsonl(path: Path, rec: Dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(rec, ensure_ascii=False, separators=(",", ":")))
        f.write("\n")


def safe_pivot(lang: str = "ru") -> str:
    pool = _PIVOT_RU if (lang or "").startswith("ru") else _PIVOT_EN
    return random.choice(pool)


async def enqueue_blocked_reply(
    *,
    user_id: Optional[int],
    persona_slug: Optional[str],
    reason: str,
    original_text: str,
    user_text: Optional[str] = None,
    lang: str = "ru",
) -> str:
    """Log a blocked reply and return a safe pivot the bot can send instead."""
    rec = {
        "id": f"m_{int(datetime.now(timezone.utc).timestamp() * 1000)}_{random.randint(1000, 9999)}",
        "ts": _utcnow_iso(),
        "user_id": user_id,
        "persona_slug": persona_slug,
        "reason": reason,
        "lang": lang,
        "original_text": (original_text or "")[:2000],
        "user_text": (user_text or "")[:500],
        "status": "pending",
    }
    try:
        async with _lock:
            await asyncio.to_thread(_append_jsonl, QUEUE_PATH, rec)
    except Exception as exc:
        logger.warning("moderation.enqueue_blocked_reply failed: %s", exc)

    try:
        from app.core.analytics import log_event

        await log_event(
            "moderation_blocked",
            user_id=user_id,
            reason=reason,
            persona_slug=persona_slug,
            lang=lang,
        )
    except Exception:
        pass

    return safe_pivot(lang)


def list_pending(limit: int = 100) -> List[Dict[str, Any]]:
    if not QUEUE_PATH.exists():
        return []
    out: List[Dict[str, Any]] = []
    with QUEUE_PATH.open("r", encoding="utf-8", errors="replace") as f:
        for raw in f:
            if not raw.strip():
                continue
            try:
                rec = json.loads(raw)
            except Exception:
                continue
            if rec.get("status") == "pending":
                out.append(rec)
    out.sort(key=lambda r: r.get("ts", ""), reverse=True)
    return out[:limit]


async def resolve(entry_id: str, action: str, note: str = "") -> bool:
    """Mark a queue entry resolved. ``action`` is a free-form tag for audit."""
    if not QUEUE_PATH.exists():
        return False
    async with _lock:
        remaining: List[str] = []
        matched = False
        with QUEUE_PATH.open("r", encoding="utf-8", errors="replace") as f:
            for raw in f:
                stripped = raw.rstrip("\n")
                if not stripped:
                    continue
                try:
                    rec = json.loads(stripped)
                except Exception:
                    remaining.append(stripped)
                    continue
                if rec.get("id") == entry_id and rec.get("status") == "pending":
                    matched = True
                    rec["status"] = "resolved"
                    rec["resolved_action"] = action
                    rec["resolved_note"] = note
                    rec["resolved_ts"] = _utcnow_iso()
                    await asyncio.to_thread(_append_jsonl, RESOLVED_PATH, rec)
                    continue
                remaining.append(stripped)
        if matched:
            tmp = QUEUE_PATH.with_suffix(".jsonl.tmp")
            tmp.write_text("\n".join(remaining) + ("\n" if remaining else ""), encoding="utf-8")
            tmp.replace(QUEUE_PATH)
        return matched


__all__ = [
    "QUEUE_PATH",
    "RESOLVED_PATH",
    "enqueue_blocked_reply",
    "safe_pivot",
    "list_pending",
    "resolve",
]
