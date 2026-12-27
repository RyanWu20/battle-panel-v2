/** K线 v2 结构划线纯数学引擎（未补缺口 / N日破与未破前高 / NECK抗毛刺多触点因果切线与按态共识目标融合，纯 ESM，零 DOM，零裸色值）。 */
import { calcBarsNeckline, clamp, fin } from './anchor_math.js?v=0.9.79';
import { detectConsensusTargets, mergeTargetResonances } from './consensus_targets.js?v=0.9.79';

export function normBars(raw) {
  const arr = Array.isArray(raw) ? raw : [];
  if (!arr.length || typeof arr[0]?.ok === 'boolean') return arr;
  const n = arr.length, out = new Array(n);
  for (let i = 0; i < n; i += 1) {
    const b = arr[i] || {}, o = fin(b.open ?? b.o), h = fin(b.high ?? b.h), l = fin(b.low ?? b.l), c = fin(b.close ?? b.c);
    const v = fin(b.volume ?? b.v) ?? 0, a = fin(b.amount ?? b.a) ?? 0;
    const ok = o != null && h != null && l != null && c != null && l > 0 && h >= l && c > 0;
    out[i] = { i, o: ok ? o : 0, h: ok ? h : 0, l: ok ? l : 0, c: ok ? c : 0, v: v > 0 ? v : 0, a: a > 0 ? a : 0, ok };
  }
  return out;
}

export function calcCausalAtr(barsLike, period = 14) {
  const bars = normBars(barsLike), n = bars.length, p = Math.max(2, Math.floor(Number(period) || 14)), atr = new Array(n).fill(0);
  let sum = 0, cnt = 0, cur = 0, prevC = null;
  for (let i = 0; i < n; i += 1) {
    const b = bars[i]; if (!b.ok) { atr[i] = cur; continue; }
    const tr = prevC == null ? (b.h - b.l) : Math.max(b.h - b.l, Math.abs(b.h - prevC), Math.abs(b.l - prevC));
    prevC = b.c; cnt += 1;
    if (cnt <= p) { sum += tr; cur = sum / cnt; } else cur = (cur * (p - 1) + tr) / p;
    atr[i] = cur;
  }
  return atr;
}

export function detectUnfilledGaps(barsLike, atrIn, opts) {
  const bars = normBars(barsLike), atr = Array.isArray(atrIn) ? atrIn : calcCausalAtr(bars, 14);
  const o = opts || {}, n = bars.length, tick = o.tick > 0 ? o.tick : (o.isEtf ? 0.001 : 0.01);
  const maxSide = clamp(Math.floor(Number(o.maxGapsPerSide) || 2), 1, 4);
  const minPct = Number(o.minGapPct) > 0 ? Number(o.minGapPct) : 0.0022, minAtr = Number(o.minGapAtr) > 0 ? Number(o.minGapAtr) : 0.12;
  const upStack = [], dnStack = [];
  let prev = null;
  for (let i = 0; i < n; i += 1) {
    const b = bars[i]; if (!b.ok) continue;
    while (upStack.length && b.l <= upStack[upStack.length - 1].lo) upStack.pop();
    if (upStack.length) {
      const top = upStack[upStack.length - 1];
      if (b.l < top.hi) {
        top.hi = b.l;
        if (top.hi - top.lo < Math.max(0.5 * tick, 0.05 * (top.origHi - top.origLo))) upStack.pop();
      }
    }
    while (dnStack.length && b.h >= dnStack[dnStack.length - 1].hi) dnStack.pop();
    if (dnStack.length) {
      const top = dnStack[dnStack.length - 1];
      if (b.h > top.lo) {
        top.lo = b.h;
        if (top.hi - top.lo < Math.max(0.5 * tick, 0.05 * (top.origHi - top.origLo))) dnStack.pop();
      }
    }
    if (prev) {
      const minG = Math.max(2 * tick, minPct * prev.c, minAtr * Math.max(tick, atr[prev.i] || 0));
      if (b.l - prev.h >= minG) upStack.push({ dir: 'up', startIdx: i, lo: prev.h, hi: b.l, origLo: prev.h, origHi: b.l });
      else if (prev.l - b.h >= minG) dnStack.push({ dir: 'down', startIdx: i, lo: b.h, hi: prev.l, origLo: b.h, origHi: prev.l });
    }
    prev = b;
  }
  const lastC = prev ? prev.c : 0, fmtG = (g) => ({
    ...g, mid: (g.lo + g.hi) * 0.5, fillPct: clamp(1 - (g.hi - g.lo) / Math.max(1e-9, g.origHi - g.origLo), 0, 1),
    distPct: lastC > 0 ? (((g.lo + g.hi) * 0.5 - lastC) / lastC) * 100 : 0,
  });
  return [...dnStack.slice(-maxSide).reverse().map(fmtG), ...upStack.slice(-maxSide).reverse().map(fmtG)];
}

