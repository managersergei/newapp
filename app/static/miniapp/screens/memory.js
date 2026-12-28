/* screens/memory.js — memory journal
 * ----------------------------------------------- */

import { api, esc, h } from "../util.js";

const FILTERS = ["all", "fact", "pref", "ban"];

function cls(m) {
  const txt = String(m.fact_text || "").toLowerCase();
  if (/нельз|не люб|бан|limit|dislike|hate/.test(txt)) return "ban";
  if (/люб|предпочитаю|like|prefer|favorite/.test(txt)) return "pref";
  return "fact";
}

export function renderMemory(root, ctx, filter = "all") {
  const { t, memories } = ctx;
  const list = (memories || []).filter((m) => filter === "all" || cls(m) === filter);

  const rows = list.length
    ? list.map((m) => {
        const stars = m.is_pinned ? "★★★" : "★☆☆";
        return `
          <div class="memory-row">
            <span class="memory-row__stars" aria-label="importance">${esc(stars)}</span>
            <span class="memory-row__text">${esc(m.fact_text)}</span>
            <button class="memory-row__del" data-id="${esc(m.id)}" aria-label="delete">✕</button>
          </div>`;
      }).join("")
    : `<div class="empty">
         <span class="emoji">🧠</span>
         <div class="title">${esc(t.memoryEmpty)}</div>
         <div class="muted" style="font-size:12px">
           ${esc(t.memoryPlaceholder)}
         </div>
       </div>`;

  const filterChips = FILTERS.map((f) => `
    <button class="chip chip--filter${f === filter ? " is-active" : ""}" data-filter="${esc(f)}">
      ${esc(t["filter" + f.charAt(0).toUpperCase() + f.slice(1)] || f)}
    </button>`).join("");

  root.innerHTML = `
    <header class="scr-head">
      <div class="eyebrow">${esc(t.memoryEyebrow)}</div>
      <h1 class="title">${esc(t.memoryTitle)}</h1>
      <p class="sub">${esc(t.memorySub)}</p>
    </header>

    <form class="memory-form" id="memory-form">
      <input class="input" name="fact_text" placeholder="${esc(t.memoryPlaceholder)}" maxlength="400" />
      <button class="btn" type="submit" style="width:auto;padding:0 20px">${esc(t.memoryAdd)}</button>
    </form>

    <div class="filter-row" role="tablist" aria-label="filters">${filterChips}</div>

    <section class="memory-list" id="memory-list">${rows}</section>`;

  // filter chips
  root.querySelectorAll("[data-filter]").forEach((btn) => {
    btn.addEventListener("click", () => {
      h.light();
      renderMemory(root, ctx, btn.dataset.filter);
    });
  });

  // delete
  root.querySelectorAll("[data-id]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      try {
        h.light();
        await api(`/api/tma/memories/${encodeURIComponent(btn.dataset.id)}`, { method: "DELETE" });
        await ctx.refresh?.();
        renderMemory(root, ctx, filter);
      } catch (e) { h.err(); window.vpToast?.(e.message, "err"); }
    });
  });

  // add
  root.querySelector("#memory-form").addEventListener("submit", async (ev) => {
    ev.preventDefault();
    const inp = ev.target.querySelector('[name="fact_text"]');
    const text = inp.value.trim();
    if (!text) return;
    try {
      h.light();
      await api("/api/tma/memories", {
        method: "POST",
        body: JSON.stringify({ fact_text: text, pin: false }),
      });
      inp.value = "";
      await ctx.refresh?.();
      h.ok();
      renderMemory(root, ctx, filter);
    } catch (e) { h.err(); window.vpToast?.(e.message, "err"); }
  });
}
