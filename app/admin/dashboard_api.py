from __future__ import annotations

import hmac
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, Header, HTTPException
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.db.models import Message, SafetyIncident, Transaction, User, VaultMedia
from app.db.session import get_db

router = APIRouter(prefix="/api/admin", tags=["Admin Analytics"])


def require_admin_key(x_admin_key: Optional[str] = Header(default=None)) -> None:
    if not x_admin_key or not hmac.compare_digest(x_admin_key, settings.admin_api_key):
        raise HTTPException(status_code=401, detail="Invalid X-Admin-Key")


@router.get("/metrics", dependencies=[Depends(require_admin_key)])
async def get_admin_dashboard_metrics(db: AsyncSession = Depends(get_db)) -> Dict[str, Any]:
    total_users = (await db.execute(select(func.count(User.id)))).scalar_one()
    banned_users = (await db.execute(select(func.count(User.id)).where(User.is_banned.is_(True)))).scalar_one()
    paying_users = (
        await db.execute(
            select(func.count(func.distinct(Transaction.user_id))).where(Transaction.status == "paid")
        )
    ).scalar_one()

    net_revenue_usd = (
        await db.execute(
            select(func.coalesce(func.sum(Transaction.usd_equivalent), 0.0)).where(Transaction.status == "paid")
        )
    ).scalar_one()

    partner_commissions_usd = (
        await db.execute(
            select(func.coalesce(func.sum(Transaction.partner_commission_usd), 0.0)).where(
                Transaction.status == "paid"
            )
        )
    ).scalar_one()

    # Revenue split by payment rail (Stars vs CryptoPay vs SBP)
    rail_rows = (
        await db.execute(
            select(
                Transaction.provider,
                func.count(Transaction.id),
                func.coalesce(func.sum(Transaction.usd_equivalent), 0.0),
            )
            .where(Transaction.status == "paid")
            .group_by(Transaction.provider)
        )
    ).all()
    revenue_by_provider = {
        prov: {"tx_count": int(cnt), "usd_net": round(float(usd), 2)} for prov, cnt, usd in rail_rows
    }

    # UTM / Story Deep-Link Cohort performance
    utm_rows = (
        await db.execute(
            select(
                func.coalesce(User.source_tag, "organic"),
                func.count(User.id),
                func.coalesce(func.sum(User.total_stars_spent), 0),
                func.coalesce(func.sum(User.total_usd_spent), 0.0),
            )
            .group_by(func.coalesce(User.source_tag, "organic"))
            .order_by(func.count(User.id).desc())
            .limit(20)
        )
    ).all()
    cohorts = [
        {
            "source_tag": tag,
            "users": int(u_cnt),
            "stars_spent": int(stars_sum),
            "fiat_crypto_usd": round(float(usd_sum), 2),
        }
        for tag, u_cnt, stars_sum, usd_sum in utm_rows
    ]

    # Compute GPU & LLM unit cost estimate
    total_tokens = (
        await db.execute(select(func.coalesce(func.sum(Message.tokens_used), 0)))
    ).scalar_one()
    total_photos = (await db.execute(select(func.count(VaultMedia.id)))).scalar_one()
    unlocked_photos = (
        await db.execute(select(func.count(VaultMedia.id)).where(VaultMedia.is_unlocked.is_(True)))
    ).scalar_one()

    est_llm_cost_usd = round((float(total_tokens) / 1_000_000.0) * 0.65, 4)
    est_img_cost_usd = round(float(total_photos) * 0.03, 4)
    total_infra_cost = round(est_llm_cost_usd + est_img_cost_usd, 4)

    safety_blocks = (await db.execute(select(func.count(SafetyIncident.id)))).scalar_one()

    arpu = round(float(net_revenue_usd) / total_users, 3) if total_users > 0 else 0.0
    arppu = round(float(net_revenue_usd) / paying_users, 3) if paying_users > 0 else 0.0
    conversion_pct = round((paying_users / total_users) * 100.0, 2) if total_users > 0 else 0.0

    return {
        "kpis": {
            "total_users": int(total_users),
            "paying_users": int(paying_users),
            "conversion_to_pay_pct": conversion_pct,
            "net_revenue_usd": round(float(net_revenue_usd), 2),
            "partner_revshare_accrued_usd": round(float(partner_commissions_usd), 2),
            "gross_profit_after_ai_and_partners_usd": round(
                float(net_revenue_usd) - float(partner_commissions_usd) - total_infra_cost, 2
            ),
            "arpu_usd": arpu,
            "arppu_usd": arppu,
        },
        "unit_costs": {
            "total_llm_tokens": int(total_tokens),
            "est_llm_cost_usd": est_llm_cost_usd,
            "photos_generated": int(total_photos),
            "photos_unlocked": int(unlocked_photos),
            "est_gpu_image_cost_usd": est_img_cost_usd,
        },
        "revenue_by_provider": revenue_by_provider,
        "utm_cohorts": cohorts,
        "safety": {
            "blocked_incidents": int(safety_blocks),
            "banned_users": int(banned_users),
        },
    }


