/** K线 v2「历史买点复盘主图指标」纯函数引擎（100% 同构 tools/selection_public_core.py + B1 Episode 归并状态机，零 DOM、零裸色）。 */
import { d8Of, fmtPct } from './theme.js?v=0.9.80';

export const HORIZONS = Object.freeze([5, 10, 20]);
const SAFE_ON_NEVER_DUMP = true;
const isNum = (x) => typeof x === 'number' && Number.isFinite(x);
const gt = (a, b) => isNum(a) && isNum(b) && a > b, gte = (a, b) => isNum(a) && isNum(b) && a >= b;
const lt = (a, b) => isNum(a) && isNum(b) && a < b, lte = (a, b) => isNum(a) && isNum(b) && a <= b;
const eq = (a, b) => isNum(a) && a === b, mul = (a, b) => (isNum(a) ? a * b : NaN);
const divNan = (a, b, scale) => ((isNum(a) && isNum(b) && b !== 0) ? (a / b) * scale : NaN);
const REF = (x, k) => (k > 0 ? [...new Array(Math.min(k, x.length)).fill(NaN), ...x.slice(0, x.length - k)] : x.slice());

function rollSumCnt(x, n, asMean) {
  const out = new Array(x.length).fill(NaN); let s = 0, cnt = 0;
  for (let i = 0; i < x.length; i += 1) {
    if (isNum(x[i])) { s += x[i]; cnt += 1; }
    if (i >= n && isNum(x[i - n])) { s -= x[i - n]; cnt -= 1; }
    if (i >= n - 1 && (!asMean || cnt > 0)) out[i] = asMean ? (s / cnt) : s;
  }
  return out;
}
const MA = (x, n) => rollSumCnt(x, n, true);

function ewm(x, alpha) {
  const out = new Array(x.length).fill(NaN), beta = 1 - alpha; let y = NaN;
  for (let i = 0; i < x.length; i += 1) {
    if (isNum(x[i])) { y = !isNum(y) ? x[i] : (alpha * x[i] + beta * y); out[i] = y; }
  }
  return out;
}
const EMA = (x, n) => ewm(x, 2 / (n + 1)), SMA = (x, n, m) => ewm(x, m / n);

function extremaDq(x, n, isMax) {
  const out = new Array(x.length).fill(NaN);
  if (n <= 0) {
    let cur = NaN;
    for (let i = 0; i < x.length; i += 1) {
      if (isNum(x[i]) && (!isNum(cur) || (isMax ? x[i] > cur : x[i] < cur))) cur = x[i];
      out[i] = cur;
    }
    return out;
  }
  const dq = []; let head = 0;
  for (let i = 0; i < x.length; i += 1) {
    while (head < dq.length && dq[head][0] < i - n + 1) head += 1;
    const v = x[i];
    if (isNum(v)) {
      while (dq.length > head && (isMax ? dq[dq.length - 1][1] <= v : dq[dq.length - 1][1] >= v)) dq.pop();
      dq.push([i, v]);
    }
    if (head < dq.length) out[i] = dq[head][1];
  }
  return out;
}
const HHV = (x, n) => extremaDq(x, n, true), LLV = (x, n) => extremaDq(x, n, false);

