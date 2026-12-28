const tg = typeof window !== "undefined" ? window.Telegram?.WebApp : null;

export async function apiFetch(path, options = {}) {
  const headers = { "Content-Type": "application/json", ...(options.headers || {}) };
  if (tg?.initData) headers["X-Telegram-Init-Data"] = tg.initData;
  const resp = await fetch(path, { ...options, headers });
  const data = await resp.json().catch(() => ({}));
  if (!resp.ok) throw new Error(data.detail || `HTTP ${resp.status}`);
  return data;
}

export const h = {
  tap()    { try { tg?.HapticFeedback?.selectionChanged?.(); } catch {} },
  light()  { try { tg?.HapticFeedback?.impactOccurred?.("light"); } catch {} },
  medium() { try { tg?.HapticFeedback?.impactOccurred?.("medium"); } catch {} },
  ok()     { try { tg?.HapticFeedback?.notificationOccurred?.("success"); } catch {} },
  warn()   { try { tg?.HapticFeedback?.notificationOccurred?.("warning"); } catch {} },
  err()    { try { tg?.HapticFeedback?.notificationOccurred?.("error"); } catch {} },
};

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
