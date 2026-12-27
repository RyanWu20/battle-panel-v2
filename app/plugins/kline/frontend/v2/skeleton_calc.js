/** K线 v2 自适应快慢双轨骨架 v2 纯数学因果引擎（纯 ESM，零 DOM，零裸色值，与后端 skeleton.py 严格同源同口径）。 */

export const MIN_VALID_BARS = 35, CONFIRM_BARS = 3, TOUCH_COOLDOWN = 4;
export const NOISY_FLOOR = 52.0, MIN_PERIOD_RATIO = 2.2;
export const BOX_WIN = 36, CHAN_WIN = 40;
const BOX_SPANS = [24, 34, 44, 54, 66, 80, 96, 115], CHAN_SPANS = [28, 36, 44, 50, 58, 68, 80, 96];
const CIRCLED_NUMS = ['①', '②', '③', '④', '⑤'];

export const FAST_CANDIDATES = Object.freeze([
  ['ma5', 'MA5', 'MA', 5], ['ma10', 'MA10', 'MA', 10], ['bbi', 'BBI', 'BBI', 11.25], ['ma20', 'MA20', 'MA', 20],
]);
export const SLOW_CANDIDATES = Object.freeze([
  ['ma30', 'MA30', 'MA', 30], ['ma60', 'MA60', 'MA', 60], ['ma120', 'MA120', 'MA', 120], ['ma250', 'MA250', 'MA', 250],
]);
export const MA_CANDIDATES = Object.freeze([...FAST_CANDIDATES, ...SLOW_CANDIDATES]);

const SLOW_COLINEAR_PAIRS = [];
const FAST_COLINEAR_PAIRS = [['bbi', 'ma10', 2.0]];

export const REGIME_CN = Object.freeze({ TREND_MA: '趋势双轨', BOLL_BAND: '布林包络', SLOPE_CHANNEL: '斜率通道', BOX_RANGE: '水平箱体', NOISY: '股性散乱', INSUFFICIENT: '样本不足' });
export const PAIR_STATE_CN = Object.freeze({ BULL_RESONANCE: '多头共振', BULL_PULLBACK: '多头回档', BEAR_REBOUND: '空头反抽', BEAR_SUPPRESS: '空头压制', RANGE_OSC: '箱体/通道往返', NOISY_WAIT: '散乱观望', INSUFFICIENT: '样本不足' });
export const FAMILY_CN = Object.freeze({ MA: '经典均线', BBI: '多空均线', BOLL: '布林波动', CHANNEL: '平行通道', BOX: '箱体震荡', NONE: '无显著骨架' });

const clamp = (v, lo, hi) => Math.max(lo, Math.min(hi, v));
const fin = (v) => (v != null && v !== '' && Number.isFinite(Number(v)) ? Number(v) : null);
const roundN = (v, d) => { const x = Number(v), p = 10 ** d, r = (Math.floor(Math.abs(x) * p + 0.5 + 1e-12) / p) * (x < 0 ? -1 : 1); return r === 0 ? 0 : r; };
const fmtPx = (v, d) => roundN(v, d).toFixed(d);
const numSort = (a, b) => a - b;

export function limitPctOf(code) {
  const d = String(code || '').replace(/\D/g, '');
  return /^(30|68)/.test(d) ? 0.20 : (/^(4|8|92)/.test(d) ? 0.30 : 0.10);
}
export function isEtfLike(code) {
  const m = /^(\d{6})\.(SH|SZ)$/i.exec(String(code || '').trim());
  return !!m && (m[2].toUpperCase() === 'SH' ? /^5/.test(m[1]) : /^(15|16|18)/.test(m[1]));
}
export function quantileSorted(sv, q) {
  const m = sv.length;
  if (m <= 1) return m === 1 ? sv[0] : 0;
  const pos = clamp(q * (m - 1), 0, m - 1), lo = Math.floor(pos), hi = Math.min(m - 1, lo + 1), f = pos - lo;
  return sv[lo] * (1 - f) + sv[hi] * f;
}
function calcMaArr(cs, period) {
  const n = cs.length, p = Math.max(1, Math.floor(period)), out = new Array(n).fill(null);
  let s = 0;
  for (let i = 0; i < n; i += 1) { s += cs[i]; if (i >= p) s -= cs[i - p]; if (i >= p - 1) out[i] = s / p; }
  return out;
}
function calcBbiArr(cs) {
  const m3 = calcMaArr(cs, 3), m6 = calcMaArr(cs, 6), m12 = calcMaArr(cs, 12), m24 = calcMaArr(cs, 24);
  return cs.map((_, i) => (m24[i] != null ? (m3[i] + m6[i] + m12[i] + m24[i]) * 0.25 : null));
}
function dedupColinear(rows, pairs) {
  if (rows.length < 2) return;
  for (const [fk, mk, margin] of pairs) {
    const iFk = rows.findIndex((r) => r.key === fk), iMk = rows.findIndex((r) => r.key === mk);
    if (iFk >= 0 && iFk < iMk && (rows[iFk].rawScore - rows[iMk].rawScore) < margin) {
      rows.splice(iMk, 0, rows.splice(iFk, 1)[0]);
    }
  }
}
export function classifyPairState(closePx, fastPx, slowPx, slowPrev3, atrV = 0) {
  const slowUp = slowPrev3 == null || slowPx >= slowPrev3 * 0.9985;
  if (closePx >= fastPx && fastPx >= slowPx) return 'BULL_RESONANCE';
  if (slowPx <= closePx && closePx < fastPx) return 'BULL_PULLBACK';
  if (fastPx <= closePx && closePx <= slowPx && fastPx < slowPx) return 'BEAR_REBOUND';
  if (closePx < fastPx && fastPx <= slowPx) return 'BEAR_SUPPRESS';
  if (fastPx < slowPx && slowPx <= closePx) return slowUp ? 'BULL_RESONANCE' : 'BEAR_REBOUND';
  return (slowUp && atrV > 0 && closePx >= slowPx - 0.35 * atrV) ? 'BULL_PULLBACK' : 'BEAR_SUPPRESS';
}
function selectBalancedRailWins(eWins, cap = 5) {
  if (eWins.length <= cap) return eWins.slice();
  let tail = eWins.slice(-cap);
  const hasSup = tail.some((e) => e[2] === 'sup'), hasRes = tail.some((e) => e[2] === 'res');
  if (!hasSup || !hasRes) {
    const want = !hasSup ? 'sup' : 'res', head = eWins.slice(0, -cap);
    for (let k = head.length - 1; k >= 0; k -= 1) {
      if (head[k][2] === want) { tail = [head[k], ...tail.slice(1)].sort((a, b) => a[0] - b[0]); break; }
    }
  }
  return tail;
}

export function normSkeletonBars(rawBars) {
  const arr = Array.isArray(rawBars) ? rawBars : [], out = [];
  for (let idx = 0; idx < arr.length; idx += 1) {
    const b = arr[idx]; if (!b || typeof b !== 'object') continue;
    const o = fin(b.open ?? b.o), h = fin(b.high ?? b.h), l = fin(b.low ?? b.l), c = fin(b.close ?? b.c);
    if (o == null || h == null || l == null || c == null || l <= 0 || h < l || c <= 0) continue;
    const v = Math.max(0, fin(b.volume ?? b.v) ?? 0), a = Math.max(0, fin(b.amount ?? b.a) ?? 0);
    out.push({ rawIdx: idx, i: out.length, t: String(b.t8 || b.date || b.t || idx), o, h, l, c, v, a });
  }
  return out;
}

