// 盘中第 4 Tab「个股盯盘」(watch) 顶带 + 左表渲染层（原地单格 patch 零跳行、克制微闪、毛玻璃分组胶囊）
import { esc, fmtAmount, num, pct } from './format.js';
import {
  WATCH_ANCHORS, WATCH_POOLS, buildAnchorMiniPath, classifyWatchClock,
  finite, fmtClockStamp, normDate8, normalizeSelectionRows, normalizeWatchlistRows,
} from './watch_calc.js';
import { buildPreviewHtml, paintPreviewHeader } from './watch_preview.js';

export function buildLevelsLookup(doc) {
  const out = Object.create(null);
  for (const row of (Array.isArray(doc?.items) ? doc.items : [])) {
    const lvs = (Array.isArray(row?.key_levels) ? row.key_levels : []).filter((k) => k && (finite(k.price) > 0 || finite(k.distance_pct) != null));
    if (!lvs.length || !row.code) continue;
    const eff = lvs.filter((k) => k.effective !== false);
    const pick = (eff.length ? eff : lvs).reduce((a, b) => (Math.abs(finite(a.distance_pct) ?? 999) <= Math.abs(finite(b.distance_pct) ?? 999) ? a : b));
    const c = String(row.code).trim().toUpperCase(), c6 = c.split('.')[0];
    out[c] = pick; if (c6 && !out[c6]) out[c6] = pick;
  }
  return out;
}

function holdingsLookup(shared) {
  const out = Object.create(null);
  for (const h of (Array.isArray(shared?.amv?.holdings) ? shared.amv.holdings : [])) {
    const c = String(h?.code || '').trim().toUpperCase(), c6 = c.split('.')[0];
    if (c) { out[c] = h; if (c6 && !out[c6]) out[c6] = h; }
  }
  return out;
}

function benchPctOf(shared) {
  const mq = Array.isArray(shared?.intraday?.market_quotes) ? shared.intraday.market_quotes : [];
  const findQ = (code) => mq.find((q) => String(q?.code || '').trim().toUpperCase() === code);
  const qAll = findQ('880008.SH'), qSh = findQ('000001.SH');
  return finite(qAll?.change_pct ?? qAll?.pct) ?? finite(shared?.amv?.all?.amv_pct) ?? finite(qSh?.change_pct ?? qSh?.pct);
}

export const calendarDatesOf = (shared) => (Array.isArray(shared?.allA?.rows) ? shared.allA.rows : []).map((r) => r?.date).filter(Boolean);

export function getClockState(st) {
  const shared = st.getShared() || {};
  const docHidden = typeof document !== 'undefined' && !!document.hidden;
  const sessPhase = shared.intraday?.session?.phase || st.rawQuotesDoc?.phase || st.rawPoolDoc?.meta?.live_phase || '';
  const frozen = Boolean(st.rawQuotesDoc?.frozen_close || st.rawPoolDoc?.meta?.frozen_close);
  return classifyWatchClock({
    now: st.nowFn(), alive: st.alive, tabActive: st.active, docHidden,
    replay: st.isReplay(), serverPhase: sessPhase, frozenClose: frozen,
  });
}

export function rebuildRowsFromRaw(st) {
  const shared = st.getShared() || {};
  const opt = {
    groupId: st.groupId, benchPct: benchPctOf(shared),
    levelsMap: st.levelsMap, holdingsMap: holdingsLookup(shared),
    calendarDates: calendarDatesOf(shared),
    fallbackTradeDate8: normDate8(shared.intraday?.session?.date || shared.breadth?.date || ''),
  };
  st.rows = st.pool === 'watchlist'
    ? normalizeWatchlistRows(st.rawPoolDoc, opt)
    : normalizeSelectionRows(st.rawPoolDoc, st.rawQuotesDoc, opt);
  st.rowMap = new Map(st.rows.map((r) => [r.code, r]));
}

