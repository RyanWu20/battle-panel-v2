/** K线 v2「历史买点复盘（B1/B2）」主图图元与悬停摘要卡（观察带 + B1·首/淡小点/B2/B1✗ + 零裸色主题合规）。 */
import { d8Of, esc, fmt, fmtDateWeek, fmtPct, mkEl, withCanvasAlpha } from './theme.js?v=0.9.80';
import { aCircle, aFill, aStroke, aText, barSpacing, clamp, makeBmPrimitive, roundRectPath, strokeLine, visibleBounds } from './candle_trend_render.js?v=0.9.80';
import { formatBuyReplaySummary, HORIZONS } from './buy_replay_calc.js?v=0.9.80';

const STYLE_ID = 'klv2-buy-replay-css';
const TIP_CSS = `
.klv2-brep-tip{position:absolute;z-index:84;max-width:320px;padding:8px 10px;border-radius:var(--r-base-sm);border:1px solid color-mix(in srgb,var(--accent) 42%,var(--line));background:color-mix(in srgb,var(--card) 94%,transparent);box-shadow:var(--shadow-pop);backdrop-filter:var(--pop-blur);color:var(--fg);font-size:11px;line-height:1.42;pointer-events:none;display:flex;flex-direction:column;gap:5px;font-variant-numeric:tabular-nums;}
.klv2-brep-tip[hidden]{display:none !important;}
.klv2-br-hd{display:flex;align-items:center;justify-content:space-between;gap:6px;flex-wrap:wrap;font-weight:700;color:var(--fg-strong);}
.klv2-br-pill{display:inline-flex;align-items:center;padding:1px 6px;border-radius:var(--r-base-sm);font-size:11px;font-weight:700;}
.klv2-br-pill.is-b2{background:var(--up-bg);color:var(--up-ink);border:1px solid color-mix(in srgb,var(--up) 45%,transparent);}
.klv2-br-pill.is-b1{background:var(--warn-bg);color:var(--warn-ink);border:1px solid color-mix(in srgb,var(--warn) 45%,transparent);}
.klv2-br-pill.is-fail{background:var(--card2);color:var(--dim);border:1px solid var(--line);}
.klv2-br-adj{font-family:var(--font-mono);font-size:11px;color:var(--dim);font-weight:500;} .klv2-br-adj.is-warn{color:var(--warn-ink);} .klv2-br-meta{color:var(--dim);font-size:11px;}
.klv2-br-rets{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:4px;padding:4px 6px;border-radius:var(--r-base-sm);background:var(--card2);border:1px solid var(--line-soft);}
.klv2-br-cell{display:flex;flex-direction:column;gap:1px;}
.klv2-br-k{font-size:11px;color:var(--dim);font-family:var(--font-mono);} .klv2-br-v{font-family:var(--font-num);font-size:11px;font-weight:700;color:var(--fg-strong);}
.klv2-br-v.is-up{color:var(--up);} .klv2-br-v.is-down{color:var(--down);} .klv2-br-foot{padding-top:4px;border-top:1px dashed var(--line-soft);font-size:11px;color:var(--dim);}
`;

const fmtSpanDates = (a, b) => {
  const sa = d8Of(a), sb = d8Of(b);
  if (!sb || sb === sa) return fmtDateWeek(sa || a) || '—';
  const sameYr = sa.length === 8 && sb.length === 8 && sa.slice(0, 4) === sb.slice(0, 4);
  return `${fmtDateWeek(sa, sameYr)} → ${fmtDateWeek(sb, sameYr)}`;
};
const mainPaneH = (ch, fb) => { try { const h = ch?.panes?.()?.[0]?.getHeight?.(); if (h > 0) return h; } catch {} return fb; };