function distinctPivots(vals, top, gap = 5) {
  const m = vals.length, cands = [];
  for (let j = 1; j < m - 1; j += 1) {
    const loJ = Math.max(0, j - 2), hiJ = Math.min(m - 1, j + 2), v = vals[j];
    let allOk = true, anyStrict = false;
    for (let q = loJ; q <= hiJ; q += 1) {
      if (top ? (v < vals[q]) : (v > vals[q])) { allOk = false; break; }
      if (top ? (v > vals[q]) : (v < vals[q])) anyStrict = true;
    }
    if (allOk && anyStrict) cands.push([j, v]);
  }
  cands.sort((a, b) => (a[1] !== b[1] ? (top ? b[1] - a[1] : a[1] - b[1]) : (a[0] - b[0])));
  const picked = [];
  for (const [j, v] of cands) if (picked.every(([pj]) => Math.abs(j - pj) >= gap)) picked.push([j, v]);
  return picked;
}

function fitBestEnvelope(isChan, cs, hs, ls, atr, locked, pathPref, aboveMa20, fvMa20, lb, er30, kConfirm = CONFIRM_BARS) {
  const t = cs.length - 1, minSp = isChan ? 28 : 24;
  if (t < minSp) return null;
  const maxSp = Math.min(Math.max(lb + (isChan ? 36 : 55), isChan ? 96 : 115), t);
  const spanSet = new Set((isChan ? CHAN_SPANS : BOX_SPANS).filter((s) => s <= maxSp));
  if (maxSp >= minSp) spanSet.add(maxSp);
  let best = null;
  for (const span of [...spanSet].sort(numSort)) {
    const s0 = t - span; if (span < minSp) continue;
    let bHi, bMid, bLo, widthPct, unit, tops, bots, uat, mat, dat, slp = 0, slopePct = 0, r2 = 0, uo = 0, dnOff = 0, ym = 0, xm = 0, m20Coh = 0;
    if (!isChan) {
      const psL = pathPref[t + 1] - pathPref[s0 + 1], erL = psL > 0 ? Math.abs(cs[t] - cs[s0]) / Math.max(1e-6, psL) : 0;
      if (er30 > 0.30 || erL > 0.30) continue;
      unit = quantileSorted(atr.slice(s0, t).sort(numSort), 0.5);
      tops = distinctPivots(hs.slice(s0, t), true, 5); bots = distinctPivots(ls.slice(s0, t), false, 5);
      if (tops.length < 2 || bots.length < 2 || (tops[0][1] - tops[1][1]) > 0.78 * unit || (bots[1][1] - bots[0][1]) > 0.78 * unit) continue;
      bHi = (tops.length >= 3 && (tops[1][1] - tops[2][1]) <= 0.48 * unit) ? ((tops[0][1] + tops[1][1] + tops[2][1]) / 3) : (0.5 * (tops[0][1] + tops[1][1]));
      bLo = (bots.length >= 3 && (bots[2][1] - bots[1][1]) <= 0.48 * unit) ? ((bots[0][1] + bots[1][1] + bots[2][1]) / 3) : (0.5 * (bots[0][1] + bots[1][1]));
      bMid = 0.5 * (bHi + bLo); if (bHi <= bLo || bMid <= 0) continue;
      widthPct = (bHi - bLo) / bMid; const aatr = (bHi - bLo) / atr[t];
      if (!(widthPct >= 0.045 && widthPct <= 0.28 && aatr >= 2.1 && aatr <= 9.0)) continue;
      uat = () => bHi; mat = () => bMid; dat = () => bLo;
    } else {
      const m20S0 = Math.max(s0, Math.max(0, fvMa20));
      m20Coh = Math.abs((aboveMa20[t + 1] - aboveMa20[m20S0]) / Math.max(1, t - m20S0 + 1) - 0.5) * 2;
      if (m20Coh > 0.68) continue;
      xm = (span - 1) * 0.5; let sumY = 0; for (let j = 0; j < span; j += 1) sumY += cs[s0 + j];
      ym = sumY / span; if (ym <= 0) continue; let sxx = 0, sxy = 0, syy = 0;
      for (let j = 0; j < span; j += 1) { const dx = j - xm, dy = cs[s0 + j] - ym; sxx += dx * dx; sxy += dx * dy; syy += dy * dy; }
      if (sxx <= 1e-9) continue;
      slp = sxy / sxx; r2 = syy > 1e-10 ? clamp((sxy * sxy) / (sxx * syy), 0, 1) : 0;
      if (Math.abs(slp) / ym < 0.0014 || Math.abs(slp * span) / ym < 0.065 || r2 < 0.45) continue;
      const resH = new Array(span), resL = new Array(span);
      for (let j = 0; j < span; j += 1) { const fit = ym + slp * (j - xm); resH[j] = hs[s0 + j] - fit; resL[j] = ls[s0 + j] - fit; }
      unit = quantileSorted(atr.slice(s0, t).sort(numSort), 0.5);
      tops = distinctPivots(resH, true, 5); bots = distinctPivots(resL, false, 5);
      if (tops.length < 2 || bots.length < 2 || (tops[0][1] - tops[1][1]) > 0.72 * unit || (bots[1][1] - bots[0][1]) > 0.72 * unit) continue;
      uo = (tops.length >= 3 && (tops[1][1] - tops[2][1]) <= 0.48 * unit) ? ((tops[0][1] + tops[1][1] + tops[2][1]) / 3) : (0.5 * (tops[0][1] + tops[1][1]));
      dnOff = (bots.length >= 3 && (bots[2][1] - bots[1][1]) <= 0.48 * unit) ? ((bots[0][1] + bots[1][1] + bots[2][1]) / 3) : (0.5 * (bots[0][1] + bots[1][1]));
      if (uo <= 0.005 * ym || dnOff >= -0.005 * ym) continue;
      uat = (k) => ym + slp * ((k - s0) - xm) + uo; mat = (k) => ym + slp * ((k - s0) - xm); dat = (k) => ym + slp * ((k - s0) - xm) + dnOff;
      bHi = uat(t); bMid = mat(t); bLo = dat(t); if (bLo <= 0 || bMid <= 0) continue;
      const bandW = uo - dnOff; widthPct = bandW / bMid; const cwa = bandW / atr[t];
      if (!(widthPct >= 0.04 && widthPct <= 0.26 && (bandW / ym) <= 0.26 && cwa >= 2.0 && cwa <= 8.0)) continue;
      slopePct = slp / ym;
    }
    if (cs[t] > bHi + 0.35 * atr[t] || cs[t] < bLo - 0.35 * atr[t] || hs[t] > bHi + 0.75 * atr[t] || ls[t] < bLo - 0.75 * atr[t]) continue;
    let breach = false, inCnt = 0, mf = 0, prevSgn = 0;
    for (let k = s0; k <= t; k += 1) {
      const uk = uat(k), mk = mat(k), dk = dat(k), ak = atr[k];
      if (k < t && (cs[k] > uk + 0.22 * ak || cs[k] < dk - 0.22 * ak || hs[k] > uk + 0.55 * ak || ls[k] < dk - 0.55 * ak)) { breach = true; break; }
      if (cs[k] >= dk - 0.15 * ak && cs[k] <= uk + 0.15 * ak) inCnt += 1;
      const dm = cs[k] - mk, sgn = dm > 1e-9 ? 1 : (dm < -1e-9 ? -1 : 0);
      if (sgn !== 0) { if (prevSgn !== 0 && sgn !== prevSgn) mf += 1; prevSgn = sgn; }
    }
    const contain = inCnt / (span + 1); if (breach || mf < 3 || contain < 0.88) continue;
    const evs = []; let lastSup = -99, lastRes = -99;
    for (let u = s0 + 1; u <= t - kConfirm; u += 1) {
      if (locked[u]) continue;
      const au = atr[u], uu = uat(u), du = dat(u), loW = Math.max(s0, u - 2), hiW = Math.min(t, u + 2);
      let locLo = true, locHi = true;
      for (let q = loW; q <= hiW; q += 1) { if (ls[u] > ls[q]) locLo = false; if (hs[u] < hs[q]) locHi = false; }
      if (locLo && (u - lastSup >= 5) && ls[u] <= du + 0.32 * au) {
        let rb = -Infinity, bk = Infinity;
        for (let j = u + 1; j <= u + kConfirm; j += 1) { rb = Math.max(rb, hs[j] - ls[u]); bk = Math.min(bk, cs[j] - dat(j)); }
        evs.push([u, (rb >= 0.80 * au && bk >= -0.25 * au && cs[u + kConfirm] >= dat(u + kConfirm) - 0.15 * au) ? 1 : (bk < -0.45 * au ? -1 : 0), 'sup', ls[u], du]); lastSup = u;
      } else if (locHi && (u - lastRes >= 5) && hs[u] >= uu - 0.32 * au) {
        let dpV = -Infinity, bk = -Infinity;
        for (let j = u + 1; j <= u + kConfirm; j += 1) { dpV = Math.max(dpV, hs[u] - ls[j]); bk = Math.max(bk, cs[j] - uat(j)); }
        evs.push([u, (dpV >= 0.80 * au && bk <= 0.25 * au && cs[u + kConfirm] <= uat(u + kConfirm) + 0.15 * au) ? 1 : (bk > 0.45 * au ? -1 : 0), 'res', hs[u], uu]); lastRes = u;
      }
    }
    const wins = evs.filter((e) => e[1] === 1), fails = evs.filter((e) => e[1] === -1).length, tot = evs.length, wCnt = wins.length;
    if (wins.filter((e) => e[2] === 'sup').length < 2 || wins.filter((e) => e[2] === 'res').length < 2) continue;
    const spanCov = (wins[wins.length - 1][0] - wins[0][0]) / span; if (spanCov < 0.40) continue;
    const alignPen = ((tops[0][1] - tops[1][1]) + (bots[1][1] - bots[0][1])) / Math.max(1e-6, unit), spanBonus = Math.min(4.5, span * 0.035);
    const sc = !isChan
      ? clamp(((wCnt + 1.6 * 0.35) / (tot + 1.6)) * 36 + contain * 21 + Math.min(19, wCnt * 4.4) + Math.min(8, spanCov * 10) + spanBonus + Math.max(0, (0.30 - er30) * 32) - alignPen * 4.5 - Math.max(0, ((Math.abs(cs[t] - cs[s0]) / Math.max(1e-6, bHi - bLo)) - 0.50) * 24) - fails * 5, 0, 98)
      : clamp(((wCnt + 1.6 * 0.35) / (tot + 1.6)) * 34 + contain * 19 + Math.min(12, r2 * 16) + Math.min(19, wCnt * 4.4) + Math.min(8, mf * 1.6) + Math.min(6, spanCov * 8) + spanBonus - alignPen * 4.5 - Math.max(0, (er30 - 0.36) * 42) - Math.max(0, (m20Coh - 0.48) * 36) - fails * 5, 0, 98);
    if (sc > 0 && (!best || sc > best.rawScore)) best = { s0, span, rawScore: sc, wins, tests: tot, winCnt: wCnt, mflips: mf, bHi, bMid, bLo, widthPct, ym, xm, slope: slp, slopePct, r2, upOff: uo, dnOff };
  }
  return best;
}

