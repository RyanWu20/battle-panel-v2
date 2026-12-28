// 大霄观测 SVG 图表绘制：温度-沪深300 双轴对照图 & 宏观五大英雄流光微舱 / 四分区双色零轴晶格墙
import { esc, escAttr, clampPct, num, sgn, clsNum, zoneOf } from './helpers.js';

const MC_GRID = { W: 360, H: 60, L: 6, R: 8, T: 6, B: 6, iw: 346, ih: 48 };
const MC_HERO = { W: 360, H: 70, L: 6, R: 8, T: 7, B: 7, iw: 346, ih: 56 };
const FREQ_SHORT = { DAILY: '日', WEEKLY: '周', MONTHLY: '月', QUARTERLY: '季' };

function bindSvgHover(svg, tip, hl, hdot, { W, L, iw, n, tipW, tipY }, render, onLeave) {
  svg.addEventListener('mousemove', (ev) => {
    const r = svg.getBoundingClientRect();
    const i = Math.max(0, Math.min(n - 1, Math.round((((ev.clientX - r.left) / (r.width || 1) * W) - L) / iw * (n - 1))));
    const { xPos, yPos, html } = render(i);
    hl.setAttribute('x1', xPos); hl.setAttribute('x2', xPos); hl.style.display = 'block';
    if (hdot && yPos != null) { hdot.setAttribute('cx', xPos); hdot.setAttribute('cy', yPos); hdot.style.display = 'block'; }
    if (tip && html) {
      tip.style.display = 'block'; tip.innerHTML = html;
      tip.style.left = `${Math.min(Math.max(6, ev.clientX - r.left + 10), Math.max(12, r.width - tipW))}px`;
      tip.style.top = `${Math.max(4, ev.clientY - r.top - tipY)}px`;
    }
  });
  svg.addEventListener('mouseleave', () => {
    if (tip) tip.style.display = 'none';
    hl.style.display = 'none';
    if (hdot) hdot.style.display = 'none';
    if (onLeave) onLeave();
  });
}

