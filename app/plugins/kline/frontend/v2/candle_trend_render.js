/** K线 v2 主图高质感蜡烛与均线图元（纯 ESM，零裸色值，Node 可导入）。 */
import { readPalette, withCanvasAlpha } from './theme.js?v=0.9.80';
import { drawMaGalaxyRiver, drawStarfieldBackdrop, readKlineThemeCaps } from './galaxy_river.js?v=0.9.80';
import { normalizeChartStyle } from './store.js?v=0.9.80';
import { classifyAmountSeries } from './indicators_calc.js?v=0.9.80';

export const clamp = (v, lo, hi) => Math.max(lo, Math.min(hi, v));
export const getPal = (S) => S?.palette || readPalette(S?.doc);
export const quadTo = (ctx, cx, cy, x, y) => (typeof ctx.quadraticCurveTo === 'function' ? ctx.quadraticCurveTo(cx, cy, x, y) : ctx.lineTo(x, y));
export const aFill = (ctx, a, col, pathFn) => withCanvasAlpha(ctx, a, () => { ctx.fillStyle = col; pathFn(); ctx.fill?.(); });
export const aStroke = (ctx, a, col, lw, pathFn) => withCanvasAlpha(ctx, a, () => { ctx.strokeStyle = col; if (lw != null) ctx.lineWidth = lw; pathFn(); ctx.stroke(); });
export const aCircle = (ctx, a, col, x, y, r, lw) => withCanvasAlpha(ctx, a, () => {
  ctx.beginPath(); ctx.arc(x, y, r, 0, Math.PI * 2);
  if (lw != null) { ctx.strokeStyle = col; ctx.lineWidth = lw; ctx.stroke(); } else { ctx.fillStyle = col; ctx.fill(); }
});
export const aText = (ctx, a, col, txt, x, y) => withCanvasAlpha(ctx, a, () => { ctx.fillStyle = col; ctx.fillText(txt, x, y); });
export const strokeLine = (ctx, x1, y1, x2, y2, col) => { ctx.strokeStyle = col; ctx.beginPath(); ctx.moveTo(x1, y1); ctx.lineTo(x2, y2); ctx.stroke(); };
export const fillQuad = (ctx, col, a, x0, y0a, x1, y1a, y1b, y0b) => aFill(ctx, a, col, () => { ctx.beginPath(); ctx.moveTo(x0, y0a); ctx.lineTo(x1, y1a); ctx.lineTo(x1, y1b); ctx.lineTo(x0, y0b); ctx.closePath(); });
export const barSpacing = (ts) => { const a = ts.logicalToCoordinate(0), b = ts.logicalToCoordinate(1); return (a == null || b == null) ? 6 : Math.max(1, Math.abs(b - a)); };
export function visibleBounds(ts, n) {
  if (!n) return [0, -1];
  const r = ts.getVisibleLogicalRange?.();
  return (!r || !Number.isFinite(r.from) || !Number.isFinite(r.to)) ? [0, n - 1] : [clamp(Math.floor(r.from) - 3, 0, n - 1), clamp(Math.ceil(r.to) + 3, 0, n - 1)];
}
export function roundRectPath(ctx, x, y, w, h, r) {
  const rad = Math.min(Math.max(0, r), w * 0.5, h * 0.5);
  ctx.beginPath();
  if (rad <= 0.4) {
    if (typeof ctx.rect === 'function') ctx.rect(x, y, w, h);
    else { ctx.moveTo(x, y); ctx.lineTo(x + w, y); ctx.lineTo(x + w, y + h); ctx.lineTo(x, y + h); ctx.closePath?.(); }
    return;
  }
  ctx.moveTo(x + rad, y); ctx.lineTo(x + w - rad, y); quadTo(ctx, x + w, y, x + w, y + rad);
  ctx.lineTo(x + w, y + h - rad); quadTo(ctx, x + w, y + h, x + w - rad, y + h);
  ctx.lineTo(x + rad, y + h); quadTo(ctx, x, y + h, x, y + h - rad);
  ctx.lineTo(x, y + rad); quadTo(ctx, x, y, x + rad, y); ctx.closePath?.();
}
export function fillVGrad(ctx, pathFn, yTop, yBot, col, topA, botA) {
  const lo = Math.min(topA, botA), diff = Math.abs(topA - botA);
  if (lo > 0.005) aFill(ctx, lo, col, pathFn);
  if (diff <= 0.01) return;
  if (typeof ctx.createLinearGradient === 'function') {
    const g = ctx.createLinearGradient(0, topA >= botA ? yTop : yBot, 0, topA >= botA ? yBot : yTop);
    g.addColorStop(0, col); g.addColorStop(1, 'transparent'); aFill(ctx, diff, g, pathFn);
  } else aFill(ctx, diff * 0.5, col, pathFn);
}
export const drawOrb = (ctx, x, y, r, col, isDark) => [[r * 3.0, isDark ? 0.14 : 0.12], [r * 1.85, isDark ? 0.28 : 0.24], [r, 0.94]].forEach(([rad, a]) => aCircle(ctx, a, col, x, y, rad));
export function traceSmooth(ctx, pts) {
  ctx.beginPath(); ctx.moveTo(pts[0].x, pts[0].y);
  for (let k = 1; k < pts.length - 1; k += 1) quadTo(ctx, pts[k].x, pts[k].y, (pts[k].x + pts[k + 1].x) * 0.5, (pts[k].y + pts[k + 1].y) * 0.5);
  ctx.lineTo(pts[pts.length - 1].x, pts[pts.length - 1].y);
}
export function collectRuns(values, n, i0, i1, ts, series, hr, vr) {
  const runs = []; let cur = [];
  for (let i = i0; i <= i1 && i < n; i += 1) {
    const v = values?.[i], x = Number.isFinite(v) ? ts.logicalToCoordinate(i) : null, y = x != null ? series.priceToCoordinate(v) : null;
    if (y != null) cur.push({ i, x: x * hr, y: y * vr, v }); else if (cur.length) { runs.push(cur); cur = []; }
  }
  if (cur.length) runs.push(cur);
  return runs;
}
export function subCurve(ctx, run, k) {
  const m = run.length, p = run[k];
  const x0 = k === 0 ? run[0].x : (run[k - 1].x + p.x) * 0.5, y0 = k === 0 ? run[0].y : (run[k - 1].y + p.y) * 0.5;
  const x1 = k === m - 2 ? run[m - 1].x : (p.x + run[k + 1].x) * 0.5, y1 = k === m - 2 ? run[m - 1].y : (p.y + run[k + 1].y) * 0.5;
  ctx.beginPath(); ctx.moveTo(x0, y0);
  if (m === 2) ctx.lineTo(run[1].x, run[1].y); else if (k === 0) ctx.lineTo(x1, y1); else quadTo(ctx, p.x, p.y, x1, y1);
}
export const bmView = (z, S, fn, guard) => ({
  zOrder: () => z,
  renderer: () => ({ draw(t) { const ts = guard ? guard(S) : (S.series && S.chart?.timeScale?.()); if (ts) t.useBitmapCoordinateSpace(({ context: ctx, horizontalPixelRatio: hr, verticalPixelRatio: vr, bitmapSize: bm }) => fn(ctx, S, getPal(S), hr, vr, bm, ts)); } }),
});
export function makePrimitive(viewsFactory, initOpts, extra) {
  const S = { chart: null, series: null, requestUpdate: null, palette: null, doc: null, enabled: false, style: 'glass', ...(initOpts || {}) };
  const views = viewsFactory(S), req = () => { try { S.requestUpdate?.(); } catch {} };
  const api = {
    attached(p) { S.chart = p.chart; S.series = p.series; S.requestUpdate = p.requestUpdate; },
    detached() { S.chart = S.series = S.requestUpdate = null; },
    paneViews: () => views, getState: () => S,
    update(next) { if (next && typeof next === 'object') Object.assign(S, next); req(); },
    setPhase(p) { S.phase = Number(p) || 0; req(); },
    setPalette(pal) { S.palette = pal || null; req(); },
  };
  return extra ? Object.assign(api, extra(S, req)) : api;
}
export const makeBmPrimitive = (specs, initOpts, guard = null, extra = null) =>
  makePrimitive((S) => (Array.isArray(specs) ? specs : [['normal', specs]]).map(([z, fn]) => bmView(z, S, fn, guard)), initOpts, extra);

