// Page 1 · 成长低估池（微舱英雄带 + 锁高零跳变 PE-G 散点图谱 + 毛玻璃直选胶囊 + 零横向滚动 10 列成长池）
import {
  THRESHOLDS, bindValDrops, clampPct, esc, filterAndSortPool, fmtNum, fmtPct, fmtYi,
  growthDiff, normCode6, panelHtml, pegTone, spreadOf, toneCls, valDropHtml, valHeroCabinHtml,
} from './helpers.js';

const QUICK_FILTERS = [['all', '全部'], ['quantile', '本期低估名单'], ['lt1', 'PEG<1'], ['lt15', '1~1.5'], ['gt15', '>1.5'], ['consistent', '三口径一致'], ['ind25', '行业低估<25%'], ['pe25', 'PE低位<25%'], ['na', '不可用']];
const SORT_OPTIONS = [['peg', 'PEG(1年G)'], ['peg_cagr', 'PEG(CAGR)'], ['peg_cons', 'PEG(保守)'], ['ind_pct', '行业分位%'], ['pe_fwd', '前向PE'], ['pe_ttm', 'PE(TTM)'], ['pe3y_pct', 'PE历史分位%'], ['g_pct', '预期增速G'], ['cagr_fwd2y_pct', '2年CAGR'], ['roe_pct', 'ROE%'], ['np_yoy_pct', '净利同比%'], ['mcap_yi', '总市值'], ['change_pct', '涨跌幅'], ['spread_pct', '预测分歧%'], ['analyst_count', '机构数'], ['score_total', '六维总分']];
const SC_COLOR_OPTS = [['peg', '按PEG区间'], ['ind', '按行业分位']];
const SC_AXIS_OPTS = [['linear', '线性刻度'], ['log', '对数刻度']];
const PIN_OFFS = [[9, -4], [9, 12], [-9, -4], [-9, 12], [0, -11], [0, 15], [15, 3], [-15, 3], [0, -22], [0, 26], [20, -10], [-20, -10], [20, 18], [-20, 18], [0, -33], [0, 37]];
const PEG_VAR = { down: 'var(--down)', warn: 'var(--warn)', up: 'var(--up)', dim: 'var(--dim)' };
const PEG_TAG = { down: ['is-ok', '低估'], warn: ['is-warn', '均衡'], up: ['is-up', '偏贵'], dim: ['', '—'] };

function renderMeter(text, pctVal, tone, title, lg = false) {
  if (pctVal == null || !Number.isFinite(Number(pctVal))) return lg ? '<div class="val-cell-main val-tone-dim">—</div>' : `<span class="val-tone-dim">${esc(text)}</span>`;
  const scale = (Math.min(100, Math.max(4, Math.round(Number(pctVal)))) / 100).toFixed(2);
  return `<span class="val-mbar${lg ? ' is-lg' : ''}${tone ? ' ' + tone : ''}" title="${esc(title)}"><i class="val-mbar-fill" style="transform:scaleX(${scale})"></i><span class="val-mbar-txt">${esc(text)}</span></span>`;
}

function layoutPinLabels(list, W, H) {
  const placed = [];
  for (const it of list) {
    it.bx = null;
    for (const [dx, dy] of PIN_OFFS) {
      const box = { x: (dx >= 0 ? it.x + dx : it.x + dx - it.w) - 2, y: it.y + dy - 11, w: it.w + 4, h: 15 };
      if (box.x < 2 || box.x + box.w > W - 2 || box.y < 2 || box.y + box.h > H - 2) continue;
      if (!placed.some((p) => !(box.x + box.w < p.x || p.x + p.w < box.x || box.y + box.h < p.y || p.y + p.h < box.y))) { it.bx = box.x; it.by = it.y + dy; placed.push(box); break; }
    }
    if (it.bx == null) { it.bx = Math.min(W - it.w - 4, Math.max(4, it.x + 8)); it.by = Math.min(H - 6, Math.max(14, it.y - 6)); }
  }
}

