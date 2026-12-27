/** K线 v2 按态触发交易者共识目标价纯因果计算引擎（🎯一目 2H-L / ½二分压，平时隐身，纯 ESM，零 DOM，零裸色值）。 */
import { calcBarsNeckline, calcValidBarsMa, luThrOf, roundN } from './anchor_math.js?v=0.9.79';

function meanFlow(bars, i0, i1, useVol) {
  let sum = 0, cnt = 0;
  for (let k = i0; k <= i1; k += 1) {
    const b = bars[k];
    if (!b || b.ok === false) continue;
    const f = useVol ? b.v : b.a;
    if (f > 0) { sum += f; cnt += 1; }
  }
  return cnt > 0 ? (sum / cnt) : 0;
}

export function detectWashoutTarget(bars, sk, ctx) {
  const { t, hNeck, lNeck, ma60, code, dec } = ctx;
  if (t < 20 || !bars[t]?.ok) return null;
  const luThr = luThrOf(code), validTail = [];
  for (let k = t; k >= 0 && validTail.length < 21; k -= 1) if (bars[k]?.ok) validTail.push(k);
  validTail.reverse();
  if (validTail.length < 16) return null;

  let lu20 = 0, prevLu = false, streak5 = false;
  for (let m = 1; m < validTail.length; m += 1) {
    const cur = bars[validTail[m]], prv = bars[validTail[m - 1]];
    const isLu = prv.c > 0 && (cur.c / prv.c - 1) >= luThr;
    if (isLu) lu20 += 1;
    if (m >= validTail.length - 5 && isLu && prevLu) streak5 = true;
    prevLu = isLu;
  }
  if (lu20 > 2 || streak5) return null;

  const ct = bars[t].c, m60t = ma60[t];
  let floorRef = 0;
  if (m60t != null && m60t > 0) {
    if (!(ct > m60t)) return null;
    floorRef = 0.97 * m60t;
  } else {
    const bullTr = sk?.regime === 'TREND_MA' && (sk.direction === 'bull' || sk.pairState === 'BULL_RESONANCE' || sk.pairState === 'BULL_PULLBACK');
    const sp = sk?.slowLine?.price;
    if (!bullTr || !(sp > 0) || !(ct > sp)) return null;
    floorRef = 0.97 * sp;
  }

  let best = null;
  const pHMin = Math.max(4, t - 45), pHMax = t - 5;
  for (let pH = pHMin; pH <= pHMax; pH += 1) {
    if (!bars[pH]?.ok) continue;
    const h1 = hNeck[pH];
    if (!(h1 > 0) || ct < 0.99 * h1) continue;
    let locTop = true;
    for (let q = Math.max(0, pH - 3); q < pH; q += 1) {
      if (bars[q]?.ok && hNeck[q] > h1 + 1e-9) { locTop = false; break; }
    }
    if (!locTop) continue;

    let bIdx = -1, exceededPre = false;
    for (let k = pH + 1; k <= t; k += 1) {
      if (!bars[k]?.ok) continue;
      if (bars[k].c >= h1) { bIdx = k; break; }
      if (hNeck[k] > h1 * 1.004) { exceededPre = true; break; }
    }
    if (exceededPre || bIdx < Math.max(pH + 4, t - 12) || !bars[bIdx - 1]?.ok || !(bars[bIdx - 1].c < h1)) continue;

    let b0 = Infinity;
    for (let k = Math.max(0, pH - 30); k <= pH - 3; k += 1) {
      if (bars[k]?.ok && lNeck[k] > 0 && lNeck[k] < b0) b0 = lNeck[k];
    }
    if (!Number.isFinite(b0) || !(b0 > 0) || (h1 - b0) / b0 < 0.15) continue;

    let minAll = Infinity, l1 = Infinity, pL = -1;
    for (let k = pH + 1; k <= bIdx - 1; k += 1) {
      if (!bars[k]?.ok) continue;
      if (lNeck[k] < minAll) minAll = lNeck[k];
      if (k >= pH + 2 && lNeck[k] < l1) { l1 = lNeck[k]; pL = k; }
    }
    if (pL < pH + 2 || !Number.isFinite(l1) || l1 > minAll + 1e-9) continue;
    const pitDepth = (h1 - l1) / h1;
    if (pitDepth < 0.08 || pitDepth > 0.22 || !(l1 > b0 + 0.25 * (h1 - b0)) || l1 < floorRef) continue;

    let useVol = false;
    for (let k = Math.max(0, pH - 7); k <= pL; k += 1) if (bars[k]?.ok && bars[k].v > 0) { useVol = true; break; }
    const avgPeak = meanFlow(bars, Math.max(0, pH - 7), pH, useVol);
    const avgPit = meanFlow(bars, pH + 1, pL, useVol);
    if (!(avgPeak > 0) || !(avgPit > 0) || (avgPit / avgPeak) >= 0.80) continue;

    const t1Raw = 2 * h1 - l1, t1 = roundN(t1Raw, dec);
    if (!(t1Raw > 1.015 * ct)) continue;
    let maxPostH = -Infinity;
    for (let k = bIdx; k <= t; k += 1) if (bars[k]?.ok && bars[k].h > maxPostH) maxPostH = bars[k].h;
    if (maxPostH >= 0.992 * t1Raw || maxPostH >= 0.992 * t1) continue;

    if (!best || h1 > best.h1Raw || (Math.abs(h1 - best.h1Raw) <= 1e-9 && bIdx > best.breakIdx)) {
      best = {
        kind: 'target1', id: 'target:1R', shortLabel: '一目', pillLabel: '🎯一目',
        hudTag: '第一目标(1R分批锚)', drawerKey: '第一目标(1R分批锚)',
        price: t1, rawPrice: t1Raw, h1Raw: h1, h1: roundN(h1, dec), l1: roundN(l1, dec),
        pH, pL, breakIdx: bIdx, pitDepthPct: roundN(pitDepth * 100, 1), volRatio: roundN(avgPit / avgPeak, 2),
        note: `坑深 ${roundN(pitDepth * 100, 1).toFixed(1)}% · 缩量过前高`, tone: 'warn', side: 'res',
      };
    }
  }
  return best;
}