export function calcSkeleton(rawBars, opts) {
  const o = opts || {}, rawLen = Array.isArray(rawBars) ? rawBars.length : 0, bars = normSkeletonBars(rawBars), n = bars.length;
  const code = String(o.code || '').trim().toUpperCase(), period = String(o.period || 'd');
  const etf = typeof o.isEtf === 'boolean' ? o.isEtf : isEtfLike(code), dec = etf ? 3 : 2, tick = etf ? 0.001 : 0.01;
  const lbRaw = Number(o.lookback), lbTr = Number.isFinite(lbRaw) ? Math.trunc(lbRaw) : 0;
  const lb = clamp(lbTr !== 0 ? lbTr : 60, 30, 120);
  const normMode = (o.mode === 'ma_only' || o.mode === 'box_channel') ? o.mode : 'auto';
  if (n < MIN_VALID_BARS) {
    return {
      available: false, code, period, mode: normMode, regime: 'INSUFFICIENT', regimeCn: REGIME_CN.INSUFFICIENT,
      pairState: 'INSUFFICIENT', pairStateCn: PAIR_STATE_CN.INSUFFICIENT, family: 'NONE', familyCn: FAMILY_CN.NONE,
      winnerKey: 'none', winnerLabel: '样本不足', score: 0, confidence: 'none', direction: 'neutral',
      fastLine: null, slowLine: null, dynamicLine: new Array(rawLen).fill(null), envelope: null,
      anchors: [], levels: null, fastCandidates: [], slowCandidates: [], candidates: [],
      stats: { validBars: n, winCount: 0, fastWins: 0, slowWins: 0, periodRatio: 0, er30: 0, atrPct: 0, overextended: false, biasPct: 0 },
      verdict: `当前有效 K 线仅 ${n} 根（需 ≥${MIN_VALID_BARS} 根），暂不强行拟合操盘骨架。`,
    };
  }

  const cs = bars.map((b) => b.c), hs = bars.map((b) => b.h), ls = bars.map((b) => b.l);
  const limPct = limitPctOf(code), atr = new Array(n).fill(0), locked = new Array(n).fill(false), pathPref = new Array(n + 1).fill(0);
  let curAtr = 0;
  for (let i = 0; i < n; i += 1) {
    const tr = i === 0 ? (hs[i] - ls[i]) : Math.max(hs[i] - ls[i], Math.abs(hs[i] - cs[i - 1]), Math.abs(ls[i] - cs[i - 1]));
    curAtr = i < 14 ? ((curAtr * i + tr) / (i + 1)) : ((curAtr * 13 + tr) / 14);
    atr[i] = Math.max(curAtr, 0.008 * cs[i], tick * 2);
    if (i > 0 && (hs[i] - ls[i]) <= Math.max(tick, 0.0025 * cs[i - 1]) && Math.abs(cs[i] / cs[i - 1] - 1) >= limPct * 0.96) locked[i] = true;
    pathPref[i + 1] = pathPref[i] + ((i === 0 || locked[i]) ? 0 : Math.abs(cs[i] - cs[i - 1]));
  }

  const smap = { bbi: calcBbiArr(cs), ma5: calcMaArr(cs, 5), ma10: calcMaArr(cs, 10), ma20: calcMaArr(cs, 20), ma30: calcMaArr(cs, 30), ma60: calcMaArr(cs, 60), ma120: calcMaArr(cs, 120), ma250: calcMaArr(cs, 250) };

  const m20 = smap.ma20, bollUp = new Array(n).fill(null), bollDn = new Array(n).fill(null);
  for (let i = 19; i < n; i += 1) {
    const mu = m20[i]; let s = 0;
    for (let j = i - 19; j <= i; j += 1) s += (cs[j] - mu) ** 2;
    const sd = Math.sqrt(s / 20); bollUp[i] = mu + 2 * sd; bollDn[i] = mu - 2 * sd;
  }

  const K = CONFIRM_BARS, maEvents = {}, crossPref = {}, abovePref = {}, distPref = {}, firstValid = {};
  MA_CANDIDATES.forEach(([key]) => {
    const ln = smap[key], fv = ln.findIndex((v) => v != null); firstValid[key] = fv;
    const cp = new Array(n + 1).fill(0), ap = new Array(n + 1).fill(0), dp = new Array(n + 1).fill(0);
    for (let i = 0; i < n; i += 1) {
      const lv = ln[i], flp = i > 0 && lv != null && ln[i - 1] != null && ((cs[i] - lv) * (cs[i - 1] - ln[i - 1]) < 0);
      cp[i + 1] = cp[i] + (flp ? 1 : 0); ap[i + 1] = ap[i] + ((lv != null && cs[i] >= lv) ? 1 : 0);
      dp[i + 1] = dp[i] + (lv != null ? Math.abs(cs[i] - lv) / atr[i] : 0);
    }
    crossPref[key] = cp; abovePref[key] = ap; distPref[key] = dp;
    const evs = [];
    if (fv >= 0) {
      let lastU = -99;
      for (let u = Math.max(1, fv); u < n - K; u += 1) {
        if (u - lastU < TOUCH_COOLDOWN || locked[u] || ln[u] == null || ln[u - 1] == null || ln[u + K] == null) continue;
        const au = atr[u], luV = ln[u], lpV = ln[u - 1], tol = 0.42 * au;
        if (cs[u - 1] >= lpV - 0.15 * au && ls[u] <= luV + tol) {
          let md = Infinity, rb = -Infinity;
          for (let j = u; j <= u + K; j += 1) if (ln[j] != null) md = Math.min(md, cs[j] - ln[j]);
          for (let j = u + 1; j <= u + K; j += 1) rb = Math.max(rb, hs[j] - Math.min(ls[u], luV));
          const hd = cs[u + K] >= ln[u + K] - 0.15 * au;
          evs.push([u, (md >= -0.85 * au && hd && rb >= 0.80 * au) ? 1 : ((md < -0.85 * au || cs[u + K] < ln[u + K] - 0.45 * au) ? -1 : 0), 'sup', ls[u], luV, rb / au]); lastU = u;
        } else if (cs[u - 1] <= lpV + 0.15 * au && hs[u] >= luV - tol) {
          let md = -Infinity, dr = -Infinity;
          for (let j = u; j <= u + K; j += 1) if (ln[j] != null) md = Math.max(md, cs[j] - ln[j]);
          for (let j = u + 1; j <= u + K; j += 1) dr = Math.max(dr, Math.max(hs[u], luV) - ls[j]);
          const hd = cs[u + K] <= ln[u + K] + 0.15 * au;
          evs.push([u, (md <= 0.85 * au && hd && dr >= 0.80 * au) ? 1 : ((md > 0.85 * au || cs[u + K] > ln[u + K] + 0.45 * au) ? -1 : 0), 'res', hs[u], luV, dr / au]); lastU = u;
        }
      }
    }
    maEvents[key] = evs;
  });

  const bollEvs = [];
  let lBu = -99;
  for (let u = 22; u < n - K; u += 1) {
    if (locked[u]) continue;
    const au = atr[u];
    if (u - lBu >= TOUCH_COOLDOWN && bollUp[u] != null && bollUp[u + K] != null) {
      const buV = bollUp[u], bdV = bollDn[u];
      if (ls[u] <= bdV + 0.35 * au) {
        let rb = -Infinity, bk = Infinity;
        for (let j = u + 1; j <= u + K; j += 1) { rb = Math.max(rb, hs[j] - ls[u]); bk = Math.min(bk, cs[j] - bollDn[j]); }
        bollEvs.push([u, (rb >= 0.85 * au && bk >= -0.65 * au) ? 1 : (bk < -0.75 * au ? -1 : 0), 'sup', ls[u], bdV]); lBu = u;
      } else if (hs[u] >= buV - 0.35 * au) {
        let dpV = -Infinity, bk = -Infinity;
        for (let j = u + 1; j <= u + K; j += 1) { dpV = Math.max(dpV, hs[u] - ls[j]); bk = Math.max(bk, cs[j] - bollUp[j]); }
        bollEvs.push([u, (dpV >= 0.85 * au && bk <= 0.65 * au) ? 1 : (bk > 0.75 * au ? -1 : 0), 'res', hs[u], buV]); lBu = u;
      }
    }
  }

  const t = n - 1, lastI = t, lastC = cs[t], lastAtr = atr[t];
  const W = Math.min(lb, t), w0 = t - W, ern = Math.min(30, t), ps = pathPref[t + 1] - pathPref[t - ern + 1];
  const er30 = ps > 0 ? Math.abs(cs[t] - cs[t - ern]) / Math.max(1e-6, ps) : 0;
  const slowRows = [], fastRows = [], envRows = [];

  const minSlowSpan = n < 65 ? 6 : Math.min(40, W);
  if (normMode !== 'box_channel') {
    for (const [key, lbl, fam, effPer] of SLOW_CANDIDATES) {
      const lv = smap[key][t], fv = firstValid[key];
      if (lv == null || lv <= 0 || fv < 0 || (t - fv + 1) < minSlowSpan) continue;
      const effW = Math.min(W, t - fv + 1), s0 = t - effW + 1, swS = Math.min(30, effW);
      const evsS = maEvents[key].filter((e) => e[0] >= w0 && e[0] <= t - K);
      const tot = evsS.length, wins = evsS.filter((e) => e[1] === 1).length, fails = evsS.filter((e) => e[1] === -1).length;
      const whip = (crossPref[key][t + 1] - crossPref[key][Math.max(w0 + 1, fv + 1)]) / Math.max(1, effW);
      const coh = Math.abs((abovePref[key][t + 1] - abovePref[key][s0]) / Math.max(1, effW) - 0.5) * 2;
      const meanDa = (distPref[key][t + 1] - distPref[key][t - swS + 1]) / Math.max(1, swS), distAtr = Math.abs(cs[t] - lv) / atr[t];
      const shrunk = (wins + 1.6 * 0.35) / (tot + 1.6);
      const slDrift = smap[key][s0] != null ? Math.abs(lv - smap[key][s0]) / atr[t] : 0, isUltra = effPer >= 120, daCap = 4.2 + Math.min(effPer, 65) * 0.08;
      const stMdaCap = isUltra ? (wins === 0 ? 5.6 : 7.6) : (daCap + 1.0);
      const steadyStay = coh >= 0.88 && whip <= 0.035 && (er30 >= 0.24 || slDrift >= 1.4) && effW >= 16 && meanDa <= stMdaCap && (!isUltra || distAtr <= (wins === 0 ? 6.2 : 8.2));
      const hasProof = wins >= 2 || (wins === 1 && coh >= 0.55 && whip <= 0.085 && (er30 >= 0.24 || meanDa <= daCap) && (!isUltra || distAtr <= 8.5)) || steadyStay;
      const proofPen = hasProof ? 0 : (wins === 1 ? 11 : 23), stayBonus = steadyStay ? (wins === 0 ? (isUltra ? 14.5 : 18) * coh : (wins === 1 ? (isUltra ? 3.5 : 7) * coh : 0)) : 0;
      const spanPen = Math.max(0, (18 - effW) * 0.55), distSlope = isUltra ? 3.4 : 2.4;
      const sc = clamp(shrunk * 48 + Math.min(1, wins / 2.2) * 18 + coh * 24 + Math.min(8, er30 * 18) + stayBonus - Math.max(0, (distAtr - (daCap + 0.6)) * distSlope) - Math.max(0, (meanDa - daCap) * distSlope) - Math.max(0, (whip - 0.055) * 185) - fails * 5.5 - proofPen - spanPen, 0, 99);
      slowRows.push({ key, label: lbl, family: fam, familyCn: FAMILY_CN[fam], effPeriod: effPer, regime: 'TREND_MA', role: 'slow', score: roundN(sc, 1), rawScore: sc, wins, tests: tot, winRatePct: tot ? roundN((wins / tot) * 100, 1) : 0, whipRatePct: roundN(whip * 100, 1), price: roundN(lv, dec), distPct: roundN(((cs[t] - lv) / lv) * 100, 2) });
    }
    slowRows.sort((a, b) => b.rawScore - a.rawScore); dedupColinear(slowRows, SLOW_COLINEAR_PAIRS);

    const Wf = Math.min(35, W);
    for (const [key, lbl, fam, effPer] of FAST_CANDIDATES) {
      const lv = smap[key][t], fv = firstValid[key];
      if (lv == null || lv <= 0 || fv < 0 || (t - fv + 1) < 12) continue;
      const fw = Math.min(Wf, t - fv + 1), f0 = t - fw + 1, evW = Math.min(Math.max(Wf, Math.ceil(effPer * 2)), W);
      const evsF = maEvents[key].filter((e) => e[0] >= (t - evW) && e[0] <= t - K);
      const tot = evsF.length, winEvsF = evsF.filter((e) => e[1] === 1), wins = winEvsF.length, fails = evsF.filter((e) => e[1] === -1).length;
      const meanRb = wins > 0 ? (winEvsF.reduce((s, e) => s + e[5], 0) / wins) : 0, elast = wins > 0 ? clamp((meanRb - 0.70) / 1.50, 0, 1) : 0;
      const whip = (crossPref[key][t + 1] - crossPref[key][Math.max(f0, fv + 1)]) / Math.max(1, fw);
      const coh = Math.abs((abovePref[key][t + 1] - abovePref[key][f0]) / Math.max(1, fw) - 0.5) * 2;
      const meanDa = (distPref[key][t + 1] - distPref[key][f0]) / Math.max(1, fw), distAtr = Math.abs(cs[t] - lv) / atr[t];
      const trackSc = Math.max(0, 1 - Math.max(0, meanDa - 0.85) / 2.40) * 14, shrunk = (wins + 1.6 * 0.35) / (tot + 1.6);
      const tightRide = coh >= 0.88 && whip <= 0.04 && meanDa <= 1.85 && er30 >= 0.34;
      const hasProof = wins >= 2 || (wins === 1 && (coh >= 0.58 || er30 >= 0.32) && meanDa <= 2.35) || tightRide;
      const proofPen = hasProof ? 0 : (wins === 1 ? 12 : 24), rideBonus = (wins === 0 && tightRide) ? (7 * coh) : 0;
      const sc = clamp(shrunk * 44 + Math.min(1, wins / 2.5) * 16 + trackSc + coh * 15 + elast * 6 + Math.min(5, er30 * 12) + rideBonus - Math.max(0, (distAtr - 2.6) * 3.8) - Math.max(0, (whip - 0.09) * 125) - fails * 5 - proofPen, 0, 99);
      fastRows.push({ key, label: lbl, family: fam, familyCn: FAMILY_CN[fam], effPeriod: effPer, regime: 'TREND_MA', role: 'fast', score: roundN(sc, 1), rawScore: sc, wins, tests: tot, winRatePct: tot ? roundN((wins / tot) * 100, 1) : 0, whipRatePct: roundN(whip * 100, 1), price: roundN(lv, dec), distPct: roundN(((cs[t] - lv) / lv) * 100, 2) });
    }
    fastRows.sort((a, b) => b.rawScore - a.rawScore); dedupColinear(fastRows, FAST_COLINEAR_PAIRS);
  }

  let boxFit = null, chanFit = null;
  if (normMode !== 'ma_only') {
    boxFit = fitBestEnvelope(false, cs, hs, ls, atr, locked, pathPref, abovePref.ma20, firstValid.ma20, lb, er30, K);
    if (boxFit) {
      const { bMid, rawScore: boxSc, winCnt: bwins, tests: btot, span } = boxFit;
      envRows.push({ key: 'box', label: '水平箱体', family: 'BOX', familyCn: FAMILY_CN.BOX, effPeriod: span, regime: 'BOX_RANGE', role: 'rail', score: roundN(boxSc, 1), rawScore: boxSc, wins: bwins, tests: btot, winRatePct: btot ? roundN((bwins / btot) * 100, 1) : 0, whipRatePct: 0, price: roundN(bMid, dec), distPct: roundN(((cs[t] - bMid) / bMid) * 100, 2) });
    }
    chanFit = fitBestEnvelope(true, cs, hs, ls, atr, locked, pathPref, abovePref.ma20, firstValid.ma20, lb, er30, K);
    if (chanFit) {
      const { bMid: mp, rawScore: chSc, winCnt: cwins, tests: ctot, span, mflips, slope } = chanFit;
      envRows.push({ key: 'channel', label: slope >= 0 ? '上升通道' : '下降通道', family: 'CHANNEL', familyCn: FAMILY_CN.CHANNEL, effPeriod: span, regime: 'SLOPE_CHANNEL', role: 'rail', score: roundN(chSc, 1), rawScore: chSc, wins: cwins, tests: ctot, winRatePct: ctot ? roundN((cwins / ctot) * 100, 1) : 0, whipRatePct: roundN((mflips / Math.max(1, span)) * 100, 1), price: roundN(mp, dec), distPct: roundN(((cs[t] - mp) / mp) * 100, 2) });
    }
    if (bollUp[t] != null && m20[t] != null) {
      const bollBrk = t >= 1 && bollUp[t - 1] != null && bollDn[t - 1] != null && (cs[t] > bollUp[t - 1] + 1.15 * atr[t - 1] || cs[t] < bollDn[t - 1] - 1.15 * atr[t - 1]);
      const bLoIdx = Math.max(19, w0), blevs = bollEvs.filter((e) => e[0] >= bLoIdx && e[0] <= t - K), bltot = blevs.length, blwins = blevs.filter((e) => e[1] === 1).length, blfails = blevs.filter((e) => e[1] === -1).length;
      const bsup = blevs.filter((e) => e[1] === 1 && e[2] === 'sup').length, bres = blevs.filter((e) => e[1] === 1 && e[2] === 'res').length;
      const m20Whip = (crossPref.ma20[t + 1] - crossPref.ma20[w0 + 1]) / Math.max(1, W);
      const blSc = (!bollBrk && bltot >= 3 && bsup >= 1 && bres >= 1 && er30 <= 0.34)
        ? clamp(((blwins + 1.6 * 0.35) / (bltot + 1.6)) * 50 + Math.min(1, blwins / 3.2) * 18 + Math.min(8, m20Whip * 45) - blfails * 5, 0, 97) : 0;
      if (blSc > 0) envRows.push({ key: 'boll20', label: 'BOLL布林带', family: 'BOLL', familyCn: FAMILY_CN.BOLL, effPeriod: 20, regime: 'BOLL_BAND', role: 'rail', score: roundN(blSc, 1), rawScore: blSc, wins: blwins, tests: bltot, winRatePct: roundN((blwins / bltot) * 100, 1), whipRatePct: roundN(m20Whip * 100, 1), price: roundN(m20[t], dec), distPct: roundN(((cs[t] - m20[t]) / m20[t]) * 100, 2) });
    }
  }
  envRows.sort((a, b) => b.rawScore - a.rawScore);

  const pickFastFor = (sw) => fastRows.find((f) => (sw.effPeriod / f.effPeriod) >= (MIN_PERIOD_RATIO - 1e-9)) || null;

  let fastWin = null, slowWin = null, trendSc = 0;
  if (slowRows.length && fastRows.length) {
    for (const sCand of slowRows) {
      if (sCand.rawScore < NOISY_FLOOR) continue;
      const fwCand = pickFastFor(sCand);
      if (!fwCand) continue;
      const candSc = fwCand.rawScore >= NOISY_FLOOR ? Math.max(0.56 * sCand.rawScore + 0.44 * fwCand.rawScore, 0.44 * sCand.rawScore + 0.56 * fwCand.rawScore) : (0.58 * sCand.rawScore + 0.42 * fwCand.rawScore);
      if (candSc >= NOISY_FLOOR && candSc > trendSc) { slowWin = sCand; fastWin = fwCand; trendSc = candSc; }
    }
    const sTop = slowRows[0], fTop = fastRows[0];
    if (!slowWin && sTop.rawScore >= 32.0 && (fTop.rawScore >= 56.0 || (n < 65 && fTop.rawScore >= NOISY_FLOOR))) {
      const eligS = slowRows.filter((s) => s.rawScore >= 32.0 && (s.effPeriod / fTop.effPeriod) >= (MIN_PERIOD_RATIO - 1e-9));
      if (eligS.length) {
        const candSw = eligS[0];
        const candSc = 0.68 * fTop.rawScore + 0.32 * candSw.rawScore;
        if (candSc >= NOISY_FLOOR) { slowWin = candSw; fastWin = fTop; trendSc = candSc; }
      } else {
        const fwCand = pickFastFor(sTop);
        if (fwCand && fwCand.rawScore >= NOISY_FLOOR) {
          const candSc = 0.68 * fwCand.rawScore + 0.32 * sTop.rawScore;
          if (candSc >= NOISY_FLOOR) { slowWin = sTop; fastWin = fwCand; trendSc = candSc; }
        }
      }
    }
  }

  const bestEnv = envRows[0] || null, bestEnvSc = bestEnv ? bestEnv.rawScore : 0;
  let curReg, curKey, curLbl, curFam, curSc;
  if (bestEnv && bestEnvSc >= NOISY_FLOOR && bestEnvSc >= trendSc) {
    curReg = bestEnv.regime; curKey = bestEnv.key; curLbl = bestEnv.label; curFam = bestEnv.family; curSc = bestEnvSc;
    fastWin = null; slowWin = null;
  } else if (fastWin && slowWin && trendSc >= NOISY_FLOOR) {
    curReg = 'TREND_MA'; curKey = `${fastWin.key}+${slowWin.key}`; curLbl = `${fastWin.label} + ${slowWin.label}`;
    curFam = slowWin.family; curSc = trendSc;
  } else {
    curReg = 'NOISY'; curKey = 'noisy'; curLbl = '股性散乱'; curFam = 'NONE';
    const allSc = [...envRows, ...slowRows, ...fastRows].map((r) => r.rawScore);
    curSc = Math.min(NOISY_FLOOR - 0.1, allSc.length ? Math.max(...allSc) : 0);
    fastWin = null; slowWin = null;
  }

  const mapRaw = (arr) => { const out = new Array(rawLen).fill(null); for (let i = 0; i < n; i += 1) out[bars[i].rawIdx] = arr[i]; return out; };
  let fastLine = null, slowLine = null, envelope = null, dynRaw = new Array(rawLen).fill(null);
  let pairState = 'NOISY_WAIT', direction = 'neutral', periodRatio = 0, biasPct = 0, overext = false;

  if (curReg === 'TREND_MA' && fastWin && slowWin) {
    const fk = fastWin.key, skKey = slowWin.key;
    const fVals = mapRaw(smap[fk].map((v) => (v != null ? roundN(v, dec) : null)));
    const sVals = mapRaw(smap[skKey].map((v) => (v != null ? roundN(v, dec) : null)));
    dynRaw = sVals.slice();
    const cPx = roundN(lastC, dec), sp3Raw = smap[skKey][Math.max(0, lastI - 3)], sp3 = sp3Raw != null ? roundN(sp3Raw, dec) : null;
    pairState = classifyPairState(cPx, fastWin.price, slowWin.price, sp3, lastAtr);
    direction = (pairState === 'BULL_RESONANCE' || pairState === 'BULL_PULLBACK') ? 'bull' : 'bear';
    const sRawNow = smap[skKey][lastI], defPx = roundN(direction === 'bull' ? (sRawNow - 0.85 * lastAtr) : (sRawNow + 0.85 * lastAtr), dec);
    periodRatio = roundN(slowWin.effPeriod / fastWin.effPeriod, 2);
    biasPct = sRawNow > 0 ? ((lastC - sRawNow) / sRawNow) * 100 : 0;
    overext = Boolean(Math.abs(lastC - sRawNow) > Math.max(2.6 * lastAtr, 0.11 * sRawNow));
    fastLine = { key: fk, label: fastWin.label, family: fastWin.family, familyCn: fastWin.familyCn, effPeriod: fastWin.effPeriod, score: fastWin.score, wins: fastWin.wins, tests: fastWin.tests, winRatePct: fastWin.winRatePct, whipRatePct: fastWin.whipRatePct, price: fastWin.price, distPct: fastWin.distPct, values: fVals };
    slowLine = { key: skKey, label: slowWin.label, family: slowWin.family, familyCn: slowWin.familyCn, effPeriod: slowWin.effPeriod, score: slowWin.score, wins: slowWin.wins, tests: slowWin.tests, winRatePct: slowWin.winRatePct, whipRatePct: slowWin.whipRatePct, price: slowWin.price, distPct: slowWin.distPct, defensePrice: defPx, values: sVals };
  } else if (curReg === 'BOX_RANGE' && boxFit) {
    pairState = 'RANGE_OSC'; direction = 'neutral';
    const { s0: b0, bHi, bMid, bLo } = boxFit;
    const up = mapRaw(cs.map((_, k) => (k >= b0 ? roundN(bHi, dec) : null))), md = mapRaw(cs.map((_, k) => (k >= b0 ? roundN(bMid, dec) : null))), dn = mapRaw(cs.map((_, k) => (k >= b0 ? roundN(bLo, dec) : null)));
    dynRaw = md.slice(); biasPct = bMid > 0 ? ((lastC - bMid) / bMid) * 100 : 0;
    envelope = { kind: 'box', startIdx: bars[b0].rawIdx, endIdx: bars[lastI].rawIdx, upper: up, mid: md, lower: dn, upperPrice: roundN(bHi, dec), midPrice: roundN(bMid, dec), lowerPrice: roundN(bLo, dec), widthPct: roundN(((bHi - bLo) / Math.max(1e-6, bMid)) * 100, 2), slopePctPerBar: 0, r2: 0 };
  } else if (curReg === 'SLOPE_CHANNEL' && chanFit) {
    pairState = 'RANGE_OSC'; direction = chanFit.slope >= 0 ? 'bull' : 'bear';
    const c0 = chanFit.s0, up = new Array(n).fill(null), md = new Array(n).fill(null), dn = new Array(n).fill(null);
    for (let j = 0; j < n - c0; j += 1) { const ly = chanFit.ym + chanFit.slope * (j - chanFit.xm); md[c0 + j] = roundN(ly, dec); up[c0 + j] = roundN(ly + chanFit.upOff, dec); dn[c0 + j] = roundN(ly + chanFit.dnOff, dec); }
    const mdM = mapRaw(md); dynRaw = mdM.slice(); biasPct = chanFit.bMid > 0 ? ((lastC - chanFit.bMid) / chanFit.bMid) * 100 : 0;
    envelope = { kind: 'channel', startIdx: bars[c0].rawIdx, endIdx: bars[lastI].rawIdx, upper: mapRaw(up), mid: mdM, lower: mapRaw(dn), upperPrice: up[lastI], midPrice: md[lastI], lowerPrice: dn[lastI], widthPct: roundN(chanFit.widthPct * 100, 2), slopePctPerBar: roundN(chanFit.slopePct * 100, 3), r2: roundN(chanFit.r2, 3) };
  } else if (curReg === 'BOLL_BAND' && bollUp[lastI] != null && m20[lastI] != null) {
    pairState = 'RANGE_OSC';
    const b0 = Math.max(19, lastI - lb), buL = bollUp[lastI], mdL = m20[lastI], bdL = bollDn[lastI], pv3 = m20[Math.max(0, lastI - 3)];
    direction = (lastC >= mdL && (pv3 == null || mdL >= pv3 * 0.998)) ? 'bull' : (lastC < mdL ? 'bear' : 'neutral');
    const up = mapRaw(cs.map((_, k) => (k >= b0 && bollUp[k] != null ? roundN(bollUp[k], dec) : null)));
    const md = mapRaw(cs.map((_, k) => (k >= b0 && m20[k] != null ? roundN(m20[k], dec) : null)));
    const dn = mapRaw(cs.map((_, k) => (k >= b0 && bollDn[k] != null ? roundN(bollDn[k], dec) : null)));
    dynRaw = md.slice(); biasPct = mdL > 0 ? ((lastC - mdL) / mdL) * 100 : 0;
    envelope = { kind: 'boll', startIdx: bars[b0].rawIdx, endIdx: bars[lastI].rawIdx, upper: up, mid: md, lower: dn, upperPrice: roundN(buL, dec), midPrice: roundN(mdL, dec), lowerPrice: roundN(bdL, dec), widthPct: roundN(((buL - bdL) / Math.max(1e-6, mdL)) * 100, 2), slopePctPerBar: 0, r2: 0 };
  }

  const winLo = Math.max(0, lastI - lb), winHi = lastI - K;
  let rawAnc = [], fastWinCnt = 0, slowWinCnt = 0, winTotal = 0;
  if (curReg === 'TREND_MA' && fastLine && slowLine) {
    const fk = fastLine.key, skKey = slowLine.key;
    const sWins = maEvents[skKey].filter((e) => e[0] >= winLo && e[0] <= winHi && e[1] === 1);
    const fWins = maEvents[fk].filter((e) => e[0] >= winLo && e[0] <= winHi && e[1] === 1);
    slowWinCnt = sWins.length; fastWinCnt = fWins.length; winTotal = slowWinCnt + fastWinCnt;
    const selS = sWins.slice(-3), filtF = fWins.filter((e) => selS.every((s) => Math.abs(e[0] - s[0]) >= 3));
    const selF = filtF.slice(-(selS.length >= 2 ? (5 - selS.length) : 3));
    rawAnc = [...selS.map((e) => [e[0], e[2], e[3], e[4], 'slow', skKey]), ...selF.map((e) => [e[0], e[2], e[3], e[4], 'fast', fk])].sort((a, b) => a[0] - b[0]);
  } else if (curReg === 'BOX_RANGE' && boxFit) {
    winTotal = boxFit.wins.length;
    rawAnc = selectBalancedRailWins(boxFit.wins, 5).map((e) => [e[0], e[2], e[3], e[4], 'rail', curKey]);
  } else if (curReg === 'SLOPE_CHANNEL' && chanFit) {
    winTotal = chanFit.wins.length;
    rawAnc = selectBalancedRailWins(chanFit.wins, 5).map((e) => [e[0], e[2], e[3], e[4], 'rail', curKey]);
  } else if (curReg === 'BOLL_BAND') {
    const bLoIdx = Math.max(19, lastI - lb), eWins = bollEvs.filter((e) => e[0] >= bLoIdx && e[0] <= winHi && e[1] === 1);
    winTotal = eWins.length;
    rawAnc = selectBalancedRailWins(eWins, 5).map((e) => [e[0], e[2], e[3], e[4], 'rail', curKey]);
  }

  const prefCnt = {};
  const anchors = rawAnc.map(([u, side, tp, lp, role, lkey], idx) => {
    const hiEnd = Math.min(lastI, u + 8);
    let swVal, swTxt;
    if (side === 'sup') {
      let peakP = -Infinity; for (let j = u + 1; j <= hiEnd; j += 1) peakP = Math.max(peakP, hs[j]);
      swVal = roundN(Math.max(0, ((peakP - ls[u]) / ls[u]) * 100), 1); swTxt = `+${Math.abs(swVal).toFixed(1)}%`;
    } else {
      let troughP = Infinity; for (let j = u + 1; j <= hiEnd; j += 1) troughP = Math.min(troughP, ls[j]);
      swVal = roundN(-Math.max(0, ((hs[u] - troughP) / hs[u]) * 100), 1); swTxt = `-${Math.abs(swVal).toFixed(1)}%`;
    }
    const prefix = role === 'fast' ? (side === 'sup' ? '快踩' : '快压') : (role === 'slow' ? (side === 'sup' ? '慢撑' : '慢压') : (curReg === 'BOX_RANGE' ? (side === 'sup' ? '箱底' : '箱顶') : (side === 'sup' ? '下轨' : '上轨')));
    const rOrd = (prefCnt[prefix] || 0) + 1; prefCnt[prefix] = rOrd;
    const circ = CIRCLED_NUMS[Math.min(rOrd - 1, CIRCLED_NUMS.length - 1)];
    return { i: bars[u].rawIdx, t: bars[u].t, role, lineKey: lkey, kind: side, price: roundN(tp, dec), linePrice: roundN(lp, dec), swingPct: swVal, ord: idx + 1, roleOrd: rOrd, tag: `${prefix}${circ} ${swTxt}` };
  });

  let levels = null;
  if ((curReg === 'BOX_RANGE' || curReg === 'SLOPE_CHANNEL' || curReg === 'BOLL_BAND') && envelope) {
    const { upperPrice: upP, midPrice: mdP, lowerPrice: dnP } = envelope, defP = roundN(direction !== 'bear' ? (dnP - 0.55 * lastAtr) : (upP + 0.55 * lastAtr), dec);
    const tu = curReg === 'BOX_RANGE' ? '箱顶' : (curReg === 'SLOPE_CHANNEL' ? '通道上轨' : '布林上轨'), td = curReg === 'BOX_RANGE' ? '箱底' : (curReg === 'SLOPE_CHANNEL' ? '通道下轨' : '布林下轨');
    levels = { primaryPrice: mdP, primaryLabel: curLbl, distPct: mdP ? roundN(((lastC - mdP) / mdP) * 100, 2) : 0, fastPrice: null, fastLabel: '', slowPrice: null, slowLabel: '', upperPrice: upP, upperLabel: tu, lowerPrice: dnP, lowerLabel: td, defensePrice: defP, defenseLabel: direction !== 'bear' ? '破轨防守' : '反抽止损' };
  } else if (curReg === 'TREND_MA' && fastLine && slowLine) {
    const fpV = fastLine.price, spV = slowLine.price, fHi = fpV >= spV;
    levels = { primaryPrice: spV, primaryLabel: slowLine.label, distPct: slowLine.distPct, fastPrice: fpV, fastLabel: fastLine.label, slowPrice: spV, slowLabel: slowLine.label, upperPrice: fHi ? fpV : spV, upperLabel: fHi ? fastLine.label : slowLine.label, lowerPrice: fHi ? spV : fpV, lowerLabel: fHi ? slowLine.label : fastLine.label, defensePrice: slowLine.defensePrice, defenseLabel: direction === 'bull' ? '破底防守' : '反抽防守' };
  }

  const fSc = roundN(curSc, 1), fScInt = Math.round(roundN(fSc, 0));
  const conf = curReg === 'NOISY' ? 'none' : (fSc >= 68 ? 'high' : (fSc >= 56 ? 'medium' : 'low'));
  const stripRaw = ({ rawScore: _rs, ...rest }) => rest;
  const fastCandidates = fastRows.slice(0, 3).map(stripRaw), slowCandidates = slowRows.slice(0, 3).map(stripRaw);
  const candidates = [...envRows, ...slowRows, ...fastRows].sort((a, b) => b.rawScore - a.rawScore).slice(0, 5).map(stripRaw);

  let verdict = `当前骨性契合 ${fScInt}/100。`;
  if (curReg === 'NOISY') verdict = `近期均线穿轴频繁且无有效包络边界（最高契合 ${fScInt}/100），属股性散乱期，主图不强画均线，宜少动观望等结构收敛。`;
  else if (curReg === 'BOX_RANGE' && envelope && levels) verdict = `识别为水平箱体骨性（契合 ${fScInt}/100，箱宽 ${fmtPx(envelope.widthPct, 1)}%）：箱底 ${fmtPx(envelope.lowerPrice, dec)} 看承接低吸、箱顶 ${fmtPx(envelope.upperPrice, dec)} 防受阻，失守 ${fmtPx(levels.defensePrice, dec)} 防破箱。`;
  else if (curReg === 'SLOPE_CHANNEL' && envelope) verdict = `沿${curLbl}平行往返（契合 ${fScInt}/100，R²=${fmtPx(envelope.r2, 2)}）：上轨 ${fmtPx(envelope.upperPrice, dec)} 防回落，下轨 ${fmtPx(envelope.lowerPrice, dec)} 看承接。`;
  else if (curReg === 'BOLL_BAND' && envelope) verdict = `受布林波动带主导（契合 ${fScInt}/100，带宽 ${fmtPx(envelope.widthPct, 1)}%）：中轨 ${fmtPx(envelope.midPrice, dec)} 定强弱，上下轨（${fmtPx(envelope.upperPrice, dec)}/${fmtPx(envelope.lowerPrice, dec)}）高抛低吸。`;
  else if (fastLine && slowLine) {
    const fl = fastLine.label, fpS = fmtPx(fastLine.price, dec), sl = slowLine.label, spS = fmtPx(slowLine.price, dec), dpS = fmtPx(slowLine.defensePrice, dec);
    if (pairState === 'BULL_RESONANCE') verdict = `双轨多头共振（契合 ${fScInt}/100）：快线${fl}(${fpS})卡进攻节奏，回踩快线低吸、有效跌破减半仓；慢线${sl}(${spS})定多空底盘，失守 ${dpS} 清仓防守。`;
    else if (pairState === 'BULL_PULLBACK') verdict = `多头回档洗盘（契合 ${fScInt}/100）：现价跌回快线${fl}(${fpS})下方休整勿追高，紧盯慢线${sl}(${spS})承接二次上车位，有效跌破 ${dpS} 离场。`;
    else if (pairState === 'BEAR_REBOUND') verdict = `空头弱势反抽（契合 ${fScInt}/100）：现价站上快线${fl}(${fpS})但受制于慢线${sl}(${spS})压制，靠近慢线防受阻回落，站稳 ${dpS} 方可转多。`;
    else verdict = `双轨空头压制（契合 ${fScInt}/100）：现价受快线${fl}(${fpS})与慢线${sl}(${spS})双轨压制，未放量站回快线前耐心观望。`;
  }

  return {
    available: true, code, period, mode: normMode, regime: curReg, regimeCn: REGIME_CN[curReg] || curReg,
    pairState, pairStateCn: PAIR_STATE_CN[pairState] || pairState,
    family: curReg !== 'NOISY' ? curFam : 'NONE', familyCn: FAMILY_CN[curReg !== 'NOISY' ? curFam : 'NONE'] || '',
    winnerKey: curKey, winnerLabel: curReg !== 'NOISY' ? curLbl : '股性散乱', score: fSc, confidence: conf, direction,
    fastLine, slowLine, dynamicLine: dynRaw, envelope, anchors, levels, fastCandidates, slowCandidates, candidates,
    stats: { validBars: n, winCount: winTotal, fastWins: fastWinCnt, slowWins: slowWinCnt, periodRatio, er30: roundN(er30, 3), atrPct: roundN((lastAtr / lastC) * 100, 2), overextended: overext, biasPct: roundN(biasPct, 2) },
    verdict,
  };
}

