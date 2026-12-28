"""Background orchestrator that keeps every growth subsystem running.

Design goals:
- single asyncio task, started from FastAPI's lifespan;
- every subsystem has its own period and a last-run marker in DB, so the loop
  survives a restart without double-running anything within the period;
- any crash in one subsystem never stops the others;
- fully autonomous without external keys — radar falls back to the demo pack,
  harvest falls back to the curated weekend, TG publisher stays in dry-run.
"""
from __future__ import annotations

import asyncio
import logging
import time
from dataclasses import dataclass, field
from typing import Any, Callable, Optional

from app.collectors.afisha_harvester import harvest_cities, harvest_city_events_with_report
from app.collectors.intent_radar import INTENT_HOT_THRESHOLD, scan_sources
from app.collectors.organizer_b2b import generate_b2b_organizer_kits
from app.common import normalize_city
from app.config import settings
from app.db import (
    AUTOPILOT_SUBSYSTEMS,
    autopilot_last_run,
    farm_queue_stats,
    record_autopilot_run,
    reset_stale_farm_tasks,
)
from app.funnels.bought_accounts_packs import generate_bought_account_traffic_packs
from app.funnels.creative_studio import generate_weekend_digest_stories


logger = logging.getLogger("connectica.autopilot")

AUTOPILOT_LOOP_SECONDS = 60  # inner heartbeat; subsystems fire by their own clock
DEFAULT_PERIODS_MINUTES: dict[str, int] = {
    "harvest": 180,
    "intent_radar": 120,
    "creatives": 720,
    "b2b_kits": 1440,
    "bought_packs": 1440,
    "publisher_tg": 1440,
    "notifier": 1440,
}


@dataclass
class AutopilotConfig:
    """Timings and target cities read once from `settings`.

    Every period is in minutes and can be set to 0 to disable that subsystem.
    `cities` drives which cities the city-scoped subsystems loop over.
    """

    cities: list[str] = field(default_factory=list)
    harvest_minutes: int = DEFAULT_PERIODS_MINUTES["harvest"]
    intent_radar_minutes: int = DEFAULT_PERIODS_MINUTES["intent_radar"]
    creatives_minutes: int = DEFAULT_PERIODS_MINUTES["creatives"]
    b2b_kits_minutes: int = DEFAULT_PERIODS_MINUTES["b2b_kits"]
    bought_packs_minutes: int = DEFAULT_PERIODS_MINUTES["bought_packs"]
    publisher_tg_minutes: int = DEFAULT_PERIODS_MINUTES["publisher_tg"]
    notifier_minutes: int = DEFAULT_PERIODS_MINUTES["notifier"]
    intent_scan_mode: str = "demo_or_live"
    stale_task_seconds: int = 1800

    def period_for(self, subsystem: str) -> int:
        return {
            "harvest": self.harvest_minutes,
            "intent_radar": self.intent_radar_minutes,
            "creatives": self.creatives_minutes,
            "b2b_kits": self.b2b_kits_minutes,
            "bought_packs": self.bought_packs_minutes,
            "publisher_tg": self.publisher_tg_minutes,
            "notifier": self.notifier_minutes,
        }[subsystem]


def build_default_config() -> AutopilotConfig:
    """Config straight from `.env`; if a value is empty, a sane default is used."""
    cities = [city for city in harvest_cities() if city]
    return AutopilotConfig(
        cities=cities,
        harvest_minutes=_minutes("AUTOPILOT_HARVEST_MINUTES", DEFAULT_PERIODS_MINUTES["harvest"]),
        intent_radar_minutes=_minutes(
            "AUTOPILOT_INTENT_MINUTES", DEFAULT_PERIODS_MINUTES["intent_radar"]
        ),
        creatives_minutes=_minutes(
            "AUTOPILOT_CREATIVES_MINUTES", DEFAULT_PERIODS_MINUTES["creatives"]
        ),
        b2b_kits_minutes=_minutes("AUTOPILOT_B2B_MINUTES", DEFAULT_PERIODS_MINUTES["b2b_kits"]),
        bought_packs_minutes=_minutes(
            "AUTOPILOT_PACKS_MINUTES", DEFAULT_PERIODS_MINUTES["bought_packs"]
        ),
        publisher_tg_minutes=_minutes(
            "AUTOPILOT_PUBLISHER_MINUTES", DEFAULT_PERIODS_MINUTES["publisher_tg"]
        ),
        notifier_minutes=_minutes(
            "AUTOPILOT_NOTIFIER_MINUTES", DEFAULT_PERIODS_MINUTES["notifier"]
        ),
        intent_scan_mode=getattr(settings, "AUTOPILOT_INTENT_MODE", "demo_or_live") or "demo_or_live",
    )


