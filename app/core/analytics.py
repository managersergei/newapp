"""Lightweight append-only event logger.

Writes one JSON object per line to ``data/analytics.jsonl``. Safe to call from any
async or sync context — serialization happens inside an in-process asyncio.Lock
and the file handle is reopened on each flush (cheap for the write volume this
bot sees and robust against log-rotate style file replacement).

Every meaningful handler should call ``log_event(name, user_id=..., **props)``.
A single schema is enforced:
    {
      "ts": "2026-12-28T20:14:11.004Z",
      "event": "msg_sent",
      "user_id": 12345,
      "props": { ... caller-supplied dict ... }
    }

A tail viewer is exposed at ``/api/admin/events`` (see app.admin.dashboard_api).
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

from app.config import DATA_DIR

logger = logging.getLogger(__name__)

EVENTS_PATH: Path = DATA_DIR / "analytics.jsonl"

# Canonical event names — if a handler logs anything outside this set it still
# lands on disk, but /admin/events highlights unknowns so typos surface quickly.
KNOWN_EVENTS: set[str] = {
    "start",
    "girl_selected",
    "msg_sent",
    "msg_received",
    "mood_set",
    "chip_tapped",
    "thought_unlocked",
    "paywall_shown",
    "invoice_created",
    "payment_settled",
    "vip_activated",
    "vault_viewed",
    "vault_unlocked",
    "memory_added",
    "streak_claimed",
    "partner_shared",
    "promo_redeemed",
    "feedback_submitted",
    "moderation_blocked",
    "flag_toggled",
    "error",
}

_lock = asyncio.Lock()


def _utcnow_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.") + f"{datetime.now(timezone.utc).microsecond // 1000:03d}Z"


def _write_line(payload: Dict[str, Any]) -> None:
    EVENTS_PATH.parent.mkdir(parents=True, exist_ok=True)
    line = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    with EVENTS_PATH.open("a", encoding="utf-8") as f:
        f.write(line)
        f.write("\n")


async def log_event(
    event: str,
    *,
    user_id: Optional[int] = None,
    **props: Any,
) -> None:
    """Async event logger — safe to call from any aiogram handler."""
    payload = {
        "ts": _utcnow_iso(),
        "event": event,
        "user_id": user_id,
        "props": {k: v for k, v in props.items() if v is not None},
    }
    try:
        async with _lock:
            await asyncio.to_thread(_write_line, payload)
    except Exception as exc:  # defensive — analytics must never kill a handler
        logger.warning("analytics.log_event failed: %s", exc)


def log_event_sync(
    event: str,
    *,
    user_id: Optional[int] = None,
    **props: Any,
) -> None:
    """Fire-and-forget sync variant for CLI scripts & non-async callers."""
    payload = {
        "ts": _utcnow_iso(),
        "event": event,
        "user_id": user_id,
        "props": {k: v for k, v in props.items() if v is not None},
    }
    try:
        _write_line(payload)
    except Exception as exc:
        logger.warning("analytics.log_event_sync failed: %s", exc)


def read_recent(limit: int = 200, event_filter: Optional[str] = None) -> List[Dict[str, Any]]:
    """Return the last ``limit`` events (newest-first) for the /admin/events tail view."""
    if not EVENTS_PATH.exists():
        return []
    # Efficient tail for small-to-medium files — file is append-only, we scan back
    # from the end in 64KB chunks until we have enough newlines. For a bot doing
    # even 100k events this file is <50MB so a full-read is also fine, but tail
    # keeps the admin UI snappy as it grows.
    tail_block = 65_536
    size = EVENTS_PATH.stat().st_size
    buf = bytearray()
    with EVENTS_PATH.open("rb") as f:
        pos = size
        while pos > 0 and buf.count(b"\n") < limit + 4:
            read = min(tail_block, pos)
            pos -= read
            f.seek(pos)
            buf[:0] = f.read(read)
    out: List[Dict[str, Any]] = []
    for raw in reversed(buf.splitlines()):
        if not raw.strip():
            continue
        try:
            rec = json.loads(raw.decode("utf-8", errors="replace"))
        except Exception:
            continue
        if event_filter and rec.get("event") != event_filter:
            continue
        out.append(rec)
        if len(out) >= limit:
            break
    return out


def summarise_by_event(window_hours: int = 24) -> Dict[str, int]:
    """Count events in the last ``window_hours``, grouped by event name."""
    if not EVENTS_PATH.exists():
        return {}
    cutoff = datetime.now(timezone.utc).timestamp() - window_hours * 3600
    counts: Dict[str, int] = {}
    with EVENTS_PATH.open("r", encoding="utf-8", errors="replace") as f:
        for raw in f:
            if not raw.strip():
                continue
            try:
                rec = json.loads(raw)
            except Exception:
                continue
            ts = rec.get("ts", "")
            try:
                ts_dt = datetime.strptime(ts.replace("Z", "+00:00"), "%Y-%m-%dT%H:%M:%S.%f%z").timestamp()
            except Exception:
                continue
            if ts_dt < cutoff:
                continue
            name = rec.get("event", "unknown")
            counts[name] = counts.get(name, 0) + 1
    return counts


__all__ = [
    "KNOWN_EVENTS",
    "EVENTS_PATH",
    "log_event",
    "log_event_sync",
    "read_recent",
    "summarise_by_event",
]