function layoutMarkerPills(cands, minX, maxX, minY, maxY) {
  const placed = [], out = [];
  const overlaps = (x0, x1, y0, y1) => placed.some((p) => !(x1 + 3 <= p.x0 || x0 - 3 >= p.x1 || y1 + 2 <= p.y0 || y0 - 2 >= p.y1));
  const sorted = cands.slice().sort((a, b) => (a.prio - b.prio) || (a.idx - b.idx));
  for (const it of sorted) {
    const hw = it.pw * 0.5, cx = clamp(it.ax, minX + hw, Math.max(minX + hw, maxX - hw)), x0 = Math.round(cx - hw), x1 = x0 + it.pw;
    let chosenY = null;
    for (let tier = 0; tier < 3; tier += 1) {
      const y0 = Math.round(clamp(it.baseY + tier * (it.ph + 3), minY, Math.max(minY, maxY - it.ph))), y1 = y0 + it.ph;
      if (!overlaps(x0, x1, y0, y1)) { chosenY = y0; placed.push({ x0, x1, y0, y1 }); break; }
    }
    out.push({ ...it, rx: x0, ry: chosenY ?? Math.round(clamp(it.baseY, minY, Math.max(minY, maxY - it.ph))), showPill: chosenY != null });
  }
  return out;
}

