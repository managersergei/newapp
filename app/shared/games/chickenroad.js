// Chicken Road — честная математика (семейство Mines/Crash).
// Игрок переходит «дорогу» шаг за шагом. У каждого шага шанс пройти = q.
// Множитель после k успешных шагов = edge / q^k  (обратная вероятность + эдж).
// Опасные шаги предопределены provably-fair (как мины), раскрываются в конце.
import { floatStream } from '../provablyFair.js';

export const HOUSE_EDGE = 0.99;

// Пресеты сложности: lanes = число шагов, q = шанс пройти один шаг.
// Сложнее → меньше шагов и ниже q (больше риск, быстрее растёт множитель).
export const DIFFICULTIES = {
  easy: { lanes: 24, q: 0.95 },
  medium: { lanes: 22, q: 0.86 },
  hard: { lanes: 20, q: 0.75 },
  hardcore: { lanes: 15, q: 0.6 },
};

export function difficulty(name) {
  return DIFFICULTIES[name] || DIFFICULTIES.easy;
}

export function lanesOf(name) {
  return difficulty(name).lanes;
}

// Множитель после `step` успешно пройденных шагов.
export function chickenMultiplier(step, name, edge = HOUSE_EDGE) {
  if (step <= 0) return 1;
  const { q } = difficulty(name);
  return Math.round((edge / Math.pow(q, step)) * 100) / 100;
}

// Полная таблица множителей (step = 1..lanes) — для маркеров вдоль пути.
export function chickenMultiplierTable(name, edge = HOUSE_EDGE) {
  const { lanes } = difficulty(name);
  const t = [];
  for (let s = 1; s <= lanes; s += 1) t.push(chickenMultiplier(s, name, edge));
  return t;
}

// pf-раскладка «опасных» шагов: для каждого шага флоат; опасен если >= q.
// Доля опасных ≈ (1 - q), survival одного шага = q — честно.
export function chickenDangers(serverSeed, clientSeed, nonce, name) {
  const { lanes, q } = difficulty(name);
  const floats = floatStream(serverSeed, clientSeed, nonce, lanes);
  const danger = new Set();
  for (let i = 0; i < lanes; i += 1) {
    if (floats[i] >= q) danger.add(i);
  }
  return danger;
}
