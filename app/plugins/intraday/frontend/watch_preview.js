// 盘中第 4 Tab「个股盯盘」(watch) 右侧联动预览舱（分时 / 55日K / 双图自由切换，锁高零跳变十字读数）
import { esc, num, pct } from './format.js';
import { KLINE_FETCH_LIMIT, KLINE_SHOW_N, buildKlineSvgPaths, prepareKlineBars } from './indexgrid_kline.js';
import { WATCH_PRICE_H, WATCH_VIEW_W, WATCH_VOL_H, buildStockIntradayModel, fmtStockAmount } from './watch_calc.js';
import { NOTE_ICON_SVG, syncPreviewNoteDom } from './watch_notes.js';

export { KLINE_FETCH_LIMIT, KLINE_SHOW_N };

const fmtDateShort = (raw) => {
  const d = String(raw || '').replace(/\D/g, '');
  return d.length >= 8 ? `${d.slice(4, 6)}-${d.slice(6, 8)}` : String(raw || '—');
};

export function buildPreviewHtml() {
  const midY = (WATCH_PRICE_H / 2).toFixed(1);
  const q1 = (WATCH_PRICE_H * 0.25).toFixed(1), q3 = (WATCH_PRICE_H * 0.75).toFixed(1);
  return `<div class="itw-pv-hd">`
    + `<div class="itw-pv-id" data-ctx="stock" data-code="" data-name="">`
    + `<span class="itw-pv-nm">未选标的</span><span class="itw-pv-cd"></span>`
    + `<span class="itw-pv-px">—</span><span class="itw-chg">—</span><span class="itw-pv-badges itw-badges"></span>`
    + `<button type="button" class="itw-pv-note" data-watch-note="" data-watch-name="" hidden>${NOTE_ICON_SVG}<span class="itw-pv-note-txt"></span></button></div>`
    + `<div class="itw-pv-tools">`
    + `<div class="itw-seg" role="group" aria-label="预览图模式">`
    + `<button type="button" class="itw-seg-btn" data-watch-cmode="intraday" aria-pressed="true">分时</button>`
    + `<button type="button" class="itw-seg-btn" data-watch-cmode="kline" aria-pressed="false">55日K</button>`
    + `<button type="button" class="itw-seg-btn itw-dual-btn" data-watch-cmode="dual" aria-pressed="false">双图</button>`
    + `</div>`
    + `<button type="button" class="itw-kbtn" data-open-kline="" data-open-name="">完整K线 ↗</button>`
    + `</div></div>`
    + `<div class="itw-charts">`
    + `<div class="itw-chart-box itw-box-intra">`
    + `<div class="itw-ro-bar"><span class="itw-ro-tag"><i class="itw-swatch is-c1"></i>分时 · <i class="itw-swatch is-c2"></i>均价</span><span class="itw-ro-txt itw-ro-intra">—</span></div>`
    + `<div class="itw-plot-wrap"><div class="itw-svg-col itw-col-intra">`
    + `<svg class="itw-svg-price" viewBox="0 0 ${WATCH_VIEW_W} ${WATCH_PRICE_H}" preserveAspectRatio="none" aria-hidden="true">`
    + `<line class="itw-grid-ln" x1="0" y1="${q1}" x2="${WATCH_VIEW_W}" y2="${q1}"></line>`
    + `<line class="itw-base-ln" x1="0" y1="${midY}" x2="${WATCH_VIEW_W}" y2="${midY}"></line>`
    + `<line class="itw-grid-ln" x1="0" y1="${q3}" x2="${WATCH_VIEW_W}" y2="${q3}"></line>`
    + `<path class="itw-area" d=""></path><path class="itw-avg-ln" d=""></path><path class="itw-px-ln" d=""></path></svg>`
    + `<svg class="itw-svg-vol" viewBox="0 0 ${WATCH_VIEW_W} ${WATCH_VOL_H}" preserveAspectRatio="none" aria-hidden="true">`
    + `<path class="itw-vup" d=""></path><path class="itw-vdn" d=""></path></svg>`
    + `<span class="itw-cur itw-cur-intra" hidden></span><span class="itw-cur-h itw-cur-h-intra" hidden></span><div class="itw-plot-empty itw-emp-intra">选择左侧标的查看分时走势</div></div>`
    + `<div class="itw-yax itw-yax-intra"><span class="is-up">—</span><span class="is-mid">—</span><span class="is-dn">—</span></div></div>`
    + `<div class="itw-xax"><span>09:30</span><span>10:30</span><span>11:30·13:00</span><span>14:00</span><span>15:00</span></div>`
    + `</div>`
    + `<div class="itw-chart-box itw-box-kline" hidden>`
    + `<div class="itw-ro-bar"><span class="itw-ro-tag">近55日K · <i class="itw-swatch is-c1"></i>白线 <i class="itw-swatch is-c2"></i>黄线</span><span class="itw-ro-txt itw-ro-kline">—</span></div>`
    + `<div class="itw-plot-wrap"><div class="itw-svg-col itw-col-kline">`
    + `<svg class="itw-svg-price" viewBox="0 0 ${WATCH_VIEW_W} ${WATCH_PRICE_H}" preserveAspectRatio="none" aria-hidden="true">`
    + `<line class="itw-grid-ln" x1="0" y1="${q1}" x2="${WATCH_VIEW_W}" y2="${q1}"></line>`
    + `<line class="itw-grid-ln" x1="0" y1="${midY}" x2="${WATCH_VIEW_W}" y2="${midY}"></line>`
    + `<line class="itw-grid-ln" x1="0" y1="${q3}" x2="${WATCH_VIEW_W}" y2="${q3}"></line>`
    + `<path class="itw-kw-up" d=""></path><path class="itw-kw-dn" d=""></path>`
    + `<path class="itw-kb-up" d=""></path><path class="itw-kb-dn" d=""></path>`
    + `<path class="itw-k-white" d=""></path><path class="itw-k-yellow" d=""></path></svg>`
    + `<svg class="itw-svg-vol" viewBox="0 0 ${WATCH_VIEW_W} ${WATCH_VOL_H}" preserveAspectRatio="none" aria-hidden="true">`
    + `<path class="itw-kv-up itw-vup" d=""></path><path class="itw-kv-dn itw-vdn" d=""></path></svg>`
    + `<span class="itw-cur itw-cur-kline" hidden></span><span class="itw-cur-h itw-cur-h-kline" hidden></span><div class="itw-plot-empty itw-emp-kline">加载近 55 根日 K…</div></div>`
    + `<div class="itw-yax itw-yax-kline"><span>—</span><span class="is-mid">—</span><span>—</span></div></div>`
    + `<div class="itw-xax itw-xax-kline"><span>—</span><span>—</span><span>—</span></div>`
    + `</div></div>`;
}

