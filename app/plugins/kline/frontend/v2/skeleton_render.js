/** K线 v2 自适应快慢双轨骨架 v2 主图高质感图元（快慢双轨多空云带、包络轨、触点实证微签防碰撞与右侧三向避让胶囊签，纯 ESM，零裸色值）。 */
import { withCanvasAlpha } from './theme.js?v=0.9.80';
import { aCircle, aFill, aStroke, aText, clamp, collectRuns, drawOrb, fillQuad, makeBmPrimitive, roundRectPath, strokeLine, traceSmooth, visibleBounds } from './candle_trend_render.js?v=0.9.80';
import { layoutRightPills } from './overlay_lines.js?v=0.9.80';
import { drawSmoothLineRuns } from './sub_render.js?v=0.9.80';

const fmtP = (v, isEtf) => (Number.isFinite(v) ? Number(v).toFixed(isEtf ? 3 : 2) : '');
const mainPaneH = (ch, fb) => { try { const h = ch?.panes?.()?.[0]?.getHeight?.(); if (h > 0) return h; } catch {} return fb; };

function strokeStraightSegment(ctx, values, sIdx, eIdx, i0, i1, ts, series, hr, vr, col, alpha, lwPx, dash, orbPx, bmW, isDark, fancy) {
  const k0 = Math.max(i0, sIdx), k1 = Math.min(i1, eIdx), vS = values?.[sIdx], vE = values?.[eIdx];
  if (k1 <= k0 || !Number.isFinite(vS) || !Number.isFinite(vE)) return;
  const span = Math.max(1, eIdx - sIdx), p0 = vS + ((vE - vS) * (k0 - sIdx)) / span, p1 = vS + ((vE - vS) * (k1 - sIdx)) / span;
  const x0 = ts.logicalToCoordinate(k0), x1 = ts.logicalToCoordinate(k1), y0 = series.priceToCoordinate(p0), y1 = series.priceToCoordinate(p1);
  if ([x0, x1, y0, y1].some((v) => v == null)) return;
  ctx.save(); ctx.lineCap = 'round'; if (dash) ctx.setLineDash(dash);
  if (fancy && !dash) aStroke(ctx, alpha * 0.16, col, (lwPx + 2.2) * hr, () => { ctx.beginPath(); ctx.moveTo(x0 * hr, y0 * vr); ctx.lineTo(x1 * hr, y1 * vr); });
  aStroke(ctx, alpha, col, Math.max(1, lwPx * hr), () => { ctx.beginPath(); ctx.moveTo(x0 * hr, y0 * vr); ctx.lineTo(x1 * hr, y1 * vr); });
  ctx.restore();
  if (orbPx > 0 && k1 === eIdx && x1 * hr <= bmW + 8 * hr) drawOrb(ctx, x1 * hr, y1 * vr, orbPx * hr, col, isDark);
}
function fillWickBufferBand(ctx, values, sIdx, eIdx, i0, i1, delta, ts, series, hr, vr, col, alpha, dash) {
  const k0 = Math.max(i0, sIdx), k1 = Math.min(i1, eIdx), vS = values?.[sIdx], vE = values?.[eIdx];
  if (k1 <= k0 || !Number.isFinite(vS) || !Number.isFinite(vE) || !Number.isFinite(delta) || Math.abs(delta) <= 1e-9) return;
  const span = Math.max(1, eIdx - sIdx), p0 = vS + ((vE - vS) * (k0 - sIdx)) / span, p1 = vS + ((vE - vS) * (k1 - sIdx)) / span;
  const x0 = ts.logicalToCoordinate(k0), x1 = ts.logicalToCoordinate(k1), y0 = series.priceToCoordinate(p0), y1 = series.priceToCoordinate(p1);
  const yw0 = series.priceToCoordinate(p0 + delta), yw1 = series.priceToCoordinate(p1 + delta);
  if ([x0, x1, y0, y1, yw0, yw1].some((v) => v == null)) return;
  fillQuad(ctx, col, alpha, x0 * hr, yw0 * vr, x1 * hr, yw1 * vr, y1 * vr, y0 * vr);
  if (dash) {
    ctx.save(); ctx.setLineDash(dash);
    aStroke(ctx, Math.min(0.42, alpha * 3.4), col, Math.max(1, 0.9 * hr), () => { ctx.beginPath(); ctx.moveTo(x0 * hr, yw0 * vr); ctx.lineTo(x1 * hr, yw1 * vr); });
    ctx.restore();
  }
}
const pickEnvelopeColor = (fam, dir, pal) => (fam === 'CHANNEL' ? (dir === 'bear' ? pal.down : pal.up) : ((fam === 'BOLL' || fam === 'BOX') ? pal.cyan : pal.dim));
const pickEnvelopeTone = (fam, dir) => (fam === 'CHANNEL' ? (dir === 'bear' ? 'down' : 'up') : 'cyan');
const colOfTone = (tone, pal) => (tone === 'warn' ? pal.warn : (tone === 'up' ? pal.up : (tone === 'down' ? pal.down : (tone === 'cyan' ? pal.cyan : (tone === 'purple' ? pal.purple : pal.accent)))));