export function renderScatterSvg(el, derived, state, tipApi, onPinChange, readoutEl) {
  if (!el) return;
  const pts = derived.valid.filter((r) => r.pe_fwd > 0 && r.pe_fwd < 200 && r.g_pct != null && r.g_pct > -50);
  if (!pts.length) {
    el.innerHTML = '<div class="val-empty">当前筛选条件下无有效 PE-G 散点样本</div>';
    if (readoutEl) readoutEl.innerHTML = '<span class="val-tone-dim">暂无散点样本</span>';
    return;
  }

  const gSorted = pts.map((r) => Number(r.g_pct)).sort((a, b) => a - b), peSorted = pts.map((r) => Number(r.pe_fwd)).sort((a, b) => a - b);
  const qAt = (arr, p) => arr[Math.min(arr.length - 1, Math.floor(arr.length * p))];
  const medPe = qAt(peSorted, 0.5), medG = qAt(gSorted, 0.5), lowN = pts.filter((r) => r.peg != null && r.peg <= 1).length;
  const [maxG, maxPE, peMin] = [Math.max(60, Math.ceil(qAt(gSorted, 0.98) * 1.02)), Math.max(30, Math.ceil(qAt(peSorted, 0.98) * 1.03)), Math.max(0.1, peSorted[0])];
  let gLo = 0;
  if (state.scLogAxis) { const q02 = qAt(gSorted, 0.02); gLo = Math.max(-90, q02 - gSorted[0] > 20 ? q02 : gSorted[0]); if (gLo >= maxG * 0.8) gLo = 0; }

  const W = Math.max(480, Math.round(el.clientWidth || el.parentElement?.clientWidth || 880)), H = 296, padL = 42, padR = 62, padT = 14, padB = 28, iw = W - padL - padR, ih = H - padT - padB;
  const [lgLo, lgHi, lgPeLo, lgPeHi] = [Math.log10(1 + gLo / 100), Math.log10(1 + maxG / 100), Math.log10(peMin), Math.log10(maxPE)];
  const px = (g) => state.scLogAxis ? padL + (Math.log10(1 + g / 100) - lgLo) / Math.max(1e-9, lgHi - lgLo) * iw : padL + g / maxG * iw;
  const py = (pe) => state.scLogAxis ? padT + ih - (Math.log10(Math.max(0.1, pe)) - lgPeLo) / Math.max(1e-9, lgPeHi - lgPeLo) * ih : padT + ih - pe / maxPE * ih;
  const sx = (g) => px(Math.min(g, maxG)), sy = (pe) => py(Math.min(pe, maxPE));
  const colorOf = (r) => {
    if (state.scColorMode !== 'ind') return PEG_VAR[pegTone(r.peg)] || 'var(--dim)';
    const v = derived.indPctMap[r.code];
    return v == null ? 'var(--dim)' : (v < 25 ? 'var(--down)' : (v < 50 ? 'var(--chart-1)' : (v < 75 ? 'var(--chart-2)' : 'var(--up)')));
  };

  const xTicks = state.scLogAxis ? [-40, -20, -10, 0, 5, 10, 20, 30, 50, 80, 100, 150, 200].filter((g) => g >= gLo && g <= maxG) : Array.from({ length: Math.floor(maxG / 20) + 1 }, (_, i) => i * 20);
  const pStep = maxPE <= 40 ? 10 : 20, yTicks = state.scLogAxis ? [2, 3, 5, 8, 10, 15, 20, 30, 40, 60].filter((p) => p >= peMin && p <= maxPE) : Array.from({ length: Math.floor(maxPE / pStep) + 1 }, (_, i) => i * pStep);
  const gStart = state.scLogAxis && Math.max(gLo, peMin, 0) < maxG ? Math.max(gLo, peMin, 0) : 0;
  const curvePts = (ratio) => Array.from({ length: 49 }, (_, i) => {
    const g = gStart + (maxG - gStart) * i / 48, pe = Math.min(maxPE, Math.max(peMin, g * ratio));
    return [px(g), py(pe)];
  });
  const pts1 = curvePts(1.0), pts15 = curvePts(1.5);
  const dPath1 = pts1.map(([x, y], i) => `${i ? 'L' : 'M'}${x.toFixed(1)} ${y.toFixed(1)}`).join(' ');
  const dPath15 = pts15.map(([x, y], i) => `${i ? 'L' : 'M'}${x.toFixed(1)} ${y.toFixed(1)}`).join(' ');
  const cloudPoly = `${pts1.map(([x, y]) => `${x.toFixed(1)},${y.toFixed(1)}`).join(' ')} ${(padL + iw).toFixed(1)},${(padT + ih).toFixed(1)} ${pts1[0][0].toFixed(1)},${(padT + ih).toFixed(1)}`;
  const corners = [[padL + 8, padT + 13, '低增·偏贵', 'var(--dim)', 'start'], [padL + iw - 8, padT + 13, '高增·已定价', 'var(--chart-2)', 'end'], [padL + 8, padT + ih - 6, '双低观察', 'var(--dim)', 'start'], [padL + iw - 8, padT + ih - 6, '低估成长 ★', 'var(--chart-1)', 'end']];

  let capY1 = Math.max(padT + 9, Math.min(padT + ih - 9, sy(medPe)));
  let capY2 = Math.max(padT + 9, Math.min(padT + ih - 9, pts1[pts1.length - 1][1]));
  if (Math.abs(capY1 - capY2) < 17) {
    const mid = (capY1 + capY2) / 2;
    capY1 = capY1 <= capY2 ? Math.max(padT + 9, mid - 8.5) : Math.min(padT + ih - 9, mid + 8.5);
    capY2 = capY1 <= capY2 ? Math.min(padT + ih - 9, capY1 + 17) : Math.max(padT + 9, capY1 - 17);
  }
  const rx = padL + iw + 3, rw = padR - 6;
  const rightCaps = `<g aria-hidden="true">`
    + `<line x1="${padL}" y1="${sy(medPe).toFixed(1)}" x2="${padL + iw}" y2="${sy(medPe).toFixed(1)}" stroke="var(--chart-1)" stroke-opacity="0.35" stroke-dasharray="3 3"/>`
    + `<rect x="${rx}" y="${(capY1 - 8).toFixed(1)}" width="${rw}" height="16" rx="4" style="fill:color-mix(in srgb,var(--chart-1) 20%,var(--card));stroke:color-mix(in srgb,var(--chart-1) 50%,var(--line));stroke-width:1"/>`
    + `<text x="${rx + rw / 2}" y="${(capY1 + 3.5).toFixed(1)}" font-size="11" font-weight="700" fill="var(--fg-strong)" text-anchor="middle">中${medPe.toFixed(1)}x</text>`
    + `<rect x="${rx}" y="${(capY2 - 8).toFixed(1)}" width="${rw}" height="16" rx="4" style="fill:color-mix(in srgb,var(--chart-2) 20%,var(--card));stroke:color-mix(in srgb,var(--chart-2) 50%,var(--line));stroke-width:1"/>`
    + `<text x="${rx + rw / 2}" y="${(capY2 + 3.5).toFixed(1)}" font-size="11" font-weight="700" fill="var(--fg-strong)" text-anchor="middle">PEG=1</text></g>`;

  const pinItems = pts.filter((r) => state.pinned[r.code]).map((r) => {
    let w = 0;
    for (const ch of String(r.name || '')) w += ch.charCodeAt(0) > 255 ? 11.34 : 6.3;
    return { name: r.name, x: sx(r.g_pct), y: sy(r.pe_fwd), w: Math.max(18, w) + 6 };
  });
  if (pinItems.length) layoutPinLabels(pinItems, W - padR + 12, H);

  el.innerHTML = `<svg viewBox="0 0 ${W} ${H}" width="100%" height="${H}">`
    + `<polygon points="${cloudPoly}" style="fill:color-mix(in srgb,var(--chart-1) 9%,transparent)"/>`
    + xTicks.map((gg) => { const x = px(gg).toFixed(1); return `<line x1="${x}" y1="${padT}" x2="${x}" y2="${padT + ih}" stroke="var(--line-soft)"/><text x="${x}" y="${H - 10}" font-size="11" fill="var(--dim)" text-anchor="middle">${gg}%</text>`; }).join('')
    + yTicks.map((pp) => { const y = py(pp); return `<line x1="${padL}" y1="${y.toFixed(1)}" x2="${padL + iw}" y2="${y.toFixed(1)}" stroke="var(--line-soft)"/><text x="${padL - 6}" y="${(y + 3.5).toFixed(1)}" font-size="11" fill="var(--dim)" text-anchor="end">${pp}</text><text x="${padL + iw + 6}" y="${(y + 3.5).toFixed(1)}" font-size="11" fill="var(--dim)">${pp}x</text>`; }).join('')
    + `<path d="${dPath15}" fill="none" stroke="var(--chart-2)" stroke-opacity="0.55" stroke-width="1.35" stroke-dasharray="4 4"/>`
    + `<path d="${dPath1}" fill="none" stroke="var(--chart-1)" stroke-opacity="0.82" stroke-width="1.65" stroke-dasharray="5 3"/>`
    + rightCaps
    + corners.map(([x, y, t, c, a]) => `<text x="${x}" y="${y}" font-size="11" font-weight="700" fill="${c}" text-anchor="${a}" stroke="var(--card)" stroke-width="2.6" paint-order="stroke" pointer-events="none">${t}</text>`).join('')
    + `<text x="${padL + iw / 2}" y="${H - 1}" font-size="11" fill="var(--dim)" text-anchor="middle">一致预期增速 G（%）${state.scLogAxis ? '（对数）' : ''}</text><text x="12" y="${padT + ih / 2}" font-size="11" fill="var(--dim)" transform="rotate(-90 12 ${padT + ih / 2})">前向 PE</text>`
    + `<line data-xh="1" x1="0" y1="${padT}" x2="0" y2="${padT + ih}" stroke="var(--fg-strong)" stroke-opacity="0.36" stroke-dasharray="3 3" style="display:none;pointer-events:none"/>`
    + `<line data-yh="1" x1="${padL}" y1="0" x2="${padL + iw}" y2="0" stroke="var(--fg-strong)" stroke-opacity="0.36" stroke-dasharray="3 3" style="display:none;pointer-events:none"/>`
    + pts.map((r, idx) => {
      const rad = Math.max(3.4, Math.min(11.5, 2 + Math.sqrt(r.mcap_yi || 50) / 15)), clamped = r.g_pct > maxG || r.pe_fwd > maxPE, c = colorOf(r);
      return `<circle cx="${sx(r.g_pct).toFixed(1)}" cy="${sy(r.pe_fwd).toFixed(1)}" r="${rad.toFixed(1)}" fill="${c}" opacity="${clamped ? 0.52 : 0.84}" ${clamped ? `stroke="${c}" stroke-width="1.2" stroke-dasharray="2 2" ` : ''}data-sc-idx="${idx}" data-ctx="stock" data-code="${esc(r.code)}" data-name="${esc(r.name)}" style="cursor:pointer"></circle>`;
    }).join('')
    + pinItems.map((p) => `<circle cx="${p.x.toFixed(1)}" cy="${p.y.toFixed(1)}" r="7" fill="none" stroke="var(--fg-strong)" stroke-width="1.3" pointer-events="none"/>${p.bx != null ? `<text x="${p.bx.toFixed(1)}" y="${p.by.toFixed(1)}" font-size="11" font-weight="600" fill="var(--fg-strong)" stroke="var(--bg)" stroke-width="2.6" paint-order="stroke" pointer-events="none">${esc(p.name)}</text>` : ''}`).join('') + '</svg>';

  const setIdleReadout = () => {
    if (!readoutEl) return;
    readoutEl.innerHTML = `<span class="val-tone-dim">样本 <b>${pts.length}</b> 只</span><i class="val-read-sep">|</i>`
      + `<span>中位前向PE <b>${fmtNum(medPe, 1)}x</b> · 中位G <b>${fmtPct(medG, 1, false)}</b></span><i class="val-read-sep">|</i>`
      + `<span style="color:var(--chart-1)">低估云带(PEG≤1) <b>${lowN}</b> 只</span><i class="val-read-sep">|</i>`
      + `<span class="val-tone-dim">已钉 <b>${pinItems.length}</b> 只（单击圆点钉住）</span>`;
  };
  setIdleReadout();

  const svg = el.querySelector('svg'), xh = svg?.querySelector('[data-xh="1"]'), yh = svg?.querySelector('[data-yh="1"]');
  if (!svg) return;
  const ptsScreen = pts.map((r) => ({ r, x: sx(r.g_pct), y: sy(r.pe_fwd) }));
  svg.addEventListener('mousemove', (ev) => {
    const rect = svg.getBoundingClientRect();
    const mx = rect?.width > 0 ? (ev.clientX - rect.left) * (W / rect.width) : padL;
    const my = rect?.height > 0 ? (ev.clientY - rect.top) * (H / rect.height) : padT;
    if (xh && yh && mx >= padL && mx <= padL + iw && my >= padT && my <= padT + ih) {
      xh.setAttribute('x1', mx.toFixed(1)); xh.setAttribute('x2', mx.toFixed(1)); xh.style.display = 'block';
      yh.setAttribute('y1', my.toFixed(1)); yh.setAttribute('y2', my.toFixed(1)); yh.style.display = 'block';
    }
    const t = ev.target?.closest?.('[data-sc-idx]');
    let hit = t ? pts[Number(t.getAttribute('data-sc-idx'))] : null;
    if (!hit && rect?.width > 0) {
      let best = 36;
      for (const p of ptsScreen) { const d = Math.hypot(p.x - mx, p.y - my); if (d < best) { best = d; hit = p.r; } }
    }
    if (hit && readoutEl) {
      const ip = derived.indPctMap[hit.code];
      readoutEl.innerHTML = `<b>${esc(hit.name)}</b> <span class="val-tone-dim">${esc(hit.code)} · ${esc(hit.industry || '—')}</span><i class="val-read-sep">|</i>`
        + `<span>前向PE <b>${fmtNum(hit.pe_fwd, 1)}x</b> · 增速G <b>${fmtPct(hit.g_pct, 1, false)}</b></span><i class="val-read-sep">|</i>`
        + `<span>PEG <b>${fmtNum(hit.peg, 2)}</b>${ip != null ? ` (行业P${ip})` : ''} · 市值 <b>${fmtYi(hit.mcap_yi)}</b></span>`;
    }
    if (!t) return tipApi.hide();
    const r = pts[Number(t.getAttribute('data-sc-idx'))];
    const ip = derived.indPctMap[r.code], dxHit = derived.dxMap?.[normCode6(r.code)];
    tipApi.show(ev.clientX, ev.clientY, `<b>${esc(r.name)}</b> <span class="val-tone-dim">${esc(r.code)}</span><br>行业：${esc(r.industry || '—')} · 行业分位：${ip == null ? '—' : ip + '%'}<br>前向PE：${fmtNum(r.pe_fwd, 1)}x · 增速G：${fmtPct(r.g_pct, 1, false)}<br>PEG：<b>${fmtNum(r.peg, 2)}</b> · 市值：${fmtYi(r.mcap_yi)}${dxHit ? `<br>${esc(dxHit.badge)}` : ''}<br><span class="val-tone-dim">单击钉住名称 · 右键开菜单</span>`);
  });
  svg.addEventListener('mouseleave', () => {
    if (xh) xh.style.display = 'none';
    if (yh) yh.style.display = 'none';
    setIdleReadout();
    tipApi.hide();
  });
  const rerender = typeof onPinChange === 'function' ? onPinChange : () => renderScatterSvg(el, derived, state, tipApi, undefined, readoutEl);
  svg.addEventListener('click', (ev) => {
    const t = ev.target?.closest?.('[data-sc-idx]');
    let r = t ? pts[Number(t.getAttribute('data-sc-idx'))] : null;
    if (!r && svg.getBoundingClientRect) {
      const rect = svg.getBoundingClientRect();
      if (rect?.width > 0 && rect.height > 0) {
        const [mx, my] = [(ev.clientX - rect.left) * (W / rect.width), (ev.clientY - rect.top) * (H / rect.height)];
        let best = 12;
        for (const cand of pts) { const d = Math.hypot(sx(cand.g_pct) - mx, sy(cand.pe_fwd) - my); if (d <= best) { best = d; r = cand; } }
      }
    }
    if (!r) { if (Object.keys(state.pinned).length) { state.pinned = {}; rerender(); } return; }
    if (state.pinned[r.code]) delete state.pinned[r.code];
    else if (Object.keys(state.pinned).length < 30) state.pinned[r.code] = true;
    rerender();
  });
}