export function summarizeSkeletonHud(sk, idx, len, barClose) {
  if (!sk) return null;
  const i = (idx == null || idx < 0 || idx >= len) ? (len - 1) : idx, isHist = i < len - 1;
  if (!sk.available || sk.regime === 'INSUFFICIENT' || sk.regime === 'NOISY') {
    const reg = !sk.available || sk.regime === 'INSUFFICIENT' ? 'INSUFFICIENT' : 'NOISY';
    return {
      regime: reg, regimeCn: REGIME_CN[reg], pairState: sk.pairState || 'NOISY_WAIT', pairStateCn: sk.pairStateCn || REGIME_CN[reg],
      family: 'NONE', direction: 'neutral', label: sk.winnerLabel || REGIME_CN[reg], score: isHist ? null : sk.score,
      fastKey: '', fastLabel: '', fastPrice: null, slowKey: '', slowLabel: '', slowPrice: null,
      val: null, defensePrice: null, upperPrice: null, lowerPrice: null, isHist,
    };
  }
  if (sk.regime === 'TREND_MA' && sk.fastLine && sk.slowLine) {
    const fVal = Number.isFinite(sk.fastLine.values?.[i]) ? sk.fastLine.values[i] : null;
    const sVal = Number.isFinite(sk.slowLine.values?.[i]) ? sk.slowLine.values[i] : null;
    if (fVal == null && sVal == null) {
      return {
        regime: 'INSUFFICIENT', regimeCn: '预热期', pairState: 'INSUFFICIENT', pairStateCn: '预热期',
        family: sk.family, direction: sk.direction, label: '预热期', score: null,
        fastKey: sk.fastLine.key, fastLabel: sk.fastLine.label, fastPrice: null,
        slowKey: sk.slowLine.key, slowLabel: sk.slowLine.label, slowPrice: null,
        val: null, defensePrice: null, upperPrice: null, lowerPrice: null, isHist: true,
      };
    }
    let ps = sk.pairState, psCn = sk.pairStateCn;
    if (isHist) {
      if (fVal != null && sVal != null) {
        const sp3 = Number.isFinite(sk.slowLine.values?.[Math.max(0, i - 3)]) ? sk.slowLine.values[Math.max(0, i - 3)] : null;
        ps = Number.isFinite(barClose) ? classifyPairState(barClose, fVal, sVal, sp3, 0) : (fVal >= sVal ? 'BULL_RESONANCE' : 'BEAR_SUPPRESS');
        psCn = PAIR_STATE_CN[ps] || ps;
      } else { ps = 'INSUFFICIENT'; psCn = '慢线预热'; }
    }
    return {
      regime: 'TREND_MA', regimeCn: sk.regimeCn, pairState: ps, pairStateCn: psCn,
      family: sk.family, direction: sk.direction, label: sk.winnerLabel, score: isHist ? null : sk.score,
      fastKey: sk.fastLine.key, fastLabel: sk.fastLine.label, fastPrice: fVal,
      slowKey: sk.slowLine.key, slowLabel: sk.slowLine.label, slowPrice: sVal,
      val: sVal ?? fVal, defensePrice: isHist ? null : (sk.slowLine.defensePrice ?? null),
      upperPrice: null, lowerPrice: null, isHist,
    };
  }
  const env = sk.envelope, uVal = Number.isFinite(env?.upper?.[i]) ? env.upper[i] : null;
  const mVal = Number.isFinite(env?.mid?.[i]) ? env.mid[i] : null, lVal = Number.isFinite(env?.lower?.[i]) ? env.lower[i] : null;
  return {
    regime: sk.regime, regimeCn: sk.regimeCn, pairState: 'RANGE_OSC', pairStateCn: (uVal != null && lVal != null) ? PAIR_STATE_CN.RANGE_OSC : '区间外',
    family: sk.family, direction: sk.direction, label: sk.winnerLabel, score: isHist ? null : sk.score,
    fastKey: '', fastLabel: '', fastPrice: null, slowKey: '', slowLabel: '', slowPrice: null,
    val: mVal, defensePrice: isHist ? null : (sk.levels?.defensePrice ?? null),
    upperPrice: uVal, lowerPrice: lVal, isHist,
  };
}