export function bindPreviewDom(host) {
  const q = (s) => host.querySelector(s);
  return {
    idBox: q('.itw-pv-id'), nm: q('.itw-pv-nm'), cd: q('.itw-pv-cd'), px: q('.itw-pv-px'), chg: q('.itw-pv-id .itw-chg'),
    badges: q('.itw-pv-badges'), noteBtn: q('.itw-pv-note'), noteTxt: q('.itw-pv-note-txt'), kbtn: q('.itw-kbtn'), dualBtn: q('.itw-dual-btn'),
    modeBtns: Array.from(host.querySelectorAll('[data-watch-cmode]')),
    boxIntra: q('.itw-box-intra'), roIntra: q('.itw-ro-intra'), colIntra: q('.itw-col-intra'), curIntra: q('.itw-cur-intra'), curIntraH: q('.itw-cur-h-intra'), empIntra: q('.itw-emp-intra'),
    area: q('.itw-area'), avgLn: q('.itw-avg-ln'), pxLn: q('.itw-px-ln'), vUp: q('.itw-box-intra .itw-vup'), vDn: q('.itw-box-intra .itw-vdn'),
    yIntra: Array.from(host.querySelectorAll('.itw-yax-intra span')),
    boxKline: q('.itw-box-kline'), roKline: q('.itw-ro-kline'), colKline: q('.itw-col-kline'), curKline: q('.itw-cur-kline'), curKlineH: q('.itw-cur-h-kline'), empKline: q('.itw-emp-kline'),
    kwUp: q('.itw-kw-up'), kwDn: q('.itw-kw-dn'), kbUp: q('.itw-kb-up'), kbDn: q('.itw-kb-dn'),
    kWhite: q('.itw-k-white'), kYellow: q('.itw-k-yellow'), kvUp: q('.itw-kv-up'), kvDn: q('.itw-kv-dn'),
    yKline: Array.from(host.querySelectorAll('.itw-yax-kline span')),
    xKline: Array.from(host.querySelectorAll('.itw-xax-kline span')),
  };
}