function CROSS(a, b) {
  if (!a.length) return [];
  const out = new Array(a.length).fill(false);
  for (let i = 1; i < a.length; i += 1) out[i] = isNum(a[i]) && isNum(b[i]) && isNum(a[i - 1]) && isNum(b[i - 1]) && a[i] > b[i] && a[i - 1] <= b[i - 1];
  return out;
}
function COUNT(cond, n) {
  const out = new Array(cond.length).fill(0); let s = 0;
  for (let i = 0; i < cond.length; i += 1) { s += (cond[i] ? 1 : 0) - (i >= n && cond[i - n] ? 1 : 0); out[i] = s; }
  return out;
}
function BARSLAST(cond) {
  const out = new Array(cond.length).fill(NaN); let last = -1;
  for (let i = 0; i < cond.length; i += 1) { if (cond[i]) last = i; if (last >= 0) out[i] = i - last; }
  return out;
}
function VALUEWHEN(cond, x) {
  const out = new Array(cond.length).fill(NaN); let val = NaN;
  for (let i = 0; i < cond.length; i += 1) { if (cond[i] && isNum(x[i])) val = x[i]; out[i] = val; }
  return out;
}
function ltLine(c) {
  const m14 = MA(c, 14), m28 = MA(c, 28), m57 = MA(c, 57), m114 = MA(c, 114);
  return c.map((_, i) => ((isNum(m14[i]) && isNum(m28[i]) && isNum(m57[i]) && isNum(m114[i])) ? (m14[i] + m28[i] + m57[i] + m114[i]) / 4 : NaN));
}
function ltFlipCount(lt, tol = 1) {
  const lt1 = REF(lt, 1);
  const d = lt.map((v, i) => (!(i + 1 > 114 && isNum(lt1[i])) ? 1 : ((tol < 1 ? v >= lt1[i] * tol : v > lt1[i]) ? 1 : -1)));
  const d1 = REF(d, 1);
  return COUNT(lt.map((_, i) => (isNum(d1[i]) ? d[i] !== d1[i] : false)), 30);
}

export function baseVars(o, h, l, c, v) {
  const { REF_C, C_DIFF, HHV_H9, LLV_L9 } = { REF_C: REF(c, 1), C_DIFF: c.map((ci, i) => (i > 0 && isNum(c[i - 1]) ? ci - c[i - 1] : NaN)), HHV_H9: HHV(h, 9), LLV_L9: LLV(l, 9) };
  const RSV = c.map((ci, i) => divNan(ci - LLV_L9[i], isNum(HHV_H9[i]) ? (HHV_H9[i] - LLV_L9[i] + 0.001) : NaN, 100)), K = SMA(RSV, 3, 1), D = SMA(K, 3, 1);
  return { REF_C, C_DIFF, CHG_D: C_DIFF.map((d, i) => divNan(d, REF_C[i], 100)), AMP_D: c.map((_, i) => divNan(h[i] - l[i], REF_C[i], 100)), BODY_D: c.map((_, i) => divNan(o[i] - c[i], REF_C[i], 100)), VM3: MA(v, 3), VM5: MA(v, 5), VM10: MA(v, 10), ST_T1: EMA(EMA(c, 10), 10), LT_T1: ltLine(c), RSV, K, D, J: K.map((ki, i) => (isNum(ki) ? 3 * ki - 2 * D[i] : NaN)) };
}

export function computeBrickSeries(h, l, c) {
  const n = c.length; if (!n) return [];
  const HHV_H4 = HHV(h, 4), LLV_L4 = LLV(l, 4);
  const HL4 = c.map((_, i) => ((isNum(HHV_H4[i]) && isNum(LLV_L4[i])) ? (HHV_H4[i] - LLV_L4[i] + 0.001) : NaN));
  const VAR2A = SMA(c.map((ci, i) => divNan(HHV_H4[i] - ci, HL4[i], 100) - 90), 4, 1);
  const VAR5A = SMA(SMA(c.map((ci, i) => divNan(ci - LLV_L4[i], HL4[i], 100)), 6, 1), 6, 1);
  return VAR5A.map((v5, i) => ((isNum(v5) && isNum(VAR2A[i]) && (v5 - VAR2A[i]) > 4) ? ((v5 - VAR2A[i]) - 4) : 0));
}

