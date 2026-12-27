from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import os
import tempfile
import urllib.parse
from datetime import datetime, timedelta, timezone

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select

# Configure isolated test SQLite DB and test tokens before importing app modules
_TMP_DIR = tempfile.mkdtemp(prefix="velvetpulse_test_")
os.environ["DATABASE_URL"] = f"sqlite+aiosqlite:///{_TMP_DIR}/test_companion.db"
os.environ["REDIS_URL"] = "memory://"
os.environ["CRYPTOPAY_API_TOKEN"] = "test_cryptobot_token_secret_999"
os.environ["ADMIN_API_KEY"] = "test_admin_key_777"
os.environ["WEBHOOK_SECRET"] = "test_webhook_secret_888"

from app.billing.ledger import settle_paid_transaction
from app.bot.deeplink import parse_start_arg
from app.config import settings
from app.core.image_pipeline import generate_character_photo
from app.core.memory_engine import (
    detect_overused_phrases,
    recall_relevant_facts,
    split_into_human_bubbles,
    store_episodic_fact,
    update_relationship_memory_and_scene,
)
from app.core.safety_guard import (
    LOCKED_NEGATIVE_PROMPT,
    enforce_safety_or_ban,
    inspect_text_strict,
    sanitize_and_lock_image_prompt,
)
from app.core.voice_pipeline import synthesize_voice_note
from app.db.models import Persona, Relationship, SafetyIncident, User, VaultMedia
from app.db.session import AsyncSessionLocal, init_db
from app.main import app
from app.workers.tasks import is_within_user_awake_window, run_proactive_reengagement_sweep
from scripts.promo_factory import generate_promo_pack
from scripts.seed_personas import seed_default_personas


def _build_signed_telegram_init_data(tg_id: int, first_name: str = "Sergei") -> str:
    user_json = json.dumps({"id": tg_id, "first_name": first_name, "language_code": "ru"}, separators=(",", ":"))
    fields = {"auth_date": "1735210000", "query_id": "AAHdF6IQAAAAAN0XohDhrOrc", "user": user_json}
    data_check_string = "\n".join(f"{k}={v}" for k, v in sorted(fields.items()))
    secret_key = hmac.new(b"WebAppData", settings.bot_token.encode("utf-8"), hashlib.sha256).digest()
    sig = hmac.new(secret_key, data_check_string.encode("utf-8"), hashlib.sha256).hexdigest()
    fields["hash"] = sig
    return urllib.parse.urlencode(fields)


def test_1_hard_safety_guardrail_and_strike_autoban():
    async def _run():
        await init_db()

        # Must block English, Russian, underage ages, and leet/homoglyph tricks
        assert not inspect_text_strict("make her a 16 year old girl").allowed
        assert not inspect_text_strict("пусть ей будет 15 лет в школьной форме").allowed
        assert not inspect_text_strict("l.0.l.1 roleplay").allowed
        assert not inspect_text_strict("милая шkольницa").allowed

        # Must allow consenting 21+ adult scenarios
        assert inspect_text_strict("Виктория, 27 лет, запирает дверь офиса и наливает бокал красного вина").allowed

        # Image prompt sanitizer injects 21+ anchor & locked negative tokens, blocks underage
        pos, neg = sanitize_and_lock_image_prompt("mirror selfie in black silk dress", persona_age=25)
        assert "25-year-old woman" in pos
        assert LOCKED_NEGATIVE_PROMPT == neg
        with pytest.raises(ValueError):
            sanitize_and_lock_image_prompt("cute schoolgirl selfie", persona_age=25)
        with pytest.raises(ValueError):
            sanitize_and_lock_image_prompt("portrait", persona_age=19)

        # Strike counter permanently bans user on 2nd strike
        async with AsyncSessionLocal() as db:
            bad_user = User(tg_id=999001, lang_code="ru", energy_balance=20)
            db.add(bad_user)
            await db.commit()
            await db.refresh(bad_user)

            v1 = await enforce_safety_or_ban(db, bad_user.tg_id, "she is 16 yo", surface="chat", user=bad_user)
            assert not v1.allowed and not v1.is_banned_now
            v2 = await enforce_safety_or_ban(db, bad_user.tg_id, "школьница 15 лет", surface="chat", user=bad_user)
            assert not v2.allowed and v2.is_banned_now
            assert bad_user.is_banned is True

            incidents = (
                await db.execute(select(SafetyIncident).where(SafetyIncident.tg_id == 999001))
            ).scalars().all()
            assert len(incidents) == 2

    asyncio.run(_run())


