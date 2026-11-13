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
    db.users[userId] = { balance: START_COINS, createdAt: Date.now() };
    dirty = true;
  }
  return db.users[userId];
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
  const balance = addBalance(userId, BONUS_AMOUNT); // addBalance ставит dirty → lastBonus тоже сохранится
  return { claimed: true, amount: BONUS_AMOUNT, balance, nextInMs: BONUS_INTERVAL };
}