export function computeB1(o, h, l, c, v, B, brickSeries = null) {
  const n = c.length, { REF_C, CHG_D, AMP_D, BODY_D, VM3, VM5, VM10, ST_T1, LT_T1, J, C_DIFF } = B;
  const BRICK = Array.isArray(brickSeries) ? brickSeries.slice() : computeBrickSeries(h, l, c);
  const BRICK_1 = REF(BRICK, 1), BRICK_2 = REF(BRICK, 2);
  const RED_1ST = c.map((_, i) => ((isNum(BRICK_1[i]) && isNum(BRICK_2[i])) ? ((BRICK_1[i] <= 0 || BRICK_2[i] >= BRICK_1[i]) && BRICK[i] > BRICK_1[i]) : false));
  const CROSS_ST_LT = CROSS(ST_T1, LT_T1), CROSS_LT_ST = CROSS(LT_T1, ST_T1), C_DAYS = BARSLAST(CROSS_ST_LT);
  const WAIVER = c.map((_, i) => (isNum(C_DAYS[i]) && C_DAYS[i] >= 0 && C_DAYS[i] <= 30 && gt(ST_T1[i], LT_T1[i])) || gt(ST_T1[i], LT_T1[i] * 1.03));
  const flips30 = ltFlipCount(LT_T1, 1), LT_FILTER = flips30.map((c30, i) => (c30 <= 2) || WAIVER[i]);
  const HHV_H20 = HHV(h, 20), LLV_L20 = LLV(l, 20);
  const BAD_DUMP = c.map((_, i) => (gt(BODY_D[i], 6) || gt(-CHG_D[i], 5.5)) && (gt(v[i], VM5[i] * 1.3) || gt(v[i], VM10[i] * 1.5)) && gt(divNan(HHV_H20[i] - LLV_L20[i], LLV_L20[i], 100), 15));
  const DUMP_DAY = BARSLAST(BAD_DUMP), CNT_BD10 = COUNT(BAD_DUMP, 10);
  const COOL_OFF = CNT_BD10.map((c10) => (c10 >= 2 ? 10 : 5)), DUMP_NEVER = SAFE_ON_NEVER_DUMP ? 1e6 : NaN;
  const DDAY = DUMP_DAY.map((d) => (isNum(d) ? d : DUMP_NEVER)), M5 = MA(c, 5), M5_1 = REF(M5, 1);
  const SAFE_MODE = c.map((_, i) => (DDAY[i] >= COOL_OFF[i]) && ((DDAY[i] >= COOL_OFF[i] && DDAY[i] <= 15)
    ? (lte(AMP_D[i], 10) && CHG_D[i] >= -4 && CHG_D[i] <= 4 && (gt(c[i], M5[i]) || gte(M5[i], M5_1[i]) || (isNum(M5[i]) && M5[i] !== 0 && (Math.abs(c[i] - M5[i]) / M5[i]) * 100 < 1.5)))
    : true));
  const SW_H = HHV(h, 30), SW_L = LLV(l, 30);
  const SW_UP = c.map((_, i) => divNan(SW_H[i] - SW_L[i], SW_L[i], 100)), CUR_DD = c.map((_, i) => divNan(SW_H[i] - l[i], SW_H[i], 100));
  const FLAT_Z = c.map((_, i) => gt(SW_UP[i], 40) && lt(divNan(CUR_DD[i], SW_UP[i] + 0.001, 1), 0.35)), V_SHRINK = c.map((_, i) => lt(VM3[i], VM10[i]));
  const ENV_OK = c.map((_, i) => gt(ST_T1[i], LT_T1[i]) && gte(c[i], LT_T1[i] * 0.95) && gt(CHG_D[i], -3) && SAFE_MODE[i] && V_SHRINK[i] && (FLAT_Z[i] || (lte(SW_UP[i], 40) && lt(CUR_DD[i], 20))) && LT_FILTER[i]);
  const LLV_V10 = LLV(v, 10), PHYS_OK = c.map((_, i) => (lte(v[i], LLV_V10[i] * 1.1) && lt(Math.abs(BODY_D[i]), 3.7)) || V_SHRINK[i]);
  const SMA_POS = SMA(C_DIFF.map((cd) => (cd > 0 ? cd : 0)), 6, 1), SMA_ABS = SMA(C_DIFF.map((cd) => (isNum(cd) ? Math.abs(cd) : NaN)), 6, 1);
  const RSI6 = c.map((_, i) => divNan(SMA_POS[i], SMA_ABS[i], 100)), RSI6_1 = REF(RSI6, 1), LLV_J8 = LLV(J, 8);
  const J_HIS = c.map((_, i) => lt(LLV_J8[i], FLAT_Z[i] ? 30 : 22)), J_CUR = c.map((_, i) => lt(J[i], FLAT_Z[i] ? 35 : 30));
  const B1_Y = c.map((_, i) => Boolean(ENV_OK[i] && lt(J[i], 16) && gt(RSI6[i], RSI6_1[i]) && c[i] > o[i] && lte(CHG_D[i], 4)));
  const B1_W = c.map((_, i) => Boolean(ENV_OK[i] && lt(J[i], 16) && PHYS_OK[i] && !B1_Y[i] && lte(CHG_D[i], 4)));
  const JC_P2 = VALUEWHEN(CROSS_ST_LT, c), MAX_P2 = new Array(n).fill(NaN); let run = null;
  for (let i = 0; i < n; i += 1) { run = CROSS_ST_LT[i] ? h[i] : ((run !== null && isNum(h[i])) ? Math.max(run, h[i]) : run); if (run !== null) MAX_P2[i] = run; }
  const V_1 = REF(v, 1), DOUBLE_V = c.map((_, i) => (gte(v[i], mul(V_1[i], 1.9)) || gte(v[i], mul(VM5[i], 2))) && c[i] > o[i]);
  const BL_V2 = VALUEWHEN(DOUBLE_V, v), YIN_L2 = c.map((_, i) => (c[i] < o[i]) || (c[i] < REF_C[i]));
  const CNT_CROSS60 = COUNT(c.map((_, i) => CROSS_ST_LT[i] || CROSS_LT_ST[i]), 60), CNT_DV30 = COUNT(DOUBLE_V, 30);
  const CNT_YIN_BL10 = COUNT(c.map((_, i) => YIN_L2[i] && isNum(BL_V2[i]) && gte(v[i], BL_V2[i])), 10);
  const CNT_YIN_VOL10 = COUNT(c.map((_, i) => YIN_L2[i] && gt(v[i], mul(VM10[i], 1.2))), 10);
  const ACCUM_BASE = c.map((_, i) => gt(ST_T1[i], LT_T1[i]) && lte(CNT_CROSS60[i], 3) && lt(divNan(c[i] - JC_P2[i], JC_P2[i], 100), 40) && lt(divNan(MAX_P2[i] - c[i], MAX_P2[i], 100), 22) && gt(c[i], LT_T1[i] * 0.95) && lt(c[i], LT_T1[i] * 1.15) && gte(CNT_DV30[i], 2) && eq(CNT_YIN_BL10[i], 0) && lt(CNT_YIN_VOL10[i], 2) && V_SHRINK[i] && lt(J[i], 16) && SAFE_MODE[i] && lte(CHG_D[i], 4));
  const CNT_ACC15 = COUNT(REF(ACCUM_BASE, 1).map((x) => x === true), 15), J_1 = REF(J, 1);
  const B1_Q = c.map((_, i) => Boolean(ACCUM_BASE[i] && !B1_Y[i] && !B1_W[i] && !(gt(CNT_ACC15[i], 0) && gt(J[i], J_1[i]))));
  const TOP_RES = c.map((_, i) => Boolean(ENV_OK[i] && RED_1ST[i] && J_CUR[i] && J_HIS[i] && ((gt(RSI6[i], RSI6_1[i]) && c[i] > o[i]) || PHYS_OK[i]) && lte(CHG_D[i], 4)));
  return { B1_Y, B1_W, B1_Q, TOP_RES };
}

