/* Tiny hash router — match only, no deps.
 * Enough for the mirror: Route (path, element), Routes, useNavigate,
 * useLocation, useParams, Link, HashRouter. */

import React, { createContext, useContext, useEffect, useState } from "react";

const RouterCtx = createContext(null);

function parseHash() {
  const raw = (typeof window !== "undefined" ? window.location.hash : "#/").replace(/^#/, "");
  const [path, qs] = raw.split("?");
  return { pathname: path || "/", query: Object.fromEntries(new URLSearchParams(qs || "")) };
}

export function HashRouter({ children }) {
  const [loc, setLoc] = useState(parseHash());
  useEffect(() => {
    const onHash = () => setLoc(parseHash());
    window.addEventListener("hashchange", onHash);
    return () => window.removeEventListener("hashchange", onHash);
  }, []);
  const navigate = (to) => {
    window.location.hash = to;
  };
  return (
    <RouterCtx.Provider value={{ loc, navigate }}>
      {children}
    </RouterCtx.Provider>
  );
}

export function useLocation() {
  const { loc } = useContext(RouterCtx);
  return loc;
}
export function useNavigate() {
  const { navigate } = useContext(RouterCtx);
  return navigate;
}
export function useParams() {
  const { loc } = useContext(RouterCtx);
  return loc?.__params || {};
}

export function Routes({ children }) {
  const { loc } = useContext(RouterCtx);
  const kids = React.Children.toArray(children);
  for (const el of kids) {
    const { path, element } = el.props;
    const re = new RegExp(
      "^" + path.replace(/:[^/]+/g, "([^/]+)").replace(/\//g, "\\/") + "$"
    );
    const m = loc.pathname.match(re);
    if (m) {
      const keys = (path.match(/:([^/]+)/g) || []).map((k) => k.slice(1));
      const params = {};
      keys.forEach((k, i) => (params[k] = decodeURIComponent(m[i + 1])));
      loc.__params = params;
      return element;
    }
  }
  return null;
}

export function Route() { return null; }

export function Link({ to, children, className }) {
  const navigate = useNavigate();
  return (
    <a href={"#" + to} className={className}
       onClick={(e) => { e.preventDefault(); navigate(to); }}>
      {children}
    </a>
  );
}
