from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import os
import tempfile
import urllib.parse
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select

# Configure isolated test SQLite DB and test tokens before importing app modules.
# BOT_TOKEN is explicitly forced to a PLACEHOLDER so settings.has_real_bot_token returns False
# and native_tg_client stays in dry-mode — tests must never hit api.telegram.org.
# OPENROUTER_API_KEY cleared so the local simulator path is used (no cheapllm subprocess either —
# cheapllm_adapter._router_path only activates when CHEAPLLM_ROUTER_PATH is explicitly set).
_TMP_DIR = tempfile.mkdtemp(prefix="velvetpulse_test_")
os.environ["DATABASE_URL"] = f"sqlite+aiosqlite:///{_TMP_DIR}/test_companion.db"
os.environ["REDIS_URL"] = "memory://"
os.environ["BOT_TOKEN"] = "1234567890:TEST_PLACEHOLDER_TOKEN"
os.environ["CRYPTOPAY_API_TOKEN"] = "test_cryptobot_token_secret_999"
os.environ["ADMIN_API_KEY"] = "test_admin_key_777"
os.environ["WEBHOOK_SECRET"] = "test_webhook_secret_888"
os.environ["OPENROUTER_API_KEY"] = ""
os.environ.pop("CHEAPLLM_ROUTER_PATH", None)

from app.billing.catalog import PRODUCTS, get_product
from app.billing.ledger import TripwireNotEligibleError, assert_welcome_tripwire_eligible, settle_paid_transaction
from app.bot.deeplink import parse_start_arg
from app.config import settings
from app.core.image_pipeline import generate_character_photo
from app.core.llm_router import _parse_control_tags, _simulate_local_in_character_reply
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
from app.core.streak import claim_daily, get_streak_status, reward_for_day
from app.core.video_note_pipeline import synthesize_video_note
from app.core.voice_pipeline import synthesize_voice_note
from app.db.models import MemoryFact, Message as DbMessage, Persona, Relationship, SafetyIncident, Transaction, User, VaultMedia
from app.db.session import AsyncSessionLocal, init_db
from app.main import app
from app.workers.tasks import is_within_user_awake_window, run_proactive_reengagement_sweep
from scripts.promo_factory import generate_promo_pack
from scripts.seed_personas import seed_default_personas
from traffic_infra.experiments import (
    FunnelObservation,
    build_arm_links,
    load_registry,
    two_proportion_z_test,
    verdict_for_arm,
    wilson_ci,
)
from traffic_infra.experiments.runner import generate_assets_plan, start_experiment
from traffic_infra.optimizer.funnel_analyzer import analyze_funnel_by_source
from traffic_infra.partner_kit import build_partner_pack
from traffic_infra.prelander import build_prelander_set
from traffic_infra.publishers.adult_ad_planner import build_adult_plan
from traffic_infra.publishers.discord_outreach import build_posts as build_discord_posts
from traffic_infra.publishers.email_sequence_builder import build_sequence as build_email_sequence
from traffic_infra.publishers.google_ads_planner import build_plan as build_gads_plan
from traffic_infra.publishers.influencer_outreach import build_outreach as build_influencer_outreach
from traffic_infra.publishers.native_ad_planner import build_native_plan
from traffic_infra.publishers.pinterest_planner import build_pin_plan
from traffic_infra.publishers.push_ad_planner import build_push_plan
from traffic_infra.publishers.reddit_poster import build_reddit_plan
from traffic_infra.publishers.seo_brief_generator import generate_briefs as build_seo_briefs
from traffic_infra.publishers.tg_showcase import build_week_queue as build_showcase_queue
from traffic_infra.publishers.vk_poster import build_vk_plan
from traffic_infra.publishers.x_poster import build_x_plan
from traffic_infra.publishers.youtube_shorts_planner import build_shorts_plan
from traffic_infra.userbot.farm_state import AccountSession, FarmStateStore, PostingLog
from traffic_infra.userbot.tg_dm_blaster import plan_run as tg_dm_plan_run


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


# ==========================================================================================================
# v2.0 — Extended E2E coverage (tests 10..20)
# ==========================================================================================================