function intraReadoutHtml(model, idx) {
  if (!model?.ok) return esc(model?.reason || '暂无分时数据');
  const sp = idx != null ? model.slotPoints[idx] : model.lastPt;
  if (!sp || sp.close == null) return `<b>${esc(sp?.t || '—')}</b><span class="itw-ro-sep">｜</span>未成交`;
  const sep = '<span class="itw-ro-sep">｜</span>';
  const pTxt = sp.pct != null ? pct(sp.pct, 2) : '—';
  const avgTxt = sp.avg != null ? `均 ${num(sp.avg, 2)}` : '均 —';
  const amtTxt = sp.amount > 0 ? `额 ${fmtStockAmount(sp.amount)}` : '';
  return `<b>${esc(sp.t)}</b>${sep}价 <b>${esc(num(sp.close, 2))}</b> (${esc(pTxt)})${sep}${esc(avgTxt)}${sep}昨收 ${esc(num(model.preClose, 2))}${amtTxt ? sep + esc(amtTxt) : ''}`;
}

function klineReadoutHtml(prep, idx) {
  if (!prep?.ok || !prep.bars.length) return '暂无日 K 数据';
  const b = prep.bars[idx != null ? idx : (prep.bars.length - 1)];
  if (!b) return '—';
  const sep = '<span class="itw-ro-sep">｜</span>';
  const pTxt = b.pct != null ? pct(b.pct, 2) : '—';
  const yw = (b.white != null && b.yellow != null) ? `${sep}白 ${num(b.white, 2)} · 黄 ${num(b.yellow, 2)}` : '';
  return `<b>${esc(fmtDateShort(b.date))}</b>${sep}收 <b>${esc(num(b.close, 2))}</b> (${esc(pTxt)})${sep}高 ${esc(num(b.high, 2))} 低 ${esc(num(b.low, 2))}${yw}${b.vol > 0 ? sep + '额 ' + esc(fmtStockAmount(b.vol)) : ''}`;
}

export function effectiveChartMode(st) {
  if (st.wideLayout) return (st.userChartMode === 'intraday' || st.userChartMode === 'kline') ? st.userChartMode : 'dual';
  return (st.chartMode === 'kline' || st.chartMode === 'dual') ? st.chartMode : 'intraday';
}

export function syncPreviewVisibility(st) {
  const pv = st.pv;
  if (!pv) return;
  const eff = effectiveChartMode(st);
  if (pv.dualBtn) pv.dualBtn.hidden = false;
  pv.modeBtns.forEach((b) => {
    const m = b.getAttribute('data-watch-cmode');
    b.setAttribute('aria-pressed', m === eff ? 'true' : 'false');
  });
  if (pv.boxIntra) pv.boxIntra.hidden = eff === 'kline';
  if (pv.boxKline) pv.boxKline.hidden = eff === 'intraday';
}

export function paintPreviewHeader(st, row, visibleList) {
  const pv = st.pv;
  if (!pv) return;
  if (!row) {
    pv.nm.textContent = '暂无选中标的'; pv.cd.textContent = ''; pv.px.textContent = '—';
    pv.chg.className = 'itw-chg'; pv.chg.textContent = '—'; pv.badges.innerHTML = ''; syncPreviewNoteDom(pv, null);
    pv.idBox.setAttribute('data-code', ''); pv.idBox.setAttribute('data-name', '');
    pv.kbtn.setAttribute('data-open-kline', ''); pv.kbtn.setAttribute('data-open-name', '');
    pv.kbtn.disabled = true;
    return;
  }
  pv.kbtn.disabled = false;
  pv.nm.textContent = row.name;
  pv.cd.textContent = row.code;
  pv.px.textContent = row.priceText;
  pv.chg.className = 'itw-chg' + (row.chgCls ? ' ' + row.chgCls : '');
  pv.chg.textContent = row.chgText;
  pv.badges.innerHTML = (row.pills || []).map((p) => `<span class="itw-bd ${esc(p.cls)}" title="${esc(p.tip || p.label)}">${esc(p.label)}</span>`).join('');
  syncPreviewNoteDom(pv, row);
  pv.idBox.setAttribute('data-code', row.code);
  pv.idBox.setAttribute('data-name', row.name);
  pv.kbtn.setAttribute('data-open-kline', row.code);
  pv.kbtn.setAttribute('data-open-name', row.name);
  pv.kbtn._klineList = visibleList || null;
}

