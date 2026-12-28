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
THOUGHT_TAG_RE = re.compile(r"<thought>(.*?)</thought>", re.IGNORECASE | re.DOTALL)
MOOD_TAG_RE = re.compile(r"<mood>(.*?)</mood>", re.IGNORECASE | re.DOTALL)
CHOICES_TAG_RE = re.compile(r"<choices>(.*?)</choices>", re.IGNORECASE | re.DOTALL)

# Living mood vocabulary — drives UI accent colour and tone hinting.
MOOD_VOCAB = (
    "teasing",
    "composed",
    "flustered",
    "jealous",
    "aroused",
    "vulnerable",
    "obsessed",
    "playful",
    "intriguing",
    # Expanded palette — tender / possessive / melancholic let the LLM (and the
    # UI accent colour) land warmer, stickier or sadder beats without reusing
    # "intriguing" as a catch-all.
    "tender",
    "possessive",
    "melancholic",
)


# Drop any JSON blob, custom <state>/mood:/choices: line, or fenced control block the
# LLM might leak into the visible reply. The control parser handles well-formed
# <mood>/<thought>/<choices>; this guard scrubs the sloppier leaks.
_STATE_LEAK_PATTERNS = (
    re.compile(r"\{[^{}]*(?:mood|thought|choices)[^{}]*\}", re.IGNORECASE | re.DOTALL),
    re.compile(r"```(?:json)?[\s\S]*?```", re.IGNORECASE),
    re.compile(r"<state>[\s\S]*?</state>", re.IGNORECASE),
    re.compile(r"^\s*(?:mood|thought|choices)\s*:\s*.*$", re.IGNORECASE | re.MULTILINE),
)


def _strip_state_leaks(text: str) -> str:
    """Scrub stray control-block leaks (JSON, prose state:, fenced blocks, <state>…)
    from a visible reply so the user never sees them."""
    out = text or ""
    for pat in _STATE_LEAK_PATTERNS:
        out = pat.sub("", out)
    # Collapse the blank lines the strips leave behind.
    out = re.sub(r"\n{3,}", "\n\n", out)
    return out.strip()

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


# Bare "yes/no/ok" acknowledgements that provide no story juice. Keep this set small and
# human-reviewed — anything longer is almost certainly a real chip even if it feels thin.
_CHIP_BARE_YES_NO_RU = {"да", "нет", "ок", "окей", "возможно", "может быть", "хорошо"}
_CHIP_BARE_YES_NO_EN = {"yes", "no", "ok", "okay", "sure", "maybe", "no thanks"}


def _is_valid_chip(text: str, lang: str = "ru") -> bool:
    """Plot-choice chip quality filter. Rejects:
    - empty / punctuation-only
    - trailing question marks (chips are actions the user takes, not questions back)
    - >4 words (long chips read as full messages, cheapen the UX)
    - bare yes/no-style acknowledgements (no story juice)
    - EN-only chip inside an RU conversation (must carry at least one Cyrillic letter)
    """
    if not text or not text.strip():
        return False
    stripped = text.strip()
    # No trailing question mark — chips are user actions, not questions back.
    if stripped.endswith("?"):
        return False
    # Must contain at least one letter.
    if not re.search(r"[A-Za-zА-Яа-яЁё]", stripped):
        return False
    words = [w for w in re.split(r"\s+", stripped) if w]
    if len(words) == 0 or len(words) > 4:
        return False
    # Bare yes/no style — too thin as a plot move.
    low = stripped.lower().rstrip(".!")
    if lang.startswith("ru") and low in _CHIP_BARE_YES_NO_RU:
        return False
    if not lang.startswith("ru") and low in _CHIP_BARE_YES_NO_EN:
        return False
    # RU conversation must have some Cyrillic — reject pure-ASCII chips.
    if lang.startswith("ru"):
        if not re.search(r"[А-Яа-яЁё]", stripped):
            return False
    return True


