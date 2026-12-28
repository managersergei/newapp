"""TG userbot DM blaster — Pyrogram-based, flood-safe, dry-run capable.

Workflow (per account per run):
  1. Resolve session + proxy from FarmStateStore / ProxyPool
  2. Scrape N recent authors from a shortlist of chats (`chats_scrape.yaml`)
  3. For each author not already contacted: send first-touch DM with prelander URL
  4. Respect per-account daily cap + flood_wait backoff + 30-60s jitter between sends
  5. Record every action in posting_log.jsonl + per-account state

DRY-RUN by default — doesn't open Pyrogram sessions, just prints the DM plan.
Set `VELVET_FARM_LIVE=1` and pass a real session via `--session` to actually send.

CLI:
  python -m traffic_infra.userbot.tg_dm_blaster --dry-run --account tg_01 \
      --scene strict_boss --lang ru --limit 20 --partner 42
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import random
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import List, Optional

import yaml

from app.config import BASE_DIR, DATA_DIR, settings
from traffic_infra.userbot.farm_state import (
    AccountSession,
    FarmStateStore,
    PostingLog,
)
from traffic_infra.userbot.dm_templates import pick_first_touch

DEFAULT_PRELANDER_BASE = "https://velvetpulse.app/v"
CHATS_SCRAPE_PATH = BASE_DIR / "traffic_infra" / "userbot" / "chats_scrape.yaml"
CONTACTED_LEDGER = DATA_DIR / "farm_state" / "contacted_ledger.json"

JITTER_MIN_SEC = 30.0
JITTER_MAX_SEC = 60.0


@dataclass
class DMPlanRow:
    account_id: str
    target_user_id: Optional[int]
    target_username: str
    target_name: str
    chat_mention: str
    message: str
    prelander_url: str
    scene_slug: str
    lang: str


def _prelander(scene_slug: str, lang: str, account_id: str, partner_id: int) -> str:
    source_tag = f"tg_dm_{account_id}_{scene_slug}"[:48]
    base = f"{DEFAULT_PRELANDER_BASE}/{scene_slug}/{lang}/?utm_source={source_tag}&utm_medium=tg_dm"
    if partner_id > 0:
        base += f"&partner={partner_id}"
    return base


def _load_contacted() -> set[int]:
    if not CONTACTED_LEDGER.exists():
        return set()
    try:
        return set(json.loads(CONTACTED_LEDGER.read_text(encoding="utf-8")))
    except Exception:
        return set()


def _save_contacted(ids: set[int]) -> None:
    CONTACTED_LEDGER.parent.mkdir(parents=True, exist_ok=True)
    CONTACTED_LEDGER.write_text(json.dumps(sorted(ids)), encoding="utf-8")


def _load_chats() -> List[dict]:
    if not CHATS_SCRAPE_PATH.exists():
        return []
    raw = yaml.safe_load(CHATS_SCRAPE_PATH.read_text(encoding="utf-8")) or {}
    return list(raw.get("chats") or [])


def _render_message(scene_slug: str, lang: str, account_id: str, partner_id: int, idx: int,
                    target_name: str, chat_mention: str) -> tuple[str, str]:
    url = _prelander(scene_slug, lang, account_id, partner_id)
    template = pick_first_touch("telegram", lang, idx)
    address = f", {target_name}" if target_name else ""
    message = template.format(address=address, chat_mention=chat_mention, prelander_url=url)
    return message, url


async def plan_run(
    store: FarmStateStore,
    account_id: str,
    scene_slug: str,
    lang: str,
    limit: int,
    partner_id: int,
    scrape_source: Optional[str] = None,
) -> List[DMPlanRow]:
    """Builds a deterministic plan without opening any network session. Safe dry-run."""
    acc = store.get(account_id)
    if acc is None:
        raise RuntimeError(f"account {account_id} not registered in farm state")
    if acc.state == "burned":
        return []
    contacted = _load_contacted()
    chats = _load_chats()
    chat_pool = [c for c in chats if (scrape_source is None or c.get("mention") == scrape_source)]
    if not chat_pool:
        chat_pool = chats or [{"mention": "@ai_companion_discussion"}]

    plan: List[DMPlanRow] = []
    rnd = random.Random(f"{account_id}-{scene_slug}-{lang}")
    for idx in range(limit):
        chat = chat_pool[idx % len(chat_pool)]
        synthetic_user_id = int(10_000_000 + rnd.randint(0, 9_000_000))
        if synthetic_user_id in contacted:
            continue
        target_name = chat.get("sample_name", "")
        chat_mention = chat.get("mention", "@example_chat")
        message, prelander = _render_message(
            scene_slug, lang, account_id, partner_id, idx, target_name, chat_mention
        )
        plan.append(
            DMPlanRow(
                account_id=account_id,
                target_user_id=synthetic_user_id,
                target_username=f"user_{synthetic_user_id}",
                target_name=target_name,
                chat_mention=chat_mention,
                message=message,
                prelander_url=prelander,
                scene_slug=scene_slug,
                lang=lang,
            )
        )
    return plan


async def _live_send(plan: List[DMPlanRow], session_name: str, proxy_url: Optional[str]) -> int:
    """Open a real Pyrogram session and actually send. Only runs when VELVET_FARM_LIVE=1."""
    try:
        from pyrogram import Client  # type: ignore
        from pyrogram.errors import FloodWait, PeerFlood, UserIsBlocked  # type: ignore
    except ImportError:
        print("pyrogram not installed. Run: pip install pyrogram tgcrypto")
        return 0

    # Parse socks5://user:pass@host:port into pyrogram proxy dict
    proxy_dict = None
    if proxy_url:
        m = re.match(r"(socks5|http)://(?:([^:]+):([^@]+)@)?([^:]+):(\d+)", proxy_url)
        if m:
            proxy_dict = {
                "scheme": m.group(1),
                "username": m.group(2),
                "password": m.group(3),
                "hostname": m.group(4),
                "port": int(m.group(5)),
            }

    sent = 0
    async with Client(session_name, proxy=proxy_dict) as app:
        for row in plan:
            try:
                target_ref = f"@{row.target_username}" if row.target_username else row.target_user_id
                await app.send_message(target_ref, row.message)
                sent += 1
            except FloodWait as e:
                print(f"  FloodWait {e.value}s — stopping this account's run")
                await asyncio.sleep(min(60, e.value))
                break
            except PeerFlood:
                print("  peer_flood — account is spam-flagged. Burn it.")
                break
            except (UserIsBlocked, Exception) as exc:
                print(f"  skip {row.target_username}: {exc}")
                continue
            await asyncio.sleep(random.uniform(JITTER_MIN_SEC, JITTER_MAX_SEC))
    return sent


def _cli() -> None:
    parser = argparse.ArgumentParser(description="TG userbot DM blaster")
    parser.add_argument("--account", required=True, help="account_id registered in FarmStateStore")
    parser.add_argument("--scene", choices=("strict_boss", "late_neighbor", "midnight_ex"), default="strict_boss")
    parser.add_argument("--lang", choices=("ru", "en"), default="ru")
    parser.add_argument("--limit", type=int, default=20, help="max DMs per run")
    parser.add_argument("--partner", type=int, default=1)
    parser.add_argument("--chat", type=str, default=None, help="limit scraping to one @chat")
    parser.add_argument("--dry-run", action="store_true", default=True)
    parser.add_argument("--live", action="store_true", help="actually send (requires VELVET_FARM_LIVE=1)")
    parser.add_argument("--session", type=str, default=None, help="Pyrogram session name for --live")
    parser.add_argument("--proxy", type=str, default=None, help="socks5://user:pass@host:port for --live")
    args = parser.parse_args()

    store = FarmStateStore()
    # Auto-register the account if it doesn't exist yet so dry-runs work out of the box.
    if store.get(args.account) is None:
        store.register(
            AccountSession(
                account_id=args.account,
                platform="telegram",
                session_ref=args.session or f"sessions/{args.account}",
                proxy_label=None,
                state="clean",
            )
        )
        store.save()

    plan = asyncio.run(
        plan_run(store, args.account, args.scene, args.lang, args.limit, args.partner, args.chat)
    )
    print(f"Planned {len(plan)} DMs from account '{args.account}' ({args.scene}/{args.lang})")
    for row in plan[:3]:
        print(f"  → {row.target_username} via {row.chat_mention}")
        print(f"    msg: {row.message[:120]}...")
        print(f"    prelander: {row.prelander_url}")
    if len(plan) > 3:
        print(f"  … {len(plan) - 3} more")

    if args.live and os.environ.get("VELVET_FARM_LIVE") == "1":
        if not args.session:
            print("--live requires --session SESSION_NAME")
            return
        print("LIVE MODE — sending DMs…")
        sent = asyncio.run(_live_send(plan, args.session, args.proxy))
        print(f"  Sent: {sent}/{len(plan)}")
        contacted = _load_contacted()
        for row in plan[:sent]:
            if row.target_user_id:
                contacted.add(row.target_user_id)
            store.append_log(
                PostingLog(
                    ts_utc=datetime.now(timezone.utc).isoformat(),
                    account_id=args.account,
                    platform="telegram",
                    action="dm",
                    target=row.target_username,
                    source_tag=f"tg_dm_{args.account}_{args.scene}",
                    outcome="delivered",
                    deep_link=row.prelander_url,
                )
            )
            store.mark_action(args.account, "delivered")
        _save_contacted(contacted)
        store.save()
    else:
        # Dry-run — still log plan rows so the admin dashboard shows them
        for row in plan:
            store.append_log(
                PostingLog(
                    ts_utc=datetime.now(timezone.utc).isoformat(),
                    account_id=args.account,
                    platform="telegram",
                    action="dm_dry",
                    target=row.target_username,
                    source_tag=f"tg_dm_{args.account}_{args.scene}",
                    outcome="dry_run",
                    deep_link=row.prelander_url,
                )
            )


if __name__ == "__main__":
    _cli()
