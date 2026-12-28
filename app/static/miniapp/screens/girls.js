/* screens/girls.js — carousel of companions, snap scroll
 * ------------------------------------------------------- */

import { esc, h } from "../util.js";
import { navigate } from "../router.js";

/**
 * @param {HTMLElement} root
 * @param {object} ctx — { boot, t, isRu, personas }
 */
export function renderGirls(root, ctx) {
  const { t, isRu, personas, user } = ctx;
  const pName = (p) => (isRu ? p.name_ru : p.name_en) || p.name_en || p.name_ru || "—";
  const pTag  = (p) => (isRu ? p.tagline_ru : p.tagline_en) || "";
  const pBio  = (p) => (isRu ? p.bio_ru : p.bio_en) || "";
  const activeId = user?.active_persona_id;

  const cards = personas.map((p, i) => {
    const scenes = (p.scenes || []).slice(0, 3);
    const isActive = p.id === activeId;
    return `
      <article class="girl-card" data-slug="${esc(p.slug)}" data-i="${i}"
               role="button" tabindex="0"
               aria-label="${esc(pName(p))}, ${p.age}">
        <img class="girl-card__img" src="${esc(p.avatar_url || p.image_url || "")}"
             alt="${esc(pName(p))}" loading="lazy"
             onerror="this.style.visibility='hidden'" />
        <div class="girl-card__grad"></div>
        <div class="girl-card__corner">
          <span class="girl-card__pill girl-card__energy">⚡ 1 / msg</span>
          ${p.is_custom ? `<span class="girl-card__pill">Custom</span>` : ""}
        </div>
        <div class="girl-card__body">
          <div class="girl-card__tag">${esc(pTag(p) || p.archetype || "")}</div>
          <h3 class="girl-card__name">${esc(pName(p))}, ${esc(p.age)}</h3>
          <p class="girl-card__bio">${esc(pBio(p))}</p>
          ${scenes.length ? `<div class="girl-card__scenes">
            ${scenes.map((s) => `<span class="girl-card__scene">${esc(t.scene)}: ${esc(s)}</span>`).join("")}
          </div>` : ""}
          <button class="btn girl-card__cta" data-slug="${esc(p.slug)}">
            ${isActive ? esc(t.continueChat) : esc(t.startChat)}
          </button>
        </div>
      </article>`;
  }).join("");

  root.innerHTML = `
    <header class="scr-head">
      <div class="eyebrow">${esc(t.girlsEyebrow)}</div>
      <h1 class="title">${esc(t.girlsTitle)}</h1>
      <p class="sub">${esc(t.girlsSub)}</p>
    </header>
    <section class="girls-carousel" id="girls-carousel" aria-roledescription="carousel">
      ${cards}
    </section>
    <nav class="dots" id="girls-dots" aria-label="pagination">
      ${personas.map((_, i) => `<span class="dot${i === 0 ? " is-on" : ""}"></span>`).join("")}
    </nav>`;

  const car = root.querySelector("#girls-carousel");
  const dots = Array.from(root.querySelectorAll(".dot"));

  // snap dot indicator
  car.addEventListener("scroll", () => {
    const cards = Array.from(car.children);
    const mid = car.scrollLeft + car.clientWidth / 2;
    let activeIdx = 0;
    let best = Infinity;
    cards.forEach((c, i) => {
      const cx = c.offsetLeft + c.offsetWidth / 2;
      const d = Math.abs(cx - mid);
      if (d < best) { best = d; activeIdx = i; }
    });
    dots.forEach((d, i) => d.classList.toggle("is-on", i === activeIdx));
  }, { passive: true });

  // open chat on CTA / card tap
  const go = (slug) => { h.medium(); navigate(`/chat/${encodeURIComponent(slug)}`); };
  root.querySelectorAll("[data-slug]").forEach((el) => {
    el.addEventListener("click", (ev) => {
      ev.stopPropagation();
      const slug = el.dataset.slug;
      if (slug) go(slug);
    });
    el.addEventListener("keydown", (ev) => {
      if (ev.key === "Enter" || ev.key === " ") {
        ev.preventDefault();
        if (el.dataset.slug) go(el.dataset.slug);
      }
    });
  });
}
