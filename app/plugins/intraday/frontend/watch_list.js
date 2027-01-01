// 盘中第 4 Tab「个股盯盘」(watch) 顶带 + 左表与向下抽屉渲染层（去代码/去行内K线钮、分组自由勾选排序抽屉、指标列动态排序、零跳行 patch）
import { esc, fmtAmount, num, pct } from './format.js';
import {
  RECENT_SEL_GROUP_ID, WATCH_ANCHORS, WATCH_COLUMNS, buildAnchorMiniPath, classifyWatchClock,
  finite, fmtClockStamp, normDate8, normalizeColumnPrefs, normalizeSelectionRows,
  normalizeWatchGroups, normalizeWatchlistRows, resolveRecentSelection,
} from './watch_calc.js';
import { buildPreviewHtml, paintPreviewHeader, paintPreviewIntraday, paintPreviewKline } from './watch_preview.js';
import { buildNoteOverlaysHtml, renderRowNoteHtml } from './watch_notes.js';

const COL_META = new Map(WATCH_COLUMNS.map((c) => [c.id, c]));
export const LS_ROW_ORDER = 'it_watch_row_order';

export function effectiveRowOrderKey(st) {
  if (st.groupId === RECENT_SEL_GROUP_ID) {
    const rm = st.recentMeta || {};
    return (rm.source === 'watchlist' && rm.targetGroupId) ? String(rm.targetGroupId) : RECENT_SEL_GROUP_ID;
  }
  return String(st.groupId || '');
}

export function savedRowOrderFor(st, key) {
  if (key && key !== RECENT_SEL_GROUP_ID) {
    const grp = (Array.isArray(st.rawPoolDoc?.groups) ? st.rawPoolDoc.groups : []).find((g) => g && g.id === key);
    if (Array.isArray(grp?.item_order) && grp.item_order.length) return grp.item_order;
  }
  const local = st.rowOrderByGrp && Array.isArray(st.rowOrderByGrp[key]) ? st.rowOrderByGrp[key] : null;
  return local && local.length ? local : null;
}

function applyRowOrder(rows, orderCodes) {
  if (!Array.isArray(orderCodes) || !orderCodes.length) return rows.slice();
  const rank = new Map(orderCodes.map((c, i) => [String(c).trim().toUpperCase(), i]));
  return rows.slice().sort((a, b) => {
    const ra = rank.get(a.code) ?? 1e6;
    const rb = rank.get(b.code) ?? 1e6;
    return ra - rb;
  });
}

export function clearRowDragMarks(host) {
  host?.querySelectorAll?.('.is-col-over,.is-drag-over,.is-row-dragging,.is-row-drop-before,.is-row-drop-after')
    .forEach((n) => n.classList.remove('is-col-over', 'is-drag-over', 'is-row-dragging', 'is-row-drop-before', 'is-row-drop-after'));
}

export function commitRowReorder(st, fromCode, toCode, placeAfter, renderFn) {
  if (!st || !fromCode || !toCode || fromCode === toCode) return false;
  const key = effectiveRowOrderKey(st);
  const baseOrder = applyRowOrder(st.rows, savedRowOrderFor(st, key)).map((r) => r.code);
  const fi = baseOrder.indexOf(fromCode), ti = baseOrder.indexOf(toCode);
  if (fi < 0 || ti < 0 || fi === ti) return false;
  const nextOrder = baseOrder.slice();
  const [picked] = nextOrder.splice(fi, 1);
  let ins = nextOrder.indexOf(toCode);
  if (ins < 0) return false;
  if (placeAfter) ins += 1;
  nextOrder.splice(ins, 0, picked);

  if (st.sort?.key) st.sort = { key: '', dir: 'desc' };
  st.orderedCodes = nextOrder.slice();
  if (!st.rowOrderByGrp || typeof st.rowOrderByGrp !== 'object') st.rowOrderByGrp = {};
  st.rowOrderByGrp[key] = nextOrder.slice();
  try { localStorage.setItem(LS_ROW_ORDER, JSON.stringify(st.rowOrderByGrp)); } catch (e) {}

  if (st.rawPoolDoc && key !== RECENT_SEL_GROUP_ID) {
    if (key) {
      const grp = (Array.isArray(st.rawPoolDoc.groups) ? st.rawPoolDoc.groups : []).find((g) => g && g.id === key);
      if (grp) grp.item_order = nextOrder.slice();
    } else if (Array.isArray(st.rawPoolDoc.items)) {
      const rk = new Map(nextOrder.map((c, i) => [c, i]));
      st.rawPoolDoc.items.forEach((it) => { if (it?.kind === 'stock' && rk.has(String(it.code || '').trim().toUpperCase())) it.order = rk.get(String(it.code).trim().toUpperCase()); });
    }
  }
  if (typeof renderFn === 'function') renderFn(st);
  if (key !== RECENT_SEL_GROUP_ID && st.api?.post && !st.isReplay?.()) {
    Promise.resolve(st.api.post('/api/p/watchlist/reorder', { codes: nextOrder, group: key })).catch(() => {});
  }
  return true;
}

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
  const sessPhase = shared.intraday?.session?.phase || st.rawPoolDoc?.meta?.live_phase || '';
  const frozen = Boolean(st.rawMetricsDoc?.frozen || st.rawPoolDoc?.meta?.frozen_close);
  return classifyWatchClock({
    now: st.nowFn(), alive: st.alive, tabActive: st.active, docHidden,
    replay: st.isReplay(), serverPhase: sessPhase, frozenClose: frozen,
  });
}