export function strokeSmoothDepthRun(ctx, run, col, bmW, cfg) {
  if (!run.length) return;
  const last = run[run.length - 1], exp = cfg.exp || 1.55;
  if (run.length >= 2) {
    ctx.save(); ctx.lineCap = ctx.lineJoin = 'round';
    for (let k = 0; k <= run.length - 2; k += 1) {
      const f = Math.pow(clamp(run[k].x / Math.max(1, bmW), 0, 1), exp);
      const a = cfg.minA + f * (cfg.maxA - cfg.minA), lw = (cfg.minW + f * (cfg.maxW - cfg.minW)) * cfg.hr;
      if (cfg.halo && f > (cfg.haloT ?? 0.52)) aStroke(ctx, a * (cfg.haloA ?? 0.15), col, lw + (cfg.haloW ?? 2.5) * cfg.hr, () => subCurve(ctx, run, k));
      aStroke(ctx, a, col, lw, () => subCurve(ctx, run, k));
    }
    if (run.length >= 3 && cfg.tail !== false) {
      const pPrev = run[run.length - 2], f = Math.pow(clamp(last.x / Math.max(1, bmW), 0, 1), exp);
      aStroke(ctx, cfg.minA + f * (cfg.maxA - cfg.minA), col, (cfg.minW + f * (cfg.maxW - cfg.minW)) * cfg.hr, () => { ctx.beginPath(); ctx.moveTo((pPrev.x + last.x) * 0.5, (pPrev.y + last.y) * 0.5); ctx.lineTo(last.x, last.y); });
    }
    ctx.restore();
  }
  if (cfg.orbR > 0 && last.x <= bmW + 8) drawOrb(ctx, last.x, last.y, cfg.orbR, col, cfg.isDark);
}

