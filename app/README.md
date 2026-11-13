# hub-games — Telegram Mini App (честный хаб игр)

Play-money хаб игр на виртуальных монетах. Server-authoritative, provably-fair.
Монетизация и спорные механики в код не входят (см. `../docs/РЕШЕНИЯ.md`).

## Структура
```
app/
  shared/                 общий код (клиент+сервер)
    provablyFair.js       HMAC-SHA256 commit-reveal, честная раскладка
    games/mines.js        математика множителя Mines
  server/                 node:http, нулевые зависимости
    index.js              эндпоинты, server-authoritative
    telegramAuth.js       проверка initData
    store.js              баланс монет (JSON; этап 2 → SQLite)
    selftest.js           тесты ядра
  client/                 TMA-клиент (vite+react+ts) — этап 5
```

## Запуск сервера
```bash
cd app
node server/index.js          # DEV-режим без BOT_TOKEN (игрок dev-user)
BOT_TOKEN=xx:yyy node server/index.js   # прод: проверка Telegram initData
```
Порт: `PORT` (по умолчанию 3000).

## Тесты ядра
```bash
cd app && npm test
```

## API (MVP)
- `POST /api/session` → `{ userId, balance }` (тело: `{ initData }`)
- `POST /api/mines/start` `{ bet, mineCount(1..24), clientSeed?, initData }`
  → `{ gameId, serverSeedHash, clientSeed, tiles, balance }`
- `POST /api/mines/reveal` `{ gameId, tile, initData }`
  → safe: `{ multiplier, potential }` | bust: `{ mines, serverSeed }` | cleared
- `POST /api/mines/cashout` `{ gameId, initData }`
  → `{ multiplier, payout, serverSeed, mines, balance }`

serverSeedHash выдаётся до ставки; serverSeed раскрывается в конце — проверка
честности на стороне игрока.

## Статус
Этап 1: ядро + сервер + Mines. Дальше по `../docs/ПЛАН.md` (клиент, Crash,
Chicken Road, UI, слоты).
