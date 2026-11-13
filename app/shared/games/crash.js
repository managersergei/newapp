import { createHmac } from 'node:crypto';

/**
 * Calculates the provably‑fair crash point.
 *
 * @param {string} serverSeed
 * @param {string} clientSeed
 * @param {number|string} nonce
 * @returns {number} Crash multiplier, rounded to two decimal places (≥ 1.00)
 */
export function crashPoint(serverSeed, clientSeed, nonce) {
  const h = createHmac('sha256', serverSeed)
    .update(`${clientSeed}:${nonce}`)
    .digest('hex');

  const x = parseInt(h.slice(0, 13), 16);
  const e = 2 ** 52;

  if (x % 101 === 0) {
    return 1.0;
  }

  const raw = Math.floor((100 * e - x) / (e - x)) / 100;
  const result = Math.max(1, raw);
  return Math.round(result * 100) / 100;
}

/**
 * Returns the current multiplier of the exponential growth curve.
 *
 * @param {number} ms – milliseconds elapsed since start
 * @param {number} [growthMs=100] – kept for compatibility, not used
 * @returns {number} Multiplier, rounded down to two decimal places (≥ 1.00)
 */
export function crashMultiplierAt(ms, growthMs = 100) {
  const value = Math.exp(0.00006 * ms);
  const result = Math.max(1, Math.floor(value * 100) / 100);
  return result;
}