@dataclass
class GenerationResult:
    reply_text: str
    trigger_photo: bool = False
    photo_rating: str = "tease"
    photo_scene_prompt: str = ""
    trigger_voice: bool = False
    tokens_used: int = 0
    model_used: str = "local_sim"
    # v2.0: Read Her Mind + Dynamic Mood + Plot-Choice Chips
    inner_thought: str = ""
    mood: str = "intriguing"
    suggested_choices: List[str] = None  # type: ignore[assignment]

    def __post_init__(self) -> None:
        if self.suggested_choices is None:
            self.suggested_choices = []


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
            "5. Если момент очень интимный или он просит записать голосовое — добавь в конец тег <voice/>.\n"
            "6. В КОНЕЦ ответа добавь скрытый блок состояния (не показывается юзеру, парсится сервером):\n"
            "   <mood>одно слово из: teasing, composed, flustered, jealous, aroused, vulnerable, obsessed, playful, intriguing</mood>\n"
            "   <thought>1-2 коротких предложения — что ты реально ДУМАЕШЬ прямо сейчас (контраст с тем, что сказала вслух), от первого лица.</thought>\n"
            "   <choices>вариант1; вариант2; вариант3</choices> — ровно 2 или 3 коротких (≤40 символов) варианта следующего шага юзера, через точку с запятой."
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
            "5. When he asks to hear your voice or during intimate whispers, append <voice/>.\n"
            "6. At the END of the reply add a hidden state block (not shown to the user, server-parsed):\n"
            "   <mood>one word from: teasing, composed, flustered, jealous, aroused, vulnerable, obsessed, playful, intriguing</mood>\n"
            "   <thought>1-2 short first-person sentences revealing what you REALLY think right now (contrast with what you said out loud).</thought>\n"
            "   <choices>option1; option2; option3</choices> — exactly 2 or 3 short (≤40 chars) possible next-step actions for the user, semicolon-separated."
        )

    return "\n\n".join(blocks)


def _parse_control_tags(
    raw_text: str,
    user_text: str,
    relationship: Relationship,
    lang: str = "ru",
) -> GenerationResult:
    stage = get_stage(relationship.intimacy_level)
    trigger_photo = False
    photo_rating = stage.max_photo_rating
    photo_prompt = ""
    trigger_voice = False
    inner_thought = ""
    mood = "intriguing"
    suggested_choices: List[str] = []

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

    # Hidden state block: thought, mood, choices
    m_thought = THOUGHT_TAG_RE.search(raw_text)
    if m_thought:
        inner_thought = m_thought.group(1).strip()
        raw_text = THOUGHT_TAG_RE.sub("", raw_text)

    m_mood = MOOD_TAG_RE.search(raw_text)
    if m_mood:
        mood_candidate = m_mood.group(1).strip().lower()
        if mood_candidate in MOOD_VOCAB:
            mood = mood_candidate
        raw_text = MOOD_TAG_RE.sub("", raw_text)

    m_choices = CHOICES_TAG_RE.search(raw_text)
    if m_choices:
        raw_choices = m_choices.group(1)
        for piece in re.split(r"[;\n]|\s—\s", raw_choices):
            piece = piece.strip(" -•\t")
            lang_hint = "ru" if any("а" <= ch.lower() <= "я" or ch.lower() == "ё" for ch in piece) else "en"
            if _is_valid_chip(piece, lang_hint):
                suggested_choices.append(piece)
            if len(suggested_choices) == 3:
                break
        raw_text = CHOICES_TAG_RE.sub("", raw_text)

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

    # Belt-and-braces: scrub any stray control leaks (JSON blobs, <state>, mood:, choices:).
    # Keeps a flaky LLM from ever showing the user raw state soup.
    cleaned_reply = _strip_state_leaks(raw_text)
    cleaned_reply = re.sub(r"\n{3,}", "\n\n", cleaned_reply).strip()
    return GenerationResult(
        reply_text=cleaned_reply,
        trigger_photo=trigger_photo,
        photo_rating=photo_rating,
        photo_scene_prompt=photo_prompt,
        trigger_voice=trigger_voice,
        inner_thought=inner_thought,
        mood=mood,
        suggested_choices=suggested_choices,
    )


_SIM_CHOICES_RU = {
    "strict_boss": (
        "подойти к столу вплотную",
        "спросить что у неё под пиджаком",
        "уйти, пока не поздно",
    ),
    "bold_neighbor": (
        "попросить фото прямо сейчас",
        "сказать что скучал",
        "позвать её к себе",
    ),
    "neon_gamer": (
        "присоединиться к стриму",
        "написать что-то безумное в чат",
        "попросить её шёпотом",
    ),
    "default": (
        "спросить что она думает",
        "попросить селфи",
        "сказать правду в лоб",
    ),
}
_SIM_CHOICES_EN = {
    "strict_boss": ("step closer to her desk", "ask what's under the blazer", "back off while you can"),
    "bold_neighbor": ("ask for a selfie now", "say you missed her", "invite her over"),
    "neon_gamer": ("join the stream", "drop a crazy line in chat", "whisper something only she hears"),
    "default": ("ask what she's thinking", "ask for a selfie", "say the honest thing"),
}

