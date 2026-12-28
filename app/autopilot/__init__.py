"""Connectica autopilot: autonomous traffic & content loop.

The autopilot keeps the whole engine running without an operator:
- harvests event afisha for every configured city on a schedule,
- scans public surfaces for intent signals and persists hot leads,
- regenerates stories, B2B posters and bought-account packs,
- enqueues farm tasks for the external anti-detect browser,
- publishes digests to the brand Telegram channel (if a token is set),
- pings the owner once a day with what happened.

With an empty `.env` the autopilot still runs end-to-end in dry-run mode:
afisha is harvested offline, the radar reads the demo pack, and the TG
publisher only records what it would have sent. The moment keys are filled,
the same code path starts touching the outside world.
"""
from __future__ import annotations

from app.autopilot.scheduler import (
    AutopilotConfig,
    AutopilotScheduler,
    AUTOPILOT_LOOP_SECONDS,
    build_default_config,
    run_once,
)

__all__ = [
    "AutopilotConfig",
    "AutopilotScheduler",
    "AUTOPILOT_LOOP_SECONDS",
    "build_default_config",
    "run_once",
]