function buildCompareDockHtml(selectedCodes, rawPool) {
  if (!selectedCodes.length) return '';
  const byCode = Object.fromEntries(rawPool.map((r) => [r.code, r])), rows = selectedCodes.map((c) => byCode[c]).filter(Boolean);
  if (!rows.length) return '';
  const trs = rows.map((r) => {
    const [ptCls, ptTxt] = PEG_TAG[pegTone(r.peg)] || ['', ''];
    return `<tr data-ctx="stock" data-code="${esc(r.code)}" data-name="${esc(r.name)}"><td class="l"><button type="button" class="val-link-btn" data-open-kline="${esc(r.code)}" data-open-name="${esc(r.name)}">${esc(r.name)}</button> <span class="val-code-mono">${esc(r.code)}</span></td><td class="l val-tone-dim">${esc(r.industry || '—')}</td><td>${fmtNum(r.price, 2)}</td><td><b>${fmtNum(r.peg, 2)}</b> ${ptCls ? `<span class="val-tag ${ptCls}">${ptTxt}</span>` : ''}</td><td>${fmtNum(r.pe_fwd, 1)}x</td><td>${fmtPct(r.g_pct, 1, false)}</td><td>${fmtPct(r.cagr_fwd2y_pct, 1, false)}</td><td>${fmtNum(r.roe_pct, 1)}%</td><td>${fmtYi(r.mcap_yi)}</td><td><button type="button" class="val-icon-btn" data-unsel="${esc(r.code)}" title="移除对比">✕</button></td></tr>`;
  }).join('');
  return `<div class="val-cmp-dock"><div class="val-cmp-hd"><span>多股对比（${rows.length}/5）</span><button type="button" class="val-btn" data-clear-sel="1">清空对比</button></div><table class="val-cmp-tbl"><thead><tr><th class="l">标的</th><th class="l">行业</th><th>现价</th><th>PEG</th><th>前向PE</th><th>增速G</th><th>2Y CAGR</th><th>ROE</th><th>市值</th><th></th></tr></thead><tbody>${trs}</tbody></table></div>`;
}