export function syncScalePillsDom(layer, paneH, stacked) {
  if (!layer) return;
  const hPx = `${Math.max(0, Math.round(paneH || 0))}px`;
  if (layer.style && layer.style.height !== hPx) layer.style.height = hPx;
  const doc = layer.ownerDocument, items = Array.isArray(stacked) ? stacked : [];
  while (layer.children && layer.children.length < items.length && doc?.createElement) {
    const el = doc.createElement('span'); el.className = 'klv2-scale-pill'; layer.appendChild(el);
  }
  const chs = layer.children || [];
  for (let i = 0; i < chs.length; i += 1) {
    const el = chs[i], it = items[i];
    if (!it) { if (el.style.display !== 'none') el.style.display = 'none'; continue; }
    const cls = it.isRes ? 'klv2-scale-pill is-res' : 'klv2-scale-pill', topPx = `${Math.round(it.drawY)}px`, tone = it.tone || 'accent';
    if (el.style.display !== '') el.style.display = '';
    if (el.className !== cls) el.className = cls;
    if (el.dataset && el.dataset.tone !== tone) el.dataset.tone = tone;
    if (el.style.top !== topPx) el.style.top = topPx;
    if (el.textContent !== it.text) el.textContent = it.text;
  }
}
function drawSkelPill(ctx, rx, ry, pw, ph, rad, bg, col, lw, isDark, fancy) {
  aFill(ctx, fancy ? (isDark ? 0.88 : 0.92) : 0.92, bg, () => roundRectPath(ctx, rx, ry, pw, ph, rad));
  if (fancy) aFill(ctx, isDark ? 0.17 : 0.12, col, () => roundRectPath(ctx, rx, ry, pw, ph, rad));
  aStroke(ctx, fancy ? 0.72 : 0.84, col, lw, () => roundRectPath(ctx, rx + 0.5, ry + 0.5, Math.max(1, pw - 1), Math.max(1, ph - 1), rad));
}
function strokeContinuousRail(ctx, values, n, i0, i1, ts, series, hr, vr, col, alpha, lwPx, orbPx, bmW, isDark, fancy) {
  const runs = collectRuns(values, n, i0, i1, ts, series, hr, vr); if (!runs.length) return;
  ctx.save(); ctx.lineCap = ctx.lineJoin = 'round';
  runs.forEach((run, rIdx) => {
    if (run.length >= 2) {
      if (fancy) aStroke(ctx, alpha * 0.15, col, (lwPx + 2.4) * hr, () => traceSmooth(ctx, run));
      aStroke(ctx, alpha, col, Math.max(1, lwPx * hr), () => traceSmooth(ctx, run));
    }
    const last = run[run.length - 1];
    if (rIdx === runs.length - 1 && orbPx > 0 && last.x <= bmW + 8 * hr) drawOrb(ctx, last.x, last.y, orbPx * hr, col, isDark);
  });
  ctx.restore();
}

