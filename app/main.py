from __future__ import annotations

import asyncio
import hmac
import json
import logging
import os
from datetime import datetime, timezone
from contextlib import asynccontextmanager
from typing import Any, Dict, Optional

from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from pathlib import Path
from fastapi.responses import FileResponse, HTMLResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import select, text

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

# GZip BEFORE CORS so compressed bodies still pick up CORS headers at the edge.
# Threshold 512 bytes: skip the tiny JSON (/health, /lang, toggles) where gzip is net-negative.
app.add_middleware(GZipMiddleware, minimum_size=512, compresslevel=6)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ------------------------------------------------------------------
# Static-asset caching: Mini App bundle is immutable within a deploy,
# so slap a long max-age on /app/*.{js,css,html} and let browsers &
# CDN edge nodes do the work. Dynamic API responses stay uncached.
# ------------------------------------------------------------------
_STATIC_EXT_CACHE = {
    ".js": "public, max-age=86400, stale-while-revalidate=604800",
    ".css": "public, max-age=86400, stale-while-revalidate=604800",
    ".woff2": "public, max-age=31536000, immutable",
    ".woff": "public, max-age=31536000, immutable",
    ".ttf": "public, max-age=31536000, immutable",
    ".otf": "public, max-age=31536000, immutable",
    ".svg": "public, max-age=86400",
    ".png": "public, max-age=86400",
    ".jpg": "public, max-age=86400",
    ".webp": "public, max-age=86400",
}


@app.middleware("http")
async def _attach_static_cache_headers(request: Request, call_next):
    response = await call_next(request)
    path = request.url.path
    # Only tag static deliveries; /api/* and webhooks stay fresh.
    if path.startswith(("/app/", "/static/")) or path in {"/robots.txt", "/sitemap.xml"}:
        for ext, header in _STATIC_EXT_CACHE.items():
            if path.endswith(ext):
                response.headers.setdefault("Cache-Control", header)
                break
        else:
            # HTML shells — short cache so a redeploy propagates fast.
            if path.endswith(".html") or path.endswith("/"):
                response.headers.setdefault("Cache-Control", "public, max-age=300")
    return response


app.include_router(tma_router)
app.include_router(admin_router)


@app.get("/health")
async def health_check() -> Dict[str, Any]:
    """Fast liveness probe used by Render & the GitHub keep-alive cron.

    MUST stay cheap — no DB, no outbound. For deep readiness use /ready.
    """
    return {
        "status": "ok",
        "app": settings.app_name,
        "safe_stars_mode": settings.safe_stars_mode,
        "bot_configured": settings.has_real_bot_token,
        "engine": "aiogram_3" if dp_instance is not None else "native_httpx_dispatcher",
    }


@app.get("/ready")
async def readiness_check() -> Dict[str, Any]:
    """Deep readiness probe: DB reachable, bot token configured, one LLM provider usable.

    Returns 200 with per-component ok/fail map. Non-200 would hide failures from the
    keep-alive cron, so we always 200 and let the caller inspect the body.
    """
    checks: Dict[str, Any] = {"db": False, "bot_token": False, "llm_provider": False}
    try:
        async with AsyncSessionLocal() as db:
            await db.execute(text("SELECT 1"))
        checks["db"] = True
    except Exception as exc:  # pragma: no cover — surfaced in body
        checks["db_error"] = str(exc)[:160]

    checks["bot_token"] = bool(settings.has_real_bot_token)

    # LLM provider reachability: cheapllm subprocess OR openrouter key presence.
    try:
        from app.core.cheapllm_adapter import _router_path as _cheap_path

        if _cheap_path() is not None or settings.openrouter_api_key:
            checks["llm_provider"] = True
    except Exception:
        checks["llm_provider"] = bool(settings.openrouter_api_key)

    checks["ready"] = all([checks["db"], checks["bot_token"], checks["llm_provider"]])
    return checks


@app.get("/", response_class=HTMLResponse)
async def landing() -> HTMLResponse:
    """Public landing page at the root — SEO + direct hits."""
    landing_path = Path(__file__).resolve().parent / "static" / "landing" / "index.html"
    if landing_path.exists():
        return HTMLResponse(landing_path.read_text(encoding="utf-8"))
    return HTMLResponse(
        "<h1>VelvetPulse</h1><p>Открой в Telegram: "
        "<a href='https://t.me/the_velvetpulse_bot'>@the_velvetpulse_bot</a></p>"
    )