export function computeB234(o, h, l, c, v, B) {
  const n = c.length, PCT = B.CHG_D, J_V = B.J, REF_C = B.REF_C, ST_L = B.ST_T1, LT_R = B.LT_T1;
  const J_V_1 = REF(J_V, 1), J_V_2 = REF(J_V, 2), PT_1 = REF(PCT, 1), V_1 = REF(v, 1);
  const J_UP = c.map((_, i) => gt(J_V[i], J_V_1[i])), UP_DAYS = BARSLAST(c.map((_, i) => J_UP[i] && lte(J_V_1[i], J_V_2[i])));
  const SHAKE = c.map((_, i) => lt(Math.abs(PCT[i]), 5.05)), PRE_OK = c.map((_, i) => lt(PT_1[i], 3.7) && lt(J_V_1[i], 39));
  const K_SHAPE = c.map((_, i) => lte(h[i] - Math.max(c[i], o[i]), isNum(REF_C[i]) ? (c[i] - Math.min(o[i], REF_C[i])) : NaN) && c[i] > REF_C[i]);
  const IS_NEW = c.map((_, i) => i < 114), C_DAYS = BARSLAST(CROSS(ST_L, LT_R)), FLIP_C = ltFlipCount(LT_R, 0.9999);
  const TR_OK = c.map((_, i) => IS_NEW[i] || (isNum(C_DAYS[i]) && C_DAYS[i] >= 0 && C_DAYS[i] <= 30 && gt(ST_L[i], LT_R[i])) || gt(ST_L[i], LT_R[i] * 1.03) || (gt(ST_L[i], LT_R[i]) && gt(c[i], LT_R[i]) && lte(FLIP_C[i], 2) && gte(c[i], LT_R[i] * 0.95)));
  const ABOVE_LT = c.map((_, i) => (IS_NEW[i] ? true : gt(c[i], LT_R[i])));
  const RAW_B2 = c.map((_, i) => gte(PCT[i], 3.7) && gt(v[i], V_1[i]) && K_SHAPE[i] && PRE_OK[i] && J_UP[i] && TR_OK[i] && ABOVE_LT[i]);
  const B2 = c.map((_, i) => {
    if (!RAW_B2[i] || !isNum(UP_DAYS[i])) return false;
    let cnt = 0;
    for (let k = Math.max(0, i - Math.trunc(UP_DAYS[i])); k <= i; k += 1) if (RAW_B2[k]) cnt += 1;
    return cnt === 1;
  });
  const B2_1 = REF(B2, 1);
  const B3 = c.map((_, i) => Boolean(B2_1[i] === true && SHAKE[i] && lte(v[i], V_1[i] * 0.9) && J_UP[i] && TR_OK[i] && ABOVE_LT[i]));
  const B4 = c.map((_, i) => Boolean(B2_1[i] === true && SHAKE[i] && gt(v[i], V_1[i] * 0.9) && lte(v[i], V_1[i] * 1.3) && J_UP[i] && TR_OK[i] && ABOVE_LT[i]));
  return { B2, B3, B4 };
}
export const base_vars = baseVars, compute_brick_series = computeBrickSeries, compute_b1 = computeB1, compute_b234 = computeB234;

