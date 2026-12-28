/* screens/paywall.js — bottom sheet appearing when energy=0
 * ------------------------------------------------------------- */

import { api, esc, h } from "../util.js";

export function openPaywall(ctx) {
  const { t, boot } = ctx;
  const products = (boot.catalog.products || [])
    .filter((p) => (p.badge === "most_popular" || p.badge === "one_time_only" || p.badge === "anchor"))
    .slice(0, 3);
  const items = (products.length ? products : (boot.catalog.products || []).slice(0, 3));
  const isRu = (boot.user.lang || "").startsWith("ru");

  const cards = items.map((p) => {
    const title = isRu ? p.title_ru : p.title_en;
    const pop = p.badge === "most_popular";
    return `
      <article class="plan-card ${pop ? "card--pop" : ""}" style="margin-bottom:12px">
        ${pop ? `<div class="ribbon">${esc(t.mostPopular)}</div>` : ""}
        <div class="plan-title">${esc(title)}</div>
        <div class="plan-price">
          ${p.strikethrough_stars ? `<s>${p.strikethrough_stars}★</s>` : ""}
          <strong>${p.stars_price} ⭐</strong>
        </div>
        <button class="btn" data-pay="${esc(p.code)}">${esc(t.ok)} · ${p.stars_price} ⭐</button>
      </article>`;
  }).join("");

  const backdrop = document.createElement("div");
  backdrop.className = "sheet-backdrop";
  const sheet = document.createElement("div");
  sheet.className = "sheet";
  sheet.setAttribute("role", "dialog");
  sheet.setAttribute("aria-modal", "true");
  sheet.innerHTML = `
    <div class="sheet__grip" aria-hidden="true"></div>
    <h2 class="sheet__title">⚡ ${esc(t.paywallTitle)}</h2>
    <p class="sheet__sub">${esc(t.paywallSub)}</p>
    ${cards}
    <button class="btn btn--ghost" id="paywall-close">${esc(t.close)}</button>`;

  const close = () => { backdrop.remove(); sheet.remove(); };
  backdrop.addEventListener("click", close);
  sheet.querySelector("#paywall-close").addEventListener("click", () => { h.light(); close(); });

  // swipe-down to dismiss
  let startY = 0;
  sheet.addEventListener("touchstart", (ev) => { startY = ev.touches[0].clientY; }, { passive: true });
  sheet.addEventListener("touchmove", (ev) => {
    const dy = ev.touches[0].clientY - startY;
    if (dy > 0) sheet.style.transform = `translateY(${dy}px)`;
  }, { passive: true });
  sheet.addEventListener("touchend", (ev) => {
    const dy = ev.changedTouches[0].clientY - startY;
    if (dy > 90) { close(); return; }
    sheet.style.transform = "";
  });

  // checkout
  sheet.querySelectorAll("[data-pay]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      h.medium();
      try {
        const res = await api("/api/tma/checkout", {
          method: "POST",
          body: JSON.stringify({ product_code: btn.dataset.pay, provider: "tg_stars" }),
        });
        const url = res.invoice_url || res.pay_url;
        if (url && window.Telegram?.WebApp?.openInvoice) {
          window.Telegram.WebApp.openInvoice(url, (st) => {
            if (st === "paid") { h.ok(); ctx.refresh?.(); close(); }
          });
        } else if (url) window.open(url, "_blank");
      } catch (e) { h.err(); window.vpToast?.(e.message, "err"); }
    });
  });

  document.body.append(backdrop, sheet);
}