export function drawMainTempChart(host, branch1, spanYears, onReadout) {
  if (!host) return;
  const s = branch1?.series || {}, allDates = s.dates || [], allTemp = s.temp || [], allClose = s.close || [];
  const totalN = Math.min(allDates.length, allTemp.length, allClose.length);
  if (totalN < 2) { host.innerHTML = '<div class="dx-empty">曲线数据不足</div>'; return; }
  const start = Math.max(0, totalN - (spanYears === 1 ? 250 : spanYears === 2 ? 500 : totalN));
  const dates = allDates.slice(start), temp = allTemp.slice(start), close = allClose.slice(start);
  const n = dates.length, W = Math.max(420, Math.round(host.clientWidth || 780)), H = 264, L = 42, R = 64, T = 14, B = 28, iw = W - L - R, ih = H - T - B;
  const cMin = Math.min(...close), cMax = Math.max(...close), pad = (cMax - cMin) * 0.1 || 1, lo = cMin - pad, hi = cMax + pad;
  const x = (i) => L + iw * i / (n - 1), yT = (v) => T + ih * (1 - v / 100), yP = (v) => T + ih * (1 - (v - lo) / (hi - lo));
  const tPts = temp.map((v, i) => `${x(i).toFixed(1)},${yT(v ?? 0).toFixed(1)}`), step = Math.max(1, Math.round(n / 6)), xTicks = [];
  for (let i = 0; i < n; i += step) xTicks.push(`<text class="ax" x="${x(i)}" y="${H - 8}" text-anchor="middle">${esc(String(dates[i]).slice(0, 7))}</text>`);
  const lastT = temp[n - 1], lastP = close[n - 1];
  let lyT = Math.max(T + 9, Math.min(T + ih - 9, yT(lastT ?? 50))), lyP = Math.max(T + 9, Math.min(T + ih - 9, yP(lastP)));
  if (Math.abs(lyT - lyP) < 17) {
    const mid = (lyT + lyP) / 2;
    lyT = lyT <= lyP ? Math.max(T + 9, mid - 8.5) : Math.min(T + ih - 9, mid + 8.5);
    lyP = lyT <= lyP ? Math.min(T + ih - 9, lyT + 17) : Math.max(T + 9, lyT - 17);
  }
  const rx = W - R + 3, rw = R - 6;
  const rightCaps = `<g aria-hidden="true">`
    + `<rect x="${rx}" y="${(lyT - 8).toFixed(1)}" width="${rw}" height="16" rx="4" style="fill:color-mix(in srgb,var(--chart-1) 20%,var(--card));stroke:color-mix(in srgb,var(--chart-1) 52%,var(--line));stroke-width:1"/>`
    + `<text class="ax" x="${rx + rw / 2}" y="${(lyT + 3.5).toFixed(1)}" text-anchor="middle" style="fill:var(--fg-strong);font-weight:700">${num(lastT, 1)}°</text>`
    + `<rect x="${rx}" y="${(lyP - 8).toFixed(1)}" width="${rw}" height="16" rx="4" style="fill:color-mix(in srgb,var(--chart-2) 20%,var(--card));stroke:color-mix(in srgb,var(--chart-2) 52%,var(--line));stroke-width:1"/>`
    + `<text class="ax" x="${rx + rw / 2}" y="${(lyP + 3.5).toFixed(1)}" text-anchor="middle" style="fill:var(--fg-strong);font-weight:700">${Math.round(lastP)}</text></g>`;
  const parts = [
    `<rect class="band-low" x="${L}" y="${yT(25)}" width="${iw}" height="${yT(0) - yT(25)}"/><rect class="band-hi" x="${L}" y="${yT(100)}" width="${iw}" height="${yT(65) - yT(100)}"/>`,
    ...[0, 25, 50, 75, 100].map((v) => `<line class="grid" x1="${L}" y1="${yT(v)}" x2="${W - R}" y2="${yT(v)}"/><text class="ax" x="${L - 8}" y="${yT(v) + 3.5}" text-anchor="end">${v}</text>`),
    ...[lo, (lo + hi) / 2, hi].map((v) => `<text class="ax" x="${W - R + 8}" y="${yP(v) + 3.5}">${Math.round(v)}</text>`),
    ...[25, 65].map((v) => `<line class="ref" x1="${L}" y1="${yT(v)}" x2="${W - R}" y2="${yT(v)}"/>`),
    ...xTicks, `<polygon class="area-t" points="${L},${yT(0)} ${tPts.join(' ')} ${(L + iw).toFixed(1)},${yT(0)}"/>`,
    `<polyline class="line-p" points="${close.map((v, i) => `${x(i).toFixed(1)},${yP(v).toFixed(1)}`).join(' ')}"/><polyline class="line-t" points="${tPts.join(' ')}"/>`,
    rightCaps,
    `<line class="hover-line" data-hl="1" x1="0" y1="${T}" x2="0" y2="${T + ih}" style="display:none"/>`,
    `<circle data-hdot="1" cx="0" cy="0" r="3.5" style="fill:var(--chart-1);stroke:var(--card);stroke-width:1.5;display:none"/>`,
  ];
  host.innerHTML = `<svg viewBox="0 0 ${W} ${H}" preserveAspectRatio="xMidYMid meet" role="img" aria-label="市场位置温度与沪深300走势">${parts.join('')}</svg><div class="dx-tip"></div>`;
  const svg = host.querySelector('svg');
  const emitIdx = (i) => {
    if (!onReadout) return;
    const dt = i > 0 ? (temp[i] - temp[i - 1]) : null;
    const dp = i > 0 && close[i - 1] ? ((close[i] / close[i - 1] - 1) * 100) : null;
    onReadout({ date: dates[i], temp: temp[i], zone: zoneOf(temp[i])[0], close: close[i], dt, dp });
  };
  emitIdx(n - 1);
  bindSvgHover(svg, host.querySelector('.dx-tip'), svg.querySelector('[data-hl="1"]'), svg.querySelector('[data-hdot="1"]'), { W, L, iw, n, tipW: 158, tipY: 58 }, (i) => {
    emitIdx(i);
    return {
      xPos: x(i).toFixed(1),
      yPos: yT(temp[i] ?? 50).toFixed(1),
      html: `<b>${esc(dates[i])}</b><br>温度 <b>${num(temp[i], 1)}°</b>（${esc(zoneOf(temp[i])[0])}）<br>沪深300 <b>${num(close[i], 2)}</b>`,
    };
  }, () => emitIdx(n - 1));
}