const rdNum = (b, k1, k2) => { const x = b?.[k1] ?? b?.[k2]; if (x === null || x === undefined || x === '' || typeof x === 'boolean') return NaN; const n = Number(x); return Number.isFinite(n) ? n : NaN; };
const barD8 = (b) => d8Of(b?.t8 || b?.t || b?.date || '');
export const isHaltedBar = (b) => { if (!b || typeof b !== 'object') return true; const v = rdNum(b, 'volume', 'v'); return !(isNum(v) && v > 0); };
export function limitUpBoardThr(code) {
  const c = String(code || '').trim().toUpperCase(), d = c.replace(/\D/g, '');
  return (/\.BJ$/.test(c) || /^(4|8|92)/.test(d)) ? 29.3 : (/^(30|68)/.test(d) ? 19.3 : 9.5);
}
export function isOneWordLimitUp(nextBar, prevClose, code = '') {
  if (!nextBar || isHaltedBar(nextBar) || !(isNum(prevClose) && prevClose > 0)) return false;
  const hi = rdNum(nextBar, 'high', 'h'), lo = rdNum(nextBar, 'low', 'l'), cl = rdNum(nextBar, 'close', 'c');
  return isNum(hi) && isNum(lo) && isNum(cl) && Math.abs(hi - lo) <= 1e-6 && ((cl - prevClose) / prevClose) * 100 >= limitUpBoardThr(code);
}
export function extractOhlcv(bars) {
  const arr = Array.isArray(bars) ? bars : [];
  return { o: arr.map((b) => rdNum(b, 'open', 'o')), h: arr.map((b) => rdNum(b, 'high', 'h')), l: arr.map((b) => rdNum(b, 'low', 'l')), c: arr.map((b) => rdNum(b, 'close', 'c')), v: arr.map((b) => rdNum(b, 'volume', 'v')) };
}
export function calcBuySignals(bars) {
  const arr = Array.isArray(bars) ? bars : [];
  if (!arr.length) return { B: {}, b1: { B1_Y: [], B1_W: [], B1_Q: [], TOP_RES: [] }, b234: { B2: [], B3: [], B4: [] } };
  const { o, h, l, c, v } = extractOhlcv(arr), B = baseVars(o, h, l, c, v), brick = computeBrickSeries(h, l, c);
  return { B, b1: computeB1(o, h, l, c, v, B, brick), b234: computeB234(o, h, l, c, v, B) };
}

