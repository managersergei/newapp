/* screens/gate.js — 21+ age gate (first open only) */

import { esc, h, store } from "../util.js";

const KEY = "vp.age21";

export function hasPassedGate() {
  return store.get(KEY) === true;
}

export function openGate(t, onPass) {
  if (hasPassedGate()) { onPass?.(); return; }

  const node = document.createElement("div");
  node.className = "gate-backdrop";
  node.setAttribute("role", "dialog");
  node.setAttribute("aria-modal", "true");
  node.setAttribute("aria-labelledby", "gate-title");
  node.innerHTML = `
    <div class="gate-card">
      <div class="seal" aria-hidden="true">21+</div>
      <h1 id="gate-title">${esc(t.gateTitle)}</h1>
      <p>${esc(t.gateSub)}</p>
      <div class="gate-actions">
        <button class="btn btn--ghost" id="gate-no" aria-label="${esc(t.gateNo)}">${esc(t.gateNo)}</button>
        <button class="btn" id="gate-yes" aria-label="${esc(t.gateYes)}">${esc(t.gateYes)}</button>
      </div>
    </div>`;
  document.body.appendChild(node);

  node.querySelector("#gate-yes").addEventListener("click", () => {
    h.ok();
    store.set(KEY, true);
    node.remove();
    onPass?.();
  });
  node.querySelector("#gate-no").addEventListener("click", () => {
    h.warn();
    try { window.Telegram?.WebApp?.close?.(); } catch {}
  });
}