export function syncPrefsState(st) {
  const colPref = normalizeColumnPrefs(st.colOrder, st.colHidden);
  st.colOrder = colPref.order;
  st.colHidden = colPref.hidden;
  st.activeCols = colPref.activeCols;
  st.recentMeta = resolveRecentSelection(st.rawPoolDoc, st.rawSelDoc, { now: st.nowFn() });
  const grpPref = normalizeWatchGroups(st.rawPoolDoc, st.grpOrder, st.grpPins, st.recentMeta);
  if (st.rawPoolDoc || st.rawSelDoc) {
    st.grpOrder = grpPref.order;
    st.grpPins = grpPref.pins;
    if (st.groupId && !grpPref.groups.some((g) => g.id === st.groupId)) st.groupId = '';
  }
  st.groupOptions = grpPref.groups;
}

export function rebuildRowsFromRaw(st) {
  syncPrefsState(st);
  const shared = st.getShared() || {};
  const common = {
    benchPct: benchPctOf(shared),
    levelsMap: st.levelsMap,
    holdingsMap: holdingsLookup(shared),
    metricsMap: st.rawMetricsDoc?.metrics || {},
    notesMap: st.notesMap || {},
    calendarDates: calendarDatesOf(shared),
    fallbackTradeDate8: normDate8(shared.intraday?.session?.date || st.nowFn().toISOString().slice(0, 10)),
  };
  if (st.groupId === RECENT_SEL_GROUP_ID) {
    const rm = st.recentMeta || { source: 'none' };
    if (rm.source === 'watchlist' && rm.targetGroupId) {
      st.rows = normalizeWatchlistRows(st.rawPoolDoc, { ...common, groupId: rm.targetGroupId });
    } else if (rm.source === 'selection_pool' || rm.source === 'selection_snap') {
      st.rows = normalizeSelectionRows(st.rawSelDoc, st.rawSelQuotesDoc, { ...common, usePoolItems: rm.source === 'selection_pool' });
    } else {
      st.rows = [];
    }
  } else {
    st.rows = normalizeWatchlistRows(st.rawPoolDoc, { ...common, groupId: st.groupId });
  }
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
  const rawTs = st.rawPoolDoc?.quote_asof || st.rawMetricsDoc?.asof || shared.amv?.asof || shared.intraday?.session?.date || '';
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

export function fitPinnedGroupsDom(st) {
  const bar = st.dom.grpBar, trig = st.dom.grpTrigger, pinsBox = st.dom.grpPins;
  if (!bar || !trig || !pinsBox) return;
  const pills = Array.from(pinsBox.querySelectorAll('.itw-pin-pill'));
  if (!pills.length) return;
  pills.forEach((p) => { p.hidden = false; });
  const barW = bar.getBoundingClientRect().width || 0;
  const trigW = trig.getBoundingClientRect().width || 0;
  if (!(barW > 0)) return;
  let used = trigW + 6;
  for (const p of pills) {
    const pw = (p.getBoundingClientRect().width || 58) + 4;
    if (used + pw <= barW) used += pw;
    else p.hidden = true;
  }
}

export function syncToolbarAndDrawerDom(st) {
  if (!st.dom.grpLbl) return;
  syncPrefsState(st);
  const cur = st.groupOptions.find((g) => g.id === st.groupId) || st.groupOptions[0] || { id: '', name: '全部分组' };
  st.dom.grpLbl.textContent = cur.name;
  const isGrpOpen = st.drawerMode === 'groups', isColOpen = st.drawerMode === 'cols';
  st.dom.grpTrigger?.classList.toggle('is-filtered', !!st.groupId);
  st.dom.grpTrigger?.setAttribute('aria-expanded', isGrpOpen ? 'true' : 'false');
  st.dom.colTrigger?.setAttribute('aria-expanded', isColOpen ? 'true' : 'false');

  if (st.dom.grpPins) {
    const pinnedRest = st.groupOptions.filter((g) => g.pinned && g.id !== st.groupId);
    const pinHtml = pinnedRest.map((g) => `<button type="button" class="itw-pin-pill${g.dynamic ? ' is-dyn' : ''}" data-watch-grp="${esc(g.id)}" aria-pressed="false" title="切换至 ${esc(g.name)}">${esc(g.rawName)}</button>`).join('');
    if (st.pinsSig !== pinHtml) { st.pinsSig = pinHtml; st.dom.grpPins.innerHTML = pinHtml; }
    fitPinnedGroupsDom(st);
  }

  if (!st.dom.drawer) return;
  const open = isGrpOpen || isColOpen;
  st.dom.drawer.hidden = !open;
  if (!open) return;

  st.dom.drwTabGrp?.setAttribute('aria-selected', isGrpOpen ? 'true' : 'false');
  st.dom.drwTabCol?.setAttribute('aria-selected', isColOpen ? 'true' : 'false');
  if (st.dom.drwSearch && st.dom.drwSearch.value !== st.query) st.dom.drwSearch.value = st.query;

  if (isGrpOpen) {
    const n = st.groupOptions.length;
    st.dom.drwList.innerHTML = st.groupOptions.map((g, idx) => `<div class="itw-drw-row${g.id === st.groupId ? ' is-active' : ''}" draggable="true" data-drw-kind="grp" data-drw-id="${esc(g.id)}">`
      + `<span class="itw-drw-grip" title="拖拽调整分组顺序">⋮⋮</span>`
      + `<button type="button" class="itw-drw-main" data-watch-grp="${esc(g.id)}"><span class="itw-drw-nm">${esc(g.rawName)}</span><span class="itw-drw-cnt">${g.id === st.groupId ? '✓ ' : ''}${esc(g.count)}</span></button>`
      + `<button type="button" class="itw-drw-pin${g.pinned ? ' is-on' : ''}" data-watch-gpin="${esc(g.id)}" title="是否在顶栏显示快捷胶囊">${g.pinned ? '顶栏✓' : '置顶'}</button>`
      + `<button type="button" class="itw-drw-mv" data-watch-gmv="${esc(g.id)}" data-dir="-1"${idx === 0 ? ' disabled' : ''} title="上移">↑</button>`
      + `<button type="button" class="itw-drw-mv" data-watch-gmv="${esc(g.id)}" data-dir="1"${idx === n - 1 ? ' disabled' : ''} title="下移">↓</button>`
      + `</div>`).join('');
  } else {
    const hiddenSet = new Set(st.colHidden);
    const n = st.colOrder.length;
    st.dom.drwList.innerHTML = st.colOrder.map((cid, idx) => {
      const col = COL_META.get(cid);
      const on = !hiddenSet.has(cid);
      return `<div class="itw-drw-row${on ? ' is-active' : ''}" draggable="true" data-drw-kind="col" data-drw-id="${esc(cid)}">`
        + `<span class="itw-drw-grip" title="拖拽调整指标列顺序">⋮⋮</span>`
        + `<button type="button" class="itw-drw-main" data-watch-ctog="${esc(cid)}"><span class="itw-drw-nm">${esc(col.label)}</span><span class="itw-drw-cnt">${on ? '显示 ✓' : '隐藏'}</span></button>`
        + `<button type="button" class="itw-drw-mv" data-watch-cmv="${esc(cid)}" data-dir="-1"${idx === 0 ? ' disabled' : ''} title="前移">↑</button>`
        + `<button type="button" class="itw-drw-mv" data-watch-cmv="${esc(cid)}" data-dir="1"${idx === n - 1 ? ' disabled' : ''} title="后移">↓</button>`
        + `</div>`;
    }).join('');
  }
}

function sortRowsOnce(rows, sort) {
  if (!sort?.key) return rows.slice();
  const k = sort.key, mul = sort.dir === 'asc' ? 1 : -1;
  const valOf = (r) => {
    if (k === 'chg') return r.chgPct;
    if (k === 'p5') return r.p5Pct;
    if (k === 'vr') return r.vrVal;
    if (k === 'rs') return r.rsPct;
    if (k === 'amt') return r.amount;
    if (k === 'lv') return r.lv?.dist != null ? Math.abs(r.lv.dist) : null;
    return null;
  };
  return rows.slice().sort((a, b) => {
    const va = valOf(a), vb = valOf(b), na = va == null || !Number.isFinite(va), nb = vb == null || !Number.isFinite(vb);
    if (na && nb) return 0;
    return na ? 1 : (nb ? -1 : (va - vb) * mul);
  });
}

export function visibleRowsOf(st, keepOrder) {
  const kw = String(st.query || '').trim().toLowerCase();
  const filtered = kw ? st.rows.filter((r) => r.code.toLowerCase().includes(kw) || r.name.toLowerCase().includes(kw) || (r.note && r.note.toLowerCase().includes(kw))) : st.rows;
  if (keepOrder && st.orderedCodes.length) {
    const rank = new Map(st.orderedCodes.map((c, i) => [c, i]));
    return filtered.slice().sort((a, b) => (rank.get(a.code) ?? 1e6) - (rank.get(b.code) ?? 1e6));
  }
  const ordered = st.sort?.key
    ? sortRowsOnce(filtered, st.sort)
    : applyRowOrder(filtered, savedRowOrderFor(st, effectiveRowOrderKey(st)));
  st.orderedCodes = ordered.map((r) => r.code);
  return ordered;
}

function renderTableHeadDom(st) {
  if (!st.dom.colgroup || !st.dom.theadTr) return;
  const cols = st.activeCols || WATCH_COLUMNS;
  const sig = cols.map((c) => c.id).join(',') + '|' + (st.sort?.key || '') + ':' + (st.sort?.dir || '');
  if (st.headSig === sig) return;
  st.headSig = sig;
  st.dom.colgroup.innerHTML = `<col style="min-width:82px"/>` + cols.map((c) => `<col style="min-width:${c.minW}px"/>`).join('');
  st.dom.theadTr.innerHTML = `<th class="l is-sticky">标的</th>` + cols.map((c) => {
    const isSort = st.sort?.key === c.id;
    const ind = isSort ? `<i class="itw-sort-ind">${st.sort.dir === 'asc' ? '↑' : '↓'}</i>` : '';
    const cls = c.align === 'l' ? ' class="l"' : '';
    const sAttr = c.sortable ? ` data-watch-sort="${esc(c.id)}"` : '';
    return `<th${cls} draggable="true" data-watch-col="${esc(c.id)}"${sAttr} title="点击排序 · 拖拽表头可调整列顺序">${esc(c.label)}${ind}</th>`;
  }).join('');
}

function colCellHtml(r, colId) {
  if (colId === 'chg') {
    return `<td><div class="itw-px-wrap"><span class="itw-px">${esc(r.priceText)}</span><span class="itw-chg ${esc(r.chgCls)}">${esc(r.chgText)}</span></div></td>`;
  }
  if (colId === 'p5') return `<td><span class="itw-num ${esc(r.p5Cls)}">${esc(r.p5Text)}</span></td>`;
  if (colId === 'vr') return `<td><span class="itw-num ${esc(r.vrCls)}">${esc(r.vrText)}</span></td>`;
  if (colId === 'rs') return `<td><span class="itw-num ${esc(r.rsCls)}">${esc(r.rsText)}</span></td>`;
  if (colId === 'amt') return `<td><span class="itw-num${r.amount == null ? ' is-mut' : ''}">${esc(r.amountText)}</span></td>`;
  if (colId === 'st') {
    const badges = (r.pills || []).length
      ? r.pills.map((p) => `<span class="itw-bd ${esc(p.cls)}" title="${esc(p.tip || p.label)}">${esc(p.label)}</span>`).join('')
      : '<span class="itw-num is-mut">—</span>';
    return `<td class="l"><div class="itw-badges">${badges}</div></td>`;
  }
  return `<td><span class="itw-lv ${esc(r.lv?.cls || '')}" title="${esc(r.lv?.tip || '')}">${esc(r.lv?.text || '—')}</span></td>`;
}

function rowCellsHtml(r, cols) {
  const tip = `${r.name} (${r.code})${r.note ? ` · 备注：${r.note}` : ''} · 拖拽名称投喂桌宠 · 右键或双击打开 K 线`;
  const head = `<td class="l is-sticky"><div class="itw-stk-cell"><span class="itw-row-grip" title="拖拽调整顺序" aria-hidden="true">⋮⋮</span><i class="itw-gdot ${esc(r.dotCls)}" aria-hidden="true"></i>`
    + `<span class="itw-nm" title="${esc(tip)}">${esc(r.name)}</span>${renderRowNoteHtml(r)}</div></td>`;
  return head + cols.map((c) => colCellHtml(r, c.id)).join('');
}

function syncKlineListsOnDom(st, vis) {
  const pass = vis.map((r) => ({ code: r.code, name: r.name }));
  st.dom.tbody?.querySelectorAll('tr.itw-tr').forEach((n) => { n._klineList = pass; });
  if (st.pv?.kbtn) st.pv.kbtn._klineList = pass;
  return pass;
}

function patchRowsInPlace(st, vis, cols, colsSig) {
  if (st.bodyColsSig !== colsSig) return false;
  const trs = st.dom.tbody?.querySelectorAll('tr.itw-tr');
  if (!trs?.length || trs.length !== vis.length) return false;
  for (let i = 0; i < vis.length; i += 1) {
    if (trs[i].getAttribute('data-code') !== vis[i].code) return false;
  }
  for (let i = 0; i < vis.length; i += 1) {
    const r = vis[i], tr = trs[i], prevPx = st.prevPrices.get(r.code);
    tr.classList.toggle('is-sel', r.code === st.selected);
    tr.innerHTML = rowCellsHtml(r, cols);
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
  syncToolbarAndDrawerDom(st);
  renderTableHeadDom(st);
  const cols = st.activeCols || WATCH_COLUMNS;
  const colsSig = cols.map((c) => c.id).join(',');
  const vis = visibleRowsOf(st, !!opts.livePatch);

  st.dom.root?.classList.toggle('is-compact', !!st.compact);
  st.dom.compactBtn?.setAttribute('aria-pressed', st.compact ? 'true' : 'false');

  if (!vis.length) {
    st.dom.tbody.innerHTML = '';
    st.bodyColsSig = colsSig;
    st.dom.empty.hidden = false;
    st.dom.empty.textContent = st.listLoading
      ? '正在同步盯盘行情快照…'
      : (st.query ? '当前筛选无匹配标的' : (st.groupId === RECENT_SEL_GROUP_ID ? '暂无最近选股数据，选股入池后自动同步最新日期' : '当前自选分组暂无股票标的'));
    if (!st.listLoading) {
      st.selected = '';
      paintPreviewHeader(st, null, []);
      paintPreviewIntraday(st, null, null, '当前分组暂无可预览标的');
      paintPreviewKline(st, null, '当前分组暂无可预览标的');
    }
    return;
  }
  st.dom.empty.hidden = true;
  const prevSel = st.selected;
  if (!prevSel || !vis.some((r) => r.code === prevSel)) st.selected = vis[0].code;
  const selChanged = st.selected !== prevSel;

  if (!opts.livePatch || !patchRowsInPlace(st, vis, cols, colsSig)) {
    st.dom.tbody.innerHTML = vis.map((r) => `<tr class="itw-tr${r.code === st.selected ? ' is-sel' : ''}" draggable="true" data-ctx="stock" data-code="${esc(r.code)}" data-name="${esc(r.name)}" tabindex="-1">${rowCellsHtml(r, cols)}</tr>`).join('');
    st.bodyColsSig = colsSig;
    vis.forEach((r) => { if (r.price != null) st.prevPrices.set(r.code, r.price); });
    syncKlineListsOnDom(st, vis);
  }

  paintPreviewHeader(st, st.rowMap.get(st.selected) || vis[0], vis.map((r) => ({ code: r.code, name: r.name })));
  if ((selChanged || opts.forcePreview) && typeof onNeedPreview === 'function') onNeedPreview(st.selected);
}

export function buildWatchShellHtml(st) {
  const splitStyle = st.splitPct != null ? ` style="--itw-left-w:${Number(st.splitPct).toFixed(2)}%"` : '';
  return `<div class="itw-root${st.compact ? ' is-compact' : ''}" tabindex="-1">`
    + `<div class="itw-top-strip"><div class="itw-anchors"></div><div class="itw-mkt-cluster"><div class="itw-mkt-box" style="display:flex;gap:6px"></div>`
    + `<div class="itw-clock-pill" data-phase="post_close"><i class="itw-clock-dot"></i><span class="itw-clock-st">待同步</span><span class="itw-clock-ts"></span></div></div></div>`
    + `<div class="itw-stage"${splitStyle}>`
    + `<div class="itw-left"><div class="itw-toolbar">`
    + `<div class="itw-grp-bar">`
    + `<button type="button" class="itw-drop-pill itw-grp-trigger" data-watch-drawer="groups" aria-expanded="false" title="点击展开自选分组抽屉 · 右键快捷轮换分组"><span class="itw-drop-lbl">全部分组</span><i class="itw-drop-caret">▾</i></button>`
    + `<div class="itw-grp-pins"></div>`
    + `</div>`
    + `<div class="itw-tb-r">`
    + `<button type="button" class="itw-drop-pill itw-col-trigger" data-watch-drawer="cols" aria-expanded="false" title="调整指标列顺序与显隐"><span class="itw-col-lbl">指标</span><i class="itw-drop-caret">▾</i></button>`
    + `<input type="search" class="itw-search itw-tb-search" placeholder="筛简称…" autocomplete="off" spellcheck="false" aria-label="筛选自选标的"/>`
    + `<button type="button" class="itw-pill-btn itw-compact-btn" aria-pressed="${st.compact ? 'true' : 'false'}" title="切换标准/紧致行高">紧致</button>`
    + `</div></div>`
    + `<div class="itw-drawer" hidden>`
    + `<div class="itw-drw-hd"><div class="itw-drw-tabs" role="tablist">`
    + `<button type="button" class="itw-drw-tab" role="tab" data-watch-dtab="groups" aria-selected="true">分组选择与排序</button>`
    + `<button type="button" class="itw-drw-tab" role="tab" data-watch-dtab="cols" aria-selected="false">指标顺序与显隐</button>`
    + `</div><div class="itw-drw-acts">`
    + `<button type="button" class="itw-drw-act" data-watch-dreset="1">恢复默认</button>`
    + `<button type="button" class="itw-drw-act" data-watch-dclose="1">收起</button>`
    + `</div></div>`
    + `<div class="itw-drw-filter"><input type="search" class="itw-search itw-drw-search" placeholder="筛简称 / 代码…" autocomplete="off" spellcheck="false" aria-label="抽屉内筛选标的"/></div>`
    + `<div class="itw-drw-list"></div>`
    + `</div>`
    + `<div class="itw-tbl-wrap"><table class="itw-tbl"><colgroup></colgroup><thead><tr></tr></thead><tbody></tbody></table>`
    + `<div class="itw-empty">切换至个股盯盘后自动同步自选快照</div></div></div>`
    + `<div class="itw-splitter" role="separator" aria-orientation="vertical" aria-label="拖动调整左右面板比例" title="拖动调整左右宽度（双击恢复默认比例）"><i class="itw-splitter-grip" aria-hidden="true"></i></div>`
    + `<div class="itw-right">${buildPreviewHtml()}</div></div>${buildNoteOverlaysHtml()}</div>`;
}

export function queryWatchDom(host) {
  const q = (s) => host.querySelector(s);
  return {
    root: q('.itw-root'), stage: q('.itw-stage'), left: q('.itw-left'), right: q('.itw-right'), splitter: q('.itw-splitter'),
    anchors: q('.itw-anchors'), mkt: q('.itw-mkt-box'),
    clock: q('.itw-clock-pill'), clockSt: q('.itw-clock-st'), clockTs: q('.itw-clock-ts'),
    grpBar: q('.itw-grp-bar'), grpTrigger: q('.itw-grp-trigger'), grpLbl: q('.itw-grp-trigger .itw-drop-lbl'), grpPins: q('.itw-grp-pins'),
    colTrigger: q('.itw-col-trigger'), search: q('.itw-tb-search'), compactBtn: q('.itw-compact-btn'),
    drawer: q('.itw-drawer'), drwTabGrp: q('[data-watch-dtab="groups"]'), drwTabCol: q('[data-watch-dtab="cols"]'),
    drwSearch: q('.itw-drw-search'), drwList: q('.itw-drw-list'),
    colgroup: q('.itw-tbl colgroup'), theadTr: q('.itw-tbl thead tr'), tbody: q('.itw-tbl tbody'), tblWrap: q('.itw-tbl-wrap'), empty: q('.itw-empty'),
  };
}
