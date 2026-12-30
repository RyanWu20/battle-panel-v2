/** K线 v2 分时客观共识锚线（09:35 早盘颈线 / 14:45-55 尾盘时钟带）、09:35+ 因果截尾稳态量比与连续核日内浮套算子。 */
import { num, withCanvasAlpha } from './theme.js?v=0.9.80';
import { clamp, strokeLine } from './candle_trend_render.js?v=0.9.80';
import { amtLimitPct, isStockCode } from './store.js?v=0.9.80';
import { aggregateIntradayChips } from './chips_calc.js?v=0.9.80';

export const STEADY_VOL_CAP = 4.5;
export const STEADY_SHRINK_X = 0.65;
export const STEADY_BURST_X = 2.0;

const _STORE_SERIES = new WeakMap();
const parseHM = (t) => { const m = /^(\d{1,2}):(\d{2})/.exec(String(t || '').trim()); return m ? (Number(m[1]) * 60 + Number(m[2])) : null; };
const fillRectA = (ctx, x, y, w, h, col, a) => withCanvasAlpha(ctx, a, () => { ctx.fillStyle = col; ctx.fillRect(x, y, w, h); });
const fmtP = (v) => { const n = num(v); return n == null ? '—' : n.toFixed(n < 5 ? 3 : 2); };
const fmtAmt = (v, isAmt) => {
  const n = num(v); if (n == null) return '';
  if (!isAmt) return `${Math.round(n / 100)}手`;
  return n >= 1e8 ? `${(n / 1e8).toFixed(2)}亿` : (n >= 1e4 ? `${(n / 1e4).toFixed(1)}万` : `${Math.round(n)}`);
};

function causalRobustBase(vals) {
  const n = vals.length; if (!n) return 0;
  const s = vals.slice().sort((a, b) => a - b);
  if (n < 6) { const mid = n >> 1; return (n & 1) ? s[mid] : (s[mid - 1] + s[mid]) * 0.5; }
  const keep = Math.max(1, n - Math.max(1, Math.floor(n * 0.10)));
  let sum = 0; for (let i = 0; i < keep; i += 1) sum += s[i];
  return sum / keep;
}

export function computeSteadyVolSeries(series) {
  const total = Math.max(0, Number(series?.totalSlots) || 0), spd = Math.max(1, Number(series?.slotsPerDay) || total || 241);
  const isAmt = (num(series?.maxAmt) || 0) > 0, src = (isAmt ? series?.amt : series?.vol) || [];
  const base = new Array(total).fill(null), ratio = new Array(total).fill(null), steadyMask = new Array(total).fill(false);
  const days = Math.max(1, Math.ceil(total / spd));
  for (let d = 0; d < days; d += 1) {
    const d0 = d * spd, d1 = Math.min(total, d0 + spd), openVals = [], steadyVals = [];
    for (let k = d0; k < d1; k += 1) {
      const c = num(series?.close?.[k]), v = Math.max(0, num(src[k]) || 0), hm = parseHM(series?.times?.[k]);
      const isSteady = hm == null ? ((k - d0) >= 5) : (hm >= 575);
      steadyMask[k] = isSteady;
      if (c == null) continue;
      if (isSteady) {
        if (v > 0) steadyVals.push(v);
        const b = causalRobustBase(steadyVals) || causalRobustBase(openVals) || v;
        base[k] = b > 0 ? b : null;
      } else {
        if (v > 0) openVals.push(v);
        const b = causalRobustBase(openVals) || v;
        base[k] = b > 0 ? b : null;
      }
      if (base[k] > 0) ratio[k] = v / base[k];
    }
  }
  return { src, isAmt, base, ratio, steadyMask, cap: STEADY_VOL_CAP };
}

