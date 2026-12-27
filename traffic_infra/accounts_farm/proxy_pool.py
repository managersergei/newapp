"""
Proxy pool abstraction for the accounts farm.

Purpose: route each account's outbound traffic through a dedicated proxy (SOCKS5 datacenter or
residential), track health, and rotate out burned proxies. Self-contained — no external dependency.

Store state as JSON on disk (data/accounts_farm/proxies.json) so the pool survives restarts.
Each ProxyEntry carries:
    url            — e.g. socks5://user:pass@host:port  (secret, keep this file out of logs)
    label          — human tag (e.g. "resi-us-tier1-01")
    channels       — set: {"telegram", "instagram", "tiktok", "x", "reddit", "avito"}
    state          — "clean" | "warming" | "active" | "burned"
    account_tag    — tag of the specific account that owns this proxy (1:1 mapping for antifraud)
    last_used_at   — ISO UTC; lets a scheduler space calls ≥ cooldown apart
    fail_streak    — bumps on 403/429/connection reset; auto-marks "burned" at ≥ 5
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field, asdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Set

from app.config import DATA_DIR

PROXY_STATE_PATH = DATA_DIR / "accounts_farm" / "proxies.json"
BURN_THRESHOLD = 5


@dataclass
class ProxyEntry:
    url: str
    label: str
    channels: List[str] = field(default_factory=list)
    state: str = "clean"  # clean | warming | active | burned
    account_tag: Optional[str] = None
    last_used_at: Optional[str] = None
    fail_streak: int = 0

    def to_dict(self) -> Dict[str, object]:
        return asdict(self)


class ProxyPool:
    def __init__(self, state_path: Path = PROXY_STATE_PATH) -> None:
        self.state_path = state_path
        self._entries: List[ProxyEntry] = []
        self._load()

    def _load(self) -> None:
        if self.state_path.exists():
            try:
                raw = json.loads(self.state_path.read_text(encoding="utf-8"))
                self._entries = [ProxyEntry(**item) for item in raw]
            except Exception:
                self._entries = []
        else:
            self._entries = []

    def save(self) -> None:
        self.state_path.parent.mkdir(parents=True, exist_ok=True)
        self.state_path.write_text(
            json.dumps([e.to_dict() for e in self._entries], ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    def add(self, entry: ProxyEntry) -> None:
        self._entries.append(entry)

    def list_all(self) -> List[ProxyEntry]:
        return list(self._entries)

    def pick(self, channel: str, exclude_burned: bool = True) -> Optional[ProxyEntry]:
        """Return an eligible proxy for a channel, preferring 'active' > 'warming' > 'clean'."""
        candidates = [
            e for e in self._entries
            if channel in e.channels and (not exclude_burned or e.state != "burned")
        ]
        if not candidates:
            return None
        order = {"active": 0, "warming": 1, "clean": 2, "burned": 3}
        candidates.sort(key=lambda e: (order.get(e.state, 9), e.last_used_at or ""))
        return candidates[0]

    def mark_used(self, label: str) -> None:
        for e in self._entries:
            if e.label == label:
                e.last_used_at = datetime.now(timezone.utc).isoformat()
                if e.state == "clean":
                    e.state = "warming"
                e.fail_streak = max(0, e.fail_streak - 1)
                break

    def mark_fail(self, label: str) -> None:
        for e in self._entries:
            if e.label == label:
                e.fail_streak += 1
                if e.fail_streak >= BURN_THRESHOLD:
                    e.state = "burned"
                break

    def promote_to_active(self, label: str) -> None:
        for e in self._entries:
            if e.label == label and e.state == "warming":
                e.state = "active"
                break

    def bind_account(self, label: str, account_tag: str) -> None:
        for e in self._entries:
            if e.label == label:
                e.account_tag = account_tag
                break

    def channel_capacity(self) -> Dict[str, Dict[str, int]]:
        """Summary: per-channel count of clean/warming/active/burned proxies."""
        out: Dict[str, Dict[str, int]] = {}
        for e in self._entries:
            for ch in e.channels:
                bucket = out.setdefault(ch, {"clean": 0, "warming": 0, "active": 0, "burned": 0})
                bucket[e.state] = bucket.get(e.state, 0) + 1
        return out