export function buildBuyEpisodes(bars, sigs = null, opts = {}) {
  const arr = Array.isArray(bars) ? bars : [], n = arr.length;
  if (!n) return { episodes: [], standaloneB2: [] };
  const sg = sigs || calcBuySignals(arr), { l, c } = extractOhlcv(arr), lt = sg.B.LT_T1;
  const b1Y = sg.b1.B1_Y, b1W = sg.b1.B1_W, b2 = sg.b234.B2, rawB1 = arr.map((_, i) => Boolean(b1Y[i] || b1W[i]));
  const maxWatchBars = Math.max(2, Math.trunc(Number(opts.maxWatchBars) || 15)), cooldownBars = opts.cooldownBars !== undefined ? Math.max(0, Math.trunc(Number(opts.cooldownBars))) : 2;
  const episodes = [], standaloneB2 = [];
  let state = 'IDLE', coolUntil = -1, ep = null;
  for (let t = 0; t < n; t += 1) {
    const halted = isHaltedBar(arr[t]);
    if (state === 'COOLDOWN') { if (t > coolUntil || !rawB1[t]) state = 'IDLE'; else continue; }
    if (state === 'WATCHING' && ep) {
      if (!halted && b2[t]) {
        Object.assign(ep, { status: 'CONFIRMED_B2', outcome: 'confirmed_b2', startMarker: 'dot', b2Idx: t, b2Time: arr[t]?.time ?? null, b2D8: barD8(arr[t]), endIdx: t, endBandIdx: t });
        state = cooldownBars > 0 ? 'COOLDOWN' : 'IDLE'; coolUntil = t + cooldownBars; ep = null; continue;
      }
      if (isNum(c[t]) && c[t] < ep.invalidPrice * 0.998) {
        Object.assign(ep, { status: 'FAILED', outcome: 'failed', startMarker: 'failed', failReason: 'breakdown', failIdx: t, failTime: arr[t]?.time ?? null, failD8: barD8(arr[t]), endIdx: t, endBandIdx: t });
        state = cooldownBars > 0 ? 'COOLDOWN' : 'IDLE'; coolUntil = t + cooldownBars; ep = null; continue;
      }
      if (ep.startClose > 0 && isNum(c[t]) && c[t] >= ep.startClose * 1.10) {
        Object.assign(ep, { status: 'ESCAPED', outcome: 'escaped', escapeIdx: t, endIdx: t, endBandIdx: t });
        state = 'IDLE'; ep = null; continue;
      }
      if (t - ep.startIdx >= maxWatchBars) {
        Object.assign(ep, { status: 'FAILED', outcome: 'failed', startMarker: 'failed', failReason: 'timeout', failIdx: t, failTime: arr[t]?.time ?? null, failD8: barD8(arr[t]), endIdx: t, endBandIdx: t });
        state = cooldownBars > 0 ? 'COOLDOWN' : 'IDLE'; coolUntil = t + cooldownBars; ep = null; continue;
      }
      if (isNum(c[t]) && c[t] > ep.peakClose) ep.peakClose = c[t];
      ep.endBandIdx = t;
      if (!halted && rawB1[t]) { ep.rawDays.push(t); ep.lastB1Idx = t; ep.hasY = Boolean(ep.hasY || b1Y[t]); ep.hasW = Boolean(ep.hasW || b1W[t]); }
      continue;
    }
    if (state === 'IDLE' && !halted) {
      if (rawB1[t]) {
        const inv = (isNum(lt[t]) && isNum(l[t])) ? Math.min(l[t], lt[t] * 0.95) : l[t];
        ep = {
          id: episodes.length + 1, startIdx: t, startTime: arr[t]?.time ?? null, startD8: barD8(arr[t]),
          firstKind: b1Y[t] ? 'Y' : 'W', hasY: !!b1Y[t], hasW: !!b1W[t], rawDays: [t], lastB1Idx: t, endBandIdx: t,
          invalidPrice: inv, startClose: c[t], peakClose: c[t], status: 'OPEN', outcome: 'open', startMarker: 'b1_first',
          b2Idx: null, b2Time: null, b2D8: '', failIdx: null, failTime: null, failD8: '', failReason: null, escapeIdx: null, endIdx: null,
        };
        episodes.push(ep); state = 'WATCHING';
      } else if (b2[t]) standaloneB2.push({ origin: 'standalone', b2Idx: t, time: arr[t]?.time ?? null, d8: barD8(arr[t]), close: c[t] });
    }
  }
  return { episodes, standaloneB2 };
}

