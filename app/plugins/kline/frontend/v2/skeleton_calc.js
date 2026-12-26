/** K线 v2 自适应操盘骨架与动态均线纯数学因果引擎（纯 ESM，零 DOM，零裸色值，与后端 skeleton.py 严格同口径）。 */

export const MIN_VALID_BARS = 35, CONFIRM_BARS = 3, TOUCH_COOLDOWN = 4;
export const NOISY_FLOOR = 52.0, HYST_MARGIN = 5.5, HYST_STREAK = 4;
export const BOX_WIN = 36, CHAN_WIN = 40;

export const MA_CANDIDATES = Object.freeze([
  ['sys_white', '体系白线', 'SYSTEM', 10],
  ['sys_yellow', '体系黄线', 'SYSTEM', 57],
  ['ma5', 'MA5', 'MA', 5],
  ['ma10', 'MA10', 'MA', 10],
  ['ma20', 'MA20', 'MA', 20],
  ['ma30', 'MA30', 'MA', 30],
  ['ma60', 'MA60', 'MA', 60],
  ['ma120', 'MA120', 'MA', 120],
  ['ema8', '斐波EMA8', 'FIB', 8],
  ['ema13', '斐波EMA13', 'FIB', 13],
  ['ema21', '斐波EMA21', 'FIB', 21],
  ['ema34', '斐波EMA34', 'FIB', 34],
  ['ema55', '斐波EMA55', 'FIB', 55],
  ['ema89', '斐波EMA89', 'FIB', 89],
  ['ema144', '斐波EMA144', 'FIB', 144],
]);

const COLINEAR_PAIRS = [['ema21', 'ma20', 2.2], ['ema34', 'ma30', 2.0], ['ema55', 'ma60', 2.0], ['ema144', 'ma120', 2.0]];
const FAST_TRAIL_KEYS = new Set(['ma5', 'ema8', 'sys_white', 'ma10', 'ema13']);
export const REGIME_CN = Object.freeze({ TREND_MA: '趋势均线', BOLL_BAND: '布林包络', SLOPE_CHANNEL: '斜率通道', BOX_RANGE: '水平箱体', NOISY: '股性散乱', INSUFFICIENT: '样本不足' });
export const FAMILY_CN = Object.freeze({ SYSTEM: '知行体系', MA: '经典均线', FIB: '斐波那契', BOLL: '布林波动', CHANNEL: '平行通道', BOX: '箱体震荡', NONE: '无显著骨架' });

