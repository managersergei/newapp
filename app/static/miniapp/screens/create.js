/* screens/create.js — image creation studio
 * ------------------------------------------------------- */

import { api, esc, h } from "../util.js";

const STYLES = ["editorial", "intimate", "cosplay", "lingerie", "shower", "bedroom"];

export function renderCreate(root, ctx) {
  const { t, vault } = ctx;
  const recent = (vault || []).filter((v) => v.is_unlocked).slice(0, 6);
  const picks = STYLES.map((s) => `
    <button class="chip" data-style="${esc(s)}">${esc(s)}</button>`).join("");

  const grid = recent.length
    ? recent.map((v) => `
        <div class="creations-grid__item">
          <img src="${esc(v.image_url)}" alt="" loading="lazy" />
        </div>`).join("")
    : `<div class="empty" style="grid-column:1/-1">
         <span class="emoji">🎨</span>
         <div class="title">—</div>
       </div>`;

  root.innerHTML = `
    <header class="scr-head">
      <div class="eyebrow">${esc(t.createEyebrow)}</div>
      <h1 class="title">${esc(t.createTitle)}</h1>
      <p class="sub">${esc(t.createSub)}</p>
    </header>

    <section class="create-hero">
      <textarea class="textarea" id="create-prompt" rows="4"
                placeholder="${esc(t.createSub)}"
                aria-label="prompt"></textarea>
      <div class="style-chips">${picks}</div>
      <button class="btn mt-3" id="create-run">${esc(t.createBtn)} (15⚡)</button>
    </section>

    <h3 class="muted" style="font-size:12px;letter-spacing:1px;text-transform:uppercase;margin-top:16px">
      ${esc(t.lastCreations)}
    </h3>
    <section class="creations-grid">${grid}</section>`;

  let picked = "";
  root.querySelectorAll("[data-style]").forEach((btn) => {
    btn.addEventListener("click", () => {
      h.light();
      picked = btn.dataset.style === picked ? "" : btn.dataset.style;
      root.querySelectorAll("[data-style]").forEach((b) =>
        b.classList.toggle("is-active", b.dataset.style === picked));
    });
  });

  root.querySelector("#create-run").addEventListener("click", async () => {
    const prompt = root.querySelector("#create-prompt").value.trim();
    try {
      h.medium();
      await api("/api/tma/vault/generate-preview", {
        method: "POST",
        body: JSON.stringify({
          pose: null,
          outfit: picked || null,
          prompt_hint: prompt || null,
        }),
      });
      h.ok();
      window.vpToast?.(t.ok, "ok");
      ctx.refresh?.();
    } catch (e) {
      h.err();
      window.vpToast?.(e.message, "err");
    }
  });
}