def _minutes(name: str, fallback: int) -> int:
    value = getattr(settings, name, None)
    try:
        return int(value) if value not in (None, "") else fallback
    except (TypeError, ValueError):
        return fallback


# ----------------------------------------------------------------------------
# Subsystem runners
# ----------------------------------------------------------------------------

async def _run_harvest_for(city: str) -> dict[str, Any]:
    result = await harvest_city_events_with_report(city, limit=30)
    return {
        "city": city,
        "events": len(result["events"]),
        "used_fallback": result["used_fallback"],
        "stats": result["stats"],
    }


async def _run_radar_for(city: str, mode: str) -> dict[str, Any]:
    leads = await scan_sources(city=city, mode=mode)
    hot = [lead for lead in leads if lead["intent_score"] >= INTENT_HOT_THRESHOLD]
    return {
        "city": city,
        "leads": len(leads),
        "hot": len(hot),
        "stored": sum(1 for lead in hot if lead.get("id")),
    }


async def _run_creatives_for(city: str) -> dict[str, Any]:
    stories = await generate_weekend_digest_stories(city, variants=4)
    return {"city": city, "stories": len(stories), "dhashes": [s["dhash_hex"] for s in stories]}


async def _run_b2b_for(city: str) -> dict[str, Any]:
    kits = await generate_b2b_organizer_kits(city, limit=10)
    return {"city": city, "kits": len(kits)}


async def _run_packs_for(city: str) -> dict[str, Any]:
    packs = await generate_bought_account_traffic_packs(city, count=8)
    # Enqueue a farm task for every pack, so the external farm can pull them.
    from app.autopilot.account_farm import enqueue_tasks_for_packs

    tasks_created = await enqueue_tasks_for_packs(packs)
    return {"city": city, "packs": len(packs), "farm_tasks_enqueued": tasks_created}


async def _run_publisher() -> dict[str, Any]:
    from app.autopilot.publisher_tg import publish_weekly_digest

    return await publish_weekly_digest()


async def _run_notifier() -> dict[str, Any]:
    from app.autopilot.notifier import send_daily_owner_digest

    return await send_daily_owner_digest()


# ----------------------------------------------------------------------------
# One-shot API (used by /api/autopilot/trigger and by run_once)
# ----------------------------------------------------------------------------

async def _run_subsystem(subsystem: str, config: AutopilotConfig) -> dict[str, Any]:
    """Run one subsystem once; wraps every call so the scheduler cannot crash."""
    started = int(time.time())
    details: dict[str, Any] = {}
    status = "ok"
    try:
        if subsystem == "harvest":
            details["cities"] = [await _run_harvest_for(city) for city in config.cities]
        elif subsystem == "intent_radar":
            details["cities"] = [
                await _run_radar_for(city, config.intent_scan_mode) for city in config.cities
            ]
        elif subsystem == "creatives":
            details["cities"] = [await _run_creatives_for(city) for city in config.cities]
        elif subsystem == "b2b_kits":
            details["cities"] = [await _run_b2b_for(city) for city in config.cities]
        elif subsystem == "bought_packs":
            details["cities"] = [await _run_packs_for(city) for city in config.cities]
        elif subsystem == "publisher_tg":
            details = await _run_publisher()
        elif subsystem == "notifier":
            details = await _run_notifier()
        else:
            raise ValueError(f"Unknown subsystem: {subsystem!r}")
    except Exception as exc:  # noqa: BLE001 - scheduler must never die on a subsystem
        logger.exception("Autopilot subsystem %s crashed", subsystem)
        status = "failed"
        details["error"] = f"{type(exc).__name__}: {exc}"
    finished = int(time.time())
    summary = _summarize(subsystem, details)
    await record_autopilot_run(
        subsystem=subsystem,
        status=status,
        started_at=started,
        finished_at=finished,
        summary=summary,
        detail=details,
        city=None,
    )
    return {"subsystem": subsystem, "status": status, "summary": summary, "detail": details,
            "duration_seconds": finished - started}


