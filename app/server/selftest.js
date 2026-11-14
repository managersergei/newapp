// Быстрый self-тест ядра: математика Mines + детерминизм/честность pf.
// Запуск: node server/selftest.js  (нулевые зависимости).
import assert from 'node:assert';
import { minesMultiplier } from '../shared/games/mines.js';
import { minePositions, genServerSeed, hashServerSeed, floatStream } from '../shared/provablyFair.js';
import { crashPoint, crashMultiplierAt } from '../shared/games/crash.js';
import { chickenMultiplier, chickenDangers, lanesOf } from '../shared/games/chickenroad.js';
import { spin, theoreticalRTP } from '../shared/games/slots.js';
import { minesOdds, crashReachProb, chickenOdds, slotsOdds } from '../shared/games/odds.js';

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

// 7. Crash: точка краха ≥ 1, детерминизм, медиана ~2x, кривая растёт от 1.
let cmin = 1e9; const cv = [];
for (let n = 0; n < 10000; n += 1) { const c = crashPoint(ss, 'c', n); cmin = Math.min(cmin, c); cv.push(c); }
cv.sort((a, b) => a - b);
ok('crash ≥ 1.00', cmin >= 1);
ok('crash детерминизм', crashPoint(ss, 'c', 7) === crashPoint(ss, 'c', 7));
ok(`crash медиана ~2x (факт ${cv[5000].toFixed(2)})`, cv[5000] > 1.8 && cv[5000] < 2.2);
ok('crash кривая старт 1.00', crashMultiplierAt(0) >= 1 && crashMultiplierAt(0) < 1.01);
ok('crash кривая растёт', crashMultiplierAt(5000) > crashMultiplierAt(1000));

// 8. Chicken Road: множитель растёт, step0=1, hardcore круче easy, dangers честны.
ok('chicken step0 = 1', chickenMultiplier(0, 'easy') === 1);
ok('chicken растёт с шагом', chickenMultiplier(5, 'easy') > chickenMultiplier(2, 'easy'));
ok('chicken hardcore круче easy', chickenMultiplier(5, 'hardcore') > chickenMultiplier(5, 'easy'));
ok('chicken множитель ≥ 1', chickenMultiplier(1, 'hard') >= 1);
{
  const dg = chickenDangers(ss, 'c', 0, 'medium');
  ok('chicken dangers в диапазоне', [...dg].every((i) => i >= 0 && i < lanesOf('medium')));
  const a = [...chickenDangers(ss, 'c', 3, 'hard')].sort().join(',');
  const b = [...chickenDangers(ss, 'c', 3, 'hard')].sort().join(',');
  ok('chicken dangers детерминизм', a === b);
  // доля опасных ≈ (1 - q): для easy q=0.95 → ~5%, проверим грубо по многим nonce
  let total = 0; const N = 3000; const lanes = lanesOf('easy');
  for (let n = 0; n < N; n += 1) total += chickenDangers(ss, 'c', n, 'easy').size;
  const frac = total / (N * lanes);
  ok(`chicken доля опасных ~5% (факт ${(frac * 100).toFixed(1)}%)`, frac > 0.03 && frac < 0.08);
}

// 9. Slots: теоретический и эмпирический RTP в коридоре, детерминизм, mult ≥ 0.
ok(`slots теор. RTP ~0.97 (${theoreticalRTP().toFixed(3)})`, theoreticalRTP() > 0.93 && theoreticalRTP() < 0.99);
{
  let paid = 0; const N = 50000;
  for (let n = 0; n < N; n += 1) paid += spin(ss, 'c', n).multiplier;
  const rtp = paid / N; // ставка 1 на спин
  ok(`slots эмпир. RTP ~теор.±5% (${rtp.toFixed(3)})`, Math.abs(rtp - theoreticalRTP()) < 0.05);
  const s1 = spin(ss, 'c', 10); const s2 = spin(ss, 'c', 10);
  ok('slots детерминизм', JSON.stringify(s1) === JSON.stringify(s2));
  ok('slots mult ≥ 0', spin(ss, 'c', 1).multiplier >= 0);
}

// 10. Odds (честный инфо-слой): значения правдивы и в диапазонах.
{
  const mo = minesOdds(3, 0);
  ok('minesOdds: nextSafeProb = 22/25', Math.abs(mo.nextSafeProb - 22 / 25) < 1e-6);
  ok('minesOdds: вероятность в [0,1]', mo.nextSafeProb >= 0 && mo.nextSafeProb <= 1);
  ok('crashReachProb(2) ≈ 0.495', Math.abs(crashReachProb(2) - 0.495) < 0.001);
  ok('crashReachProb(1) = 1', crashReachProb(1) === 1);
  ok('crashReachProb падает с ростом x', crashReachProb(10) < crashReachProb(2));
  const co = chickenOdds('easy', 0);
  ok('chickenOdds easy q = 0.95', Math.abs(co.stepSurviveProb - 0.95) < 1e-6);
  const so = slotsOdds();
  ok('slotsOdds RTP ≈ теор. (округление 4 знака)', Math.abs(so.rtp - theoreticalRTP()) < 1e-3);
  ok('slotsOdds: 6 комбинаций', so.combos.length === 6);
}

console.log(`selftest: ${passed} проверок пройдено ✓`);
