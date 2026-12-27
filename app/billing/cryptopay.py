from __future__ import annotations

import hashlib
import hmac
import json
import uuid
from typing import Any, Dict, Optional

import httpx

from app.billing.catalog import get_product
from app.config import settings


def verify_cryptopay_signature(raw_body: bytes, signature_header: str, api_token: Optional[str] = None) -> bool:
    """
    Official @CryptoBot webhook authentication:
    secret = SHA256(api_token), signature = HMAC_SHA256(secret, raw_body).
    """
    token = api_token if api_token is not None else settings.cryptopay_api_token
    if not token or not signature_header:
        return False
    secret = hashlib.sha256(token.encode("utf-8")).digest()
    expected = hmac.new(secret, raw_body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature_header.strip())


async def create_cryptopay_invoice(
    product_code: str,
    user_id: int,
    asset: str = "USDT",
    vault_media_id: Optional[int] = None,
) -> Dict[str, Any]:
    product = get_product(product_code)
    if not product:
        raise ValueError(f"Unknown product: {product_code}")

    amount = product.usd_price if asset == "USDT" else round(product.usd_price / 5.2, 2)
    custom_payload = json.dumps(
        {"product_code": product.code, "user_id": user_id, "vault_media_id": vault_media_id}
    )

    if not settings.cryptopay_api_token:
        mock_id = f"dev_crypto_{uuid.uuid4().hex[:10]}"
        return {
            "invoice_id": mock_id,
            "pay_url": f"https://t.me/CryptoBot?start={mock_id}",
            "amount": str(amount),
            "asset": asset,
            "bonus_pct": settings.crypto_bonus_pct,
        }

    async with httpx.AsyncClient(timeout=15.0) as client:
        resp = await client.post(
            f"{settings.cryptopay_base_url}/createInvoice",
            headers={"Crypto-Pay-API-Token": settings.cryptopay_api_token},
            json={
                "asset": asset,
                "amount": str(amount),
                "description": f"{product.title_en} (+{settings.crypto_bonus_pct}% Crypto Bonus)",
                "payload": custom_payload,
                "expires_in": 3600,
            },
        )
        resp.raise_for_status()
        data = resp.json()
        if not data.get("ok"):
            raise RuntimeError(f"CryptoPay error: {data}")
        res = data["result"]
        return {
            "invoice_id": str(res["invoice_id"]),
            "pay_url": res.get("bot_invoice_url") or res.get("pay_url"),
            "amount": str(amount),
            "asset": asset,
            "bonus_pct": settings.crypto_bonus_pct,
        }