export function macroCardHtml(ind, catCls, spObj, sliceMacroSeries, uidIdx = 0) {
  const pts = sliceMacroSeries(ind, spObj);
  const isHero = Boolean(ind.is_hero), box = isHero ? MC_HERO : MC_GRID;
  const invMom = Boolean(ind.invert_mom || ind.key === 'unemployment');
  const refVal = ind.threshold != null ? Number(ind.threshold) : null;
  const { latest, mom, p10y } = ind, unit = esc(ind.unit ?? '');
  const digits = latest != null && Math.abs(latest) >= 1000 ? 1 : (unit === '%' && Math.abs(latest || 0) < 2.5 ? 2 : 2);
  const momCls = mom == null || mom === 0 ? 'dx-flat' : (invMom ? (mom < 0 ? 'dx-down' : 'dx-up') : clsNum(mom));
  const pCls = p10y == null ? 'neutral' : (p10y >= 80 ? 'hot' : (p10y <= 20 ? 'cool' : 'neutral'));
  const pTxt = ind.p10y_label || (p10y != null ? `10Y P${Math.round(p10y)}` : '10Y —');
  const freqCh = FREQ_SHORT[ind.freq] || '月';
  const periodStr = String(ind.last || '—').slice(0, ind.freq === 'DAILY' || ind.freq === 'WEEKLY' ? 10 : 7);

  let chartHtml = '<div class="dx-empty dx-spark-empty">序列点不足</div>', yMin = 0, yMax = 100;
  if (pts.length >= 2) {
    const vals = pts.map((p) => p[1]), n = pts.length, { W, H, L, R, T, iw, ih } = box;
    let lo = Math.min(...vals), hi = Math.max(...vals);
    if (refVal != null) { lo = Math.min(lo, refVal); hi = Math.max(hi, refVal); }
    const span = Math.max(hi - lo, Math.abs(hi || 1) * 0.05, 0.2);
    yMin = lo - span * 0.14; yMax = hi + span * 0.14;
    const x = (i) => L + iw * i / (n - 1), y = (v) => T + ih * (1 - (v - yMin) / (yMax - yMin || 1));
    const hasRef = refVal != null && refVal >= yMin && refVal <= yMax;
    const ry = hasRef ? y(refVal) : (T + ih);
    const polyPts = pts.map((p, i) => `${x(i).toFixed(1)},${y(p[1]).toFixed(1)}`).join(' ');
    const uid = `dxsp_${isHero ? 'h' : 'g'}_${uidIdx}`;
    const endX = x(n - 1).toFixed(1), endY = y(vals[n - 1]).toFixed(1);
    const areaPoly = `${L},${ry.toFixed(1)} ${polyPts} ${(L + iw).toFixed(1)},${ry.toFixed(1)}`;
    const defs = hasRef
      ? `<defs><clipPath id="${uid}_up"><rect x="${L}" y="${T}" width="${iw}" height="${Math.max(0, ry - T).toFixed(1)}"/></clipPath>`
        + `<clipPath id="${uid}_dn"><rect x="${L}" y="${ry.toFixed(1)}" width="${iw}" height="${Math.max(0, T + ih - ry).toFixed(1)}"/></clipPath>`
        + `<linearGradient id="${uid}_gu" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" style="stop-color:var(--up);stop-opacity:.26"/><stop offset="100%" style="stop-color:var(--up);stop-opacity:.02"/></linearGradient>`
        + `<linearGradient id="${uid}_gd" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" style="stop-color:var(--down);stop-opacity:.02"/><stop offset="100%" style="stop-color:var(--down);stop-opacity:.25"/></linearGradient></defs>`
      : `<defs><linearGradient id="${uid}_ga" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" style="stop-color:var(--mc,var(--chart-1));stop-opacity:.22"/><stop offset="100%" style="stop-color:var(--mc,var(--chart-1));stop-opacity:.01"/></linearGradient></defs>`;
    const areas = hasRef
      ? `<polygon points="${areaPoly}" clip-path="url(#${uid}_up)" style="fill:url(#${uid}_gu)"/><polygon points="${areaPoly}" clip-path="url(#${uid}_dn)" style="fill:url(#${uid}_gd)"/>`
        + `<line class="ref" x1="${L}" y1="${ry.toFixed(1)}" x2="${L + iw}" y2="${ry.toFixed(1)}"/>`
      : `<polygon points="${areaPoly}" style="fill:url(#${uid}_ga)"/>`;
    chartHtml = `<svg class="${catCls}" viewBox="0 0 ${W} ${H}" preserveAspectRatio="none" role="img" aria-label="${escAttr(ind.name)}迷你走势">`
      + `${defs}${areas}<polyline class="line" points="${polyPts}"/>`
      + `<circle class="dot-halo" cx="${endX}" cy="${endY}" r="${isHero ? '5.6' : '4.8'}"/><circle class="dot" cx="${endX}" cy="${endY}" r="${isHero ? '2.8' : '2.4'}"/>`
      + `<line class="hover-line" data-hl="1" x1="0" y1="${T}" x2="0" y2="${T + ih}" style="display:none"/><circle class="dot" data-hdot="1" cx="0" cy="0" r="3.4" style="display:none"/></svg><div class="dx-tip"></div>`;
  }

  const railPct = clampPct(p10y ?? 50);
  const heroRailHtml = isHero
    ? `<div class="dx-p10y-track" title="当前处于近10年历史 ${num(p10y, 1)}% 分位${ind.threshold != null ? ` · 基准 ${num(ind.threshold, 2)}${unit}` : ''}"><div class="dx-p10y-rail"><i class="dx-p10y-fill" style="transform:scaleX(${(railPct / 100).toFixed(3)})"></i><span class="dx-p10y-dot" style="left:${railPct.toFixed(1)}%"></span></div></div>`
    : '';

  return `<article class="dx-macro-card${isHero ? ' dx-hero-card' : ''}" data-open-macro="${escAttr(ind.key)}" tabindex="0" role="button" aria-label="打开 ${escAttr(ind.name)} 单值技术图谱">`
    + `<div class="dx-mcard-hd">`
      + `<div class="dx-mcard-title"><span class="dx-macro-name">${esc(ind.name)}</span><span class="dx-macro-period">${esc(periodStr)} · ${freqCh}</span></div>`
      + `<span class="dx-p10y-pill ${pCls}" title="近10年平稳化历史分位">${esc(pTxt)}</span>`
    + `</div>`
    + `<div class="dx-mcard-mid">`
      + `<div class="dx-mcard-val-grp"><span class="dx-macro-val">${latest == null ? '—' : num(latest, digits)}<small>${unit}</small></span>`
      + `<span class="dx-macro-mom-pill ${momCls}">${mom == null ? '—' : sgn(mom, Math.abs(mom) < 1 ? 2 : 2) + unit}</span></div>`
      + `${ind.sub_label ? `<span class="dx-mcard-sub">${esc(ind.sub_label)}</span>` : (ind.threshold != null ? `<span class="dx-mcard-sub">基准 ${esc(ind.threshold)}${unit}</span>` : '')}`
    + `</div>`
    + heroRailHtml
    + `<div class="dx-macro-chart${isHero ? ' is-hero' : ''}" data-mkey="${escAttr(ind.key)}" data-is-hero="${isHero ? '1' : '0'}" data-ymin="${yMin.toFixed(4)}" data-ymax="${yMax.toFixed(4)}">${chartHtml}</div>`
  + `</article>`;
}

