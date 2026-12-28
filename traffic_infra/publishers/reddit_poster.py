"""
Reddit poster — dry-run + export-queue only in this build; attaches `partner<id>` and `utm_source=reddit`
to every deep link so attribution lands in app.bot.deeplink.parse_start_arg.

By default produces a plan (JSON) of posts to make across approved subreddit buckets, cadence 1 post per
subreddit per day. You take the plan into your Reddit client (praw or https://old.reddit.com) and submit.

Subreddit targeting cheat-sheet (manual approval before you use any; some are NSFW-only):
  r/AICompanion, r/replika, r/ChaiAI, r/janitorai_official, r/AICharacterAI, r/aidungeon, r/AIRelationships,
  r/NSFW_AI (NSFW), r/AIgirlfriend (NSFW), r/BecauseImReddit, r/AdultStories, etc.

Rules:
- 1 post per subreddit per 24h (anti-ban discipline)
- Rotate headline variants to avoid near-duplicate detection
- NEVER paste t.me directly — always the prelander URL (prelander then redirects)

CLI:
  python -m traffic_infra.publishers.reddit_poster --out data/traffic_pack_week1/reddit_plan.json
"""
from __future__ import annotations

import argparse
import json
import random
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Dict, List, Optional

from app.config import DATA_DIR, settings

DEFAULT_PRELANDER_BASE = "https://velvetpulse.app/v"

APPROVED_SUBREDDITS = (
    "AICompanion",
    "replika",
    "ChaiAI",
    "AICharacterAI",
    "aidungeon",
    "AIRelationships",
    # Below need a NSFW-opt-in content policy on your account:
    "NSFW_AI",
    "AIgirlfriend",
    "AdultStories",
)

# A/B copy pools per scene × lang × style. Two styles: `first_person` (immersion lede) and
# `question_hook` (curious-community lede). Each has 3 variants. The plan builder stable-selects
# via scene × day × style to avoid flooding one sub with twin headlines.
HEADLINE_VARIANTS_RU: Dict[str, Dict[str, List[str]]] = {
    "strict_boss": {
        "first_person": [
            "Поговорил с ИИ-начальницей в Telegram в 2 часа ночи. 10/10",
            "Нашёл бота, у которого девушка помнит всё что ты ей говорил",
            "Строгая секретарша в TG, которая запирает дверь после 6 вечера",
        ],
        "question_hook": [
            "Кто-нибудь ещё пробовал AI-начальницу в Telegram, которая реально помнит?",
            "Как думаете, бот-начальница в ТГ переигрывает Candy.ai или Kindroid?",
            "Подскажите, есть ли AI-companion, где героиня ведёт себя как живая строгая руководительница?",
        ],
    },
    "late_neighbor": {
        "first_person": [
            "Соседка из AI-Telegram-бота звонит в 2 ночи. Сюжет такой…",
            "У меня новый сосед — и это AI-бот в Telegram. Залипаю",
            "Бот с соседкой в TG, которая ведёт себя как живая. Прикладываю скрин",
        ],
        "question_hook": [
            "Кто находил AI-companion с нормальным «соседским» сценарием, а не корпоративными шаблонами?",
            "Пробовал кто-нибудь TG-бота с AI-соседкой? Насколько живо?",
            "Есть ли AI, который держит ролёвку «ночной сосед» без цензуры?",
        ],
    },
    "midnight_ex": {
        "first_person": [
            "AI-«бывшая» в Telegram написала мне в 3 ночи. Я не могу спать",
            "Нашёл бота, который разыгрывает ночные звонки от бывшей",
            "AI-бот, где девушка ведёт себя как твоя бывшая. Жуткое чувство",
        ],
        "question_hook": [
            "Кто-нибудь пробовал «ночные звонки от бывшей» на AI-боте? Жутко реалистично?",
            "Какой AI-companion лучше всего разыгрывает эмоциональные ночные сцены?",
            "Нашли хотя бы одного бота, где память реально не теряется между сессиями?",
        ],
    },
}
HEADLINE_VARIANTS_EN: Dict[str, Dict[str, List[str]]] = {
    "strict_boss": {
        "first_person": [
            "Got into a late-night roleplay with a 'boss' AI in Telegram. 10/10",
            "Found a Telegram bot where the girl actually remembers every detail",
            "Telegram AI-companion where the boss locks the office after 6pm",
        ],
        "question_hook": [
            "Anyone actually tried a Telegram AI bot that holds memory across sessions?",
            "Which AI companion handles the 'strict boss' trope without breaking character?",
            "Is there a Telegram AI companion that beats Candy.ai on persistent memory?",
        ],
    },
    "late_neighbor": {
        "first_person": [
            "A 'neighbor' AI in Telegram calls me at 2am. The plot is insane",
            "My new neighbor is a Telegram AI bot. I'm hooked",
            "Telegram AI girlfriend scenario — neighbor comes over barefoot",
        ],
        "question_hook": [
            "Has anyone found an AI companion that nails the 'neighbor comes over' trope?",
            "What's the best Telegram AI companion for late-night slice-of-life roleplay?",
            "Anyone tested an AI bot with actual scene continuity on the neighbor archetype?",
        ],
    },
    "midnight_ex": {
        "first_person": [
            "An AI 'ex' texted me at 3am in Telegram. I can't sleep",
            "Found a bot that plays out midnight ex scenarios",
            "Telegram AI bot where the girl behaves like your ex — uncanny",
        ],
        "question_hook": [
            "Anyone tried a Telegram AI bot that roleplays midnight-ex scenarios convincingly?",
            "What's the best AI companion for emotionally charged late-night conversations?",
            "Which AI companion actually keeps memory of your first conversation two weeks later?",
        ],
    },
}
HEADLINE_STYLES = ("first_person", "question_hook")