export function buildCausalKernelProfile(series, slotIdx, binsCount = 48) {
  if (!series?.ok || series.days > 1 || series.isMulti || series.isPreOpenPlaceholder) return null;
  const end = clamp(slotIdx != null ? Math.floor(Number(slotIdx)) : series.lastIdx, 0, series.totalSlots - 1);
  if (!(end >= 0) || num(series.close?.[end]) == null) return null;
  const curPrice = Number(series.close[end]), pre = num(series.preClose) || curPrice, isAmt = (num(series.maxAmt) || 0) > 0, src = isAmt ? series.amt : series.vol;
  let loP = Infinity, hiP = -Infinity, totW = 0;
  for (let i = 0; i <= end; i += 1) {
    const c = num(series.close[i]); if (!(c > 0)) continue;
    const h = Math.max(c, num(series.high?.[i]) || c), l = Math.min(c, num(series.low?.[i]) > 0 ? Number(series.low[i]) : c);
    if (l < loP) loP = l; if (h > hiP) hiP = h;
    totW += Math.max(0, num(src?.[i]) || 0);
  }
  if (!(loP <= hiP) || !(loP > 0)) return null;
  const pad = Math.max(pre * 0.0012, 0.005), minP = Math.max(0.001, loP - pad), maxP = Math.max(minP + 0.004, hiP + pad);
  const nBins = clamp(Math.floor(binsCount) || 48, 16, 96), step = (maxP - minP) / nBins, mass = new Float64Array(nBins);
  let prevC = pre, sumMass = 0;
  for (let i = 0; i <= end; i += 1) {
    const c = num(series.close[i]); if (!(c > 0)) continue;
    const w = totW > 0 ? Math.max(0, num(src?.[i]) || 0) : 1;
    if (w > 0) {
      const rawLo = Math.min(c, prevC, num(series.low?.[i]) > 0 ? Number(series.low[i]) : c);
      const rawHi = Math.max(c, prevC, num(series.high?.[i]) || c);
      const halfK = Math.max((rawHi - rawLo) * 0.5, pre * 0.0005, step * 0.5), mid = (rawLo + rawHi + c * 2) * 0.25;
      const kLo = mid - halfK, kHi = mid + halfK;
      const b0 = clamp(Math.floor((kLo - minP) / step), 0, nBins - 1), b1 = clamp(Math.floor((kHi - minP) / step), b0, nBins - 1);
      if (b0 === b1) { mass[b0] += w; sumMass += w; }
      else {
        let wSum = 0; const ws = new Float64Array(b1 - b0 + 1);
        for (let b = b0; b <= b1; b += 1) { const bc = minP + (b + 0.5) * step, tw = Math.max(0.08, 1 - Math.abs(bc - mid) / (halfK * 1.15)); ws[b - b0] = tw; wSum += tw; }
        for (let b = b0; b <= b1; b += 1) mass[b] += w * (ws[b - b0] / (wSum || 1));
        sumMass += w;
      }
    }
    prevC = c;
  }
  if (!(sumMass > 0)) return null;
  let above = 0; const buckets = [];
  for (let b = 0; b < nBins; b += 1) {
    const m = mass[b]; if (!(m > 0)) continue;
    const bLo = minP + b * step, bHi = bLo + step, bp = bLo + step * 0.5;
    buckets.push({ p: bp, v: m });
    if (curPrice < bHi) above += m * clamp((bHi - Math.max(curPrice, bLo)) / step, 0, 1);
  }
  const overhangPct = curPrice >= hiP - 1e-5 ? 0 : clamp((above / sumMass) * 100, 0, 100);
  return { overhangPct, curPrice, dayHigh: hiP, dayLow: loP, vp: { buckets } };
}

export function computeUnifiedOverhangPct(series, rawChips, slotIdx) {
  if (!series?.ok || series.days > 1 || series.isMulti || series.isPreOpenPlaceholder) return null;
  const at = clamp(slotIdx != null ? Math.floor(Number(slotIdx)) : series.lastIdx, 0, series.totalSlots - 1);
  const curPrice = at >= 0 ? num(series.close?.[at]) : null;
  if (curPrice > 0 && rawChips && (slotIdx == null || at >= series.lastIdx || rawChips.ticks?.rows?.length > 0)) {
    const agg = aggregateIntradayChips(rawChips, (slotIdx != null && at < series.lastIdx) ? at : null, curPrice);
    if (agg && Number.isFinite(agg.winner)) return clamp((1 - agg.winner) * 100, 0, 100);
  }
  return buildCausalKernelProfile(series, at)?.overhangPct ?? null;
}
export function setStoreIntraSeries(store, series, rawChips) {
  if (store && typeof store === 'object') _STORE_SERIES.set(store, series ? { series, chips: rawChips || null } : null);
}
export function getStoreOverhangAt(store, slotIdx) {
  const rec = (store && typeof store === 'object') ? _STORE_SERIES.get(store) : null;
  return rec?.series ? computeUnifiedOverhangPct(rec.series, rec.chips, slotIdx) : null;
}