export function paintPreviewIntraday(st, payload, row, loadingText = '') {
  const pv = st.pv;
  if (!pv) return;
  if (loadingText && !payload) {
    pv.area.setAttribute('d', ''); pv.avgLn.setAttribute('d', ''); pv.pxLn.setAttribute('d', '');
    pv.vUp.setAttribute('d', ''); pv.vDn.setAttribute('d', '');
    pv.empIntra.textContent = loadingText; pv.empIntra.hidden = false;
    pv.roIntra.textContent = loadingText;
    pv.yIntra.forEach((el) => { el.textContent = '—'; });
    if (pv.curIntra) pv.curIntra.hidden = true; if (pv.curIntraH) pv.curIntraH.hidden = true;
    st.intraModel = null;
    return;
  }
  const model = buildStockIntradayModel(payload, row, WATCH_VIEW_W, WATCH_PRICE_H, WATCH_VOL_H);
  st.intraModel = model;
  if (!model.ok) {
    pv.area.setAttribute('d', ''); pv.avgLn.setAttribute('d', ''); pv.pxLn.setAttribute('d', '');
    pv.vUp.setAttribute('d', ''); pv.vDn.setAttribute('d', '');
    pv.empIntra.textContent = model.reason || '暂无分时数据'; pv.empIntra.hidden = false;
    pv.roIntra.textContent = model.reason || '暂无分时数据';
    pv.yIntra.forEach((el) => { el.textContent = '—'; });
    if (pv.curIntra) pv.curIntra.hidden = true; if (pv.curIntraH) pv.curIntraH.hidden = true;
    return;
  }
  pv.empIntra.hidden = true;
  pv.area.setAttribute('d', model.areaD);
  pv.avgLn.setAttribute('d', model.avgD);
  pv.pxLn.setAttribute('d', model.priceD);
  pv.vUp.setAttribute('d', model.volUpD);
  pv.vDn.setAttribute('d', model.volDnD);
  const hStr = model.halfPct.toFixed(2);
  if (pv.yIntra[0]) pv.yIntra[0].textContent = `${num(model.hi, 2)} +${hStr}%`;
  if (pv.yIntra[1]) pv.yIntra[1].textContent = `昨 ${num(model.preClose, 2)}`;
  if (pv.yIntra[2]) pv.yIntra[2].textContent = `${num(model.lo, 2)} -${hStr}%`;
  pv.roIntra.innerHTML = intraReadoutHtml(model, st.intraHoverIdx);
}

export function paintPreviewKline(st, barsPayload, loadingText = '') {
  const pv = st.pv;
  if (!pv) return;
  if (loadingText && !barsPayload) {
    ['kwUp', 'kwDn', 'kbUp', 'kbDn', 'kWhite', 'kYellow', 'kvUp', 'kvDn'].forEach((k) => pv[k]?.setAttribute('d', ''));
    pv.empKline.textContent = loadingText; pv.empKline.hidden = false;
    pv.roKline.textContent = loadingText;
    if (pv.curKline) pv.curKline.hidden = true; if (pv.curKlineH) pv.curKlineH.hidden = true;
    st.kPrep = null;
    return;
  }
  const prep = barsPayload?.ok !== undefined && Array.isArray(barsPayload.bars) && barsPayload.lo !== undefined
    ? barsPayload
    : prepareKlineBars(barsPayload, KLINE_SHOW_N);
  st.kPrep = prep;
  if (!prep?.ok || !prep.bars.length) {
    ['kwUp', 'kwDn', 'kbUp', 'kbDn', 'kWhite', 'kYellow', 'kvUp', 'kvDn'].forEach((k) => pv[k]?.setAttribute('d', ''));
    pv.empKline.textContent = '暂无日 K 数据'; pv.empKline.hidden = false;
    pv.roKline.textContent = '暂无日 K 数据';
    pv.yKline.forEach((el) => { el.textContent = '—'; });
    pv.xKline.forEach((el) => { el.textContent = '—'; });
    if (pv.curKline) pv.curKline.hidden = true; if (pv.curKlineH) pv.curKlineH.hidden = true;
    return;
  }
  pv.empKline.hidden = true;
  const paths = buildKlineSvgPaths(prep, WATCH_VIEW_W, WATCH_PRICE_H, WATCH_VOL_H);
  pv.kwUp.setAttribute('d', paths.wickUp); pv.kwDn.setAttribute('d', paths.wickDn);
  pv.kbUp.setAttribute('d', paths.bodyUp); pv.kbDn.setAttribute('d', paths.bodyDn);
  pv.kWhite.setAttribute('d', paths.white); pv.kYellow.setAttribute('d', paths.yellow);
  pv.kvUp.setAttribute('d', paths.volUp); pv.kvDn.setAttribute('d', paths.volDn);
  [prep.hi, (prep.hi + prep.lo) / 2, prep.lo].forEach((v, i) => { if (pv.yKline[i]) pv.yKline[i].textContent = num(v, 2); });
  const mid = prep.bars[Math.floor(prep.bars.length / 2)], last = prep.bars[prep.bars.length - 1];
  [prep.bars[0].date, mid?.date || '', last.date].forEach((d, i) => { if (pv.xKline[i]) pv.xKline[i].textContent = fmtDateShort(d); });
  pv.roKline.innerHTML = klineReadoutHtml(prep, st.kHoverIdx);
}

