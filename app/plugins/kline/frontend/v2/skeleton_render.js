/** K线 v2 自适应操盘骨架主图高质感图元（因果动态均线分段、箱体/对数通道/布林包络、回踩实证锚点与右侧避让胶囊签，纯 ESM，零裸色值）。 */
import { withCanvasAlpha } from './theme.js?v=0.9.73';
import { aCircle, aFill, aStroke, aText, clamp, collectRuns, drawOrb, fillQuad, makeBmPrimitive, roundRectPath, strokeLine, strokeSmoothDepthRun, visibleBounds } from './candle_trend_render.js?v=0.9.73';
import { layoutRightPills } from './overlay_lines.js?v=0.9.73';
import { drawSmoothLineRuns } from './sub_render.js?v=0.9.73';

const fmtP = (v, isEtf) => (Number.isFinite(v) ? Number(v).toFixed(isEtf ? 3 : 2) : '');
const mainPaneH = (ch, fb) => { try { const h = ch?.panes?.()?.[0]?.getHeight?.(); if (h > 0) return h; } catch {} return fb; };

function pickFamilyColor(fam, dir, pal) {
  if (fam === 'SYSTEM') return pal.warn;
  if (fam === 'FIB') return pal.purple;
  if (fam === 'MA') return pal.accent;
  if (fam === 'BOLL' || fam === 'BOX') return pal.cyan;
  if (fam === 'CHANNEL') return dir === 'bear' ? pal.down : pal.up;
  return pal.dim;
}

function drawSkelPill(ctx, rx, ry, pw, ph, rad, bg, col, lw, isDark, fancy) {
  aFill(ctx, fancy ? (isDark ? 0.88 : 0.92) : 0.92, bg, () => roundRectPath(ctx, rx, ry, pw, ph, rad));
  if (fancy) aFill(ctx, isDark ? 0.17 : 0.12, col, () => roundRectPath(ctx, rx, ry, pw, ph, rad));
  aStroke(ctx, fancy ? 0.72 : 0.84, col, lw, () => roundRectPath(ctx, rx + 0.5, ry + 0.5, Math.max(1, pw - 1), Math.max(1, ph - 1), rad));
}

