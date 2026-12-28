"""Invite-to-own-group flow — build & grow a VelvetPulse showcase community by inviting
active users from public dating/AI chats.

NOT chat-add-members (that triggers TG anti-spam). Uses soft invite: send a friendly DM
with a `t.me/+` invite link to our own community.

CLI:
  python -m traffic_infra.userbot.tg_group_inviter --account tg_02 \
      --group-invite t.me/+ABCDEF --limit 25 --partner 42
"""
from __future__ import annotations

import argparse
import asyncio
import random
from datetime import datetime, timezone
from pathlib import Path
from typing import List

import yaml

from app.config import BASE_DIR, DATA_DIR
from traffic_infra.userbot.farm_state import AccountSession, FarmStateStore, PostingLog

CHATS_SCRAPE_PATH = BASE_DIR / "traffic_infra" / "userbot" / "chats_scrape.yaml"

INVITE_TEMPLATES_RU = [
    "Привет! У нас новое ТГ-сообщество про AI-девушек и ночные сюжеты (21+). Загляни: {group_invite}",
    "Увидел твой коммент в {chat_mention} — у нас как раз запускается ТГ-сообщество по теме. Welcome: {group_invite}",
]
INVITE_TEMPLATES_EN = [
    "Hey — launching a Telegram community on AI companions + night-story vibes. Join: {group_invite}",
    "Saw your post in {chat_mention}. We have a chill TG community about this — welcome: {group_invite}",
]


def _load_chats():
    if not CHATS_SCRAPE_PATH.exists():
        return []
    return yaml.safe_load(CHATS_SCRAPE_PATH.read_text(encoding="utf-8")).get("chats", [])


def build_plan(account_id: str, group_invite: str, limit: int, partner_id: int, lang: str = "ru"):
    chats = _load_chats()
    chat_pool = [c for c in chats if c.get("lang", "ru") == lang] or chats or [{"mention": "@dating_general"}]
    pool = INVITE_TEMPLATES_RU if lang == "ru" else INVITE_TEMPLATES_EN
    plan = []
    rnd = random.Random(f"{account_id}-invite-{group_invite}")
    for i in range(limit):
        chat = chat_pool[i % len(chat_pool)]
        target_uid = int(20_000_000 + rnd.randint(0, 9_000_000))
        tmpl = pool[i % len(pool)]
        msg = tmpl.format(group_invite=group_invite, chat_mention=chat.get("mention", "@chat"))
        plan.append({
            "account_id": account_id,
            "target_user_id": target_uid,
            "chat_mention": chat.get("mention"),
            "message": msg,
            "group_invite": group_invite,
        })
    return plan


def _cli():
    parser = argparse.ArgumentParser(description="TG group inviter (DM-invite only)")
    parser.add_argument("--account", required=True)
    parser.add_argument("--group-invite", required=True, help="t.me/+hash invite link to YOUR group")
    parser.add_argument("--limit", type=int, default=25)
    parser.add_argument("--partner", type=int, default=1)
    parser.add_argument("--lang", choices=("ru", "en"), default="ru")
    args = parser.parse_args()

    store = FarmStateStore()
    if store.get(args.account) is None:
        store.register(AccountSession(
            account_id=args.account, platform="telegram",
            session_ref=f"sessions/{args.account}", state="clean"
        ))
        store.save()

    plan = build_plan(args.account, args.group_invite, args.limit, args.partner, args.lang)
    print(f"Group-invite plan: {len(plan)} invites from {args.account}")
    for row in plan[:3]:
        print(f"  → uid {row['target_user_id']} via {row['chat_mention']}")
        print(f"    msg: {row['message'][:100]}...")
    for row in plan:
        store.append_log(PostingLog(
            ts_utc=datetime.now(timezone.utc).isoformat(),
            account_id=args.account, platform="telegram", action="invite_dry",
            target=f"uid_{row['target_user_id']}",
            source_tag=f"tg_invite_{args.account}", outcome="dry_run",
            deep_link=args.group_invite,
        ))


if __name__ == "__main__":
    _cli()
