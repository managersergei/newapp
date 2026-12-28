"""Persistent farm state: account health, posting logs, per-account funnel aggregation.

JSON-backed (`data/farm_state/state.json`). Shared across all userbot modules and the
`/api/admin/userbot` admin panel.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field, asdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Dict, Iterable, List, Optional

from app.config import DATA_DIR

FARM_STATE_DIR = DATA_DIR / "farm_state"
STATE_PATH = FARM_STATE_DIR / "state.json"
POSTING_LOG_PATH = FARM_STATE_DIR / "posting_log.jsonl"


@dataclass
class AccountSession:
    """One farmed account across any platform (telegram | instagram | vk | divinchik)."""

    account_id: str  # human label e.g. "tg_01" | "ig_boudoir_03"
    platform: str  # telegram | instagram | vk | divinchik | tiktok
    session_ref: str  # path to session file / username, never a password
    proxy_label: Optional[str] = None  # matches ProxyPool.ProxyEntry.label
    state: str = "clean"  # clean | warming | active | cooldown | burned
    purchased_at: str = ""  # ISO UTC
    cost_usd: float = 0.0
    last_action_at: Optional[str] = None
    flood_wait_until: Optional[str] = None  # ISO UTC
    actions_today: int = 0
    actions_total: int = 0
    strikes: int = 0  # bans / flagged flags
    notes: str = ""

    def to_dict(self) -> Dict[str, object]:
        return asdict(self)


@dataclass
class PostingLog:
    """One row per action (DM sent, comment posted, invite sent, etc.)."""

    ts_utc: str
    account_id: str
    platform: str
    action: str  # dm | comment | invite | reply | post | reaction
    target: str  # @username or scraped chat id
    source_tag: str  # ties back to experiments / attribution
    outcome: str  # delivered | flood_wait | banned | error
    error: str = ""
    deep_link: str = ""

    def to_dict(self) -> Dict[str, object]:
        return asdict(self)


@dataclass
class FarmStats:
    total_accounts: int
    by_state: Dict[str, int]
    actions_24h: int
    actions_7d: int
    accounts_in_cooldown: int
    accounts_burned: int


class FarmStateStore:
    def __init__(self, state_path: Path = STATE_PATH, log_path: Path = POSTING_LOG_PATH) -> None:
        self.state_path = state_path
        self.log_path = log_path
        self._accounts: Dict[str, AccountSession] = {}
        self._load()

    def _load(self) -> None:
        if not self.state_path.exists():
            return
        try:
            data = json.loads(self.state_path.read_text(encoding="utf-8"))
            self._accounts = {
                acc["account_id"]: AccountSession(**acc) for acc in data.get("accounts", [])
            }
        except Exception:
            self._accounts = {}

    def save(self) -> None:
        self.state_path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "accounts": [a.to_dict() for a in self._accounts.values()],
            "updated_at_utc": datetime.now(timezone.utc).isoformat(),
        }
        self.state_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    # --- account lifecycle ---------------------------------------------------
    def register(self, acc: AccountSession) -> None:
        if not acc.purchased_at:
            acc.purchased_at = datetime.now(timezone.utc).isoformat()
        self._accounts[acc.account_id] = acc

    def list_accounts(self, platform: Optional[str] = None) -> List[AccountSession]:
        values = list(self._accounts.values())
        if platform:
            values = [a for a in values if a.platform == platform]
        return values

    def get(self, account_id: str) -> Optional[AccountSession]:
        return self._accounts.get(account_id)

    def mark_action(self, account_id: str, outcome: str = "delivered") -> None:
        acc = self._accounts.get(account_id)
        if acc is None:
            return
        now = datetime.now(timezone.utc)
        acc.last_action_at = now.isoformat()
        # Reset daily counter if the stored last_action is from a previous UTC date
        if acc.last_action_at and acc.actions_today > 0:
            # Soft midnight rollover check: compare dates coarsely
            try:
                prev = datetime.fromisoformat(acc.last_action_at)
            except ValueError:
                prev = now
            if prev.date() < now.date():
                acc.actions_today = 0
        acc.actions_today += 1
        acc.actions_total += 1
        if outcome == "flood_wait":
            acc.state = "cooldown"
            acc.flood_wait_until = (now + timedelta(hours=24)).isoformat()
        elif outcome == "banned":
            acc.strikes += 1
            if acc.strikes >= 2:
                acc.state = "burned"
        elif outcome == "delivered" and acc.state == "clean":
            acc.state = "warming"

    def promote_to_active(self, account_id: str) -> None:
        acc = self._accounts.get(account_id)
        if acc is not None and acc.state in {"clean", "warming"}:
            acc.state = "active"

    def available_for(self, platform: str, max_actions_today: int = 20) -> List[AccountSession]:
        """Return accounts eligible to act now (not in cooldown/burned, under daily cap)."""
        now = datetime.now(timezone.utc)
        out: List[AccountSession] = []
        for acc in self._accounts.values():
            if acc.platform != platform:
                continue
            if acc.state in ("burned",):
                continue
            if acc.flood_wait_until:
                try:
                    until = datetime.fromisoformat(acc.flood_wait_until)
                    if until > now:
                        continue
                except ValueError:
                    pass
            if acc.actions_today >= max_actions_today:
                continue
            out.append(acc)
        return out

    # --- posting log ---------------------------------------------------------
    def append_log(self, row: PostingLog) -> None:
        self.log_path.parent.mkdir(parents=True, exist_ok=True)
        with self.log_path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(row.to_dict(), ensure_ascii=False) + "\n")

    def read_recent_log(self, hours: int = 24, limit: int = 2000) -> List[PostingLog]:
        if not self.log_path.exists():
            return []
        cutoff = datetime.now(timezone.utc) - timedelta(hours=hours)
        rows: List[PostingLog] = []
        with self.log_path.open(encoding="utf-8") as fh:
            for line in fh:
                try:
                    obj = json.loads(line)
                    ts = datetime.fromisoformat(obj["ts_utc"])
                    if ts >= cutoff:
                        rows.append(PostingLog(**obj))
                except Exception:
                    continue
        return rows[-limit:]

    # --- aggregation ---------------------------------------------------------
    def compute_stats(self) -> FarmStats:
        by_state: Dict[str, int] = {"clean": 0, "warming": 0, "active": 0, "cooldown": 0, "burned": 0}
        for a in self._accounts.values():
            by_state[a.state] = by_state.get(a.state, 0) + 1
        log_24h = self.read_recent_log(hours=24)
        log_7d = self.read_recent_log(hours=24 * 7)
        return FarmStats(
            total_accounts=len(self._accounts),
            by_state=by_state,
            actions_24h=len(log_24h),
            actions_7d=len(log_7d),
            accounts_in_cooldown=by_state.get("cooldown", 0),
            accounts_burned=by_state.get("burned", 0),
        )