export function bindMacroChartTooltips(host, inds, spObj, sliceMacroSeries) {
  const indMap = new Map(inds.map((ind) => [ind.key, ind]));
  host.querySelectorAll('.dx-macro-chart[data-mkey]').forEach((box) => {
    const ind = indMap.get(box.getAttribute('data-mkey')), pts = ind ? sliceMacroSeries(ind, spObj) : [];
    const svg = box.querySelector('svg'), tip = box.querySelector('.dx-tip'), hl = svg?.querySelector('[data-hl="1"]');
    if (pts.length < 2 || !svg || !tip || !hl) return;
    const isHero = box.getAttribute('data-is-hero') === '1';
    const { W, L, iw, T, ih } = isHero ? MC_HERO : MC_GRID, n = pts.length, unit = esc(ind.unit ?? '');
    const yMin = Number(box.getAttribute('data-ymin')), yMax = Number(box.getAttribute('data-ymax'));
    bindSvgHover(svg, tip, hl, svg.querySelector('[data-hdot="1"]'), { W, L, iw, n, tipW: 144, tipY: 48 }, (i) => {
      const diff = i > 0 ? pts[i][1] - pts[i - 1][1] : null;
      return {
        xPos: (L + iw * i / (n - 1)).toFixed(1),
        yPos: (T + ih * (1 - (pts[i][1] - yMin) / (yMax - yMin || 1))).toFixed(1),
        html: `<b>${esc(pts[i][0])}</b> · <b>${num(pts[i][1], Math.abs(pts[i][1]) >= 1000 ? 1 : 2)}${unit}</b>${diff == null ? '' : `<br>边际：<b>${sgn(diff, 2)}${unit}</b>`}`,
      };
    });
  });
}