export function computeOrbNeckline(series, opts) {
  if (!series?.ok || series.days !== 1 || series.isMulti || series.isPreOpenPlaceholder || !(series.lastIdx >= 0)) return null;
  const o = opts || {}, code = String(o.code || '').trim().toUpperCase(), pre = num(series.preClose);
  let orbHigh = -Infinity, orbLow = Infinity, endSlot = -1, pastOrb = false;
  for (let i = 0; i <= series.lastIdx; i += 1) {
    const c = num(series.close[i]); if (!(c > 0)) continue;
    const hm = parseHM(series.times?.[i]), inOrb = hm == null ? (i <= 5) : (hm >= 570 && hm <= 575);
    if (inOrb) {
      const h = Math.max(c, num(series.high?.[i]) || c), l = Math.min(c, num(series.low?.[i]) > 0 ? Number(series.low[i]) : c);
      if (h > orbHigh) orbHigh = h; if (l < orbLow) orbLow = l;
      endSlot = i;
    } else if (hm == null ? (i > 5) : (hm > 575)) pastOrb = true;
  }
  if (!pastOrb || endSlot < 0 || !(orbHigh > 0)) return null;
  const lastC = num(series.close[series.lastIdx]);
  if (code && isStockCode(code) && pre > 0 && lastC > 0) {
    const zt = Math.round(pre * (1 + amtLimitPct(code)) * 100 + 1e-4) / 100;
    if (lastC >= zt - 0.01) return null;
  }
  return { orbHigh, orbLow, endSlot };
}

export function drawTailClockBand(ctx, layout, series, pal, opts) {
  if (!ctx || !layout || layout.compact || !series?.ok || series.days !== 1 || series.isMulti || series.isPreOpenPlaceholder) return false;
  let s0 = -1, s1 = -1;
  for (let i = 0; i < series.totalSlots; i += 1) {
    const hm = parseHM(series.times?.[i]); if (hm == null) continue;
    if (hm >= 885 && s0 < 0) s0 = i;
    if (hm <= 895) s1 = i;
  }
  if (s0 < 0 || s1 <= s0 || s1 < layout.viewStart || s0 > layout.viewEnd) return false;
  const { mainRect: mr, priceRect: pr } = layout;
  const x0 = clamp(layout.slotToX(s0), mr.x, mr.x + mr.w), x1 = clamp(layout.slotToX(s1), mr.x, mr.x + mr.w), bw = x1 - x0;
  if (!(bw >= 3)) return false;
  ctx.save();
  fillRectA(ctx, x0, pr.y, bw, pr.h, pal.accent, pal.isDark ? 0.052 : 0.038);
  ctx.setLineDash([2, 3]);
  withCanvasAlpha(ctx, 0.22, () => {
    if (s0 >= layout.viewStart) strokeLine(ctx, x0, pr.y, x0, pr.y + pr.h, pal.accent);
    if (s1 <= layout.viewEnd) strokeLine(ctx, x1, pr.y, x1, pr.y + pr.h, pal.accent);
  });
  ctx.setLineDash([]);
  if (bw >= 18 && pr.h >= 84) {
    const atTop = !layout.isZoomed, ty = atTop ? (pr.y + 4) : (pr.y + pr.h - (opts?.showChips ? 26 : 4));
    withCanvasAlpha(ctx, pal.isDark ? 0.62 : 0.72, () => {
      ctx.font = '11px sans-serif'; ctx.fillStyle = pal.accent; ctx.textAlign = 'right'; ctx.textBaseline = atTop ? 'top' : 'bottom';
      ctx.fillText('14:45-55', Math.min(mr.x + mr.w - 3, Math.max(x1, x0 + 46)), ty);
    });
  }
  ctx.restore();
  return true;
}

