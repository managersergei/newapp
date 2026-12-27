"""
Public App-Store-safe Telegram Showcase channel autopilot.

Purpose:
- Keep SHOWCASE_CHANNEL_ID (set in .env) filled with 3–4 daily Tease posts (SFW/boudoir photo + short dialog
  fragment + inline "Continue in private →" button).
- This channel is the WHITE landing page Telegram Ads / Telega.in / AdsGram / RichAds buy into, and the
  cheap sidecar that carries paid traffic without risking the main bot's Fragment Stars payouts.

Nothing NSFW ever hits this channel — hard rule. The showcase uses Tease/Glamour posters only.

CLI dry-run:
  python -m traffic_infra.publishers.tg_showcase --dry-run --export-queue data/traffic_pack_week1/showcase_queue.json
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import random
import re
from dataclasses import dataclass
from datetime import datetime, time, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from app.bot.native_tg_client import NativeTelegramClient
from app.config import BASE_DIR, DATA_DIR, settings

SHOWCASE_SLOTS_UTC = (time(9, 10), time(14, 10), time(19, 10), time(22, 40))


@dataclass
class ShowcasePost:
    scene_slug: str
    lang: str
    poster_path: str
    caption: str
    deep_url: str
    scheduled_at_utc: str  # ISO 8601
    channel_id: str


POSTER_LOOKUP: Dict[str, str] = {
    "strict_boss_ru": "poster_ru_4_scene_strict_boss_tg.jpg",
    "strict_boss_en": "poster_en_1_scene_strict_boss_shorts.jpg",
    "late_neighbor_ru": "poster_ru_5_scene_late_neighbor_ru.jpg",
    "late_neighbor_en": "poster_en_2_scene_late_neighbor_reels.jpg",
    "midnight_ex_ru": "poster_ru_6_scene_midnight_ex_ru.jpg",
    "midnight_ex_en": "poster_en_3_scene_midnight_ex_reddit.jpg",
}

DIALOG_SNIPPETS: Dict[str, Dict[str, List[str]]] = {
    "strict_boss": {
        "ru": [
            "— «Останься на пять минут. Клянусь, на пять.» *и запирает дверь на ключ*",
            "— «Этот отчёт подождёт до утра. А ты — нет.»",
        ],
        "en": [
            "— \"Stay five minutes. Just five.\" *locks the door anyway*",
            "— \"The report can wait till morning. You can't.\"",
        ],
    },
    "late_neighbor": {
        "ru": [
            "— «У меня опять заело замок. Пусти, замёрзла.» *и тихо входит без тапочек*",
            "— «Ты же не оставишь меня одну в коридоре?»",
        ],
        "en": [
            "— \"The lock is jammed again. Let me in, I'm freezing.\" *walks in barefoot*",
            "— \"You're not gonna leave me out here, right?\"",
        ],
    },
    "midnight_ex": {
        "ru": [
            "— «Три часа ночи. Если я приеду, откроешь?»",
            "— «Я удалила все приложения, кроме этого. Именно чтобы написать тебе.»",
        ],
        "en": [
            "— \"It's 3 a.m. If I show up, will you open the door?\"",
            "— \"I deleted every app except this one. Just to text you.\"",
        ],
    },
}


def _deep_url(scene_slug: str) -> str:
    bot = settings.bot_username
    return f"https://t.me/{bot}?start=scene_{scene_slug}_showcase"


def _channel_id() -> str:
    return os.environ.get("SHOWCASE_CHANNEL_ID", "@velvetpulse_showcase")


def build_week_queue(start_utc: Optional[datetime] = None, days: int = 7) -> List[ShowcasePost]:
    """Round-robins through scenes and language combos filling the 4 daily slots with unique posters."""
    start = start_utc or datetime.now(timezone.utc)
    start = datetime(start.year, start.month, start.day, tzinfo=timezone.utc)
    channel = _channel_id()
    combos = list(POSTER_LOOKUP.keys())  # 6 scene_lang combos
    random.seed(42)  # deterministic shuffling for reproducible week packs
    random.shuffle(combos)
    queue: List[ShowcasePost] = []
    idx = 0
    for day in range(days):
        for slot in SHOWCASE_SLOTS_UTC:
            combo = combos[idx % len(combos)]
            idx += 1
            scene_slug, lang = combo.rsplit("_", 1)
            poster_file = POSTER_LOOKUP[combo]
            poster_path = DATA_DIR / "promo" / poster_file
            snippets = DIALOG_SNIPPETS[scene_slug][lang]
            snippet = snippets[idx % len(snippets)]
            deep = _deep_url(scene_slug)
            cta = (
                "Продолжить наедине →" if lang == "ru" else "Continue in private →"
            )
            caption = f"{snippet}\n\n{cta}\n{deep}"
            scheduled = datetime.combine(start + timedelta(days=day), slot, tzinfo=timezone.utc)
            queue.append(
                ShowcasePost(
                    scene_slug=scene_slug,
                    lang=lang,
                    poster_path=str(poster_path),
                    caption=caption,
                    deep_url=deep,
                    scheduled_at_utc=scheduled.isoformat(),
                    channel_id=channel,
                )
            )
    return queue


async def dispatch_due_posts(
    queue: List[ShowcasePost],
    client: Optional[NativeTelegramClient] = None,
    now_utc: Optional[datetime] = None,
) -> List[ShowcasePost]:
    """Posts every item whose scheduled_at_utc is <= now. Returns the ones dispatched."""
    now = now_utc or datetime.now(timezone.utc)
    owned_client = False
    if client is None:
        client = NativeTelegramClient()
        owned_client = True
    dispatched: List[ShowcasePost] = []
    try:
        for post in queue:
            scheduled = datetime.fromisoformat(post.scheduled_at_utc)
            if scheduled > now:
                continue
            kb = {
                "inline_keyboard": [
                    [
                        {
                            "text": "Продолжить наедине →" if post.lang == "ru" else "Continue in private →",
                            "url": post.deep_url,
                        }
                    ]
                ]
            }
            try:
                await client.send_photo_file(
                    chat_id=int(post.channel_id) if post.channel_id.lstrip("-").isdigit() else post.channel_id,
                    photo_path=post.poster_path,
                    caption=_sanitize_caption(post.caption),
                    reply_markup=kb,
                )
                dispatched.append(post)
            except Exception:  # pragma: no cover
                continue
    finally:
        if owned_client:
            await client.close()
    return dispatched


def _sanitize_caption(caption: str) -> str:
    """Strip anything beyond Telegram's 1024-char caption cap; keep the deep URL intact."""
    if len(caption) <= 1024:
        return caption
    return caption[:1020].rstrip() + " …"