export function strokeCrispRect(ctx, x, y, w, h, lw = 1) {
  const rx = Math.round(x), ry = Math.round(y), rw = Math.max(1, Math.round(w)), rh = Math.max(1, Math.round(h)), b = Math.max(1, Math.round(lw));
  if (rw <= b * 2 || rh <= b * 2) { ctx.fillRect(rx, ry, rw, rh); return; }
  ctx.fillRect(rx, ry, rw, b); ctx.fillRect(rx, ry + rh - b, rw, b);
  ctx.fillRect(rx, ry + b, b, rh - b * 2); ctx.fillRect(rx + rw - b, ry + b, b, rh - b * 2);
}

function strokeConstantRun(ctx, run, col, lwPx, alpha, hr) {
  if (!run || run.length < 2) return;
  ctx.save(); ctx.lineCap = ctx.lineJoin = 'round';
  aStroke(ctx, alpha, col, Math.max(1, lwPx * hr), () => traceSmooth(ctx, run));
  ctx.restore();
}

function drawViewportExtremes(ctx, bars, ts, series, pal, hr, vr, bm, isEtf) {
  if (!bars?.length || typeof ctx.fillText !== 'function' || bm.width < 180 * hr || bm.height < 90 * vr) return;
  const vrng = ts.getVisibleLogicalRange?.();
  const v0 = vrng && Number.isFinite(vrng.from) ? clamp(Math.ceil(vrng.from), 0, bars.length - 1) : 0;
  const v1 = vrng && Number.isFinite(vrng.to) ? clamp(Math.floor(vrng.to), 0, bars.length - 1) : (bars.length - 1);
  if (v1 - v0 < 2) return;
  let hiVal = -Infinity, loVal = Infinity, hiX = null, hiY = null, loX = null, loY = null, cnt = 0;
  for (let i = v0; i <= v1; i += 1) {
    const b = bars[i], x = b ? ts.logicalToCoordinate(i) : null; if (x == null) continue;
    const bx = Math.round(x * hr); if (bx < 3 * hr || bx > bm.width - 3 * hr) continue;
    const yh = series.priceToCoordinate(b.high), yl = series.priceToCoordinate(b.low);
    if (yh == null || yl == null) continue;
    cnt += 1;
    if (b.high > hiVal) { hiVal = b.high; hiX = bx; hiY = Math.round(yh * vr); }
    if (b.low < loVal) { loVal = b.low; loX = bx; loY = Math.round(yl * vr); }
  }
  if (cnt < 3 || !(hiVal > loVal) || hiX == null || loX == null) return;
  const prec = isEtf ? 3 : 2, fs = Math.max(11, Math.round(11 * vr));
  ctx.save();
  ctx.font = `${fs}px "Roboto","Google Sans","Segoe UI","Microsoft YaHei",sans-serif`;
  ctx.textBaseline = 'middle';
  const paintTag = (px, py, val, isHi) => {
    const numTxt = val.toFixed(prec), sample = `←${numTxt}`;
    const tw = ctx.measureText ? ctx.measureText(sample).width : sample.length * fs * 0.6;
    const flip = (px + tw + 10 * hr) > bm.width;
    const txt = flip ? `${numTxt}→` : sample;
    const tx = flip ? (px - Math.round(3 * hr)) : (px + Math.round(3 * hr));
    const rawY = py + (isHi ? -Math.round(3 * vr) : Math.round(3 * vr));
    const ty = clamp(rawY, Math.round(10 * vr), Math.max(Math.round(10 * vr), bm.height - Math.round(10 * vr)));
    ctx.textAlign = flip ? 'right' : 'left';
    aText(ctx, pal.isDark ? 0.92 : 0.88, pal.fg, txt, tx, ty);
  };
  paintTag(hiX, hiY, hiVal, true);
  paintTag(loX, loY, loVal, false);
  ctx.restore();
}