export function createBuyReplayPrimitive(opts) {
  const ready = (S) => ((S.enabled && S.replay?.available && Array.isArray(S.bars) && S.bars.length && S.series) ? S.chart?.timeScale?.() : null);
  return makeBmPrimitive([
    ['bottom', (ctx, S, pal, hr, vr, bm, ts) => {
      const eps = S.replay?.episodes || [], bars = S.bars, n = bars.length, [i0, i1] = visibleBounds(ts, n);
      if (!eps.length || i1 < i0) return;
      const showFailed = S.showFailed !== false, sp = barSpacing(ts), padX = Math.max(2, Math.min(8, sp * 0.36)) * hr;
      const paneBottom = mainPaneH(S.chart, bm.height / (vr || 1)) * vr - 6 * vr;
      ctx.save();
      for (const ep of eps) {
        if (ep.outcome === 'failed' && !showFailed) continue;
        const sIdx = ep.startIdx, eIdx = Math.max(sIdx, ep.endBandIdx ?? sIdx);
        if (eIdx < i0 || sIdx > i1) continue;
        const k0 = Math.max(i0, sIdx), k1 = Math.min(i1, eIdx), x0 = ts.logicalToCoordinate(k0), x1 = ts.logicalToCoordinate(k1);
        if (x0 == null || x1 == null) continue;
        let minLo = Infinity;
        for (let k = k0; k <= k1; k += 1) if (Number.isFinite(bars[k]?.low) && bars[k].low < minLo) minLo = bars[k].low;
        if (!Number.isFinite(minLo)) continue;
        const yLo = S.series.priceToCoordinate(minLo), yInvRaw = Number.isFinite(ep.invalidPrice) ? S.series.priceToCoordinate(ep.invalidPrice) : null;
        if (yLo == null) continue;
        const isFail = ep.outcome === 'failed', isB2 = ep.outcome === 'confirmed_b2', col = isFail ? pal.dim : (isB2 ? pal.up : pal.warn);
        const topPx = clamp(yLo * vr + 2 * vr, 8 * vr, paneBottom - 6 * vr);
        const invPx = yInvRaw != null ? clamp(yInvRaw * vr, topPx + 5 * vr, Math.min(paneBottom, topPx + 18 * vr)) : Math.min(paneBottom, topPx + 7 * vr);
        const left = Math.round(x0 * hr - padX), width = Math.max(Math.round(4 * hr), Math.round(x1 * hr + padX) - left), height = Math.max(Math.round(4 * vr), Math.round(invPx - topPx));
        if (eIdx > sIdx || ep.status === 'OPEN') {
          aFill(ctx, pal.isDark ? 0.115 : 0.09, col, () => roundRectPath(ctx, left, topPx, width, height, 2.5 * Math.min(hr, vr)));
          ctx.save(); ctx.setLineDash([Math.max(2, Math.round(3 * hr)), Math.max(2, Math.round(3 * hr))]);
          withCanvasAlpha(ctx, isFail ? 0.34 : 0.44, () => { ctx.lineWidth = Math.max(1, 0.95 * hr); strokeLine(ctx, left, Math.round(topPx + height), left + width, Math.round(topPx + height), col); });
          ctx.restore();
        }
        if (Array.isArray(ep.rawDays) && ep.rawDays.length > 1) {
          for (let r = 1; r < ep.rawDays.length; r += 1) {
            const dIdx = ep.rawDays[r]; if (dIdx < i0 || dIdx > i1) continue;
            const dx = ts.logicalToCoordinate(dIdx); if (dx != null) aCircle(ctx, isFail ? 0.45 : 0.62, col, dx * hr, topPx + height * 0.5, Math.max(1.4, 1.8 * hr));
          }
        }
      }
      ctx.restore();
    }],
    ['normal', (ctx, S, pal, hr, vr, bm, ts) => {
      S._hits = [];
      const eps = S.replay?.episodes || [], sbList = S.replay?.standaloneB2 || [], bars = S.bars, n = bars.length;
      const [i0, i1] = visibleBounds(ts, n); if (i1 < i0) return;
      const showFailed = S.showFailed !== false, sp = barSpacing(ts), dense = sp < 4;
      const paneH = mainPaneH(S.chart, bm.height / (vr || 1)), maxY = (paneH - 4) * vr, minY = 12 * vr, maxX = bm.width - 4 * hr;
      const fontPx = Math.max(11, Math.round(11 * vr)), ph = Math.round(16 * vr), padX = Math.round(5.5 * hr), rad = Math.round(3.5 * Math.min(hr, vr));
      ctx.save(); ctx.font = `700 ${fontPx}px sans-serif`; ctx.textAlign = 'center'; ctx.textBaseline = 'middle';
      const measureW = (txt) => Math.round((ctx.measureText ? ctx.measureText(txt).width : txt.length * 7 * hr) + padX * 2);
      const pillCands = [], pushHit = (x0, y0, x1, y1, kind, item, anchorIdx) => S._hits.push({ x0: x0 / hr, y0: y0 / vr, x1: x1 / hr, y1: y1 / vr, cx: ((x0 + x1) * 0.5) / hr, cy: ((y0 + y1) * 0.5) / vr, kind, item, anchorIdx });

      for (const ep of eps) {
        if (ep.outcome === 'failed' && !showFailed) continue;
        const sIdx = ep.startIdx;
        if (ep.outcome === 'confirmed_b2') {
          if (sIdx >= i0 && sIdx <= i1) {
            const sx = ts.logicalToCoordinate(sIdx), sy = S.series.priceToCoordinate(bars[sIdx]?.low);
            if (sx != null && sy != null) {
              const dx = sx * hr, dy = clamp(sy * vr + 7 * vr, minY, maxY), dr = Math.max(2.4, 2.8 * hr);
              aCircle(ctx, 0.22, pal.warn, dx, dy, dr * 1.75); aCircle(ctx, 0.80, pal.warn, dx, dy, dr);
              pushHit(dx - 7 * hr, dy - 7 * vr, dx + 7 * hr, dy + 7 * vr, 'b1_dot', ep, sIdx);
            }
          }
          const bIdx = ep.b2Idx;
          if (bIdx != null && bIdx >= i0 && bIdx <= i1) {
            const bx = ts.logicalToCoordinate(bIdx), by = S.series.priceToCoordinate(bars[bIdx]?.low);
            if (bx != null && by != null) {
              if (dense) { const dx = bx * hr, dy = clamp(by * vr + 7 * vr, minY, maxY); aCircle(ctx, 0.92, pal.up, dx, dy, Math.max(2.5, 2.9 * hr)); pushHit(dx - 6 * hr, dy - 6 * vr, dx + 6 * hr, dy + 6 * vr, 'b2', ep, bIdx); }
              else pillCands.push({ idx: bIdx, ax: bx * hr, tipY: by * vr + 3 * vr, baseY: by * vr + 8 * vr, pw: measureW('B2'), ph, label: 'B2', tone: 'b2', prio: 0, ep, kind: 'b2' });
            }
          }
        } else if (sIdx >= i0 && sIdx <= i1) {
          const sx = ts.logicalToCoordinate(sIdx), sy = S.series.priceToCoordinate(bars[sIdx]?.low);
          if (sx != null && sy != null) {
            const isFail = ep.outcome === 'failed', lbl = isFail ? 'B1✗' : 'B1·首';
            if (dense) { const dx = sx * hr, dy = clamp(sy * vr + 7 * vr, minY, maxY); aCircle(ctx, isFail ? 0.65 : 0.86, isFail ? pal.dim : pal.warn, dx, dy, Math.max(2.2, 2.5 * hr)); pushHit(dx - 6 * hr, dy - 6 * vr, dx + 6 * hr, dy + 6 * vr, isFail ? 'failed' : 'b1_first', ep, sIdx); }
            else pillCands.push({ idx: sIdx, ax: sx * hr, tipY: sy * vr + 3 * vr, baseY: sy * vr + 8 * vr, pw: measureW(lbl), ph, label: lbl, tone: isFail ? 'fail' : 'b1', prio: isFail ? 2 : 1, ep, kind: isFail ? 'failed' : 'b1_first' });
          }
          if (ep.outcome === 'failed' && ep.failIdx != null && ep.failIdx > sIdx && ep.failIdx >= i0 && ep.failIdx <= i1) {
            const fx = ts.logicalToCoordinate(ep.failIdx), fy = S.series.priceToCoordinate(bars[ep.failIdx]?.low);
            if (fx != null && fy != null) aCircle(ctx, 0.52, pal.dim, fx * hr, clamp(fy * vr + 6 * vr, minY, maxY), Math.max(1.8, 2.1 * hr));
          }
        }
      }
      for (const sb of sbList) {
        const bIdx = sb.b2Idx; if (bIdx < i0 || bIdx > i1) continue;
        const bx = ts.logicalToCoordinate(bIdx), by = S.series.priceToCoordinate(bars[bIdx]?.low);
        if (bx == null || by == null) continue;
        if (dense) { const dx = bx * hr, dy = clamp(by * vr + 7 * vr, minY, maxY); aCircle(ctx, 0.78, pal.signalMain || pal.up, dx, dy, Math.max(2.2, 2.5 * hr)); pushHit(dx - 6 * hr, dy - 6 * vr, dx + 6 * hr, dy + 6 * vr, 'standalone_b2', sb, bIdx); }
        else pillCands.push({ idx: bIdx, ax: bx * hr, tipY: by * vr + 3 * vr, baseY: by * vr + 8 * vr, pw: measureW('B2'), ph, label: 'B2', tone: 'sb2', prio: 1, ep: sb, kind: 'standalone_b2' });
      }

      const placed = layoutMarkerPills(pillCands, 4 * hr, maxX, minY, maxY);
      for (const p of placed) {
        const isB2 = p.tone === 'b2', isSb2 = p.tone === 'sb2', isFail = p.tone === 'fail';
        const strokeC = isB2 ? pal.up : (isSb2 ? (pal.signalMain || pal.up) : (isFail ? pal.dim : pal.warn));
        const fillC = isB2 ? (pal.upBg || pal.card2) : (isSb2 ? pal.card : (isFail ? pal.card2 : (pal.warnBg || pal.card2)));
        const txtC = isB2 || isSb2 ? (pal.upInk || pal.up) : (isFail ? pal.dim : (pal.warnInk || pal.warn));
        if (!p.showPill) {
          aCircle(ctx, 0.82, strokeC, p.ax, p.ry + p.ph * 0.5, Math.max(2.3, 2.6 * hr));
          pushHit(p.ax - 6 * hr, p.ry, p.ax + 6 * hr, p.ry + p.ph, p.kind, p.ep, p.idx);
          continue;
        }
        if (!isFail) {
          const tipX = clamp(p.ax, p.rx + 4 * hr, p.rx + p.pw - 4 * hr), ty = Math.min(p.ry - 3.5 * vr, p.tipY);
          aFill(ctx, isB2 ? 0.92 : 0.72, strokeC, () => { ctx.beginPath(); ctx.moveTo(tipX, ty); ctx.lineTo(tipX - 3.2 * hr, p.ry + 0.5); ctx.lineTo(tipX + 3.2 * hr, p.ry + 0.5); ctx.closePath(); });
        }
        aFill(ctx, pal.isDark ? 0.92 : 0.95, fillC, () => roundRectPath(ctx, p.rx, p.ry, p.pw, p.ph, rad));
        aStroke(ctx, isFail ? 0.58 : 0.88, strokeC, Math.max(1, (isB2 ? 1.25 : 1) * hr), () => roundRectPath(ctx, p.rx + 0.5, p.ry + 0.5, Math.max(1, p.pw - 1), Math.max(1, p.ph - 1), rad));
        aText(ctx, isFail ? 0.86 : 0.98, txtC, p.label, p.rx + p.pw * 0.5, p.ry + p.ph * 0.52);
        pushHit(p.rx, p.ry, p.rx + p.pw, p.ry + p.ph, p.kind, p.ep, p.idx);
      }
      ctx.restore();
    }],
  ], { _hits: [], ...(opts || {}) }, ready, (S) => ({
    getHitBoxes: () => (Array.isArray(S._hits) ? S._hits.slice() : []),
    hitTest(xCss, yCss, barIdx = -1) {
      if (!S.enabled || !Array.isArray(S._hits) || !S._hits.length) return null;
      if (Number.isFinite(xCss) && Number.isFinite(yCss)) {
        let best = null, bestD = Infinity;
        for (const h of S._hits) if (xCss >= h.x0 - 6 && xCss <= h.x1 + 6 && yCss >= h.y0 - 6 && yCss <= h.y1 + 6) { const d = Math.hypot(xCss - h.cx, yCss - h.cy); if (d < bestD) { best = h; bestD = d; } }
        if (best) return best;
      }
      if (barIdx >= 0 && Number.isFinite(yCss)) {
        const byBar = S._hits.find((h) => h.anchorIdx === barIdx && Math.abs(yCss - h.cy) <= 36);
        if (byBar) return byBar;
      }
      return null;
    },
  }));
}

