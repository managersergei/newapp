from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Dict, Optional

from app.db.models import User

# Progressive Energy rewards (and a 7-day free Tease unlock) — tuned for the daily retention habit.
STREAK_REWARDS_ENERGY: Dict[int, int] = {
    1: 5,
    2: 7,
    3: 10,
    4: 12,
    5: 15,
    6: 20,
    7: 25,
}
STREAK_CAP_DAY = 7  # From day 8+ we repeat day 7's reward
DAY7_FREE_TEASE_UNLOCK = True  # Grants a free Tease rating photo on day 7 (handled upstream)


@dataclass
class StreakStatus:
    streak_days: int
    streak_best: int
    can_claim_today: bool
    next_reward_energy: int
    next_reward_is_day7_tease: bool
    last_claim_utc_date: Optional[str]  # ISO date string YYYY-MM-DD


@dataclass
class StreakClaimResult:
    claimed: bool
    streak_days: int
    streak_best: int
    reward_energy: int
    reward_day7_tease: bool
    reason: Optional[str] = None  # e.g. "already_claimed_today"


def _utc_today(now: Optional[datetime] = None) -> datetime:
    ts = now or datetime.now(timezone.utc)
    if ts.tzinfo is None:
        ts = ts.replace(tzinfo=timezone.utc)
    return ts


def _day_index_for_reward(day_number: int) -> int:
    """Caps day numbering at STREAK_CAP_DAY; day 8+ keeps paying the day-7 amount."""
    if day_number < 1:
        return 1
    return min(day_number, STREAK_CAP_DAY)


def reward_for_day(day_number: int) -> int:
    return STREAK_REWARDS_ENERGY[_day_index_for_reward(day_number)]


def get_streak_status(user: User, now: Optional[datetime] = None) -> StreakStatus:
    ts = _utc_today(now)
    today = ts.date()
    last_dt = user.last_streak_claim_at
    if last_dt is not None and last_dt.tzinfo is None:
        last_dt = last_dt.replace(tzinfo=timezone.utc)
    last_date = last_dt.date() if last_dt else None

    already_today = last_date == today
    can_claim = not already_today

    # Determine what the NEXT claim's day index would be (streak continues, resets, or starts fresh).
    if last_date is None:
        next_day_index = 1
    else:
        delta_days = (today - last_date).days
        if already_today:
            next_day_index = user.streak_days  # Already claimed — "next" is today's current day
        elif delta_days == 1:
            next_day_index = user.streak_days + 1
        else:  # Missed at least a full day — streak resets to 1
            next_day_index = 1

    next_reward = reward_for_day(next_day_index)
    day7_bonus = DAY7_FREE_TEASE_UNLOCK and next_day_index >= STREAK_CAP_DAY and not already_today

    return StreakStatus(
        streak_days=user.streak_days,
        streak_best=user.streak_best,
        can_claim_today=can_claim,
        next_reward_energy=next_reward,
        next_reward_is_day7_tease=day7_bonus,
        last_claim_utc_date=last_date.isoformat() if last_date else None,
    )


def claim_daily(user: User, now: Optional[datetime] = None) -> StreakClaimResult:
    """Idempotent daily claim: one per UTC day. Mutates user in place; caller commits."""
    ts = _utc_today(now)
    today = ts.date()
    last_dt = user.last_streak_claim_at
    if last_dt is not None and last_dt.tzinfo is None:
        last_dt = last_dt.replace(tzinfo=timezone.utc)
    last_date = last_dt.date() if last_dt else None

    if last_date == today:
        return StreakClaimResult(
            claimed=False,
            streak_days=user.streak_days,
            streak_best=user.streak_best,
            reward_energy=0,
            reward_day7_tease=False,
            reason="already_claimed_today",
        )

    if last_date is None or (today - last_date).days > 1:
        user.streak_days = 1
    else:  # Exactly one UTC day apart
        user.streak_days = (user.streak_days or 0) + 1

    user.streak_best = max(user.streak_best or 0, user.streak_days)
    reward = reward_for_day(user.streak_days)
    user.energy_balance = (user.energy_balance or 0) + reward
    user.last_streak_claim_at = ts

    day7_bonus = DAY7_FREE_TEASE_UNLOCK and user.streak_days >= STREAK_CAP_DAY

    return StreakClaimResult(
        claimed=True,
        streak_days=user.streak_days,
        streak_best=user.streak_best,
        reward_energy=reward,
        reward_day7_tease=day7_bonus,
    )
