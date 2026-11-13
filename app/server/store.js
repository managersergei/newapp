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
