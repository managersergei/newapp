/* screens/streak.js — daily streak modal
 * -------------------------------------------------- */

import { api, esc, h } from "../util.js";

export function openStreak(ctx) {
  const { t, streak } = ctx;
  if (!streak) return;
  const days = streak.streak_days || 0;
  const best = streak.streak_best || days;
  const canClaim = !!streak.can_claim_today;

  const cells = Array.from({ length: 7 }, (_, i) => {
    const lit = i < (days % 7 || 7);
    const today = i === ((days % 7)) || (i === 6 && days % 7 === 0 && canClaim);
    return `<div class="streak-day ${lit ? "is-lit" : ""} ${today ? "is-today" : ""}">${i + 1}</div>`;
  }).join("");

  const backdrop = document.createElement("div");
  backdrop.className = "sheet-backdrop";
  const sheet = document.createElement("div");
  sheet.className = "sheet";
  sheet.setAttribute("role", "dialog");
  sheet.setAttribute("aria-modal", "true");
  sheet.innerHTML = `
    <div class="sheet__grip" aria-hidden="true"></div>
    <h2 class="sheet__title">${esc(t.streakTitle)}</h2>
    <p class="sheet__sub">${esc(t.streakBest)}: ${esc(best)} ${esc(t.streakDays)} · ${esc(days)} ${esc(t.streakDays)}</p>
    <div class="streak-calendar">${cells}</div>
    <p class="muted center mt-3" style="font-size:12px">
      ${esc(t.streakNext)}: +${esc(streak.next_reward_energy || 1)} ⚡${streak.next_reward_is_day7_tease ? " " + esc(t.streakDay7) : ""}
    </p>
    <div class="row mt-3" style="flex-direction:column;gap:8px">
      <button class="btn" id="streak-claim" ${canClaim ? "" : "disabled"}>
        ${esc(canClaim ? t.streakClaim : t.streakClaimed)}
      </button>
      <button class="btn btn--ghost" id="streak-close">${esc(t.close)}</button>
    </div>`;

  const close = () => { backdrop.remove(); sheet.remove(); };
  backdrop.addEventListener("click", close);

  document.body.append(backdrop, sheet);

  sheet.querySelector("#streak-close").addEventListener("click", () => { h.light(); close(); });
  sheet.querySelector("#streak-claim").addEventListener("click", async () => {
    if (!canClaim) return;
    try {
      h.medium();
      const res = await api("/api/tma/daily", { method: "POST" });
      if (res.claimed) {
        confettiBurst();
        h.ok();
        window.vpToast?.(`+${res.reward_energy} ⚡ · ${res.streak_days} ${t.streakDays}`, "ok");
      }
      await ctx.refresh?.();
      close();
    } catch (e) { h.err(); window.vpToast?.(e.message, "err"); }
  });
}

function confettiBurst() {
  const wrap = document.createElement("div");
  wrap.className = "confetti";
  const colors = ["#FF1E56", "#FFD24A", "#C084FC", "#22C55E", "#60A5FA"];
  for (let i = 0; i < 40; i++) {
    const s = document.createElement("span");
    s.style.left = Math.random() * 100 + "%";
    s.style.background = colors[i % colors.length];
    s.style.animationDelay = (Math.random() * 0.4) + "s";
    s.style.transform = `translateY(-20px) rotate(${Math.random()*360}deg)`;
    wrap.appendChild(s);
  }
  document.body.appendChild(wrap);
  setTimeout(() => wrap.remove(), 1800);
}