const readyCandles = (S) => (S.chart && S.series && S.enabled && S.bars?.length ? S.chart.timeScale() : null);
const readyTrend = (S) => (S.chart && S.series && S.enabled && normalizeChartStyle(S.style) !== 'classic' && S.bars?.length ? S.chart.timeScale() : null);

export function createStyledCandlesPrimitive(opts) {
  return makeBmPrimitive((ctx, S, pal, hr, vr, bm, ts) => {
    const bars = S.bars, st = normalizeChartStyle(S.style), [i0, i1] = visibleBounds(ts, bars.length);
    const isClassic = st === 'classic', isObs = st === 'obsidian', allowZt = S.allowZt !== false;
    const classified = allowZt ? (S.classified?.length === bars.length ? S.classified : classifyAmountSeries(bars, S.code || '')) : null;
    const slot = barSpacing(ts) * hr, ww = Math.max(1, Math.round(hr));
    let bw = Math.max(1, Math.round(slot * ((isClassic || isObs) ? 0.68 : 0.66)));
    if ((isClassic || isObs) && bw > ww && ((bw - ww) & 1)) bw -= 1;
    const rad = isClassic ? 0 : (isObs ? (bw >= 5 * hr ? Math.min(1.2 * hr, bw * 0.18) : 0) : (bw >= 4.5 * hr ? Math.min(2.2 * hr, bw * 0.34) : 0.9 * hr));
    ctx.save(); ctx.lineWidth = ww;
    let lastRight = null, lastCy = null, lastCol = null;
    for (let i = i0; i <= i1; i += 1) {
      const b = bars[i], x = b ? ts.logicalToCoordinate(i) : null; if (x == null) continue;
      const bx = x * hr; if (bx < -bw - 2 || bx > bm.width + bw + 2) continue;
      const yO = S.series.priceToCoordinate(b.open), yC = S.series.priceToCoordinate(b.close), yH = S.series.priceToCoordinate(b.high), yL = S.series.priceToCoordinate(b.low);
      if (yO == null || yC == null || yH == null || yL == null) continue;
      const prevC = i > 0 ? bars[i - 1]?.close : null;
      const up = b.close > b.open || (b.close === b.open && (prevC == null || b.close >= prevC));
      const isZt = !!(allowZt && up && classified?.[i]?.kind === 'zt');
      const col = isZt ? pal.amtGold : (up ? pal.up : pal.down);
      if (isClassic) {
        const cx = Math.round(bx), wx = cx - Math.floor(ww * 0.5), left = bw > ww ? (wx - ((bw - ww) >> 1)) : wx;
        const rTop = Math.round(Math.min(yO, yC) * vr), rBot = Math.round(Math.max(yO, yC) * vr);
        const yh = Math.round(yH * vr), yl = Math.round(yL * vr), bh = Math.max(ww, rBot - rTop);
        const lw = (isZt && bw >= 6 * hr) ? Math.max(ww, Math.round(1.25 * hr)) : ww;
        const hollow = up && b.close > b.open && bw > lw * 2 && bh > lw * 2;
        ctx.fillStyle = col;
        if (hollow) {
          if (yh < rTop) ctx.fillRect(wx, yh, ww, rTop - yh);
          if (yl > rTop + bh) ctx.fillRect(wx, rTop + bh, ww, yl - (rTop + bh));
          strokeCrispRect(ctx, left, rTop, bw, bh, lw);
        } else {
          if (yl > yh) ctx.fillRect(wx, yh, ww, Math.max(1, yl - yh));
          ctx.fillRect(left, rTop, bw, bh);
        }
        lastRight = left + bw; lastCy = Math.round(yC * vr); lastCol = col;
        continue;
      }
      const topY = Math.min(yO, yC) * vr, botY = Math.max(yO, yC) * vr, bh = Math.max(1.4 * vr, botY - topY);
      const yh = yH * vr, yl = yL * vr, left = isObs ? (Math.round(bx) - Math.floor(bw * 0.5)) : (bx - bw * 0.5);
      const pathFn = () => roundRectPath(ctx, left, topY, bw, bh, rad);
      const wicks = (a) => withCanvasAlpha(ctx, a, () => {
        if (isObs) {
          const wx = Math.round(bx) - Math.floor(ww * 0.5); ctx.fillStyle = col;
          if (yh < topY) ctx.fillRect(wx, Math.round(yh), ww, Math.max(1, Math.round(topY - yh)));
          if (yl > topY + bh) ctx.fillRect(wx, Math.round(topY + bh), ww, Math.max(1, Math.round(yl - (topY + bh))));
        } else {
          if (yh < topY) strokeLine(ctx, bx, yh, bx, topY, col);
          if (yl > botY) strokeLine(ctx, bx, botY, bx, yl, col);
        }
      });
      if (isObs) {
        wicks(isZt ? 0.94 : (up ? 0.86 : 0.80));
        fillVGrad(ctx, pathFn, topY, topY + bh, col, isZt ? 0.96 : (up ? 0.90 : 0.72), isZt ? 0.74 : (up ? 0.68 : 0.86));
        aStroke(ctx, isZt ? 0.98 : (up ? 0.95 : 0.88), col, null, pathFn);
        if ((up || isZt) && bw >= 3 * hr && bh >= 2.5 * vr) {
          const crestH = Math.max(1, Math.round(1.25 * vr));
          withCanvasAlpha(ctx, isZt ? 0.82 : 0.46, () => { ctx.fillStyle = isZt ? pal.fgStrong : (pal.upInk || pal.fgStrong); ctx.fillRect(Math.round(left), Math.round(topY), Math.max(1, Math.round(bw)), crestH); });
        }
      } else {
        wicks(pal.isDark ? 0.64 : 0.62);
        fillVGrad(ctx, pathFn, topY, botY, col, up ? (pal.isDark ? 0.38 : 0.36) : 0.86, up ? 0.12 : (pal.isDark ? 0.54 : 0.56));
        aStroke(ctx, up ? 0.94 : 0.88, col, null, pathFn);
        if (up && bh >= 4.5 * vr) withCanvasAlpha(ctx, 0.56, () => strokeLine(ctx, left + hr, topY + 0.8 * vr, left + bw - hr, topY + 0.8 * vr, col));
      }
      lastRight = left + bw; lastCy = yC * vr; lastCol = col;
    }
    if (!isClassic && lastRight != null && lastCy != null && lastRight < bm.width) {
      ctx.setLineDash([Math.max(2, Math.round(2 * hr)), Math.max(2, Math.round(3 * hr))]);
      withCanvasAlpha(ctx, isObs ? 0.28 : 0.34, () => strokeLine(ctx, lastRight, lastCy, bm.width, lastCy, lastCol));
      ctx.setLineDash([]);
    }
    if ((isClassic || isObs) && S.infoDensity !== 'minimal' && S.showExtremes !== false) {
      drawViewportExtremes(ctx, bars, ts, S.series, pal, hr, vr, bm, !!S.isEtf);
    }
    ctx.restore();
  }, opts, readyCandles);
}

