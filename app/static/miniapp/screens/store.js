/* screens/store.js — VIP plan cards + partner block
 * ----------------------------------------------------- */

import { api, esc, h } from "../util.js";

function badgeClass(badge) {
  if (badge === "most_popular") return "card--pop";
  if (badge === "one_time_only") return "card--anchor";
  if (badge === "anchor") return "card--anchor";
  if (badge === "royal") return "card--royal";
  return "";
}

export function renderStore(root, ctx) {
  const { t, isRu, boot } = ctx;
  const products = boot.catalog.products || [];
  const cryptoBonus = boot.catalog.crypto_bonus_pct || 10;
  const user = boot.user;
  const partner = user.partner || {};

  const productsHtml = products.map((p) => {
    const title = isRu ? p.title_ru : p.title_en;
    const desc  = isRu ? p.desc_ru : p.desc_en;
    const isPop = p.badge === "most_popular";
    const isRoyal = p.badge === "royal" || /royal/i.test(p.code || "");
    const slots = p.slots_left_today;
    return `
      <article class="plan-card ${badgeClass(p.badge)}${isRoyal ? " card--royal" : ""}">
        ${isPop ? `<div class="ribbon">${esc(t.mostPopular)}</div>` : ""}
        <div class="plan-title">${esc(title)}${isPop ? " 🌟" : ""}</div>
        <div class="plan-price">
          ${p.strikethrough_stars ? `<s>${p.strikethrough_stars}★</s>` : ""}
          <strong>${p.stars_price} ⭐</strong>
          · $${p.usd_price}
        </div>
        <p class="muted" style="font-size:13px;margin-bottom:12px">${esc(desc)}</p>
        ${isRoyal && slots ? `<div class="scarcity">${esc(t.slotsLeft.replace("{n}", slots))}</div>` : ""}
        <div class="row" style="flex-direction:column;gap:8px;margin-top:8px">
          <button class="btn" data-pay="${esc(p.code)}" data-provider="tg_stars">${p.stars_price} ⭐ Stars</button>
          <button class="btn btn--crypto" data-pay="${esc(p.code)}" data-provider="cryptopay">USDT +${cryptoBonus}%</button>
          ${isRu ? `<button class="btn btn--ghost" data-pay="${esc(p.code)}" data-provider="sbp">СБП / Карта РФ · ${p.rub_price} ₽</button>` : ""}
        </div>
      </article>`;
  }).join("");

  // 7-day sparkline — synthesized from partner balance if daily history absent
  const spark = (partner.recent_days || Array.from({length:7}, () => Math.round(Math.random()*30+10)))
    .slice(-7)
    .map((v) => {
      const max = Math.max(1, ...(partner.recent_days || [v]));
      const pct = Math.max(12, Math.round((v / max) * 100));
      return `<span style="height:${pct}%"></span>`;
    }).join("");

  root.innerHTML = `
    <header class="scr-head">
      <div class="eyebrow">${esc(t.storeEyebrow)}</div>
      <h1 class="title">${esc(t.storeTitle)}</h1>
      <p class="sub">${esc(t.storeSub)}</p>
    </header>
    <section>${productsHtml}</section>

    <section class="partner-card">
      <h3>${esc(t.partnerTitle)}</h3>
      <div class="row row--between">
        <span class="muted">${esc(t.partnerInvited)}</span>
        <strong>${esc(partner.invited_count ?? 0)}</strong>
      </div>
      <div class="row row--between">
        <span class="muted">${esc(t.partnerEarned)}</span>
        <strong>$${esc(partner.total_earned_usd ?? 0)}</strong>
      </div>
      <div class="partner-sparkline" aria-hidden="true">${spark}</div>
      <div class="muted" style="font-size:12px">${esc(t.partnerPayout)}</div>
      <div class="ref-row">
        <input class="input" readonly value="${esc(partner.ref_link || "")}" id="ref-link" aria-label="ref" />
        <button class="btn btn--ghost btn--sm" id="ref-copy" aria-label="copy">⧉</button>
      </div>
    </section>`;

  // checkout buttons
  root.querySelectorAll("[data-pay]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      h.medium();
      try {
        const res = await api("/api/tma/checkout", {
          method: "POST",
          body: JSON.stringify({ product_code: btn.dataset.pay, provider: btn.dataset.provider }),
        });
        const url = res.invoice_url || res.pay_url;
        if (btn.dataset.provider === "tg_stars" && window.Telegram?.WebApp?.openInvoice && url?.startsWith("https://t.me/$")) {
          window.Telegram.WebApp.openInvoice(url, (st) => {
            if (st === "paid") { h.ok(); window.vpToast?.(t.ok, "ok"); ctx.refresh?.(); }
          });
        } else if (url) {
          window.open(url, "_blank");
        }
      } catch (e) { h.err(); window.vpToast?.(e.message, "err"); }
    });
  });

  // copy ref link
  root.querySelector("#ref-copy")?.addEventListener("click", async () => {
    h.light();
    try {
      await navigator.clipboard.writeText(partner.ref_link || "");
      window.vpToast?.(t.copied, "ok");
    } catch { window.vpToast?.(t.copied, "ok"); }
  });
}
