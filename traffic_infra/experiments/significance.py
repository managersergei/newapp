"""Stdlib-only A/B significance helpers — Wilson CI + two-proportion z-test + verdict mapping.

These are the statistics `harvester.py` uses to decide SCALE / KILL / CONTINUE per arm.
No scipy/numpy dependency — one-time costs add up when you ship many publishers.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Optional

# Normal-approximation one-sided z value at p=0.05.
Z_95_ONE_SIDED = 1.6448536269514722
Z_95_TWO_SIDED = 1.959963984540054


@dataclass
class FunnelObservation:
    """Minimum funnel shape we need to compute a verdict for one arm."""

    source_tag: str
    starts: int = 0
    activated: int = 0  # >=3 msgs
    hooked: int = 0  # >=8 msgs
    paid_users: int = 0
    net_revenue_usd: float = 0.0

    @property
    def cr1_pct(self) -> float:
        return (self.paid_users / self.starts * 100.0) if self.starts > 0 else 0.0

    @property
    def rpv_usd(self) -> float:
        return (self.net_revenue_usd / self.starts) if self.starts > 0 else 0.0

    @property
    def activation_pct(self) -> float:
        return (self.activated / self.starts * 100.0) if self.starts > 0 else 0.0


def wilson_ci(successes: int, trials: int, z: float = Z_95_TWO_SIDED) -> tuple[float, float]:
    """95% Wilson score interval for a proportion. Returns (low, high) in [0,1].

    Beats naive normal approximation for small n or extreme p.
    """
    if trials <= 0:
        return (0.0, 0.0)
    p = successes / trials
    denom = 1 + z**2 / trials
    centre = p + z**2 / (2 * trials)
    margin = z * math.sqrt((p * (1 - p) + z**2 / (4 * trials)) / trials)
    low = max(0.0, (centre - margin) / denom)
    high = min(1.0, (centre + margin) / denom)
    return (low, high)


def two_proportion_z_test(
    successes_a: int, trials_a: int, successes_b: int, trials_b: int
) -> tuple[float, float]:
    """Two-sided two-proportion z-test. Returns (z, p_value).

    H0: p_a == p_b. Positive z means arm A beats arm B.
    Uses pooled proportion for variance (standard textbook formula).
    """
    if trials_a <= 0 or trials_b <= 0:
        return (0.0, 1.0)
    p_a = successes_a / trials_a
    p_b = successes_b / trials_b
    p_pool = (successes_a + successes_b) / (trials_a + trials_b)
    if p_pool <= 0 or p_pool >= 1:
        return (0.0, 1.0)
    se = math.sqrt(p_pool * (1 - p_pool) * (1 / trials_a + 1 / trials_b))
    if se == 0:
        return (0.0, 1.0)
    z = (p_a - p_b) / se
    # Two-sided p-value from standard normal CDF via erf.
    p_value = 2 * (1 - 0.5 * (1 + math.erf(abs(z) / math.sqrt(2))))
    return (z, p_value)


@dataclass
class ArmVerdict:
    source_tag: str
    verdict: str  # "SCALE" | "KILL" | "CONTINUE" | "NO_DATA"
    primary_metric: str
    primary_value: float
    primary_ci_low: float
    primary_ci_high: float
    note: str = ""

    def to_dict(self) -> dict:
        return {
            "source_tag": self.source_tag,
            "verdict": self.verdict,
            "primary_metric": self.primary_metric,
            "primary_value": round(self.primary_value, 4),
            "primary_ci_low": round(self.primary_ci_low, 4),
            "primary_ci_high": round(self.primary_ci_high, 4),
            "note": self.note,
        }


def verdict_for_arm(
    obs: FunnelObservation,
    primary_metric: str,
    success_threshold: float,
    kill_threshold: float,
    kill_min_samples: int = 150,
) -> ArmVerdict:
    """Compare an arm's observed primary metric against the experiment's thresholds + CI."""
    if obs.starts == 0:
        return ArmVerdict(
            source_tag=obs.source_tag,
            verdict="NO_DATA",
            primary_metric=primary_metric,
            primary_value=0.0,
            primary_ci_low=0.0,
            primary_ci_high=0.0,
            note="no starts yet",
        )

    if primary_metric == "cr1_pct":
        value = obs.cr1_pct
        ci_low_frac, ci_high_frac = wilson_ci(obs.paid_users, obs.starts)
        ci_low, ci_high = ci_low_frac * 100.0, ci_high_frac * 100.0
    elif primary_metric == "activation_pct":
        value = obs.activation_pct
        ci_low_frac, ci_high_frac = wilson_ci(obs.activated, obs.starts)
        ci_low, ci_high = ci_low_frac * 100.0, ci_high_frac * 100.0
    elif primary_metric == "rpv_usd":
        value = obs.rpv_usd
        # No native CI for continuous RPV; approximate via Wilson on paid/starts as a proxy spread.
        ci_low_frac, ci_high_frac = wilson_ci(obs.paid_users, obs.starts)
        avg_ticket = (obs.net_revenue_usd / obs.paid_users) if obs.paid_users > 0 else 0.0
        ci_low = ci_low_frac * avg_ticket
        ci_high = ci_high_frac * avg_ticket
    else:
        value = obs.rpv_usd
        ci_low, ci_high = 0.0, 0.0

    if value >= success_threshold and obs.starts >= max(30, kill_min_samples // 3):
        return ArmVerdict(
            source_tag=obs.source_tag,
            verdict="SCALE",
            primary_metric=primary_metric,
            primary_value=value,
            primary_ci_low=ci_low,
            primary_ci_high=ci_high,
            note=f"{primary_metric}={value:.4f} ≥ success {success_threshold}",
        )

    if obs.starts >= kill_min_samples and value <= kill_threshold:
        return ArmVerdict(
            source_tag=obs.source_tag,
            verdict="KILL",
            primary_metric=primary_metric,
            primary_value=value,
            primary_ci_low=ci_low,
            primary_ci_high=ci_high,
            note=f"{primary_metric}={value:.4f} ≤ kill {kill_threshold} after {obs.starts} starts",
        )

    return ArmVerdict(
        source_tag=obs.source_tag,
        verdict="CONTINUE",
        primary_metric=primary_metric,
        primary_value=value,
        primary_ci_low=ci_low,
        primary_ci_high=ci_high,
        note=f"{obs.starts} starts, waiting for success/kill threshold",
    )
