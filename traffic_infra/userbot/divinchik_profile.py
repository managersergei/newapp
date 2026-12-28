"""Дайвинчик (@leomatchbot) profile bio builder — rotates soft-tease bios with embedded
@VelvetPulseBot mention so Дайвинчик's Tinder-style roulette drives traffic to the bot.

CLI:
  python -m traffic_infra.userbot.divinchik_profile --account tg_dv_01 --count 5
"""
from __future__ import annotations

import argparse
import random
from datetime import datetime, timezone

from traffic_infra.userbot.dm_templates import DIVINCHIK_BIO_SOFT_RU
from traffic_infra.userbot.farm_state import AccountSession, FarmStateStore, PostingLog


def build_bios(account_id: str, count: int):
    rnd = random.Random(f"{account_id}-divinchik")
    picks = rnd.sample(DIVINCHIK_BIO_SOFT_RU, k=min(count, len(DIVINCHIK_BIO_SOFT_RU)))
    return [{"account_id": account_id, "bio": bio} for bio in picks]


def _cli():
    parser = argparse.ArgumentParser(description="Divinchik profile bio builder")
    parser.add_argument("--account", required=True)
    parser.add_argument("--count", type=int, default=5)
    args = parser.parse_args()

    store = FarmStateStore()
    if store.get(args.account) is None:
        store.register(AccountSession(
            account_id=args.account, platform="divinchik",
            session_ref=f"dv_sessions/{args.account}", state="clean"
        ))
        store.save()

    bios = build_bios(args.account, args.count)
    print(f"Divinchik bios for {args.account}:")
    for i, row in enumerate(bios, 1):
        print(f"  {i}. {row['bio']}")
    for row in bios:
        store.append_log(PostingLog(
            ts_utc=datetime.now(timezone.utc).isoformat(),
            account_id=args.account, platform="divinchik", action="bio_variant",
            target="@leomatchbot",
            source_tag=f"divinchik_{args.account}", outcome="prepared",
            deep_link="https://t.me/leomatchbot",
        ))


if __name__ == "__main__":
    _cli()