export function createSkeletonPrimitive(opts) {
  const ready = (S) => (S.enabled && S.skeleton && S.bars?.length && S.series ? S.chart?.timeScale?.() : null);
  return makeBmPrimitive([
    ['bottom', (ctx, S, pal, hr, vr, bm, ts) => {
      const sk = S.skeleton, n = S.bars.length; if (!sk || !n) return;
      const [i0, i1] = visibleBounds(ts, n); if (i1 <= i0) return;
      const env = S.showRails !== false ? sk.envelope : null, fancy = S.style !== 'classic';
      ctx.save();
      if (env && Array.isArray(env.upper) && Array.isArray(env.lower)) {
        const col = pickFamilyColor(sk.family, sk.direction, pal);
        const fillA = fancy ? (pal.isDark ? 0.068 : 0.052) : 0.055;
        for (let i = Math.max(i0, env.startIdx || 0); i < Math.min(i1, env.endIdx ?? (n - 1)); i += 1) {
          const u0 = env.upper[i], d0 = env.lower[i], u1 = env.upper[i + 1], d1 = env.lower[i + 1];
          if (![u0, d0, u1, d1].every(Number.isFinite)) continue;
          const x0 = ts.logicalToCoordinate(i), x1 = ts.logicalToCoordinate(i + 1);
          const yU0 = S.series.priceToCoordinate(u0), yD0 = S.series.priceToCoordinate(d0), yU1 = S.series.priceToCoordinate(u1), yD1 = S.series.priceToCoordinate(d1);
          if ([x0, x1, yU0, yD0, yU1, yD1].some((v) => v == null)) continue;
          fillQuad(ctx, col, fillA, x0 * hr, yU0 * vr, x1 * hr, yU1 * vr, yD1 * vr, yD0 * vr);
        }
      } else if (fancy && sk.regime === 'TREND_MA' && sk.segments?.length) {
        const curSeg = sk.segments[sk.segments.length - 1], col = curSeg.dir === 'bear' ? pal.down : pal.up;
        const moatA = pal.isDark ? 0.085 : 0.065;
        for (let i = Math.max(i0, curSeg.from); i < Math.min(i1, curSeg.to); i += 1) {
          const v0 = curSeg.values?.[i], v1 = curSeg.values?.[i + 1], b0 = S.bars[i], b1 = S.bars[i + 1];
          if (!Number.isFinite(v0) || !Number.isFinite(v1) || !b0 || !b1) continue;
          const x0 = ts.logicalToCoordinate(i), x1 = ts.logicalToCoordinate(i + 1);
          const ys0 = S.series.priceToCoordinate(v0), ys1 = S.series.priceToCoordinate(v1);
          const ym0 = S.series.priceToCoordinate((b0.open + b0.close) * 0.5), ym1 = S.series.priceToCoordinate((b1.open + b1.close) * 0.5);
          if ([x0, x1, ys0, ys1, ym0, ym1].some((v) => v == null)) continue;
          fillQuad(ctx, col, moatA, x0 * hr, ys0 * vr, x1 * hr, ys1 * vr, ym1 * vr, ym0 * vr);
        }
      }
      ctx.restore();
    }],
    ['normal', (ctx, S, pal, hr, vr, bm, ts) => {
      const sk = S.skeleton, n = S.bars.length; if (!sk || !n) return;
      const [i0, i1] = visibleBounds(ts, n); if (i1 < i0) return;
      const fancy = S.style !== 'classic', isEtf = !!S.isEtf, paneH = mainPaneH(S.chart, bm.height / (vr || 1));
      const plotW = bm.width / (hr || 1), chipsInsetPx = S.chipsOpen ? Math.round((clamp(plotW * 0.18, 114, 156) + 6) * hr) : Math.round(4 * hr);
      const xOf = (idx) => { const c = ts.logicalToCoordinate(idx); return c == null ? null : c * hr; };
      const yOf = (p) => { const c = S.series.priceToCoordinate(p); return c == null ? null : c * vr; };
      const pills = [], addPill = (yPx, col, text, prio = 1) => {
        const yCss = yPx / (vr || 1);
        if (Number.isFinite(yCss) && yCss >= 6 && yCss <= paneH - 6) pills.push({ y: yCss, col, text, prio });
      };
      const dashSoft = [Math.max(2, Math.round(3.5 * hr)), Math.max(2, Math.round(3.5 * hr))];
      const dashTrail = [Math.max(2, Math.round(5 * hr)), Math.max(2, Math.round(3 * hr))];
      ctx.save(); ctx.lineCap = ctx.lineJoin = 'round';

      // 1. 绘制箱体 / 通道 / 布林上下包络轨与中轴
      const env = S.showRails !== false ? sk.envelope : null;
      if (env && Array.isArray(env.upper) && Array.isArray(env.lower)) {
        const rCol = pickFamilyColor(sk.family, sk.direction, pal);
        drawSmoothLineRuns(ctx, env.upper, n, i0, i1, ts, S.series, hr, vr, rCol, fancy ? 0.84 : 0.9, 1.5, { orbR: 1.9, bmW: bm.width, isDark: pal.isDark });
        drawSmoothLineRuns(ctx, env.lower, n, i0, i1, ts, S.series, hr, vr, rCol, fancy ? 0.84 : 0.9, 1.5, { orbR: 1.9, bmW: bm.width, isDark: pal.isDark });
        if (Array.isArray(env.mid)) drawSmoothLineRuns(ctx, env.mid, n, i0, i1, ts, S.series, hr, vr, rCol, fancy ? 0.48 : 0.56, 1.15, { dash: dashSoft });
        if (sk.levels) {
          const yUp = yOf(sk.levels.upperPrice), yDn = yOf(sk.levels.lowerPrice);
          if (yUp != null) addPill(yUp, rCol, `${sk.levels.upperLabel} ${fmtP(sk.levels.upperPrice, isEtf)}`, 0);
          if (yDn != null) addPill(yDn, rCol, `${sk.levels.lowerLabel} ${fmtP(sk.levels.lowerPrice, isEtf)}`, 0);
        }
      }

      // 2. 绘制因果分段主操盘线与换锚节点（包络态不重复叠画同中轴实线）
      const segs = sk.segments || [];
      segs.forEach((seg, sIdx) => {
        const isCur = sIdx === segs.length - 1;
        if (isCur && env) return;
        const col = pickFamilyColor(seg.family, seg.dir, pal);
        const runs = collectRuns(seg.values, n, Math.max(i0, seg.from - 1), Math.min(i1, seg.to), ts, S.series, hr, vr);
        runs.forEach((run, rIdx) => {
          const isEnd = isCur && rIdx === runs.length - 1;
          if (!fancy) {
            if (run.length >= 2) aStroke(ctx, isCur ? 0.92 : 0.45, col, Math.max(1, Math.round((isCur ? 1.8 : 1.2) * hr)), () => {
              ctx.beginPath(); ctx.moveTo(run[0].x, run[0].y); for (let k = 1; k < run.length; k += 1) ctx.lineTo(run[k].x, run[k].y);
            });
          } else {
            strokeSmoothDepthRun(ctx, run, col, bm.width, {
              minA: isCur ? 0.44 : 0.20, maxA: isCur ? 0.94 : 0.42,
              minW: isCur ? 1.15 : 0.85, maxW: isCur ? 2.15 : 1.2,
              hr, halo: isCur, orbR: isEnd ? 2.3 * hr : 0, isDark: pal.isDark,
            });
          }
        });
        // 换锚转折节点微标
        if (sIdx > 0 && seg.from >= i0 && seg.from <= i1) {
          const sx = xOf(seg.from), sv = seg.values?.[seg.from], sy = sv != null ? yOf(sv) : null;
          if (sx != null && sy != null && sx >= 8 * hr && sx <= bm.width - 16 * hr) {
            aCircle(ctx, 0.92, pal.card, sx, sy, 3.1 * hr);
            aCircle(ctx, 0.95, col, sx, sy, 3.1 * hr, Math.max(1, 1.2 * hr));
          }
        }
      });

      // 3. 主图右侧主操盘线签或弱契合散乱提示签
      if (sk.regime === 'NOISY') {
        const lastC = S.bars[n - 1]?.close, yLast = lastC != null ? yOf(lastC) : null;
        if (yLast != null) addPill(yLast - 18 * vr, pal.dim, `股性散乱·弱契合(${Math.round(sk.score)}分)`, 1);
      } else if (!env && sk.levels?.primaryPrice != null) {
        const pCol = pickFamilyColor(sk.family, sk.direction, pal), yP = yOf(sk.levels.primaryPrice);
        if (yP != null) addPill(yP, pCol, `${sk.winnerLabel} ${fmtP(sk.levels.primaryPrice, isEtf)}`, 0);
      }

      // 4. 主升加速乖离过热时的短线战术护航虚线
      if (S.showTactical !== false && sk.tactical && Array.isArray(sk.tactical.values)) {
        drawSmoothLineRuns(ctx, sk.tactical.values, n, i0, i1, ts, S.series, hr, vr, pal.mfYellow, 0.86, 1.35, { dash: dashTrail, orbR: 1.8, bmW: bm.width, isDark: pal.isDark });
        const yTac = yOf(sk.tactical.price);
        if (yTac != null) addPill(yTac, pal.mfYellow, `护航·${sk.tactical.label} ${fmtP(sk.tactical.price, isEtf)}`, 1);
      }

      // 5. 1R 破位防守短横标与胶囊签
      if (S.showDefense !== false && sk.levels?.defensePrice != null && sk.regime !== 'NOISY') {
        const defP = sk.levels.defensePrice, yDef = yOf(defP), dCol = sk.direction === 'bear' ? pal.up : pal.down;
        const xStart = xOf(Math.max(0, n - 8)), xEnd = Math.min(bm.width - chipsInsetPx, (xOf(n - 1) ?? (bm.width * 0.85)) + 16 * hr);
        if (yDef != null && xStart != null && xEnd > xStart) {
          ctx.save(); ctx.setLineDash([Math.max(2, Math.round(2.5 * hr)), Math.max(2, Math.round(2.5 * hr))]);
          withCanvasAlpha(ctx, 0.72, () => { ctx.lineWidth = Math.max(1, 1.15 * hr); strokeLine(ctx, xStart, yDef, xEnd, yDef, dCol); });
          ctx.restore();
          addPill(yDef, dCol, `${sk.levels.defenseLabel || '防守'} ${fmtP(defP, isEtf)}`, 2);
        }
      }

      // 6. 因果回踩/受阻实证锚点序号环（1, 2, 3...）
      if (S.showAnchors !== false && Array.isArray(sk.anchors) && sk.anchors.length) {
        const aCol = pickFamilyColor(sk.family, sk.direction, pal);
        ctx.font = `600 ${Math.max(8, Math.round(8.5 * Math.min(hr, vr)))}px ui-monospace, SFMono-Regular, Consolas, sans-serif`;
        ctx.textAlign = 'center'; ctx.textBaseline = 'middle';
        sk.anchors.forEach((ac) => {
          if (ac.i < i0 || ac.i > i1) return;
          const ax = xOf(ac.i), ay = yOf(ac.linePrice ?? ac.price);
          if (ax == null || ay == null || ax < 6 * hr || ax > bm.width - 10 * hr) return;
          const isRes = ac.kind === 'res', ringCol = isRes ? pal.warn : aCol;
          aCircle(ctx, 0.90, pal.card, ax, ay, 2.8 * hr);
          aCircle(ctx, 0.94, ringCol, ax, ay, 2.8 * hr, Math.max(1, 1.2 * hr));
          aText(ctx, 0.88, ringCol, String(ac.ord), ax, ay + (isRes ? -9.5 : 9.5) * vr);
        });
      }

      // 7. 右侧胶囊统一防重叠堆叠与避让筹码墙/交易辅助线/结构划线胶囊
      if (pills.length) {
        const helperYs = (!S.chipsOpen && Array.isArray(S.helperPrices))
          ? S.helperPrices.map((hp) => S.series.priceToCoordinate(hp)).filter((y) => y != null && Number.isFinite(y))
          : [];
        const structYs = Array.isArray(S.structPrices)
          ? S.structPrices.map((sp) => S.series.priceToCoordinate(sp)).filter((y) => y != null && Number.isFinite(y))
          : [];
        pills.sort((a, b) => a.prio - b.prio);
        const capped = pills.slice(0, 5), pillH = 15, stacked = layoutRightPills(capped, 6, Math.max(26, paneH - 6), pillH);
        ctx.font = `600 ${Math.max(9, Math.round(9.5 * vr))}px ui-monospace, SFMono-Regular, Consolas, sans-serif`;
        ctx.textBaseline = 'middle'; ctx.textAlign = 'right';
        const padX = Math.round(5 * hr), ph = Math.round(pillH * vr), rad = Math.round(3.5 * Math.min(hr, vr)), lw = Math.max(1, Math.round(hr));
        const helperShiftPx = Math.round(88 * hr), structShiftPx = Math.round(104 * hr);
        stacked.forEach((it) => {
          const pw = Math.round((ctx.measureText ? ctx.measureText(it.text).width : it.text.length * 6 * hr) + padX * 2);
          const nearHelper = helperYs.some((hy) => Math.abs(hy - it.drawY) < pillH + 3);
          const nearStruct = structYs.some((sy) => Math.abs(sy - it.drawY) < pillH + 4);
          const dodgePx = (nearHelper ? helperShiftPx : 0) + (nearStruct ? structShiftPx : 0);
          const rx = Math.max(Math.round(4 * hr), Math.round(bm.width - pw - chipsInsetPx - dodgePx));
          const ry = Math.round(it.drawY * vr - ph * 0.5);
          drawSkelPill(ctx, rx, ry, pw, ph, rad, pal.card2, it.col, lw, pal.isDark, fancy);
          aText(ctx, 0.95, it.col, it.text, rx + pw - padX, ry + ph * 0.53);
        });
      }
      ctx.restore();
    }],
  ], opts, ready);
}
