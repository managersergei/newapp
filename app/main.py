from __future__ import annotations

import asyncio
import hmac
import json
import logging
from contextlib import asynccontextmanager
from typing import Any, Dict, Optional

from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import select

from app.admin.dashboard_api import router as admin_router
from app.billing.cryptopay import verify_cryptopay_signature
from app.billing.ledger import settle_paid_transaction
from app.billing.sbp_gateway import verify_sbp_webhook_signature
from app.bot.native_dispatcher import NativeTelegramDispatcher
from app.bot.native_tg_client import NativeTelegramClient
from app.config import BASE_DIR, settings
from app.core.redis_store import state_store
from app.db.models import Persona, User
from app.db.session import AsyncSessionLocal, init_db
from app.webapp_api.routes import router as tma_router

logger = logging.getLogger(__name__)

STATIC_MINIAPP_DIR = BASE_DIR / "app" / "static" / "miniapp"
STATIC_ADMIN_DIR = BASE_DIR / "app" / "static" / "admin"

bot_instance: Any = None
dp_instance: Any = None
native_client: Optional[NativeTelegramClient] = None
native_dispatcher: Optional[NativeTelegramDispatcher] = None
polling_task: Optional[asyncio.Task] = None


def get_native_dispatcher() -> NativeTelegramDispatcher:
    global native_client, native_dispatcher
    if native_dispatcher is None:
        native_client = NativeTelegramClient()
        native_dispatcher = NativeTelegramDispatcher(native_client)
    return native_dispatcher


@asynccontextmanager
async def lifespan(app: FastAPI):
    global bot_instance, dp_instance, native_client, native_dispatcher, polling_task
    await init_db()
    await state_store.connect()

    async with AsyncSessionLocal() as db:
        has_any = (await db.execute(select(Persona.id).limit(1))).scalar_one_or_none()
        if has_any is None:
            from scripts.seed_personas import seed_default_personas

            await seed_default_personas(db)

    get_native_dispatcher()

    try:
        from app.bot.setup import create_bot_and_dispatcher

        bot_instance, dp_instance = create_bot_and_dispatcher()
        if settings.has_real_bot_token:
            if settings.webhook_url:
                await bot_instance.set_webhook(
                    url=f"{settings.webhook_url.rstrip('/')}/webhooks/telegram",
                    secret_token=settings.webhook_secret,
                )
            else:
                polling_task = asyncio.create_task(dp_instance.start_polling(bot_instance))
    except ImportError:
        logger.info("Using built-in zero-dependency NativeTelegramDispatcher.")
        if settings.has_real_bot_token and native_client and native_dispatcher:
            if settings.webhook_url:
                await native_client.call(
                    "setWebhook",
                    {
                        "url": f"{settings.webhook_url.rstrip('/')}/webhooks/telegram",
                        "secret_token": settings.webhook_secret,
                    },
                )
            else:
                polling_task = asyncio.create_task(native_dispatcher.start_polling())

    yield

    if polling_task is not None:
        polling_task.cancel()
    if bot_instance is not None:
        await bot_instance.session.close()
    if native_client is not None:
        await native_client.close()
    await state_store.close()