export function paintTopStrip(st) {
  if (!st?.alive || !st.dom.anchors) return;
  const shared = st.getShared() || {};
  const mq = Array.isArray(shared.intraday?.market_quotes) ? shared.intraday.market_quotes : [];
  const gridToday = shared.gridToday || {}, heroSeries = shared.heroSeries || {};
  const sparkMap = shared.spark?.sparks || shared.spark?.series || shared.spark || {};
  const ancHtml = WATCH_ANCHORS.map((a) => {
    const q = mq.find((x) => String(x?.code || '').trim().toUpperCase() === a.code) || {};
    const ser = gridToday[a.code] || heroSeries[a.code];
    const px = finite(q.price) ?? (ser?.ok ? ser.lastClose : null);
    const chg = finite(q.change_pct ?? q.pct) ?? (ser?.ok ? ser.lastPct : null);
    const tone = chg > 0 ? 'is-up' : (chg < 0 ? 'is-dn' : '');
    let pts = ser?.ok ? ser.pct : null;
    if (!pts && Array.isArray(sparkMap[a.code])) pts = sparkMap[a.code];
    const d = pts ? buildAnchorMiniPath(pts, ser?.ok ? 0 : pts[0], 64, 24) : '';
    return `<div class="itw-anchor" data-ctx="stock" data-code="${esc(a.code)}" data-name="${esc(a.name)}" data-open-kline="${esc(a.code)}" data-open-name="${esc(a.name)}" title="点击打开 ${esc(a.name)} K 线">`
      + `<div class="itw-anc-meta"><span class="itw-anc-nm">${esc(a.name)}</span>`
      + `<span class="itw-anc-nums"><span class="itw-anc-px">${px != null ? esc(num(px, 2)) : '—'}</span>`
      + `<span class="itw-anc-pct ${tone}">${chg != null ? esc(pct(chg, 2)) : '—'}</span></span></div>`
      + `<svg class="itw-anc-svg" viewBox="0 0 64 24" preserveAspectRatio="none" aria-hidden="true">`
      + `<line class="itw-anc-zero" x1="0" y1="12" x2="64" y2="12"></line>`
      + (d ? `<path class="itw-anc-line ${tone}" d="${d}"></path>` : '') + `</svg></div>`;
  }).join('');

  const bt = shared.breadth?.today || {};
  const to = shared.intraday?.market_turnover || shared.intraday?.turnover || {};
  const upN = finite(bt.up), dnN = finite(bt.down), flN = finite(bt.flat) ?? 0;
  const tot = (upN != null && dnN != null && (upN + dnN + flN) > 0) ? (upN + dnN + flN) : 0;
  const uW = tot ? ((upN / tot) * 100).toFixed(1) : '50', dW = tot ? ((dnN / tot) * 100).toFixed(1) : '50';
  const fW = tot ? Math.max(0, 100 - Number(uW) - Number(dW)).toFixed(1) : '0';
  const amt = finite(bt.amount) ?? finite(to.total_amount);
  const diffPct = to.prev_time_source === 'qmt-1m' ? finite(to.prev_same_time_diff_pct) : null;
  const mktHtml = `<div class="itw-mkt-pill"><div class="itw-mkt-top"><span>涨跌</span>`
    + (upN != null && dnN != null ? `<em class="is-up">${esc(upN)}</em><span>/</span><em class="is-dn">${esc(dnN)}</em>` : '<b>—</b>')
    + `</div><div class="itw-tug"><span class="itw-tug-u" style="width:${uW}%"></span><span class="itw-tug-f" style="width:${fW}%"></span><span class="itw-tug-d" style="width:${dW}%"></span></div></div>`
    + `<div class="itw-mkt-pill"><div class="itw-mkt-top"><span>两市额</span><b>${amt != null ? esc(fmtAmount(amt)) : '—'}</b></div>`
    + `<div class="itw-mkt-sub">${diffPct != null ? `较昨同刻 ${esc(pct(diffPct, 1))}` : (bt.limit_up != null ? `涨停 ${esc(bt.limit_up)} · 跌停 ${esc(bt.limit_down ?? 0)}` : '全市场成交')}</div></div>`;

  const clk = getClockState(st);
  const qDoc = st.rawQuotesDoc;
  const qHasQuotes = qDoc?.quotes && Object.keys(qDoc.quotes).length > 0;
  const qTd8 = normDate8(qDoc?.trade_date);
  const qAsof8 = normDate8(qDoc?.asof);
  const useQAsof = qHasQuotes && qDoc?.asof && (!clk.frozen || !qTd8 || !qAsof8 || qAsof8 <= qTd8);
  const rawTs = (useQAsof ? qDoc.asof : '')
    || st.rawPoolDoc?.quote_asof
    || st.rawPoolDoc?.meta?.live_asof
    || shared.amv?.asof
    || qDoc?.trade_date
    || st.rawPoolDoc?.date
    || shared.intraday?.session?.date
    || '';
  const tsTxt = fmtClockStamp(rawTs) || '待同步';
  const sig = [ancHtml, mktHtml, clk.phase, clk.label, tsTxt].join('#');
  if (sig === st.topSig) return;
  st.topSig = sig;
  st.dom.anchors.innerHTML = ancHtml;
  st.dom.mkt.innerHTML = mktHtml;
  st.dom.clock.setAttribute('data-phase', clk.phase);
  st.dom.clockSt.textContent = clk.label;
  st.dom.clockTs.textContent = tsTxt;
}

