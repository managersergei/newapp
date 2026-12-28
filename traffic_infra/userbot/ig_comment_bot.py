"""Instagram comment-seeding planner.

Reads a shortlist of target accounts (`ig_targets.yaml`), generates per-day comment plans
with randomized templates and link-free body (link lives in bio → Linktree → prelander).

CLI:
  python -m traffic_infra.userbot.ig_comment_bot --account ig_boudoir_01 \
      --days 14 --comments-per-day 15 --partner 42
"""
from __future__ import annotations

import argparse
import random
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import List

import yaml

from app.config import BASE_DIR, DATA_DIR
from traffic_infra.userbot.farm_state import AccountSession, FarmStateStore, PostingLog
from traffic_infra.userbot.dm_templates import pick_first_touch

TARGETS_PATH = BASE_DIR / "traffic_infra" / "userbot" / "ig_targets.yaml"


def _targets():
    if not TARGETS_PATH.exists():
        return []
    return yaml.safe_load(TARGETS_PATH.read_text(encoding="utf-8")).get("accounts", [])


def build_plan(account_id: str, days: int, comments_per_day: int, lang: str = "ru", partner_id: int = 1):
    targets = _targets() or [{"handle": "@example_target"}]
    start = datetime.now(timezone.utc)
    plan = []
    rnd = random.Random(f"{account_id}-ig")
    for day in range(days):
        for i in range(comments_per_day):
            target = targets[(day * comments_per_day + i) % len(targets)]
            comment = pick_first_touch("instagram", lang, rnd.randint(0, 20))
            scheduled = start + timedelta(days=day, hours=(i * 1.2))
            plan.append({
                "account_id": account_id,
                "target_handle": target.get("handle"),
                "scheduled_at_utc": scheduled.isoformat(),
                "comment": comment,
                "bio_link_hint": "(your Linktree stays in bio — don't paste it here)",
            })
    return plan


def _cli():
    parser = argparse.ArgumentParser(description="IG comment planner")
    parser.add_argument("--account", required=True)
    parser.add_argument("--days", type=int, default=14)
    parser.add_argument("--comments-per-day", type=int, default=15)
    parser.add_argument("--lang", choices=("ru", "en"), default="ru")
    parser.add_argument("--partner", type=int, default=1)
    args = parser.parse_args()

    store = FarmStateStore()
    if store.get(args.account) is None:
        store.register(AccountSession(
            account_id=args.account, platform="instagram",
            session_ref=f"ig_sessions/{args.account}", state="clean"
        ))
        store.save()

    plan = build_plan(args.account, args.days, args.comments_per_day, args.lang, args.partner)
    print(f"IG comment plan: {len(plan)} comments from {args.account} over {args.days} days")
    for row in plan[:4]:
        print(f"  → {row['target_handle']} @ {row['scheduled_at_utc'][:16]}")
        print(f"    '{row['comment']}'")
    for row in plan:
        store.append_log(PostingLog(
            ts_utc=datetime.now(timezone.utc).isoformat(),
            account_id=args.account, platform="instagram", action="comment_dry",
            target=row["target_handle"],
            source_tag=f"ig_comment_{args.account}", outcome="dry_run",
        ))


if __name__ == "__main__":
    _cli()