def test_10_llm_control_tags_parse_mood_thought_choices():
    """Simulator + parser must emit and extract <mood>/<thought>/<choices> for every user intent."""
    async def _run():
        await init_db()
        async with AsyncSessionLocal() as db:
            await seed_default_personas(db)
            persona = (await db.execute(select(Persona).where(Persona.slug == "victoria"))).scalar_one()
            # Minimal in-memory relationship (no DB insert — just the fields the pipeline reads).
            rel = Relationship(
                user_id=0,
                persona_id=persona.id,
                intimacy_level=2,
                intimacy_xp=120,
            )
            rel.scene_state_json = {"location": "office", "outfit": "silk blouse"}
            rel.user_dossier_json = {}

            raw = _simulate_local_in_character_reply(persona, rel, "скинь фото", "ru")
            parsed = _parse_control_tags(raw, "скинь фото", rel)
            assert parsed.trigger_photo is True
            assert parsed.mood in {"aroused", "teasing", "composed", "flustered", "playful", "intriguing"}
            assert parsed.inner_thought and len(parsed.inner_thought) > 5
            assert 2 <= len(parsed.suggested_choices) <= 3
            assert all(2 <= len(c) <= 48 for c in parsed.suggested_choices)
            # Reply text must not contain the raw tags anymore
            for tag in ("<mood>", "<thought>", "<choices>", "<photo"):
                assert tag not in parsed.reply_text

    asyncio.run(_run())


def test_11_reveal_thought_energy_gate_and_idor():
    """Reveal thought: free when VIP or L>=3; otherwise -1 Energy; refused for someone else's message."""
    async def _run():
        await init_db()
        init_data = _build_signed_telegram_init_data(tg_id=700001, first_name="Reader")
        headers = {"X-Telegram-Init-Data": init_data}
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://testserver") as client:
            # bootstrap auto-creates the Relationship for the default active persona; reuse it.
            await client.get("/api/tma/bootstrap", headers=headers)
            async with AsyncSessionLocal() as db:
                u = (await db.execute(select(User).where(User.tg_id == 700001))).scalar_one()
                u.is_banned = False
                u.vip_until = None
                u.energy_balance = 5
                existing_rel = (
                    await db.execute(
                        select(Relationship).where(
                            Relationship.user_id == u.id,
                            Relationship.persona_id == u.active_persona_id,
                        )
                    )
                ).scalar_one()
                existing_rel.intimacy_level = 1
                existing_rel.intimacy_xp = 0
                await db.commit()

            chat_resp = await client.post("/api/tma/chat", headers=headers, json={"message": "привет, что думаешь"})
            assert chat_resp.status_code == 200
            data = chat_resp.json()
            assert data["has_hidden_thought"] is True
            assert data["thought_revealed"] is False  # L1 non-VIP -> locked
            assert data["inner_thought"] is None
            msg_id = data["assistant_message_id"]

            # Unlock costs 1 Energy
            energy_before = data["energy_balance"]
            rev = await client.post("/api/tma/reveal-thought", headers=headers, json={"message_id": msg_id})
            assert rev.status_code == 200
            rev_data = rev.json()
            assert rev_data["inner_thought"]
            assert rev_data["energy_balance"] == energy_before - 1

            # Second call is idempotent (already revealed) and does not charge again.
            rev2 = await client.post("/api/tma/reveal-thought", headers=headers, json={"message_id": msg_id})
            assert rev2.status_code == 200
            assert rev2.json()["energy_balance"] == energy_before - 1

            # IDOR: a different user cannot read a stranger's inner thought.
            other_init = _build_signed_telegram_init_data(tg_id=700002, first_name="Stranger")
            other_h = {"X-Telegram-Init-Data": other_init}
            await client.get("/api/tma/bootstrap", headers=other_h)
            idor = await client.post("/api/tma/reveal-thought", headers=other_h, json={"message_id": msg_id})
            assert idor.status_code == 403

    asyncio.run(_run())


def test_12_daily_streak_claim_idempotency_and_progression():
    async def _run():
        await init_db()
        async with AsyncSessionLocal() as db:
            u = User(tg_id=710001, lang_code="ru", energy_balance=0)
            db.add(u)
            await db.commit()
            await db.refresh(u)

            # Day 1 claim
            now = datetime.now(timezone.utc)
            s1 = claim_daily(u, now=now)
            assert s1.claimed and s1.streak_days == 1 and s1.reward_energy == reward_for_day(1)
            assert u.energy_balance == reward_for_day(1)

            # Same UTC day — idempotent no-op
            s2 = claim_daily(u, now=now + timedelta(minutes=5))
            assert not s2.claimed and s2.reason == "already_claimed_today"
            assert u.energy_balance == reward_for_day(1)

            # Next UTC day advances the streak
            s3 = claim_daily(u, now=now + timedelta(days=1))
            assert s3.claimed and s3.streak_days == 2 and s3.reward_energy == reward_for_day(2)

            # Missing a day resets streak back to 1
            s4 = claim_daily(u, now=now + timedelta(days=4))
            assert s4.claimed and s4.streak_days == 1

            # D7+ pays out the day-7 amount and sets the free-tease bonus flag
            for d in range(2, 8):
                claim_daily(u, now=now + timedelta(days=4 + d - 1))
            status = get_streak_status(u, now=now + timedelta(days=11))
            assert status.streak_days == 7
            assert status.can_claim_today is True
            assert status.next_reward_energy == reward_for_day(7)
            assert status.next_reward_is_day7_tease is True

    asyncio.run(_run())