export function detectBearHalfTarget(bars, _sk, ctx) {
  const { t, hNeck, lNeck, ma20, ma60, dec } = ctx;
  if (t < 64 || !bars[t]?.ok) return null;
  const ct = bars[t].c, m20t = ma20[t], m60t = ma60[t], m60p5 = ma60[t - 5];
  if (m20t == null || m60t == null || m60p5 == null || !(m20t < m60t && m60t < m60p5 && ct < m60t)) return null;

  let best = null;
  const pH0Min = Math.max(0, t - 55), pH0Max = t - 8;
  for (let pH0 = pH0Min; pH0 <= pH0Max; pH0 += 1) {
    if (!bars[pH0]?.ok) continue;
    const h0 = hNeck[pH0];
    if (!(h0 > 0)) continue;
    let locHi = true;
    for (let q = Math.max(0, pH0 - 2); q <= Math.min(t, pH0 + 2); q += 1) {
      if (bars[q]?.ok && hNeck[q] > h0 + 1e-9) { locHi = false; break; }
    }
    if (!locHi) continue;

    let l0 = Infinity, pL0 = -1;
    for (let k = pH0 + 6; k <= t; k += 1) {
      if (!bars[k]?.ok) continue;
      if (lNeck[k] < l0) { l0 = lNeck[k]; pL0 = k; }
    }
    if (pL0 < pH0 + 6 || pL0 > t - 2 || !Number.isFinite(l0) || !(l0 > 0)) continue;

    let cleanWave = true;
    for (let k = pH0 + 1; k <= pL0; k += 1) {
      if (bars[k]?.ok && hNeck[k] > h0 + 1e-9) { cleanWave = false; break; }
    }
    if (!cleanWave) continue;
    for (let k = pL0 + 1; k <= t; k += 1) {
      if (bars[k]?.ok && (bars[k].c < l0 || bars[k].l < Math.min(l0, bars[pL0].l) - 1e-9)) { cleanWave = false; break; }
    }
    if (!cleanWave) continue;

    const drop = (h0 - l0) / h0;
    if (drop < 0.15 || drop > 0.45) continue;
    const rHalfRaw = 0.5 * (h0 + l0), rHalf = roundN(rHalfRaw, dec);
    if (!(m60t > 1.03 * rHalfRaw && m60t > 1.03 * rHalf)) continue;

    const rho = (ct - l0) / (h0 - l0);
    if (rho < 0.26 || rho > 0.56) continue;
    const thr57 = l0 + 0.57 * (h0 - l0);
    let consec57 = 0, stood57 = false;
    for (let k = pL0 + 1; k <= t; k += 1) {
      if (!bars[k]?.ok) continue;
      if (bars[k].c > thr57) { consec57 += 1; if (consec57 >= 2) { stood57 = true; break; } }
      else consec57 = 0;
    }
    if (stood57) continue;

    const legSpan = h0 - l0;
    if (!best || legSpan > best.legSpan + 1e-9 || (Math.abs(legSpan - best.legSpan) <= 1e-9 && pH0 > best.pH0)) {
      best = {
        kind: 'halfRebound', id: 'target:half', shortLabel: '二分压', pillLabel: '½二分压',
        hudTag: '½二分压', drawerKey: '空头二分压(1:1保本顶)',
        price: rHalf, rawPrice: rHalfRaw, legSpan, h0: roundN(h0, dec), l0: roundN(l0, dec),
        pH0, pL0, dropPct: roundN(drop * 100, 1), rho: roundN(rho, 3),
        note: `急跌 ${roundN(drop * 100, 1).toFixed(1)}% · 反抽 ${Math.round(rho * 100)}%分位`, tone: 'purple', side: 'res',
      };
    }
  }
  return best;
}