const clamp = (v, lo, hi) => Math.max(lo, Math.min(hi, v));
const fin = (v) => (v != null && v !== '' && Number.isFinite(Number(v)) ? Number(v) : null);
const roundN = (v, d) => { const x = Number(v), p = 10 ** d, r = (Math.floor(Math.abs(x) * p + 0.5 + 1e-12) / p) * (x < 0 ? -1 : 1); return r === 0 ? 0 : r; };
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
function calcEmaArr(cs, period, warmup = 0) {
  const n = cs.length; if (!n) return [];
  const k = 2 / (Math.max(1, Math.floor(period)) + 1), out = new Array(n).fill(null);
  let prev = cs[0]; if (warmup <= 0) out[0] = prev;
  for (let i = 1; i < n; i += 1) { prev += k * (cs[i] - prev); if (i >= warmup) out[i] = prev; }
  return out;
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

function fitLogChannel(logC, logH, logL, start, endExcl) {
  const m = endExcl - start; if (m < 20) return null;
  const xm = (m - 1) * 0.5; let sumY = 0;
  for (let k = start; k < endExcl; k += 1) sumY += logC[k];
  const ym = sumY / m; let sxx = 0, sxy = 0, syy = 0;
  for (let j = 0; j < m; j += 1) { const dx = j - xm, dy = logC[start + j] - ym; sxx += dx * dx; sxy += dx * dy; syy += dy * dy; }
  if (sxx <= 1e-9) return null;
  const slope = sxy / sxx, r2 = syy > 1e-10 ? clamp((sxy * sxy) / (sxx * syy), 0, 1) : 0;
  const resHi = new Array(m), resLo = new Array(m), resC = new Array(m);
  for (let j = 0; j < m; j += 1) { const fit = ym + slope * (j - xm); resC[j] = logC[start + j] - fit; resHi[j] = logH[start + j] - fit; resLo[j] = logL[start + j] - fit; }
  resHi.sort(numSort); resLo.sort(numSort);
  const upOff = quantileSorted(resHi, 0.88), dnOff = quantileSorted(resLo, 0.12), lp = ym + slope * (m - xm);
  let cntIn = 0; for (let j = 0; j < m; j += 1) if (resC[j] >= dnOff - 0.008 && resC[j] <= upOff + 0.008) cntIn += 1;
  return { ym, xm, slope, r2, contain: cntIn / m, upOff, dnOff, midProj: Math.exp(lp), upProj: Math.exp(lp + upOff), dnProj: Math.exp(lp + dnOff), widthPct: Math.exp(upOff) - Math.exp(dnOff), drift: slope * m };
}

export function calcSkeleton(rawBars, opts) {
  const o = opts || {}, rawLen = Array.isArray(rawBars) ? rawBars.length : 0, bars = normSkeletonBars(rawBars), n = bars.length;
  const code = String(o.code || '').trim().toUpperCase(), period = String(o.period || 'd');
  const etf = typeof o.isEtf === 'boolean' ? o.isEtf : isEtfLike(code), dec = etf ? 3 : 2, tick = etf ? 0.001 : 0.01;
  const lb = clamp(Math.round(Number(o.lookback) || 60), 30, 120);
  const normMode = (o.mode === 'ma_only' || o.mode === 'box_channel') ? o.mode : 'auto';
  if (n < MIN_VALID_BARS) {
    return {
      available: false, code, period, mode: normMode, regime: 'INSUFFICIENT', regimeCn: REGIME_CN.INSUFFICIENT,
      family: 'NONE', familyCn: FAMILY_CN.NONE, winnerKey: 'none', winnerLabel: '样本不足', score: 0, confidence: 'none',
      direction: 'neutral', dynamicLine: new Array(rawLen).fill(null), segments: [], tactical: null, envelope: null,
      anchors: [], levels: null, candidates: [],
      stats: { validBars: n, winCount: 0, er30: 0, atrPct: 0, switchCount60: 0, overextended: false, biasPct: 0 },
      verdict: `当前有效 K 线仅 ${n} 根（需 ≥${MIN_VALID_BARS} 根），暂不强行拟合操盘骨架。`,
    };
  }

  const cs = bars.map((b) => b.c), hs = bars.map((b) => b.h), ls = bars.map((b) => b.l);
  const logC = cs.map(Math.log), logH = hs.map(Math.log), logL = ls.map(Math.log);
  const limPct = limitPctOf(code), atr = new Array(n).fill(0), locked = new Array(n).fill(false), pathPref = new Array(n + 1).fill(0);
  let curAtr = 0;
  for (let i = 0; i < n; i += 1) {
    const tr = i === 0 ? (hs[i] - ls[i]) : Math.max(hs[i] - ls[i], Math.abs(hs[i] - cs[i - 1]), Math.abs(ls[i] - cs[i - 1]));
    curAtr = i < 14 ? ((curAtr * i + tr) / (i + 1)) : ((curAtr * 13 + tr) / 14);
    atr[i] = Math.max(curAtr, 0.008 * cs[i], tick * 2);
    if (i > 0 && (hs[i] - ls[i]) <= Math.max(tick, 0.0025 * cs[i - 1]) && Math.abs(cs[i] / cs[i - 1] - 1) >= limPct * 0.96) locked[i] = true;
    pathPref[i + 1] = pathPref[i] + ((i === 0 || locked[i]) ? 0 : Math.abs(cs[i] - cs[i - 1]));
  }

  const white = calcEmaArr(calcEmaArr(cs, 10, 0), 10, 0);
  const [m14, m28, m57, m114] = [14, 28, 57, 114].map((p) => calcMaArr(cs, p));
  const yellow = cs.map((_, i) => ((m14[i] != null && m114[i] != null) ? (m14[i] + m28[i] + m57[i] + m114[i]) * 0.25 : null));
  const smap = { sys_white: white, sys_yellow: yellow, ma5: calcMaArr(cs, 5), ma10: calcMaArr(cs, 10), ma20: calcMaArr(cs, 20), ma30: calcMaArr(cs, 30), ma60: calcMaArr(cs, 60), ma120: calcMaArr(cs, 120) };
  [8, 13, 21, 34, 55, 89, 144].forEach((p) => { smap[`ema${p}`] = calcEmaArr(cs, p, Math.min(p - 1, 96)); });

  const m20 = smap.ma20, bollUp = new Array(n).fill(null), bollDn = new Array(n).fill(null);
  for (let i = 19; i < n; i += 1) {
    const mu = m20[i]; let s = 0;
    for (let j = i - 19; j <= i; j += 1) s += (cs[j] - mu) ** 2;
    const sd = Math.sqrt(s / 20); bollUp[i] = mu + 2 * sd; bollDn[i] = mu - 2 * sd;
  }

  const causalBox = new Array(n).fill(null), causalChan = new Array(n).fill(null);
  for (let i = 22; i < n; i += 1) {
    const b0 = Math.max(0, i - BOX_WIN);
    if (i - b0 >= 20) {
      const sh = hs.slice(b0, i).sort(numSort), sl = ls.slice(b0, i).sort(numSort);
      const bHi = quantileSorted(sh, 0.90), bLo = quantileSorted(sl, 0.10);
      causalBox[i] = [bHi, 0.5 * (bHi + bLo), bLo];
    }
    const c0 = Math.max(0, i - CHAN_WIN);
    if (i - c0 >= 24) causalChan[i] = fitLogChannel(logC, logH, logL, c0, i);
  }

  const K = CONFIRM_BARS, maEvents = {}, crossPref = {}, abovePref = {}, distPref = {}, candMeta = {};
  MA_CANDIDATES.forEach(([key, lbl, fam, per]) => {
    candMeta[key] = [lbl, fam, per];
    const ln = smap[key], cp = new Array(n + 1).fill(0), ap = new Array(n + 1).fill(0), dp = new Array(n + 1).fill(0);
    for (let i = 0; i < n; i += 1) {
      const lv = ln[i], flp = i > 0 && lv != null && ln[i - 1] != null && ((cs[i] - lv) * (cs[i - 1] - ln[i - 1]) < 0);
      cp[i + 1] = cp[i] + (flp ? 1 : 0); ap[i + 1] = ap[i] + ((lv != null && cs[i] >= lv) ? 1 : 0);
      dp[i + 1] = dp[i] + (lv != null ? Math.abs(cs[i] - lv) / atr[i] : 0);
    }
    crossPref[key] = cp; abovePref[key] = ap; distPref[key] = dp;
    const evs = []; let lastU = -99;
    for (let u = Math.max(1, Math.min(per - 1, 96)); u < n - K; u += 1) {
      if (u - lastU < TOUCH_COOLDOWN || locked[u] || ln[u] == null || ln[u - 1] == null || ln[u + K] == null) continue;
      const au = atr[u], luV = ln[u], lpV = ln[u - 1], tol = 0.42 * au;
      if (cs[u - 1] >= lpV - 0.15 * au && ls[u] <= luV + tol) {
        let md = Infinity, rb = -Infinity;
        for (let j = u; j <= u + K; j += 1) if (ln[j] != null) md = Math.min(md, cs[j] - ln[j]);
        for (let j = u + 1; j <= u + K; j += 1) rb = Math.max(rb, hs[j] - Math.min(ls[u], luV));
        const hd = cs[u + K] >= ln[u + K] - 0.15 * au;
        evs.push([u, (md >= -0.85 * au && hd && rb >= 0.80 * au) ? 1 : ((md < -0.85 * au || cs[u + K] < ln[u + K] - 0.45 * au) ? -1 : 0), 'sup', ls[u], luV]);
        lastU = u;
      } else if (cs[u - 1] <= lpV + 0.15 * au && hs[u] >= luV - tol) {
        let md = -Infinity, dr = -Infinity;
        for (let j = u; j <= u + K; j += 1) if (ln[j] != null) md = Math.max(md, cs[j] - ln[j]);
        for (let j = u + 1; j <= u + K; j += 1) dr = Math.max(dr, Math.max(hs[u], luV) - ls[j]);
        const hd = cs[u + K] <= ln[u + K] + 0.15 * au;
        evs.push([u, (md <= 0.85 * au && hd && dr >= 0.80 * au) ? 1 : ((md > 0.85 * au || cs[u + K] > ln[u + K] + 0.45 * au) ? -1 : 0), 'res', hs[u], luV]);
        lastU = u;
      }
    }
    maEvents[key] = evs;
  });

  const bollEvs = [], boxEvs = [], chanEvs = [], chanCross = new Array(n + 1).fill(0);
  let lBu = -99, lBx = -99, lCh = -99;
  for (let i = 1; i < n; i += 1) {
    const c1 = causalChan[i], c0 = causalChan[i - 1];
    chanCross[i + 1] = chanCross[i] + ((c1 && c0 && (cs[i] - c1.midProj) * (cs[i - 1] - c0.midProj) < 0) ? 1 : 0);
  }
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
        let dp = -Infinity, bk = -Infinity;
        for (let j = u + 1; j <= u + K; j += 1) { dp = Math.max(dp, hs[u] - ls[j]); bk = Math.max(bk, cs[j] - bollUp[j]); }
        bollEvs.push([u, (dp >= 0.85 * au && bk <= 0.65 * au) ? 1 : (bk > 0.75 * au ? -1 : 0), 'res', hs[u], buV]); lBu = u;
      }
    }
    const cb = causalBox[u];
    if (u - lBx >= TOUCH_COOLDOWN && cb) {
      const [bHi, , bLo] = cb;
      if (ls[u] <= bLo + 0.38 * au) {
        let rb = -Infinity, bk = Infinity;
        for (let j = u + 1; j <= u + K; j += 1) { rb = Math.max(rb, hs[j] - ls[u]); bk = Math.min(bk, cs[j] - bLo); }
        boxEvs.push([u, (rb >= 0.80 * au && bk >= -0.65 * au) ? 1 : (bk < -0.80 * au ? -1 : 0), 'sup', ls[u], bLo]); lBx = u;
      } else if (hs[u] >= bHi - 0.38 * au) {
        let dp = -Infinity, bk = -Infinity;
        for (let j = u + 1; j <= u + K; j += 1) { dp = Math.max(dp, hs[u] - ls[j]); bk = Math.max(bk, cs[j] - bHi); }
        boxEvs.push([u, (dp >= 0.80 * au && bk <= 0.65 * au) ? 1 : (bk > 0.80 * au ? -1 : 0), 'res', hs[u], bHi]); lBx = u;
      }
    }
    const cc = causalChan[u];
    if (u - lCh >= TOUCH_COOLDOWN && cc) {
      const cuV = cc.upProj, cdV = cc.dnProj;
      if (ls[u] <= cdV + 0.38 * au) {
        let rb = -Infinity, bk = Infinity;
        for (let j = u + 1; j <= u + K; j += 1) { const rj = causalChan[j]?.dnProj ?? cdV; rb = Math.max(rb, hs[j] - rj); bk = Math.min(bk, cs[j] - rj); }
        chanEvs.push([u, (rb >= 0.80 * au && bk >= -0.75 * au) ? 1 : (bk < -0.90 * au ? -1 : 0), 'sup', ls[u], cdV]); lCh = u;
      } else if (hs[u] >= cuV - 0.38 * au) {
        let dp = -Infinity, bk = -Infinity;
        for (let j = u + 1; j <= u + K; j += 1) { const rj = causalChan[j]?.upProj ?? cuV; dp = Math.max(dp, rj - ls[j]); bk = Math.max(bk, cs[j] - rj); }
        chanEvs.push([u, (dp >= 0.80 * au && bk <= 0.75 * au) ? 1 : (bk > 0.90 * au ? -1 : 0), 'res', hs[u], cuV]); lCh = u;
      }
    }
  }

  function evalBar(t) {
    const W = Math.min(lb, t), w0 = t - W, ern = Math.min(30, t), ps = pathPref[t + 1] - pathPref[t - ern + 1];
    const er30 = ps > 0 ? Math.abs(cs[t] - cs[t - ern]) / Math.max(1e-6, ps) : 0;
    const ranked = [], scMap = {};
    if (normMode !== 'box_channel') {
      const maRows = [], sw = Math.min(25, W);
      for (const [key, lbl, fam] of MA_CANDIDATES) {
        const lv = smap[key][t]; if (lv == null || lv <= 0 || smap[key][t - sw] == null) continue;
        const evs = maEvents[key].filter((e) => e[0] >= w0 && e[0] <= t - K);
        const tot = evs.length, wins = evs.filter((e) => e[1] === 1).length, fails = evs.filter((e) => e[1] === -1).length;
        const whip = (crossPref[key][t + 1] - crossPref[key][w0 + 1]) / Math.max(1, W);
        const coh = Math.abs((abovePref[key][t + 1] - abovePref[key][t - sw + 1]) / Math.max(1, sw) - 0.5) * 2;
        const meanDa = (distPref[key][t + 1] - distPref[key][t - sw + 1]) / Math.max(1, sw), distAtr = Math.abs(cs[t] - lv) / atr[t];
        const hasProof = wins >= 2 || (wins >= 1 && er30 >= 0.34 && meanDa <= 2.1), proofPen = hasProof ? 0 : (wins === 1 ? 14 : 26);
        const shrunk = (wins + 1.6 * 0.35) / (tot + 1.6);
        const sc = clamp(shrunk * 54 + Math.min(1, wins / 2.6) * 20 + coh * 18 + Math.min(7, er30 * 16) - Math.max(0, (distAtr - 3) * 3.5) - Math.max(0, (meanDa - 2.6) * 3) - Math.max(0, (whip - 0.075) * 135) - fails * 5 - proofPen, 0, 99);
        maRows.push({ key, label: lbl, family: fam, familyCn: FAMILY_CN[fam], regime: 'TREND_MA', score: roundN(sc, 1), rawScore: sc, wins, tests: tot, winRatePct: tot ? roundN((wins / tot) * 100, 1) : 0, whipRatePct: roundN(whip * 100, 1), price: roundN(lv, dec), distPct: roundN(((cs[t] - lv) / lv) * 100, 2) });
        scMap[key] = sc;
      }
      maRows.sort((a, b) => b.rawScore - a.rawScore);
      if (maRows.length >= 2) {
        const topK = maRows[0].key;
        for (const [fk, mk, margin] of COLINEAR_PAIRS) {
          if (topK === fk) {
            const idx = maRows.findIndex((r) => r.key === mk);
            if (idx > 0 && maRows[0].rawScore - maRows[idx].rawScore < margin) maRows.unshift(maRows.splice(idx, 1)[0]);
            break;
          }
        }
      }
      ranked.push(...maRows);
    }
    if (normMode !== 'ma_only') {
      const cbNow = causalBox[t];
      if (cbNow && t >= 26) {
        const [bHi, bMid, bLo] = cbNow, nb = Math.min(BOX_WIN, t), amp = (bHi - bLo) / Math.max(1e-6, bMid), aatr = (bHi - bLo) / atr[t];
        const bevs = boxEvs.filter((e) => e[0] >= Math.max(0, t - nb) && e[0] <= t - K);
        const btot = bevs.length, bwins = bevs.filter((e) => e[1] === 1).length, bfails = bevs.filter((e) => e[1] === -1).length;
        const swCnt = bevs.filter((e) => e[1] === 1 && e[2] === 'sup').length, rwCnt = bevs.filter((e) => e[1] === 1 && e[2] === 'res').length;
        let inCnt = 0; for (let k = t - nb; k <= t; k += 1) if (cs[k] >= bLo - 0.35 * atr[k] && cs[k] <= bHi + 0.35 * atr[k]) inCnt += 1;
        const contain = inCnt / (nb + 1), dr = Math.abs(cs[t] - cs[t - nb]) / Math.max(1e-6, bHi - bLo);
        const boxSc = (amp >= 0.045 && amp <= 0.34 && aatr >= 2.1 && aatr <= 9.5 && swCnt >= 1 && rwCnt >= 1 && er30 <= 0.30)
          ? clamp(((bwins + 1.6 * 0.35) / (btot + 1.6)) * 42 + contain * 26 + Math.min(20, (swCnt + rwCnt) * 5.2) + Math.max(0, (0.30 - er30) * 40) - Math.max(0, (dr - 0.55) * 26) - bfails * 5, 0, 98) : 0;
        scMap.box = boxSc;
        if (boxSc > 0) ranked.push({ key: 'box', label: '水平箱体', family: 'BOX', familyCn: FAMILY_CN.BOX, regime: 'BOX_RANGE', score: roundN(boxSc, 1), rawScore: boxSc, wins: bwins, tests: btot, winRatePct: btot ? roundN((bwins / btot) * 100, 1) : 0, whipRatePct: 0, price: roundN(bMid, dec), distPct: roundN(((cs[t] - bMid) / bMid) * 100, 2) });
      }
      const ccNow = causalChan[t];
      if (ccNow && t >= 28) {
        const nc = Math.min(CHAN_WIN, t), cevs = chanEvs.filter((e) => e[0] >= Math.max(0, t - nc) && e[0] <= t - K);
        const ctot = cevs.length, cwins = cevs.filter((e) => e[1] === 1).length, cfails = cevs.filter((e) => e[1] === -1).length;
        const cSw = cevs.filter((e) => e[1] === 1 && e[2] === 'sup').length, cRw = cevs.filter((e) => e[1] === 1 && e[2] === 'res').length;
        const mflips = chanCross[t + 1] - chanCross[t - nc + 1], cwa = (cs[t] * ccNow.widthPct) / atr[t];
        const chSc = (Math.abs(ccNow.drift) >= 0.055 && ccNow.r2 >= 0.38 && ccNow.contain >= 0.78 && cwa >= 1.8 && cwa <= 8.0 && cSw >= 1 && cRw >= 1 && mflips >= 2)
          ? clamp(((cwins + 1.6 * 0.35) / (ctot + 1.6)) * 42 + ccNow.contain * 24 + Math.min(10, ccNow.r2 * 16) + Math.min(20, (cSw + cRw) * 5.4) + Math.min(10, mflips * 2.0) - cfails * 5, 0, 98) : 0;
        scMap.channel = chSc;
        if (chSc > 0) ranked.push({ key: 'channel', label: ccNow.slope >= 0 ? '上升通道' : '下降通道', family: 'CHANNEL', familyCn: FAMILY_CN.CHANNEL, regime: 'SLOPE_CHANNEL', score: roundN(chSc, 1), rawScore: chSc, wins: cwins, tests: ctot, winRatePct: ctot ? roundN((cwins / ctot) * 100, 1) : 0, whipRatePct: roundN((mflips / Math.max(1, nc)) * 100, 1), price: roundN(ccNow.midProj, dec), distPct: roundN(((cs[t] - ccNow.midProj) / ccNow.midProj) * 100, 2) });
      }
      if (bollUp[t] != null && m20[t] != null) {
        const blevs = bollEvs.filter((e) => e[0] >= w0 && e[0] <= t - K), bltot = blevs.length, blwins = blevs.filter((e) => e[1] === 1).length, blfails = blevs.filter((e) => e[1] === -1).length;
        const bsup = blevs.filter((e) => e[1] === 1 && e[2] === 'sup').length, bres = blevs.filter((e) => e[1] === 1 && e[2] === 'res').length;
        const m20Whip = (crossPref.ma20[t + 1] - crossPref.ma20[w0 + 1]) / Math.max(1, W);
        const blSc = (bltot >= 3 && bsup >= 1 && bres >= 1 && er30 <= 0.34)
          ? clamp(((blwins + 1.6 * 0.35) / (bltot + 1.6)) * 50 + Math.min(1, blwins / 3.2) * 18 + Math.min(8, m20Whip * 45) - blfails * 5, 0, 97) : 0;
        scMap.boll20 = blSc;
        if (blSc > 0) ranked.push({ key: 'boll20', label: 'BOLL布林带', family: 'BOLL', familyCn: FAMILY_CN.BOLL, regime: 'BOLL_BAND', score: roundN(blSc, 1), rawScore: blSc, wins: blwins, tests: bltot, winRatePct: roundN((blwins / bltot) * 100, 1), whipRatePct: roundN(m20Whip * 100, 1), price: roundN(m20[t], dec), distPct: roundN(((cs[t] - m20[t]) / m20[t]) * 100, 2) });
      }
    }
    ranked.sort((a, b) => b.rawScore - a.rawScore);
    if (!ranked.length || ranked[0].rawScore < NOISY_FLOOR) return ['NOISY', 'noisy', '杂波散乱', 'NONE', ranked[0]?.rawScore ?? 0, scMap, ranked, er30];
    const top = ranked[0];
    return [top.regime, top.key, top.label, top.family, top.rawScore, scMap, ranked, er30];
  }

  const lineValAt = (key, idx) => (smap[key] ? smap[key][idx] : (key === 'boll20' ? m20[idx] : (key === 'box' ? (causalBox[idx]?.[1] ?? null) : (key === 'channel' ? (causalChan[idx]?.midProj ?? null) : null))));
  const walkStart = MIN_VALID_BARS - 1, swCut = Math.max(walkStart + 1, n - 60);
  let [curReg, curKey, curLbl, curFam, curSc, , lastRanked, lastEr] = evalBar(walkStart), streakKey = '', streakCnt = 0, switches60 = 0;
  const barWinner = new Array(n).fill(['NOISY', 'noisy', '杂波散乱', 'NONE']); barWinner[walkStart] = [curReg, curKey, curLbl, curFam];

  for (let t = walkStart + 1; t < n; t += 1) {
    const [reg, key, lbl, fam, sc, scMap, ranked, erNow] = evalBar(t);
    lastRanked = ranked; lastEr = erNow;
    const incNow = curKey !== 'noisy' ? (scMap[curKey] ?? 0) : (NOISY_FLOOR - 1);
    let hardBrk = false;
    if (smap[curKey] && t >= 2) {
      const lt = smap[curKey][t], l1 = smap[curKey][t - 1], l2 = smap[curKey][t - 2];
      if (lt != null && l1 != null && l2 != null) {
        const dt = cs[t] - lt, d1 = cs[t - 1] - l1, d2 = cs[t - 2] - l2, i4 = Math.max(0, t - 4), l4 = smap[curKey][i4] ?? lt;
        hardBrk = (Math.abs(dt) > 1.85 * atr[t] && (dt * d1 < 0 || dt * d2 < 0)) || (Math.abs(dt) > 1.15 * atr[t] && Math.abs(d1) > 1.05 * atr[t - 1] && dt * d1 > 0 && dt * (cs[i4] - l4) < 0);
      }
    } else if (curKey === 'box' && causalBox[t]) {
      const [bHi, , bLo] = causalBox[t]; hardBrk = cs[t] > bHi + 1.15 * atr[t] || cs[t] < bLo - 1.15 * atr[t];
    } else if (curKey === 'channel' && causalChan[t]) {
      hardBrk = cs[t] > causalChan[t].upProj + 1.15 * atr[t] || cs[t] < causalChan[t].dnProj - 1.15 * atr[t];
    } else if (curKey === 'boll20' && t >= 1 && bollUp[t - 1] != null && bollDn[t - 1] != null) {
      hardBrk = cs[t] > bollUp[t - 1] + 1.15 * atr[t - 1] || cs[t] < bollDn[t - 1] - 1.15 * atr[t - 1];
    }
    let rReg = reg, rKey = key, rLbl = lbl, rFam = fam, rSc = sc;
    if (hardBrk && (curKey === 'box' || curKey === 'channel' || curKey === 'boll20') && rKey === curKey) {
      const alt = ranked.find((r) => r.key !== curKey && r.rawScore >= NOISY_FLOOR);
      if (alt) { rReg = alt.regime; rKey = alt.key; rLbl = alt.label; rFam = alt.family; rSc = alt.rawScore; }
      else { rReg = 'NOISY'; rKey = 'noisy'; rLbl = '杂波散乱'; rFam = 'NONE'; rSc = ranked[0]?.rawScore ?? 0; }
    }
    const noisyFade = curKey !== 'noisy' && incNow < NOISY_FLOOR - 4.5 && rReg === 'NOISY';
    if (rKey === curKey) { curReg = rReg; curLbl = rLbl; curFam = rFam; curSc = rSc; streakKey = ''; streakCnt = 0; }
    else if (hardBrk || noisyFade || rSc >= incNow + HYST_MARGIN || (curKey === 'noisy' && rSc >= NOISY_FLOOR + 3.0)) {
      if (streakKey === rKey) streakCnt += 1; else { streakKey = rKey; streakCnt = 1; }
      const needN = hardBrk ? 1 : (noisyFade ? 3 : HYST_STREAK);
      if (streakCnt >= needN) { curReg = rReg; curKey = rKey; curLbl = rLbl; curFam = rFam; curSc = rSc; streakKey = ''; streakCnt = 0; if (t >= swCut) switches60 += 1; }
    } else { curSc = incNow; streakKey = ''; streakCnt = 0; }
    barWinner[t] = [curReg, curKey, curLbl, curFam];
  }

  const mapRaw = (arr) => { const out = new Array(rawLen).fill(null); for (let i = 0; i < n; i += 1) out[bars[i].rawIdx] = arr[i]; return out; };
  const dynNorm = new Array(n).fill(null), segments = [];
  let segS = -1, segM = null;
  const flushSeg = (s0, s1, meta) => {
    const [rg, ky, lbt, fm] = meta; if (ky === 'noisy' || s1 < s0) return;
    const vals = new Array(n).fill(null), loK = segments.length ? Math.max(walkStart, s0 - 1) : s0;
    for (let k = loK; k <= s1; k += 1) { const v = k >= s0 ? lineValAt(ky, k) : dynNorm[k]; vals[k] = v != null ? roundN(v, dec) : null; }
    const ve = lineValAt(ky, s1), vb = lineValAt(ky, s0);
    const sd = (rg === 'BOX_RANGE' || rg === 'NOISY') ? 'neutral' : ((ve != null && cs[s1] >= ve && (vb == null || ve >= vb * 0.997)) ? 'bull' : ((ve != null && cs[s1] < ve) ? 'bear' : 'bull'));
    segments.push({ from: bars[s0].rawIdx, to: bars[s1].rawIdx, regime: rg, key: ky, label: lbt, family: fm, dir: sd, values: mapRaw(vals) });
  };
  for (let i = walkStart; i < n; i += 1) {
    const meta = barWinner[i], v = lineValAt(meta[1], i); dynNorm[i] = v != null ? roundN(v, dec) : null;
    if (!segM) { segS = i; segM = meta; } else if (meta[1] !== segM[1]) { flushSeg(segS, i - 1, segM); segS = i; segM = meta; }
  }
  if (segM && segS >= 0) flushSeg(segS, n - 1, segM);

  const lastI = n - 1, lastC = cs[lastI], lastAtr = atr[lastI], primVal = lineValAt(curKey, lastI);
  let direction = 'neutral';
  if (curReg === 'SLOPE_CHANNEL' && causalChan[lastI]) direction = causalChan[lastI].slope >= 0 ? 'bull' : 'bear';
  else if ((curReg === 'TREND_MA' || curReg === 'BOLL_BAND') && primVal != null) {
    const pv3 = lineValAt(curKey, Math.max(0, lastI - 3));
    direction = (lastC >= primVal && (pv3 == null || primVal >= pv3 * 0.998)) ? 'bull' : (lastC < primVal ? 'bear' : 'neutral');
  }

  let envelope = null;
  if (curReg === 'BOX_RANGE') {
    const b0 = Math.max(0, lastI - BOX_WIN);
    const [bHi, bMid, bLo] = causalBox[lastI] || (() => { const hi = quantileSorted(hs.slice(b0, lastI).sort(numSort), 0.90), lo = quantileSorted(ls.slice(b0, lastI).sort(numSort), 0.10); return [hi, 0.5 * (hi + lo), lo]; })();
    const up = cs.map((_, k) => (k >= b0 ? roundN(bHi, dec) : null)), md = cs.map((_, k) => (k >= b0 ? roundN(bMid, dec) : null)), dn = cs.map((_, k) => (k >= b0 ? roundN(bLo, dec) : null));
    envelope = { kind: 'box', startIdx: bars[b0].rawIdx, endIdx: bars[lastI].rawIdx, upper: mapRaw(up), mid: mapRaw(md), lower: mapRaw(dn), upperPrice: roundN(bHi, dec), midPrice: roundN(bMid, dec), lowerPrice: roundN(bLo, dec), widthPct: roundN(((bHi - bLo) / Math.max(1e-6, bMid)) * 100, 2), slopePctPerBar: 0, r2: 0 };
  } else if (curReg === 'SLOPE_CHANNEL') {
    const c0 = Math.max(0, lastI - CHAN_WIN), fit = causalChan[lastI] || fitLogChannel(logC, logH, logL, c0, lastI);
    if (fit) {
      const up = new Array(n).fill(null), md = new Array(n).fill(null), dn = new Array(n).fill(null);
      for (let j = 0; j < n - c0; j += 1) { const ly = fit.ym + fit.slope * (j - fit.xm); md[c0 + j] = roundN(Math.exp(ly), dec); up[c0 + j] = roundN(Math.exp(ly + fit.upOff), dec); dn[c0 + j] = roundN(Math.exp(ly + fit.dnOff), dec); }
      envelope = { kind: 'channel', startIdx: bars[c0].rawIdx, endIdx: bars[lastI].rawIdx, upper: mapRaw(up), mid: mapRaw(md), lower: mapRaw(dn), upperPrice: up[lastI], midPrice: md[lastI], lowerPrice: dn[lastI], widthPct: roundN(fit.widthPct * 100, 2), slopePctPerBar: roundN(fit.slope * 100, 3), r2: roundN(fit.r2, 3) };
    }
  } else if (curReg === 'BOLL_BAND' && bollUp[lastI] != null && m20[lastI] != null) {
    const b0 = Math.max(19, n - lb), buL = bollUp[lastI], mdL = m20[lastI], bdL = bollDn[lastI];
    const up = cs.map((_, k) => (k >= b0 && bollUp[k] != null ? roundN(bollUp[k], dec) : null)), md = cs.map((_, k) => (k >= b0 && m20[k] != null ? roundN(m20[k], dec) : null)), dn = cs.map((_, k) => (k >= b0 && bollDn[k] != null ? roundN(bollDn[k], dec) : null));
    envelope = { kind: 'boll', startIdx: bars[b0].rawIdx, endIdx: bars[lastI].rawIdx, upper: mapRaw(up), mid: mapRaw(md), lower: mapRaw(dn), upperPrice: roundN(buL, dec), midPrice: roundN(mdL, dec), lowerPrice: roundN(bdL, dec), widthPct: roundN(((buL - bdL) / Math.max(1e-6, mdL)) * 100, 2), slopePctPerBar: 0, r2: 0 };
  }

  const evPool = maEvents[curKey] || (curKey === 'box' ? boxEvs : (curKey === 'channel' ? chanEvs : (curKey === 'boll20' ? bollEvs : [])));
  const winEvs = evPool.filter((e) => e[0] >= Math.max(0, lastI - lb) && e[0] <= lastI - K && e[1] === 1), winTotal = winEvs.length;
  const anchors = winEvs.slice(-6).map((e, idx) => ({ i: bars[e[0]].rawIdx, t: bars[e[0]].t, kind: e[2], price: roundN(e[3], dec), linePrice: roundN(e[4], dec), ord: idx + 1 }));

  const biasPct = (primVal && primVal > 0) ? ((lastC - primVal) / primVal) * 100 : 0;
  const effPerOf = (kId) => (kId === 'sys_white' ? 18 : (candMeta[kId]?.[2] ?? 0)), curEffPer = effPerOf(curKey);
  const overext = Boolean(curReg === 'TREND_MA' && primVal != null && curEffPer >= 10 && Math.abs(lastC - primVal) > Math.max(2.6 * lastAtr, 0.11 * primVal));
  let tactical = null;
  if (overext && primVal != null) {
    const fc = lastRanked.find((r) => FAST_TRAIL_KEYS.has(r.key) && effPerOf(r.key) < curEffPer && smap[r.key][lastI] != null && ((lastC > primVal && primVal < smap[r.key][lastI] && smap[r.key][lastI] <= lastC * 1.02) || (lastC < primVal && lastC * 0.98 <= smap[r.key][lastI] && smap[r.key][lastI] < primVal)));
    if (fc) {
      const fv = smap[fc.key][lastI], ts0 = Math.max(0, n - 30);
      tactical = { key: fc.key, label: fc.label, price: roundN(fv, dec), distPct: roundN(((lastC - fv) / fv) * 100, 2), values: mapRaw(cs.map((_, k) => (k >= ts0 && smap[fc.key][k] != null ? roundN(smap[fc.key][k], dec) : null))) };
    }
  }

  let levels = null;
  if ((curReg === 'BOX_RANGE' || curReg === 'SLOPE_CHANNEL' || curReg === 'BOLL_BAND') && envelope) {
    const { upperPrice: upP, midPrice: mdP, lowerPrice: dnP } = envelope, defP = roundN(direction !== 'bear' ? (dnP - 0.55 * lastAtr) : (upP + 0.55 * lastAtr), dec);
    const tu = curReg === 'BOX_RANGE' ? '箱顶' : (curReg === 'SLOPE_CHANNEL' ? '通道上轨' : '布林上轨'), td = curReg === 'BOX_RANGE' ? '箱底' : (curReg === 'SLOPE_CHANNEL' ? '通道下轨' : '布林下轨');
    levels = { primaryPrice: mdP, primaryLabel: curLbl, distPct: mdP ? roundN(((lastC - mdP) / mdP) * 100, 2) : 0, upperPrice: upP, upperLabel: tu, lowerPrice: dnP, lowerLabel: td, defensePrice: defP, defenseLabel: direction !== 'bear' ? '破轨防守' : '反抽止损' };
  } else if (curReg === 'TREND_MA' && primVal != null) {
    const pv = roundN(primVal, dec), isSup = lastC >= primVal, defP = roundN(isSup ? (primVal - 0.85 * lastAtr) : (primVal + 0.85 * lastAtr), dec);
    levels = { primaryPrice: pv, primaryLabel: curLbl, distPct: roundN(biasPct, 2), upperPrice: (!isSup && tactical) ? tactical.price : (isSup ? null : pv), upperLabel: isSup ? '' : `${curLbl}压制`, lowerPrice: isSup ? pv : null, lowerLabel: isSup ? `${curLbl}支撑` : '', defensePrice: defP, defenseLabel: isSup ? '破线防守' : '突破反转' };
  }

  const fSc = curReg !== 'NOISY' ? roundN(curSc, 1) : roundN(lastRanked[0]?.rawScore ?? 0, 1), fScInt = roundN(fSc, 0);
  const conf = curReg === 'NOISY' ? 'none' : (fSc >= 68 ? 'high' : (fSc >= 56 ? 'medium' : 'low'));
  const topCands = lastRanked.slice(0, 5).map(({ rawScore: _rs, ...rest }) => rest);

  let verdict = '';
  if (curReg === 'NOISY') verdict = `近期均线穿轴频繁或无有效回踩应验（最高契合 ${fScInt}/100），属股性散乱期，宜少动等结构收敛。`;
  else if (curReg === 'BOX_RANGE' && envelope) verdict = `识别为水平箱体骨性（契合 ${fScInt}/100，箱宽 ${envelope.widthPct.toFixed(1)}%）：箱底 ${envelope.lowerPrice} 低吸、箱顶 ${envelope.upperPrice} 防受阻，禁按单均线追涨杀跌。`;
  else if (curReg === 'SLOPE_CHANNEL' && envelope) verdict = `沿${curLbl}平行往返（契合 ${fScInt}/100，R²=${envelope.r2.toFixed(2)}）：上轨 ${envelope.upperPrice} 防回落，下轨 ${envelope.lowerPrice} 看承接。`;
  else if (curReg === 'BOLL_BAND' && envelope) verdict = `受布林波动带主导（契合 ${fScInt}/100，带宽 ${envelope.widthPct.toFixed(1)}%）：中轨 ${envelope.midPrice} 定强弱，上下轨（${envelope.upperPrice}/${envelope.lowerPrice}）看收放。`;
  else {
    const b1 = roundN(biasPct, 1), act = (overext && tactical) ? `现价偏离主线 ${biasPct >= 0 ? '+' : ''}${b1.toFixed(1)}% 乖离偏热，短线改盯 ${tactical.label}(${tactical.price}) 护航勿追高`
      : ((levels && lastC >= (primVal || 0)) ? `现价依托 ${curLbl}(${levels.primaryPrice}) 上方运行，回踩不破 ${levels.defensePrice} 按线上持有`
      : `现价受制于 ${curLbl}(${levels ? levels.primaryPrice : '—'}) 下方，未突破 ${levels ? levels.defensePrice : '—'} 前防反抽受阻`);
    verdict = `识别为「${FAMILY_CN[curFam] || ''}·${curLbl}」操盘骨性（契合 ${fScInt}/100，实证应验 ${winTotal} 次）：${act}。`;
  }

  return {
    available: true, code, period, mode: normMode, regime: curReg, regimeCn: REGIME_CN[curReg] || curReg,
    family: curReg !== 'NOISY' ? curFam : 'NONE', familyCn: FAMILY_CN[curReg !== 'NOISY' ? curFam : 'NONE'] || '',
    winnerKey: curKey, winnerLabel: curReg !== 'NOISY' ? curLbl : '杂波散乱', score: fSc, confidence: conf, direction,
    dynamicLine: mapRaw(dynNorm), segments, tactical, envelope, anchors, levels, candidates: topCands,
    stats: { validBars: n, winCount: winTotal, er30: roundN(lastEr, 3), atrPct: roundN((lastAtr / lastC) * 100, 2), switchCount60: switches60, overextended: overext, biasPct: roundN(biasPct, 2) },
    verdict,
  };
}