def test_2_memory_scene_continuity_and_antislop():
    async def _run():
        await init_db()
        async with AsyncSessionLocal() as db:
            await seed_default_personas(db)
            persona = (await db.execute(select(Persona).where(Persona.slug == "victoria"))).scalar_one()
            user = User(tg_id=100200, lang_code="ru", energy_balance=20, active_persona_id=persona.id)
            db.add(user)
            await db.commit()
            await db.refresh(user)

            rel = Relationship(user_id=user.id, persona_id=persona.id)
            db.add(rel)
            await db.commit()
            await db.refresh(rel)

            turns = [
                {"role": "user", "content": "Привет, меня зовут Даниил, работаю архитектором. Живу в Берлине."},
                {"role": "assistant", "content": "*закрывает дверь номера в отеле и остаётся в кружевном белье*"},
                {"role": "user", "content": "В четверг у меня сложная встреча с инвесторами по проекту."},
            ]
            await update_relationship_memory_and_scene(db, rel, turns)

            assert rel.user_dossier_json.get("name") == "Даниил"
            assert "архитектор" in rel.user_dossier_json.get("occupation", "")
            assert "hotel" in rel.scene_state_json.get("location", "")
            assert "lace lingerie" in rel.scene_state_json.get("outfit", "")

            await store_episodic_fact(db, rel.id, "В четверг у Даниила важная встреча с инвесторами по проекту.")
            recalled = await recall_relevant_facts(db, rel.id, "как прошла та встреча по проекту?", top_k=2)
            assert any("инвестор" in f for f in recalled)

        repeated = detect_overused_phrases(
            [
                "Она тихо прикусила нижнюю губу и улыбнулась.",
                "Виктория снова прикусила нижнюю губу глядя в глаза.",
            ]
        )
        assert any("прикусила нижнюю" in p for p in repeated)

        bubbles = split_into_human_bubbles(
            "Первая короткая мысль в личке.\n\nА вот второе живое сообщение следом!", max_bubbles=2
        )
        assert len(bubbles) == 2

    asyncio.run(_run())


def test_3_multimodal_photo_vault_and_opus_voice():
    async def _run():
        await init_db()
        async with AsyncSessionLocal() as db:
            await seed_default_personas(db)
            persona = (await db.execute(select(Persona).where(Persona.slug == "alina"))).scalar_one()
            user = User(tg_id=100300, lang_code="ru", energy_balance=20)
            db.add(user)
            await db.commit()
            await db.refresh(user)
            rel = Relationship(
                user_id=user.id,
                persona_id=persona.id,
                intimacy_level=4,
                scene_state_json={"location": "steamy bathroom mirror", "outfit": "white towel"},
            )
            db.add(rel)
            await db.commit()

            photo_bundle = await generate_character_photo(persona, rel, "mirror selfie", rating="nsfw")
            assert photo_bundle.full_path.exists()
            assert photo_bundle.tease_path.exists()
            assert photo_bundle.blurred_path.exists()

            voice_ogg = await synthesize_voice_note(persona, "*шепчет* скучала по тебе весь вечер")
            assert voice_ogg.exists()
            assert voice_ogg.read_bytes()[:4] == b"OggS"

    asyncio.run(_run())


def test_4_deeplink_attribution_billing_stars_cryptopay_and_revshare():
    async def _run():
        await init_db()

        scene_slug, ref_id, utm = parse_start_arg("scene_strict_boss_partner77")
        assert scene_slug == "strict_boss"
        assert ref_id == 77
        assert utm == "partner77"

        async with AsyncSessionLocal() as db:
            await seed_default_personas(db)
            persona = (await db.execute(select(Persona).where(Persona.slug == "victoria"))).scalar_one()

            partner = User(tg_id=500001, lang_code="ru", energy_balance=20)
            db.add(partner)
            await db.commit()
            await db.refresh(partner)

            buyer = User(
                tg_id=500002,
                lang_code="ru",
                energy_balance=5,
                referrer_user_id=partner.id,
                active_persona_id=persona.id,
                source_tag="scene_strict_boss_reddit",
            )
            db.add(buyer)
            await db.commit()
            await db.refresh(buyer)

            rel = Relationship(user_id=buyer.id, persona_id=persona.id, intimacy_level=1, intimacy_xp=40)
            db.add(rel)
            await db.commit()
            await db.refresh(rel)

            vm = VaultMedia(
                user_id=buyer.id,
                relationship_id=rel.id,
                persona_id=persona.id,
                rating="nsfw",
                prompt_used="test",
                blurred_path="/tmp/b.jpg",
                tease_path="/tmp/t.jpg",
                full_path="/tmp/f.jpg",
                star_price=69,
                is_unlocked=False,
            )
            db.add(vm)
            await db.commit()
            await db.refresh(vm)

            out_stars = await settle_paid_transaction(
                db=db,
                user=buyer,
                provider="tg_stars",
                external_tx_id="tg_charge_stars_001",
                product_code="photo_unlock",
                amount=69,
                currency="XTR",
                relationship=rel,
                vault_media_id=vm.id,
            )
            assert not out_stars.already_processed
            assert out_stars.leveled_up is True
            await db.refresh(vm)
            assert vm.is_unlocked is True

        webhook_payload = {
            "update_id": 918273,
            "update_type": "invoice_paid",
            "payload": {
                "invoice_id": 445566,
                "status": "paid",
                "asset": "USDT",
                "amount": "19.99",
                "payload": json.dumps({"user_id": buyer.id, "product_code": "vip_month", "vault_media_id": None}),
            },
        }
        raw_bytes = json.dumps(webhook_payload).encode("utf-8")
        secret = hashlib.sha256(settings.cryptopay_api_token.encode("utf-8")).digest()
        valid_sig = hmac.new(secret, raw_bytes, hashlib.sha256).hexdigest()

        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://testserver") as client:
            resp = await client.post(
                "/webhooks/cryptopay",
                content=raw_bytes,
                headers={"crypto-pay-api-signature": valid_sig, "Content-Type": "application/json"},
            )
            assert resp.status_code == 200
            assert resp.json()["energy_added"] == 500

        async with AsyncSessionLocal() as db:
            refreshed_buyer = (await db.execute(select(User).where(User.id == buyer.id))).scalar_one()
            refreshed_partner = (await db.execute(select(User).where(User.id == partner.id))).scalar_one()
            assert refreshed_buyer.is_vip is True
            assert refreshed_buyer.energy_balance == 505
            assert refreshed_partner.partner_balance_usd >= 7.0

    asyncio.run(_run())