export function layoutAnchorCallouts(items, minX, maxX, minY, maxY, gapX = 4, gapY = 3) {
  const order = items.map((it, idx) => ({ ...it, _idx: idx }))
    .sort((a, b) => ((a.role === 'slow' ? 0 : (a.role === 'rail' ? 0 : 1)) - (b.role === 'slow' ? 0 : (b.role === 'rail' ? 0 : 1))) || (b.ax - a.ax));
  const placed = [], out = new Array(items.length);
  const hits = (x0, x1, y0, y1) => placed.some((p) => !(x1 + gapX <= p.x0 || x0 - gapX >= p.x1 || y1 + gapY <= p.y0 || y0 - gapY >= p.y1));
  for (const it of order) {
    const hw = it.pw * 0.5, hh = it.ph * 0.5, cx = clamp(it.ax, minX + hw, Math.max(minX + hw, maxX - hw));
    const x0 = Math.round(cx - hw), x1 = x0 + it.pw, step = (it.ph + gapY) * (it.isRes ? -1 : 1);
    let chosenY = null;
    for (let tier = 0; tier < 2; tier += 1) {
      const cy = it.baseY + tier * step, y0 = Math.round(cy - hh), y1 = y0 + it.ph;
      if (y0 >= minY && y1 <= maxY && !hits(x0, x1, y0, y1)) { chosenY = y0; placed.push({ x0, x1, y0, y1 }); break; }
    }
    out[it._idx] = { ...it, rx: x0, ry: chosenY, showTag: chosenY != null };
  }
  return out;
}