def _summarize(subsystem: str, details: dict[str, Any]) -> str:
    if "error" in details:
        return f"{subsystem} failed: {details['error']}"
    if subsystem == "harvest":
        total = sum(city.get("events", 0) for city in details.get("cities", []))
        return f"комнат собрано: {total} в {len(details.get('cities') or [])} городах"
    if subsystem == "intent_radar":
        total = sum(city.get("leads", 0) for city in details.get("cities", []))
        hot = sum(city.get("hot", 0) for city in details.get("cities", []))
        return f"сигналов: {total}, горячих: {hot}"
    if subsystem == "creatives":
        total = sum(city.get("stories", 0) for city in details.get("cities", []))
        return f"сторис-афиш: {total}"
    if subsystem == "b2b_kits":
        total = sum(city.get("kits", 0) for city in details.get("cities", []))
        return f"комплектов организаторам: {total}"
    if subsystem == "bought_packs":
        total = sum(city.get("packs", 0) for city in details.get("cities", []))
        tasks = sum(city.get("farm_tasks_enqueued", 0) for city in details.get("cities", []))
        return f"паков: {total}, задач в ферму: {tasks}"
    if subsystem == "publisher_tg":
        return str(details.get("summary") or "publisher ok")
    if subsystem == "notifier":
        return str(details.get("summary") or "notifier ok")
    return "ok"


async def run_once(subsystem: str, config: Optional[AutopilotConfig] = None) -> dict[str, Any]:
    """Manual trigger for a single subsystem (used by the control panel)."""
    if subsystem not in AUTOPILOT_SUBSYSTEMS:
        raise ValueError(f"Unknown subsystem {subsystem!r}")
    config = config or build_default_config()
    return await _run_subsystem(subsystem, config)


# ----------------------------------------------------------------------------
# Scheduler
# ----------------------------------------------------------------------------

class AutopilotScheduler:
    """Owns the asyncio task; call `.start()` in lifespan, `.stop()` to shut down."""

    def __init__(self, config: Optional[AutopilotConfig] = None) -> None:
        self.config = config or build_default_config()
        self._task: Optional[asyncio.Task[None]] = None
        self._stop = asyncio.Event()

    def start(self) -> None:
        if self._task is None or self._task.done():
            self._stop.clear()
            self._task = asyncio.create_task(self._loop(), name="connectica-autopilot")
            logger.info("Autopilot scheduler started: cities=%s", self.config.cities)

    async def stop(self) -> None:
        self._stop.set()
        if self._task is None:
            return
        self._task.cancel()
        from contextlib import suppress

        with suppress(asyncio.CancelledError):
            await self._task

    async def _due(self, subsystem: str) -> bool:
        period = self.config.period_for(subsystem)
        if period <= 0:
            return False
        last = await autopilot_last_run(subsystem)
        if last is None:
            return True
        return int(time.time()) - int(last["started_at"]) >= period * 60

    async def _loop(self) -> None:
        # Small warm-up delay so the HTTP server comes up first.
        await asyncio.sleep(3)
        while not self._stop.is_set():
            try:
                for subsystem in (
                    "harvest",
                    "intent_radar",
                    "creatives",
                    "b2b_kits",
                    "bought_packs",
                    "publisher_tg",
                    "notifier",
                ):
                    if await self._due(subsystem):
                        await _run_subsystem(subsystem, self.config)
                # Cleanup: farm tasks picked up by workers that never reported back.
                try:
                    recovered = await reset_stale_farm_tasks(self.config.stale_task_seconds)
                    if recovered:
                        logger.info("Autopilot reclaimed %s stale farm tasks", recovered)
                except Exception:  # noqa: BLE001
                    logger.exception("Stale farm task cleanup failed")
            except Exception:  # noqa: BLE001 - the outer loop must never die
                logger.exception("Autopilot loop iteration failed")
            try:
                await asyncio.wait_for(self._stop.wait(), timeout=AUTOPILOT_LOOP_SECONDS)
            except asyncio.TimeoutError:
                continue


async def autopilot_status(config: Optional[AutopilotConfig] = None) -> dict[str, Any]:
    """Snapshot of every subsystem for the control panel."""
    config = config or build_default_config()
    status: list[dict[str, Any]] = []
    for subsystem in AUTOPILOT_SUBSYSTEMS:
        last = await autopilot_last_run(subsystem)
        status.append(
            {
                "subsystem": subsystem,
                "period_minutes": config.period_for(subsystem),
                "last_run": last,
            }
        )
    return {
        "cities": config.cities,
        "intent_scan_mode": config.intent_scan_mode,
        "subsystems": status,
        "farm_queue": await farm_queue_stats(),
    }
