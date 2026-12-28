"""Farm task queue: packs become atomic actions for the anti-detect browser.

The engine does not log into dating apps or VK on its own. It writes rows into
`farm_tasks` describing concrete, self-contained actions — upload a bio, send
an opener, post a story — together with every asset needed. An external
automation (Dolphin Anty profiles, Playwright scripts, ChatBot operators) pulls
those tasks via `pull_farm_tasks`, executes them in its own environment with
its own session cookies, and reports back through `complete_farm_task`.

Three separations matter here:
- Storage of credentials is never in this engine's code or database; the farm
  side holds its own logins per profile.
- Tasks are action-level, not script-level: one action = one task.
- A task carries the full public creative URL (served from /creatives_static),
  so the farm needs no filesystem access to this server.
"""
from __future__ import annotations

import logging
from typing import Any, Iterable

from app.common import bot_username, public_base_url, storage_url
from app.config import settings
from app.db import (
    FARM_TASK_ACTIONS,
    enqueue_farm_task,
    farm_queue_stats,
    list_farm_tasks,
    pull_farm_tasks as db_pull_farm_tasks,
    complete_farm_task,
)


logger = logging.getLogger("connectica.farm")

# Channel -> ordered list of actions produced from one pack. Order matters:
# dating apps need the bio before the opener, Avito wants the post before the
# chat reply, Threads/Shorts goes bio -> story -> CTA chain.
_CHANNEL_ACTIONS: dict[str, tuple[str, ...]] = {
    "dating_apps": ("post_profile_bio", "post_story_creative", "send_opener", "handoff_to_telegram"),
    "avito_leisure": ("post_profile_bio", "send_opener", "handoff_to_telegram"),
    "tg_city_comments": ("post_city_comment", "handoff_to_telegram"),
    "threads_shorts_storytelling": ("post_profile_bio", "post_threads_chain", "post_story_creative"),
}


def _asset_url(pack: dict[str, Any]) -> str:
    """Public URL of the creative; falls back to the server path when needed."""
    url = pack.get("creative_url") or storage_url(pack.get("creative_path"))
    if url and url.startswith("/"):
        return public_base_url().rstrip("/") + url
    return url or ""


def _payload_for_action(action: str, pack: dict[str, Any]) -> dict[str, Any]:
    """Build a self-contained payload for one farm action.

    Everything the worker needs is in here: text, creative URL, handoff hint.
    No raw server paths and no secrets.
    """
    creative = _asset_url(pack)
    common = {
        "pack_id": pack.get("id"),
        "event_slug": pack.get("event_slug"),
        "event_title": pack.get("event_title"),
        "persona": {
            "gender": pack.get("persona_gender"),
            "name": pack.get("persona_name") or "",
        },
        "creative_url": creative,
        "phash_hex": pack.get("phash_hex"),
        "bot_handle": bot_username(),
    }
    if action == "post_profile_bio":
        return {**common, "bio": pack.get("profile_bio", "")}
    if action == "post_story_creative":
        return {**common, "caption": pack.get("profile_bio", "")[:220]}
    if action == "send_opener":
        return {**common, "opener": pack.get("opener_script", "")}
    if action == "handoff_to_telegram":
        return {**common, "handoff": pack.get("handoff_script", "")}
    if action == "post_city_comment":
        return {**common, "comment": pack.get("opener_script", ""),
                "handoff_followup": pack.get("handoff_script", "")}
    if action == "post_threads_chain":
        # opener_script для threads уже содержит 4 поста разделёнными двумя \n.
        chain = [part.strip() for part in pack.get("opener_script", "").split("\n\n") if part.strip()]
        return {**common, "chain": chain, "handoff_followup": pack.get("handoff_script", "")}
    raise ValueError(f"Unknown farm action: {action!r}")


async def enqueue_tasks_for_pack(pack: dict[str, Any]) -> list[int]:
    """Create one task per action in the pack's channel. Returns new task ids."""
    channel = str(pack.get("channel") or "")
    actions = _CHANNEL_ACTIONS.get(channel)
    if not actions:
        raise ValueError(f"Unknown pack channel {channel!r}")
    task_ids: list[int] = []
    for action in actions:
        if action not in FARM_TASK_ACTIONS:
            raise ValueError(f"Action {action!r} is not whitelisted in db.FARM_TASK_ACTIONS")
        task_ids.append(
            await enqueue_farm_task(
                {
                    "pack_id": pack.get("id"),
                    "channel": channel,
                    "action": action,
                    "city": pack.get("city") or settings.CONNECTICA_DEFAULT_CITY,
                    "event_slug": pack.get("event_slug"),
                    "persona_gender": pack.get("persona_gender"),
                    "profile_hint": f"{channel}:{pack.get('persona_gender','x')}:{pack.get('city','msk')}",
                    "payload": _payload_for_action(action, pack),
                }
            )
        )
    return task_ids


async def enqueue_tasks_for_packs(packs: Iterable[dict[str, Any]]) -> int:
    """Enqueue tasks for every pack. Returns the total number of tasks created."""
    total = 0
    for pack in packs:
        try:
            ids = await enqueue_tasks_for_pack(pack)
        except ValueError as exc:
            logger.warning("Skipping pack %s: %s", pack.get("id"), exc)
            continue
        total += len(ids)
    return total


# Re-export so main.py can import everything from one place.
pull_farm_tasks = db_pull_farm_tasks
complete_task = complete_farm_task
queue_stats = farm_queue_stats
list_tasks = list_farm_tasks

__all__ = [
    "enqueue_tasks_for_pack",
    "enqueue_tasks_for_packs",
    "pull_farm_tasks",
    "complete_task",
    "queue_stats",
    "list_tasks",
]