@dataclass
class RedditPost:
    subreddit: str
    title: str
    body: str
    nsfw: bool
    scheduled_at_utc: str
    prelander_url: str
    scene_slug: str
    lang: str
    style: str  # "first_person" | "question_hook" — A/B copy bucket


def _prelander_url(scene_slug: str, lang: str, partner_id: Optional[int] = None) -> str:
    base = f"{DEFAULT_PRELANDER_BASE}/{scene_slug}/{lang}/?utm_source=reddit"
    if partner_id and partner_id > 0:
        base += f"&partner={partner_id}"
    return base


def build_reddit_plan(
    days: int = 7,
    start_utc: Optional[datetime] = None,
    partner_id: Optional[int] = None,
    langs: tuple = ("ru", "en"),
) -> List[RedditPost]:
    start = start_utc or datetime.now(timezone.utc)
    start = datetime(start.year, start.month, start.day, 18, 0, tzinfo=timezone.utc)  # 18:00 UTC peak slot
    random.seed(1337)
    posts: List[RedditPost] = []
    scene_cycle = ["strict_boss", "late_neighbor", "midnight_ex"]
    for day in range(days):
        day_scene = scene_cycle[day % 3]
        # A/B style alternates per day so neither bucket starves out early-week momentum.
        day_style = HEADLINE_STYLES[day % len(HEADLINE_STYLES)]
        for lang in langs:
            titles = (
                HEADLINE_VARIANTS_RU[day_scene][day_style]
                if lang == "ru"
                else HEADLINE_VARIANTS_EN[day_scene][day_style]
            )
            for subreddit in APPROVED_SUBREDDITS:
                nsfw = subreddit in {"NSFW_AI", "AIgirlfriend", "AdultStories"}
                if lang == "ru" and not nsfw:
                    # For RU, we only post NSFW sub on first attempt to avoid moderation friction.
                    continue
                # Rotate within the 3 variants per sub so no single sub sees the same headline twice.
                headline = titles[(hash(subreddit) + day) % len(titles)]
                prelander = _prelander_url(day_scene, lang, partner_id=partner_id)
                body = (
                    f"Если кто-то искал нормальный adult AI-companion в TG — вот.\n\n"
                    f"Личка 1-на-1, помнит тебя, пишет голосовые.\n\n{prelander}"
                    if lang == "ru"
                    else f"If anyone's been looking for a legit adult AI companion in Telegram — here.\n\n"
                    f"1-on-1 DMs, remembers you across sessions, sends voice notes.\n\n{prelander}"
                )
                scheduled = start + timedelta(days=day)
                posts.append(
                    RedditPost(
                        subreddit=subreddit,
                        title=headline,
                        body=body,
                        nsfw=nsfw,
                        scheduled_at_utc=scheduled.isoformat(),
                        prelander_url=prelander,
                        scene_slug=day_scene,
                        lang=lang,
                        style=day_style,
                    )
                )
    return posts


def export_plan(plan: List[RedditPost], out_path: Path) -> Path:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    data = [
        {
            "subreddit": p.subreddit,
            "title": p.title,
            "body": p.body,
            "nsfw": p.nsfw,
            "scheduled_at_utc": p.scheduled_at_utc,
            "prelander_url": p.prelander_url,
            "scene_slug": p.scene_slug,
            "lang": p.lang,
            "style": p.style,
        }
        for p in plan
    ]
    out_path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return out_path


def _cli() -> None:
    p = argparse.ArgumentParser(description="Reddit posting plan builder (dry-run only)")
    p.add_argument("--days", type=int, default=7)
    p.add_argument("--partner", type=int, default=0)
    p.add_argument("--out", type=Path, default=DATA_DIR / "traffic_pack_week1" / "reddit_plan.json")
    args = p.parse_args()
    plan = build_reddit_plan(days=args.days, partner_id=args.partner if args.partner > 0 else None)
    export_plan(plan, args.out)
    print(f"Reddit plan: {len(plan)} posts → {args.out}")


if __name__ == "__main__":
    _cli()
