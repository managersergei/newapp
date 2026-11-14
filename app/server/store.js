// Простое хранилище баланса (JSON-файл, без зависимостей).
// Этап 2: заменить на SQLite. Сейчас — достаточно для MVP.
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const DATA = path.join(__dirname, 'data.json');
const START_COINS = 1000; // стартовые монеты новому игроку

let db = { users: {} };
try {
  db = JSON.parse(fs.readFileSync(DATA, 'utf8'));
} catch {
  /* первый запуск */
}

let dirty = false;
function persist() {
  if (!dirty) return;
  fs.writeFileSync(DATA, JSON.stringify(db, null, 2));
  dirty = false;
}
setInterval(persist, 3000).unref?.();
process.on('exit', persist);

export function ensureUser(userId) {
  if (!db.users[userId]) {
    const now = Date.now();
    db.users[userId] = {
      balance: START_COINS, createdAt: now, firstSeen: now, lastSeen: now,
      gamesPlayed: 0, byGame: { mines: 0, crash: 0, chicken: 0, slots: 0 }, bonusesClaimed: 0,
    };
    dirty = true;
  }
  return db.users[userId];
}

// --- Аналитика по НАШИМ юзерам (данные только нашего приложения) ---
export function touchUser(userId) {
  const u = ensureUser(userId);
  u.lastSeen = Date.now();
  dirty = true;
  return u;
}

export function recordGame(userId, game) {
  const u = ensureUser(userId);
  u.gamesPlayed = (u.gamesPlayed || 0) + 1;
  if (!u.byGame) u.byGame = { mines: 0, crash: 0, chicken: 0, slots: 0 };
  if (game in u.byGame) u.byGame[game] += 1;
  u.lastSeen = Date.now();
  dirty = true;
}

export function statsSummary() {
  const now = Date.now();
  const users = Object.values(db.users);
  const active = (ms) => users.filter((u) => now - (u.lastSeen || 0) <= ms).length;
  const byGame = { mines: 0, crash: 0, chicken: 0, slots: 0 };
  let totalGames = 0;
  for (const u of users) {
    for (const k of Object.keys(byGame)) byGame[k] += u.byGame?.[k] || 0;
    totalGames += u.gamesPlayed || 0;
  }
  return {
    totalUsers: users.length,
    active24h: active(24 * 3600e3),
    active7d: active(7 * 24 * 3600e3),
    totalGames, byGame,
  };
}

export function userList() {
  return Object.entries(db.users)
    .map(([id, u]) => ({
      id, balance: u.balance, level: levelInfo(id).level,
      lastSeen: u.lastSeen || 0, gamesPlayed: u.gamesPlayed || 0,
      bonusesClaimed: u.bonusesClaimed || 0,
    }))
    .sort((a, b) => b.gamesPlayed - a.gamesPlayed);
}

export function getBalance(userId) {
  return ensureUser(userId).balance;
}

export function addBalance(userId, delta) {
  const u = ensureUser(userId);
  u.balance = Math.round((u.balance + delta) * 100) / 100;
  dirty = true;
  return u.balance;
}

// Списать ставку, если хватает. Возвращает true/false.
export function debit(userId, amount) {
  const u = ensureUser(userId);
  if (amount <= 0 || u.balance < amount) return false;
  u.balance = Math.round((u.balance - amount) * 100) / 100;
  dirty = true;
  return true;
}

// --- Прогрессия (XP / уровень) ---
// level = floor(sqrt(xp/100)) + 1 ; порог уровня L = 100·(L-1)^2
export function addXp(userId, amount) {
  const u = ensureUser(userId);
  u.xp = (u.xp || 0) + amount;
  dirty = true;
  return u.xp;
}

export function levelInfo(userId) {
  const u = ensureUser(userId);
  const xp = u.xp || 0;
  const level = Math.floor(Math.sqrt(xp / 100)) + 1;
  const base = 100 * (level - 1) * (level - 1);
  const next = 100 * level * level;
  return { xp, level, xpInLevel: xp - base, xpForNext: next - base };
}

// --- Сигналы (вводятся админом вручную, никаких внешних источников) ---
// Структура: { id, game, title, body, createdAt }
if (!db.signals) db.signals = [];

export function listSignals() {
  return [...db.signals].sort((a, b) => b.createdAt - a.createdAt);
}

export function addSignal({ game, title, body }) {
  const id = Math.random().toString(36).slice(2, 10);
  const s = { id, game: String(game || 'общее').slice(0, 24), title: String(title || '').slice(0, 120), body: String(body || '').slice(0, 1000), createdAt: Date.now() };
  db.signals.unshift(s);
  if (db.signals.length > 100) db.signals.length = 100;
  dirty = true;
  return s;
}

export function removeSignal(id) {
  const n = db.signals.length;
  db.signals = db.signals.filter((s) => s.id !== id);
  dirty = true;
  return db.signals.length < n;
}

// Топ игроков по балансу (для лидерборда).
export function topPlayers(limit = 20) {
  return Object.entries(db.users)
    .map(([id, u]) => ({ id, balance: u.balance, level: levelInfo(id).level }))
    .sort((a, b) => b.balance - a.balance)
    .slice(0, limit);
}

// --- Ежедневный бонус ---
export const BONUS_AMOUNT = 500;
export const BONUS_INTERVAL = 24 * 60 * 60 * 1000; // 24ч

export function bonusStatus(userId) {
  const u = ensureUser(userId);
  const elapsed = Date.now() - (u.lastBonus || 0);
  const claimable = elapsed >= BONUS_INTERVAL;
  return { claimable, nextInMs: claimable ? 0 : BONUS_INTERVAL - elapsed };
}

export function claimBonus(userId) {
  const u = ensureUser(userId);
  const st = bonusStatus(userId);
  if (!st.claimable) {
    return { claimed: false, amount: 0, balance: u.balance, nextInMs: st.nextInMs };
  }
  u.lastBonus = Date.now();
  u.bonusesClaimed = (u.bonusesClaimed || 0) + 1;
  const balance = addBalance(userId, BONUS_AMOUNT); // addBalance ставит dirty → lastBonus/bonusesClaimed тоже сохранятся
  return { claimed: true, amount: BONUS_AMOUNT, balance, nextInMs: BONUS_INTERVAL };
}