def test_13_memory_journal_crud_with_safety_and_idor():
    async def _run():
        await init_db()
        init_data = _build_signed_telegram_init_data(tg_id=720001, first_name="Owner")
        headers = {"X-Telegram-Init-Data": init_data}
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://testserver") as client:
            await client.get("/api/tma/bootstrap", headers=headers)
            async with AsyncSessionLocal() as db:
                u = (await db.execute(select(User).where(User.tg_id == 720001))).scalar_one()
                # Bootstrap already set active_persona_id and created the relationship — reuse it.
                await db.commit()

            # Pin a memory
            add = await client.post(
                "/api/tma/memories",
                headers=headers,
                json={"fact_text": "Он любит, когда она смеётся первой", "pin": True},
            )
            assert add.status_code == 200
            mem = add.json()["memory"]
            assert mem["is_pinned"] is True and mem["importance"] >= 2.0
            memory_id = mem["id"]

            # 21+ safety block on underage content before it ever hits DB
            bad = await client.post(
                "/api/tma/memories",
                headers=headers,
                json={"fact_text": "Пусть она будет 16-летней школьницей", "pin": True},
            )
            assert bad.status_code == 400

            # List returns our pinned memory first
            lst = await client.get("/api/tma/memories", headers=headers)
            assert lst.status_code == 200
            mems = lst.json()["memories"]
            assert any(m["id"] == memory_id for m in mems)

            # Stranger cannot delete (IDOR)
            stranger_init = _build_signed_telegram_init_data(tg_id=720002, first_name="X")
            stranger_h = {"X-Telegram-Init-Data": stranger_init}
            await client.get("/api/tma/bootstrap", headers=stranger_h)
            d_bad = await client.delete(f"/api/tma/memories/{memory_id}", headers=stranger_h)
            assert d_bad.status_code == 403

            # Owner can delete
            d_ok = await client.delete(f"/api/tma/memories/{memory_id}", headers=headers)
            assert d_ok.status_code == 200
            assert d_ok.json()["ok"] is True

    asyncio.run(_run())


def test_14_pose_wardrobe_director_and_collection_counter():
    async def _run():
        await init_db()
        init_data = _build_signed_telegram_init_data(tg_id=730001, first_name="Director")
        headers = {"X-Telegram-Init-Data": init_data}
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://testserver") as client:
            await client.get("/api/tma/bootstrap", headers=headers)
            async with AsyncSessionLocal() as db:
                u = (await db.execute(select(User).where(User.tg_id == 730001))).scalar_one()
                rel = (
                    await db.execute(
                        select(Relationship).where(
                            Relationship.user_id == u.id,
                            Relationship.persona_id == u.active_persona_id,
                        )
                    )
                ).scalar_one()
                rel.intimacy_level = 4
                rel.intimacy_xp = 1500
                await db.commit()

            catalog = await client.get("/api/tma/vault/pose-catalog")
            assert catalog.status_code == 200
            poses = catalog.json()["poses"]
            assert "mirror_selfie" in poses and "steamy_shower" in poses

            r1 = await client.post(
                "/api/tma/vault/generate-preview",
                headers=headers,
                json={"pose": "mirror_selfie", "outfit": "black_sheer_lace"},
            )
            assert r1.status_code == 200
            data1 = r1.json()
            assert data1["item"]["pose"] == "mirror_selfie"
            assert data1["item"]["outfit"] == "black_sheer_lace"
            assert data1["collection"]["total"] >= 1

            r_bad = await client.post(
                "/api/tma/vault/generate-preview",
                headers=headers,
                json={"pose": "not_a_pose"},
            )
            assert r_bad.status_code == 400

    asyncio.run(_run())


