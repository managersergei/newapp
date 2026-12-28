"""Influencer outreach pack generator — personalized DM templates + CSV manifest.

Reads `traffic_infra/research/influencer_targets.yaml` (list of {platform, handle, followers, lang, niche}).
Produces per-handle DM copy + a baked affiliate deep link.

CLI:
  python -m traffic_infra.publishers.influencer_outreach --partner 42 --out data/traffic_pack_week1/influencer_outreach.json
"""
from __future__ import annotations

import argparse
import csv
import json
from dataclasses import dataclass, asdict
from pathlib import Path
from typing import List, Optional

import yaml

from app.config import BASE_DIR, DATA_DIR, settings

TARGETS_PATH = BASE_DIR / "traffic_infra" / "research" / "influencer_targets.yaml"
DEFAULT_PRELANDER_BASE = "https://velvetpulse.app/v"

TEMPLATE_EN = """\
Hey {handle}! Running a Telegram AI-companion product (VelvetPulse 21+) that's doing \
well in the {niche} corner. 35% lifetime RevShare on every referred purchase, baked into \
this unique partner link: {deep_link}.

I can cover a creative pack for you (short videos + posters + ready captions) — \
reply `pack` and I'll hand it over. Prelander (no t.me in the paste): {prelander_url}

Free to post as yourself, no scripts.
"""

TEMPLATE_RU = """\
Привет, {handle}! Запускаем AI-компаньона в Telegram (VelvetPulse 21+), у тебя подходящая \
аудитория по теме {niche}. 35% lifetime RevShare на каждую оплату реферала — ссылка под тебя: \
{deep_link}.

Готов отдать тебе creative-пак (видео, постеры, готовые подписи) — ответь `пак` и \
кину архив. Прелендер (без t.me в посте): {prelander_url}

Постишь как тебе удобно, без сценариев.
"""


@dataclass
class OutreachDM:
    platform: str
    handle: str
    followers: int
    lang: str
    niche: str
    dm_text: str
    deep_link: str
    prelander_url: str


def _links(handle: str, lang: str, scene_slug: str, partner_id: int):
    source_tag = f"inf_{handle.lower().replace('@', '').replace('/', '_')[:34]}"
    bot = settings.bot_username
    deep_link = f"https://t.me/{bot}?start=scene_{scene_slug}_{source_tag}_partner{partner_id}"
    prelander_url = (
        f"{DEFAULT_PRELANDER_BASE}/{scene_slug}/{lang}/?utm_source={source_tag}&partner={partner_id}"
    )
    return deep_link, prelander_url


def _scene_for_niche(niche: str) -> str:
    if "roleplay" in niche or "office" in niche:
        return "strict_boss"
    if "neighbor" in niche or "slice" in niche:
        return "late_neighbor"
    return "midnight_ex"


def build_outreach(partner_id: int = 1) -> List[OutreachDM]:
    if not TARGETS_PATH.exists():
        return []
    data = yaml.safe_load(TARGETS_PATH.read_text(encoding="utf-8")) or {}
    out: List[OutreachDM] = []
    for row in data.get("targets") or []:
        platform = str(row["platform"])
        handle = str(row["handle"])
        followers = int(row.get("followers", 0))
        lang = str(row.get("lang", "en"))
        niche = str(row.get("niche", "ai-companion"))
        scene = _scene_for_niche(niche)
        deep, prelander = _links(handle, lang, scene, partner_id)
        tpl = TEMPLATE_RU if lang == "ru" else TEMPLATE_EN
        dm = tpl.format(handle=handle, niche=niche, deep_link=deep, prelander_url=prelander)
        out.append(
            OutreachDM(
                platform=platform,
                handle=handle,
                followers=followers,
                lang=lang,
                niche=niche,
                dm_text=dm,
                deep_link=deep,
                prelander_url=prelander,
            )
        )
    return out


def export_outreach(dms: List[OutreachDM], out_path: Path) -> Path:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(
        json.dumps([asdict(d) for d in dms], ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    csv_path = out_path.with_suffix(".csv")
    with csv_path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=["platform", "handle", "followers", "lang", "niche", "deep_link", "prelander_url"])
        writer.writeheader()
        for d in dms:
            writer.writerow(
                {
                    "platform": d.platform,
                    "handle": d.handle,
                    "followers": d.followers,
                    "lang": d.lang,
                    "niche": d.niche,
                    "deep_link": d.deep_link,
                    "prelander_url": d.prelander_url,
                }
            )
    return out_path


def _cli() -> None:
    parser = argparse.ArgumentParser(description="Influencer outreach pack")
    parser.add_argument("--partner", type=int, required=True)
    parser.add_argument("--out", type=Path, default=DATA_DIR / "traffic_pack_week1" / "influencer_outreach.json")
    args = parser.parse_args()
    dms = build_outreach(partner_id=args.partner)
    export_outreach(dms, args.out)
    print(f"Influencer outreach: {len(dms)} DMs → {args.out} (+ CSV sidecar)")


if __name__ == "__main__":
    _cli()