function evalAnchorForward(bars, idx, code) {
  const n = bars.length, baseC = (idx >= 0 && idx < n) ? rdNum(bars[idx], 'close', 'c') : NaN;
  const blocked = Boolean(idx + 1 < n && isOneWordLimitUp(bars[idx + 1], baseC, code)), forward = {}, haltedExcluded = {};
  for (const h of HORIZONS) {
    if (idx + h >= n) { forward[h] = null; haltedExcluded[h] = false; continue; }
    let hasHalt = false;
    for (let k = idx; k <= idx + h; k += 1) if (isHaltedBar(bars[k])) { hasHalt = true; break; }
    if (hasHalt) { forward[h] = null; haltedExcluded[h] = true; continue; }
    const ec = rdNum(bars[idx + h], 'close', 'c');
    forward[h] = (isNum(baseC) && baseC > 0 && isNum(ec)) ? ((ec - baseC) / baseC) * 100 : null;
    haltedExcluded[h] = false;
  }
  return { forward, haltedExcluded, blocked };
}

export function summarizeEpisodes(episodes, bars, opts = {}) {
  const eps = Array.isArray(episodes) ? episodes : [], arr = Array.isArray(bars) ? bars : [], sbList = Array.isArray(opts.standaloneB2) ? opts.standaloneB2 : [];
  const code = String(opts.code || ''), hz = HORIZONS.includes(Number(opts.horizon)) ? Number(opts.horizon) : 10;
  eps.forEach((ep) => {
    const r = evalAnchorForward(arr, ep.startIdx, code);
    ep.forward = r.forward; ep.haltedExcluded = r.haltedExcluded; ep.limitUpBlocked = r.blocked;
    if (ep.b2Idx != null) { const rb = evalAnchorForward(arr, ep.b2Idx, code); ep.b2Forward = rb.forward; ep.b2HaltedExcluded = rb.haltedExcluded; ep.b2LimitUpBlocked = rb.blocked; }
  });
  sbList.forEach((sb) => { const r = evalAnchorForward(arr, sb.b2Idx, code); sb.forward = r.forward; sb.haltedExcluded = r.haltedExcluded; sb.limitUpBlocked = r.blocked; });
  const mkBucket = (rets) => {
    const count = rets.length, wins = rets.filter((x) => x > 0).length;
    return { count, wins, winRate: count ? (wins / count) * 100 : null, meanRet: count ? rets.reduce((a, b) => a + b, 0) / count : null };
  };
  const byHorizon = {};
  for (const h of HORIZONS) {
    const allR = [], trdR = []; let excluded = 0, limitUpBlocked = 0, pending = 0;
    eps.forEach((ep) => {
      const v = ep.forward?.[h];
      if (v != null) { allR.push(v); if (ep.limitUpBlocked) limitUpBlocked += 1; else trdR.push(v); }
      else if (ep.haltedExcluded?.[h]) excluded += 1;
      else pending += 1;
    });
    byHorizon[h] = { all: mkBucket(allR), tradable: mkBucket(trdR), excluded, limitUpBlocked, pending };
  }
  const cur = byHorizon[hz], adjStr = String(opts.adj ?? 'front').toLowerCase(), isQfq = adjStr === 'front' || adjStr === 'qfq';
  return {
    total: eps.length, confirmedB2: eps.filter((e) => e.outcome === 'confirmed_b2').length,
    failed: eps.filter((e) => e.outcome === 'failed').length,
    failedBreakdown: eps.filter((e) => e.failReason === 'breakdown').length,
    failedTimeout: eps.filter((e) => e.failReason === 'timeout').length,
    open: eps.filter((e) => e.outcome === 'open').length, escaped: eps.filter((e) => e.outcome === 'escaped').length,
    standaloneB2: sbList.length, horizon: hz, isQfq, adjLabel: isQfq ? '前复权' : '非前复权',
    excluded: cur.excluded, limitUpBlocked: cur.limitUpBlocked, pending: cur.pending,
    all: cur.all, tradable: cur.tradable, sufficient: cur.tradable.count >= 5, byHorizon,
  };
}

