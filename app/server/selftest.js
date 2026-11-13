// Быстрый self-тест ядра: математика Mines + детерминизм/честность pf.
// Запуск: node server/selftest.js  (нулевые зависимости).
import assert from 'node:assert';
import { minesMultiplier } from '../shared/games/mines.js';
import { minePositions, genServerSeed, hashServerSeed, floatStream } from '../shared/provablyFair.js';

let passed = 0;
function ok(name, cond) { assert.ok(cond, name); passed += 1; }

// 1. Контрольные точки множителя (из вытащенной формулы).
ok('m=1,k=1 ≈ 1.0312', Math.abs(minesMultiplier(1, 1) - 1.0312) < 0.001);
ok('m=24,k=1 = 24.75', Math.abs(minesMultiplier(24, 1) - 24.75) < 0.001);
ok('m=3,k=1 = 1.125 (0.99·25/22)', Math.abs(minesMultiplier(1, 3) - 1.125) < 0.001);
ok('k=0 → 1', minesMultiplier(0, 5) === 1);
ok('множитель растёт с k', minesMultiplier(2, 3) > minesMultiplier(1, 3));

// 2. Число мин всегда ровно mineCount, позиции в диапазоне.
const ss = genServerSeed();
for (const m of [1, 3, 5, 12, 24]) {
  const mines = minePositions(ss, 'client', 0, m);
  ok(`мин ровно ${m}`, mines.size === m);
  ok(`позиции 0..24 (m=${m})`, [...mines].every((p) => p >= 0 && p < 25));
}

// 3. Детерминизм: те же seed+nonce → тот же расклад; другой nonce → обычно другой.
const a = [...minePositions(ss, 'c', 0, 5)].sort().join(',');
const b = [...minePositions(ss, 'c', 0, 5)].sort().join(',');
ok('детерминизм раскладки', a === b);

// 4. serverSeedHash стабилен и зависит от seed.
ok('hash стабилен', hashServerSeed(ss) === hashServerSeed(ss));
ok('hash зависит от seed', hashServerSeed(ss) !== hashServerSeed(genServerSeed()));

// 5. Флоаты в [0,1).
const fs5 = floatStream(ss, 'c', 1, 50);
ok('флоатов ровно 50', fs5.length === 50);
ok('флоаты в [0,1)', fs5.every((x) => x >= 0 && x < 1));

// 6. Грубая равномерность раскладки (минимальный sanity-тест честности):
// по многим nonce первая мина должна попадать во все клетки, не застревать.
const counts = new Array(25).fill(0);
for (let n = 0; n < 5000; n += 1) {
  for (const p of minePositions(ss, 'c', n, 3)) counts[p] += 1;
}
const expected = (5000 * 3) / 25; // 600
const maxDev = Math.max(...counts.map((c) => Math.abs(c - expected) / expected));
ok(`равномерность ±25% (факт ${(maxDev * 100).toFixed(1)}%)`, maxDev < 0.25);

console.log(`selftest: ${passed} проверок пройдено ✓`);