_SIM_THOUGHTS_RU = {
    "strict_boss": "держу дистанцию голосом, но пульс уже в горле — ещё один его шаг и я сама расстегну верхнюю пуговицу.",
    "bold_neighbor": "я весь вечер ждала, когда он напишет первым, и не признаюсь — пусть думает, что мне всё равно.",
    "neon_gamer": "рейд закончится и я одна в комнате, а он смотрит в камеру так, будто уже там.",
    "default": "хочу подтвердить, что я ему нужна прямо сейчас, а не завтра.",
}
_SIM_THOUGHTS_EN = {
    "strict_boss": "my voice stays sharp but my pulse is already racing — one more step from him and I undo the top button myself.",
    "bold_neighbor": "I've been waiting for him to message first all evening and I'm not about to admit it.",
    "neon_gamer": "the raid will end and the room will be quiet — I want him there before it does.",
    "default": "I want proof he needs me right now, not tomorrow.",
}

_SIM_MOODS = {
    "strict_boss": "composed",
    "bold_neighbor": "playful",
    "neon_gamer": "teasing",
    "default": "intriguing",
}


def _append_state_tags(body: str, persona: Persona, lang: str, mood_override: str | None = None) -> str:
    """Attach <mood>/<thought>/<choices> to a simulator body so the parser can extract them."""
    arche = persona.archetype if persona.archetype in _SIM_CHOICES_RU else "default"
    is_ru = lang.startswith("ru")
    choices = (_SIM_CHOICES_RU if is_ru else _SIM_CHOICES_EN)[arche]
    thought = (_SIM_THOUGHTS_RU if is_ru else _SIM_THOUGHTS_EN)[arche]
    mood = mood_override or _SIM_MOODS.get(arche, "intriguing")
    tags = (
        f"\n<mood>{mood}</mood>"
        f"<thought>{thought}</thought>"
        f"<choices>{'; '.join(choices)}</choices>"
    )
    return body + tags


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
            body = (
                f"*чуть прикусывает губу и наводит камеру телефона в полумраке* "
                f"только не говори потом, что не можешь сосредоточиться{addr}... держи, только для тебя. "
                f'<photo rating="{stage.max_photo_rating}" prompt="intimate candid mirror selfie, moody ambient light"/>'
            )
            return _append_state_tags(body, persona, lang, mood_override="aroused")
        if wants_voice:
            body = (
                f"*подносит телефон совсем близко к губам, переходя на тихий шёпот* "
                f"слушай сюда{addr}... мне нравится, когда ты так просишь. <voice/>"
            )
            return _append_state_tags(body, persona, lang, mood_override="flustered")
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
        return _append_state_tags(body, persona, lang)

    if wants_photo:
        body = (
            f"*tilts her phone toward the mirror with a slow, teasing smile* "
            f"don't blame me if you can't focus after this{addr}... "
            f'<photo rating="{stage.max_photo_rating}" prompt="intimate candid mirror selfie, warm ambient lighting"/>'
        )
        return _append_state_tags(body, persona, lang, mood_override="aroused")
    body = (
        f"*leans closer, voice dropping low* you really know how to keep my attention{addr}. "
        f"tell me what you'd do if you were right here next to me."
    )
    return _append_state_tags(body, persona, lang)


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

    messages_payload: List[Dict[str, str]] = [{"role": "system", "content": sys_prompt}]
    for turn in recent_turns[-20:]:
        if turn.get("role") in ("user", "assistant") and turn.get("content"):
            messages_payload.append({"role": turn["role"], "content": turn["content"]})
    if not messages_payload or messages_payload[-1].get("content") != user_text:
        messages_payload.append({"role": "user", "content": user_text})

    # Preference: cheapllm-router (free, multi-provider, subprocess) if CHEAPLLM_ROUTER_PATH set
    from app.core.cheapllm_adapter import call_cheapllm_chat, _router_path as _cheap_router_path

    if _cheap_router_path() is not None:
        try:
            # 15s hard cap: keeps first-byte well under TG Mini App typical UX budget.
            # Falls through to the local simulator, which answers in-character in <50ms
            # and lets us surface a "её задумалась…" reply without stalling the user.
            cheap = await call_cheapllm_chat(messages_payload, task="general", timeout_ms=15000)
            if cheap.ok and cheap.content:
                parsed = _parse_control_tags(cheap.content, user_text, relationship)
                parsed.tokens_used = cheap.tokens_used
                parsed.model_used = f"cheapllm:{cheap.provider}"
                return parsed
        except Exception:
            pass  # fall through to next tier

    if not settings.openrouter_api_key:
        sim_raw = _simulate_local_in_character_reply(persona, relationship, user_text, lang)
        res = _parse_control_tags(sim_raw, user_text, relationship)
        res.model_used = "local_in_character_engine"
        return res

    models_to_try = [settings.primary_rp_model, settings.fallback_rp_model]
    headers = {
        "Authorization": f"Bearer {settings.openrouter_api_key}",
        "HTTP-Referer": settings.webapp_public_url,
        "X-Title": settings.app_name,
    }

    # Hard 15s budget — align with cheapllm cap so OpenRouter can't out-stall the user.
    async with httpx.AsyncClient(timeout=15.0) as client:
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
