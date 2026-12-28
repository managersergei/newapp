from __future__ import annotations

import hashlib
import hmac
import json
import time
import urllib.parse
from typing import Any, Dict, Optional

from fastapi import Depends, Header, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.db.models import User
from app.db.session import get_db


def verify_telegram_webapp_init_data(
    init_data: str,
    bot_token: Optional[str] = None,
    max_age_seconds: Optional[int] = None,
) -> Dict[str, Any]:
    """
    Validates Telegram Mini App initData using official WebAppData HMAC-SHA256 derivation:
    secret_key = HMAC_SHA256("WebAppData", bot_token)
    """
    token = bot_token or settings.bot_token
    parsed = dict(urllib.parse.parse_qsl(init_data, keep_blank_values=True))
    received_hash = parsed.pop("hash", None)
    if not received_hash:
        raise ValueError("Missing hash in initData")

    data_check_string = "\n".join(f"{k}={v}" for k, v in sorted(parsed.items()))
    secret_key = hmac.new(b"WebAppData", token.encode("utf-8"), hashlib.sha256).digest()
    computed_hash = hmac.new(secret_key, data_check_string.encode("utf-8"), hashlib.sha256).hexdigest()

    if not hmac.compare_digest(computed_hash, received_hash):
        raise ValueError("Invalid initData HMAC signature")

    if max_age_seconds is not None:
        auth_ts = int(parsed.get("auth_date") or "0")
        if auth_ts <= 0 or (time.time() - auth_ts) > max_age_seconds:
            raise ValueError("Expired initData auth_date")

    user_raw = parsed.get("user")
    if not user_raw:
        raise ValueError("Missing user object in initData")
    return json.loads(user_raw)


async def get_current_webapp_user(
    x_telegram_init_data: Optional[str] = Header(default=None),
    dev_tg_id: Optional[int] = Query(default=None),
    db: AsyncSession = Depends(get_db),
) -> User:
    tg_user_data: Optional[Dict[str, Any]] = None
    is_prod = settings.env.lower() == "production"

    if x_telegram_init_data:
        try:
            # 300-second window in prod — kills replay of a stolen initData while leaving dev/testing
            # free to use a pinned auth_date for deterministic signatures.
            max_age = settings.init_data_max_age_seconds if is_prod else None
            tg_user_data = verify_telegram_webapp_init_data(x_telegram_init_data, max_age_seconds=max_age)
        except ValueError as exc:
            raise HTTPException(status_code=401, detail=str(exc)) from exc
    elif settings.allow_dev_webapp_auth and not is_prod:
        tg_user_data = {
            "id": dev_tg_id or 777000,
            "username": "local_preview_user",
            "first_name": "Alex",
            "language_code": "ru",
        }
    else:
        raise HTTPException(status_code=401, detail="Missing X-Telegram-Init-Data header")

    tg_id = int(tg_user_data["id"])
    user = (await db.execute(select(User).where(User.tg_id == tg_id))).scalar_one_or_none()
    if user is None:
        raw_lang = str(tg_user_data.get("language_code", "ru")).lower()
        lang = "ru" if raw_lang.startswith(("ru", "uk", "be", "kk")) else "en"
        user = User(
            tg_id=tg_id,
            username=tg_user_data.get("username"),
            first_name=tg_user_data.get("first_name"),
            lang_code=lang,
            energy_balance=settings.free_start_energy,
        )
        db.add(user)
        await db.commit()
        await db.refresh(user)
    else:
        user.touch_activity()
        await db.commit()

    if user.is_banned:
        raise HTTPException(status_code=403, detail="Account suspended for safety policy violation")
    return user
