// Page 2 · 行业估值走廊（微舱英雄带 + 毛玻璃直选胶囊 + 锁高零跳变交叉象限图谱）
import {
  bindValDrops, buildCorridorData, clampPct, esc, fmtNum, fmtPct, fmtYi,
  panelHtml, pegTone, valDropHtml, valHeroCabinHtml,
} from './helpers.js';

const PEG_VAR = { down: 'var(--down)', warn: 'var(--warn)', up: 'var(--up)' };
const CORR_MIN_OPTS = [['3', '样本 ≥3只'], ['5', '样本 ≥5只']];
const CORR_SORT_OPTS = [['med', '按中位PE'], ['count', '按样本数'], ['low', '按低估数']];

function svgBox(el, padL) {
  const W = Math.max(340, Math.round(el.clientWidth || el.parentElement?.clientWidth || 460)), H = 228, padR = 58, padT = 12, padB = 26;
  return { W, H, padL, padR, padT, iw: W - padL - padR, ih: H - padT - padB };
}

function bindCrossInteractive(el, readoutEl, attr, ptsScreen, { W, H, padL, padT, iw, ih }, tipApi, fmtTip, fmtReadout, idleHtml) {
  if (readoutEl) readoutEl.innerHTML = idleHtml;
  const svg = el.querySelector('svg'), xh = svg?.querySelector('[data-xh="1"]'), yh = svg?.querySelector('[data-yh="1"]');
  if (!svg) return;
  svg.addEventListener('mousemove', (ev) => {
    const rect = svg.getBoundingClientRect();
    const mx = rect?.width > 0 ? (ev.clientX - rect.left) * (W / rect.width) : padL;
    const my = rect?.height > 0 ? (ev.clientY - rect.top) * (H / rect.height) : padT;
    if (xh && yh && mx >= padL && mx <= padL + iw && my >= padT && my <= padT + ih) {
      xh.setAttribute('x1', mx.toFixed(1)); xh.setAttribute('x2', mx.toFixed(1)); xh.style.display = 'block';
      yh.setAttribute('y1', my.toFixed(1)); yh.setAttribute('y2', my.toFixed(1)); yh.style.display = 'block';
    }
    const c = ev.target?.closest?.(`[${attr}]`);
    let hit = c ? ptsScreen[Number(c.getAttribute(attr))]?.r : null;
    if (!hit && rect?.width > 0) {
      let best = 36;
      for (const p of ptsScreen) { const d = Math.hypot(p.x - mx, p.y - my); if (d < best) { best = d; hit = p.r; } }
    }
    if (hit && readoutEl) readoutEl.innerHTML = fmtReadout(hit);
    if (c && hit) tipApi.show(ev.clientX, ev.clientY, fmtTip(hit));
    else tipApi.hide();
  });
  svg.addEventListener('mouseleave', () => {
    if (xh) xh.style.display = 'none';
    if (yh) yh.style.display = 'none';
    if (readoutEl) readoutEl.innerHTML = idleHtml;
    tipApi.hide();
  });
}

const stockCircle = (cx, cy, rad, fill, op, attr, idx, r) =>
  `<circle cx="${cx.toFixed(1)}" cy="${cy.toFixed(1)}" r="${rad.toFixed(1)}" fill="${fill}" opacity="${op}" ${attr}="${idx}" data-ctx="stock" data-code="${esc(r.code)}" data-name="${esc(r.name)}" data-open-kline="${esc(r.code)}" data-open-name="${esc(r.name)}" style="cursor:pointer"></circle>`;

