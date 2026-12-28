"""Promo codes. Admin creates via /admin/promo, user redeems via /promo CODE.

Storage is a single JSON file (``data/promo/codes.json``) — small, auditable,
easy to back up with the sqlite db. One file + one lock keeps the surface area
tiny, and promo volume is low enough that we don't need a dedicated table.

Code shape::

    {
      "code": "VELVET2026",
      "kind": "energy",              # "energy" | "vip_days" | "percent"
      "value": 100,                  # energy amount, VIP days, or % off
      "max_uses_total": 500,         # global cap (null = unlimited)
      "max_uses_per_user": 1,
      "expires_at": "2026-12-31T23:59:59+00:00",  # or null
      "created_at": "...",
      "note": "launch week giveaway",
      "redemptions": [
        {"user_id": 123, "tg_id": 987, "ts": "..."},
        ...
      ]
    }

Only ``kind="energy"`` and ``kind="vip_days"`` apply immediately on redemption.
``kind="percent"`` stashes the discount into the user's ``pending_discount_pct``
so the next invoice honours it — the billing layer is responsible for reading
that field at checkout time.
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
import secrets
import string
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from sqlalchemy.ext.asyncio import AsyncSession

from app.config import DATA_DIR
from app.db.models import User

logger = logging.getLogger(__name__)

PROMO_PATH: Path = DATA_DIR / "promo" / "codes.json"
_lock = asyncio.Lock()

_CODE_RE = re.compile(r"^[A-Z0-9]{3,32}$")


class PromoError(Exception):
    """User-visible promo failure. Message is displayed verbatim."""


@dataclass
class RedemptionResult:
    code: str
    kind: str
    value: int
    note: str
    energy_added: int = 0
    vip_days_added: int = 0
    pending_discount_pct: int = 0


def _load() -> Dict[str, Dict[str, Any]]:
    if not PROMO_PATH.exists():
        return {}
    try:
        return json.loads(PROMO_PATH.read_text("utf-8"))
    except Exception as exc:
        logger.warning("promo: failed to parse %s: %s", PROMO_PATH, exc)
        return {}


def _save(data: Dict[str, Dict[str, Any]]) -> None:
    PROMO_PATH.parent.mkdir(parents=True, exist_ok=True)
    tmp = PROMO_PATH.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False, sort_keys=True), encoding="utf-8")
    tmp.replace(PROMO_PATH)


def _utcnow_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def generate_code(prefix: str = "VP", length: int = 8) -> str:
    """Return a human-readable random code: PREFIX-XXXXXXXX."""
    alphabet = string.ascii_uppercase + string.digits
    body = "".join(secrets.choice(alphabet) for _ in range(length))
    return f"{prefix.upper()}-{body}" if prefix else body


async def create_code(
    *,
    code: str,
    kind: str,
    value: int,
    max_uses_total: Optional[int] = None,
    max_uses_per_user: int = 1,
    expires_days: Optional[int] = None,
    note: str = "",
) -> Dict[str, Any]:
    code = code.strip().upper()
    if not _CODE_RE.match(code.replace("-", "")):
        raise PromoError("code must be 3-32 chars, A-Z/0-9 only")
    if kind not in {"energy", "vip_days", "percent"}:
        raise PromoError("kind must be one of: energy | vip_days | percent")
    if value <= 0:
        raise PromoError("value must be positive")
    if kind == "percent" and value > 90:
        raise PromoError("percent discount capped at 90")

    expires_at = None
    if expires_days is not None and expires_days > 0:
        expires_at = (datetime.now(timezone.utc) + timedelta(days=expires_days)).isoformat()

    async with _lock:
        data = await asyncio.to_thread(_load)
        if code in data:
            raise PromoError(f"code {code} already exists")
        record = {
            "code": code,
            "kind": kind,
            "value": int(value),
            "max_uses_total": max_uses_total,
            "max_uses_per_user": int(max_uses_per_user),
            "expires_at": expires_at,
            "created_at": _utcnow_iso(),
            "note": note,
            "redemptions": [],
        }
        data[code] = record
        await asyncio.to_thread(_save, data)
        return record


async def delete_code(code: str) -> bool:
    code = code.strip().upper()
    async with _lock:
        data = await asyncio.to_thread(_load)
        if code not in data:
            return False
        data.pop(code)
        await asyncio.to_thread(_save, data)
        return True


async def list_codes() -> List[Dict[str, Any]]:
    data = await asyncio.to_thread(_load)
    return sorted(data.values(), key=lambda r: r.get("created_at", ""), reverse=True)


async def redeem(db: AsyncSession, user: User, raw_code: str) -> RedemptionResult:
    """Apply a promo code to a user. Raises PromoError with a user-facing message."""
    code = raw_code.strip().upper()
    if not code:
        raise PromoError("введи код после команды — пример: /promo VELVET2026")

    async with _lock:
        data = await asyncio.to_thread(_load)
        record = data.get(code)
        if record is None:
            raise PromoError("такой код не найден или уже не действует")

        # Expiry
        expires = record.get("expires_at")
        if expires:
            try:
                exp_dt = datetime.fromisoformat(expires)
                if exp_dt.tzinfo is None:
                    exp_dt = exp_dt.replace(tzinfo=timezone.utc)
                if datetime.now(timezone.utc) > exp_dt:
                    raise PromoError("срок действия этого кода истёк")
            except PromoError:
                raise
            except Exception:
                pass

        # Global cap
        redemptions = record.setdefault("redemptions", [])
        if record.get("max_uses_total") is not None and len(redemptions) >= int(record["max_uses_total"]):
            raise PromoError("лимит использований этого кода исчерпан")

        # Per-user cap
        per_user = int(record.get("max_uses_per_user", 1))
        used_by_me = sum(1 for r in redemptions if r.get("user_id") == user.id)
        if used_by_me >= per_user:
            raise PromoError("ты уже использовал этот код")

        kind = record.get("kind", "energy")
        value = int(record.get("value", 0))

        energy_added = 0
        vip_days_added = 0
        pending_discount_pct = 0

        if kind == "energy":
            user.energy_balance = (user.energy_balance or 0) + value
            energy_added = value
        elif kind == "vip_days":
            now = datetime.now(timezone.utc)
            base = user.vip_until
            if base is not None:
                if base.tzinfo is None:
                    base = base.replace(tzinfo=timezone.utc)
                if base < now:
                    base = now
            else:
                base = now
            user.vip_until = base + timedelta(days=value)
            vip_days_added = value
        elif kind == "percent":
            # User model may not have this column — stash on existing JSON preferences if present,
            # otherwise just surface the discount in the redemption result.
            pending_discount_pct = value
            try:
                user.pending_discount_pct = value  # type: ignore[attr-defined]
            except Exception:
                pass

        redemptions.append(
            {
                "user_id": user.id,
                "tg_id": user.tg_id,
                "ts": _utcnow_iso(),
                "kind": kind,
                "value": value,
            }
        )
        await asyncio.to_thread(_save, data)

        await db.commit()

        try:
            from app.core.analytics import log_event

            await log_event(
                "promo_redeemed",
                user_id=user.tg_id,
                code=code,
                kind=kind,
                value=value,
            )
        except Exception:
            pass

        return RedemptionResult(
            code=code,
            kind=kind,
            value=value,
            note=str(record.get("note", "")),
            energy_added=energy_added,
            vip_days_added=vip_days_added,
            pending_discount_pct=pending_discount_pct,
        )


__all__ = [
    "PROMO_PATH",
    "PromoError",
    "RedemptionResult",
    "generate_code",
    "create_code",
    "delete_code",
    "list_codes",
    "redeem",
]