@router.get("/cohorts", dependencies=[Depends(require_admin_key)])
async def get_cohort_ltv_panel(db: AsyncSession = Depends(get_db)) -> Dict[str, Any]:
    """D30/D60/D90 cumulative USD revenue per source_tag cohort.

    Cohort date = user.created_at (first touch). Aging buckets measure days since created_at.
    Revenue attribution runs through Transaction.user_id -> User.source_tag.
    """
    now = datetime.now(timezone.utc)

    # One query joins everything once; we aggregate in Python to avoid dialect-specific window funcs.
    rows = (
        await db.execute(
            select(
                func.coalesce(User.source_tag, "organic"),
                User.id,
                User.created_at,
                Transaction.usd_equivalent,
                Transaction.created_at,
            )
            .select_from(User)
            .outerjoin(
                Transaction,
                (Transaction.user_id == User.id) & (Transaction.status == "paid"),
            )
        )
    ).all()

    # tag -> { user_id -> {"created_at": datetime, "age_days": int, "revenue_by_age": [(age_days, usd)]} }
    cohorts: Dict[str, Dict[int, Dict[str, Any]]] = {}
    for tag, user_id, user_created, tx_usd, tx_created in rows:
        if user_created is None:
            continue
        user_created_dt = user_created if user_created.tzinfo else user_created.replace(tzinfo=timezone.utc)
        user_age_days = int((now - user_created_dt).total_seconds() / 86400)
        bucket = cohorts.setdefault(tag, {})
        entry = bucket.setdefault(
            user_id,
            {"created_at": user_created_dt, "age_days": user_age_days, "revenue_by_age": []},
        )
        if tx_usd is not None and tx_created is not None:
            tx_created_dt = tx_created if tx_created.tzinfo else tx_created.replace(tzinfo=timezone.utc)
            revenue_age = int((tx_created_dt - user_created_dt).total_seconds() / 86400)
            if revenue_age >= 0:
                entry["revenue_by_age"].append((revenue_age, float(tx_usd)))

    def _cumulative_within(entries: List[Dict[str, Any]], window_days: int) -> tuple[float, int]:
        """Sum USD revenue from users whose age >= window_days, counted only up to day `window_days`.

        Returns (cumulative_usd, matured_user_count). An "empty but matured" cohort still returns 0 USD.
        """
        matured = [e for e in entries if e["age_days"] >= window_days]
        usd_sum = 0.0
        for e in matured:
            for age, usd in e["revenue_by_age"]:
                if age <= window_days:
                    usd_sum += usd
        return round(usd_sum, 2), len(matured)

    out: List[Dict[str, Any]] = []
    for tag, by_user in cohorts.items():
        entries = list(by_user.values())
        total_users = len(entries)
        if total_users == 0:
            continue
        d30_usd, d30_matured = _cumulative_within(entries, 30)
        d60_usd, d60_matured = _cumulative_within(entries, 60)
        d90_usd, d90_matured = _cumulative_within(entries, 90)
        d30_arpu = round(d30_usd / d30_matured, 3) if d30_matured > 0 else 0.0
        d60_arpu = round(d60_usd / d60_matured, 3) if d60_matured > 0 else 0.0
        d90_arpu = round(d90_usd / d90_matured, 3) if d90_matured > 0 else 0.0
        out.append(
            {
                "source_tag": tag,
                "cohort_users": total_users,
                "d30": {"matured_users": d30_matured, "usd": d30_usd, "arpu_usd": d30_arpu},
                "d60": {"matured_users": d60_matured, "usd": d60_usd, "arpu_usd": d60_arpu},
                "d90": {"matured_users": d90_matured, "usd": d90_usd, "arpu_usd": d90_arpu},
            }
        )
    out.sort(key=lambda r: r["cohort_users"], reverse=True)
    return {"generated_at_utc": now.isoformat(), "cohorts": out}


