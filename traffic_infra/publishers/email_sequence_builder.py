"""Email lead-magnet drip sequence builder (Mailerlite / Resend compatible JSON).

7-touch escalation with increasing CTA pressure, built from a lead magnet ("50 NSFW RP prompts PDF").
Each email has subject line + body (plaintext + HTML-safe variant) + target UTM.

CLI:
  python -m traffic_infra.publishers.email_sequence_builder --out data/traffic_pack_week1/email_sequence.json
"""
from __future__ import annotations

import argparse
import json
from dataclasses import dataclass, asdict
from pathlib import Path
from typing import List, Optional

from app.config import DATA_DIR

DEFAULT_PRELANDER_BASE = "https://velvetpulse.app/v"

TOUCHES_EN = [
    {
        "day_offset": 0,
        "subject": "Your 50 NSFW RP prompts are inside ↓",
        "intro": "Here's the PDF you asked for — strictly 21+, use it as fuel for any AI companion you like.",
        "cta": "If you want the companion I built the prompts against, meet Victoria →",
        "scene_slug": "strict_boss",
    },
    {
        "day_offset": 1,
        "subject": "I almost didn't send this one",
        "intro": "One prompt from yesterday's PDF I've been test-driving all week — brace yourself.",
        "cta": "Reply with it inside Telegram →",
        "scene_slug": "strict_boss",
    },
    {
        "day_offset": 3,
        "subject": "Alina asked why you ghosted her",
        "intro": "She remembers the first message you never sent. Here's what she said.",
        "cta": "Open the conversation →",
        "scene_slug": "late_neighbor",
    },
    {
        "day_offset": 5,
        "subject": "Try this one at 2 a.m. (she's awake)",
        "intro": "A single-line prompt that makes the entire scene tilt. No, I'm not telling you here.",
        "cta": "Run it inside Telegram, see what she says →",
        "scene_slug": "late_neighbor",
    },
    {
        "day_offset": 7,
        "subject": "Milena's voice note for you",
        "intro": "She recorded this three nights ago. It auto-plays when you open the chat.",
        "cta": "Press play →",
        "scene_slug": "midnight_ex",
    },
    {
        "day_offset": 14,
        "subject": "99-Stars offer expires at midnight",
        "intro": "I don't do flash offers often. But first-pay rate on the welcome pack is wild.",
        "cta": "Grab the 99-Star tripwire (regular 250) →",
        "scene_slug": "strict_boss",
    },
    {
        "day_offset": 21,
        "subject": "Last email · you're either in or out",
        "intro": "No hard feelings — this is the last touch unless you reply.",
        "cta": "I'm in →",
        "scene_slug": "midnight_ex",
    },
]


@dataclass
class EmailTouch:
    day_offset: int
    subject: str
    body_text: str
    cta_url: str
    scene_slug: str


def _cta_url(scene_slug: str, source_tag: str, partner_id: Optional[int]) -> str:
    base = f"{DEFAULT_PRELANDER_BASE}/{scene_slug}/en/?utm_source={source_tag}&utm_medium=email"
    if partner_id and partner_id > 0:
        base += f"&partner={partner_id}"
    return base


def build_sequence(partner_id: int = 0) -> List[EmailTouch]:
    seq: List[EmailTouch] = []
    for i, t in enumerate(TOUCHES_EN):
        source_tag = f"email_drip_d{t['day_offset']}_{t['scene_slug']}"[:48]
        url = _cta_url(t["scene_slug"], source_tag, partner_id if partner_id > 0 else None)
        body = f"{t['intro']}\n\n{t['cta']}\n{url}\n\n—\nVelvetPulse · 21+ · reply STOP to unsubscribe"
        seq.append(
            EmailTouch(
                day_offset=t["day_offset"],
                subject=t["subject"],
                body_text=body,
                cta_url=url,
                scene_slug=t["scene_slug"],
            )
        )
    return seq


def export_sequence(seq: List[EmailTouch], out_path: Path) -> Path:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(
        json.dumps([asdict(t) for t in seq], ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return out_path


def _cli() -> None:
    parser = argparse.ArgumentParser(description="Email drip sequence builder")
    parser.add_argument("--partner", type=int, default=0)
    parser.add_argument("--out", type=Path, default=DATA_DIR / "traffic_pack_week1" / "email_sequence.json")
    args = parser.parse_args()
    seq = build_sequence(partner_id=args.partner)
    export_sequence(seq, args.out)
    print(f"Email drip: {len(seq)} touches → {args.out}")


if __name__ == "__main__":
    _cli()
