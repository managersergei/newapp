"""
Creative rotation tracker — guarantees no single creative gets posted by more than N accounts in a 24h
window on the same channel. Prevents anti-ban cluster detection.

Persists a lightweight JSON ledger so a long-running operator survives restarts.
"""
from __future__ import annotations

import hashlib
import json
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Tuple

from app.config import DATA_DIR

ROTATION_LEDGER_PATH = DATA_DIR / "accounts_farm" / "creative_rotation.json"
DEFAULT_WINDOW_HOURS = 24
DEFAULT_MAX_SIMULTANEOUS = 3  # posts of the same creative on the same channel inside a 24h window


def _creative_key(creative_path: str, channel: str) -> str:
    return hashlib.sha256(f"{channel}::{creative_path}".encode("utf-8")).hexdigest()[:24]


@dataclass
class _UsageRow:
    account_tag: str
    posted_at_utc: str  # ISO


class CreativeRotationTracker:
    def __init__(self, ledger_path: Path = ROTATION_LEDGER_PATH) -> None:
        self.ledger_path = ledger_path
        self._state: Dict[str, List[_UsageRow]] = defaultdict(list)
        self._load()

    def _load(self) -> None:
        if self.ledger_path.exists():
            try:
                raw = json.loads(self.ledger_path.read_text(encoding="utf-8"))
                for k, rows in raw.items():
                    self._state[k] = [_UsageRow(**r) for r in rows]
            except Exception:
                self._state = defaultdict(list)

    def save(self) -> None:
        self.ledger_path.parent.mkdir(parents=True, exist_ok=True)
        serialized = {k: [r.__dict__ for r in rows] for k, rows in self._state.items()}
        self.ledger_path.write_text(json.dumps(serialized, ensure_ascii=False, indent=2), encoding="utf-8")

    def record_use(self, creative_path: str, channel: str, account_tag: str) -> None:
        key = _creative_key(creative_path, channel)
        self._state[key].append(_UsageRow(account_tag=account_tag, posted_at_utc=datetime.now(timezone.utc).isoformat()))

    def _recent_uses(self, creative_path: str, channel: str, window_hours: int) -> List[_UsageRow]:
        key = _creative_key(creative_path, channel)
        rows = self._state.get(key, [])
        cutoff = datetime.now(timezone.utc) - timedelta(hours=window_hours)
        fresh = [r for r in rows if datetime.fromisoformat(r.posted_at_utc) >= cutoff]
        if len(fresh) < len(rows):
            self._state[key] = fresh  # prune old entries
        return fresh

    def allowed(
        self,
        creative_path: str,
        channel: str,
        account_tag: str,
        max_simultaneous: int = DEFAULT_MAX_SIMULTANEOUS,
        window_hours: int = DEFAULT_WINDOW_HOURS,
    ) -> bool:
        """True if this account_tag may post this creative on this channel right now."""
        fresh = self._recent_uses(creative_path, channel, window_hours)
        # Same account posting the same creative twice in a window = always refused.
        if any(r.account_tag == account_tag for r in fresh):
            return False
        return len(fresh) < max_simultaneous


def pick_creative_for_account(
    candidates: Iterable[str],
    channel: str,
    account_tag: str,
    tracker: Optional[CreativeRotationTracker] = None,
    max_simultaneous: int = DEFAULT_MAX_SIMULTANEOUS,
) -> Optional[str]:
    """Return the first creative from `candidates` that passes rotation rules for this account & channel."""
    t = tracker or CreativeRotationTracker()
    for c in candidates:
        if t.allowed(c, channel, account_tag, max_simultaneous=max_simultaneous):
            return c
    return None