@router.get("/experiments", dependencies=[Depends(require_admin_key)])
async def get_experiments_panel(db: AsyncSession = Depends(get_db)) -> Dict[str, Any]:
    """Merge the experiment registry with live funnel per arm source_tag.

    Reads `traffic_infra/experiments/registry.yaml` for the hypothesis definitions, then joins
    User + Transaction + Message per `utm_source_tag(experiment, arm)` to surface current
    verdict per arm without having to run the harvester CLI.
    """
    from traffic_infra.experiments.registry import load_registry
    from traffic_infra.experiments.significance import FunnelObservation, verdict_for_arm
    from traffic_infra.experiments.utm_builder import utm_source_tag
    from app.db.models import Message as DbMessage, Relationship

    registry = load_registry()
    experiments_out: List[Dict[str, Any]] = []
    for exp in registry.values():
        arm_rows: List[Dict[str, Any]] = []
        for arm in exp.arms:
            source_tag = utm_source_tag(exp, arm)
            starts = int(
                (
                    await db.execute(
                        select(func.count(User.id)).where(User.source_tag == source_tag)
                    )
                ).scalar_one()
                or 0
            )
            msg_count_sub = (
                select(Relationship.user_id, func.count(DbMessage.id).label("c"))
                .join(DbMessage, DbMessage.relationship_id == Relationship.id)
                .group_by(Relationship.user_id)
            ).subquery()
            activated = int(
                (
                    await db.execute(
                        select(func.count(User.id))
                        .select_from(User)
                        .join(msg_count_sub, msg_count_sub.c.user_id == User.id)
                        .where(msg_count_sub.c.c >= 3, User.source_tag == source_tag)
                    )
                ).scalar_one()
                or 0
            )
            paid_users = int(
                (
                    await db.execute(
                        select(func.count(func.distinct(Transaction.user_id)))
                        .select_from(Transaction)
                        .join(User, User.id == Transaction.user_id)
                        .where(Transaction.status == "paid", User.source_tag == source_tag)
                    )
                ).scalar_one()
                or 0
            )
            net_usd = float(
                (
                    await db.execute(
                        select(func.coalesce(func.sum(Transaction.usd_equivalent), 0.0))
                        .join(User, User.id == Transaction.user_id)
                        .where(Transaction.status == "paid", User.source_tag == source_tag)
                    )
                ).scalar_one()
                or 0.0
            )
            obs = FunnelObservation(
                source_tag=source_tag,
                starts=starts,
                activated=activated,
                paid_users=paid_users,
                net_revenue_usd=net_usd,
            )
            verdict = verdict_for_arm(
                obs,
                primary_metric=exp.primary_metric,
                success_threshold=exp.success_threshold,
                kill_threshold=exp.kill_threshold,
                kill_min_samples=exp.kill_min_samples,
            )
            arm_rows.append(
                {
                    "arm_name": arm.name,
                    "source_tag": source_tag,
                    "starts": starts,
                    "activated": activated,
                    "paid_users": paid_users,
                    "net_revenue_usd": round(net_usd, 2),
                    "cr1_pct": round(obs.cr1_pct, 3),
                    "rpv_usd": round(obs.rpv_usd, 4),
                    "verdict": verdict.verdict,
                    "verdict_note": verdict.note,
                }
            )
        experiments_out.append(
            {
                "id": exp.id,
                "hypothesis": exp.hypothesis,
                "channel": exp.channel,
                "primary_metric": exp.primary_metric,
                "success_threshold": exp.success_threshold,
                "kill_threshold": exp.kill_threshold,
                "arms": arm_rows,
            }
        )
    experiments_out.sort(key=lambda e: e["id"])
    return {"experiments": experiments_out, "count": len(experiments_out)}


