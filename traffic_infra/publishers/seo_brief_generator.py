"""SEO content brief generator — reads research/seo_keywords.yaml and spits out 2000-word brief
templates for Medium / Dev.to / Substack writers.

CLI:
  python -m traffic_infra.publishers.seo_brief_generator --locale en --out data/traffic_pack_week1/seo_briefs/
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional

import yaml

from app.config import BASE_DIR, DATA_DIR

KEYWORDS_PATH = BASE_DIR / "traffic_infra" / "research" / "seo_keywords.yaml"
DEFAULT_PRELANDER_BASE = "https://velvetpulse.app/v"


@dataclass
class SEOBrief:
    primary_keyword: str
    secondary_keywords: List[str]
    target_word_count: int
    suggested_title: str
    outline_markdown: str
    internal_link_prompt: str


def _prelander(scene_slug: str, lang: str, source_tag: str, partner_id: Optional[int]) -> str:
    base = f"{DEFAULT_PRELANDER_BASE}/{scene_slug}/{lang}/?utm_source={source_tag}&utm_medium=seo"
    if partner_id and partner_id > 0:
        base += f"&partner={partner_id}"
    return base


OUTLINE_EN_TEMPLATE = """\
## Outline

1. **Hook (150-250 words)** — Open with a specific, personal anecdote referencing `{primary_keyword}`.
   DO NOT lead with "In today's digital age". Lead with a scene.
2. **Context (300-400 words)** — Who is already buying `{primary_keyword}`, why the current market
   (Candy.ai, Kindroid, Nomi, Replika) leaves gaps.
3. **Deep dive (600-900 words)** — Decompose the three dimensions that matter: persistent memory,
   voice-reply quality, private vault / NSFW surface. Cite competitor features honestly.
4. **Benchmark table (300 words + table)** — Mirror the structure of `docs/COMPETITOR_RADAR_LOG.md`.
   A balanced table where VelvetPulse wins on some rows and ties on others reads as credible.
5. **Try it yourself (300 words + CTA)** — One soft internal-link paragraph: "If you want to try
   the product I built against these benchmarks — here it is." Include the Telegram prelander URL.
6. **FAQ (3 Q&A, 60 words each)** — Keyword-rich Q&A for Google snippet eligibility.

## Secondary keywords to seed
{secondary_bullets}

## Internal link anchor (uses `{source_tag}` UTM)
{internal_link_prompt}

## SEO notes
- Target word count: {target_word_count}.
- H1 must include `{primary_keyword}` verbatim.
- One H2 must be the question "Is {primary_keyword} worth it in 2026?" to capture PAA.
- Add a `<meta name="description">` draft at the bottom of the Markdown file.
- Include at least one original screenshot or asset (don't reuse competitor images).
"""

OUTLINE_RU_TEMPLATE = """\
## Структура статьи

1. **Hook (150-250 слов)** — личная конкретная история, в которой звучит `{primary_keyword}`.
   Никаких «в современном цифровом мире». Начни со сцены.
2. **Контекст (300-400 слов)** — кто уже покупает `{primary_keyword}`, что оставляют позади
   Candy.ai, Kindroid, Nomi, Replika.
3. **Глубоко (600-900 слов)** — три измерения, что реально важны: память, голос, Private Vault.
4. **Таблица бенчмарка (300 слов + таблица)** — честное сравнение. Там, где конкурент выигрывает,
   это и напиши.
5. **Как попробовать (300 слов + CTA)** — один мягкий внутренний линк на Telegram-прелендер.
6. **FAQ (3 пары по 60 слов)** — под сниппеты Google.

## Доп. ключи для посева
{secondary_bullets}

## Внутренняя ссылка (UTM `{source_tag}`)
{internal_link_prompt}

## SEO-заметки
- Целевой объём: {target_word_count} слов.
- H1 содержит `{primary_keyword}` дословно.
- H2 вида «Стоит ли `{primary_keyword}` в 2026 году?» — под Google PAA.
- Внизу файла — черновик `<meta name="description">`.
"""


def generate_briefs(locale: str = "en", partner_id: int = 0) -> List[SEOBrief]:
    if not KEYWORDS_PATH.exists():
        raise FileNotFoundError(KEYWORDS_PATH)
    data = yaml.safe_load(KEYWORDS_PATH.read_text(encoding="utf-8")) or {}
    out: List[SEOBrief] = []
    for cluster in data.get("clusters") or []:
        if str(cluster.get("locale", "en")) != locale:
            continue
        primary = str(cluster["primary"])
        secondary = [str(x) for x in cluster.get("secondary") or []]
        scene = str(cluster.get("scene_slug", "strict_boss"))
        title_tpl = str(cluster.get("suggested_title", primary))
        source_tag = f"seo_{primary.lower().replace(' ', '_')[:38]}"
        prelander = _prelander(scene, locale, source_tag, partner_id if partner_id > 0 else None)
        internal_link = f"[Try VelvetPulse 21+]({prelander})"
        bullets = "\n".join(f"- {k}" for k in secondary) or "- (none provided)"
        tpl = OUTLINE_RU_TEMPLATE if locale == "ru" else OUTLINE_EN_TEMPLATE
        outline = tpl.format(
            primary_keyword=primary,
            secondary_bullets=bullets,
            source_tag=source_tag,
            internal_link_prompt=internal_link,
            target_word_count=int(cluster.get("target_word_count", 2000)),
        )
        out.append(
            SEOBrief(
                primary_keyword=primary,
                secondary_keywords=secondary,
                target_word_count=int(cluster.get("target_word_count", 2000)),
                suggested_title=title_tpl,
                outline_markdown=outline,
                internal_link_prompt=internal_link,
            )
        )
    return out


def export_briefs(briefs: List[SEOBrief], out_dir: Path) -> List[Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    written: List[Path] = []
    for brief in briefs:
        slug = brief.primary_keyword.lower().replace(" ", "_")[:60]
        path = out_dir / f"{slug}.md"
        content = (
            f"# SEO brief — {brief.primary_keyword}\n\n"
            f"**Suggested title**: {brief.suggested_title}\n\n"
            f"**Target word count**: {brief.target_word_count}\n\n"
            f"{brief.outline_markdown}"
        )
        path.write_text(content, encoding="utf-8")
        written.append(path)
    return written


def _cli() -> None:
    parser = argparse.ArgumentParser(description="SEO brief generator")
    parser.add_argument("--locale", choices=("en", "ru"), default="en")
    parser.add_argument("--partner", type=int, default=0)
    parser.add_argument("--out", type=Path, default=DATA_DIR / "traffic_pack_week1" / "seo_briefs")
    args = parser.parse_args()
    briefs = generate_briefs(locale=args.locale, partner_id=args.partner)
    paths = export_briefs(briefs, args.out)
    print(f"SEO briefs ({args.locale}): {len(paths)} files → {args.out}")


if __name__ == "__main__":
    _cli()