app = FastAPI(
    title="VelvetPulse Autonomous AI Companion & TMA",
    version="1.2.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(tma_router)
app.include_router(admin_router)


@app.get("/health")
async def health_check() -> Dict[str, Any]:
    return {
        "status": "ok",
        "app": settings.app_name,
        "safe_stars_mode": settings.safe_stars_mode,
        "bot_configured": settings.has_real_bot_token,
        "engine": "aiogram_3" if dp_instance is not None else "native_httpx_dispatcher",
    }


@app.post("/webhooks/telegram")
async def telegram_webhook(
    request: Request,
    x_telegram_bot_api_secret_token: Optional[str] = Header(default=None),
) -> Dict[str, bool]:
    if not x_telegram_bot_api_secret_token or not hmac.compare_digest(
        x_telegram_bot_api_secret_token, settings.webhook_secret
    ):
        raise HTTPException(status_code=401, detail="Invalid webhook secret")

    payload = await request.json()
    if bot_instance is not None and dp_instance is not None:
        from aiogram.types import Update

        update = Update.model_validate(payload, context={"bot": bot_instance})
        await dp_instance.feed_update(bot_instance, update)
        return {"ok": True}

    disp = get_native_dispatcher()
    await disp.process_update(payload)
    return {"ok": True}


@app.post("/webhooks/cryptopay")
async def cryptopay_webhook(
    request: Request,
    crypto_pay_api_signature: Optional[str] = Header(default=None),
) -> Dict[str, Any]:
    raw_body = await request.body()
    if not verify_cryptopay_signature(raw_body, crypto_pay_api_signature or ""):
        raise HTTPException(status_code=401, detail="Invalid CryptoPay signature")

    body = json.loads(raw_body.decode("utf-8"))
    if body.get("update_type") != "invoice_paid":
        return {"ok": True, "ignored": True}

    invoice = body.get("payload") or {}
    custom = json.loads(invoice.get("payload") or "{}")
    user_id = int(custom["user_id"])
    product_code = str(custom["product_code"])
    vault_media_id = custom.get("vault_media_id")

    async with AsyncSessionLocal() as db:
        user = (await db.execute(select(User).where(User.id == user_id))).scalar_one_or_none()
        if user is None:
            raise HTTPException(status_code=404, detail="User not found")
        outcome = await settle_paid_transaction(
            db=db,
            user=user,
            provider="cryptopay",
            external_tx_id=f"cryptopay_{invoice['invoice_id']}",
            product_code=product_code,
            amount=float(invoice["amount"]),
            currency=str(invoice.get("asset", "USDT")),
            vault_media_id=int(vault_media_id) if vault_media_id else None,
            extra_payload=invoice,
        )
    return {"ok": True, "energy_added": outcome.energy_added}


@app.post("/webhooks/sbp")
async def sbp_webhook(
    request: Request,
    x_sbp_signature: Optional[str] = Header(default=None),
) -> Dict[str, Any]:
    raw_body = await request.body()
    if not verify_sbp_webhook_signature(raw_body, x_sbp_signature or ""):
        raise HTTPException(status_code=401, detail="Invalid SBP webhook signature")

    data = json.loads(raw_body.decode("utf-8"))
    if data.get("status") != "paid":
        return {"ok": True, "ignored": True}

    order_id = str(data["order_id"])
    parts = order_id.split("_")
    if len(parts) < 5:
        raise HTTPException(status_code=400, detail="Malformed SBP order_id")
    user_id = int(parts[1])
    vault_raw = int(parts[-2])
    product_code = "_".join(parts[2:-2])

    async with AsyncSessionLocal() as db:
        user = (await db.execute(select(User).where(User.id == user_id))).scalar_one_or_none()
        if user is None:
            raise HTTPException(status_code=404, detail="User not found")
        outcome = await settle_paid_transaction(
            db=db,
            user=user,
            provider="sbp",
            external_tx_id=order_id,
            product_code=product_code,
            amount=float(data.get("amount_rub", 0)),
            currency="RUB",
            vault_media_id=vault_raw if vault_raw > 0 else None,
            extra_payload=data,
        )
    return {"ok": True, "energy_added": outcome.energy_added}


if (STATIC_MINIAPP_DIR / "assets").exists():
    app.mount("/app/assets", StaticFiles(directory=STATIC_MINIAPP_DIR / "assets"), name="miniapp_assets")


@app.get("/admin", response_class=HTMLResponse)
async def serve_admin_dashboard():
    admin_html = STATIC_ADMIN_DIR / "index.html"
    if admin_html.exists():
        return FileResponse(admin_html, media_type="text/html")
    return HTMLResponse("<h3>Admin UI missing</h3>", status_code=404)


@app.get("/app", response_class=HTMLResponse)
@app.get("/app/{rest_of_path:path}", response_class=HTMLResponse)
async def serve_miniapp(rest_of_path: str = ""):
    base_resolved = STATIC_MINIAPP_DIR.resolve()
    if rest_of_path:
        candidate = (STATIC_MINIAPP_DIR / rest_of_path).resolve()
        if not candidate.is_relative_to(base_resolved):
            raise HTTPException(status_code=403, detail="Forbidden path")
        if candidate.is_file():
            media_type = None
            if candidate.suffix == ".js":
                media_type = "application/javascript"
            elif candidate.suffix == ".css":
                media_type = "text/css"
            return FileResponse(candidate, media_type=media_type)
    index_file = base_resolved / "index.html"
    if index_file.exists():
        return FileResponse(index_file, media_type="text/html")
    return HTMLResponse("<h3>Mini App bundle not built yet.</h3>", status_code=200)