def export_queue(queue: List[ShowcasePost], out_path: Path) -> Path:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    data = [
        {
            "scene_slug": p.scene_slug,
            "lang": p.lang,
            "poster_path": p.poster_path,
            "caption": p.caption,
            "deep_url": p.deep_url,
            "scheduled_at_utc": p.scheduled_at_utc,
            "channel_id": p.channel_id,
        }
        for p in queue
    ]
    out_path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return out_path


def _cli() -> None:
    p = argparse.ArgumentParser(description="VelvetPulse showcase channel autopilot")
    p.add_argument("--days", type=int, default=7)
    p.add_argument("--dry-run", action="store_true", help="Build the queue but don't post")
    p.add_argument("--export-queue", type=Path, default=None)
    args = p.parse_args()
    queue = build_week_queue(days=args.days)
    if args.export_queue:
        export_queue(queue, args.export_queue)
    if args.dry_run:
        print(f"Showcase queue: {len(queue)} posts over {args.days} day(s); channel={_channel_id()}")
        for post in queue[:6]:
            print(f"  · {post.scheduled_at_utc}  [{post.lang}]  {post.scene_slug}")
        if len(queue) > 6:
            print(f"  … +{len(queue) - 6} more")
        return
    dispatched = asyncio.run(dispatch_due_posts(queue))
    print(f"Posted {len(dispatched)}/{len(queue)} showcase items.")


if __name__ == "__main__":
    _cli()