function drawBubbleSvg(el, valid, tipApi, readoutEl) {
  if (!el) return;
  const pts = valid.filter((r) => r.g_pct > 0 && r.g_pct < 300 && r.mcap_yi != null);
  if (!pts.length) {
    el.innerHTML = '<div class="val-empty">无有效市值 × 增长样本</div>';
    if (readoutEl) readoutEl.innerHTML = '<span class="val-tone-dim">暂无样本</span>';
    return;
  }
  const gs = pts.map((r) => Number(r.g_pct)).sort((a, b) => a - b), mcs = pts.map((r) => Number(r.mcap_yi)).sort((a, b) => a - b);
  const medG = gs[Math.floor(gs.length / 2)], medMc = mcs[Math.floor(mcs.length / 2)];
  const maxG = Math.max(60, ...pts.map((r) => Math.ceil(r.g_pct / 10) * 10)), maxMc = Math.max(100, ...pts.map((r) => r.mcap_yi * 1.1));
  const { W, H, padL, padR, padT, iw, ih } = svgBox(el, 44);
  const px = (g) => padL + Math.log10(1 + g) / Math.log10(1 + maxG) * iw;
  const py = (mc) => padT + ih - Math.log10(Math.max(1, mc)) / Math.log10(maxMc) * ih;
  const mxG = px(medG), myMc = Math.max(padT + 9, Math.min(padT + ih - 9, py(medMc)));
  const rx = padL + iw + 3, rw = padR - 6;

  let s = `<svg viewBox="0 0 ${W} ${H}" width="100%" height="${H}">`
    + `<rect x="${mxG.toFixed(1)}" y="${padT}" width="${Math.max(0, padL + iw - mxG).toFixed(1)}" height="${Math.max(0, myMc - padT).toFixed(1)}" style="fill:color-mix(in srgb,var(--chart-1) 9%,transparent)"/>`;
  for (let g = 0; g <= maxG; g += 20) {
    const x = px(g).toFixed(1);
    s += `<line x1="${x}" y1="${padT}" x2="${x}" y2="${padT + ih}" stroke="var(--line-soft)"/><text x="${x}" y="${H - 9}" font-size="11" fill="var(--dim)" text-anchor="middle">${g}%</text>`;
  }
  for (const mc of [10, 100, 1000, 10000, 100000]) {
    if (mc > maxMc) break;
    const y = py(mc), lbl = mc >= 10000 ? `${(mc / 10000).toFixed(0)}万亿` : `${mc}亿`;
    s += `<line x1="${padL}" y1="${y.toFixed(1)}" x2="${padL + iw}" y2="${y.toFixed(1)}" stroke="var(--line-soft)"/><text x="${padL - 5}" y="${(y + 3.5).toFixed(1)}" font-size="11" fill="var(--dim)" text-anchor="end">${lbl}</text>`;
  }
  s += `<line x1="${mxG.toFixed(1)}" y1="${padT}" x2="${mxG.toFixed(1)}" y2="${padT + ih}" stroke="var(--chart-2)" stroke-opacity="0.55" stroke-dasharray="4 4"/>`
    + `<line x1="${padL}" y1="${myMc.toFixed(1)}" x2="${padL + iw}" y2="${myMc.toFixed(1)}" stroke="var(--chart-1)" stroke-opacity="0.55" stroke-dasharray="4 4"/>`
    + `<rect x="${rx}" y="${(myMc - 8).toFixed(1)}" width="${rw}" height="16" rx="4" style="fill:color-mix(in srgb,var(--chart-1) 20%,var(--card));stroke:color-mix(in srgb,var(--chart-1) 50%,var(--line));stroke-width:1"/>`
    + `<text x="${rx + rw / 2}" y="${(myMc + 3.5).toFixed(1)}" font-size="11" font-weight="700" fill="var(--fg-strong)" text-anchor="middle">${fmtYi(medMc)}</text>`
    + `<line data-xh="1" x1="0" y1="${padT}" x2="0" y2="${padT + ih}" stroke="var(--fg-strong)" stroke-opacity="0.36" stroke-dasharray="3 3" style="display:none;pointer-events:none"/>`
    + `<line data-yh="1" x1="${padL}" y1="0" x2="${padL + iw}" y2="0" stroke="var(--fg-strong)" stroke-opacity="0.36" stroke-dasharray="3 3" style="display:none;pointer-events:none"/>`
    + pts.map((r, i) => stockCircle(px(r.g_pct), py(r.mcap_yi), Math.max(3.2, Math.min(13, 2 + Math.sqrt(r.mcap_yi || 50) / 13)), PEG_VAR[pegTone(r.peg)] || 'var(--up)', 0.78, 'data-bub-idx', i, r)).join('')
    + `<text x="${padL + iw / 2}" y="${H - 0.5}" font-size="11" fill="var(--dim)" text-anchor="middle">预期增速 G（对数 · 中位 ${medG.toFixed(1)}%）</text></svg>`;
  el.innerHTML = s;
  const ptsScreen = pts.map((r) => ({ r, x: px(r.g_pct), y: py(r.mcap_yi) }));
  bindCrossInteractive(
    el, readoutEl, 'data-bub-idx', ptsScreen, { W, H, padL, padT, iw, ih }, tipApi,
    (r) => `<b>${esc(r.name)}</b> ${esc(r.code)}<br>市值 ${fmtYi(r.mcap_yi)} · 增速 ${fmtPct(r.g_pct, 1, false)}<br>PEG <b>${fmtNum(r.peg, 2)}</b>（点击开 K 线）`,
    (r) => `<b>${esc(r.name)}</b> <span class="val-tone-dim">${esc(r.code)}</span><i class="val-read-sep">|</i><span>市值 <b>${fmtYi(r.mcap_yi)}</b> · G <b>${fmtPct(r.g_pct, 1, false)}</b></span><i class="val-read-sep">|</i><span>PEG <b>${fmtNum(r.peg, 2)}</b></span>`,
    `<span class="val-tone-dim">样本 <b>${pts.length}</b> 只</span><i class="val-read-sep">|</i><span>中位市值 <b>${fmtYi(medMc)}</b> · 中位G <b>${fmtPct(medG, 1, false)}</b></span>`,
  );
}

