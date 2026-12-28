from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Optional

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.billing.catalog import ProductSpec, get_product
from app.config import settings
from app.core.intimacy import compute_level_for_xp
from app.db.models import Relationship, Transaction, User, VaultMedia

logger = logging.getLogger(__name__)

# Sentry-alike alert prefix — grep production logs for money-flow anomalies that
# would otherwise fail silently (unknown product code, cross-user vault settle, race).
_FAIL_LOUD_TAG = "VELVETPULSE_PAYMENT_ALERT"


class TripwireNotEligibleError(ValueError):
    """Raised when a user tries to redeem the one-time welcome tripwire after their first paid transaction."""


def assert_welcome_tripwire_eligible(user: User, product_code: str) -> None:
    """One-shot gate: the 99 Stars Welcome Tripwire is only redeemable when the user has zero paid history.

    Called from both /checkout (refuses invoice creation) and settle_paid_transaction (defense in depth).
    """
    if product_code != "welcome_tripwire":
        return
    if (user.total_stars_spent or 0) > 0 or (user.total_usd_spent or 0.0) > 0.0:
        raise TripwireNotEligibleError(
            "welcome_tripwire is a one-time new-user offer and this user already has paid history"
        )


@dataclass
class SettlementOutcome:
    already_processed: bool
    transaction: Transaction
    product: ProductSpec
    energy_added: int
    new_intimacy_level: int
    leveled_up: bool
    unlocked_vault_id: Optional[int]