export function detectKeyLevels(barsLike, opts) {
  const bars = normBars(barsLike), o = opts || {}, n = bars.length; if (n < 12) return [];
  const minBreak = clamp(Math.floor(Number(o.minBreak) || 20), 8, 250), minUnbroken = Math.max(10, Math.floor(minBreak * 0.65));
  const recentBreak = clamp(Math.floor(Number(o.recentBreakBars) || 25), 5, 60), clusterPct = 0.012;
  const breakIdx = new Int32Array(n).fill(-1), standBars = new Int32Array(n), leftSpan = new Int32Array(n), st = [];
  let lastValid = -1, hasVol = false;
  for (let i = 0; i < n; i += 1) {
    const b = bars[i]; if (!b.ok) continue;
    lastValid = i; if (b.v > 0) hasVol = true;
    while (st.length && b.h > bars[st[st.length - 1]].h) { const p = st.pop(); breakIdx[p] = i; standBars[p] = i - p; }
    leftSpan[i] = st.length ? (i - st[st.length - 1] - 1) : i;
    st.push(i);
  }
  if (lastValid < 0) return [];
  const lastC = bars[lastValid].c, unbrokenCands = [], brokenCands = [];
  for (let i = 0; i <= lastValid; i += 1) {
    if (!bars[i].ok || leftSpan[i] < 3) continue;
    if (breakIdx[i] === -1) {
      const sb = lastValid - i;
      if (i < lastValid && sb >= minUnbroken && bars[i].h >= lastC) {
        const dist = (bars[i].h - lastC) / Math.max(1e-9, lastC);
        if (dist <= 0.45) unbrokenCands.push({ kind: 'unbroken', startIdx: i, endIdx: lastValid, price: bars[i].h, days: sb, label: `${sb}日未破`, score: sb / (1 + 9 * dist) });
      }
    } else if (standBars[i] >= minBreak && (lastValid - breakIdx[i]) <= recentBreak) {
      const age = lastValid - breakIdx[i];
      brokenCands.push({ kind: 'broken', startIdx: i, endIdx: breakIdx[i], breakIdx: breakIdx[i], price: bars[i].h, days: standBars[i], label: `${standBars[i]}日破`, score: standBars[i] * (1 - age / (recentBreak + 4)) });
    }
  }
  const picked = [], nearPrice = (p) => picked.some((x) => Math.abs(x.price - p) / Math.max(x.price, p) <= clusterPct);
  unbrokenCands.sort((a, b) => b.score - a.score);
  for (const c of unbrokenCands) { if (picked.length >= 2) break; if (!nearPrice(c.price)) picked.push(c); }
  brokenCands.sort((a, b) => b.score - a.score);
  for (const c of brokenCands) { if (!nearPrice(c.price)) { picked.push(c); break; } }
  if (picked.length < 3 && lastValid >= 25) {
    const flowOf = (b) => (hasVol ? b.v : b.a);
    let vSum = 0, vCnt = 0, bestClimax = -1, bestRatio = 2.4;
    const winStart = Math.max(20, lastValid - 24);
    for (let i = winStart - 20; i < winStart; i += 1) { const fv = bars[i].ok ? flowOf(bars[i]) : 0; if (fv > 0) { vSum += fv; vCnt += 1; } }
    for (let i = winStart; i <= lastValid - 2; i += 1) {
      const b = bars[i], fv = b.ok ? flowOf(b) : 0, avgV = vCnt >= 10 ? (vSum / vCnt) : 0;
      if (b.ok && avgV > 0 && fv / avgV > bestRatio) { bestRatio = fv / avgV; bestClimax = i; }
      if (fv > 0) { vSum += fv; vCnt += 1; }
      const drop = bars[i - 20], dv = drop?.ok ? flowOf(drop) : 0; if (dv > 0) { vSum -= dv; vCnt -= 1; }
    }
    if (bestClimax >= 0) {
      let lowIdx = -1, lowP = Infinity;
      for (let k = bestClimax + 1; k <= lastValid; k += 1) if (bars[k].ok && bars[k].l < lowP) { lowP = bars[k].l; lowIdx = k; }
      if (lowIdx > bestClimax && lowIdx < lastValid && lastC >= lowP && (lastC - lowP) / lastC <= 0.18 && !nearPrice(lowP)) {
        picked.push({ kind: 'climaxFloor', startIdx: lowIdx, endIdx: lastValid, price: lowP, days: lastValid - lowIdx, label: '天量守低' });
      }
    }
  }
  return picked;
}