export function detectConsensusTargets(bars, sk, atr, opts) {
  const o = opts || {}, n = Array.isArray(bars) ? bars.length : 0;
  if (n < 21 || o.showStruct === false) return [];
  let t = n - 1; while (t >= 0 && bars[t]?.ok === false) t -= 1;
  if (t < 20) return [];
  const isEtf = !!o.isEtf, dec = isEtf ? 3 : 2, code = String(o.code || sk?.code || '').trim().toUpperCase();
  const { hNeck, lNeck } = o.neck || calcBarsNeckline(bars, atr);
  const ma20 = calcValidBarsMa(bars, 20), ma60 = calcValidBarsMa(bars, 60);
  const ctx = { t, hNeck, lNeck, ma20, ma60, code, dec };
  const t1 = detectWashoutTarget(bars, sk, ctx);
  if (t1) return [t1];
  const half = detectBearHalfTarget(bars, sk, ctx);
  return half ? [half] : [];
}

export function mergeTargetResonances(targets, rawGaps, pickedLines, usedIds, resonances, pills, tol, fmtP) {
  targets.forEach((tg) => {
    if (usedIds.has(tg.id)) { tg.isRes = true; tg.tone = 'warn'; return; }
    let match = null, bestD = tol + 1;
    if (tg.kind === 'target1') {
      rawGaps.forEach((g, gi) => {
        const gid = `gap:${gi}`;
        if (g.dir !== 'down' || usedIds.has(gid)) return;
        const d = tg.price < g.lo ? g.lo - tg.price : (tg.price > g.hi ? tg.price - g.hi : 0);
        if (d <= tol && d < bestD) { bestD = d; match = { id: gid, railLabel: '一目', structKind: 'gap', structLabel: '缺口压', sp: g.mid, isForward: true }; }
      });
    } else if (tg.kind === 'halfRebound') {
      pickedLines.forEach((ln) => {
        const lid = `line:${ln.startIdx}`;
        if (ln.kind === 'flip' || usedIds.has(lid)) return;
        const d = Math.abs(tg.price - ln.projPrice);
        if (d <= tol && d < bestD) { bestD = d; match = { id: lid, railLabel: ln.label, structKind: 'halfRebound', structLabel: '二分压', sp: ln.projPrice, isForward: false }; }
      });
      rawGaps.forEach((g, gi) => {
        const gid = `gap:${gi}`;
        if (g.dir !== 'down' || usedIds.has(gid)) return;
        const d = tg.price < g.lo ? g.lo - tg.price : (tg.price > g.hi ? tg.price - g.hi : 0);
        if (d <= tol && d < bestD) { bestD = d; match = { id: gid, railLabel: '缺口', structKind: 'halfRebound', structLabel: '二分压', sp: g.mid, isForward: false }; }
      });
    }
    if (match) {
      usedIds.add(match.id); usedIds.add(tg.id);
      const tag = `★${match.railLabel}×${match.structLabel}`, pillText = `${tag} ${fmtP(tg.price)}`;
      tg.isRes = true; tg.tone = 'warn'; tg.pillText = pillText;
      resonances.push({ railRole: tg.kind, railLabel: match.railLabel, structKind: match.structKind, structLabel: match.structLabel, price: tg.price, structPrice: match.sp, side: 'res', tone: 'warn', dist: Number(bestD.toFixed(4)), tag, pillText, isForward: match.isForward });
      pills.push({ price: tg.price, tone: 'warn', text: pillText, prio: 0, isRes: true });
    } else {
      tg.isRes = false; tg.pillText = `${tg.pillLabel} ${fmtP(tg.price)}`;
      pills.push({ price: tg.price, tone: tg.tone, text: tg.pillText, prio: 1, isRes: false });
    }
  });
}
