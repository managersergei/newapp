// API-клиент хаба. initData берём из Telegram WebApp (в браузере пусто →
// сервер в DEV-режиме выдаёт dev-user). Все исходы считает сервер.
const BASE = (import.meta as { env?: { VITE_API_URL?: string } }).env?.VITE_API_URL || '';

function initData(): string {
  const w = window as unknown as { Telegram?: { WebApp?: { initData?: string } } };
  return w.Telegram?.WebApp?.initData || '';
}

async function post<T = unknown>(path: string, body: Record<string, unknown> = {}): Promise<T> {
  const res = await fetch(`${BASE}${path}`, {
    method: 'POST',
    headers: { 'content-type': 'application/json' },
    body: JSON.stringify({ ...body, initData: initData() }),
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error((data as { error?: string }).error || `HTTP ${res.status}`);
  return data as T;
}

export interface BonusStatus { claimable: boolean; nextInMs: number }
export interface LevelInfo { xp: number; level: number; xpInLevel: number; xpForNext: number }
export interface Session { userId: string; balance: number; bonus?: BonusStatus; level?: LevelInfo }

export const api = {
  session: () => post<Session>('/api/session'),
  minesStart: (bet: number, mineCount: number) => post('/api/mines/start', { bet, mineCount }),
  minesReveal: (gameId: string, tile: number) => post('/api/mines/reveal', { gameId, tile }),
  minesCashout: (gameId: string) => post('/api/mines/cashout', { gameId }),
  crashStart: (bet: number) => post('/api/crash/start', { bet }),
  crashState: (gameId: string) => post('/api/crash/state', { gameId }),
  crashCashout: (gameId: string) => post('/api/crash/cashout', { gameId }),
  chickenStart: (bet: number, difficulty: string) => post('/api/chicken/start', { bet, difficulty }),
  chickenStep: (gameId: string) => post('/api/chicken/step', { gameId }),
  chickenCashout: (gameId: string) => post('/api/chicken/cashout', { gameId }),
  slotsSpin: (bet: number) => post('/api/slots/spin', { bet }),
  claimBonus: () => post<{ claimed: boolean; amount: number; balance: number; nextInMs: number }>('/api/bonus/claim'),
  leaderboard: () => post<{ players: LbPlayer[] }>('/api/leaderboard'),
  stats: () => post<StatsResponse>('/api/stats'),
  signals: () => post<{ signals: Signal[] }>('/api/signals'),
  signalAdd: (game: string, title: string, body: string) =>
    post<{ ok: boolean; signal: Signal }>('/api/signals/admin', { action: 'add', game, title, body }),
  signalRemove: (id: string) => post<{ ok: boolean }>('/api/signals/admin', { action: 'remove', id }),
};

export interface Signal { id: string; game: string; title: string; body: string; createdAt: number }

export interface LbPlayer { id: string; balance: number; level: number }
export interface StatsSummary {
  totalUsers: number; active24h: number; active7d: number;
  totalGames: number; byGame: { mines: number; crash: number; chicken: number; slots: number };
}
export interface StatsUser {
  id: string; balance: number; level: number; lastSeen: number;
  gamesPlayed: number; bonusesClaimed: number;
}
export interface StatsResponse { summary: StatsSummary; users: StatsUser[] }

// Инициализация Telegram WebApp (безопасно и в браузере).
export function initTelegram(): void {
  const w = window as unknown as { Telegram?: { WebApp?: { ready?: () => void; expand?: () => void } } };
  const tg = w.Telegram?.WebApp;
  try { tg?.ready?.(); tg?.expand?.(); } catch { /* браузер без Telegram */ }
}
