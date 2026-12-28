/* screens/vault.js — 18+ masonry grid + director strip + viewer
 * ---------------------------------------------------------------- */

import { api, esc, h } from "../util.js";

const POSE_LABELS = {
  mirror_selfie: { ru: "Зеркальное селфи", en: "Mirror selfie" },
  bed_pov:        { ru: "POV с кровати",    en: "Bed POV" },
  steamy_shower:  { ru: "Запотевший душ",   en: "Steamy shower" },
  night_window:   { ru: "Окно ночью",       en: "Night window" },
  backseat_night: { ru: "Заднее сиденье",   en: "Backseat night" },
};
const OUTFIT_LABELS = {
  current:          { ru: "Как сейчас",      en: "As-is" },
  black_sheer_lace: { ru: "Чёрное кружево",  en: "Black sheer lace" },
  oversized_shirt:  { ru: "Расстёг. рубашка",en: "Loose shirt" },
  bath_towel:       { ru: "Полотенце",       en: "Bath towel" },
  silk_robe:        { ru: "Шёлковый халат",  en: "Silk robe" },
  evening_dress:    { ru: "Вечернее платье", en: "Evening dress" },
};

export async function renderVault(root, ctx) {
  const { t, isRu, vault, poseCatalog, selected, onSelect } = ctx;
  const lang = isRu ? "ru" : "en";

  const poses = poseCatalog?.poses || [];
  const outfits = poseCatalog?.outfits || [];

  const poseChips = poses.map((p) => `
    <button class="chip${selected.pose === p ? " is-active" : ""}" data-pose="${esc(p)}">
      ${esc((POSE_LABELS[p] || {})[lang] || p)}
    </button>`).join("");
  const outfitChips = outfits.map((o) => `
    <button class="chip${selected.outfit === o ? " is-active" : ""}" data-outfit="${esc(o)}">
      ${esc((OUTFIT_LABELS[o] || {})[lang] || o)}
    </button>`).join("");

  const items = (vault || []).map((v) => `
    <figure class="vault-item ${v.is_unlocked ? "is-revealed" : "is-locked"}"
            data-id="${esc(v.id)}" data-url="${esc(v.image_url)}"
            data-unlocked="${v.is_unlocked ? 1 : 0}" tabindex="0"
            aria-label="${esc(v.caption || "")}">
      <img src="${esc(v.image_url)}" alt="${esc(v.caption || "")}" loading="lazy" />
      <span class="vault-item__tag">${esc(v.rating || "18+")}</span>
      ${v.is_unlocked ? "" : `
      <div class="vault-item__lock">
        <div><div class="ico">🔒</div>
          <div style="font-size:12px;opacity:0.85">${esc(t.locked)}</div>
          <button class="btn btn--sm vault-item__price" data-unlock="${esc(v.id)}" data-price="${esc(v.star_price)}">
            ${esc(t.unlockBtn)} · ${esc(v.star_price)} ⭐
          </button>
        </div>
      </div>`}
    </figure>`).join("");

  root.innerHTML = `
    <header class="scr-head">
      <div class="eyebrow">${esc(t.vaultEyebrow)}</div>
      <h1 class="title">${esc(t.vaultTitle)}</h1>
      <p class="sub">${esc(t.vaultSub)}</p>
    </header>

    <section class="director-strip" aria-label="director">
      <div class="director-strip__current">
        <div><strong>${esc(t.poseLabel)}:</strong> ${esc(selected.pose ? ((POSE_LABELS[selected.pose] || {})[lang] || selected.pose) : "—")}</div>
        <div><strong>${esc(t.outfitLabel)}:</strong> ${esc(selected.outfit ? ((OUTFIT_LABELS[selected.outfit] || {})[lang] || selected.outfit) : "—")}</div>
      </div>
      <button class="btn btn--ghost btn--sm" id="director-toggle">${esc(t.changeDirector)}</button>
    </section>

    <section class="card hidden" id="director-panel" aria-hidden="true">
      <div class="row" style="gap:6px;flex-wrap:wrap;margin-bottom:12px">
        <span class="muted" style="width:100%;font-size:12px">${esc(t.poseLabel)}</span>
        ${poseChips}
      </div>
      <div class="row" style="gap:6px;flex-wrap:wrap;margin-bottom:12px">
        <span class="muted" style="width:100%;font-size:12px">${esc(t.outfitLabel)}</span>
        ${outfitChips}
      </div>
      <button class="btn" id="generate-photo">${esc(t.generatePhoto)}</button>
    </section>

    <section class="vault-grid" id="vault-grid">${items}</section>`;

  // director reveal
  const panel = root.querySelector("#director-panel");
  root.querySelector("#director-toggle").addEventListener("click", () => {
    h.light();
    const open = !panel.classList.contains("hidden");
    panel.classList.toggle("hidden");
    panel.setAttribute("aria-hidden", open ? "true" : "false");
  });

  // chip selection
  root.querySelectorAll("[data-pose]").forEach((el) => el.addEventListener("click", () => {
    h.light(); onSelect?.({ pose: el.dataset.pose === selected.pose ? "" : el.dataset.pose });
  }));
  root.querySelectorAll("[data-outfit]").forEach((el) => el.addEventListener("click", () => {
    h.light(); onSelect?.({ outfit: el.dataset.outfit === selected.outfit ? "" : el.dataset.outfit });
  }));

  // generate photo
  root.querySelector("#generate-photo")?.addEventListener("click", async () => {
    try {
      h.medium();
      const res = await api("/api/tma/vault/generate-preview", {
        method: "POST",
        body: JSON.stringify({ pose: selected.pose || null, outfit: selected.outfit || null }),
      });
      window.vpToast?.(`+1 · ${res.collection?.unlocked || 0} / ${res.collection?.total || 0}`, "ok");
      h.ok();
      ctx.refresh?.();
    } catch (e) { h.err(); window.vpToast?.(e.message, "err"); }
  });

  // unlock buttons (stop propagation so viewer doesn't open)
  root.querySelectorAll("[data-unlock]").forEach((btn) => {
    btn.addEventListener("click", async (ev) => {
      ev.stopPropagation();
      try {
        const res = await api("/api/tma/checkout", {
          method: "POST",
          body: JSON.stringify({ product_code: "photo_unlock", provider: "tg_stars", vault_media_id: Number(btn.dataset.unlock) }),
        });
        const url = res.invoice_url || res.pay_url;
        if (url && window.Telegram?.WebApp?.openInvoice) {
          window.Telegram.WebApp.openInvoice(url, (st) => {
            if (st === "paid") { h.ok(); ctx.refresh?.(); }
          });
        } else if (url) window.open(url, "_blank");
      } catch (e) { h.err(); window.vpToast?.(e.message, "err"); }
    });
  });

  // open viewer
  root.querySelectorAll(".vault-item").forEach((card) => {
    const open = () => {
      if (card.dataset.unlocked !== "1") return;
      h.light(); openViewer(card.dataset.url);
    };
    card.addEventListener("click", open);
    card.addEventListener("keydown", (ev) => {
      if (ev.key === "Enter" || ev.key === " ") { ev.preventDefault(); open(); }
    });
  });
}

function openViewer(url) {
  const node = document.createElement("div");
  node.className = "viewer";
  node.setAttribute("role", "dialog");
  node.setAttribute("aria-modal", "true");
  node.innerHTML = `
    <button class="viewer__close" aria-label="close">✕</button>
    <img src="${esc(url)}" alt="" />`;
  const close = () => { node.remove(); };
  node.addEventListener("click", (ev) => { if (ev.target === node || ev.target.classList.contains("viewer__close")) close(); });
  document.body.appendChild(node);
}