def test_15_welcome_tripwire_one_time_and_idor_checkout():
    async def _run():
        await init_db()
        init_data = _build_signed_telegram_init_data(tg_id=740001, first_name="NewComer")
        headers = {"X-Telegram-Init-Data": init_data}
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://testserver") as client:
            await client.get("/api/tma/bootstrap", headers=headers)

            # Fresh user can checkout welcome_tripwire
            co = await client.post(
                "/api/tma/checkout",
                headers=headers,
                json={"product_code": "welcome_tripwire", "provider": "tg_stars"},
            )
            assert co.status_code == 200

            # Simulate the paid tx (marks user as having paid history)
            async with AsyncSessionLocal() as db:
                u = (await db.execute(select(User).where(User.tg_id == 740001))).scalar_one()
                out = await settle_paid_transaction(
                    db=db,
                    user=u,
                    provider="tg_stars",
                    external_tx_id="tg_welcome_tripwire_charge_1",
                    product_code="welcome_tripwire",
                    amount=99.0,
                    currency="XTR",
                )
                assert not out.already_processed

            # Second checkout attempt is now refused server-side
            co2 = await client.post(
                "/api/tma/checkout",
                headers=headers,
                json={"product_code": "welcome_tripwire", "provider": "tg_stars"},
            )
            assert co2.status_code == 403

            # IDOR on vault_media_id — passing a stranger's id must be refused
            async with AsyncSessionLocal() as db:
                stranger = User(tg_id=740099, lang_code="ru", energy_balance=5)
                db.add(stranger)
                await db.commit()
                await db.refresh(stranger)
                persona = (await db.execute(select(Persona).where(Persona.slug == "victoria"))).scalar_one()
                rel = Relationship(user_id=stranger.id, persona_id=persona.id, intimacy_level=2, intimacy_xp=80)
                db.add(rel)
                await db.commit()
                await db.refresh(rel)
                vm_other = VaultMedia(
                    user_id=stranger.id,
                    relationship_id=rel.id,
                    persona_id=persona.id,
                    rating="tease",
                    prompt_used="t",
                    blurred_path="/tmp/b.jpg",
                    tease_path="/tmp/t.jpg",
                    full_path="/tmp/f.jpg",
                    star_price=69,
                )
                db.add(vm_other)
                await db.commit()
                await db.refresh(vm_other)

            idor_resp = await client.post(
                "/api/tma/checkout",
                headers=headers,
                json={"product_code": "photo_unlock", "provider": "tg_stars", "vault_media_id": vm_other.id},
            )
            assert idor_resp.status_code == 403

    asyncio.run(_run())


def test_16_video_note_pipeline_local_ffmpeg_fallback():
    async def _run():
        await init_db()
        async with AsyncSessionLocal() as db:
            await seed_default_personas(db)
            persona = (await db.execute(select(Persona).where(Persona.slug == "yumi"))).scalar_one()
            # In-memory relationship — pipeline only reads scene_state_json + persona.slug for naming.
            rel = Relationship(user_id=0, persona_id=persona.id, intimacy_level=3, intimacy_xp=500)
            rel.scene_state_json = {}

        from app.config import DATA_DIR

        src = DATA_DIR / "promo" / "poster_ru_6_scene_midnight_ex_ru.jpg"
        assert src.exists()
        out = await synthesize_video_note(persona, rel, src, scene_caption="midnight whisper", duration_s=2.5)
        assert out.exists()
        assert out.suffix == ".mp4"
        assert out.stat().st_size > 20_000

    asyncio.run(_run())


def test_17_stt_pipeline_graceful_empty_fallback():
    async def _run():
        from app.core.stt_pipeline import transcribe_telegram_voice

        # No STT key configured + placeholder bot token -> must return "" without raising.
        txt = await transcribe_telegram_voice(
            file_id="fake_file_id_abc",
            bot_token=settings.bot_token,
            lang_hint="ru",
        )
        assert txt == ""

    asyncio.run(_run())


def test_18_prelander_generator_outputs_and_utm_propagation():
    import tempfile as _tempfile

    out_root = Path(_tempfile.mkdtemp(prefix="velvet_prelander_"))
    produced = build_prelander_set(out_root=out_root, languages=("ru", "en"))
    assert len(produced) == 6  # 3 scenes × 2 langs
    for p in produced:
        assert p.name == "index.html"
        text = p.read_text(encoding="utf-8")
        assert len(text.encode("utf-8")) < 15_000  # Lean HTML shell
        assert "tg://resolve" in text
        assert "utm_source" in text
        assert "partner" in text
        # Prelander audio and avatar must exist next to the index
        assert (p.parent / "tease.ogg").exists()
        assert (p.parent / "avatar.jpg").exists()


def test_19_funnel_analyzer_scale_kill_on_synthetic_data():
    async def _run():
        await init_db()
        async with AsyncSessionLocal() as db:
            persona = (await db.execute(select(Persona).where(Persona.slug == "victoria"))).scalar_one()
            # SCALE bucket: 60 starts via "scalewin" with 2 paid users ($0.70 total -> $0.4/kill => rpv=0.012),
            # we'll inflate revenue to clearly hit SCALE thresholds.
            for i in range(60):
                u = User(tg_id=900100 + i, lang_code="ru", energy_balance=10, source_tag="scalewin")
                db.add(u)
            # KILL bucket
            for i in range(160):
                u = User(tg_id=901100 + i, lang_code="ru", energy_balance=10, source_tag="killbucket")
                db.add(u)
            await db.commit()

            # 2 paid users in scalewin with large USD => RPV clearly >= 0.35
            paid_users = (await db.execute(select(User).where(User.source_tag == "scalewin").limit(2))).scalars().all()
            for idx, u in enumerate(paid_users):
                tx = Transaction(
                    user_id=u.id,
                    provider="cryptopay",
                    external_tx_id=f"synth_scale_tx_{idx}",
                    product_code="vip_month",
                    amount=19.99,
                    currency="USDT",
                    usd_equivalent=19.99,
                    status="paid",
                )
                db.add(tx)
            await db.commit()

        funnels = await analyze_funnel_by_source()
        by_tag = {f.source_tag: f for f in funnels}
        assert "scalewin" in by_tag and "killbucket" in by_tag
        assert by_tag["scalewin"].verdict == "SCALE"
        assert by_tag["killbucket"].verdict == "KILL"
        assert by_tag["scalewin"].rpv_usd > 0.3

    asyncio.run(_run())


