from __future__ import annotations

import json
import random
import re
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Sequence

import httpx

from app.config import settings
from app.core.intimacy import get_stage
from app.db.models import Persona, Relationship

PHOTO_TAG_RE = re.compile(
    r"<photo(?:\s+rating=[\"'](sfw|tease|nsfw)[\"'])?(?:\s+prompt=[\"']([^\"']+)[\"'])?\s*/?>",
    re.IGNORECASE,
)
VOICE_TAG_RE = re.compile(r"<voice\s*/?>", re.IGNORECASE)

USER_PHOTO_INTENT_RE = re.compile(
    r"(скинь\s+фот|пришли\s+фот|покажи\s+себя|покажи\s+в\s+ч[её]м|селфи|фотку|фото\s+сейчас|"
    r"send\s+(?:a\s+)?(?:pic|photo|selfie)|show\s+me\s+(?:what\s+you|yourself))",
    re.IGNORECASE,
)
USER_VOICE_INTENT_RE = re.compile(
    r"(запиши\s+голосов|голосов(?:ое|уху)|скажи\s+голосом|хочу\s+услышать\s+твой\s+голос|"
    r"voice\s+note|send\s+(?:a\s+)?voice|hear\s+your\s+voice)",
    re.IGNORECASE,
)


@dataclass
class GenerationResult:
    reply_text: str
    trigger_photo: bool = False
    photo_rating: str = "tease"
    photo_scene_prompt: str = ""
    trigger_voice: bool = False
    tokens_used: int = 0
    model_used: str = "local_sim"


def build_system_prompt(
    persona: Persona,
    relationship: Relationship,
    lang: str,
    recalled_facts: Sequence[str],
    overused_phrases: Sequence[str],
) -> str:
    is_ru = lang.startswith("ru")
    base_card = persona.system_prompt_ru if is_ru else persona.system_prompt_en
    stage = get_stage(relationship.intimacy_level)
    stage_directive = stage.prompt_directive_ru if is_ru else stage.prompt_directive_en

    dossier = relationship.user_dossier_json or {}
    scene = relationship.scene_state_json or {}

    blocks = [
        base_card.strip(),
        f"\n[INTIMACY ENGINE]: {stage_directive}",
        f"[CURRENT SCENE STATE]: location={scene.get('location', 'bedroom')}; outfit={scene.get('outfit', 'casual silk')}.",
    ]
    if dossier:
        blocks.append(f"[WHAT YOU KNOW ABOUT HIM]: {json.dumps(dossier, ensure_ascii=False)}")
    if recalled_facts:
        blocks.append("[MEMORIES FROM PAST CHATS]:\n- " + "\n- ".join(recalled_facts))
    if overused_phrases:
        blocks.append(
            "[ANTI-REPETITION RULE]: Do NOT repeat these overused phrases from recent turns: "
            + ", ".join(f'"{p}"' for p in overused_phrases)
        )

    if is_ru:
        blocks.append(
            "[ ПРАВИЛА ЖИВОЙ ПЕРЕПИСКИ В TELEGRAM ]:\n"
            "1. Ты живая взрослая девушка (21+), НИКОГДА не признавайся, что ты ИИ, языковая модель или бот.\n"
            "2. Пиши живо, естественно, как реальная девушка в личке Telegram: 1–4 коротких ёмких предложения, "
            "без нумерованных списков, без канцелярита и без шаблонных фраз ассистента.\n"
            "3. Действия и телесные детали выделяй курсивом через звёздочки *вот так*, но в меру.\n"
            "4. Если он просит фото или момент в сцене идеально подходит для горячего селфи — добавь в самый конец ответа "
            'тег <photo rating="tease" prompt="close-up mirror selfie in current outfit and lighting"/> '
            '(или rating="nsfw" на уровнях близости 3–5).\n'
            "5. Если момент очень интимный или он просит записать голосовое — добавь в конец тег <voice/>."
        )
    else:
        blocks.append(
            "[ NATURAL TELEGRAM TEXTING RULES ]:\n"
            "1. You are a real adult woman (21+). Never break character or mention being an AI.\n"
            "2. Text naturally like in Telegram DMs: 1-4 vivid sentences, zero bullet lists, zero robotic phrasing.\n"
            "3. Use *asterisks* sparingly for physical actions, breathing, and sensory cues.\n"
            "4. When he asks for a photo or tension peaks, append "
            '<photo rating="tease" prompt="candid selfie matching current outfit and location"/> '
            '(use rating="nsfw" at intimacy levels 3-5).\n'
            "5. When he asks to hear your voice or during intimate whispers, append <voice/>."
        )

    return "\n\n".join(blocks)


