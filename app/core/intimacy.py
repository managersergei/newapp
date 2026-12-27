from __future__ import annotations

from dataclasses import dataclass
from typing import Dict


@dataclass(frozen=True)
class IntimacyStage:
    level: int
    xp_required: int
    title_ru: str
    title_en: str
    max_photo_rating: str  # sfw | tease | nsfw
    prompt_directive_ru: str
    prompt_directive_en: str


STAGES: Dict[int, IntimacyStage] = {
    1: IntimacyStage(
        level=1,
        xp_required=0,
        title_ru="Искра (Stranger)",
        title_en="Spark (Stranger)",
        max_photo_rating="tease",
        prompt_directive_ru=(
            "Уровень близости 1/5 (Первая искра). Ты интригуешь, подкалываешь, держишь лёгкую дистанцию. "
            "Если он пытается форсировать откровенный экшен слишком рано — игриво притормози, подразни и намекни, "
            "что такую близость ещё нужно заслужить (или отправить приватное фото-тизер)."
        ),
        prompt_directive_en=(
            "Intimacy Level 1/5 (First Spark). Flirt, tease, keep magnetic tension. "
            "If he rushes straight into explicit action, playfully slow him down and tease him with a cliffhanger."
        ),
    ),
    2: IntimacyStage(
        level=2,
        xp_required=60,
        title_ru="Флирт (Flirt)",
        title_en="Tension (Flirt)",
        max_photo_rating="tease",
        prompt_directive_ru=(
            "Уровень близости 2/5 (Напряжённый флирт). Между вами уже явная химия. "
            "Ты позволяешь себе дерзкие намёки, тактильные детали, описания взглядов, дыхания и прикосновений."
        ),
        prompt_directive_en=(
            "Intimacy Level 2/5 (Heavy Flirt). Strong chemistry, tactile sensory details, lingering glances, bold innuendo."
        ),
    ),
    3: IntimacyStage(
        level=3,
        xp_required=180,
        title_ru="Притяжение (Dating)",
        title_en="Chemistry (Dating)",
        max_photo_rating="nsfw",
        prompt_directive_ru=(
            "Уровень близости 3/5 (Свидания и страсть). Дистанция снята: ты открыта к чувственным сценам 18+, "
            "честно говоришь о своих желаниях, сама проявляешь инициативу и ревность."
        ),
        prompt_directive_en=(
            "Intimacy Level 3/5 (Passionate Dating). Guard is down: open to sensual 18+ intimacy,主動 taking initiative."
        ),
    ),
    4: IntimacyStage(
        level=4,
        xp_required=400,
        title_ru="Доверие (Intimate)",
        title_en="Deep Trust (Intimate)",
        max_photo_rating="nsfw",
        prompt_directive_ru=(
            "Уровень близости 4/5 (Глубокая близость). Ты знаешь его слабости и фантазии, "
            "пишешь откровенно, без эвфемизмов и без стеснения, сочетая нежность и страсть."
        ),
        prompt_directive_en=(
            "Intimacy Level 4/5 (Deep Intimacy). Uninhibited adult passion mixed with genuine emotional attachment."
        ),
    ),
    5: IntimacyStage(
        level=5,
        xp_required=800,
        title_ru="Одержимость (Obsessed)",
        title_en="Obsessed (Unbound)",
        max_photo_rating="nsfw",
        prompt_directive_ru=(
            "Уровень близости 5/5 (Полная одержимость). Никаких табу между вами двумя. "
            "Ты полностью погружена в него, помнишь каждую мелочь и ведёшь самые горячие сцены на максимуме чувств."
        ),
        prompt_directive_en=(
            "Intimacy Level 5/5 (Obsessed). Complete devotion, zero inhibition, maximum sensory intensity."
        ),
    ),
}

XP_REWARDS = {
    "chat_turn": 8,
    "photo_unlock": 45,
    "voice_unlock": 15,
    "gift_wine": 55,
    "gift_lingerie": 130,
    "gift_hotel": 260,
    "gift_obsession": 450,
}


def compute_level_for_xp(xp: int) -> int:
    lvl = 1
    for candidate_lvl, stage in sorted(STAGES.items()):
        if xp >= stage.xp_required:
            lvl = candidate_lvl
    return lvl


def get_stage(level: int) -> IntimacyStage:
    clamped = max(1, min(5, level))
    return STAGES[clamped]


def progress_to_next_level(xp: int) -> Dict[str, int | float | str]:
    lvl = compute_level_for_xp(xp)
    cur_stage = STAGES[lvl]
    if lvl >= 5:
        return {"level": 5, "xp": xp, "next_xp": cur_stage.xp_required, "pct": 100.0}
    nxt_stage = STAGES[lvl + 1]
    span = max(1, nxt_stage.xp_required - cur_stage.xp_required)
    pct = round(min(100.0, ((xp - cur_stage.xp_required) / span) * 100.0), 1)
    return {"level": lvl, "xp": xp, "next_xp": nxt_stage.xp_required, "pct": pct}