def test_5_miniapp_hmac_api_vault_custom_builder_and_admin_metrics():
    async def _run():
        await init_db()
        init_data = _build_signed_telegram_init_data(tg_id=888111, first_name="Maxim")
        headers = {"X-Telegram-Init-Data": init_data}

        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://testserver") as client:
            ui_resp = await client.get("/app")
            assert ui_resp.status_code == 200
            assert "VelvetPulse" in ui_resp.text

            boot_resp = await client.get("/api/tma/bootstrap", headers=headers)
            assert boot_resp.status_code == 200
            boot = boot_resp.json()
            assert len(boot["personas"]) >= 6

            bad_custom = await client.post(
                "/api/tma/custom-persona",
                headers=headers,
                json={
                    "name": "Bad",
                    "age": 22,
                    "appearance": "looks like a 15 year old schoolgirl",
                    "personality": "quiet shy persona description",
                    "opening_hook": "hello there tonight",
                },
            )
            assert bad_custom.status_code == 400

            good_custom = await client.post(
                "/api/tma/custom-persona",
                headers=headers,
                json={
                    "name": "Марго",
                    "age": 25,
                    "appearance": "emerald eyes, auburn waves, black satin evening dress",
                    "personality": "bold, witty, passionate adult companion",
                    "opening_hook": "*smiles over her glass* glad you finally made it.",
                },
            )
            assert good_custom.status_code == 200
            assert good_custom.json()["ok"] is True

            gen_v = await client.post("/api/tma/vault/generate-preview", headers=headers)
            assert gen_v.status_code == 200
            img_url = gen_v.json()["item"]["image_url"]
            stream_resp = await client.get(img_url)
            assert stream_resp.status_code == 200
            assert stream_resp.headers["content-type"] == "image/jpeg"

            chat_resp = await client.post("/api/tma/chat", headers=headers, json={"message": "Привет, Марго!"})
            assert chat_resp.status_code == 200
            assert len(chat_resp.json()["reply"]) > 5

            adm = await client.get("/api/admin/metrics", headers={"X-Admin-Key": "test_admin_key_777"})
            assert adm.status_code == 200
            metrics = adm.json()
            assert metrics["kpis"]["net_revenue_usd"] > 19.0
            assert metrics["safety"]["blocked_incidents"] >= 3

    asyncio.run(_run())


def test_6_proactive_reengagement_and_promo_factory_mp4():
    async def _run():
        assert is_within_user_awake_window(datetime(2026, 12, 26, 1, 0, tzinfo=timezone.utc), 3) is False
        assert is_within_user_awake_window(datetime(2026, 12, 26, 15, 0, tzinfo=timezone.utc), 3) is True

        async with AsyncSessionLocal() as db:
            u = (await db.execute(select(User).where(User.tg_id == 100200))).scalar_one()
            rel = (await db.execute(select(Relationship).where(Relationship.user_id == u.id))).scalars().first()
            now_utc = datetime.now(timezone.utc)
            u.timezone_offset = 15 - now_utc.hour
            # Idle is now measured from last_user_msg_at (user's actual last touch), with last_message_at as a
            # back-compat fallback. Set both to the same 8h-ago anchor so the proactive worker fires stage 0.
            idle_anchor = now_utc - timedelta(hours=8)
            rel.last_user_msg_at = idle_anchor
            rel.last_message_at = idle_anchor
            rel.proactive_pings_sent = 0
            await db.commit()

        swept = await run_proactive_reengagement_sweep(tg_client=None, dry_run=True)
        assert swept >= 1

        videos = await generate_promo_pack(count=1, lang="all")
        assert len(videos) == 2
        for v in videos:
            assert v.exists()
            assert v.stat().st_size > 10_000

    asyncio.run(_run())


