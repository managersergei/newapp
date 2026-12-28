"""Discord outreach — self-promo channel + community-value DM pack.

Reads `traffic_infra/research/discord_servers_shortlist.yaml`. Produces per-server posting
template (self-promo channel only, cadence respected) + a safe community-value DM template.

CLI:
  python -m traffic_infra.publishers.discord_outreach --partner 1 --out data/traffic_pack_week1/discord_outreach.json
"""
from __future__ import annotations

import argparse
import json
from dataclasses import dataclass, asdict
from pathlib import Path
from typing import List, Optional

import yaml

from app.config import BASE_DIR, DATA_DIR, settings

SERVERS_PATH = BASE_DIR / "traffic_infra" / "research" / "discord_servers_shortlist.yaml"
DEFAULT_PRELANDER_BASE = "https://velvetpulse.app/v"

SELFPROMO_EN = """\
**VelvetPulse (21+)** — Telegram-native AI companion with persistent memory, mood states \
and private vault. I built it after hitting Candy.ai + Kindroid walls on memory depth.

Free start · 99-Star tripwire for the first upgrade · 35% lifetime RevShare if you want \
to carry a partner link.

Prelander (don't paste t.me direct in TikTok/Reels): {prelander_url}
Direct Telegram link (desktop/mobile): {deep_link}

Happy to answer questions in-thread.
"""
SELFPROMO_RU = """\
**VelvetPulse (21+)** — AI-companion в Telegram с настоящей памятью, живым настроением и \
Private Vault. Делал его после того, как Candy.ai и Kindroid уткнулись в потолок по памяти.

Бесплатный старт · tripwire 99 Stars на первую покупку · 35% lifetime RevShare для партнёров.

Прелендер (t.me в ТикТоке/Reels не прокатит — используй его): {prelander_url}
Прямая ссылка в Telegram: {deep_link}

Отвечаю на вопросы в треде.
"""


@dataclass
class DiscordPost:
    server: str
    channel: str
    lang: str
    post_text: str
    deep_link: str
    prelander_url: str
    allowed_cadence_hours: int


def _links(scene_slug: str, source_tag: str, lang: str, partner_id: int):
    bot = settings.bot_username
    deep = f"https://t.me/{bot}?start=scene_{scene_slug}_{source_tag}_partner{partner_id}"
    url = f"{DEFAULT_PRELANDER_BASE}/{scene_slug}/{lang}/?utm_source={source_tag}&partner={partner_id}"
    return deep, url


def build_posts(partner_id: int = 1) -> List[DiscordPost]:
    if not SERVERS_PATH.exists():
        return []
    data = yaml.safe_load(SERVERS_PATH.read_text(encoding="utf-8")) or {}
    out: List[DiscordPost] = []
    for row in data.get("servers") or []:
        server = str(row["server"])
        channel = str(row.get("channel", "#self-promo"))
        lang = str(row.get("lang", "en"))
        scene = str(row.get("scene_slug", "strict_boss"))
        cadence = int(row.get("allowed_cadence_hours", 72))
        source_tag = f"discord_{server.lower().replace(' ', '_')[:30]}"
        deep, url = _links(scene, source_tag, lang, partner_id)
        tpl = SELFPROMO_RU if lang == "ru" else SELFPROMO_EN
        text = tpl.format(prelander_url=url, deep_link=deep)
        out.append(
            DiscordPost(
                server=server,
                channel=channel,
                lang=lang,
                post_text=text,
                deep_link=deep,
                prelander_url=url,
                allowed_cadence_hours=cadence,
            )
        )
    return out


def export_posts(posts: List[DiscordPost], out_path: Path) -> Path:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(
        json.dumps([asdict(p) for p in posts], ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return out_path


def _cli() -> None:
    parser = argparse.ArgumentParser(description="Discord outreach pack")
    parser.add_argument("--partner", type=int, default=1)
    parser.add_argument("--out", type=Path, default=DATA_DIR / "traffic_pack_week1" / "discord_outreach.json")
    args = parser.parse_args()
    posts = build_posts(partner_id=args.partner)
    export_posts(posts, args.out)
    print(f"Discord outreach: {len(posts)} posts → {args.out}")


if __name__ == "__main__":
    _cli()
