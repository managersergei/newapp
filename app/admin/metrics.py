"""Admin metric computations — the owner's morning cockpit.

Pure functions on an AsyncSession. Each returns a plain dict/list ready to serialize to JSON.
Kept separate from `dashboard_api.py` so the endpoints stay thin and so unit tests can drive
these directly against a synthetic SQLite without going through FastAPI.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import (
    Message,
    Persona,
    Relationship,
    SafetyIncident,
    Transaction,
    User,
)


# ---------------------------------------------------------------------------
# Overview card — live numbers shown at the top of /admin
# ---------------------------------------------------------------------------


async def compute_overview(db: AsyncSession) -> Dict[str, Any]:
    """Live numbers for the Overview card.

    Total users, DAU (last 24h active), WAU (7d), MAU (30d), new signups 24h,
    paying users, revenue 24h (stars + USD), avg LTV, ARPDAU.
    """
    now = datetime.now(timezone.utc)
    h24 = now - timedelta(hours=24)
    d7 = now - timedelta(days=7)
    d30 = now - timedelta(days=30)

    total_users = (await db.execute(select(func.count(User.id)))).scalar_one() or 0
    dau = (
        await db.execute(select(func.count(User.id)).where(User.last_active_at >= h24))
    ).scalar_one() or 0
    wau = (
        await db.execute(select(func.count(User.id)).where(User.last_active_at >= d7))
    ).scalar_one() or 0
    mau = (
        await db.execute(select(func.count(User.id)).where(User.last_active_at >= d30))
    ).scalar_one() or 0
    new_24h = (
        await db.execute(select(func.count(User.id)).where(User.created_at >= h24))
    ).scalar_one() or 0

    paying_users = (
        await db.execute(
            select(func.count(func.distinct(Transaction.user_id))).where(Transaction.status == "paid")
        )
    ).scalar_one() or 0

    total_revenue_usd = float(
        (
            await db.execute(
                select(func.coalesce(func.sum(Transaction.usd_equivalent), 0.0)).where(
                    Transaction.status == "paid"
                )
            )
        ).scalar_one()
        or 0.0
    )

    # Revenue 24h: Stars (XTR) and USD-equivalent across every rail.
    rev_24h_rows = (
        await db.execute(
            select(Transaction.currency, func.coalesce(func.sum(Transaction.amount), 0.0))
            .where(Transaction.status == "paid", Transaction.created_at >= h24)
            .group_by(Transaction.currency)
        )
    ).all()
    stars_24h = 0
    for cur, amt in rev_24h_rows:
        if (cur or "").upper() == "XTR":
            stars_24h = int(float(amt))
            break

    revenue_usd_24h = float(
        (
            await db.execute(
                select(func.coalesce(func.sum(Transaction.usd_equivalent), 0.0)).where(
                    Transaction.status == "paid", Transaction.created_at >= h24
                )
            )
        ).scalar_one()
        or 0.0
    )

    avg_ltv = round(total_revenue_usd / paying_users, 3) if paying_users > 0 else 0.0
    arpdau = round(revenue_usd_24h / dau, 3) if dau > 0 else 0.0

    return {
        "total_users": int(total_users),
        "dau": int(dau),
        "wau": int(wau),
        "mau": int(mau),
        "new_signups_24h": int(new_24h),
        "paying_users": int(paying_users),
        "revenue_24h_stars": int(stars_24h),
        "revenue_24h_usd": round(revenue_usd_24h, 2),
        "avg_ltv_usd": avg_ltv,
        "arpdau_usd": arpdau,
        "generated_at_utc": now.isoformat(),
    }


# ---------------------------------------------------------------------------
# Funnel: /start -> first message -> 5+ messages -> payment attempt -> paid
# ---------------------------------------------------------------------------


async def compute_funnel(db: AsyncSession) -> Dict[str, Any]:
    """5-step funnel with absolute counts and conversion rates per step.

    Steps:
      1. /start — any user row (joined the bot)
      2. first message — user has at least 1 message in any relationship
      3. 5+ messages — user has 5 or more total messages
      4. payment attempt — any transaction regardless of status
      5. paid — transaction with status='paid'
    """
    # Step 1: everybody who hit /start = every user row.
    starts = (await db.execute(select(func.count(User.id)))).scalar_one() or 0

    # Step 2 & 3: count messages per user (only user-role messages count as "chatted").
    user_msg_counts = (
        await db.execute(
            select(Relationship.user_id, func.count(Message.id))
            .select_from(Relationship)
            .join(Message, Message.relationship_id == Relationship.id)
            .where(Message.role == "user")
            .group_by(Relationship.user_id)
        )
    ).all()
    first_msg = sum(1 for _uid, c in user_msg_counts if c >= 1)
    five_plus = sum(1 for _uid, c in user_msg_counts if c >= 5)

    # Step 4: any transaction (paid, pending, refunded) — distinct users who ever tried to pay.
    payment_attempts = (
        await db.execute(select(func.count(func.distinct(Transaction.user_id))))
    ).scalar_one() or 0

    paid_users = (
        await db.execute(
            select(func.count(func.distinct(Transaction.user_id))).where(Transaction.status == "paid")
        )
    ).scalar_one() or 0

    steps = [
        {"key": "start", "label": "/start", "users": int(starts)},
        {"key": "first_message", "label": "First message", "users": int(first_msg)},
        {"key": "five_messages", "label": "5+ messages", "users": int(five_plus)},
        {"key": "payment_attempt", "label": "Payment attempt", "users": int(payment_attempts)},
        {"key": "paid", "label": "Paid", "users": int(paid_users)},
    ]

    # Enrich with drop-off per step + percentage of the very first step.
    base = max(steps[0]["users"], 1)
    enriched = []
    for i, step in enumerate(steps):
        prev = steps[i - 1]["users"] if i > 0 else step["users"]
        drop = max(prev - step["users"], 0)
        drop_pct = round((drop / prev) * 100.0, 2) if prev > 0 else 0.0
        pct_of_start = round((step["users"] / base) * 100.0, 2)
        enriched.append(
            {
                **step,
                "drop_vs_prev": drop,
                "drop_pct_vs_prev": drop_pct,
                "pct_of_start": pct_of_start,
            }
        )
    return {"steps": enriched, "base_users": int(starts)}


# ---------------------------------------------------------------------------
# Weekly cohorts: D1 / D3 / D7 / D14 / D30 retention by signup week
# ---------------------------------------------------------------------------


def _iso_week_start(dt: datetime) -> datetime:
    """Return the Monday 00:00 UTC that starts the ISO week containing dt."""
    dt = dt.astimezone(timezone.utc)
    monday = dt - timedelta(days=dt.weekday())
    return monday.replace(hour=0, minute=0, second=0, microsecond=0)


async def compute_weekly_cohorts(db: AsyncSession, weeks: int = 8) -> Dict[str, Any]:
    """Retention table: rows = signup week (last N weeks), cols = D1/D3/D7/D14/D30.

    A user is "retained at Dn" if they have ANY user-role message in a relationship AT LEAST n
    days after their created_at. This beats pure "last_active_at" because it excludes cold
    bot-visit-only users and matches what the funnel step calls activity.
    """
    now = datetime.now(timezone.utc)
    cutoff = now - timedelta(weeks=weeks + 1)
    windows = [1, 3, 7, 14, 30]

    rows = (
        await db.execute(
            select(User.id, User.created_at).where(User.created_at >= cutoff)
        )
    ).all()
    if not rows:
        return {"weeks": [], "windows": windows}

    user_ids = [r[0] for r in rows]
    user_created: Dict[int, datetime] = {}
    for uid, created in rows:
        if created.tzinfo is None:
            created = created.replace(tzinfo=timezone.utc)
        user_created[uid] = created

    # Collect every user-role message's created_at per user (one round-trip).
    msg_rows = (
        await db.execute(
            select(Relationship.user_id, Message.created_at)
            .select_from(Relationship)
            .join(Message, Message.relationship_id == Relationship.id)
            .where(Message.role == "user", Relationship.user_id.in_(user_ids))
        )
    ).all()
    msgs_by_user: Dict[int, List[datetime]] = defaultdict(list)
    for uid, mts in msg_rows:
        if mts.tzinfo is None:
            mts = mts.replace(tzinfo=timezone.utc)
        msgs_by_user[uid].append(mts)

    # Bucket users by signup week.
    week_users: Dict[str, List[int]] = defaultdict(list)
    for uid, created in user_created.items():
        wkey = _iso_week_start(created).date().isoformat()
        week_users[wkey].append(uid)

    week_entries: List[Dict[str, Any]] = []
    for wkey in sorted(week_users.keys(), reverse=True)[:weeks]:
        uids = week_users[wkey]
        total = len(uids)
        retention: Dict[str, Dict[str, Any]] = {}
        for win in windows:
            retained = 0
            matured = 0
            for uid in uids:
                created = user_created[uid]
                cohort_age = (now - created).total_seconds() / 86400
                if cohort_age < win:
                    # Hasn't had chance to be retained at this window yet.
                    continue
                matured += 1
                cutoff_dt = created + timedelta(days=win)
                if any(mts >= cutoff_dt for mts in msgs_by_user.get(uid, [])):
                    retained += 1
            pct = round((retained / matured) * 100.0, 2) if matured > 0 else 0.0
            retention[f"d{win}"] = {
                "retained": retained,
                "matured": matured,
                "pct": pct,
            }
        week_entries.append({"week_start": wkey, "signups": total, "retention": retention})

    return {"weeks": week_entries, "windows": windows}


# ---------------------------------------------------------------------------
# Persona leaderboard — rank girls by chat + revenue reach
# ---------------------------------------------------------------------------


async def compute_persona_leaderboard(db: AsyncSession) -> Dict[str, Any]:
    """Rank active personas by (users_who_chatted, avg_messages_per_user, avg_revenue_per_user)."""
    personas = (
        (await db.execute(select(Persona).where(Persona.is_active.is_(True)).order_by(Persona.sort_order))).scalars()
    ).all()

    rows: List[Dict[str, Any]] = []
    for p in personas:
        # Users who ever chatted with this persona (relationship + >=1 user msg).
        chatted = int(
            (
                await db.execute(
                    select(func.count(func.distinct(Relationship.user_id)))
                    .select_from(Relationship)
                    .join(Message, Message.relationship_id == Relationship.id)
                    .where(Relationship.persona_id == p.id, Message.role == "user")
                )
            ).scalar_one()
            or 0
        )
        total_msgs = int(
            (
                await db.execute(
                    select(func.count(Message.id))
                    .select_from(Relationship)
                    .join(Message, Message.relationship_id == Relationship.id)
                    .where(Relationship.persona_id == p.id, Message.role == "user")
                )
            ).scalar_one()
            or 0
        )
        # Revenue attribution: users who have this persona as active_persona_id.
        revenue_usd = float(
            (
                await db.execute(
                    select(func.coalesce(func.sum(Transaction.usd_equivalent), 0.0))
                    .select_from(Transaction)
                    .join(User, User.id == Transaction.user_id)
                    .where(Transaction.status == "paid", User.active_persona_id == p.id)
                )
            ).scalar_one()
            or 0.0
        )
        avg_msgs = round(total_msgs / chatted, 2) if chatted > 0 else 0.0
        avg_rev = round(revenue_usd / chatted, 3) if chatted > 0 else 0.0
        rows.append(
            {
                "persona_id": p.id,
                "slug": p.slug,
                "name": p.display_name("ru"),
                "archetype": p.archetype,
                "users_chatted": chatted,
                "avg_messages_per_user": avg_msgs,
                "revenue_usd": round(revenue_usd, 2),
                "avg_revenue_per_user": avg_rev,
            }
        )

    rows.sort(key=lambda r: (r["users_chatted"], r["avg_revenue_per_user"], r["avg_messages_per_user"]), reverse=True)
    if rows:
        rows[0]["badge"] = f"{rows[0]['name']} top earner"
    return {"leaderboard": rows[:6], "total_active": len(rows)}


# ---------------------------------------------------------------------------
# Payments feed — last 20 payments
# ---------------------------------------------------------------------------


def _mask_user(user_id: int) -> str:
    s = str(int(user_id))
    if len(s) <= 3:
        return "u" + s
    return "u" + s[:2] + "…" + s[-2:]


async def compute_payments_feed(db: AsyncSession, limit: int = 20) -> Dict[str, Any]:
    rows = (
        await db.execute(
            select(
                Transaction.id,
                Transaction.user_id,
                Transaction.created_at,
                Transaction.provider,
                Transaction.product_code,
                Transaction.amount,
                Transaction.currency,
                Transaction.usd_equivalent,
                Transaction.status,
            )
            .order_by(Transaction.created_at.desc())
            .limit(limit)
        )
    ).all()
    feed = []
    for tx_id, uid, created, provider, product, amount, currency, usd, status in rows:
        ts = created.isoformat() if created is not None else None
        feed.append(
            {
                "id": int(tx_id),
                "ts_utc": ts,
                "user_masked": _mask_user(uid),
                "user_id": int(uid),
                "provider": str(provider),
                "product": str(product),
                "amount": round(float(amount), 4),
                "currency": str(currency),
                "usd_equivalent": round(float(usd or 0.0), 2),
                "status": str(status),
            }
        )
    return {"payments": feed, "count": len(feed)}


# ---------------------------------------------------------------------------
# Recent chats + full conversation modal
# ---------------------------------------------------------------------------


MOOD_EMOJI = {
    "aroused": "🔥",
    "teasing": "😏",
    "composed": "🌿",
    "flustered": "🌸",
    "playful": "💫",
    "intriguing": "🎭",
    "warm": "💗",
    "cold": "🧊",
    "sad": "🥀",
}


async def compute_recent_chats(db: AsyncSession, limit: int = 20) -> Dict[str, Any]:
    """Last N user messages (truncated) with persona + AI mood emoji from the subsequent reply."""
    rows = (
        await db.execute(
            select(
                Message.id,
                Message.content,
                Message.created_at,
                Message.mood,
                Message.role,
                Relationship.user_id,
                Relationship.id,
                Relationship.persona_id,
            )
            .select_from(Message)
            .join(Relationship, Relationship.id == Message.relationship_id)
            .where(Message.role == "user")
            .order_by(Message.created_at.desc())
            .limit(limit)
        )
    ).all()
    # Grab the latest assistant mood per relationship for the same user to decorate the row.
    rel_moods: Dict[int, str] = {}
    mood_rows = (
        await db.execute(
            select(Message.relationship_id, Message.mood)
            .where(Message.role == "assistant", Message.mood.isnot(None))
            .order_by(Message.created_at.desc())
            .limit(500)
        )
    ).all()
    for rel_id, mood in mood_rows:
        if rel_id not in rel_moods and mood:
            rel_moods[rel_id] = mood

    out: List[Dict[str, Any]] = []
    for mid, content, created, mood, role, user_id, rel_id, persona_id in rows:
        ts = created.isoformat() if created is not None else None
        ai_mood = mood or rel_moods.get(rel_id) or ""
        emoji = MOOD_EMOJI.get(ai_mood, "·")
        snippet = (content or "")[:60]
        if content and len(content) > 60:
            snippet += "…"
        out.append(
            {
                "message_id": int(mid),
                "ts_utc": ts,
                "user_id": int(user_id),
                "user_masked": _mask_user(user_id),
                "relationship_id": int(rel_id),
                "persona_id": int(persona_id),
                "snippet": snippet,
                "ai_mood": ai_mood,
                "mood_emoji": emoji,
            }
        )
    return {"chats": out, "count": len(out)}


async def compute_full_conversation(
    db: AsyncSession, user_id: int, limit: int = 100
) -> Dict[str, Any]:
    """Expanded modal view — last N messages across every relationship of a given user."""
    rows = (
        await db.execute(
            select(
                Message.id,
                Message.role,
                Message.content,
                Message.mood,
                Message.created_at,
                Relationship.persona_id,
            )
            .select_from(Message)
            .join(Relationship, Relationship.id == Message.relationship_id)
            .where(Relationship.user_id == user_id)
            .order_by(Message.created_at.desc())
            .limit(limit)
        )
    ).all()
    msgs = [
        {
            "id": int(mid),
            "role": role,
            "content": content,
            "mood": mood,
            "mood_emoji": MOOD_EMOJI.get(mood or "", ""),
            "ts_utc": ts.isoformat() if ts is not None else None,
            "persona_id": int(pid),
        }
        for mid, role, content, mood, ts, pid in rows
    ][::-1]  # chronological ascending in the modal
    return {"user_id": int(user_id), "user_masked": _mask_user(user_id), "messages": msgs}


# ---------------------------------------------------------------------------
# Safety feed — last 10 blocked messages
# ---------------------------------------------------------------------------


async def compute_safety_feed(db: AsyncSession, limit: int = 10) -> Dict[str, Any]:
    rows = (
        await db.execute(
            select(SafetyIncident).order_by(SafetyIncident.created_at.desc()).limit(limit)
        )
    ).scalars().all()
    feed = []
    for inc in rows:
        excerpt = (inc.raw_excerpt or "")[:40]
        if inc.raw_excerpt and len(inc.raw_excerpt) > 40:
            excerpt += "…"
        feed.append(
            {
                "id": inc.id,
                "ts_utc": inc.created_at.isoformat() if inc.created_at else None,
                "user_tg_id": int(inc.tg_id),
                "surface": inc.surface,
                "excerpt": excerpt,
                "rule": inc.matched_rule,
                "action": inc.action_taken,
            }
        )
    return {"incidents": feed, "count": len(feed)}


# ---------------------------------------------------------------------------
# Alerts — red banners
# ---------------------------------------------------------------------------


async def compute_alerts(db: AsyncSession) -> Dict[str, Any]:
    """Compute alert banners: health, error rate, revenue cliff."""
    now = datetime.now(timezone.utc)
    h1 = now - timedelta(hours=1)
    h24 = now - timedelta(hours=24)
    h48 = now - timedelta(hours=48)

    alerts: List[Dict[str, Any]] = []

    # Error rate = failed/refunded transactions / total transactions in last hour.
    hour_total = int(
        (await db.execute(select(func.count(Transaction.id)).where(Transaction.created_at >= h1))).scalar_one()
        or 0
    )
    hour_errors = int(
        (
            await db.execute(
                select(func.count(Transaction.id)).where(
                    Transaction.created_at >= h1,
                    Transaction.status.in_(["refunded", "failed", "error"]),
                )
            )
        ).scalar_one()
        or 0
    )
    err_rate = (hour_errors / hour_total) if hour_total > 0 else 0.0
    if err_rate > 0.05 and hour_total >= 5:
        alerts.append(
            {
                "level": "red",
                "code": "error_rate_high",
                "message": f"Error rate {err_rate*100:.1f}% in the last hour ({hour_errors}/{hour_total} tx)",
            }
        )

    # Revenue 24h vs previous 24h.
    rev_24h = float(
        (
            await db.execute(
                select(func.coalesce(func.sum(Transaction.usd_equivalent), 0.0)).where(
                    Transaction.status == "paid", Transaction.created_at >= h24
                )
            )
        ).scalar_one()
        or 0.0
    )
    rev_prev = float(
        (
            await db.execute(
                select(func.coalesce(func.sum(Transaction.usd_equivalent), 0.0)).where(
                    Transaction.status == "paid",
                    Transaction.created_at >= h48,
                    Transaction.created_at < h24,
                )
            )
        ).scalar_one()
        or 0.0
    )
    if rev_prev > 0 and rev_24h < rev_prev * 0.5:
        drop_pct = (1.0 - rev_24h / rev_prev) * 100.0
        alerts.append(
            {
                "level": "red",
                "code": "revenue_cliff",
                "message": f"Revenue dropped {drop_pct:.0f}% (24h: ${rev_24h:.2f} vs prev 24h: ${rev_prev:.2f})",
            }
        )

    # Health self-check: process is up by virtue of answering; surface the status flag.
    health = {"ok": True, "checked_at_utc": now.isoformat()}

    return {
        "alerts": alerts,
        "health": health,
        "error_rate_1h_pct": round(err_rate * 100.0, 2),
        "revenue_24h_usd": round(rev_24h, 2),
        "revenue_prev_24h_usd": round(rev_prev, 2),
    }


# ---------------------------------------------------------------------------
# Userbot farm extras — pending DM queue size estimate
# ---------------------------------------------------------------------------


def pending_dm_queue_size() -> int:
    """Best-effort count of queued DMs: scans traffic_infra/userbot/dm_queue.* or returns 0.

    No dedicated queue store yet — we approximate using the posting log's `prepared` rows
    (ready-to-send but not yet delivered).
    """
    try:
        from traffic_infra.userbot.farm_state import FarmStateStore

        store = FarmStateStore()
        log = store.read_recent_log(hours=24)
        return sum(1 for r in log if r.outcome == "prepared")
    except Exception:
        return 0