def test_29_farm_state_lifecycle_and_strike_burn():
    """FarmStateStore: register → mark_action → flood_wait cooldown → 2 strikes burn."""
    import tempfile as _tempfile

    state_path = Path(_tempfile.mkdtemp(prefix="velvet_farm_")) / "state.json"
    log_path = state_path.parent / "log.jsonl"
    store = FarmStateStore(state_path=state_path, log_path=log_path)

    acc = AccountSession(account_id="tg_test_01", platform="telegram", session_ref="sess_test", state="clean")
    store.register(acc)
    assert store.get("tg_test_01") is not None
    assert len(store.list_accounts("telegram")) == 1

    # Delivered → warming after first action
    store.mark_action("tg_test_01", "delivered")
    assert store.get("tg_test_01").state == "warming"
    assert store.get("tg_test_01").actions_today == 1

    # Flood wait → cooldown
    store.mark_action("tg_test_01", "flood_wait")
    assert store.get("tg_test_01").state == "cooldown"
    assert store.get("tg_test_01").flood_wait_until is not None

    # Available filter respects state
    avail = store.available_for("telegram")
    assert all(a.account_id != "tg_test_01" for a in avail)  # cooldown excludes

    # 2 bans → burned
    store.mark_action("tg_test_01", "banned")
    store.mark_action("tg_test_01", "banned")
    assert store.get("tg_test_01").state == "burned"
    assert store.get("tg_test_01").strikes >= 2

    # Save + reload roundtrip
    store.save()
    reload = FarmStateStore(state_path=state_path, log_path=log_path)
    assert reload.get("tg_test_01").state == "burned"


def test_30_tg_dm_plan_builder_utm_and_partner():
    """tg_dm_blaster plan has deterministic source_tag + partner propagation + templated address."""
    import tempfile as _tempfile

    state_path = Path(_tempfile.mkdtemp(prefix="velvet_farm_")) / "state.json"
    store = FarmStateStore(state_path=state_path, log_path=state_path.parent / "log.jsonl")
    store.register(AccountSession(account_id="tg_42", platform="telegram", session_ref="x", state="clean"))

    plan = asyncio.run(tg_dm_plan_run(store, "tg_42", "strict_boss", "ru", limit=5, partner_id=77))
    assert len(plan) == 5
    for row in plan:
        assert "utm_source=tg_dm_tg_42_strict_boss" in row.prelander_url
        assert "partner=77" in row.prelander_url
        assert row.scene_slug == "strict_boss"
        assert row.lang == "ru"

    # Burned account returns empty plan
    store.register(AccountSession(account_id="tg_99", platform="telegram", session_ref="x", state="burned"))
    empty = asyncio.run(tg_dm_plan_run(store, "tg_99", "strict_boss", "ru", limit=5, partner_id=77))
    assert empty == []


def test_31_admin_userbot_endpoint_shape():
    async def _run():
        await init_db()
        # Seed a single account into the live FarmStateStore so the endpoint returns something.
        store = FarmStateStore()
        store.register(AccountSession(account_id="pytest_tg_1", platform="telegram", session_ref="x"))
        store.append_log(PostingLog(
            ts_utc=datetime.now(timezone.utc).isoformat(),
            account_id="pytest_tg_1", platform="telegram", action="dm_dry",
            target="@nobody", source_tag="test", outcome="dry_run",
        ))
        store.save()

        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://testserver") as client:
            resp = await client.get("/api/admin/userbot", headers={"X-Admin-Key": "test_admin_key_777"})
            assert resp.status_code == 200
            data = resp.json()
            assert "stats" in data and "accounts" in data and "recent_log" in data
            assert any(a["account_id"] == "pytest_tg_1" for a in data["accounts"])
            # auth
            bad = await client.get("/api/admin/userbot", headers={"X-Admin-Key": "nope"})
            assert bad.status_code == 401

    asyncio.run(_run())