export function drawOrbNeckline(ctx, layout, series, pal, opts) {
  if (!ctx || !layout || layout.compact) return null;
  const orb = computeOrbNeckline(series, opts); if (!orb) return null;
  const { mainRect: mr, priceRect: pr } = layout, yRaw = layout.priceToY(orb.orbHigh);
  if (yRaw == null || yRaw < pr.y - 1 || yRaw > pr.y + pr.h + 1 || orb.endSlot > layout.viewEnd) return null;
  const y = clamp(yRaw, pr.y + 0.5, pr.y + pr.h - 0.5);
  const xStart = clamp(layout.slotToX(Math.max(orb.endSlot, layout.viewStart)), mr.x, mr.x + mr.w), xEnd = mr.x + mr.w;
  if (!(xEnd - xStart >= 8)) return null;
  const zeroY = layout.priceToY(layout.preClose), nearZero = zeroY != null && Math.abs(y - zeroY) < 12;
  const placeBelow = y < pr.y + 22 || (nearZero && y <= zeroY);
  const lblY = clamp(placeBelow ? (y + 10) : (y - 7), pr.y + 10, pr.y + pr.h - 8);
  ctx.save();
  ctx.setLineDash([4, 3]);
  withCanvasAlpha(ctx, pal.isDark ? 0.58 : 0.66, () => { ctx.lineWidth = 1; strokeLine(ctx, xStart, y, xEnd, y, pal.cyan); });
  ctx.setLineDash([]);
  if (mr.w >= 160) {
    const txt = `早高 ${fmtP(orb.orbHigh)}`, lx = xStart + 4;
    ctx.font = '11px sans-serif';
    const tw = ctx.measureText ? ctx.measureText(txt).width : txt.length * 6.5;
    fillRectA(ctx, lx - 2, lblY - 6.5, tw + 4, 13, pal.bg, pal.isDark ? 0.80 : 0.86);
    withCanvasAlpha(ctx, pal.isDark ? 0.88 : 0.94, () => {
      ctx.fillStyle = pal.cyan; ctx.textAlign = 'left'; ctx.textBaseline = 'middle';
      ctx.fillText(txt, lx, lblY);
    });
  }
  ctx.restore();
  return orb;
}

export function drawSteadyVolPane(ctx, layout, series, pal, atSlot, helpers) {
  const r = layout?.subRects?.vol; if (!r) return null;
  const { py, ph, bw, vStart, vEnd, withClip, drawLeg } = helpers;
  const stVol = computeSteadyVolSeries(series), cap = stVol.cap;
  const yOfR = (rv) => py + ph - (clamp(rv, 0, cap) / cap) * ph;
  ctx.save();
  [[STEADY_SHRINK_X, pal.cyan, '0.65x', 0.46], [STEADY_BURST_X, pal.warn, '2.0x', 0.44]].forEach(([lv, col, tag, a]) => {
    const yv = yOfR(lv);
    ctx.setLineDash([3, 3]);
    withCanvasAlpha(ctx, a, () => strokeLine(ctx, r.x, yv, r.x + r.w, yv, col));
    ctx.setLineDash([]);
    if (!layout.compact && layout.padR >= 30 && ph >= 26) {
      withCanvasAlpha(ctx, 0.72, () => { ctx.font = '11px sans-serif'; ctx.fillStyle = col; ctx.textAlign = 'left'; ctx.textBaseline = 'middle'; ctx.fillText(tag, r.x + r.w + 4, yv); });
    }
  });
  let prevC = series.preClose, atCol = pal.dim;
  for (let i = 0; i < vStart; i += 1) if (series.close[i] != null) prevC = series.close[i];
  withClip(ctx, layout.isZoomed, r.x, r.y, r.w, r.h, () => {
    for (let i = vStart; i <= vEnd; i += 1) {
      const c = series.close[i]; if (c == null) continue;
      const rv = stVol.ratio[i], rawV = stVol.src[i];
      const isShrink = stVol.steadyMask[i] && rv != null && rv <= STEADY_SHRINK_X, isBurst = rv != null && rv >= STEADY_BURST_X;
      const col = isShrink ? pal.cyan : (c >= prevC ? pal.up : pal.down), alpha = isShrink ? 0.54 : (isBurst ? 0.94 : 0.62);
      if (i === atSlot) atCol = col;
      if (rawV > 0 && rv != null) {
        const bh = clamp((clamp(rv, 0, cap) / cap) * ph, 1, ph), bx = layout.slotToX(i) - bw * 0.5;
        fillRectA(ctx, bx, py + ph - bh, bw, bh, col, alpha);
        if (rv > cap) fillRectA(ctx, bx, py, bw, 1.6, pal.warn, 0.95);
      }
      prevC = c;
    }
  });
  ctx.restore();
  if (!layout.compact && r.w >= 140) {
    const arv = atSlot >= 0 ? stVol.ratio[atSlot] : null, av = atSlot >= 0 ? num(stVol.src[atSlot]) : null;
    const tag = arv == null ? '' : `${arv.toFixed(2)}x${(stVol.steadyMask[atSlot] && arv <= STEADY_SHRINK_X) ? ' 缩' : (arv >= STEADY_BURST_X ? ' 爆' : '')}`;
    drawLeg('vol', r, [['稳态量比 ⇄', pal.accent], [tag, atCol], [fmtAmt(av, stVol.isAmt), pal.dim]]);
    return { x: r.x, y: r.y - 2, w: 86, h: 16 };
  }
  return null;
}