async def settle_paid_transaction(
    db: AsyncSession,
    *,
    user: User,
    provider: str,  # tg_stars | cryptopay | sbp
    external_tx_id: str,
    product_code: str,
    amount: float,
    currency: str,
    relationship: Optional[Relationship] = None,
    vault_media_id: Optional[int] = None,
    extra_payload: Optional[Dict[str, Any]] = None,
) -> SettlementOutcome:
    """
    Idempotently records payment, grants energy / VIP / Vault unlock / Intimacy XP,
    applies Crypto +25% bonus when paid via CryptoPay, and credits 35% Partner RevShare.
    """
    existing = (
        await db.execute(select(Transaction).where(Transaction.external_tx_id == external_tx_id))
    ).scalar_one_or_none()
    product = get_product(product_code)
    if product is None:
        # Fail-loudly in production logs: webhook referenced a product that isn't in our
        # catalog. Either catalog drift or forgery. ERROR-level so on-call sees it.
        logger.error(
            "%s unknown_product_code provider=%s external_tx_id=%s product_code=%r user_id=%s amount=%s currency=%s",
            _FAIL_LOUD_TAG,
            provider,
            external_tx_id,
            product_code,
            user.id,
            amount,
            currency,
        )
        raise ValueError(f"Unknown product_code: {product_code}")

    # Server-side defense-in-depth: one-shot welcome tripwire cannot be re-redeemed after first paid tx.
    # Re-processing an already-paid tx is still fine (idempotent short-circuit below handles webhook retries).
    if existing is None or existing.status != "paid":
        assert_welcome_tripwire_eligible(user, product.code)

    if existing is not None and existing.status == "paid":
        lvl = relationship.intimacy_level if relationship else 1
        return SettlementOutcome(
            already_processed=True,
            transaction=existing,
            product=product,
            energy_added=0,
            new_intimacy_level=lvl,
            leveled_up=False,
            unlocked_vault_id=existing.vault_media_id,
        )

    # Calculate USD net equivalent for analytics & RevShare
    if currency == "XTR":
        usd_equiv = round(amount * settings.stars_to_usd_net_rate, 4)
        user.total_stars_spent = (user.total_stars_spent or 0) + int(amount)
    elif currency in ("USDT", "USD"):
        usd_equiv = round(float(amount), 4)
        user.total_usd_spent = round((user.total_usd_spent or 0.0) + usd_equiv, 4)
    elif currency == "TON":
        usd_equiv = round(float(amount) * 5.2, 4)
        user.total_usd_spent = round((user.total_usd_spent or 0.0) + usd_equiv, 4)
    elif currency == "RUB":
        usd_equiv = round(float(amount) / 92.0, 4)
        user.total_usd_spent = round((user.total_usd_spent or 0.0) + usd_equiv, 4)
    else:
        usd_equiv = round(float(amount), 4)

    # CryptoPay +25% energy incentive (0% Apple fee -> higher bonus for user)
    energy_to_add = product.energy_grant
    if provider == "cryptopay" and energy_to_add > 0:
        bonus_mult = 1.0 + (settings.crypto_bonus_pct / 100.0)
        energy_to_add = int(round(energy_to_add * bonus_mult))
    user.energy_balance = (user.energy_balance or 0) + energy_to_add

    # VIP extension
    if product.vip_days > 0:
        now = datetime.now(timezone.utc)
        base_dt = user.vip_until
        if base_dt is not None:
            if base_dt.tzinfo is None:
                base_dt = base_dt.replace(tzinfo=timezone.utc)
            if base_dt < now:
                base_dt = now
        else:
            base_dt = now
        user.vip_until = base_dt + timedelta(days=product.vip_days)

    # Unlock VaultMedia if applicable — strict IDOR guard: only the owning user may unlock.
    unlocked_vault_id_resolved: Optional[int] = None
    if vault_media_id is not None:
        vm = (
            await db.execute(
                select(VaultMedia).where(
                    VaultMedia.id == vault_media_id,
                    VaultMedia.user_id == user.id,
                )
            )
        ).scalar_one_or_none()
        if vm is not None:
            vm.is_unlocked = True
            vm.unlock_source = provider
            unlocked_vault_id_resolved = vm.id
        else:
            logger.warning(
                "settle_paid_transaction: vault_media_id=%s does not belong to user_id=%s; unlock skipped",
                vault_media_id,
                user.id,
            )

    # Intimacy XP progression & gift scene mutation
    leveled_up = False
    new_level = 1
    if relationship is None and user.active_persona_id:
        relationship = (
            await db.execute(
                select(Relationship).where(
                    Relationship.user_id == user.id,
                    Relationship.persona_id == user.active_persona_id,
                )
            )
        ).scalar_one_or_none()

    if relationship is not None:
        old_level = relationship.intimacy_level
        relationship.intimacy_xp = (relationship.intimacy_xp or 0) + product.intimacy_xp_grant
        new_level = compute_level_for_xp(relationship.intimacy_xp)
        relationship.intimacy_level = new_level
        leveled_up = new_level > old_level

        if product.kind == "gift" and product.gift_scene_prompt:
            scene = dict(relationship.scene_state_json or {})
            if product.code == "gift_lingerie":
                scene["outfit"] = "sheer black lace lingerie set"
            elif product.code == "gift_hotel":
                scene["location"] = "luxury high-floor penthouse suite overlooking night city lights"
            elif product.code == "gift_wine":
                scene["mood"] = "tipsy warm romantic candlelight"
            relationship.scene_state_json = scene

    # Partner RevShare (35% lifetime attribution)
    partner_id = user.referrer_user_id
    partner_commission = 0.0
    if partner_id and partner_id != user.id and usd_equiv > 0:
        partner = (await db.execute(select(User).where(User.id == partner_id))).scalar_one_or_none()
        if partner is not None:
            partner_commission = round(usd_equiv * (settings.partner_revshare_pct / 100.0), 4)
            partner.partner_balance_usd = round((partner.partner_balance_usd or 0.0) + partner_commission, 4)
            partner.partner_total_earned_usd = round(
                (partner.partner_total_earned_usd or 0.0) + partner_commission, 4
            )

    if existing is not None:
        existing.status = "paid"
        existing.partner_user_id = partner_id
        existing.partner_commission_usd = partner_commission
        existing.usd_equivalent = usd_equiv
        tx = existing
    else:
        tx = Transaction(
            user_id=user.id,
            partner_user_id=partner_id,
            partner_commission_usd=partner_commission,
            provider=provider,
            external_tx_id=external_tx_id,
            product_code=product.code,
            vault_media_id=vault_media_id,
            amount=amount,
            currency=currency,
            usd_equivalent=usd_equiv,
            status="paid",
            payload_json=extra_payload or {},
        )
        db.add(tx)

    try:
        await db.commit()
    except IntegrityError as exc:
        # Concurrent-webhook race: another worker inserted a Transaction with the same
        # external_tx_id (DB UNIQUE) between our SELECT and INSERT. Rollback drops the
        # energy/VIP/vault mutations so no double-credit is applied.
        await db.rollback()
        winner = (
            await db.execute(select(Transaction).where(Transaction.external_tx_id == external_tx_id))
        ).scalar_one_or_none()
        logger.warning(
            "%s concurrent_settle_race external_tx_id=%s provider=%s user_id=%s err=%s",
            _FAIL_LOUD_TAG,
            external_tx_id,
            provider,
            user.id,
            exc.__class__.__name__,
        )
        if winner is None:
            raise
        return SettlementOutcome(
            already_processed=True,
            transaction=winner,
            product=product,
            energy_added=0,
            new_intimacy_level=relationship.intimacy_level if relationship else 1,
            leveled_up=False,
            unlocked_vault_id=winner.vault_media_id,
        )
    await db.refresh(tx)

    return SettlementOutcome(
        already_processed=False,
        transaction=tx,
        product=product,
        energy_added=energy_to_add,
        new_intimacy_level=new_level,
        leveled_up=leveled_up,
        unlocked_vault_id=unlocked_vault_id_resolved,
    )
