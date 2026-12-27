/** K线 v2 自适应快慢双轨骨架 v2 主图高质感图元（快慢双轨多空云带、包络轨、触点实证微签防碰撞与右侧三向避让胶囊签，纯 ESM，零裸色值）。 */
import { withCanvasAlpha } from './theme.js?v=0.9.77';
import { aCircle, aFill, aStroke, aText, clamp, collectRuns, drawOrb, fillQuad, makeBmPrimitive, roundRectPath, strokeLine, traceSmooth, visibleBounds } from './candle_trend_render.js?v=0.9.77';
import { layoutRightPills } from './overlay_lines.js?v=0.9.77';
import { drawSmoothLineRuns } from './sub_render.js?v=0.9.77';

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
const pickEnvelopeColor = (fam, dir, pal) => (fam === 'CHANNEL' ? (dir === 'bear' ? pal.down : pal.up) : ((fam === 'BOLL' || fam === 'BOX') ? pal.cyan : pal.dim));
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
  const ready = (S) => (S.enabled && S.skeleton && S.bars?.length && S.series ? S.chart?.timeScale?.() : null);
  const fastVisibleOf = (S) => S.showFast !== false && S.showTactical !== false;
  return makeBmPrimitive([
    ['bottom', (ctx, S, pal, hr, vr, _bm, ts) => {
      const sk = S.skeleton, n = S.bars.length; if (!sk || !n || sk.regime === 'NOISY' || sk.regime === 'INSUFFICIENT') return;
      const [i0, i1] = visibleBounds(ts, n); if (i1 <= i0) return;
      const env = S.showRails !== false ? sk.envelope : null, fancy = S.style !== 'classic';
      ctx.save();
      if (env && Array.isArray(env.upper) && Array.isArray(env.lower)) {
        const col = pickEnvelopeColor(sk.family, sk.direction, pal), fillA = fancy ? (pal.isDark ? 0.062 : 0.048) : 0.052;
        for (let i = Math.max(i0, env.startIdx || 0); i < Math.min(i1, env.endIdx ?? (n - 1)); i += 1) {
          const u0 = env.upper[i], d0 = env.lower[i], u1 = env.upper[i + 1], d1 = env.lower[i + 1];
          if (![u0, d0, u1, d1].every(Number.isFinite)) continue;
          const x0 = ts.logicalToCoordinate(i), x1 = ts.logicalToCoordinate(i + 1);
          const yU0 = S.series.priceToCoordinate(u0), yD0 = S.series.priceToCoordinate(d0), yU1 = S.series.priceToCoordinate(u1), yD1 = S.series.priceToCoordinate(d1);
          if ([x0, x1, yU0, yD0, yU1, yD1].some((v) => v == null)) continue;
          fillQuad(ctx, col, fillA, x0 * hr, yU0 * vr, x1 * hr, yU1 * vr, yD1 * vr, yD0 * vr);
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
      const sk = S.skeleton, n = S.bars.length; if (!sk || !n || sk.regime === 'INSUFFICIENT') return;
      const [i0, i1] = visibleBounds(ts, n); if (i1 < i0) return;
      const fancy = S.style !== 'classic', isEtf = !!S.isEtf, showFast = fastVisibleOf(S), paneH = mainPaneH(S.chart, bm.height / (vr || 1));
      const plotW = bm.width / (hr || 1), chipsInsetPx = S.chipsOpen ? Math.round((clamp(plotW * 0.18, 114, 156) + 6) * hr) : Math.round(6 * hr);
      const xOf = (idx) => { const c = ts.logicalToCoordinate(idx); return c == null ? null : c * hr; };
      const yOf = (p) => { const c = S.series.priceToCoordinate(p); return c == null ? null : c * vr; };
      const pills = [], addPill = (yPx, col, text, prio = 1) => {
        const yCss = yPx / (vr || 1);
        if (Number.isFinite(yCss) && yCss >= 6 && yCss <= paneH - 6) pills.push({ y: yCss, col, text, prio });
      };
      const dashSoft = [Math.max(2, Math.round(3.5 * hr)), Math.max(2, Math.round(3.5 * hr))];
      ctx.save(); ctx.lineCap = ctx.lineJoin = 'round';

      if (sk.regime === 'NOISY') {
        const badgeTxt = '当前股性散乱 · 无显著操盘线';
        ctx.font = `600 ${Math.max(9, Math.round(9.5 * vr))}px ui-monospace, SFMono-Regular, Consolas, sans-serif`;
        ctx.textBaseline = 'middle'; ctx.textAlign = 'right';
        const padX = Math.round(7 * hr), ph = Math.round(17 * vr), rad = Math.round(4 * Math.min(hr, vr));
        const pw = Math.round((ctx.measureText ? ctx.measureText(badgeTxt).width : badgeTxt.length * 10 * hr) + padX * 2);
        const rx = Math.max(Math.round(6 * hr), Math.round(bm.width - chipsInsetPx - pw - 4 * hr)), ry = Math.round(10 * vr);
        drawSkelPill(ctx, rx, ry, pw, ph, rad, pal.card2, pal.dim, Math.max(1, Math.round(hr)), pal.isDark, fancy);
        aText(ctx, 0.90, pal.dim, badgeTxt, rx + pw - padX, ry + ph * 0.53);
        ctx.restore();
        return;
      }

      const slowCol = pal.warn, fastCol = pal.accent;
      const env = S.showRails !== false ? sk.envelope : null;

      if (env && Array.isArray(env.upper) && Array.isArray(env.lower)) {
        const rCol = pickEnvelopeColor(sk.family, sk.direction, pal), sI = env.startIdx ?? 0, eI = env.endIdx ?? (n - 1);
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
          const yUp = yOf(sk.levels.upperPrice), yDn = yOf(sk.levels.lowerPrice);
          if (yUp != null) addPill(yUp, rCol, `${sk.levels.upperLabel} ${fmtP(sk.levels.upperPrice, isEtf)}`, 0);
          if (yDn != null) addPill(yDn, rCol, `${sk.levels.lowerLabel} ${fmtP(sk.levels.lowerPrice, isEtf)}`, 0);
        }
      } else if (sk.regime === 'TREND_MA' && sk.slowLine) {
        if (Array.isArray(sk.slowLine.values)) strokeContinuousRail(ctx, sk.slowLine.values, n, i0, i1, ts, S.series, hr, vr, slowCol, fancy ? 0.93 : 0.95, 2.25, 2.35, bm.width, pal.isDark, fancy);
        if (showFast && Array.isArray(sk.fastLine?.values)) strokeContinuousRail(ctx, sk.fastLine.values, n, i0, i1, ts, S.series, hr, vr, fastCol, fancy ? 0.88 : 0.92, 1.55, 1.85, bm.width, pal.isDark, fancy);
        const sl = sk.slowLine, fl = sk.fastLine, ySlow = yOf(sl.price);
        if (ySlow != null) addPill(ySlow, slowCol, `慢·${sl.label} ${fmtP(sl.price, isEtf)}`, 0);
        if (showFast && fl?.price != null) {
          const yFast = yOf(fl.price);
          if (yFast != null) addPill(yFast, fastCol, `快·${fl.label} ${fmtP(fl.price, isEtf)}`, 1);
        }
      }

      if (S.showDefense !== false && sk.levels?.defensePrice != null) {
        const defP = sk.levels.defensePrice, yDef = yOf(defP), dCol = sk.direction === 'bear' ? pal.up : pal.down;
        const xStart = xOf(Math.max(0, n - 8)), xEnd = Math.min(bm.width - chipsInsetPx, (xOf(n - 1) ?? (bm.width * 0.85)) + 16 * hr);
        if (yDef != null && xStart != null && xEnd > xStart) {
          ctx.save(); ctx.setLineDash([Math.max(2, Math.round(2.5 * hr)), Math.max(2, Math.round(2.5 * hr))]);
          withCanvasAlpha(ctx, 0.72, () => { ctx.lineWidth = Math.max(1, 1.15 * hr); strokeLine(ctx, xStart, yDef, xEnd, yDef, dCol); });
          ctx.restore();
          addPill(yDef, dCol, `${sk.levels.defenseLabel || '破底防守'} ${fmtP(defP, isEtf)}`, 2);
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
          const botSafe = Math.round((paneH - (S.chipsOpen ? 24 : 6)) * vr);
          const laid = layoutAnchorCallouts(rawTags, Math.round(6 * hr), Math.round(bm.width - chipsInsetPx - 6 * hr), Math.round(8 * vr), Math.max(Math.round(40 * vr), botSafe), Math.round(4 * hr), Math.round(3 * vr));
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
        const helperYs = (!S.chipsOpen && Array.isArray(S.helperPrices))
          ? S.helperPrices.map((hp) => S.series.priceToCoordinate(hp)).filter((y) => y != null && Number.isFinite(y)) : [];
        const structYs = Array.isArray(S.structPrices)
          ? S.structPrices.map((sp) => S.series.priceToCoordinate(sp)).filter((y) => y != null && Number.isFinite(y)) : [];
        pills.sort((a, b) => a.prio - b.prio);
        const capped = pills.slice(0, 5), pillH = 15, stacked = layoutRightPills(capped, 6, Math.max(26, paneH - 8), pillH + 3), xLast = xOf(n - 1);
        ctx.font = `600 ${Math.max(9, Math.round(9.5 * vr))}px ui-monospace, SFMono-Regular, Consolas, sans-serif`;
        ctx.textBaseline = 'middle'; ctx.textAlign = 'right';
        const padX = Math.round(5 * hr), ph = Math.round(pillH * vr), rad = Math.round(3.5 * Math.min(hr, vr)), lw = Math.max(1, Math.round(hr));
        const helperShiftPx = Math.round(88 * hr), structShiftPx = Math.round(104 * hr);
        stacked.forEach((it) => {
          const pw = Math.round((ctx.measureText ? ctx.measureText(it.text).width : it.text.length * 6 * hr) + padX * 2);
          const dodgePx = (helperYs.some((hy) => Math.abs(hy - it.drawY) < pillH + 3) ? helperShiftPx : 0) + (structYs.some((sy) => Math.abs(sy - it.drawY) < pillH + 4) ? structShiftPx : 0);
          const rx = Math.max(Math.round(4 * hr), Math.round(bm.width - pw - chipsInsetPx - dodgePx)), ry = Math.round(it.drawY * vr - ph * 0.5), yMid = ry + ph * 0.5;
          if (xLast != null && rx - xLast > 10 * hr) { ctx.save(); ctx.setLineDash(dashSoft); withCanvasAlpha(ctx, 0.28, () => { ctx.lineWidth = Math.max(1, 0.9 * hr); strokeLine(ctx, xLast + 4 * hr, yMid, rx - 2 * hr, yMid, it.col); }); ctx.restore(); }
          drawSkelPill(ctx, rx, ry, pw, ph, rad, pal.card2, it.col, lw, pal.isDark, fancy);
          aText(ctx, 0.95, it.col, it.text, rx + pw - padX, ry + ph * 0.53);
        });
      }
      ctx.restore();
    }],
  ], opts, ready, (S) => ({
    autoscaleInfo(startLogical, endLogical) {
      const sk = S.skeleton, n = S.bars?.length || 0, env = S.showRails !== false ? sk?.envelope : null;
      if (!S.enabled || !env || !n || sk.regime === 'NOISY' || sk.regime === 'INSUFFICIENT') return null;
      const i0 = clamp(Math.floor(Number.isFinite(startLogical) ? startLogical : 0), 0, n - 1), i1 = clamp(Math.ceil(Number.isFinite(endLogical) ? endLogical : (n - 1)), 0, n - 1);
      let lo = Infinity, hi = -Infinity; const push = (v) => { if (Number.isFinite(v) && v > 0) { if (v < lo) lo = v; if (v > hi) hi = v; } };
      for (let i = i0; i <= i1; i += 1) { push(env.upper?.[i]); push(env.lower?.[i]); }
      if (S.showDefense !== false && i1 >= n - 10) push(sk.levels?.defensePrice);
      if (!Number.isFinite(lo) || !Number.isFinite(hi)) return null;
      const padTop = Math.max((hi - lo) * 0.07, hi * 0.008), padBot = Math.max((hi - lo) * 0.10, hi * 0.011);
      return { priceRange: { minValue: Math.max(0.0001, lo - padBot), maxValue: hi + padTop } };
    },
  }));
}