export function summarizeSkeletonHud(sk, idx, len) {
  if (!sk) return null;
  const i = (idx == null || idx < 0 || idx >= len) ? (len - 1) : idx, isHist = i < len - 1;
  if (isHist) {
    const segAt = (sk.segments || []).find((s) => i >= s.from && i <= s.to);
    if (segAt) {
      return {
        regime: segAt.regime, regimeCn: REGIME_CN[segAt.regime] || segAt.regime, family: segAt.family, label: segAt.label,
        score: null, val: Number.isFinite(sk.dynamicLine?.[i]) ? sk.dynamicLine[i] : null,
        defensePrice: null, tacticalLabel: '', tacticalPrice: null, upperPrice: null, lowerPrice: null, isHist: true,
      };
    }
    const firstValid = (sk.dynamicLine || []).findIndex((v) => Number.isFinite(v));
    const isWarm = !sk.available || i < MIN_VALID_BARS - 1 || (firstValid > 0 && i < firstValid && !(sk.segments || []).length);
    return {
      regime: isWarm ? 'INSUFFICIENT' : 'NOISY', regimeCn: isWarm ? '预热期' : REGIME_CN.NOISY, family: 'NONE',
      label: isWarm ? '预热期' : '杂波散乱', score: null, val: null,
      defensePrice: null, tacticalLabel: '', tacticalPrice: null, upperPrice: null, lowerPrice: null, isHist: true,
    };
  }
  const valAt = Number.isFinite(sk.dynamicLine?.[i]) ? sk.dynamicLine[i] : (sk.levels?.primaryPrice ?? null);
  return {
    regime: sk.regime, regimeCn: sk.regimeCn, family: sk.family, label: sk.winnerLabel,
    score: sk.score, val: valAt, defensePrice: sk.levels?.defensePrice ?? null,
    tacticalLabel: sk.tactical ? sk.tactical.label : '', tacticalPrice: sk.tactical ? sk.tactical.price : null,
    upperPrice: sk.envelope ? sk.envelope.upperPrice : null, lowerPrice: sk.envelope ? sk.envelope.lowerPrice : null,
    isHist: false,
  };
}
