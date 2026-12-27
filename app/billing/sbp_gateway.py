from __future__ import annotations

import hashlib
import hmac
import urllib.parse
import uuid
from typing import Optional

from app.billing.catalog import get_product
from app.config import settings


def create_sbp_payment_link(
    product_code: str,
    user_id: int,
    vault_media_id: Optional[int] = None,
) -> dict:
    product = get_product(product_code)
    if not product:
        raise ValueError(f"Unknown product: {product_code}")

    order_id = f"sbp_{user_id}_{product.code}_{vault_media_id or 0}_{uuid.uuid4().hex[:8]}"
    base_url = settings.sbp_payment_base_url or "https://pay.gateway.example/sbp"
    params = urllib.parse.urlencode(
        {
            "order_id": order_id,
            "amount_rub": product.rub_price,
            "desc": product.title_ru,
        }
    )
    return {
        "order_id": order_id,
        "amount_rub": product.rub_price,
        "pay_url": f"{base_url}?{params}",
    }


def verify_sbp_webhook_signature(raw_body: bytes, signature_header: str, secret: Optional[str] = None) -> bool:
    key = (secret if secret is not None else settings.sbp_webhook_secret).encode("utf-8")
    if not key or not signature_header:
        return False
    expected = hmac.new(key, raw_body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature_header.strip())