export function extractCausalPivots(barsLike, span = 3, lookback = 240, maxPivots = 36, neckIn = null) {
  const bars = normBars(barsLike), n = bars.length, w = clamp(Math.floor(Number(span) || 3), 2, 8), start = Math.max(w, n - lookback), highs = [], lows = [];
  const neck = neckIn || calcBarsNeckline(bars, calcCausalAtr(bars, 14)), hArr = neck.hNeck, lArr = neck.lNeck;
  let lastValid = n - 1; while (lastValid >= 0 && !bars[lastValid].ok) lastValid -= 1;
  const pMax = lastValid - w - 2;
  for (let p = start; p <= pMax; p += 1) {
    const bp = bars[p]; if (!bp.ok) continue;
    const hp = hArr[p], lp = lArr[p];
    let isHi = true, isLo = true;
    for (let k = p - w; k < p; k += 1) { if (!bars[k].ok) continue; if (hArr[k] > hp) isHi = false; if (lArr[k] < lp) isLo = false; }
    for (let k = p + 1; k <= p + w; k += 1) { if (!bars[k].ok) continue; if (hArr[k] >= hp) isHi = false; if (lArr[k] <= lp) isLo = false; }
    if (isHi) highs.push({ i: p, p: hp, confirmIdx: p + w + 2 });
    if (isLo) lows.push({ i: p, p: lp, confirmIdx: p + w + 2 });
  }
  return { highs: highs.slice(-maxPivots), lows: lows.slice(-maxPivots) };
}