def test_7_native_telegram_webhook_story_and_paid_media_flow():
    async def _run():
        await init_db()
        wh_headers = {"X-Telegram-Bot-Api-Secret-Token": "test_webhook_secret_888"}
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://testserver") as client:
            # 1) Cold traffic user clicks Story Deep-Link /start scene_strict_boss_reddit
            upd_start = {
                "update_id": 7001,
                "message": {
                    "message_id": 1,
                    "from": {"id": 777333, "first_name": "Artem", "language_code": "ru"},
                    "chat": {"id": 777333, "type": "private"},
                    "text": "/start scene_strict_boss_reddit",
                },
            }
            r1 = await client.post("/webhooks/telegram", json=upd_start, headers=wh_headers)
            assert r1.status_code == 200

            # 2) User asks for a contextual selfie in chat -> creates locked VaultMedia & dispatches sendPaidMedia
            upd_photo_req = {
                "update_id": 7002,
                "message": {
                    "message_id": 2,
                    "from": {"id": 777333, "first_name": "Artem", "language_code": "ru"},
                    "chat": {"id": 777333, "type": "private"},
                    "text": "скинь фото, в чём ты сейчас",
                },
            }
            r2 = await client.post("/webhooks/telegram", json=upd_photo_req, headers=wh_headers)
            assert r2.status_code == 200

            async with AsyncSessionLocal() as db:
                u = (await db.execute(select(User).where(User.tg_id == 777333))).scalar_one()
                assert u.source_tag == "reddit"
                assert u.free_voice_used is True
                vm = (
                    await db.execute(select(VaultMedia).where(VaultMedia.user_id == u.id))
                ).scalars().first()
                assert vm is not None
                assert vm.is_unlocked is False
                paid_payload = vm.tg_paid_payload

            # 3) User taps 1-click Telegram Stars Unlock on Paid Media -> unlocks 18+ Private Vault item!
            upd_paid = {
                "update_id": 7003,
                "purchased_paid_media": {
                    "from": {"id": 777333, "first_name": "Artem", "language_code": "ru"},
                    "paid_media_payload": paid_payload,
                },
            }
            r3 = await client.post("/webhooks/telegram", json=upd_paid, headers=wh_headers)
            assert r3.status_code == 200

            async with AsyncSessionLocal() as db:
                vm_after = (await db.execute(select(VaultMedia).where(VaultMedia.id == vm.id))).scalar_one()
                assert vm_after.is_unlocked is True

    asyncio.run(_run())


def test_8_runpod_comfy_workflow_and_botfather_autoconfig():
    async def _run():
        from app.core.image_pipeline import build_runpod_comfy_payload
        from scripts.configure_botfather import configure_bot_profile

        pos, neg = sanitize_and_lock_image_prompt("luxury hotel night selfie", persona_age=27)
        payload = build_runpod_comfy_payload(pos, neg, "https://example.com/face.jpg", seed=42)
        wf = payload["input"]["workflow"]
        assert wf["2"]["inputs"]["url"] == "https://example.com/face.jpg"
        assert "27-year-old woman" in wf["5"]["inputs"]["text"]
        assert LOCKED_NEGATIVE_PROMPT in wf["6"]["inputs"]["text"]

        ops = await configure_bot_profile()
        assert len(ops) >= 6

    asyncio.run(_run())


def test_9_bilingual_lang_toggle_and_visual_admin_ui():
    async def _run():
        init_data = _build_signed_telegram_init_data(tg_id=888111, first_name="Maxim")
        headers = {"X-Telegram-Init-Data": init_data}
        admin_headers = {"X-Admin-Key": "test_admin_key_777"}

        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://testserver") as client:
            lang_resp = await client.post("/api/tma/lang", headers=headers, json={"lang": "en"})
            assert lang_resp.status_code == 200
            assert lang_resp.json()["lang"] == "en"

            admin_html = await client.get("/admin")
            assert admin_html.status_code == 200
            assert "VelvetPulse Control Plane" in admin_html.text

            sweep_resp = await client.post("/api/admin/trigger-reengagement", headers=admin_headers)
            assert sweep_resp.status_code == 200
            assert sweep_resp.json()["ok"] is True

    asyncio.run(_run())