export function createTrendLinesPrimitive(opts) {
  return makeBmPrimitive([
    ['bottom', (ctx, S, pal, hr, vr, bm, ts) => {
      const bars = S.bars, st = normalizeChartStyle(S.style), caps = S.galaxyCaps || readKlineThemeCaps(S.doc), [i0, i1] = visibleBounds(ts, bars.length);
      if (caps.canvasBg === 'starfield') drawStarfieldBackdrop(ctx, bm, pal, hr, vr, S.phase || 0);
      if (caps.cloud === 'galaxy') { drawMaGalaxyRiver(ctx, S, ts, pal, hr, vr, bm, i0, i1, S.phase || 0); return; }
      if ((st !== 'glass' && st !== 'obsidian') || !S.showYellow || !S.showWhite || !Array.isArray(S.yellow) || !Array.isArray(S.white)) return;
      const isObs = st === 'obsidian';
      ctx.save();
      for (let i = i0; i < i1 && i < bars.length - 1; i += 1) {
        const y0 = S.yellow[i], w0 = S.white[i], y1 = S.yellow[i + 1], w1 = S.white[i + 1];
        if (![y0, w0, y1, w1].every(Number.isFinite)) continue;
        const x0 = ts.logicalToCoordinate(i), x1 = ts.logicalToCoordinate(i + 1); if (x0 == null || x1 == null) continue;
        const bx0 = x0 * hr, bx1 = x1 * hr; if ((bx0 < -40 && bx1 < -40) || (bx0 > bm.width + 40 && bx1 > bm.width + 40)) continue;
        const pY0 = S.series.priceToCoordinate(y0), pW0 = S.series.priceToCoordinate(w0), pY1 = S.series.priceToCoordinate(y1), pW1 = S.series.priceToCoordinate(w1);
        if (pY0 == null || pW0 == null || pY1 == null || pW1 == null) continue;
        const fx = Math.pow(clamp(((bx0 + bx1) * 0.5) / Math.max(1, bm.width), 0, 1), 1.25);
        const alpha = isObs ? (pal.isDark ? 0.038 : 0.028) : ((pal.isDark ? 0.045 : 0.036) + fx * (pal.isDark ? 0.075 : 0.056));
        fillQuad(ctx, (w0 + w1) >= (y0 + y1) ? pal.up : pal.down, alpha, bx0, pW0 * vr, bx1, pW1 * vr, pY1 * vr, pY0 * vr);
      }
      ctx.restore();
    }],
    ['normal', (ctx, S, pal, hr, vr, bm, ts) => {
      const bars = S.bars, st = normalizeChartStyle(S.style), isObs = st === 'obsidian', [i0, i1] = visibleBounds(ts, bars.length);
      const drawYW = (vals, isY) => collectRuns(vals, bars.length, i0, i1, ts, S.series, hr, vr).forEach((run, r, arr) => {
        const isLast = r === arr.length - 1;
        if (isObs) strokeConstantRun(ctx, run, isY ? pal.line1 : pal.white, isY ? 1.45 : 1.25, isY ? (pal.isDark ? 0.92 : 0.88) : (pal.isDark ? 0.86 : 0.82), hr);
        else strokeSmoothDepthRun(ctx, run, isY ? pal.line1 : pal.white, bm.width, { minA: isY ? 0.34 : 0.28, maxA: isY ? 0.90 : 0.80, minW: isY ? 0.95 : 0.9, maxW: isY ? 1.85 : 1.55, hr, halo: true, orbR: isLast ? (isY ? 2.2 : 2.0) * hr : 0, isDark: pal.isDark });
      });
      if (S.showYellow && Array.isArray(S.yellow)) drawYW(S.yellow, true);
      if (S.showWhite && Array.isArray(S.white)) drawYW(S.white, false);
      (S.maLines || []).forEach((ml) => {
        if (!Array.isArray(ml?.values)) return;
        const maxW = Math.max(1.3, (Number(ml.width) || 1) * 1.15);
        collectRuns(ml.values, bars.length, i0, i1, ts, S.series, hr, vr).forEach((run, r, arr) => (
          isObs ? strokeConstantRun(ctx, run, ml.color || pal.accent, Math.max(1.15, Number(ml.width) || 1), pal.isDark ? 0.88 : 0.84, hr)
            : strokeSmoothDepthRun(ctx, run, ml.color || pal.accent, bm.width, { minA: 0.32, maxA: 0.84, minW: 0.9, maxW, hr, halo: false, orbR: r === arr.length - 1 ? 1.7 * hr : 0, isDark: pal.isDark })
        ));
      });
    }],
  ], opts, readyTrend);
}