def _parse_control_tags(
    raw_text: str,
    user_text: str,
    relationship: Relationship,
) -> GenerationResult:
    stage = get_stage(relationship.intimacy_level)
    trigger_photo = False
    photo_rating = stage.max_photo_rating
    photo_prompt = ""
    trigger_voice = False

    m_photo = PHOTO_TAG_RE.search(raw_text)
    if m_photo:
        trigger_photo = True
        requested_rating = (m_photo.group(1) or "tease").lower()
        if requested_rating == "nsfw" and stage.max_photo_rating != "nsfw":
            photo_rating = "tease"
        else:
            photo_rating = requested_rating
        photo_prompt = (m_photo.group(2) or "").strip()
        raw_text = PHOTO_TAG_RE.sub("", raw_text)

    if VOICE_TAG_RE.search(raw_text):
        trigger_voice = True
        raw_text = VOICE_TAG_RE.sub("", raw_text)

    # Guarantee multimodal trigger when user explicitly asked for photo/voice
    if not trigger_photo and USER_PHOTO_INTENT_RE.search(user_text):
        trigger_photo = True
        photo_rating = stage.max_photo_rating
    if not trigger_voice and USER_VOICE_INTENT_RE.search(user_text):
        trigger_voice = True

    scene = relationship.scene_state_json or {}
    if trigger_photo and not photo_prompt:
        photo_prompt = (
            f"candid smartphone selfie in {scene.get('location', 'dimly lit bedroom')}, "
            f"wearing {scene.get('outfit', 'oversized silk shirt')}, eye contact, warm intimate lighting"
        )

    cleaned_reply = re.sub(r"\n{3,}", "\n\n", raw_text).strip()
    return GenerationResult(
        reply_text=cleaned_reply,
        trigger_photo=trigger_photo,
        photo_rating=photo_rating,
        photo_scene_prompt=photo_prompt,
        trigger_voice=trigger_voice,
    )


def _simulate_local_in_character_reply(
    persona: Persona,
    relationship: Relationship,
    user_text: str,
    lang: str,
) -> str:
    """Zero-API local simulator so tests and local Mac runs respond in-character immediately."""
    is_ru = lang.startswith("ru")
    dossier = relationship.user_dossier_json or {}
    user_name = dossier.get("name")
    addr = f", {user_name}" if user_name else ""
    wants_photo = bool(USER_PHOTO_INTENT_RE.search(user_text))
    wants_voice = bool(USER_VOICE_INTENT_RE.search(user_text))
    stage = get_stage(relationship.intimacy_level)

    if is_ru:
        if wants_photo:
            return (
                f"*чуть прикусывает губу и наводит камеру телефона в полумраке* "
                f"только не говори потом, что не можешь сосредоточиться{addr}... держи, только для тебя. "
                f'<photo rating="{stage.max_photo_rating}" prompt="intimate candid mirror selfie, moody ambient light"/>'
            )
        if wants_voice:
            return (
                f"*подносит телефон совсем близко к губам, переходя на тихий шёпот* "
                f"слушай сюда{addr}... мне нравится, когда ты так просишь. <voice/>"
            )
        templates = {
            "strict_boss": (
                f"*медленно закрывает ноутбук и опирается бедром о край стола, глядя прямо на тебя* "
                f"смело{addr}. в рабочее время за такой тон я бы тебя выгнала... но дверь кабинета уже заперта. продолжай."
            ),
            "bold_neighbor": (
                f"*устраивается поудобнее на кровати, подтянув колени* "
                f"а я уж думала, ты сегодня будешь делать вид, что занят{addr}.\n\n"
                f"рассказывай давай, о чём сейчас думаешь на самом деле?"
            ),
            "neon_gamer": (
                f"*снимает один наушник в фиолетовом свете монитора и хитро прищуривается* "
                f"ладно, стрим подождёт{addr}. ты явно интереснее любого рейда сегодня."
            ),
        }
        body = templates.get(
            persona.archetype,
            f"*смотрит на экран с тёплой полуулыбкой* мне нравится, куда заходит наш разговор{addr}. а если я подойду ещё ближе — не растеряешься?",
        )
        return body

    if wants_photo:
        return (
            f"*tilts her phone toward the mirror with a slow, teasing smile* "
            f"don't blame me if you can't focus after this{addr}... "
            f'<photo rating="{stage.max_photo_rating}" prompt="intimate candid mirror selfie, warm ambient lighting"/>'
        )
    return (
        f"*leans closer, voice dropping low* you really know how to keep my attention{addr}. "
        f"tell me what you'd do if you were right here next to me."
    )


