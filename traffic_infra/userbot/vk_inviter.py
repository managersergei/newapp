"""VK mass-invite planner — send invites to active users of target groups into our own group.

CLI:
  python -m traffic_infra.userbot.vk_inviter --account vk_01 --group-url https://vk.com/velvetpulse_club --limit 40
"""
from __future__ import annotations

import argparse
import random
from datetime import datetime, timezone
from typing import List

from traffic_infra.userbot.farm_state import AccountSession, FarmStateStore, PostingLog
from traffic_infra.userbot.dm_templates import pick_first_touch


def build_plan(account_id: str, group_url: str, limit: int, partner_id: int = 1):
    rnd = random.Random(f"{account_id}-vk")
    plan = []
    for i in range(limit):
        target_uid = int(300_000_000 + rnd.randint(0, 50_000_000))
        msg_template = pick_first_touch("vk", "ru", i)
        msg = msg_template.format(group_url=group_url)
        plan.append({
            "account_id": account_id,
            "target_vk_id": target_uid,
            "message": msg,
            "group_url": group_url,
        })
    return plan


def _cli():
    parser = argparse.ArgumentParser(description="VK invite planner")
    parser.add_argument("--account", required=True)
    parser.add_argument("--group-url", required=True, help="https://vk.com/your_club_url")
    parser.add_argument("--limit", type=int, default=40)
    parser.add_argument("--partner", type=int, default=1)
    args = parser.parse_args()

    store = FarmStateStore()
    if store.get(args.account) is None:
        store.register(AccountSession(
            account_id=args.account, platform="vk",
            session_ref=f"vk_sessions/{args.account}", state="clean"
        ))
        store.save()

    plan = build_plan(args.account, args.group_url, args.limit, args.partner)
    print(f"VK invite plan: {len(plan)} invites from {args.account}")
    for row in plan[:3]:
        print(f"  → vk_id {row['target_vk_id']}: {row['message'][:80]}...")
    for row in plan:
        store.append_log(PostingLog(
            ts_utc=datetime.now(timezone.utc).isoformat(),
            account_id=args.account, platform="vk", action="invite_dry",
            target=f"vk_{row['target_vk_id']}",
            source_tag=f"vk_invite_{args.account}", outcome="dry_run",
            deep_link=args.group_url,
        ))


if __name__ == "__main__":
    _cli()