export function extractGroupOptions(pool, doc) {
  const opts = [{ id: '', name: '全部分组' }];
  if (!doc || typeof doc !== 'object') return opts;
  for (const g of (Array.isArray(doc.groups) ? doc.groups : [])) {
    if (pool === 'watchlist') {
      if (g && g.kind === 'stock' && g.id) opts.push({ id: String(g.id), name: `${g.name || g.id}${g.count != null ? ` (${g.count})` : ''}` });
    } else {
      const id = String(g?.key || g?.name || '').trim();
      if (id) opts.push({ id, name: `${String(g.name || id).replace(/精选Top30/g, '精选池')}${Array.isArray(g.rows) ? ` (${g.rows.length})` : ''}` });
    }
  }
  return opts;
}

export function syncGroupPillDom(st) {
  if (!st.dom.dropLbl || !st.dom.dropMenu) return;
  const cur = st.groupOptions.find((g) => g.id === st.groupId) || st.groupOptions[0] || { id: '', name: '全部分组' };
  st.dom.dropLbl.textContent = cur.name;
  st.dom.dropPill?.classList.toggle('is-filtered', !!st.groupId);
  st.dom.dropWrap?.classList.toggle('open', !!st.menuOpen);
  st.dom.dropPill?.setAttribute('aria-expanded', st.menuOpen ? 'true' : 'false');
  st.dom.dropMenu.hidden = !st.menuOpen;
  if (st.menuOpen) {
    st.dom.dropMenu.innerHTML = st.groupOptions.map((g) => `<button type="button" class="itw-drop-opt${g.id === st.groupId ? ' on' : ''}" data-watch-grp="${esc(g.id)}"><span>${esc(g.name)}</span><i class="itw-drop-chk">${g.id === st.groupId ? '✓' : ''}</i></button>`).join('');
  }
}

function sortRowsOnce(rows, sort) {
  if (!sort?.key) return rows.slice();
  const k = sort.key, mul = sort.dir === 'asc' ? 1 : -1;
  const valOf = (r) => (k === 'chg' ? r.chgPct : (k === 'rs' ? r.rsPct : (k === 'amt' ? r.amount : (k === 'lv' && r.lv?.dist != null ? Math.abs(r.lv.dist) : null))));
  return rows.slice().sort((a, b) => {
    const va = valOf(a), vb = valOf(b), na = va == null || !Number.isFinite(va), nb = vb == null || !Number.isFinite(vb);
    if (na && nb) return 0;
    return na ? 1 : (nb ? -1 : (va - vb) * mul);
  });
}

export function visibleRowsOf(st, keepOrder) {
  const kw = String(st.query || '').trim().toLowerCase();
  const filtered = kw ? st.rows.filter((r) => r.code.toLowerCase().includes(kw) || r.name.toLowerCase().includes(kw)) : st.rows;
  if (keepOrder && st.orderedCodes.length) {
    const rank = new Map(st.orderedCodes.map((c, i) => [c, i]));
    return filtered.slice().sort((a, b) => (rank.get(a.code) ?? 1e6) - (rank.get(b.code) ?? 1e6));
  }
  const ordered = sortRowsOnce(filtered, st.sort);
  st.orderedCodes = ordered.map((r) => r.code);
  return ordered;
}