@app.get("/indexnow_key.txt", response_class=PlainTextResponse)
async def indexnow_key() -> PlainTextResponse:
    """Serve IndexNow verification key file at site root."""
    key_path = Path(__file__).resolve().parent / "static" / "indexnow_key.txt"
    if key_path.exists():
        return PlainTextResponse(key_path.read_text().strip())
    return PlainTextResponse("missing", status_code=404)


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
        # Fail-loudly: an unsigned or mis-signed POST hit our money endpoint. Credit nothing.
        logger.error(
            "VELVETPULSE_PAYMENT_ALERT cryptopay_webhook_bad_signature bytes=%d sig_present=%s",
            len(raw_body),
            bool(crypto_pay_api_signature),
        )
        raise HTTPException(status_code=403, detail="Invalid CryptoPay signature")

    try:
        body = json.loads(raw_body.decode("utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        logger.error("VELVETPULSE_PAYMENT_ALERT cryptopay_webhook_malformed_body: %s", exc)
        raise HTTPException(status_code=400, detail="Malformed body") from exc

    if body.get("update_type") != "invoice_paid":
        return {"ok": True, "ignored": True}

    invoice = body.get("payload") or {}
    try:
        custom = json.loads(invoice.get("payload") or "{}")
        user_id = int(custom["user_id"])
        product_code = str(custom["product_code"])
        vault_media_id = custom.get("vault_media_id")
    except (ValueError, KeyError, TypeError) as exc:
        logger.error(
            "VELVETPULSE_PAYMENT_ALERT cryptopay_webhook_missing_fields invoice_id=%s err=%s",
            invoice.get("invoice_id"),
            exc,
        )
        raise HTTPException(status_code=400, detail="Missing/invalid custom payload") from exc

    async with AsyncSessionLocal() as db:
        user = (await db.execute(select(User).where(User.id == user_id))).scalar_one_or_none()
        if user is None:
            # Orphan webhook: paid invoice came in but we have no user row.
            logger.error(
                "VELVETPULSE_PAYMENT_ALERT cryptopay_orphan_user user_id=%s invoice_id=%s amount=%s",
                user_id,
                invoice.get("invoice_id"),
                invoice.get("amount"),
            )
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
        logger.error(
            "VELVETPULSE_PAYMENT_ALERT sbp_webhook_bad_signature bytes=%d sig_present=%s",
            len(raw_body),
            bool(x_sbp_signature),
        )
        raise HTTPException(status_code=403, detail="Invalid SBP webhook signature")

    try:
        data = json.loads(raw_body.decode("utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        logger.error("VELVETPULSE_PAYMENT_ALERT sbp_webhook_malformed_body: %s", exc)
        raise HTTPException(status_code=400, detail="Malformed body") from exc

    if data.get("status") != "paid":
        return {"ok": True, "ignored": True}

    order_id = str(data["order_id"])
    parts = order_id.split("_")
    if len(parts) < 5:
        logger.error("VELVETPULSE_PAYMENT_ALERT sbp_malformed_order_id order_id=%r", order_id)
        raise HTTPException(status_code=400, detail="Malformed SBP order_id")
    try:
        user_id = int(parts[1])
        vault_raw = int(parts[-2])
    except ValueError as exc:
        logger.error("VELVETPULSE_PAYMENT_ALERT sbp_unparseable_order_id order_id=%r: %s", order_id, exc)
        raise HTTPException(status_code=400, detail="Malformed SBP order_id") from exc
    product_code = "_".join(parts[2:-2])

    async with AsyncSessionLocal() as db:
        user = (await db.execute(select(User).where(User.id == user_id))).scalar_one_or_none()
        if user is None:
            logger.error(
                "VELVETPULSE_PAYMENT_ALERT sbp_orphan_user user_id=%s order_id=%s amount=%s",
                user_id,
                order_id,
                data.get("amount_rub"),
            )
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
            suffix = candidate.suffix.lower()
            if suffix in (".js", ".mjs"):
                media_type = "application/javascript"
            elif suffix == ".css":
                media_type = "text/css"
            elif suffix == ".woff2":
                media_type = "font/woff2"
            elif suffix == ".woff":
                media_type = "font/woff"
            elif suffix == ".svg":
                media_type = "image/svg+xml"
            elif suffix in (".png", ".jpg", ".jpeg", ".webp", ".gif"):
                media_type = f"image/{suffix.lstrip('.').replace('jpg', 'jpeg')}"
            return FileResponse(candidate, media_type=media_type)
    index_file = base_resolved / "index.html"
    if index_file.exists():
        return FileResponse(index_file, media_type="text/html")
    return HTMLResponse("<h3>Mini App bundle not built yet.</h3>", status_code=200)


# =========================================================================
# Public ops surfaces: /metrics, /go/<code>, legal pages, robots, sitemap.
# All read-only, no auth, safe to expose to the internet.
# =========================================================================

from fastapi.responses import RedirectResponse  # noqa: E402

from app.core import analytics as _analytics  # noqa: E402
from app.core import errors as _errors  # noqa: E402

_errors.install_fastapi_exception_handler(app)

LEGAL_DIR = BASE_DIR / "app" / "static" / "legal"


def _public_base() -> str:
    base = os.environ.get("PUBLIC_BASE_URL", "").strip()
    if base:
        return base.rstrip("/")
    if settings.webapp_public_url:
        return settings.webapp_public_url.rstrip("/").rsplit("/app", 1)[0]
    return ""


@app.get("/metrics", response_class=PlainTextResponse)
async def prometheus_metrics() -> str:
    """Prometheus text exposition v0. Scrape with no auth — only counts, no PII."""
    from sqlalchemy import func, select as _select

    from app.db.models import (
        Message as _Msg,
        SafetyIncident as _SI,
        Transaction as _Tx,
        User as _U,
        VaultMedia as _VM,
    )

    lines: list[str] = []
    async with AsyncSessionLocal() as db:
        total_users = (await db.execute(_select(func.count(_U.id)))).scalar_one()
        banned = (await db.execute(_select(func.count(_U.id)).where(_U.is_banned.is_(True)))).scalar_one()
        paid_tx = (
            await db.execute(_select(func.count(_Tx.id)).where(_Tx.status == "paid"))
        ).scalar_one()
        net_usd = (
            await db.execute(
                _select(func.coalesce(func.sum(_Tx.usd_equivalent), 0.0)).where(_Tx.status == "paid")
            )
        ).scalar_one()
        total_msgs = (await db.execute(_select(func.count(_Msg.id)))).scalar_one()
        total_photos = (await db.execute(_select(func.count(_VM.id)))).scalar_one()
        unlocked = (
            await db.execute(_select(func.count(_VM.id)).where(_VM.is_unlocked.is_(True)))
        ).scalar_one()
        safety = (await db.execute(_select(func.count(_SI.id)))).scalar_one()

    def _m(name: str, help_: str, value: float, type_: str = "gauge") -> None:
        lines.append(f"# HELP {name} {help_}")
        lines.append(f"# TYPE {name} {type_}")
        lines.append(f"{name} {value}")

    _m("velvetpulse_users_total", "Total registered users", float(total_users))
    _m("velvetpulse_users_banned", "Banned users", float(banned))
    _m("velvetpulse_transactions_paid_total", "Paid transactions", float(paid_tx), "counter")
    _m("velvetpulse_revenue_usd_net", "Net USD-equivalent revenue booked", float(net_usd))
    _m("velvetpulse_messages_total", "All messages (user+assistant)", float(total_msgs), "counter")
    _m("velvetpulse_vault_photos_total", "Generated vault photos", float(total_photos), "counter")
    _m("velvetpulse_vault_photos_unlocked", "Unlocked vault photos", float(unlocked), "counter")
    _m("velvetpulse_safety_incidents_total", "Safety filter triggers", float(safety), "counter")

    by_event = _analytics.summarise_by_event(window_hours=24)
    for ev, cnt in sorted(by_event.items()):
        lines.append(f'velvetpulse_events_24h{{event="{ev}"}} {cnt}')
    lines.append("")
    return "\n".join(lines)


@app.get("/go/{code}")
async def partner_short_link(code: str) -> RedirectResponse:
    """Partner short link. ``/go/<code>`` -> ``t.me/<bot>?start=ref_<code>``.

    Also fires an analytics event so partner link clicks show up in /admin/events.
    """
    code_clean = "".join(c for c in code if c.isalnum() or c in "_-")[:32]
    if not code_clean:
        raise HTTPException(status_code=400, detail="bad code")
    try:
        await _analytics.log_event("partner_shared", source="short_link", code=code_clean)
    except Exception:
        pass
    target = f"https://t.me/{settings.bot_username}?start=ref_{code_clean}"
    return RedirectResponse(url=target, status_code=302)


@app.get("/privacy", response_class=HTMLResponse, response_model=None)
async def legal_privacy():
    f = LEGAL_DIR / "privacy.html"
    if f.exists():
        return FileResponse(f, media_type="text/html")
    return HTMLResponse("<h1>Privacy</h1><p>Policy page is being prepared.</p>", status_code=200)


@app.get("/terms", response_class=HTMLResponse, response_model=None)
async def legal_terms():
    f = LEGAL_DIR / "terms.html"
    if f.exists():
        return FileResponse(f, media_type="text/html")
    return HTMLResponse("<h1>Terms</h1><p>Terms page is being prepared.</p>", status_code=200)


@app.get("/2257", response_class=HTMLResponse, response_model=None)
async def legal_2257():
    """US 18 U.S.C. § 2257 record-keeping compliance statement (AI-generated imagery).

    We produce no imagery depicting real human performers — every character is a
    synthetic persona generated by a text-to-image diffusion model. This page
    documents the non-applicability of §2257 to synthetic content while making
    our 21+ gate, Safety Policy and content provenance explicit.
    """
    f = LEGAL_DIR / "2257.html"
    if f.exists():
        return FileResponse(f, media_type="text/html")
    return HTMLResponse("<h1>18 U.S.C. § 2257 Statement</h1><p>Statement is being prepared.</p>", status_code=200)


@app.get("/robots.txt", response_class=PlainTextResponse)
async def robots_txt() -> str:
    base = _public_base()
    sitemap_line = f"Sitemap: {base}/sitemap.xml\n" if base else ""
    return (
        "User-agent: *\n"
        "Disallow: /api/\n"
        "Disallow: /webhooks/\n"
        "Disallow: /admin\n"
        "Disallow: /app\n"
        "Allow: /\n"
        "Allow: /privacy\n"
        "Allow: /terms\n"
        "Allow: /2257\n"
        f"{sitemap_line}"
    )


@app.get("/sitemap.xml", response_class=PlainTextResponse)
async def sitemap_xml() -> PlainTextResponse:
    base = _public_base() or "https://the-velvetpulse.example"
    urls = ["/", "/privacy", "/terms", "/2257"]
    body = ['<?xml version="1.0" encoding="UTF-8"?>', '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">']
    for u in urls:
        body.append(f"  <url><loc>{base}{u}</loc></url>")
    body.append("</urlset>")
    return PlainTextResponse("\n".join(body), media_type="application/xml")


# -------- Graceful shutdown & scheduler boot --------


_scheduler_task: Optional[asyncio.Task] = None


async def _internal_scheduler_loop() -> None:
    """Minimal dependency-free scheduler.

    - Every 24h: snapshot sqlite + data/ to data/backups/, keep last 14.
    - Every 24h at ~09:00 UTC: write a daily digest to data/digests/YYYY-MM-DD.md
      and (if OWNER_TG_CHAT_ID set) DM it to the owner.
    - Every 5 min: health self-check — if DB unreachable 3 times in a row, DM owner.
    """
    import subprocess
    from datetime import date as _date

    consecutive_failures = 0
    last_backup_day: Optional[str] = None
    last_digest_day: Optional[str] = None

    while True:
        try:
            now = datetime.now(timezone.utc)
            today = now.strftime("%Y-%m-%d")

            # Daily sqlite backup (SQLite only — Postgres has pg_dump; opt-in via script).
            if settings.database_url.startswith("sqlite") and last_backup_day != today:
                try:
                    backup_script = BASE_DIR / "scripts" / "backup_db.sh"
                    if backup_script.exists():
                        subprocess.Popen(
                            ["bash", str(backup_script)],
                            cwd=str(BASE_DIR),
                            stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL,
                        )
                        last_backup_day = today
                except Exception as exc:
                    logger.warning("scheduler: backup failed: %s", exc)

            # Daily digest at ~09:00 UTC
            if now.hour >= 9 and last_digest_day != today:
                try:
                    from scripts.daily_digest import generate_and_dispatch

                    await generate_and_dispatch()
                    last_digest_day = today
                except Exception as exc:
                    logger.warning("scheduler: digest failed: %s", exc)

            # Health self-check
            try:
                async with AsyncSessionLocal() as db:
                    await db.execute(select(User.id).limit(1))
                consecutive_failures = 0
            except Exception as exc:
                consecutive_failures += 1
                logger.warning("scheduler: health probe failed (%d): %s", consecutive_failures, exc)
                if consecutive_failures == 3:
                    try:
                        from app.core.errors import _dm_owner  # type: ignore[attr-defined]

                        await _dm_owner(
                            "<b>[VelvetPulse] health alert</b>\nDB unreachable 3 times in a row from the internal scheduler."
                        )
                    except Exception:
                        pass
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logger.warning("scheduler: tick failed: %s", exc)

        try:
            await asyncio.sleep(300)  # 5 minutes
        except asyncio.CancelledError:
            raise


@app.on_event("startup")
async def _start_scheduler() -> None:
    global _scheduler_task
    if os.environ.get("ENABLE_SCHEDULER", "1") in {"0", "false", "no"}:
        return
    if _scheduler_task is None or _scheduler_task.done():
        _scheduler_task = asyncio.create_task(_internal_scheduler_loop())


@app.on_event("shutdown")
async def _graceful_shutdown() -> None:
    """SIGTERM-safe teardown — Render redeploy sends SIGTERM, we flush then let uvicorn close."""
    global _scheduler_task
    if _scheduler_task is not None and not _scheduler_task.done():
        _scheduler_task.cancel()
        try:
            await _scheduler_task
        except (asyncio.CancelledError, Exception):
            pass
    try:
        await engine_dispose()
    except Exception:
        pass


async def engine_dispose() -> None:
    from app.db.session import engine as _engine
    await _engine.dispose()