export function formatBuyReplaySummary(sum, horizonOverride = null) {
  if (!sum || typeof sum !== 'object') return '';
  const hz = HORIZONS.includes(Number(horizonOverride)) ? Number(horizonOverride) : (sum.horizon || 10);
  const b = sum.byHorizon?.[hz] || sum, tr = b.tradable || { count: 0 };
  const perf = tr.count >= 5 ? `T+${hz} 胜率 ${tr.winRate.toFixed(1)}% / 均值 ${fmtPct(tr.meanRet, 2)}` : `T+${hz} 样本不足(${tr.count}/5)`;
  const notes = [!sum.isQfq ? sum.adjLabel : '', b.limitUpBlocked > 0 ? `一字板剔${b.limitUpBlocked}` : '', b.excluded > 0 ? `停牌剔${b.excluded}` : ''].filter(Boolean);
  return `共 ${sum.total} 次机会 · 升级 B2 ${sum.confirmedB2} 次 · 失败 B1✗ ${sum.failed} 次 · ${perf}${notes.length ? `（${notes.join('·')}）` : ''}`;
}

export function calcBuyReplay(bars, opts = {}) {
  const arr = Array.isArray(bars) ? bars : [], period = String(opts.period || 'd').toLowerCase();
  if ((period !== 'd' && period !== 'w') || opts.isTi || opts.isIndex || opts.isMarketIndex || opts.isGlobal || arr.length < 2) {
    return { available: false, reason: 'ineligible', episodes: [], standaloneB2: [], summary: null };
  }
  if (period === 'w' && arr.filter((b) => !isHaltedBar(b)).length < 114) {
    return { available: false, reason: 'warmup', episodes: [], standaloneB2: [], summary: null };
  }
  const sigs = calcBuySignals(arr), built = buildBuyEpisodes(arr, sigs, opts);
  const summary = summarizeEpisodes(built.episodes, arr, { ...opts, standaloneB2: built.standaloneB2 });
  return { available: true, episodes: built.episodes, standaloneB2: built.standaloneB2, summary, signals: sigs };
}
