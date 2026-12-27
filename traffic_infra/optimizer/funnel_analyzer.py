"""
End-to-end funnel analyzer — consumes the bot's own SQLite/Postgres state (User, Message, Transaction)
and computes per-source_tag conversion metrics plus SCALE/KILL verdicts.

Funnel stages:
  Starts     -> every User row grouped by source_tag
  Activated  -> users who sent >= 3 messages (Message count)
  Hooked     -> users who sent >= 8 messages
  Paywall    -> users whose session triggered a paid-media shown or an invoice was requested (approx via
                Transaction rows with status != 'paid' plus successful ones)
  FirstPay   -> users with at least one Transaction.status == 'paid'
  Net USD    -> sum of Transaction.usd_equivalent for paid txs
  RPV        -> net_usd / starts
Verdicts:
  SCALE  : rpv >= $0.35 AND cr_first_pay >= 2.5% AND starts >= 50
  KILL   : starts >= 150 AND no paid transactions
  WATCH  : everything else
"""
from __future__ import annotations

import argparse
import asyncio
import json
from dataclasses import dataclass, asdict
from pathlib import Path
from typing import Dict, List, Optional

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import DATA_DIR
from app.db.models import Message, Transaction, User
from app.db.session import AsyncSessionLocal


SCALE_MIN_STARTS = 50
SCALE_MIN_RPV_USD = 0.35
SCALE_MIN_CR_PCT = 2.5
KILL_MIN_STARTS = 150


@dataclass
class SourceFunnel:
    source_tag: str
    starts: int
    activated: int  # >=3 msgs
    hooked: int  # >=8 msgs
    paid_users: int
    net_revenue_usd: float
    rpv_usd: float
    cr_first_pay_pct: float
    verdict: str  # SCALE | KILL | WATCH

    def to_dict(self) -> Dict[str, object]:
        return asdict(self)


async def _count_users_meeting_msg_threshold(db: AsyncSession, threshold: int, source_tag: Optional[str]) -> int:
    """Count users (by source_tag or null) who have at least `threshold` messages via Relationship->Message join.

    Uses a correlated subquery so SQLite + Postgres both handle it cleanly.
    """
    from app.db.models import Relationship as Rel

    msg_count_sub = (
        select(Rel.user_id, func.count(Message.id).label("c"))
        .join(Message, Message.relationship_id == Rel.id)
        .group_by(Rel.user_id)
    ).subquery()

    user_q = select(func.count(User.id)).select_from(User).join(msg_count_sub, msg_count_sub.c.user_id == User.id).where(
        msg_count_sub.c.c >= threshold
    )
    if source_tag is None:
        user_q = user_q.where(User.source_tag.is_(None))
    else:
        user_q = user_q.where(User.source_tag == source_tag)
    return int((await db.execute(user_q)).scalar_one() or 0)


async def analyze_funnel_by_source() -> List[SourceFunnel]:
    """Compute the full funnel grouped by User.source_tag (null bucket included)."""
    out: List[SourceFunnel] = []
    async with AsyncSessionLocal() as db:
        source_tags = (
            await db.execute(select(User.source_tag, func.count(User.id)).group_by(User.source_tag))
        ).all()
        for tag, starts in source_tags:
            starts = int(starts)
            activated = await _count_users_meeting_msg_threshold(db, 3, tag)
            hooked = await _count_users_meeting_msg_threshold(db, 8, tag)
            paid_users_q = (
                select(func.count(func.distinct(Transaction.user_id)))
                .select_from(Transaction)
                .join(User, User.id == Transaction.user_id)
                .where(Transaction.status == "paid")
            )
            if tag is None:
                paid_users_q = paid_users_q.where(User.source_tag.is_(None))
            else:
                paid_users_q = paid_users_q.where(User.source_tag == tag)
            paid_users = int((await db.execute(paid_users_q)).scalar_one() or 0)

            revenue_q = select(func.coalesce(func.sum(Transaction.usd_equivalent), 0.0)).join(
                User, User.id == Transaction.user_id
            ).where(Transaction.status == "paid")
            if tag is None:
                revenue_q = revenue_q.where(User.source_tag.is_(None))
            else:
                revenue_q = revenue_q.where(User.source_tag == tag)
            net_usd = float((await db.execute(revenue_q)).scalar_one() or 0.0)

            rpv = (net_usd / starts) if starts > 0 else 0.0
            cr = (paid_users / starts * 100.0) if starts > 0 else 0.0

            verdict = "WATCH"
            if starts >= SCALE_MIN_STARTS and rpv >= SCALE_MIN_RPV_USD and cr >= SCALE_MIN_CR_PCT:
                verdict = "SCALE"
            elif starts >= KILL_MIN_STARTS and paid_users == 0:
                verdict = "KILL"

            out.append(
                SourceFunnel(
                    source_tag=tag or "(none)",
                    starts=starts,
                    activated=activated,
                    hooked=hooked,
                    paid_users=paid_users,
                    net_revenue_usd=round(net_usd, 2),
                    rpv_usd=round(rpv, 4),
                    cr_first_pay_pct=round(cr, 2),
                    verdict=verdict,
                )
            )
    out.sort(key=lambda s: s.starts, reverse=True)
    return out


def mark_scale_kill_verdicts(funnels: List[SourceFunnel]) -> Dict[str, List[str]]:
    """Return {'SCALE': [...tags...], 'KILL': [...], 'WATCH': [...]}"""
    buckets: Dict[str, List[str]] = {"SCALE": [], "KILL": [], "WATCH": []}
    for f in funnels:
        buckets[f.verdict].append(f.source_tag)
    return buckets


def _cli() -> None:
    p = argparse.ArgumentParser(description="VelvetPulse funnel analyzer")
    p.add_argument("--out", type=Path, default=DATA_DIR / "traffic_pack_week1" / "funnel_report.json")
    args = p.parse_args()
    funnels = asyncio.run(analyze_funnel_by_source())
    buckets = mark_scale_kill_verdicts(funnels)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(
        json.dumps({"rows": [f.to_dict() for f in funnels], "buckets": buckets}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(f"Funnel analyzed: {len(funnels)} source_tag group(s) → {args.out}")
    for f in funnels:
        print(f"  [{f.verdict:5}] {f.source_tag:28} starts={f.starts} paid={f.paid_users} rpv=${f.rpv_usd}")


if __name__ == "__main__":
    _cli()