@router.get("/userbot", dependencies=[Depends(require_admin_key)])
async def get_userbot_farm_panel() -> Dict[str, Any]:
    """Live farm stats: accounts by state, recent actions, per-account funnel.

    Merges FarmStateStore (account health + posting log) with per-account source_tag funnel
    (reads User+Transaction by `source_tag` LIKE 'tg_dm_<account_id>_%' etc.) so one dashboard
    answers both "is this account alive" and "is this account making money".
    """
    from traffic_infra.userbot.farm_state import FarmStateStore

    store = FarmStateStore()
    stats = store.compute_stats()
    accounts = store.list_accounts()

    # Per-account recent activity summary from the posting log.
    log_24h = store.read_recent_log(hours=24)
    by_acc_24h: Dict[str, Dict[str, int]] = {}
    for row in log_24h:
        acc_bucket = by_acc_24h.setdefault(row.account_id, {"actions": 0, "delivered": 0, "dry_run": 0, "errors": 0})
        acc_bucket["actions"] += 1
        if row.outcome == "delivered":
            acc_bucket["delivered"] += 1
        elif row.outcome in ("dry_run", "prepared"):
            acc_bucket["dry_run"] += 1
        elif row.outcome in ("error", "flood_wait", "banned"):
            acc_bucket["errors"] += 1

    account_rows: List[Dict[str, Any]] = []
    for acc in accounts:
        rec = by_acc_24h.get(acc.account_id, {"actions": 0, "delivered": 0, "dry_run": 0, "errors": 0})
        account_rows.append(
            {
                "account_id": acc.account_id,
                "platform": acc.platform,
                "state": acc.state,
                "proxy_label": acc.proxy_label,
                "cost_usd": acc.cost_usd,
                "actions_today": acc.actions_today,
                "actions_total": acc.actions_total,
                "strikes": acc.strikes,
                "flood_wait_until": acc.flood_wait_until,
                "activity_24h": rec,
                "last_action_at": acc.last_action_at,
                "notes": acc.notes,
            }
        )

    recent_log_rows = [
        {
            "ts_utc": r.ts_utc,
            "account_id": r.account_id,
            "platform": r.platform,
            "action": r.action,
            "target": r.target,
            "source_tag": r.source_tag,
            "outcome": r.outcome,
        }
        for r in log_24h[-80:]
    ]

    return {
        "stats": {
            "total_accounts": stats.total_accounts,
            "by_state": stats.by_state,
            "actions_24h": stats.actions_24h,
            "actions_7d": stats.actions_7d,
            "accounts_in_cooldown": stats.accounts_in_cooldown,
            "accounts_burned": stats.accounts_burned,
        },
        "accounts": sorted(account_rows, key=lambda r: (r["platform"], r["account_id"])),
        "recent_log": recent_log_rows,
    }


@router.post("/trigger-reengagement", dependencies=[Depends(require_admin_key)])
async def admin_trigger_reengagement() -> Dict[str, Any]:
    from app.workers.tasks import run_proactive_reengagement_sweep

    sent = await run_proactive_reengagement_sweep(dry_run=not settings.has_real_bot_token)
    return {"ok": True, "dispatched_pings": sent}


@router.post("/generate-promos", dependencies=[Depends(require_admin_key)])
async def admin_generate_promos(lang: str = "all", count: int = 2) -> Dict[str, Any]:
    from scripts.promo_factory import generate_promo_pack

    videos = await generate_promo_pack(count=max(1, min(6, count)), lang=lang)
    return {"ok": True, "rendered_files": [str(v.name) for v in videos]}