export function buildBuyReplayTipHtml(hit, summary, isEtf = false) {
  if (!hit?.item) return '';
  const it = hit.item, dec = isEtf ? 3 : 2, sum = summary || {}, adjCls = sum.isQfq === false ? 'klv2-br-adj is-warn' : 'klv2-br-adj';
  const isSb2 = it.origin === 'standalone', isB2 = isSb2 || it.outcome === 'confirmed_b2', isFail = it.outcome === 'failed';
  const badgeTxt = isSb2 ? 'B2 独立转强' : (it.outcome === 'confirmed_b2' ? 'B1 → B2 升级确认' : (isFail ? (it.failReason === 'timeout' ? 'B1✗ 超时钝化' : 'B1✗ 破位失效') : (it.outcome === 'escaped' ? 'B1·首 波段脱离' : 'B1·首 观察中')));
  const badgeCls = isB2 ? 'is-b2' : (isFail ? 'is-fail' : 'is-b1');
  const endD8 = isSb2 ? it.d8 : (it.b2D8 || it.failD8 || (it.endBandIdx > it.startIdx ? '' : it.startD8));
  const kindTxt = isSb2 ? '前置无 B1 观察带' : `${it.rawDays?.length > 1 ? `连 ${it.rawDays.length} 日 B1 归并` : '单日 B1'}（${it.hasY && it.hasW ? '黄线拐头+缩量' : (it.firstKind === 'Y' ? '黄线拐头' : '缩量低位')}）`;
  const spanTxt = isSb2 ? (fmtDateWeek(it.d8) || '—') : fmtSpanDates(it.startD8, endD8);
  const invTxt = !isSb2 && Number.isFinite(it.invalidPrice) ? ` · 防守位 ${fmt(it.invalidPrice, dec)}` : '';
  const useB2Fwd = hit.kind === 'b2' && it.b2Forward, fwd = useB2Fwd ? it.b2Forward : (it.forward || {}), hex = useB2Fwd ? it.b2HaltedExcluded : (it.haltedExcluded || {}), blk = useB2Fwd ? it.b2LimitUpBlocked : it.limitUpBlocked;
  const cells = HORIZONS.map((h) => {
    const v = fwd[h], cls = v == null ? '' : (v > 0 ? ' is-up' : (v < 0 ? ' is-down' : ''));
    const txt = hex?.[h] ? '停牌剔除' : (v == null ? '待走完' : `${fmtPct(v, 2)}${blk ? ' (一字)' : ''}`);
    return `<div class="klv2-br-cell"><span class="klv2-br-k">${useB2Fwd ? 'B2' : (isSb2 ? 'B2' : 'B1')}·T+${h}</span><span class="klv2-br-v${cls}">${esc(txt)}</span></div>`;
  }).join('');
  const foot = sum.total != null ? `<div class="klv2-br-foot">${esc(formatBuyReplaySummary(sum))}</div>` : '';
  return `<div class="klv2-br-hd"><span class="klv2-br-pill ${badgeCls}">${esc(badgeTxt)}</span><span class="${adjCls}">${esc(sum.adjLabel || '前复权')}</span></div>`
    + `<div class="klv2-br-meta">${esc(spanTxt)} · ${esc(kindTxt)}${esc(invTxt)}</div>`
    + `<div class="klv2-br-rets">${cells}</div>${foot}`;
}