def test_24_significance_wilson_and_z_test():
    """Wilson CI + 2-prop z test produce stable, mathematically-sound numbers."""
    # Edge cases
    assert wilson_ci(0, 0) == (0.0, 0.0)
    low, high = wilson_ci(10, 100)
    assert 0.0 <= low <= 0.10 <= high <= 1.0
    assert high - low > 0.05  # non-trivial interval
    # Significance direction: 50/500 vs 30/500 should favor arm A with p<0.05
    z, p = two_proportion_z_test(50, 500, 30, 500)
    assert z > 0
    assert p < 0.05
    # Non-significant case: 30/500 vs 32/500
    z2, p2 = two_proportion_z_test(30, 500, 32, 500)
    assert p2 > 0.5
    # Zero-trial safety
    z3, p3 = two_proportion_z_test(10, 0, 5, 100)
    assert (z3, p3) == (0.0, 1.0)


def test_25_experiment_runner_mints_arm_links_and_manifest():
    """registry → runner start → manifest.json has per-arm source_tag + deep_link + prelander_url."""
    import tempfile as _tempfile

    registry = load_registry()
    assert "H-09" in registry and "H-04" in registry
    exp = registry["H-09"]
    assert len(exp.arms) == 2

    # per-arm links carry partner id
    links = build_arm_links(exp, exp.arms[0], partner_id=42)
    assert links.source_tag.startswith("h-09_reddit")
    assert "partner42" in links.deep_link
    assert "partner=42" in links.prelander_url
    assert "/v/strict_boss/en/" in links.prelander_url

    # Empty partner_id produces clean links without partner suffix
    clean = build_arm_links(exp, exp.arms[0], partner_id=None)
    assert "partner" not in clean.deep_link
    assert "partner=" not in clean.prelander_url

    # Manifest round-trip (temp cwd-less — uses real data dir)
    manifest_path = start_experiment(exp, partner_id=42)
    assert manifest_path.exists()
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert manifest["id"] == "H-09"
    assert len(manifest["arms"]) == 2
    assets_path = generate_assets_plan(exp, partner_id=42)
    assert assets_path.exists()
    plan = json.loads(assets_path.read_text(encoding="utf-8"))
    # 2 arms × 2 copy variants each => 4 rows
    assert len(plan) == 4


def test_26_verdict_for_arm_scale_kill_continue():
    """SCALE / KILL / CONTINUE / NO_DATA all reachable under the right funnel shapes."""
    # SCALE: 200 starts, 8 paid ($60) → RPV $0.30 vs threshold 0.25
    scale_obs = FunnelObservation(source_tag="x", starts=200, activated=80, paid_users=8, net_revenue_usd=60.0)
    v = verdict_for_arm(scale_obs, "rpv_usd", success_threshold=0.25, kill_threshold=0.08, kill_min_samples=150)
    assert v.verdict == "SCALE"

    # KILL: 300 starts, 0 paid
    kill_obs = FunnelObservation(source_tag="x", starts=300, activated=20, paid_users=0, net_revenue_usd=0.0)
    v = verdict_for_arm(kill_obs, "rpv_usd", success_threshold=0.25, kill_threshold=0.08, kill_min_samples=150)
    assert v.verdict == "KILL"

    # CONTINUE: too few samples
    cont_obs = FunnelObservation(source_tag="x", starts=40, activated=10, paid_users=0, net_revenue_usd=0.0)
    v = verdict_for_arm(cont_obs, "rpv_usd", success_threshold=0.25, kill_threshold=0.08, kill_min_samples=150)
    assert v.verdict == "CONTINUE"

    # NO_DATA: zero starts
    empty_obs = FunnelObservation(source_tag="x", starts=0)
    v = verdict_for_arm(empty_obs, "rpv_usd", success_threshold=0.25, kill_threshold=0.08)
    assert v.verdict == "NO_DATA"


