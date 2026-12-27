from __future__ import annotations

import hmac
from typing import Any, Dict, Optional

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
