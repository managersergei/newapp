/* router.js — minimal hash router with push/pop, scroll memory,
 * and Telegram BackButton registration. Under 2 KB.
 * ------------------------------------------------- */

import { tg, h } from "./util.js";

const SCROLL_KEY = "vp.scroll";

/** Internal navigation stack. First entry is the "root" and never pops. */
const stack = [];

/** Registered route handlers: path pattern → render(params, ctx). */
const routes = [];

/** Active render callback — called on every navigation. */
let onChange = () => {};

export function defineRoute(pattern, render) {
  routes.push({ pattern, render });
}

function parseHash() {
  const raw = (window.location.hash || "#/").replace(/^#/, "");
  const [path, qs] = raw.split("?");
  const query = Object.fromEntries(new URLSearchParams(qs || "").entries());
  return { path: path || "/", query };
}

function match(path) {
  for (const r of routes) {
    const re = new RegExp(
      "^" +
        r.pattern.replace(/:[^/]+/g, "([^/]+)").replace(/\//g, "\\/") +
        "$"
    );
    const m = path.match(re);
    if (!m) continue;
    const keys = (r.pattern.match(/:([^/]+)/g) || []).map((k) => k.slice(1));
    const params = {};
    keys.forEach((k, i) => (params[k] = decodeURIComponent(m[i + 1])));
    return { render: r.render, params };
  }
  return null;
}

/** Push a new route; browser back is the way to pop. */
export function navigate(path, { replace = false } = {}) {
  if (!replace) h.light();
  if (replace) window.location.replace("#" + path);
  else window.location.hash = path;
}

/** Programmatic pop. */
export function back() {
  if (stack.length > 1) {
    window.history.back();
  }
}

function saveScroll(routeKey) {
  const all = JSON.parse(sessionStorage.getItem(SCROLL_KEY) || "{}");
  all[routeKey] = window.scrollY;
  sessionStorage.setItem(SCROLL_KEY, JSON.stringify(all));
}

function restoreScroll(routeKey) {
  const all = JSON.parse(sessionStorage.getItem(SCROLL_KEY) || "{}");
  const y = all[routeKey] || 0;
  requestAnimationFrame(() => window.scrollTo(0, y));
}

let lastKey = null;

async function dispatch() {
  const { path, query } = parseHash();
  const m = match(path);
  if (!m) {
    navigate("/", { replace: true });
    return;
  }
  // persist previous scroll before swapping screens
  if (lastKey) saveScroll(lastKey);
  lastKey = path;

  // update stack for back-button
  if (stack[stack.length - 1] !== path) stack.push(path);
  updateBackButton();

  try {
    await m.render(m.params, { query, path });
  } catch (err) {
    console.error("[router] render error:", err);
  }
  restoreScroll(path);
  onChange(path);
}

function updateBackButton() {
  if (!tg?.BackButton) return;
  if (stack.length > 1 && !isRoot(stack[stack.length - 1])) {
    tg.BackButton.show();
  } else {
    tg.BackButton.hide();
  }
}

function isRoot(path) {
  return path === "/" || path === "/chats" || path === "/vault" || path === "/create" || path === "/store";
}

export function start(renderCallback) {
  onChange = renderCallback || (() => {});
  window.addEventListener("hashchange", dispatch);
  window.addEventListener("popstate", () => {
    // trim stack on back
    if (stack.length > 1) stack.pop();
    updateBackButton();
  });
  if (tg?.BackButton) {
    tg.BackButton.onClick(() => {
      if (stack.length > 1) back();
    });
  }
  dispatch();
}

export function currentPath() {
  return parseHash().path;
}