function rowCellsHtml(r) {
  const xday = r.crossText ? `<span class="itw-xday${r.crossXdxr ? ' is-xdxr' : ''}" title="跨日选股参考">${esc(r.crossText)}</span>` : '';
  const badges = (r.pills || []).length
    ? r.pills.map((p) => `<span class="itw-bd ${esc(p.cls)}" title="${esc(p.tip || p.label)}">${esc(p.label)}</span>`).join('')
    : '<span class="itw-num is-mut">—</span>';
  return `<td class="l"><div class="itw-stk-cell"><i class="itw-gdot ${esc(r.dotCls)}" aria-hidden="true"></i>`
    + `<span class="itw-nm" title="${esc(`${r.name} (${r.code})`)}">${esc(r.name)}</span><span class="itw-cd">${esc(r.code6)}</span>`
    + `<button type="button" class="itw-row-kbtn" data-open-kline="${esc(r.code)}" data-open-name="${esc(r.name)}" title="打开完整 K 线">K线↗</button></div></td>`
    + `<td><div class="itw-px-wrap"><span class="itw-px">${esc(r.priceText)}</span><span class="itw-chg ${esc(r.chgCls)}">${esc(r.chgText)}</span>${xday}</div></td>`
    + `<td><span class="itw-num ${esc(r.rsCls)}">${esc(r.rsText)}</span></td>`
    + `<td><span class="itw-num${r.amount == null ? ' is-mut' : ''}">${esc(r.amountText)}</span></td>`
    + `<td class="l"><div class="itw-badges">${badges}</div></td>`
    + `<td><span class="itw-lv ${esc(r.lv?.cls || '')}" title="${esc(r.lv?.tip || '')}">${esc(r.lv?.text || '—')}</span></td>`;
}

function syncKlineListsOnDom(st, vis) {
  const pass = vis.map((r) => ({ code: r.code, name: r.name }));
  st.dom.tbody?.querySelectorAll('tr.itw-tr, [data-open-kline]').forEach((n) => { n._klineList = pass; });
  if (st.pv?.kbtn) st.pv.kbtn._klineList = pass;
  return pass;
}

function patchRowsInPlace(st, vis) {
  const trs = st.dom.tbody?.querySelectorAll('tr.itw-tr');
  if (!trs?.length || trs.length !== vis.length) return false;
  for (let i = 0; i < vis.length; i += 1) {
    if (trs[i].getAttribute('data-code') !== vis[i].code) return false;
  }
  for (let i = 0; i < vis.length; i += 1) {
    const r = vis[i], tr = trs[i], prevPx = st.prevPrices.get(r.code);
    tr.classList.toggle('is-sel', r.code === st.selected);
    tr.innerHTML = rowCellsHtml(r);
    if (prevPx != null && r.price != null && r.price !== prevPx) {
      const cls = r.price > prevPx ? 'is-tick-up' : 'is-tick-dn';
      tr.classList.remove('is-tick-up', 'is-tick-dn'); void tr.offsetWidth; tr.classList.add(cls);
    }
    if (r.price != null) st.prevPrices.set(r.code, r.price);
  }
  syncKlineListsOnDom(st, vis);
  return true;
}

export function renderList(st, opts = {}, onNeedPreview = null) {
  if (!st?.alive || !st.dom.tbody) return;
  const vis = visibleRowsOf(st, !!opts.livePatch);
  if (st.dom.cnt) st.dom.cnt.textContent = `${vis.length} 只`;
  st.dom.root?.classList.toggle('is-compact', !!st.compact);
  st.dom.compactBtn?.setAttribute('aria-pressed', st.compact ? 'true' : 'false');
  st.dom.poolBtns?.forEach((b) => b.setAttribute('aria-pressed', b.getAttribute('data-watch-pool') === st.pool ? 'true' : 'false'));
  syncGroupPillDom(st);

  if (!vis.length) {
    st.dom.tbody.innerHTML = '';
    st.dom.empty.hidden = false;
    st.dom.empty.textContent = st.listLoading ? '正在同步池内行情快照…' : (st.query ? '当前筛选无匹配标的' : '当前池暂无股票标的');
    paintPreviewHeader(st, null, []);
    return;
  }
  st.dom.empty.hidden = true;
  const prevSel = st.selected;
  if (!prevSel || !vis.some((r) => r.code === prevSel)) st.selected = vis[0].code;
  const selChanged = st.selected !== prevSel;

  if (!opts.livePatch || !patchRowsInPlace(st, vis)) {
    st.dom.tbody.innerHTML = vis.map((r) => `<tr class="itw-tr${r.code === st.selected ? ' is-sel' : ''}" data-ctx="stock" data-code="${esc(r.code)}" data-name="${esc(r.name)}" tabindex="-1">${rowCellsHtml(r)}</tr>`).join('');
    vis.forEach((r) => { if (r.price != null) st.prevPrices.set(r.code, r.price); });
    syncKlineListsOnDom(st, vis);
  }

  paintPreviewHeader(st, st.rowMap.get(st.selected) || vis[0], vis.map((r) => ({ code: r.code, name: r.name })));
  if ((selChanged || opts.forcePreview) && typeof onNeedPreview === 'function') onNeedPreview(st.selected);
}