function drawQuadSvg(el, valid, tipApi, readoutEl) {
  if (!el) return;
  const pts = valid.filter((r) => r.pe_fwd > 0 && r.roe_pct != null);
  if (!pts.length) {
    el.innerHTML = '<div class="val-empty">无有效估值 × 质量样本</div>';
    if (readoutEl) readoutEl.innerHTML = '<span class="val-tone-dim">暂无样本</span>';
    return;
  }
  const pes = pts.map((r) => Number(r.pe_fwd)).sort((a, b) => a - b), roes = pts.map((r) => Number(r.roe_pct)).sort((a, b) => a - b);
  const [medPe, medRoe] = [pes[Math.floor(pes.length / 2)], roes[Math.floor(roes.length / 2)]];
  const q98 = (a) => a[Math.min(a.length - 1, Math.floor(a.length * 0.98))], [maxPe, maxRoe] = [Math.max(10, q98(pes) * 1.05), Math.max(10, q98(roes) * 1.08)];
  const { W, H, padL, padR, padT, iw, ih } = svgBox(el, 38);
  const px = (pe) => padL + Math.min(pe, maxPe) / maxPe * iw, py = (roe) => padT + ih - Math.min(Math.max(0, roe), maxRoe) / maxRoe * ih;
  const [mx, my] = [px(medPe), py(medRoe)], capY = Math.max(padT + 9, Math.min(padT + ih - 9, my));
  const rx = padL + iw + 3, rw = padR - 6;
  const qOf = (r) => r.pe_fwd < medPe ? (r.roe_pct >= medRoe ? ['var(--down)', '便宜好公司 ★'] : ['var(--warn)', '低估待修复']) : (r.roe_pct >= medRoe ? ['var(--chart-1)', '优质溢价'] : ['var(--up)', '高估弱质']);
  const primeN = pts.filter((r) => r.pe_fwd < medPe && r.roe_pct >= medRoe).length;
  const labels = [
    [padL + 8, padT + 15, 'var(--down-ink,var(--down))', '便宜好公司 ★', 'start'],
    [padL + iw - 8, padT + 15, 'var(--accent-ink,var(--accent))', '优质溢价', 'end'],
    [padL + 8, padT + ih - 8, 'var(--fg)', '低估待修复', 'start'],
    [padL + iw - 8, padT + ih - 8, 'var(--up-ink,var(--up))', '高估弱质', 'end'],
  ];
  el.innerHTML = `<svg viewBox="0 0 ${W} ${H}" width="100%" height="${H}">`
    + `<rect x="${padL}" y="${padT}" width="${Math.max(0, mx - padL).toFixed(1)}" height="${Math.max(0, my - padT).toFixed(1)}" style="fill:color-mix(in srgb,var(--chart-1) 10%,transparent)"/>`
    + `<line x1="${mx.toFixed(1)}" y1="${padT}" x2="${mx.toFixed(1)}" y2="${padT + ih}" stroke="var(--chart-2)" stroke-opacity="0.58" stroke-dasharray="4 4"/>`
    + `<line x1="${padL}" y1="${my.toFixed(1)}" x2="${padL + iw}" y2="${my.toFixed(1)}" stroke="var(--chart-1)" stroke-opacity="0.62" stroke-dasharray="4 4"/>`
    + `<rect x="${rx}" y="${(capY - 8).toFixed(1)}" width="${rw}" height="16" rx="4" style="fill:color-mix(in srgb,var(--chart-1) 20%,var(--card));stroke:color-mix(in srgb,var(--chart-1) 50%,var(--line));stroke-width:1"/>`
    + `<text x="${rx + rw / 2}" y="${(capY + 3.5).toFixed(1)}" font-size="11" font-weight="700" fill="var(--fg-strong)" text-anchor="middle">${medRoe.toFixed(1)}%</text>`
    + `<line data-xh="1" x1="0" y1="${padT}" x2="0" y2="${padT + ih}" stroke="var(--fg-strong)" stroke-opacity="0.36" stroke-dasharray="3 3" style="display:none;pointer-events:none"/>`
    + `<line data-yh="1" x1="${padL}" y1="0" x2="${padL + iw}" y2="0" stroke="var(--fg-strong)" stroke-opacity="0.36" stroke-dasharray="3 3" style="display:none;pointer-events:none"/>`
    + pts.map((r, i) => stockCircle(px(r.pe_fwd), py(r.roe_pct), Math.max(3, Math.min(10, 2 + Math.sqrt(r.mcap_yi || 50) / 18)), qOf(r)[0], 0.82, 'data-qd-idx', i, r)).join('')
    + labels.map(([x, y, c, t, anch]) => `<text x="${x.toFixed(1)}" y="${y.toFixed(1)}" font-size="11" font-weight="700" fill="${c}" text-anchor="${anch}" stroke="var(--card)" stroke-width="3.2" paint-order="stroke" pointer-events="none">${t}</text>`).join('')
    + `<text x="${padL + iw / 2}" y="${H - 4}" font-size="11" fill="var(--dim)" text-anchor="middle">前向PE（中位 ${medPe.toFixed(1)}x）</text>`
    + `<text x="11" y="${padT + ih / 2}" font-size="11" fill="var(--dim)" transform="rotate(-90 11 ${padT + ih / 2})">ROE%</text></svg>`;
  const ptsScreen = pts.map((r) => ({ r, x: px(r.pe_fwd), y: py(r.roe_pct) }));
  bindCrossInteractive(
    el, readoutEl, 'data-qd-idx', ptsScreen, { W, H, padL, padT, iw, ih }, tipApi,
    (r) => `<b>${esc(r.name)}</b> ${esc(r.code)}<br>前向PE ${fmtNum(r.pe_fwd, 1)}x · ROE ${fmtNum(r.roe_pct, 1)}%<br>象限：<b>${qOf(r)[1]}</b> · PEG ${fmtNum(r.peg, 2)}`,
    (r) => `<b>${esc(r.name)}</b> <span class="val-tone-dim">${esc(r.code)}</span><i class="val-read-sep">|</i><span>PE <b>${fmtNum(r.pe_fwd, 1)}x</b> · ROE <b>${fmtNum(r.roe_pct, 1)}%</b></span><i class="val-read-sep">|</i><span>${esc(qOf(r)[1])}</span>`,
    `<span style="color:var(--chart-1)">便宜好公司 <b>${primeN}</b> 只</span><i class="val-read-sep">|</i><span>中位PE <b>${medPe.toFixed(1)}x</b> · 中位ROE <b>${medRoe.toFixed(1)}%</b></span>`,
  );
}

