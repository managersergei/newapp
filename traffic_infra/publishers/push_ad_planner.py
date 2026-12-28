"""Push ad network campaign plan (RollerAds / PropellerAds / Adsterra / PopAds / PopCash).

Covers three modes:
  --kind cold     : cold push to adult cluster
  --kind retarget : retarget push on prelander visitors (needs pixel integration)
  --kind pop      : pop-under (PopAds / PopCash) — lowest quality, lowest CPV

CLI:
  python -m traffic_infra.publishers.push_ad_planner --kind cold --out data/traffic_pack_week1/push_cold_plan.json
"""
from __future__ import annotations

import argparse
import json
from dataclasses import dataclass, asdict
from pathlib import Path
from typing import List, Optional

from app.config import DATA_DIR

DEFAULT_PRELANDER_BASE = "https://velvetpulse.app/v"

NETWORKS_COLD = ("RollerAds", "PropellerAds", "Adsterra")
NETWORKS_POP = ("PopAds", "PopCash")
NETWORKS_RETARGET = ("RollerAds", "PropellerAds")

PUSH_TITLES_EN = {
    "cold": [
        ("💋 Victoria is online", "She locked the office door — tap to open"),
        ("🌙 2 a.m. — she's at your door", "Your Telegram AI neighbor is waiting"),
        ("📞 She just called — 21+", "Open her message inside Telegram"),
    ],
    "retarget": [
        ("💔 You closed the door on Victoria", "–40% off your first pack if you reply now"),
        ("She sent a voice note 10 min ago", "Open Telegram to listen (21+)"),
    ],
    "pop": [
        ("21+ Telegram AI companion — free start", "Free voice note on first open"),
    ],
}
PUSH_TITLES_RU = {
    "cold": [
        ("💋 Виктория онлайн", "Запирает кабинет — открой переписку"),
        ("🌙 2 ночи — она у двери", "AI-соседка в Telegram ждёт"),
        ("📞 Она только что звонила", "Открой её сообщение в Telegram · 21+"),
    ],
    "retarget": [
        ("💔 Ты закрыл дверь Виктории", "Скидка –40% если ответишь сейчас"),
        ("Она записала голосовое 10 мин назад", "Открой Telegram и послушай · 21+"),
    ],
    "pop": [
        ("21+ AI-девушка в Telegram", "Бесплатный старт + голосовое при первом открытии"),
    ],
}


@dataclass
class PushCreative:
    network: str
    kind: str  # cold | retarget | pop
    scene_slug: str
    lang: str
    title: str
    body: str
    target_url: str
    estimated_cpc_usd: float


def _prelander(scene_slug: str, lang: str, source_tag: str, partner_id: Optional[int]) -> str:
    base = f"{DEFAULT_PRELANDER_BASE}/{scene_slug}/{lang}/?utm_source={source_tag}&utm_medium=push"
    if partner_id and partner_id > 0:
        base += f"&partner={partner_id}"
    return base


def _est_cpc(network: str, kind: str) -> float:
    base = {"RollerAds": 0.006, "PropellerAds": 0.005, "Adsterra": 0.007, "PopAds": 0.0015, "PopCash": 0.002}.get(
        network, 0.006
    )
    return round(base * (0.5 if kind == "retarget" else 1.0 if kind == "cold" else 0.6), 5)


def build_push_plan(kind: str = "cold", partner_id: int = 0, geos: tuple = ("US", "DE", "FR", "RU")) -> List[PushCreative]:
    if kind == "cold":
        networks = NETWORKS_COLD
    elif kind == "retarget":
        networks = NETWORKS_RETARGET
    elif kind == "pop":
        networks = NETWORKS_POP
    else:
        raise ValueError(f"unknown kind {kind!r}")

    scenes = (("strict_boss", "en"), ("late_neighbor", "en"), ("midnight_ex", "en"), ("strict_boss", "ru"))
    plan: List[PushCreative] = []
    for network in networks:
        for geo in geos:
            lang = "ru" if geo == "RU" else "en"
            scene_scope = [(s, l) for (s, l) in scenes if l == lang] or scenes
            for scene, scene_lang in scene_scope:
                titles = PUSH_TITLES_RU[kind] if scene_lang == "ru" else PUSH_TITLES_EN[kind]
                for title, body in titles:
                    source_tag = f"push_{kind}_{network.lower()}_{scene}_{geo.lower()}"[:48]
                    dest = _prelander(scene, scene_lang, source_tag, partner_id if partner_id > 0 else None)
                    plan.append(
                        PushCreative(
                            network=network,
                            kind=kind,
                            scene_slug=scene,
                            lang=scene_lang,
                            title=title,
                            body=body,
                            target_url=dest,
                            estimated_cpc_usd=_est_cpc(network, kind),
                        )
                    )
    return plan


def export_plan(plan: List[PushCreative], out_path: Path) -> Path:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(
        json.dumps([asdict(p) for p in plan], ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return out_path


def _cli() -> None:
    parser = argparse.ArgumentParser(description="Push ad plan (dry-run)")
    parser.add_argument("--kind", choices=("cold", "retarget", "pop"), default="cold")
    parser.add_argument("--partner", type=int, default=0)
    parser.add_argument("--out", type=Path, default=None)
    args = parser.parse_args()
    out = args.out or DATA_DIR / "traffic_pack_week1" / f"push_{args.kind}_plan.json"
    plan = build_push_plan(kind=args.kind, partner_id=args.partner)
    export_plan(plan, out)
    print(f"Push plan ({args.kind}): {len(plan)} creatives → {out}")


if __name__ == "__main__":
    _cli()