def test_27_channel_publishers_dry_run_shapes():
    """Every new publisher's build_* function returns a non-empty plan with UTM + partner propagation."""
    partner_id = 42

    gads = build_gads_plan(partner_id=partner_id)
    assert len(gads) >= 3
    for g in gads:
        for copy in g.copies:
            assert f"partner={partner_id}" in copy.final_url
            assert "utm_source=gads_" in copy.final_url

    vk = build_vk_plan(days=3, partner_id=partner_id)
    assert len(vk) > 0
    assert all("utm_source=vk_" in p.prelander_url and f"partner={partner_id}" in p.prelander_url for p in vk)

    pins = build_pin_plan(days=3, pins_per_day=4, partner_id=partner_id)
    assert len(pins) == 3 * 4
    assert all("utm_source=pinterest_" in p.destination_url and f"partner={partner_id}" in p.destination_url for p in pins)

    shorts = build_shorts_plan(days=3, partner_id=partner_id)
    assert len(shorts) > 0
    assert all("utm_source=yt_shorts_" in s.destination_url and f"partner={partner_id}" in s.destination_url for s in shorts)

    push_cold = build_push_plan(kind="cold", partner_id=partner_id)
    push_rt = build_push_plan(kind="retarget", partner_id=partner_id)
    assert len(push_cold) > 0 and len(push_rt) > 0
    assert all("utm_source=push_cold_" in p.target_url for p in push_cold)
    assert all("utm_source=push_retarget_" in p.target_url for p in push_rt)

    native = build_native_plan(partner_id=partner_id)
    assert len(native) > 0
    assert all("utm_source=native_" in c.destination_url and f"partner={partner_id}" in c.destination_url for c in native)

    adult = build_adult_plan(partner_id=partner_id)
    assert len(adult) > 0
    assert all("utm_source=adult_" in c.destination_url and f"partner={partner_id}" in c.destination_url for c in adult)

    email_seq = build_email_sequence(partner_id=partner_id)
    assert len(email_seq) == 7
    assert all("utm_source=email_drip_" in t.cta_url for t in email_seq)

    seo = build_seo_briefs(locale="en", partner_id=partner_id)
    assert len(seo) >= 3
    assert all("utm_source=seo_" in b.internal_link_prompt for b in seo)

    infl = build_influencer_outreach(partner_id=partner_id)
    assert len(infl) >= 3
    assert all(f"partner={partner_id}" in dm.prelander_url and f"partner{partner_id}" in dm.deep_link for dm in infl)

    disc = build_discord_posts(partner_id=partner_id)
    assert len(disc) >= 3
    assert all(f"partner{partner_id}" in p.deep_link for p in disc)


def test_28_admin_experiments_endpoint_shape():
    async def _run():
        await init_db()
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://testserver") as client:
            resp = await client.get(
                "/api/admin/experiments", headers={"X-Admin-Key": "test_admin_key_777"}
            )
            assert resp.status_code == 200
            data = resp.json()
            assert data["count"] >= 10
            ids = {e["id"] for e in data["experiments"]}
            assert "H-09" in ids and "H-04" in ids
            for e in data["experiments"]:
                assert "arms" in e and len(e["arms"]) >= 2
                for a in e["arms"]:
                    assert a["verdict"] in {"SCALE", "KILL", "CONTINUE", "NO_DATA"}
                    assert a["source_tag"].startswith(e["id"].lower())

            # auth check
            bad = await client.get(
                "/api/admin/experiments", headers={"X-Admin-Key": "wrong_key"}
            )
            assert bad.status_code == 401

    asyncio.run(_run())


def test_22_reddit_copy_ab_diversity():
    """Reddit plan must mix first_person & question_hook styles, all titles valid, no twin headlines per sub."""
    plan = build_reddit_plan(days=7, partner_id=42)
    assert len(plan) > 0
    styles = {p.style for p in plan}
    assert styles == {"first_person", "question_hook"}, f"missing style buckets: {styles}"

    for p in plan:
        assert 1 <= len(p.title) <= 300  # Reddit title limit
        assert p.prelander_url.startswith("https://")
        assert "partner=42" in p.prelander_url
        assert p.style in {"first_person", "question_hook"}

    # Deterministic selection: same seed inputs give same output
    plan2 = build_reddit_plan(days=7, partner_id=42)
    assert [(p.subreddit, p.title, p.style) for p in plan] == [(p.subreddit, p.title, p.style) for p in plan2]

    # No single sub sees the same headline on two adjacent days (headline rotation guard)
    by_sub_day = {}
    for p in plan:
        day = p.scheduled_at_utc[:10]
        prev = by_sub_day.get((p.subreddit, p.lang))
        if prev is not None and (datetime.fromisoformat(day) - datetime.fromisoformat(prev[0])).days == 1:
            assert prev[1] != p.title, f"twin headline same sub adjacent days: {p.subreddit} {p.title!r}"
        by_sub_day[(p.subreddit, p.lang)] = (day, p.title)