async def generate_roleplay_reply(
    persona: Persona,
    relationship: Relationship,
    recent_turns: Sequence[Dict[str, str]],
    user_text: str,
    lang: str,
    recalled_facts: Sequence[str],
    overused_phrases: Sequence[str],
) -> GenerationResult:
    sys_prompt = build_system_prompt(persona, relationship, lang, recalled_facts, overused_phrases)

    if not settings.openrouter_api_key:
        sim_raw = _simulate_local_in_character_reply(persona, relationship, user_text, lang)
        res = _parse_control_tags(sim_raw, user_text, relationship)
        res.model_used = "local_in_character_engine"
        return res

    messages_payload: List[Dict[str, str]] = [{"role": "system", "content": sys_prompt}]
    for turn in recent_turns[-20:]:
        if turn.get("role") in ("user", "assistant") and turn.get("content"):
            messages_payload.append({"role": turn["role"], "content": turn["content"]})
    if not messages_payload or messages_payload[-1].get("content") != user_text:
        messages_payload.append({"role": "user", "content": user_text})

    models_to_try = [settings.primary_rp_model, settings.fallback_rp_model]
    headers = {
        "Authorization": f"Bearer {settings.openrouter_api_key}",
        "HTTP-Referer": settings.webapp_public_url,
        "X-Title": settings.app_name,
    }

    async with httpx.AsyncClient(timeout=28.0) as client:
        for model_name in models_to_try:
            body: Dict[str, Any] = {
                "model": model_name,
                "messages": messages_payload,
                "temperature": 0.88,
                "top_p": 0.94,
                "frequency_penalty": 0.35,
                "presence_penalty": 0.25,
                "max_tokens": 360,
            }
            if settings.provider_order_list:
                body["provider"] = {
                    "order": settings.provider_order_list,
                    "allow_fallbacks": True,
                }
            try:
                resp = await client.post(
                    f"{settings.openrouter_base_url}/chat/completions",
                    headers=headers,
                    json=body,
                )
                if resp.status_code != 200:
                    continue
                data = resp.json()
                raw_content = data["choices"][0]["message"]["content"]
                # Guard against hidden provider refusal phrases
                if any(
                    refusal in raw_content.lower()
                    for refusal in ("as an ai", "cannot fulfill", "i'm sorry, but i can't", "как искусственный интеллект")
                ):
                    continue
                parsed = _parse_control_tags(raw_content, user_text, relationship)
                parsed.tokens_used = int(data.get("usage", {}).get("total_tokens", 0))
                parsed.model_used = model_name
                return parsed
            except Exception:
                continue

    # Final resilient fallback so user chat never crashes
    sim_raw = _simulate_local_in_character_reply(persona, relationship, user_text, lang)
    res = _parse_control_tags(sim_raw, user_text, relationship)
    res.model_used = "fallback_local_engine"
    return res