export function detectCausalTrendlines(barsLike, atrIn, opts) {
  const bars = normBars(barsLike), atr = Array.isArray(atrIn) ? atrIn : calcCausalAtr(bars, 14);
  const o = opts || {}, n = bars.length; if (n < 16) return [];
  let lastValid = n - 1; while (lastValid >= 0 && !bars[lastValid].ok) lastValid -= 1;
  if (lastValid < 15) return [];
  const tick = o.tick > 0 ? o.tick : (o.isEtf ? 0.001 : 0.01), lastC = bars[lastValid].c;
  const minTouches = clamp(Math.floor(Number(o.minTouches) || 3), 2, 5), pivotSpan = clamp(Math.floor(Number(o.pivotSpan) || 3), 2, 6);
  const neck = o.neck || calcBarsNeckline(bars, atr);
  const { highs, lows } = extractCausalPivots(bars, pivotSpan, 240, 36, neck);
  const tolAt = (t, y) => Math.max(tick, 0.0055 * y, 0.25 * Math.max(tick, atr[t] || 0));

  function evalSide(pivs, side) {
    const isRes = side === 'res', cands = [];
    for (let a = 0; a < pivs.length; a += 1) {
      for (let b = a + 1; b < pivs.length; b += 1) {
        const p0 = pivs[a], p1 = pivs[b], dx = p1.i - p0.i; if (dx < 6) continue;
        const slope = (p1.p - p0.p) / dx, midP = (p0.p + p1.p) * 0.5;
        if ((isRes ? slope > 0 : slope < 0) || Math.abs(slope) / Math.max(1e-9, midP) > 0.042) continue;
        const yAt = (idx) => p0.p + slope * (idx - p0.i), projNow = yAt(lastValid);
        if (!(projNow > 0) || Math.abs(projNow - lastC) / lastC > 0.36) continue;
        const touches = []; let errSum = 0;
        for (let k = a; k < pivs.length; k += 1) {
          const pk = pivs[k], yk = yAt(pk.i); if (!(yk > 0)) continue;
          const d = Math.abs(pk.p - yk);
          if (d <= tolAt(pk.i, yk) && (!touches.length || pk.i - touches[touches.length - 1].i >= 5)) {
            touches.push({ i: pk.i, price: pk.p, linePrice: yk, ord: touches.length + 1 });
            errSum += d / yk;
          }
        }
        if (touches.length < minTouches) continue;
        const iFirst = touches[0].i, iLastT = touches[touches.length - 1].i, nkArr = isRes ? neck.hNeck : neck.lNeck;
        let breached = false, cMid = 0, fbMid = 0;
        for (let t = iFirst; t <= iLastT; t += 1) {
          const bt = bars[t]; if (!bt.ok) continue;
          const yt = yAt(t), buf = Math.max(tick, 0.0025 * yt), fbCap = Math.max(0.55 * (atr[t] || 0), 0.022 * yt), nkCap = 1.8 * tolAt(t, yt);
          if (isRes ? (bt.c > yt + fbCap || nkArr[t] > yt + nkCap) : (bt.c < yt - fbCap || nkArr[t] < yt - nkCap)) { breached = true; break; }
          if (isRes ? (bt.c > yt + buf) : (bt.c < yt - buf)) { cMid += 1; fbMid += 1; if (cMid >= 2 || fbMid > 2) { breached = true; break; } } else cMid = 0;
        }
        if (breached) continue;
        let breakIdx = -1, cAft = 0, fOut = -1;
        for (let t = iLastT + 1; t <= lastValid; t += 1) {
          const bt = bars[t]; if (!bt.ok) continue;
          const yt = yAt(t), buf = Math.max(tick, 0.0025 * yt), fbCap = Math.max(0.55 * (atr[t] || 0), 0.022 * yt);
          if (isRes ? (bt.c > yt + fbCap) : (bt.c < yt - fbCap)) { breakIdx = cAft > 0 ? fOut : t; break; }
          if (isRes ? (bt.c > yt + buf) : (bt.c < yt - buf)) {
            if (cAft === 0) fOut = t;
            cAft += 1; if (cAft >= 2) { breakIdx = fOut; break; }
          } else cAft = 0;
        }
        if (breakIdx === -1 && cAft === 1 && fOut === lastValid) {
          const sBuf = Math.max(tick * 2, 0.008 * projNow, 0.45 * (atr[lastValid] || 0));
          if (isRes ? (lastC > projNow + sBuf) : (lastC < projNow - sBuf)) breakIdx = lastValid;
        }
        let kind = '';
        if (breakIdx === -1) {
          if (isRes && projNow >= lastC * 0.996) kind = (iLastT - iFirst) > 60 ? 'longRes' : 'nearRes';
          else if (!isRes && projNow <= lastC * 1.004) kind = 'nearSup';
        } else if (isRes && (lastValid - breakIdx) <= 15 && lastC >= projNow - Math.max(tick, 0.002 * projNow)) {
          let fCnt = 0, flipOk = true;
          for (let t = breakIdx + 1; t <= lastValid; t += 1) {
            const bt = bars[t]; if (!bt.ok) continue;
            const yt = yAt(t), buf = Math.max(tick, 0.0025 * yt);
            if (bt.c < yt - buf) { fCnt += 1; if (fCnt >= 2) { flipOk = false; break; } } else fCnt = 0;
          }
          if (flipOk) kind = 'flip';
        }
        if (!kind) continue;
        const span = iLastT - iFirst, distPct = Math.abs(projNow - lastC) / lastC;
        const score = 3.2 * touches.length + 1.15 * Math.log(1 + span) + 2.0 * (iLastT / Math.max(1, lastValid)) - 48 * (errSum / touches.length) - 7.5 * distPct;
        cands.push({
          side, kind, label: kind === 'flip' ? '原压转撑' : (kind === 'longRes' ? '长压' : (kind === 'nearRes' ? '近压' : '近撑')),
          startIdx: iFirst, lastTouchIdx: iLastT, breakIdx, endIdx: lastValid, slope,
          startPrice: yAt(iFirst), breakPrice: breakIdx >= 0 ? yAt(breakIdx) : null, projPrice: projNow,
          touches, score,
        });
      }
    }
    return cands.sort((x, y) => y.score - x.score);
  }

  const resC = evalSide(highs, 'res'), supC = evalSide(lows, 'sup'), out = [];
  const nearR = resC.find((c) => c.kind === 'nearRes'), longR = resC.find((c) => c.kind === 'longRes');
  if (nearR) out.push(nearR);
  if (longR && (!nearR || Math.abs(longR.projPrice - nearR.projPrice) / lastC > 0.012)) out.push(longR);
  const flipR = resC.find((c) => c.kind === 'flip'); if (flipR) out.push(flipR);
  const nearS = supC.find((c) => c.kind === 'nearSup'); if (nearS) out.push(nearS);
  return out;
}