export function createBuyReplayTooltip(containerEl, prim) {
  const doc = containerEl?.ownerDocument || null;
  if (!containerEl || !doc) return { syncHover: () => {}, hide: () => {}, destroy: () => {} };
  if (doc.head && !doc.getElementById(STYLE_ID)) doc.head.appendChild(Object.assign(doc.createElement('style'), { id: STYLE_ID, textContent: TIP_CSS }));
  const el = mkEl('div', 'klv2-brep-tip', null, doc); el.hidden = true; containerEl.appendChild(el);
  let lastKey = '';
  const hideTip = () => { if (!el.hidden) { el.hidden = true; lastKey = ''; } };
  return {
    hide: hideTip,
    syncHover(x, y, barIdx) {
      const S = prim?.getState?.(); if (!S?.enabled || !S.replay?.available) return hideTip();
      const hit = prim.hitTest(x, y, barIdx); if (!hit) return hideTip();
      const key = `${hit.kind}:${hit.anchorIdx}:${S.horizon}:${S.showFailed}`;
      if (key !== lastKey) { lastKey = key; el.innerHTML = buildBuyReplayTipHtml(hit, S.replay.summary, !!S.isEtf); }
      el.hidden = false;
      const cw = containerEl.clientWidth || 800, ch = containerEl.clientHeight || 420, tw = el.offsetWidth || 280, th = el.offsetHeight || 110;
      const lx = clamp(Math.round(hit.cx - tw * 0.5), 8, Math.max(8, cw - tw - 76));
      const ty = hit.y0 - th - 10 >= 34 ? Math.round(hit.y0 - th - 10) : Math.round(Math.min(ch - th - 8, hit.y1 + 10));
      el.style.left = `${lx}px`; el.style.top = `${Math.max(8, ty)}px`;
    },
    destroy() { hideTip(); el.parentNode?.removeChild(el); },
  };
}
