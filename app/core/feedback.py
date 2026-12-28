"""Inline user-feedback store (used by the /feedback command)."""

from __future__ import annotations

import asyncio
import json
import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from app.config import DATA_DIR

logger = logging.getLogger(__name__)

FEEDBACK_PATH: Path = DATA_DIR / "feedback.jsonl"
_lock = asyncio.Lock()


def _utcnow_iso() -> str:
    now = datetime.now(timezone.utc)
    return now.strftime("%Y-%m-%dT%H:%M:%S.") + f"{now.microsecond // 1000:03d}Z"


def _append(rec: Dict[str, Any]) -> None:
    FEEDBACK_PATH.parent.mkdir(parents=True, exist_ok=True)
    with FEEDBACK_PATH.open("a", encoding="utf-8") as f:
        f.write(json.dumps(rec, ensure_ascii=False, separators=(",", ":")))
        f.write("\n")


async def submit(
    *,
    tg_id: Optional[int],
    user_id: Optional[int],
    lang: str,
    text: str,
    source: str = "bot",
) -> Dict[str, Any]:
    rec = {
        "ts": _utcnow_iso(),
        "tg_id": tg_id,
        "user_id": user_id,
        "lang": lang,
        "source": source,
        "text": (text or "")[:4000],
    }
    try:
        async with _lock:
            await asyncio.to_thread(_append, rec)
    except Exception as exc:
        logger.warning("feedback.submit failed: %s", exc)

    try:
        from app.core.analytics import log_event

        await log_event("feedback_submitted", user_id=tg_id, source=source, len=len(text or ""))
    except Exception:
        pass
    return rec


def read_recent(limit: int = 100) -> List[Dict[str, Any]]:
    if not FEEDBACK_PATH.exists():
        return []
    rows: List[Dict[str, Any]] = []
    with FEEDBACK_PATH.open("r", encoding="utf-8", errors="replace") as f:
        for raw in f:
            if not raw.strip():
                continue
            try:
                rows.append(json.loads(raw))
            except Exception:
                continue
    rows.sort(key=lambda r: r.get("ts", ""), reverse=True)
    return rows[:limit]


__all__ = ["FEEDBACK_PATH", "submit", "read_recent"]