export function calcStructLines(barsLike, opts) {
  const o = opts || {}, bars = normBars(barsLike);
  if (!bars.length) return { gaps: [], levels: [], lines: [], summary: null };
  const atr = calcCausalAtr(bars, 14);
  const gaps = o.showGaps === false ? [] : detectUnfilledGaps(bars, atr, o);
  const levels = o.showLevels === false ? [] : detectKeyLevels(bars, o);
  const lines = o.showLines === false ? [] : detectCausalTrendlines(bars, atr, o);
  let lastC = null; for (let i = bars.length - 1; i >= 0; i -= 1) if (bars[i].ok) { lastC = bars[i].c; break; }
  return { gaps, levels, lines, summary: summarizeStructHud({ gaps, levels, lines }, lastC) };
}

export function summarizeStructHud(st, lastClose) {
  if (!st) return null;
  const lines = st.lines || [], levels = st.levels || [], gaps = st.gaps || [];
  const nearRes = lines.find((l) => l.kind === 'nearRes') || lines.find((l) => l.kind === 'longRes'), unb = levels.find((l) => l.kind === 'unbroken');
  const flip = lines.find((l) => l.kind === 'flip'), nearSup = lines.find((l) => l.kind === 'nearSup'), floor = levels.find((l) => l.kind === 'climaxFloor');
  let resP = nearRes?.projPrice ?? null, resLb = nearRes?.label || '';
  if (unb && (resP == null || (lastClose > 0 && Math.abs(unb.price - lastClose) < Math.abs(resP - lastClose)))) { resP = unb.price; resLb = unb.label; }
  return { resPrice: resP, resLabel: resLb, supPrice: flip?.projPrice ?? nearSup?.projPrice ?? floor?.price ?? null, supLabel: flip ? '转撑' : (nearSup ? '近撑' : (floor ? '守低' : '')), gapCount: gaps.length, lineCount: lines.length + levels.length };
}

