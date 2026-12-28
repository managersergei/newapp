/* util.js — shared helpers, under 2KB
 * ------------------------------------------------- */

export const tg = (typeof window !== "undefined" && window.Telegram?.WebApp) || null;

export function esc(str) {
  return String(str ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

/** Haptic shortcuts — safe if WebApp.HapticFeedback is missing (older TG clients). */
export const h = {
  tap()         { try { tg?.HapticFeedback?.selectionChanged?.(); } catch {} },
  light()       { try { tg?.HapticFeedback?.impactOccurred?.("light"); } catch {} },
  medium()      { try { tg?.HapticFeedback?.impactOccurred?.("medium"); } catch {} },
  heavy()       { try { tg?.HapticFeedback?.impactOccurred?.("heavy"); } catch {} },
  ok()          { try { tg?.HapticFeedback?.notificationOccurred?.("success"); } catch {} },
  warn()        { try { tg?.HapticFeedback?.notificationOccurred?.("warning"); } catch {} },
  err()         { try { tg?.HapticFeedback?.notificationOccurred?.("error"); } catch {} },
};

/** Fetch wrapper that always carries Telegram init data. */
export async function api(path, opts = {}) {
  const headers = { "Content-Type": "application/json", ...(opts.headers || {}) };
  if (tg?.initData) headers["X-Telegram-Init-Data"] = tg.initData;
  const r = await fetch(path, { ...opts, headers });
  const data = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(data.detail || `Error ${r.status}`);
  return data;
}

/** Relative-time formatter, RU bias. */
export function timeAgo(ts, isRu = true) {
  if (!ts) return "";
  const t = typeof ts === "number" ? ts : new Date(ts).getTime();
  const diff = Math.max(0, Date.now() - t) / 1000;
  if (diff < 60) return isRu ? "сейчас" : "now";
  if (diff < 3600) return `${Math.floor(diff / 60)}${isRu ? "м" : "m"}`;
  if (diff < 86400) return `${Math.floor(diff / 3600)}${isRu ? "ч" : "h"}`;
  return `${Math.floor(diff / 86400)}${isRu ? "д" : "d"}`;
}

/** Simple localStorage with try/catch. */
export const store = {
  get(k, fallback = null) {
    try { const v = localStorage.getItem(k); return v == null ? fallback : JSON.parse(v); }
    catch { return fallback; }
  },
  set(k, v) { try { localStorage.setItem(k, JSON.stringify(v)); } catch {} },
  del(k)    { try { localStorage.removeItem(k); } catch {} },
};

/** Normalize a mood keyword → class suffix for color-coded dot. */
export function moodClass(mood) {
  const m = String(mood || "").toLowerCase();
  if (/play|flirt|tease?/.test(m)) return "mood-tease";
  if (/tender|soft|warm|sweet/.test(m)) return "mood-tender";
  if (/sub|shy|brat/.test(m)) return "mood-sub";
  if (/dom|fierce|hot/.test(m)) return "mood-dom";
  if (/dark|moody|cold/.test(m)) return "mood-dark";
  if (/playful|happy|bright/.test(m)) return "mood-playful";
  return "";
}

/* -----------------------------------------------------------
 * A11y helpers — WCAG 2.2 AA
 * ----------------------------------------------------------- */

const FOCUSABLE =
  'a[href], area[href], button:not([disabled]), input:not([disabled]):not([type="hidden"]),' +
  'select:not([disabled]), textarea:not([disabled]), iframe, object, embed,' +
  '[tabindex]:not([tabindex="-1"]), [contenteditable="true"]';

/**
 * Trap focus inside `root` and close on Esc.
 * Returns a cleanup fn that restores focus to the opener.
 *
 * @param {HTMLElement} root — the dialog / sheet DOM root (role="dialog").
 * @param {() => void} onClose — called when Esc pressed or backdrop clicked.
 * @param {HTMLElement} [opener] — element that opened the dialog; focus goes
 *        back to it on close. Defaults to document.activeElement at call time.
 */
export function trapFocus(root, onClose, opener = document.activeElement) {
  if (!root) return () => {};
  const prevBodyOverflow = document.body.style.overflow;
  document.body.style.overflow = "hidden";

  // First focus: first interactive child, else the root itself.
  const focusables = () => Array.from(root.querySelectorAll(FOCUSABLE))
    .filter((el) => !el.hasAttribute("disabled") && el.offsetParent !== null);
  requestAnimationFrame(() => {
    const first = focusables()[0] || root;
    if (!root.hasAttribute("tabindex")) root.setAttribute("tabindex", "-1");
    try { first.focus({ preventScroll: true }); } catch {}
  });

  const onKey = (ev) => {
    if (ev.key === "Escape" || ev.key === "Esc") {
      ev.preventDefault();
      onClose?.();
      return;
    }
    if (ev.key !== "Tab") return;
    const list = focusables();
    if (list.length === 0) { ev.preventDefault(); return; }
    const first = list[0];
    const last = list[list.length - 1];
    const active = document.activeElement;
    if (ev.shiftKey && active === first) {
      ev.preventDefault();
      last.focus();
    } else if (!ev.shiftKey && active === last) {
      ev.preventDefault();
      first.focus();
    }
  };
  document.addEventListener("keydown", onKey, true);

  return function release() {
    document.removeEventListener("keydown", onKey, true);
    document.body.style.overflow = prevBodyOverflow;
    try { opener?.focus?.({ preventScroll: true }); } catch {}
  };
}

/** Announce a message in a polite/assertive live region (WCAG 4.1.3). */
export function announce(msg, mode = "polite") {
  const id = mode === "assertive" ? "alert-live" : "toast-live";
  const el = document.getElementById(id);
  if (!el) return;
  // Clear then set — some SRs don't re-announce identical text.
  el.textContent = "";
  requestAnimationFrame(() => { el.textContent = String(msg || ""); });
}
