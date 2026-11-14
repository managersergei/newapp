// Сервер хаба — node:http, нулевые зависимости. Server-authoritative:
// расклад мин, вскрытие и баланс считает сервер; клиент не решает исход.
import http from 'node:http';
import crypto from 'node:crypto';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { verifyInitData } from './telegramAuth.js';
import { ensureUser, getBalance, addBalance, debit, bonusStatus, claimBonus, addXp, levelInfo, topPlayers, touchUser, recordGame, statsSummary, userList, listSignals, addSignal, removeSignal } from './store.js';
import { genServerSeed, hashServerSeed, minePositions } from '../shared/provablyFair.js';
import { minesMultiplier, maxSafeTiles, TILES } from '../shared/games/mines.js';
import { crashPoint, crashMultiplierAt } from '../shared/games/crash.js';
import { chickenMultiplier, chickenDangers, lanesOf } from '../shared/games/chickenroad.js';
import { spin as slotsSpin } from '../shared/games/slots.js';

const __dirname = path.dirname(fileURLToPath(import.meta.url));

// Загрузка server/.env (без зависимостей), если файл есть. Реальные env-переменные
// (из хоста) имеют приоритет и не перезаписываются.
try {
  const envRaw = fs.readFileSync(path.join(__dirname, '.env'), 'utf8');
  for (const line of envRaw.split('\n')) {
    const m = line.match(/^\s*([A-Za-z_][A-Za-z0-9_.-]*)\s*=\s*(.*?)\s*$/);
    if (m && !(m[1] in process.env)) process.env[m[1]] = m[2].replace(/^["']|["']$/g, '');
  }
} catch { /* .env нет — нормально */ }

const PORT = process.env.PORT || 3000;
const BOT_TOKEN = process.env.BOT_TOKEN || '';
const DEV = !BOT_TOKEN; // без токена — dev-режим (фиксированный игрок)
const ADMIN_IDS = (process.env.ADMIN_IDS || '').split(',').map((s) => s.trim()).filter(Boolean);
function isAdmin(userId) {
  if (DEV) return true; // локальная разработка
  return ADMIN_IDS.length > 0 && ADMIN_IDS.includes(userId);
}
const CLIENT_DIR = path.join(__dirname, '..', 'client', 'dist');

// Активные игры в памяти (этап 2 — вынести в стор).
const games = new Map(); // gameId -> state

function json(res, code, obj) {
  const body = JSON.stringify(obj);
  res.writeHead(code, { 'content-type': 'application/json', 'access-control-allow-origin': '*' });
  res.end(body);
}

function readBody(req) {
  return new Promise((resolve) => {
    let d = '';
    req.on('data', (c) => (d += c));
    req.on('end', () => {
      try { resolve(d ? JSON.parse(d) : {}); } catch { resolve({}); }
    });
  });
}

// Достаём userId из initData (или dev-игрок).
function authUser(body) {
  if (DEV) return 'dev-user';
  const u = verifyInitData(body.initData, BOT_TOKEN);
  return u ? u.id : null;
}

const routes = {
  'POST /api/session': async (req, res, body) => {
    const userId = authUser(body);
    if (!userId) return json(res, 401, { error: 'bad initData' });
    ensureUser(userId);
    touchUser(userId);
    json(res, 200, { userId, balance: getBalance(userId), bonus: bonusStatus(userId), level: levelInfo(userId) });
  },

  'POST /api/bonus/claim': async (req, res, body) => {
    const userId = authUser(body);
    if (!userId) return json(res, 401, { error: 'bad initData' });
    json(res, 200, claimBonus(userId));
  },

  'POST /api/leaderboard': async (req, res, body) => {
    const userId = authUser(body);
    if (!userId) return json(res, 401, { error: 'bad initData' });
    json(res, 200, { players: topPlayers(20) });
  },

  // Сигналы: публичный список для всех юзеров.
  'POST /api/signals': async (req, res, body) => {
    const userId = authUser(body);
    if (!userId) return json(res, 401, { error: 'bad initData' });
    json(res, 200, { signals: listSignals() });
  },

  // Админ: добавить/удалить сигнал вручную. Автоподтяжки извне нет.
  'POST /api/signals/admin': async (req, res, body) => {
    const userId = authUser(body);
    if (!userId) return json(res, 401, { error: 'bad initData' });
    if (!isAdmin(userId)) return json(res, 403, { error: 'forbidden' });
    if (body.action === 'add') {
      const s = addSignal({ game: body.game, title: body.title, body: body.body });
      return json(res, 200, { ok: true, signal: s });
    }
    if (body.action === 'remove' && body.id) {
      return json(res, 200, { ok: removeSignal(String(body.id)) });
    }
    json(res, 400, { error: 'bad action' });
  },

  // Аналитика по НАШИМ юзерам (админ-гейт). Данные только нашего приложения.
  'POST /api/stats': async (req, res, body) => {
    const userId = authUser(body);
    if (!userId) return json(res, 401, { error: 'bad initData' });
    if (!isAdmin(userId)) return json(res, 403, { error: 'forbidden' });
    json(res, 200, { summary: statsSummary(), users: userList() });
  },

  'POST /api/mines/start': async (req, res, body) => {
    const userId = authUser(body);
    if (!userId) return json(res, 401, { error: 'bad initData' });
    const bet = Number(body.bet);
    const mineCount = Number(body.mineCount);
    if (!(bet > 0) || !Number.isInteger(mineCount) || mineCount < 1 || mineCount > 24) {
      return json(res, 400, { error: 'bad bet/mineCount' });
    }
    if (!debit(userId, bet)) return json(res, 400, { error: 'insufficient balance' });

    const serverSeed = genServerSeed();
    const clientSeed = String(body.clientSeed || crypto.randomBytes(8).toString('hex')).slice(0, 64);
    const nonce = 0;
    addXp(userId, 10);
    recordGame(userId, 'mines');
    const mines = minePositions(serverSeed, clientSeed, nonce, mineCount, TILES);
    const gameId = crypto.randomUUID();
    games.set(gameId, {
      userId, bet, mineCount, mines, serverSeed, clientSeed, nonce,
      revealed: [], status: 'active', createdAt: Date.now(),
    });
    json(res, 200, {
      gameId, tiles: TILES, mineCount, bet,
      serverSeedHash: hashServerSeed(serverSeed),
      clientSeed, balance: getBalance(userId),
    });
  },

  'POST /api/mines/reveal': async (req, res, body) => {
    const userId = authUser(body);
    const g = games.get(body.gameId);
    if (!g || g.userId !== userId || g.status !== 'active') return json(res, 400, { error: 'no active game' });
    const tile = Number(body.tile);
    if (!Number.isInteger(tile) || tile < 0 || tile >= TILES) return json(res, 400, { error: 'bad tile' });
    if (g.revealed.includes(tile)) return json(res, 400, { error: 'already revealed' });

    if (g.mines.has(tile)) {
      g.status = 'bust';
      return json(res, 200, {
        result: 'bust', tile, payout: 0,
        mines: [...g.mines], serverSeed: g.serverSeed, balance: getBalance(userId),
      });
    }
    g.revealed.push(tile);
    const mult = minesMultiplier(g.revealed.length, g.mineCount);
    const cleared = g.revealed.length === maxSafeTiles(g.mineCount);
    if (cleared) {
      const payout = Math.round(g.bet * mult * 100) / 100;
      g.status = 'won';
      addBalance(userId, payout);
      return json(res, 200, {
        result: 'cleared', tile, multiplier: mult, payout,
        revealed: g.revealed, mines: [...g.mines], serverSeed: g.serverSeed, balance: getBalance(userId),
      });
    }
    json(res, 200, {
      result: 'safe', tile, multiplier: mult,
      revealedCount: g.revealed.length, potential: Math.round(g.bet * mult * 100) / 100,
    });
  },

  'POST /api/mines/cashout': async (req, res, body) => {
    const userId = authUser(body);
    const g = games.get(body.gameId);
    if (!g || g.userId !== userId || g.status !== 'active') return json(res, 400, { error: 'no active game' });
    if (g.revealed.length === 0) return json(res, 400, { error: 'reveal at least one tile' });
    const mult = minesMultiplier(g.revealed.length, g.mineCount);
    const payout = Math.round(g.bet * mult * 100) / 100;
    g.status = 'won';
    addBalance(userId, payout);
    json(res, 200, {
      result: 'cashout', multiplier: mult, payout,
      revealed: g.revealed, mines: [...g.mines], serverSeed: g.serverSeed, balance: getBalance(userId),
    });
  },

  // --- Crash (server-authoritative; серверные часы решают исход) ---
  'POST /api/crash/start': async (req, res, body) => {
    const userId = authUser(body);
    if (!userId) return json(res, 401, { error: 'bad initData' });
    const bet = Number(body.bet);
    if (!(bet > 0)) return json(res, 400, { error: 'bad bet' });
    if (!debit(userId, bet)) return json(res, 400, { error: 'insufficient balance' });
    const serverSeed = genServerSeed();
    const clientSeed = String(body.clientSeed || crypto.randomBytes(8).toString('hex')).slice(0, 64);
    const nonce = 0;
    addXp(userId, 10);
    recordGame(userId, 'crash');
    const point = crashPoint(serverSeed, clientSeed, nonce); // скрыт до конца
    const gameId = crypto.randomUUID();
    games.set(gameId, {
      game: 'crash', userId, bet, serverSeed, clientSeed, nonce,
      crashPoint: point, startedAt: Date.now(), status: 'active',
    });
    json(res, 200, {
      gameId, bet, serverSeedHash: hashServerSeed(serverSeed), clientSeed,
      balance: getBalance(userId),
    });
  },

  // Текущий множитель по часам сервера; если кривая дошла до точки краха — bust.
  'POST /api/crash/state': async (req, res, body) => {
    const userId = authUser(body);
    const g = games.get(body.gameId);
    if (!g || g.userId !== userId || g.game !== 'crash') return json(res, 400, { error: 'no game' });
    const cur = crashMultiplierAt(Date.now() - g.startedAt);
    const out = { status: g.status, multiplier: Math.min(cur, g.crashPoint) };
    if (g.status === 'active' && cur >= g.crashPoint) {
      g.status = 'bust';
      out.status = 'bust';
    }
    if (g.status !== 'active') {
      out.crashPoint = g.crashPoint;
      out.serverSeed = g.serverSeed;
    }
    json(res, 200, out);
  },

  'POST /api/crash/cashout': async (req, res, body) => {
    const userId = authUser(body);
    const g = games.get(body.gameId);
    if (!g || g.userId !== userId || g.game !== 'crash' || g.status !== 'active') {
      return json(res, 400, { error: 'no active game' });
    }
    const cur = crashMultiplierAt(Date.now() - g.startedAt);
    if (cur >= g.crashPoint) {
      g.status = 'bust';
      return json(res, 200, {
        result: 'bust', crashPoint: g.crashPoint, serverSeed: g.serverSeed,
        payout: 0, balance: getBalance(userId),
      });
    }
    const payout = Math.round(g.bet * cur * 100) / 100;
    g.status = 'won';
    addBalance(userId, payout);
    json(res, 200, {
      result: 'cashout', multiplier: Math.round(cur * 100) / 100, payout,
      crashPoint: g.crashPoint, serverSeed: g.serverSeed, balance: getBalance(userId),
    });
  },

  // --- Chicken Road (server-authoritative; шаги по «дороге») ---
  'POST /api/chicken/start': async (req, res, body) => {
    const userId = authUser(body);
    if (!userId) return json(res, 401, { error: 'bad initData' });
    const bet = Number(body.bet);
    const diff = ['easy', 'medium', 'hard', 'hardcore'].includes(body.difficulty) ? body.difficulty : 'easy';
    if (!(bet > 0)) return json(res, 400, { error: 'bad bet' });
    if (!debit(userId, bet)) return json(res, 400, { error: 'insufficient balance' });
    const serverSeed = genServerSeed();
    const clientSeed = String(body.clientSeed || crypto.randomBytes(8).toString('hex')).slice(0, 64);
    const nonce = 0;
    addXp(userId, 10);
    recordGame(userId, 'chicken');
    const dangers = chickenDangers(serverSeed, clientSeed, nonce, diff);
    const gameId = crypto.randomUUID();
    games.set(gameId, {
      game: 'chicken', userId, bet, difficulty: diff, serverSeed, clientSeed, nonce,
      dangers, step: 0, status: 'active', createdAt: Date.now(),
    });
    json(res, 200, {
      gameId, bet, difficulty: diff, lanes: lanesOf(diff),
      serverSeedHash: hashServerSeed(serverSeed), clientSeed, balance: getBalance(userId),
    });
  },

  'POST /api/chicken/step': async (req, res, body) => {
    const userId = authUser(body);
    const g = games.get(body.gameId);
    if (!g || g.userId !== userId || g.game !== 'chicken' || g.status !== 'active') {
      return json(res, 400, { error: 'no active game' });
    }
    const idx = g.step; // пересекаем полосу idx
    if (g.dangers.has(idx)) {
      g.status = 'bust';
      return json(res, 200, {
        result: 'bust', step: idx, payout: 0,
        dangers: [...g.dangers], serverSeed: g.serverSeed, balance: getBalance(userId),
      });
    }
    g.step += 1;
    const mult = chickenMultiplier(g.step, g.difficulty);
    if (g.step >= lanesOf(g.difficulty)) {
      const payout = Math.round(g.bet * mult * 100) / 100;
      g.status = 'won';
      addBalance(userId, payout);
      return json(res, 200, {
        result: 'cleared', step: g.step, multiplier: mult, payout,
        dangers: [...g.dangers], serverSeed: g.serverSeed, balance: getBalance(userId),
      });
    }
    json(res, 200, {
      result: 'safe', step: g.step, multiplier: mult,
      potential: Math.round(g.bet * mult * 100) / 100,
    });
  },

  'POST /api/chicken/cashout': async (req, res, body) => {
    const userId = authUser(body);
    const g = games.get(body.gameId);
    if (!g || g.userId !== userId || g.game !== 'chicken' || g.status !== 'active') {
      return json(res, 400, { error: 'no active game' });
    }
    if (g.step < 1) return json(res, 400, { error: 'make at least one step' });
    const mult = chickenMultiplier(g.step, g.difficulty);
    const payout = Math.round(g.bet * mult * 100) / 100;
    g.status = 'won';
    addBalance(userId, payout);
    json(res, 200, {
      result: 'cashout', step: g.step, multiplier: mult, payout,
      dangers: [...g.dangers], serverSeed: g.serverSeed, balance: getBalance(userId),
    });
  },

  // --- Slots (мгновенный спин, pf раскрывается сразу) ---
  'POST /api/slots/spin': async (req, res, body) => {
    const userId = authUser(body);
    if (!userId) return json(res, 401, { error: 'bad initData' });
    const bet = Number(body.bet);
    if (!(bet > 0)) return json(res, 400, { error: 'bad bet' });
    if (!debit(userId, bet)) return json(res, 400, { error: 'insufficient balance' });
    const serverSeed = genServerSeed();
    const clientSeed = String(body.clientSeed || crypto.randomBytes(8).toString('hex')).slice(0, 64);
    addXp(userId, 10);
    recordGame(userId, 'slots');
    const result = slotsSpin(serverSeed, clientSeed, 0);
    const payout = Math.round(bet * result.multiplier * 100) / 100;
    if (payout > 0) addBalance(userId, payout);
    json(res, 200, {
      reels: result.reels, symbols: result.symbols, multiplier: result.multiplier,
      bet, payout, serverSeedHash: hashServerSeed(serverSeed), serverSeed, clientSeed,
      balance: getBalance(userId),
    });
  },
};

// Статика клиента (после сборки vite) + SPA-фоллбэк.
function serveStatic(req, res) {
  let rel = decodeURIComponent(req.url.split('?')[0]);
  if (rel === '/') rel = '/index.html';
  const file = path.join(CLIENT_DIR, rel);
  if (!file.startsWith(CLIENT_DIR)) return json(res, 403, { error: 'forbidden' });
  fs.readFile(file, (err, data) => {
    if (err) {
      const idx = path.join(CLIENT_DIR, 'index.html');
      return fs.readFile(idx, (e2, d2) => {
        if (e2) return json(res, 404, { error: 'not found (build client first)' });
        res.writeHead(200, { 'content-type': 'text/html' });
        res.end(d2);
      });
    }
    const ext = path.extname(file);
    const types = { '.html': 'text/html', '.js': 'text/javascript', '.css': 'text/css', '.json': 'application/json', '.svg': 'image/svg+xml', '.png': 'image/png' };
    res.writeHead(200, { 'content-type': types[ext] || 'application/octet-stream' });
    res.end(data);
  });
}

const server = http.createServer(async (req, res) => {
  if (req.method === 'OPTIONS') {
    res.writeHead(204, {
      'access-control-allow-origin': '*',
      'access-control-allow-methods': 'POST,GET,OPTIONS',
      'access-control-allow-headers': 'content-type',
    });
    return res.end();
  }
  const key = `${req.method} ${req.url.split('?')[0]}`;
  const handler = routes[key];
  if (handler) {
    const body = await readBody(req);
    return handler(req, res, body);
  }
  if (req.method === 'GET') return serveStatic(req, res);
  json(res, 404, { error: 'not found' });
});

server.listen(PORT, () => {
  console.log(`hub server on :${PORT} (${DEV ? 'DEV auth' : 'telegram initData auth'})`);
});