export function renderPoolPage(container, ctx) {
  const { data, derived, state, tipApi, closeValMenus, onStateChange, onOpenKpi, onOpenCalc } = ctx;
  const rpShort = data?.meta?.report_period_short || '', thr = derived.quant.threshold != null ? derived.quant.threshold.toFixed(2) : '—', pm = derived.pm;
  const poolDenom = Math.max(1, derived.pool.length), validPct = derived.valid.length / poolDenom * 100, okPct = derived.ok.length / Math.max(1, derived.valid.length) * 100;
  const consPct = pm.n_triple ? (pm.consistent_n / pm.n_triple * 100) : 0, steepPct = derived.steepList.length / Math.max(1, derived.valid.length) * 100;
  const cabins = [
    { id: 'pool', label: '候选股池', val: String(derived.pool.length), unit: '只', pill: rpShort || '全池', pillTone: '', sub: '剔金融地产 · 行业均衡配额', railPct: 100, railTip: '全市场候选样本基数' },
    { id: 'valid', label: '有效 PEG', val: String(derived.valid.length), unit: '只', pill: `覆盖 ${Math.round(validPct)}%`, pillTone: '', sub: '一致预期有效覆盖样本', railPct: validPct, railTip: `一致预期有效覆盖率 ${validPct.toFixed(1)}%` },
    { id: 'quantile', label: '低估名单', val: String(derived.ok.length), unit: '只', pill: `PEG≤${thr}`, pillTone: 'cool', sub: '最低 20% 分位精选池', railPct: okPct, railTip: `低估名单占比 ${okPct.toFixed(1)}%` },
    { id: 'median', label: '名单中位 PEG', val: fmtNum(derived.okMed, 2), unit: 'x', pill: derived.okMed != null && derived.okMed < 1 ? '低估锚' : '均衡锚', pillTone: derived.okMed != null && derived.okMed < 1 ? 'cool' : '', sub: '低估名单中枢估值倍数', railPct: derived.okMed == null ? 0 : clampPct((1.5 - derived.okMed) / 1.5 * 100), railTip: '名单中位 PEG 性价比刻度' },
    { id: 'consist', label: '三口径一致', val: pm.n_triple ? `${pm.consistent_n}/${pm.n_triple}` : '—', unit: '', pill: pm.consistent_pct != null ? `${Math.round(pm.consistent_pct)}%` : '待统计', pillTone: consPct >= 70 ? 'cool' : '', sub: `秩相关 ${pm.spearman_1y_cagr ?? '—'}`, railPct: consPct, railTip: '1Y / CAGR / 保守三口径一致率' },
    { id: 'steep', label: '增速陡峭预警', val: String(derived.steepList.length), unit: '只', pill: derived.steepList.length > 0 ? '防高基数' : '平稳', pillTone: derived.steepList.length > 0 ? 'hot' : '', sub: '明年G − 2Y CAGR > 10pct', railPct: steepPct, railTip: `增速陡峭预警占比 ${steepPct.toFixed(1)}%` },
  ];
  const subStats = [
    ['ratio', 'PEG<1占比', fmtNum(derived.okRatio, 1) + '%'], ['pefwd', '平均前向PE', derived.peFwdAvg == null ? '—' : derived.peFwdAvg.toFixed(1) + 'x'],
    ['gavg', '平均增速G', derived.gAvg == null ? '—' : derived.gAvg.toFixed(1) + '%'], ['cagr', '2Y CAGR均', derived.cagrAvg == null ? '—' : derived.cagrAvg.toFixed(1) + '%'],
    ['def', '防御溢价', derived.defList.length ? `${fmtNum(derived.defPegAvg, 1)}x(${derived.defList.length})` : '0'], ['pelow', 'PE历史低位', `${derived.peLowList.length}只`], ['small', '小盘占比', fmtNum(derived.smallPct, 0) + '%'],
  ];
  const tierTotal = derived.okHard.length + derived.mid.length + derived.hi.length || 1, pctW = (n) => (n / tierTotal * 100).toFixed(1);
  const filtered = filterAndSortPool(derived, state), selSet = new Set(state.selectedCodes);
  const arrow = (k) => (state.sortKey === k ? (state.sortAsc ? ' ▲' : ' ▼') : ''), rangeTone = (v) => (v != null && v < 25 ? 'is-low' : (v != null && v > 75 ? 'is-hi' : ''));
  const dual = (m, s, mc = '', sc = '', l = false) => `<td${l ? ' class="l"' : ''}><div class="val-cell-main${mc}">${m}</div><div class="val-cell-sub${sc}">${s}</div></td>`;

  const rowsHtml = filtered.length ? filtered.map((r, idx) => {
    const isTop = r.peg != null && (derived.quant.threshold != null ? r.peg <= derived.quant.threshold : r.peg < 1), isSel = selSet.has(r.code);
    const chgCls = ' ' + toneCls(r.change_pct > 0 ? 'up' : (r.change_pct < 0 ? 'down' : 'dim')), [sp, gd, ip] = [spreadOf(r), growthDiff(r), derived.indPctMap[r.code]];
    const [ptCls, ptTxt] = PEG_TAG[pegTone(r.peg)] || ['', ''];
    const pegPill = ptCls ? `<span class="val-tag ${ptCls}">${ptTxt}</span>` : '';
    const consTag = r.peg_consistent == null ? '' : `<span class="val-tag ${r.peg_consistent ? 'is-ok' : 'is-warn'}">${r.peg_consistent ? '一致' : '分歧'}</span>`;
    const riskTags = (gd != null && gd > THRESHOLDS.steep ? `<span class="val-tag is-warn" title="增速陡峭：明年G ${fmtNum(r.g_pct, 1)}% 比 2Y CAGR ${fmtNum(r.cagr_fwd2y_pct, 1)}% 高 +${gd.toFixed(0)}pct">陡峭</span>` : '')
      + (r.g_pct != null && r.g_pct < THRESHOLDS.defG && r.peg != null && r.peg >= THRESHOLDS.defPeg ? `<span class="val-tag is-accent" title="防御溢价：增速G ${fmtNum(r.g_pct, 1)}% &lt; 8% 且 PEG ${fmtNum(r.peg, 1)}x ≥ 3">防御溢价</span>` : '');
    const dxHit = derived.dxMap?.[normCode6(r.code)];
    const dxTag = dxHit ? `<span class="val-tag val-dx-tag ${dxHit.tone}" data-dx-cross="${esc(dxHit.code)}" title="${esc(dxHit.tipText)}">${esc(dxHit.badge)}</span>` : '';
    const peMeter = renderMeter(r.pe3y_pct == null ? '分位—' : `分位${Math.round(r.pe3y_pct)}%`, r.pe3y_pct, rangeTone(r.pe3y_pct), 'PE 历史分位（越低越便宜）');
    const indMeter = renderMeter(ip == null ? '—' : `${ip}%`, ip, rangeTone(ip), '行业内 PEG 分位（越低越便宜）', true);
    const spMeter = renderMeter(sp == null ? '歧—' : `歧${Math.round(sp)}%`, sp, sp > 40 ? 'is-hi' : (sp > 20 ? 'is-warn' : 'is-low'), '机构 EPS 预测分歧度 (max−min)/mean');
    const gradeTag = r.score_grade ? `<span class="val-tag ${r.score_grade === 'S' || r.score_grade === 'A' ? 'is-accent' : ''}">${esc(r.score_grade)}</span>` : '';
    return `<tr data-code="${esc(r.code)}" data-name="${esc(r.name)}" data-ctx="stock"${isSel ? ' class="is-sel"' : ''}>`
      + `<td class="l"><div class="val-sel-cell"><input type="checkbox" data-sel-code="${esc(r.code)}"${isSel ? ' checked' : ''} aria-label="对比 ${esc(r.name)}"><span class="val-rank${isTop ? ' is-top' : ''}">${idx + 1}</span></div></td>`
      + dual(`<button type="button" class="val-link-btn" data-open-kline="${esc(r.code)}" data-open-name="${esc(r.name)}" title="左键开 K 线 · 右键菜单">${esc(r.name)}</button>${riskTags}`, `<span class="val-code-mono">${esc(r.code)}</span><span>·</span><button type="button" class="val-ind-btn" data-open-industry="${esc(r.industry || '')}" title="点击跳板块卡 · Shift点击过滤本页">${esc(r.industry || '—')}</button>${dxTag}`, '', '', true)
      + dual(fmtNum(r.price, 2), `<span class="val-chg-pill">${fmtPct(r.change_pct, 2)}</span>`, '', chgCls)
      + dual(`<span>${fmtNum(r.peg, 2)}</span>${pegPill}${consTag}`, `C ${fmtNum(r.peg_cagr, 2)} · 保 ${fmtNum(r.peg_cons, 2)}`)
      + dual(r.pe_fwd == null ? '—' : fmtNum(r.pe_fwd, 1) + 'x', `<span>TTM ${fmtNum(r.pe_ttm, 1)}</span>${peMeter}`)
      + dual(fmtPct(r.g_pct, 1, false), `2Y ${fmtPct(r.cagr_fwd2y_pct, 1, false)}`) + `<td>${indMeter}</td>`
      + dual(r.roe_pct == null ? '—' : fmtNum(r.roe_pct, 1) + '%', `净利 ${fmtPct(r.np_yoy_pct, 0)}`)
      + dual(fmtYi(r.mcap_yi), `<span>${r.analyst_count == null ? '—' : r.analyst_count + '家'}${r.analyst_count != null && r.analyst_count <= 2 ? ' ⚠️' : ''}</span>${spMeter}`)
      + `<td><div class="val-cell-main">${gradeTag} <span>${r.score_total == null ? '—' : fmtNum(r.score_total, 1)}</span> <button type="button" class="val-icon-btn" data-calc-code="${esc(r.code)}" title="查看 PEG 计算明细">🔍</button></div></td></tr>`;
  }).join('') : '<tr><td colspan="10"><div class="val-empty">当前筛选条件下无匹配股票</div></td></tr>';

  const cols = [
    ['c-sel', null, '选/#', true], ['c-stk', 'name', '标的 / 行业', true], ['c-px', 'change_pct', '现价/涨跌'], ['c-peg', 'peg', 'PEG(三口径)'], ['c-pe', 'pe_fwd', '前向PE/分位'],
    ['c-g', 'g_pct', '增速G/2Y'], ['c-indp', 'ind_pct', '行业分位'], ['c-qual', 'roe_pct', `ROE/净利${rpShort ? '·' + esc(rpShort.slice(-3)) : ''}`], ['c-cap', 'mcap_yi', '市值/机构'], ['c-sc', 'score_total', '六维/明细'],
  ];
  const qFilters = derived.dxHitCount > 0 ? [...QUICK_FILTERS, ['daxiao', `攻守共振 ${derived.dxHitCount}`]] : QUICK_FILTERS;
  const scTools = `<div class="val-panel-tools">${valDropHtml('scColor', '着色', SC_COLOR_OPTS, state.scColorMode, { activeWhenNot: 'peg', rightAlign: true })}${valDropHtml('scAxis', '刻度', SC_AXIS_OPTS, state.scLogAxis ? 'log' : 'linear', { activeWhenNot: 'linear', rightAlign: true })}<button type="button" class="val-chip" data-sc-toggle="collapse">${state.scCollapsed ? '展开图谱' : '收起图谱'}</button></div>`;
  const scBody = `<div id="valScatterBar" class="val-chart-bar"${state.scCollapsed ? ' hidden' : ''}><div id="valScatterReadout" class="val-chart-readout">正在对齐散点截面…</div></div><div id="valScatterBox" class="val-svg-box"${state.scCollapsed ? ' hidden' : ''}></div>`;
  const poolBody = `<div class="val-toolbar"><input id="valSearchInput" class="val-input" type="text" value="${esc(state.search)}" placeholder="搜索代码 / 名称 / 行业">${qFilters.map(([id, lab]) => `<button type="button" class="val-chip${state.quickFilter === id ? ' on' : ''}" data-qf="${id}">${lab}</button>`).join('')}${valDropHtml('sortKey', '排序', SORT_OPTIONS, state.sortKey, { activeWhenNot: 'peg', id: 'valSortDrop' })}<button type="button" class="val-chip" data-sort-dir="1">${state.sortAsc ? '升序 ▲' : '降序 ▼'}</button></div>`
    + `<div class="val-pool-wrap"><table id="poolTable" class="val-pool-tbl"><colgroup>${cols.map(([c]) => `<col class="${c}">`).join('')}</colgroup><thead><tr>${cols.map(([, k, lab, l]) => `<th${l ? ' class="l"' : ''}${k ? ` data-sort="${k}"` : ''}>${lab}${k ? arrow(k) : ''}</th>`).join('')}</tr></thead><tbody id="tbody">${rowsHtml}</tbody></table></div>${buildCompareDockHtml(state.selectedCodes, derived.rawPool)}`;

  container.innerHTML =
    `<div class="val-kpis">${cabins.map(valHeroCabinHtml).join('')}</div>`
    + `<div class="val-substrip"><div class="val-subpills">${subStats.map(([id, lab, val]) => `<button type="button" class="val-pill-stat" data-kpi-id="${id}">${lab} <b>${esc(val)}</b></button>`).join('')}</div>`
    + `<div class="val-tier-wrap" title="点击色段按 PEG 分档筛选成长池"><div class="val-tier-bar"><button type="button" class="val-tier-seg is-low" style="width:${pctW(derived.okHard.length)}%" data-tier-filter="lt1" aria-label="PEG小于1"></button><button type="button" class="val-tier-seg is-mid" style="width:${pctW(derived.mid.length)}%" data-tier-filter="lt15" aria-label="PEG1到1.5"></button><button type="button" class="val-tier-seg is-hi" style="width:${pctW(derived.hi.length)}%" data-tier-filter="gt15" aria-label="PEG大于1.5"></button></div><span class="val-tier-leg">低${derived.okHard.length} · 合${derived.mid.length} · 贵${derived.hi.length}</span></div></div>`
    + panelHtml('PE-G 散点象限图', 'PEG = 前向PE ÷ (G×100) · 冷色云带 PEG≤1 · 单击散点钉住标的', scBody, scTools)
    + panelHtml('估值成长池', `零横向滚动紧凑 10 列 · 攻守交叉印章 · 报告期 ${esc(rpShort || '最新')}`, poolBody, `<div class="val-panel-tools"><span class="val-tone-dim">${filtered.length} / ${derived.pool.length} 只</span></div>`);

  if (!state.scCollapsed) renderScatterSvg(container.querySelector('#valScatterBox'), derived, state, tipApi, undefined, container.querySelector('#valScatterReadout'));

  bindValDrops(container, closeValMenus, (k) => {
    if (k === 'scColor') return { opts: SC_COLOR_OPTS, cur: state.scColorMode, set: (v) => { state.scColorMode = v; onStateChange(); } };
    if (k === 'scAxis') return { opts: SC_AXIS_OPTS, cur: state.scLogAxis ? 'log' : 'linear', set: (v) => { state.scLogAxis = v === 'log'; onStateChange(); } };
    if (k === 'sortKey') return { opts: SORT_OPTIONS, cur: state.sortKey, set: (v) => { state.sortKey = v; onStateChange(); } };
    return null;
  });

  let searchTimer = null;
  container.querySelector('#valSearchInput')?.addEventListener('input', (ev) => { clearTimeout(searchTimer); searchTimer = setTimeout(() => { state.search = ev.target.value; onStateChange(); }, 100); });
  container.addEventListener('mouseover', (ev) => {
    const badge = ev.target?.closest?.('[data-dx-cross]'), hit = badge && derived.dxMap?.[badge.getAttribute('data-dx-cross')];
    if (hit) tipApi.show(ev.clientX || 24, ev.clientY || 24, hit.tipHtml);
  });
  container.addEventListener('mousemove', (ev) => {
    const badge = ev.target?.closest?.('[data-dx-cross]'), hit = badge && derived.dxMap?.[badge.getAttribute('data-dx-cross')];
    if (hit) tipApi.show(ev.clientX || 24, ev.clientY || 24, hit.tipHtml);
  });
  container.addEventListener('mouseout', (ev) => { if (ev.target?.closest?.('[data-dx-cross]')) tipApi.hide(); });
  container.addEventListener('click', (ev) => {
    const t = ev.target;
    if (!t?.closest || t.closest('[data-valdrop]')) return;
    let h;
    if ((h = t.closest('[data-kpi-id]'))) return onOpenKpi(h.getAttribute('data-kpi-id'));
    if ((h = t.closest('[data-calc-code]'))) return onOpenCalc(h.getAttribute('data-calc-code'));
    if ((h = t.closest('[data-tier-filter]'))) state.quickFilter = state.quickFilter === h.getAttribute('data-tier-filter') ? 'all' : h.getAttribute('data-tier-filter');
    else if ((h = t.closest('[data-sc-toggle]'))) {
      const m = h.getAttribute('data-sc-toggle');
      if (m === 'collapse') state.scCollapsed = !state.scCollapsed;
    } else if ((h = t.closest('[data-qf]'))) state.quickFilter = h.getAttribute('data-qf');
    else if (t.closest('[data-sort-dir]')) state.sortAsc = !state.sortAsc;
    else if ((h = t.closest('th[data-sort]'))) { const k = h.getAttribute('data-sort'); if (state.sortKey === k) state.sortAsc = !state.sortAsc; else { state.sortKey = k; state.sortAsc = k === 'peg' || k === 'pe_fwd' || k === 'ind_pct'; } }
    else if ((h = t.closest('[data-unsel]'))) state.selectedCodes = state.selectedCodes.filter((x) => x !== h.getAttribute('data-unsel'));
    else if (t.closest('[data-clear-sel]')) state.selectedCodes = [];
    else return;
    onStateChange();
  });
  container.addEventListener('change', (ev) => {
    const chk = ev.target?.closest?.('input[data-sel-code]');
    if (!chk) return;
    const code = chk.getAttribute('data-sel-code');
    if (chk.checked && state.selectedCodes.length >= 5) { chk.checked = false; return; }
    state.selectedCodes = chk.checked ? (state.selectedCodes.includes(code) ? state.selectedCodes : [...state.selectedCodes, code]) : state.selectedCodes.filter((x) => x !== code);
    onStateChange();
  });
}