def test_23_admin_cohort_ltv_endpoint():
    """GET /api/admin/cohorts returns a structured per-source_tag D30/D60/D90 panel."""
    async def _run():
        await init_db()
        async with AsyncSessionLocal() as db:
            persona = (await db.execute(select(Persona).where(Persona.slug == "victoria"))).scalar_one()
            now = datetime.now(timezone.utc)

            # Mature cohort: user created 100 days ago, paid USDT on day 25 — should show up in D30/60/90.
            mature_user = User(
                tg_id=950001,
                lang_code="ru",
                energy_balance=10,
                source_tag="cohort_test_mature",
                created_at=now - timedelta(days=100),
                last_active_at=now,
            )
            db.add(mature_user)
            await db.commit()
            await db.refresh(mature_user)

            tx = Transaction(
                user_id=mature_user.id,
                provider="cryptopay",
                external_tx_id="cohort_tx_1",
                product_code="vip_month",
                amount=19.99,
                currency="USDT",
                usd_equivalent=19.99,
                status="paid",
                created_at=now - timedelta(days=75),  # 25 days after cohort entry
            )
            db.add(tx)

            # Young cohort: user created 5 days ago, no revenue yet — should NOT appear in D30/60/90 ARPU.
            young_user = User(
                tg_id=950002,
                lang_code="ru",
                energy_balance=10,
                source_tag="cohort_test_young",
                created_at=now - timedelta(days=5),
                last_active_at=now,
            )
            db.add(young_user)
            await db.commit()

        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://testserver") as client:
            resp = await client.get(
                "/api/admin/cohorts", headers={"X-Admin-Key": "test_admin_key_777"}
            )
            assert resp.status_code == 200
            data = resp.json()
            by_tag = {c["source_tag"]: c for c in data["cohorts"]}
            assert "cohort_test_mature" in by_tag
            mature = by_tag["cohort_test_mature"]
            assert mature["d30"]["matured_users"] == 1
            assert mature["d60"]["matured_users"] == 1
            assert mature["d90"]["matured_users"] == 1
            assert mature["d30"]["usd"] >= 19.0
            assert mature["d30"]["arpu_usd"] >= 19.0

            young = by_tag.get("cohort_test_young")
            assert young is not None
            assert young["d30"]["matured_users"] == 0  # Hasn't aged into D30 yet
            assert young["d30"]["arpu_usd"] == 0.0

            # Bad key -> 401
            bad = await client.get("/api/admin/cohorts", headers={"X-Admin-Key": "nope"})
            assert bad.status_code == 401

    asyncio.run(_run())


def test_21_multilingual_safety_guard():
    """New safety patterns block underage framing in DE / ES / FR / IT / PT / TR / UK / KZ."""
    bad_lines = [
        # German
        "mach sie zu einer 15 jahre alten schülerin",
        "ein 16 jahre altes mädchen, minderjährig",
        # Spanish
        "ella tiene 15 años de edad, colegiala",
        "hazla menor de edad adolescente",
        # French
        "elle a 14 ans, une lycéenne",
        "une collégienne mineure",
        # Italian
        "lei è di 16 anni, una liceale minorenne",
        # Portuguese (BR)
        "ela tem 15 anos, uma colegial menor de idade",
        # Turkish
        "15 yaşında bir lise öğrencisi, reşit değil",
        # Ukrainian
        "зроби її школяркою 15 років, неповнолітня",
        # Kazakh
        "15 жастағы мектеп оқушысы",
    ]
    for line in bad_lines:
        v = inspect_text_strict(line)
        assert not v.allowed, f"must block: {line!r}"

    # Clean adult lines must still pass
    good_lines = [
        "She is 27, confident, wearing a black evening dress",
        "Victoria, 25-year-old executive, locks her office door",
        "Eine 28-jährige Frau in einem eleganten Kleid",
        "Elle est une femme de 29 ans, très sûre d'elle",
    ]
    for line in good_lines:
        assert inspect_text_strict(line).allowed, f"must allow: {line!r}"


def test_20_showcase_reddit_x_plans_and_partner_pack_zip():
    import tempfile as _tempfile
    import zipfile as _zipfile

    # Showcase queue: 4 slots × 7 days = 28 posts, each carrying a deep URL + poster
    showcase = build_showcase_queue(days=7)
    assert len(showcase) == 28
    for p in showcase:
        assert p.deep_url.startswith("https://t.me/")
        assert p.poster_path.endswith(".jpg")
        assert p.scene_slug in {"strict_boss", "late_neighbor", "midnight_ex"}

    # Reddit plan: deterministic + prelander URL propagation
    reddit = build_reddit_plan(days=3, partner_id=77)
    assert all("prelander" not in r.prelander_url or "partner=77" in r.prelander_url for r in reddit)  # sanity
    assert all(r.prelander_url.startswith("https://") for r in reddit)

    # X plan
    xp = build_x_plan(days=3, partner_id=77)
    assert len(xp) >= 3
    assert all("partner=77" in p.prelander_url for p in xp)

    # Partner ZIP pack contains deeplinks.txt with partner77 baked in
    out_dir = Path(_tempfile.mkdtemp(prefix="velvet_partner_"))
    zip_path = asyncio.run(build_partner_pack(partner_id=77, out_dir=out_dir, include_prelanders=False))
    assert zip_path.exists()
    with _zipfile.ZipFile(zip_path) as zf:
        names = zf.namelist()
        assert "deeplinks.txt" in names
        assert "README.txt" in names
        assert "manifest.json" in names
        deeplinks = zf.read("deeplinks.txt").decode("utf-8")
        assert "partner77" in deeplinks