export function drawCrossCharts(container, derived, tipApi) {
  if (!container) return;
  drawBubbleSvg(container.querySelector('#valBubbleBox'), derived.valid, tipApi, container.querySelector('#valBubbleReadout'));
  drawQuadSvg(container.querySelector('#valQuadBox'), derived.valid, tipApi, container.querySelector('#valQuadReadout'));
}

function buildCorridorHtml(corridor) {
  if (!corridor.rows.length) return '<div class="val-empty">行业有效样本不足，可尝试切换为「样本 ≥3只」</div>';
  const pct = (v) => Math.min(100, Math.max(0, v / corridor.axisMax * 100)), lanes = [50, 28, 72, 38, 62];
  const ticksHtml = corridor.ticks.map((t) => `<span class="val-corr-tick" style="left:${pct(t).toFixed(1)}%">${t}x</span>`).join('');
  const gridHtml = corridor.ticks.map((t) => `<i class="val-corr-gridline" style="left:${pct(t).toFixed(1)}%"></i>`).join('');
  const rowsHtml = corridor.rows.map((row, rIdx) => {
    const [xLo, xHi, x25, x75, xMed] = [row.min, row.max, row.p25, row.p75, row.med].map(pct);
    const dotsHtml = row.list.map((st, sIdx) => {
      const left = pct(st.pe_ttm), lane = sIdx > 0 && Math.abs(pct(row.list[sIdx - 1].pe_ttm) - left) < 2.2 ? lanes[sIdx % lanes.length] : 50;
      return `<button type="button" class="val-corr-dot${st.peg != null && st.peg < 1 ? ' is-low' : ''}" style="left:${left.toFixed(1)}%;top:${lane}%" data-corr-r="${rIdx}" data-corr-s="${sIdx}" data-ctx="stock" data-code="${esc(st.code)}" data-name="${esc(st.name)}" data-open-kline="${esc(st.code)}" data-open-name="${esc(st.name)}" aria-label="${esc(st.name)} PE ${fmtNum(st.pe_ttm, 1)}"></button>`;
    }).join('');
    return `<div class="val-corr-row"><div class="val-corr-ind"><button type="button" data-open-industry="${esc(row.industry)}" title="点击跳板块卡 · Shift点击过滤本页">${esc(row.industry)}</button><span class="val-tag">${row.n}只</span></div>`
      + `<div class="val-corr-track">${gridHtml}<span class="val-corr-whisker" style="left:${xLo.toFixed(1)}%;width:${Math.max(0.8, xHi - xLo).toFixed(1)}%"></span><span class="val-corr-iqr" style="left:${x25.toFixed(1)}%;width:${Math.max(1.2, x75 - x25).toFixed(1)}%"></span><span class="val-corr-med" style="left:${xMed.toFixed(1)}%"></span>${dotsHtml}</div>`
      + `<div class="val-corr-stats"><b>${row.med.toFixed(1)}x</b><span>${row.min.toFixed(0)}~${row.max.toFixed(0)}x</span><span class="val-tag${row.lowCount > 0 ? ' is-ok' : ''}" style="justify-self:end">低${row.lowCount}</span></div></div>`;
  }).join('');
  return `<div class="val-corr-wrap"><div class="val-corr-axis"><span>行业（样本）</span><div class="val-corr-ticks">${ticksHtml}</div><div class="val-corr-stats"><span>中位PE</span><span>min~max</span><span>PEG&lt;1</span></div></div>${rowsHtml}</div>`;
}