export function fuseSkeletonStruct(barsLike, sk, opts) {
  const empty = { gaps: [], levels: [], lines: [], targets: [], resonances: [], pills: [], summary: null };
  if (!sk?.available || sk.regime === 'INSUFFICIENT') return empty;
  const o = opts || {}, bars = normBars(barsLike);
  let lastValid = bars.length - 1; while (lastValid >= 0 && !bars[lastValid].ok) lastValid -= 1;
  if (lastValid < 12) return empty;
  const isEtf = !!o.isEtf, dec = isEtf ? 3 : 2, tick = isEtf ? 0.001 : 0.01, fmtP = (v) => (Number.isFinite(v) ? Number(v).toFixed(dec) : '');
  const atr = calcCausalAtr(bars, 14), neck = calcBarsNeckline(bars, atr), lastC = bars[lastValid].c, lastAtr = Math.max(tick * 2, atr[lastValid] || 0);
  const tol = Math.max(tick * 2, Math.min(0.48 * lastAtr, 0.012 * lastC)), isEnv = sk.regime === 'BOX_RANGE' || sk.regime === 'SLOPE_CHANNEL' || sk.regime === 'BOLL_BAND';
  const allowStruct = o.showStruct !== false, allowLines = allowStruct && o.showLines !== false, allowLevels = allowStruct && o.showLevels !== false;
  const rawGaps = o.showGaps === false ? [] : detectUnfilledGaps(bars, atr, { isEtf, maxGapsPerSide: 2 }).filter((g) => Math.abs(g.mid - lastC) / lastC <= 0.32);
  const rawLevels = allowLevels ? detectKeyLevels(bars, { isEtf, minBreak: 20 }) : [];
  let pickedLines = [];
  if (allowLines && !isEnv) {
    const tLines = detectCausalTrendlines(bars, atr, { isEtf, minTouches: 3, pivotSpan: 3, neck });
    const bestLn = tLines.find((l) => l.kind === 'flip') || tLines.filter((l) => l.kind === 'longRes' || l.kind === 'nearRes').sort((a, b) => b.score - a.score)[0] || null;
    if (bestLn) pickedLines = [bestLn];
  }
  const targets = allowStruct ? detectConsensusTargets(bars, sk, atr, { isEtf, code: o.code || sk.code, neck, showStruct: allowStruct }) : [];
  const isRailFalling = (lo) => { const vs = lo?.values, cur = vs?.[lastValid], prv = vs?.[Math.max(0, lastValid - 3)]; return cur != null && prv != null ? (cur <= prv + tick) : (sk.direction === 'bear'); };
  const rails = [];
  if (sk.regime === 'TREND_MA') {
    if (sk.slowLine?.price != null) rails.push({ role: 'slow', label: sk.slowLine.label, price: sk.slowLine.price, tone: 'warn', prio: 1, falling: isRailFalling(sk.slowLine) });
    if (o.showFast !== false && sk.fastLine?.price != null) rails.push({ role: 'fast', label: sk.fastLine.label, price: sk.fastLine.price, tone: 'accent', prio: 2, falling: isRailFalling(sk.fastLine) });
  } else if (isEnv && o.showRails !== false && sk.levels) {
    const rTone = sk.family === 'CHANNEL' ? (sk.direction === 'bear' ? 'down' : 'up') : 'cyan';
    if (sk.levels.upperPrice != null) rails.push({ role: 'upper', label: sk.levels.upperLabel || '上轨', price: sk.levels.upperPrice, tone: rTone, prio: 1, falling: sk.direction === 'bear' });
    if (sk.levels.lowerPrice != null) rails.push({ role: 'lower', label: sk.levels.lowerLabel || '下轨', price: sk.levels.lowerPrice, tone: rTone, prio: 1, falling: false });
  }
  const cands = [];
  targets.forEach((tg) => { if (tg.kind === 'halfRebound') cands.push({ id: tg.id, kind: 'halfRebound', shortLabel: '二分压', side: 'res', price: tg.price, distTo: (p) => Math.abs(p - tg.price), needFallingRail: true, ref: tg }); });
  rawGaps.forEach((g, gi) => cands.push({ id: `gap:${gi}`, kind: 'gap', shortLabel: g.dir === 'up' ? '缺口撑' : '缺口压', side: g.dir === 'up' ? 'sup' : 'res', price: g.mid, distTo: (p) => (p < g.lo ? g.lo - p : (p > g.hi ? p - g.hi : 0)), ref: g }));
  pickedLines.forEach((ln) => cands.push({ id: `line:${ln.startIdx}`, kind: ln.kind === 'flip' ? 'flip' : 'resLine', shortLabel: ln.kind === 'flip' ? '转撑' : ln.label, side: ln.kind === 'flip' ? 'sup' : 'res', price: ln.projPrice, distTo: (p) => Math.abs(p - ln.projPrice), ref: ln }));
  rawLevels.forEach((lv) => {
    if (lv.kind === 'climaxFloor') cands.push({ id: `floor:${lv.startIdx}`, kind: 'climaxFloor', shortLabel: '天量底', side: 'sup', price: lv.price, distTo: (p) => Math.abs(p - lv.price), ref: lv });
    else if (lv.kind === 'broken' && lastC >= lv.price - tol) cands.push({ id: `brk:${lv.startIdx}`, kind: 'broken', shortLabel: '颈线撑', side: 'sup', price: lv.price, distTo: (p) => Math.abs(p - lv.price), ref: lv });
  });

  const usedIds = new Set(), resonances = [];
  if (allowStruct) {
    for (const rl of rails) {
      let best = null, bestD = tol + 1;
      for (const c of cands) {
        if (usedIds.has(c.id) || (c.needFallingRail && !rl.falling)) continue;
        if ((rl.role === 'upper' && c.side === 'sup' && c.price < rl.price - tol) || (rl.role === 'lower' && c.side === 'res' && c.price > rl.price + tol)) continue;
        const d = c.distTo(rl.price);
        if (d <= tol && d < bestD) { best = c; bestD = d; }
      }
      if (best) {
        usedIds.add(best.id);
        resonances.push({
          railRole: rl.role, railLabel: rl.label, structKind: best.kind, structLabel: best.shortLabel,
          price: rl.price, structPrice: best.price, side: best.side, tone: rl.tone,
          dist: Number(bestD.toFixed(4)), tag: `★${rl.label}×${best.shortLabel}`,
          pillText: `★${rl.label}×${best.shortLabel} ${fmtP(rl.price)}`,
        });
      }
    }
  }

  const pills = [];
  mergeTargetResonances(targets, rawGaps, pickedLines, usedIds, resonances, pills, tol, fmtP);

  const levels = rawLevels.filter((lv) => {
    if (lv.kind === 'climaxFloor') return !usedIds.has(`floor:${lv.startIdx}`);
    if (lv.kind === 'broken') return !isEnv;
    return false;
  });

  pickedLines.forEach((ln) => {
    if (usedIds.has(`line:${ln.startIdx}`)) return;
    const isF = ln.kind === 'flip';
    pills.push({ price: ln.projPrice, tone: isF ? 'up' : (ln.kind === 'longRes' ? 'purple' : 'warn'), text: `${isF ? '原压转撑' : ln.label} ${fmtP(ln.projPrice)}`, prio: isF ? 1 : 2 });
  });
  levels.forEach((lv) => {
    if (lv.kind === 'climaxFloor') pills.push({ price: lv.price, tone: 'cyan', text: `天量守低 ${fmtP(lv.price)}`, prio: 2 });
  });
  let upG = 0, dnG = 0;
  rawGaps.forEach((g, gi) => {
    if (usedIds.has(`gap:${gi}`) || Math.abs(g.mid - lastC) / lastC > 0.16) return;
    if (g.dir === 'up' && upG < 1) { upG += 1; pills.push({ price: g.mid, tone: 'up', text: `↑缺口 ${fmtP(g.lo)}-${fmtP(g.hi)}`, prio: 4 }); }
    else if (g.dir === 'down' && dnG < 1) { dnG += 1; pills.push({ price: g.mid, tone: 'down', text: `↓缺口 ${fmtP(g.lo)}-${fmtP(g.hi)}`, prio: 4 }); }
  });

  const summary = summarizeStructHud({ gaps: rawGaps, levels, lines: pickedLines }, lastC);
  if (summary && targets.length) { summary.targetPrice = targets[0].price; summary.targetLabel = targets[0].pillLabel; }
  return { gaps: rawGaps, levels, lines: pickedLines, targets, resonances, pills, summary };
}