function syncHorzCrosshair(colEl, hEl, clientY, colRect) {
  if (!hEl) return;
  const priceSvg = colEl?.querySelector?.('.itw-svg-price');
  const pRect = priceSvg?.getBoundingClientRect?.();
  if (pRect && pRect.height > 0 && colRect?.height > 0) {
    const py = clientY - pRect.top;
    if (py < 0 || py > pRect.height) { hEl.hidden = true; return; }
    hEl.style.top = (((clientY - colRect.top) / colRect.height) * 100).toFixed(2) + '%';
    hEl.hidden = false;
    return;
  }
  if (colRect?.height > 0) {
    const yf = Math.max(0, Math.min(1, (clientY - colRect.top) / colRect.height));
    hEl.style.top = (yf * 100).toFixed(2) + '%';
    hEl.hidden = false;
  } else {
    hEl.hidden = true;
  }
}

export function bindPreviewHover(st, signalOpt) {
  const pv = st.pv;
  if (!pv) return;
  if (pv.colIntra) {
    pv.colIntra.addEventListener('pointermove', (ev) => {
      const m = st.intraModel, rect = pv.colIntra.getBoundingClientRect();
      if (!m?.ok || !(rect.width > 0)) return;
      const frac = Math.max(0, Math.min(1, (ev.clientX - rect.left) / rect.width));
      const idx = Math.min(m.lastIdx >= 0 ? m.lastIdx : (m.slotPoints.length - 1), Math.round(frac * (m.slotPoints.length - 1)));
      st.intraHoverIdx = idx;
      pv.curIntra.style.left = (((idx / Math.max(1, m.slotPoints.length - 1)) * 100)).toFixed(2) + '%';
      pv.curIntra.hidden = false;
      syncHorzCrosshair(pv.colIntra, pv.curIntraH, ev.clientY, rect);
      pv.roIntra.innerHTML = intraReadoutHtml(m, idx);
    }, signalOpt);
    pv.colIntra.addEventListener('pointerleave', () => {
      st.intraHoverIdx = null; pv.curIntra.hidden = true;
      if (pv.curIntraH) pv.curIntraH.hidden = true;
      if (st.intraModel?.ok) pv.roIntra.innerHTML = intraReadoutHtml(st.intraModel, null);
    }, signalOpt);
  }
  if (pv.colKline) {
    pv.colKline.addEventListener('pointermove', (ev) => {
      const prep = st.kPrep, rect = pv.colKline.getBoundingClientRect();
      if (!prep?.ok || !prep.bars.length || !(rect.width > 0)) return;
      const frac = Math.max(0, Math.min(1, (ev.clientX - rect.left) / rect.width));
      const idx = Math.max(0, Math.min(prep.bars.length - 1, Math.floor(frac * prep.bars.length)));
      st.kHoverIdx = idx;
      pv.curKline.style.left = (((idx + 0.5) / prep.bars.length) * 100).toFixed(2) + '%';
      pv.curKline.hidden = false;
      syncHorzCrosshair(pv.colKline, pv.curKlineH, ev.clientY, rect);
      pv.roKline.innerHTML = klineReadoutHtml(prep, idx);
    }, signalOpt);
    pv.colKline.addEventListener('pointerleave', () => {
      st.kHoverIdx = null; pv.curKline.hidden = true;
      if (pv.curKlineH) pv.curKlineH.hidden = true;
      if (st.kPrep?.ok) pv.roKline.innerHTML = klineReadoutHtml(st.kPrep, null);
    }, signalOpt);
  }
}
