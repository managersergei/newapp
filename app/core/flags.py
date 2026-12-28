"""Feature flags. Tiny, dependency-free, hot-reloadable.

Resolution order (highest wins):
    1. OS env var ``FLAG_<NAME>`` (e.g. ``FLAG_SHOW_ROYAL_SCARCITY=1``).
    2. Admin override persisted to ``data/flags.json`` (set via /admin/flags).
    3. Built-in default defined in ``_DEFAULTS``.

Truthy strings: ``1 true yes y on enable enabled``. Anything else = False.

Use::

    from app.core.flags import is_enabled, FLAGS

    if is_enabled("SHOW_ROYAL_SCARCITY", user_id=db_user.tg_id):
        ...

Per-user bucketing is deterministic (stable hash mod 100 vs ``rollout_pct``),
so a user flipped into the rollout stays in it between restarts.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Optional

from app.config import DATA_DIR

logger = logging.getLogger(__name__)

FLAGS_PATH: Path = DATA_DIR / "flags.json"

_TRUTHY = {"1", "true", "yes", "y", "on", "enable", "enabled"}


@dataclass
class FlagSpec:
    name: str
    default: bool
    rollout_pct: int  # 0..100 — ignored unless default is True and admin leaves it alone
    description: str


FLAGS: Dict[str, FlagSpec] = {
    "SHOW_ROYAL_SCARCITY": FlagSpec(
        "SHOW_ROYAL_SCARCITY",
        True,
        100,
        "Show 'Royal Pass — only N left today' scarcity banner on paywall.",
    ),
    "PLOT_CHIPS": FlagSpec(
        "PLOT_CHIPS",
        True,
        100,
        "Enable contextual plot-chip buttons under assistant replies (mood pivots, photo req, voice req).",
    ),
    "DAILY_STREAK": FlagSpec(
        "DAILY_STREAK",
        True,
        100,
        "Daily login streak with escalating energy/XP rewards + /streak command.",
    ),
    "VOICE_STT": FlagSpec(
        "VOICE_STT",
        True,
        100,
        "Accept inbound voice notes and transcribe via STT pipeline.",
    ),
    "PARTNER_PROGRAM": FlagSpec(
        "PARTNER_PROGRAM",
        True,
        100,
        "Partner / referral revshare share-to-Telegram CTA + /partner command.",
    ),
    "PROACTIVE_PINGS": FlagSpec(
        "PROACTIVE_PINGS",
        True,
        100,
        "Background re-engagement pings for users quiet > N hours.",
    ),
    "MODERATION_QUEUE": FlagSpec(
        "MODERATION_QUEUE",
        True,
        100,
        "Replace flagged AI replies with a safe in-character pivot and log to moderation_queue.jsonl.",
    ),
    "FEEDBACK_COMMAND": FlagSpec(
        "FEEDBACK_COMMAND",
        True,
        100,
        "Enable /feedback command.",
    ),
    "PROMO_COMMAND": FlagSpec(
        "PROMO_COMMAND",
        True,
        100,
        "Enable /promo <code> redemption command.",
    ),
}


def _parse_truthy(raw: object) -> Optional[bool]:
    if raw is None:
        return None
    if isinstance(raw, bool):
        return raw
    s = str(raw).strip().lower()
    if s in _TRUTHY:
        return True
    if s in {"0", "false", "no", "n", "off", "disable", "disabled"}:
        return False
    return None


def _load_disk_overrides() -> Dict[str, bool]:
    if not FLAGS_PATH.exists():
        return {}
    try:
        return {k: bool(v) for k, v in json.loads(FLAGS_PATH.read_text("utf-8")).items()}
    except Exception as exc:
        logger.warning("flags: failed to parse %s: %s", FLAGS_PATH, exc)
        return {}


def _save_disk_overrides(data: Dict[str, bool]) -> None:
    FLAGS_PATH.parent.mkdir(parents=True, exist_ok=True)
    FLAGS_PATH.write_text(json.dumps(data, indent=2, sort_keys=True), encoding="utf-8")


def _bucket(user_id: int, flag_name: str) -> int:
    """Stable 0..99 bucket per user per flag."""
    h = hashlib.sha1(f"{flag_name}:{user_id}".encode("utf-8")).digest()
    return h[0] % 100


def is_enabled(name: str, *, user_id: Optional[int] = None) -> bool:
    spec = FLAGS.get(name)
    if spec is None:
        # Unknown flag — err on the side of off so a typo doesn't accidentally
        # ship a half-finished feature to everyone.
        return False

    # 1. env override
    env_val = _parse_truthy(os.environ.get(f"FLAG_{name}"))
    if env_val is not None:
        return env_val

    # 2. admin disk override
    disk = _load_disk_overrides()
    if name in disk:
        return bool(disk[name])

    # 3. built-in default + rollout bucket
    if not spec.default:
        return False
    if spec.rollout_pct >= 100:
        return True
    if user_id is None:
        return spec.rollout_pct >= 100
    return _bucket(user_id, name) < spec.rollout_pct


def set_override(name: str, enabled: Optional[bool]) -> Dict[str, bool]:
    """Set / clear an admin override. ``enabled=None`` removes the override."""
    if name not in FLAGS:
        raise KeyError(f"unknown flag: {name}")
    disk = _load_disk_overrides()
    if enabled is None:
        disk.pop(name, None)
    else:
        disk[name] = bool(enabled)
    _save_disk_overrides(disk)
    return disk


def snapshot() -> Dict[str, Dict[str, object]]:
    """Return a full flag inventory for the /admin/flags UI."""
    disk = _load_disk_overrides()
    out: Dict[str, Dict[str, object]] = {}
    for name, spec in FLAGS.items():
        env_val = _parse_truthy(os.environ.get(f"FLAG_{name}"))
        out[name] = {
            "default": spec.default,
            "rollout_pct": spec.rollout_pct,
            "description": spec.description,
            "env_override": env_val,
            "disk_override": disk.get(name),
            "effective": is_enabled(name),
        }
    return out


__all__ = ["FLAGS", "FLAGS_PATH", "FlagSpec", "is_enabled", "set_override", "snapshot"]