function buildHbarHtml(items) {
  if (!items.length) return '<div class="val-empty">暂无有效样本</div>';
  const maxVal = Math.max(...items.map((x) => x.val), 1e-6);
  return '<div class="val-hbar-list">' + items.map((it) => {
    const scale = (Math.max(4, it.val / maxVal * 100) / 100).toFixed(3);
    return `<div class="val-hbar-row"><div class="val-hbar-lab"><button type="button" class="val-link-btn" data-open-industry="${esc(it.industry)}" title="点击跳板块卡 · Shift点击过滤本页">${esc(it.label)}</button></div>`
      + `<div class="val-hbar-track" title="${esc(it.tip)}"><div class="val-hbar-fill ${it.fillCls}" style="transform:scaleX(${scale})"></div></div><div class="val-hbar-val">${esc(it.text)}</div></div>`;
  }).join('') + '</div>';
}

export function renderIndustryPage(container, ctx) {
  const { derived, state, tipApi, closeValMenus, onStateChange } = ctx;
  const corridor = buildCorridorData(derived.valid, state.corrMinN, state.corrSort);
  const indCnt = Object.create(null), indAgg = Object.create(null);
  for (const r of derived.ok) indCnt[r.industry || '未知'] = (indCnt[r.industry || '未知'] || 0) + 1;
  for (const r of derived.valid) { const a = (indAgg[r.industry || '未知'] ||= { sum: 0, n: 0 }); a.sum += Number(r.peg); a.n += 1; }
  const indLowBars = Object.entries(indCnt).map(([k, n]) => ({ label: k, industry: k, val: n, text: `${n} 只`, fillCls: 'is-down', tip: `${k}：本期低估名单 ${n} 只` })).sort((a, b) => b.val - a.val).slice(0, 10);
  const indPegBars = Object.entries(indAgg).filter(([, a]) => a.n >= 2).map(([k, a]) => {
    const avg = a.sum / a.n, t = pegTone(avg);
    return { label: k, industry: k, val: avg, text: `${avg.toFixed(2)} (${a.n})`, fillCls: t === 'down' ? 'is-down' : (t === 'warn' ? 'is-warn' : 'is-up'), tip: `${k}：平均 PEG ${avg.toFixed(2)} · 样本 ${a.n} 只` };
  }).sort((a, b) => a.val - b.val).slice(0, 10);

  const validPes = derived.valid.filter((r) => r.pe_ttm > 0 && r.pe_ttm <= 220).map((r) => Number(r.pe_ttm)).sort((a, b) => a - b);
  const poolMedPe = validPes.length ? validPes[Math.floor(validPes.length / 2)] : null;
  const cheapestInd = corridor.rows.slice().sort((a, b) => a.med - b.med)[0] || null;
  const topLowInd = indLowBars[0] || null;
  const qPts = derived.valid.filter((r) => r.pe_fwd > 0 && r.roe_pct != null);
  const qMedPe = qPts.length ? qPts.map((r) => Number(r.pe_fwd)).sort((a, b) => a - b)[Math.floor(qPts.length / 2)] : 0;
  const qMedRoe = qPts.length ? qPts.map((r) => Number(r.roe_pct)).sort((a, b) => a - b)[Math.floor(qPts.length / 2)] : 0;
  const primeQuadN = qPts.filter((r) => r.pe_fwd < qMedPe && r.roe_pct >= qMedRoe).length;

  const heroStrip = `<div class="val-rv-kpis">`
    + valHeroCabinHtml({ label: '走廊覆盖行业', val: String(corridor.rows.length), unit: '个', pill: `≥${state.corrMinN}只`, pillTone: '', sub: '有效 PE(TTM) 行业箱线样本', railPct: clampPct(corridor.rows.length / 15 * 100), railTip: '当前展示行业走廊覆盖率' })
    + valHeroCabinHtml({ label: '全池中位 PE', val: fmtNum(poolMedPe, 1), unit: 'x', pill: '横截面锚', pillTone: '', sub: `有效样本 ${validPes.length} 只`, railPct: poolMedPe == null ? 50 : clampPct(poolMedPe / Math.max(1, corridor.axisMax) * 100), railTip: '全候选池中位 PE(TTM)' })
    + valHeroCabinHtml({ label: '最低中位估值', val: cheapestInd ? cheapestInd.med.toFixed(1) : '—', unit: cheapestInd ? 'x' : '', pill: cheapestInd ? cheapestInd.industry : '—', pillTone: 'cool', sub: cheapestInd ? `样本 ${cheapestInd.n} 只 · 低估 ${cheapestInd.lowCount} 只` : '暂无样本', railPct: cheapestInd ? clampPct(cheapestInd.med / Math.max(1, corridor.axisMax) * 100) : 0, railTip: '中位 PE 最低行业' })
    + valHeroCabinHtml({ label: '低估富集龙头', val: topLowInd ? String(topLowInd.val) : '0', unit: '只', pill: topLowInd ? topLowInd.label : '—', pillTone: topLowInd ? 'cool' : '', sub: '行业内入选低估名单最多', railPct: topLowInd ? clampPct(topLowInd.val / Math.max(1, derived.ok.length) * 100) : 0, railTip: '占全部低估名单比例' })
    + valHeroCabinHtml({ label: '便宜好公司 ★', val: String(primeQuadN), unit: '只', pill: '低PE×高ROE', pillTone: primeQuadN > 0 ? 'cool' : '', sub: `前向PE<${qMedPe.toFixed(1)}x 且 ROE≥${qMedRoe.toFixed(1)}%`, railPct: clampPct(primeQuadN / Math.max(1, qPts.length) * 100), railTip: '黄金象限标的占比' })
    + `</div>`;

  const corrTools = `<div class="val-panel-tools">${valDropHtml('corrMinN', '门槛', CORR_MIN_OPTS, String(state.corrMinN), { activeWhenNot: '3', rightAlign: true })}${valDropHtml('corrSort', '排序', CORR_SORT_OPTS, state.corrSort, { activeWhenNot: 'med', rightAlign: true })}</div>`;
  const bubbleBody = '<div class="val-chart-bar"><div id="valBubbleReadout" class="val-chart-readout">正在对齐气泡截面…</div></div><div id="valBubbleBox" class="val-svg-box"></div>';
  const quadBody = '<div class="val-chart-bar"><div id="valQuadReadout" class="val-chart-readout">正在对齐四宫格截面…</div></div><div id="valQuadBox" class="val-svg-box"></div>';

  container.innerHTML =
    heroStrip
    + panelHtml('行业估值走廊', 'PE(TTM) 横截面走廊：细线 min~max · 云箱 P25~P75 · 竖线中位PE · 绿点 PEG<1', buildCorridorHtml(corridor), corrTools)
    + `<div class="val-grid-2">${panelHtml('行业低估分布', '本期低估名单内个股数 · 点击跳板块卡', buildHbarHtml(indLowBars))}${panelHtml('行业平均 PEG', '有效样本 ≥2 行业按均值升序', buildHbarHtml(indPegBars))}</div>`
    + `<div class="val-grid-2">${panelHtml('市值 × 增长气泡', 'X=对数增速 · Y=对数市值 · 点击开 K 线', bubbleBody)}${panelHtml('估值 × 质量四宫格', 'X=前向PE · Y=ROE · 冷色云带=便宜好公司', quadBody)}</div>`;

  bindValDrops(container, closeValMenus, (k) => {
    if (k === 'corrMinN') return { opts: CORR_MIN_OPTS, cur: String(state.corrMinN), set: (v) => { state.corrMinN = Number(v) || 3; onStateChange(); } };
    if (k === 'corrSort') return { opts: CORR_SORT_OPTS, cur: state.corrSort, set: (v) => { state.corrSort = v; onStateChange(); } };
    return null;
  });

  drawCrossCharts(container, derived, tipApi);
  container.addEventListener('mousemove', (ev) => {
    const dot = ev.target?.closest?.('[data-corr-r]'), row = dot && corridor.rows[Number(dot.getAttribute('data-corr-r'))], st = row?.list[Number(dot.getAttribute('data-corr-s'))];
    if (!st) return;
    tipApi.show(ev.clientX, ev.clientY, `<b>${esc(st.name)}</b> <span class="val-tone-dim">${esc(st.code)}</span><br>行业：${esc(row.industry)}（中位 PE ${row.med.toFixed(1)}x）<br>PE(TTM)：<b>${fmtNum(st.pe_ttm, 1)}x</b> · PEG：<b>${fmtNum(st.peg, 2)}</b><br>PE历史分位：${st.pe3y_pct == null ? '—' : Math.round(st.pe3y_pct) + '%'}（点击开 K 线）`);
  });
  container.addEventListener('mouseout', (ev) => { if (ev.target?.closest?.('[data-corr-r]')) tipApi.hide(); });
}