export function buildWatchShellHtml(st) {
  const poolBtns = WATCH_POOLS.map((p) => `<button type="button" class="itw-seg-btn" data-watch-pool="${esc(p.id)}" aria-pressed="${p.id === st.pool ? 'true' : 'false'}">${esc(p.label)}</button>`).join('');
  return `<div class="itw-root${st.compact ? ' is-compact' : ''}" tabindex="-1">`
    + `<div class="itw-top-strip"><div class="itw-anchors"></div><div class="itw-mkt-cluster"><div class="itw-mkt-box" style="display:flex;gap:6px"></div>`
    + `<div class="itw-clock-pill" data-phase="post_close"><i class="itw-clock-dot"></i><span class="itw-clock-st">待同步</span><span class="itw-clock-ts"></span></div></div></div>`
    + `<div class="itw-stage"><div class="itw-left"><div class="itw-toolbar"><div class="itw-tb-l">`
    + `<div class="itw-seg" role="group" aria-label="盯盘股票池">${poolBtns}</div>`
    + `<div class="itw-drop-wrap"><button type="button" class="itw-drop-pill" aria-expanded="false"><span class="itw-drop-lbl">全部分组</span><i class="itw-drop-caret">▾</i></button><div class="itw-drop-menu" hidden></div></div>`
    + `</div><div class="itw-tb-r">`
    + `<input type="search" class="itw-search" placeholder="筛代码 / 简称…" autocomplete="off" spellcheck="false" aria-label="筛选池内标的"/>`
    + `<button type="button" class="itw-pill-btn itw-compact-btn" aria-pressed="${st.compact ? 'true' : 'false'}" title="切换标准/紧致行高">紧致</button>`
    + `<span class="itw-cnt">0 只</span></div></div>`
    + `<div class="itw-tbl-wrap"><table class="itw-tbl"><colgroup><col class="c-stk"/><col class="c-px"/><col class="c-rs"/><col class="c-amt"/><col class="c-st"/><col class="c-lv"/></colgroup>`
    + `<thead><tr><th class="l">标的</th><th data-watch-sort="chg">现价 / 涨跌</th><th data-watch-sort="rs">强弱 RS</th><th data-watch-sort="amt">成交额</th><th class="l">状态 / 共振</th><th data-watch-sort="lv">距预警 / 止损</th></tr></thead>`
    + `<tbody></tbody></table><div class="itw-empty">切换至个股盯盘后自动同步池快照</div></div></div>`
    + `<div class="itw-right">${buildPreviewHtml()}</div></div></div>`;
}

export function queryWatchDom(host) {
  const q = (s) => host.querySelector(s);
  return {
    root: q('.itw-root'), anchors: q('.itw-anchors'), mkt: q('.itw-mkt-box'),
    clock: q('.itw-clock-pill'), clockSt: q('.itw-clock-st'), clockTs: q('.itw-clock-ts'),
    poolBtns: Array.from(host.querySelectorAll('[data-watch-pool]')),
    dropWrap: q('.itw-drop-wrap'), dropPill: q('.itw-drop-pill'), dropLbl: q('.itw-drop-lbl'), dropMenu: q('.itw-drop-menu'),
    search: q('.itw-search'), compactBtn: q('.itw-compact-btn'), cnt: q('.itw-cnt'),
    tbody: q('.itw-tbl tbody'), empty: q('.itw-empty'), right: q('.itw-right'),
  };
}