export function createSkeletonPrimitive(opts) {
  const ready = (S) => {
    const ts = (S.enabled && S.skeleton && S.bars?.length && S.series) ? S.chart?.timeScale?.() : null;
    if (!ts && S.pillLayer) syncScalePillsDom(S.pillLayer, 0, []);
    return ts;
  };
  const fastVisibleOf = (S) => S.showFast !== false && S.showTactical !== false;
  return makeBmPrimitive([
    ['bottom', (ctx, S, pal, hr, vr, _bm, ts) => {
      const sk = S.skeleton, n = S.bars.length; if (!sk || !n || sk.regime === 'NOISY' || sk.regime === 'INSUFFICIENT') return;
      const [i0, i1] = visibleBounds(ts, n); if (i1 <= i0) return;
      const env = S.showRails !== false ? sk.envelope : null, fancy = S.style !== 'classic';
      ctx.save();
      if (env && Array.isArray(env.upper) && Array.isArray(env.lower)) {
        const col = pickEnvelopeColor(sk.family, sk.direction, pal), fillA = fancy ? (pal.isDark ? 0.062 : 0.048) : 0.052;
        const sI = env.startIdx || 0, eI = env.endIdx ?? (n - 1);
        for (let i = Math.max(i0, sI); i < Math.min(i1, eI); i += 1) {
          const u0 = env.upper[i], d0 = env.lower[i], u1 = env.upper[i + 1], d1 = env.lower[i + 1];
          if (![u0, d0, u1, d1].every(Number.isFinite)) continue;
          const x0 = ts.logicalToCoordinate(i), x1 = ts.logicalToCoordinate(i + 1);
          const yU0 = S.series.priceToCoordinate(u0), yD0 = S.series.priceToCoordinate(d0), yU1 = S.series.priceToCoordinate(u1), yD1 = S.series.priceToCoordinate(d1);
          if ([x0, x1, yU0, yD0, yU1, yD1].some((v) => v == null)) continue;
          fillQuad(ctx, col, fillA, x0 * hr, yU0 * vr, x1 * hr, yU1 * vr, yD1 * vr, yD0 * vr);
        }
        if (env.kind === 'box' || env.kind === 'channel') {
          const wA = fancy ? (pal.isDark ? 0.105 : 0.082) : 0.088, wDash = [Math.max(2, Math.round(2 * hr)), Math.max(3, Math.round(4 * hr))];
          if (Number.isFinite(env.upperWickPrice) && Number.isFinite(env.upperPrice) && env.upperWickPrice > env.upperPrice) {
            fillWickBufferBand(ctx, env.upper, sI, eI, i0, i1, env.upperWickPrice - env.upperPrice, ts, S.series, hr, vr, col, wA, wDash);
          }
          if (Number.isFinite(env.lowerWickPrice) && Number.isFinite(env.lowerPrice) && env.lowerPrice > env.lowerWickPrice) {
            fillWickBufferBand(ctx, env.lower, sI, eI, i0, i1, env.lowerWickPrice - env.lowerPrice, ts, S.series, hr, vr, col, wA, wDash);
          }
        }
      } else if (sk.regime === 'TREND_MA' && fastVisibleOf(S) && Array.isArray(sk.fastLine?.values) && Array.isArray(sk.slowLine?.values)) {
        const fv = sk.fastLine.values, sv = sk.slowLine.values, cloudA = pal.isDark ? 0.056 : 0.048;
        for (let i = i0; i < i1; i += 1) {
          const f0 = fv[i], s0 = sv[i], f1 = fv[i + 1], s1 = sv[i + 1];
          if (![f0, s0, f1, s1].every(Number.isFinite)) continue;
          const x0 = ts.logicalToCoordinate(i), x1 = ts.logicalToCoordinate(i + 1);
          const yf0 = S.series.priceToCoordinate(f0), ys0 = S.series.priceToCoordinate(s0), yf1 = S.series.priceToCoordinate(f1), ys1 = S.series.priceToCoordinate(s1);
          if ([x0, x1, yf0, ys0, yf1, ys1].some((v) => v == null)) continue;
          const d0 = f0 - s0, d1 = f1 - s1;
          if (d0 * d1 < 0) {
            const frac = Math.abs(d0) / (Math.abs(d0) + Math.abs(d1)), xm = (x0 + (x1 - x0) * frac) * hr, ym = (yf0 + (yf1 - yf0) * frac) * vr;
            fillQuad(ctx, d0 >= 0 ? pal.up : pal.down, cloudA, x0 * hr, yf0 * vr, xm, ym, ym, ys0 * vr);
            fillQuad(ctx, d1 >= 0 ? pal.up : pal.down, cloudA, xm, ym, x1 * hr, yf1 * vr, ys1 * vr, ym);
          } else fillQuad(ctx, (d0 + d1) >= 0 ? pal.up : pal.down, cloudA, x0 * hr, yf0 * vr, x1 * hr, yf1 * vr, ys1 * vr, ys0 * vr);
        }
      }
      ctx.restore();
    }],
    ['normal', (ctx, S, pal, hr, vr, bm, ts) => {
      const sk = S.skeleton, n = S.bars.length;
      if (!sk || !n || sk.regime === 'INSUFFICIENT') { if (S.pillLayer) syncScalePillsDom(S.pillLayer, 0, []); return; }
      const [i0, i1] = visibleBounds(ts, n); if (i1 < i0) { if (S.pillLayer) syncScalePillsDom(S.pillLayer, 0, []); return; }
      const fancy = S.style !== 'classic', isEtf = !!S.isEtf, showFast = fastVisibleOf(S), paneH = mainPaneH(S.chart, bm.height / (vr || 1));
      const edgePadPx = Math.round(4 * hr), fused = S.fusedStruct || null;
      const resByRole = Object.create(null);
      (fused?.resonances || []).forEach((r) => { resByRole[r.railRole] = r; });
      const xOf = (idx) => { const c = ts.logicalToCoordinate(idx); return c == null ? null : c * hr; };
      const yOf = (p) => { const c = S.series.priceToCoordinate(p); return c == null ? null : c * vr; };
      const pills = [], addPill = (yPx, col, tone, text, prio = 1, isRes = false) => {
        const yCss = yPx / (vr || 1);
        if (Number.isFinite(yCss) && yCss >= 6 && yCss <= paneH - 6) pills.push({ y: yCss, col, tone, text, prio, isRes });
      };
      const dashSoft = [Math.max(2, Math.round(3.5 * hr)), Math.max(2, Math.round(3.5 * hr))];
      ctx.save(); ctx.lineCap = ctx.lineJoin = 'round';

      if (sk.regime === 'NOISY') {
        if (S.pillLayer) syncScalePillsDom(S.pillLayer, paneH, []);
        const badgeTxt = '当前股性散乱 · 无显著操盘线';
        ctx.font = `600 ${Math.max(9, Math.round(9.5 * vr))}px ui-monospace, SFMono-Regular, Consolas, sans-serif`;
        ctx.textBaseline = 'middle'; ctx.textAlign = 'right';
        const padX = Math.round(7 * hr), ph = Math.round(17 * vr), rad = Math.round(4 * Math.min(hr, vr));
        const pw = Math.round((ctx.measureText ? ctx.measureText(badgeTxt).width : badgeTxt.length * 10 * hr) + padX * 2);
        const rx = Math.max(Math.round(6 * hr), Math.round(bm.width - edgePadPx - pw - 4 * hr)), ry = Math.round(10 * vr);
        drawSkelPill(ctx, rx, ry, pw, ph, rad, pal.card2, pal.dim, Math.max(1, Math.round(hr)), pal.isDark, fancy);
        aText(ctx, 0.90, pal.dim, badgeTxt, rx + pw - padX, ry + ph * 0.53);
        ctx.restore();
        return;
      }

      const slowCol = pal.warn, fastCol = pal.accent;
      const env = S.showRails !== false ? sk.envelope : null;

      if (env && Array.isArray(env.upper) && Array.isArray(env.lower)) {
        const rCol = pickEnvelopeColor(sk.family, sk.direction, pal), rTone = pickEnvelopeTone(sk.family, sk.direction), sI = env.startIdx ?? 0, eI = env.endIdx ?? (n - 1);
        if (env.kind === 'box' || env.kind === 'channel') {
          strokeStraightSegment(ctx, env.upper, sI, eI, i0, i1, ts, S.series, hr, vr, rCol, fancy ? 0.88 : 0.92, 1.75, null, 2.0, bm.width, pal.isDark, fancy);
          strokeStraightSegment(ctx, env.lower, sI, eI, i0, i1, ts, S.series, hr, vr, rCol, fancy ? 0.88 : 0.92, 1.75, null, 2.0, bm.width, pal.isDark, fancy);
          if (Array.isArray(env.mid)) strokeStraightSegment(ctx, env.mid, sI, eI, i0, i1, ts, S.series, hr, vr, rCol, fancy ? 0.42 : 0.48, 1.1, dashSoft, 0, bm.width, pal.isDark, false);
        } else {
          drawSmoothLineRuns(ctx, env.upper, n, i0, i1, ts, S.series, hr, vr, rCol, fancy ? 0.86 : 0.9, 1.6, { orbR: 1.9, bmW: bm.width, isDark: pal.isDark });
          drawSmoothLineRuns(ctx, env.lower, n, i0, i1, ts, S.series, hr, vr, rCol, fancy ? 0.86 : 0.9, 1.6, { orbR: 1.9, bmW: bm.width, isDark: pal.isDark });
          if (Array.isArray(env.mid)) drawSmoothLineRuns(ctx, env.mid, n, i0, i1, ts, S.series, hr, vr, rCol, fancy ? 0.40 : 0.46, 1.05, { dash: dashSoft });
        }
        if (sk.levels) {
          const yUp = yOf(sk.levels.upperPrice), yDn = yOf(sk.levels.lowerPrice), rU = resByRole.upper, rL = resByRole.lower;
          if (yUp != null) addPill(yUp, rU ? pal.warn : rCol, rU ? 'warn' : rTone, rU ? rU.pillText : `${sk.levels.upperLabel} ${fmtP(sk.levels.upperPrice, isEtf)}`, rU ? 0 : 1, !!rU);
          if (yDn != null) addPill(yDn, rL ? pal.warn : rCol, rL ? 'warn' : rTone, rL ? rL.pillText : `${sk.levels.lowerLabel} ${fmtP(sk.levels.lowerPrice, isEtf)}`, rL ? 0 : 1, !!rL);
        }
      } else if (sk.regime === 'TREND_MA' && sk.slowLine) {
        if (Array.isArray(sk.slowLine.values)) strokeContinuousRail(ctx, sk.slowLine.values, n, i0, i1, ts, S.series, hr, vr, slowCol, fancy ? 0.93 : 0.95, 2.25, 2.35, bm.width, pal.isDark, fancy);
        if (showFast && Array.isArray(sk.fastLine?.values)) strokeContinuousRail(ctx, sk.fastLine.values, n, i0, i1, ts, S.series, hr, vr, fastCol, fancy ? 0.88 : 0.92, 1.55, 1.85, bm.width, pal.isDark, fancy);
        const sl = sk.slowLine, fl = sk.fastLine, ySlow = yOf(sl.price), rS = resByRole.slow, rF = resByRole.fast;
        if (ySlow != null) addPill(ySlow, slowCol, 'warn', rS ? rS.pillText : `慢·${sl.label} ${fmtP(sl.price, isEtf)}`, rS ? 0 : 1, !!rS);
        if (showFast && fl?.price != null) {
          const yFast = yOf(fl.price);
          if (yFast != null) addPill(yFast, rF ? pal.warn : fastCol, rF ? 'warn' : 'accent', rF ? rF.pillText : `快·${fl.label} ${fmtP(fl.price, isEtf)}`, rF ? 0 : 2, !!rF);
        }
      }

      const xLast = xOf(n - 1), xPrev = n >= 2 ? xOf(n - 2) : null;
      const barW = (xLast != null && xPrev != null && xLast > xPrev) ? (xLast - xPrev) : 8 * hr;
      if (xLast != null && xLast <= bm.width + 6 * hr && Array.isArray(fused?.resonances)) {
        fused.resonances.forEach((r) => {
          const yr = yOf(r.price), xr = r.isForward ? Math.min(bm.width - 4 * hr, xOf(n + 2) ?? (xLast + 3 * barW)) : xLast;
          if (yr != null && xr != null) { aCircle(ctx, 0.24, pal.warn, xr, yr, 6.2 * hr); aCircle(ctx, 0.92, pal.warn, xr, yr, 4.0 * hr, Math.max(1, 1.35 * hr)); }
        });
      }

      if (Array.isArray(fused?.pills)) {
        fused.pills.forEach((fp) => { const yp = yOf(fp.price); if (yp != null) addPill(yp, colOfTone(fp.tone, pal), fp.tone, fp.text, fp.prio ?? 2, !!fp.isRes); });
      }

      if (S.showDefense !== false && sk.levels?.defensePrice != null) {
        const defP = sk.levels.defensePrice, yDef = yOf(defP), dBear = sk.direction === 'bear', dCol = dBear ? pal.up : pal.down;
        const xStart = xOf(Math.max(0, n - 8)), xEnd = Math.min(bm.width - edgePadPx, (xLast ?? (bm.width * 0.85)) + 20 * hr);
        if (yDef != null && xStart != null && xEnd > xStart) {
          ctx.save(); ctx.setLineDash([Math.max(2, Math.round(2.5 * hr)), Math.max(2, Math.round(2.5 * hr))]);
          withCanvasAlpha(ctx, 0.72, () => { ctx.lineWidth = Math.max(1, 1.15 * hr); strokeLine(ctx, xStart, yDef, xEnd, yDef, dCol); });
          ctx.restore();
          addPill(yDef, dCol, dBear ? 'up' : 'down', `${sk.levels.defenseLabel || '破底防守'} ${fmtP(defP, isEtf)}`, 3, false);
        }
      }

      if (S.showAnchors !== false && Array.isArray(sk.anchors) && sk.anchors.length) {
        const rCol = pickEnvelopeColor(sk.family, sk.direction, pal), isMinimal = S.infoDensity === 'minimal';
        ctx.font = `600 ${Math.max(8, Math.round(8.8 * Math.min(hr, vr)))}px ui-monospace, SFMono-Regular, Consolas, sans-serif`;
        const padX = Math.round(4.5 * hr), ph = Math.round(14 * vr), rad = Math.round(3.2 * Math.min(hr, vr)), lw = Math.max(1, Math.round(hr));
        const rawTags = [];
        sk.anchors.forEach((ac) => {
          if (ac.i < i0 || ac.i > i1 || (ac.role === 'fast' && !showFast) || (ac.role === 'rail' && S.showRails === false)) return;
          const ax = xOf(ac.i), ay = yOf(ac.linePrice ?? ac.price);
          if (ax == null || ay == null || ax < 6 * hr || ax > bm.width - 10 * hr) return;
          const col = ac.role === 'slow' ? slowCol : (ac.role === 'fast' ? fastCol : rCol);
          aCircle(ctx, 0.24, col, ax, ay, 4.6 * hr);
          aCircle(ctx, 0.94, pal.card, ax, ay, 3.0 * hr);
          aCircle(ctx, 0.96, col, ax, ay, 3.0 * hr, Math.max(1, 1.3 * hr));
          aCircle(ctx, 0.92, col, ax, ay, 1.1 * hr);
          if (!isMinimal && ac.tag) {
            const b = S.bars[ac.i], isRes = ac.kind === 'res';
            const yExt = b ? (yOf(isRes ? b.high : b.low) ?? ay) : ay;
            const baseY = isRes ? (Math.min(ay, yExt) - 16 * vr) : (Math.max(ay, yExt) + 16 * vr);
            const pw = Math.round((ctx.measureText ? ctx.measureText(ac.tag).width : ac.tag.length * 6.2 * hr) + padX * 2);
            rawTags.push({ ax, ay, baseY, pw, ph, col, tag: ac.tag, role: ac.role, isRes });
          }
        });
        if (rawTags.length) {
          const botSafe = Math.round((paneH - 6) * vr);
          const laid = layoutAnchorCallouts(rawTags, Math.round(6 * hr), Math.round(bm.width - 6 * hr), Math.round(8 * vr), Math.max(Math.round(40 * vr), botSafe), Math.round(4 * hr), Math.round(3 * vr));
          ctx.textAlign = 'center'; ctx.textBaseline = 'middle';
          laid.forEach((it) => {
            if (!it.showTag) return;
            const stemY0 = it.ay + (it.isRes ? -3.6 : 3.6) * vr, stemY1 = it.isRes ? (it.ry + it.ph) : it.ry;
            if ((it.isRes && stemY1 < stemY0 - 1) || (!it.isRes && stemY1 > stemY0 + 1)) {
              withCanvasAlpha(ctx, 0.34, () => { ctx.lineWidth = Math.max(1, 0.9 * hr); strokeLine(ctx, it.ax, stemY0, clamp(it.ax, it.rx + 4 * hr, it.rx + it.pw - 4 * hr), stemY1, it.col); });
            }
            drawSkelPill(ctx, it.rx, it.ry, it.pw, it.ph, rad, pal.card, it.col, lw, pal.isDark, fancy);
            aText(ctx, 0.95, it.col, it.tag, it.rx + it.pw * 0.5, it.ry + it.ph * 0.53);
          });
        }
      }

      if (pills.length) {
        const helperYs = Array.isArray(S.helperPrices)
          ? S.helperPrices.map((hp) => S.series.priceToCoordinate(hp)).filter((y) => y != null && Number.isFinite(y)) : [];
        pills.sort((a, b) => a.prio - b.prio);
        const capped = pills.slice(0, 5), pillH = S.pillLayer ? 18 : 15, stacked = layoutRightPills(capped, 8, Math.max(28, paneH - 10), S.pillLayer ? (pillH + 2) : (pillH + 3));
        if (S.pillLayer) {
          syncScalePillsDom(S.pillLayer, paneH, stacked);
          if (xLast != null && bm.width - xLast > 8 * hr) {
            ctx.save(); ctx.setLineDash(dashSoft);
            stacked.forEach((it) => {
              const yMid = Math.round(it.drawY * vr);
              withCanvasAlpha(ctx, 0.30, () => { ctx.lineWidth = Math.max(1, 0.9 * hr); strokeLine(ctx, xLast + 4 * hr, yMid, bm.width - hr, yMid, it.col); });
            });
            ctx.restore();
          }
        } else {
          ctx.font = `600 ${Math.max(9, Math.round(9.5 * vr))}px ui-monospace, SFMono-Regular, Consolas, sans-serif`;
          ctx.textBaseline = 'middle'; ctx.textAlign = 'right';
          const padX = Math.round(5 * hr), ph = Math.round(pillH * vr), rad = Math.round(3.5 * Math.min(hr, vr)), lw = Math.max(1, Math.round(hr)), helperShiftPx = Math.round(88 * hr);
          stacked.forEach((it) => {
            const pw = Math.round((ctx.measureText ? ctx.measureText(it.text).width : it.text.length * 6 * hr) + padX * 2);
            const dodgePx = helperYs.some((hy) => Math.abs(hy - it.drawY) < pillH + 3) ? helperShiftPx : 0;
            const rx = Math.max(Math.round(4 * hr), Math.round(bm.width - pw - edgePadPx - dodgePx)), ry = Math.round(it.drawY * vr - ph * 0.5), yMid = ry + ph * 0.5;
            if (xLast != null && rx - xLast > 10 * hr) { ctx.save(); ctx.setLineDash(dashSoft); withCanvasAlpha(ctx, 0.28, () => { ctx.lineWidth = Math.max(1, 0.9 * hr); strokeLine(ctx, xLast + 4 * hr, yMid, rx - 2 * hr, yMid, it.col); }); ctx.restore(); }
            drawSkelPill(ctx, rx, ry, pw, ph, rad, pal.card2, it.col, lw, pal.isDark, fancy);
            aText(ctx, 0.95, it.col, it.text, rx + pw - padX, ry + ph * 0.53);
          });
        }
      } else if (S.pillLayer) syncScalePillsDom(S.pillLayer, paneH, []);
      ctx.restore();
    }],
  ], opts, ready, (S) => ({
    autoscaleInfo(startLogical, endLogical) {
      const sk = S.skeleton, n = S.bars?.length || 0, env = S.showRails !== false ? sk?.envelope : null;
      if (!S.enabled || !sk || !n || sk.regime === 'INSUFFICIENT') return null;
      const i0 = clamp(Math.floor(Number.isFinite(startLogical) ? startLogical : 0), 0, n - 1), i1 = clamp(Math.ceil(Number.isFinite(endLogical) ? endLogical : (n - 1)), 0, n - 1);
      const tgs = (i1 >= n - 12 && Array.isArray(S.fusedStruct?.targets)) ? S.fusedStruct.targets : [];
      if (!env && !tgs.length) return null;
      let lo = Infinity, hi = -Infinity; const push = (v) => { if (Number.isFinite(v) && v > 0) { if (v < lo) lo = v; if (v > hi) hi = v; } };
      if (env) {
        const dUp = (Number.isFinite(env.upperWickPrice) && Number.isFinite(env.upperPrice) && env.upperWickPrice > env.upperPrice) ? (env.upperWickPrice - env.upperPrice) : 0;
        const dDn = (Number.isFinite(env.lowerWickPrice) && Number.isFinite(env.lowerPrice) && env.lowerPrice > env.lowerWickPrice) ? (env.lowerPrice - env.lowerWickPrice) : 0;
        for (let i = i0; i <= i1; i += 1) {
          const u = env.upper?.[i], d = env.lower?.[i];
          push(u); push(d); if (dUp > 0 && Number.isFinite(u)) push(u + dUp); if (dDn > 0 && Number.isFinite(d)) push(d - dDn);
        }
        if (S.showDefense !== false && i1 >= n - 10) push(sk.levels?.defensePrice);
      }
      if (tgs.length) { push(S.bars[n - 1]?.close ?? S.bars[n - 1]?.c); tgs.forEach((tg) => push(tg.price)); }
      if (!Number.isFinite(lo) || !Number.isFinite(hi)) return null;
      const padTop = Math.max((hi - lo) * 0.07, hi * 0.008), padBot = Math.max((hi - lo) * 0.10, hi * 0.011);
      return { priceRange: { minValue: Math.max(0.0001, lo - padBot), maxValue: hi + padTop } };
    },
  }));
}
