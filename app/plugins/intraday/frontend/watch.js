// 盘中第 4 Tab「个股盯盘」(watch) 主控制器：自选池懒激活、左右拖拽分隔条、分组/指标抽屉排序、AbortController 单票右预览与时钟轮询
import { prepareKlineBars } from './indexgrid_kline.js';
import { injectWatchCss } from './watch.css.js';
import {
  DEFAULT_COL_ORDER, RECENT_SEL_GROUP_ID, SPLIT_MAX_PCT, SPLIT_MIN_PCT,
  finite, normDate8, prevTradingDayOf, reorderIds, stepIdOrder,
} from './watch_calc.js';
import { resolveSelFallback } from './watch_recent.js';
import { bindNoteEvents, closeNoteEditor, handleNoteClick, normalizeNotesMap, queryNoteDom } from './watch_notes.js';
import {
  LS_ROW_ORDER, buildLevelsLookup, buildWatchShellHtml, calendarDatesOf, clearRowDragMarks, commitRowReorder,
  fitPinnedGroupsDom, getClockState, paintTopStrip, queryWatchDom, rebuildRowsFromRaw,
  renderList as renderListDom, syncToolbarAndDrawerDom, visibleRowsOf,
} from './watch_list.js';
import {
  KLINE_FETCH_LIMIT, KLINE_SHOW_N, bindPreviewDom, bindPreviewHover,
  effectiveChartMode, paintPreviewHeader, paintPreviewIntraday, paintPreviewKline, syncPreviewVisibility,
} from './watch_preview.js';

export { getClockState, paintTopStrip };

const POLL_MS = 10000, LEVELS_TTL_MS = 60000, PREVIEW_DEBOUNCE_MS = 80;
const LS_COMPACT = 'it_watch_compact', LS_CMODE = 'it_watch_cmode', LS_SPLIT = 'it_watch_split_pct';
const LS_COL_ORDER = 'it_watch_col_order', LS_COL_HIDE = 'it_watch_col_hidden';
const LS_GRP_ORDER = 'it_watch_grp_order', LS_GRP_PINS = 'it_watch_grp_pins', LS_GRP_CUR = 'it_watch_grp_cur';

const readLs = (k, fb) => { try { const v = localStorage.getItem(k); return v == null ? fb : v; } catch (e) { return fb; } };
const writeLs = (k, v) => { try { if (v == null) localStorage.removeItem(k); else localStorage.setItem(k, String(v)); } catch (e) {} };
const readJsonLs = (k, fb) => { try { const v = localStorage.getItem(k); return v == null ? fb : JSON.parse(v); } catch (e) { return fb; } };
const writeJsonLs = (k, v) => writeLs(k, v == null ? null : JSON.stringify(v));

const isWideNow = (host) => {
  const w = host?.getBoundingClientRect?.().width || 0;
  return w > 0 ? w >= 1640 : (typeof window !== 'undefined' && Number(window.innerWidth) >= 1760);
};
const clampSplit = (v) => {
  const n = finite(v);
  return n == null ? null : Math.max(SPLIT_MIN_PCT, Math.min(SPLIT_MAX_PCT, n));
};
const abortCtrl = (st, key) => { if (st[key]) { try { st[key].abort(); } catch (e) {} st[key] = null; } };
const clearPreviewPending = (st) => {
  if (st.previewTimer) { clearTimeout(st.previewTimer); st.previewTimer = 0; }
  abortCtrl(st, 'previewAc');
};

export function createState(host, opts = {}) {
  const rawCmode = readLs(LS_CMODE, 'intraday');
  const savedSplit = clampSplit(readLs(LS_SPLIT, null));
  return {
    host: host || null, api: opts.api || null,
    getShared: typeof opts.getShared === 'function' ? opts.getShared : () => ({}),
    isReplay: typeof opts.isReplay === 'function' ? opts.isReplay : () => false,
    nowFn: typeof opts.now === 'function' ? opts.now : () => new Date(),
    debounceMs: opts.debounceMs != null ? Number(opts.debounceMs) : PREVIEW_DEBOUNCE_MS,
    pollMs: opts.pollMs != null ? Number(opts.pollMs) : POLL_MS,
    alive: true, active: false, mountedOnce: false, dirtyWl: false, simDirty: false,
    groupId: String(readLs(LS_GRP_CUR, '') || ''),
    groupOptions: [], grpOrder: readJsonLs(LS_GRP_ORDER, []), grpPins: readJsonLs(LS_GRP_PINS, null),
    rowOrderByGrp: readJsonLs(LS_ROW_ORDER, {}) || {},
    colOrder: readJsonLs(LS_COL_ORDER, DEFAULT_COL_ORDER), colHidden: readJsonLs(LS_COL_HIDE, []), activeCols: null,
    drawerMode: '', dragCtx: null, splitPct: savedSplit, query: '',
    compact: readLs(LS_COMPACT, '0') === '1',
    chartMode: (rawCmode === 'kline' || rawCmode === 'dual') ? rawCmode : 'intraday', userChartMode: '',
    wideLayout: false, sort: { key: '', dir: 'desc' },
    rawPoolDoc: null, rawSelDoc: null, rawSelQuotesDoc: null, rawMetricsDoc: null, recentMeta: null, poolAt: 0,
    levelsMap: Object.create(null), levelsAt: 0, notesMap: Object.create(null), notesAt: 0, notesVer: 0, noteDom: null, noteEdit: null, noteSaving: false, noteTipAnchor: null, onNoteApplied: null,
    rows: [], rowMap: new Map(), orderedCodes: [], prevPrices: new Map(),
    selected: '', listLoading: false, listSeq: 0, listAc: null,
    previewAc: null, previewTimer: 0, previewSeq: 0,
    intraCache: Object.create(null), kCache: Object.create(null), kCacheDay: '',
    intraModel: null, kPrep: null, intraHoverIdx: null, kHoverIdx: null,
    pollTimer: 0, ac: null, ro: null, dom: {}, pv: null, topSig: '', headSig: '', bodyColsSig: '', pinsSig: '',
  };
}

export const renderList = (st, opts = {}) => renderListDom(st, opts, (code) => schedulePreviewLoad(st, code, { immediate: true }));

function extractWatchStockCodes(doc) {
  const out = [], seen = new Set();
  for (const it of (Array.isArray(doc?.items) ? doc.items : [])) {
    if (it && it.kind === 'stock' && it.code) {
      const c = String(it.code).trim().toUpperCase();
      if (c && !seen.has(c)) { seen.add(c); out.push(c); }
    }
  }
  return out;
}

export async function loadPool(st, opts = {}) {
  if (!st?.alive || !st.api) return;
  const livePatch = !!opts.livePatch;
  abortCtrl(st, 'listAc');
  const ac = typeof AbortController === 'function' ? new AbortController() : null;
  st.listAc = ac;
  const sig = ac ? { signal: ac.signal } : undefined;
  const mySeq = ++st.listSeq;
  st.listLoading = true;
  if (!livePatch && !st.rows.length) renderList(st);

  try {
    const needLevels = !st.levelsAt || (Date.now() - st.levelsAt > LEVELS_TTL_MS), needNotes = !livePatch || !st.notesAt || (Date.now() - st.notesAt > LEVELS_TTL_MS), noteVerAtStart = st.notesVer || 0;
    const pLevels = needLevels ? st.api.get('/api/p/watchlist/levels', sig).catch(() => null) : Promise.resolve(null);
    const pNotes = needNotes ? st.api.get('/api/p/intraday/watch-notes', sig).catch(() => null) : Promise.resolve(null);
    const [wlDoc, lvDoc, notesDoc] = await Promise.all([st.api.get('/api/p/watchlist/enriched?mode=live', sig), pLevels, pNotes]);
    if (!st.alive || ac?.signal.aborted || mySeq !== st.listSeq) return;
    if (lvDoc?.items) { st.levelsMap = buildLevelsLookup(lvDoc); st.levelsAt = Date.now(); }
    if (notesDoc && typeof notesDoc === 'object' && (notesDoc.notes || notesDoc.ok) && noteVerAtStart === (st.notesVer || 0)) { st.notesMap = normalizeNotesMap(notesDoc); st.notesAt = Date.now(); }

    const { selDoc, selQDoc, selCodes } = await resolveSelFallback(st, wlDoc, livePatch, sig, ac);
    if (!st.alive || ac?.signal.aborted || mySeq !== st.listSeq) return;

    const wlCodes = extractWatchStockCodes(wlDoc);
    const mxCodes = (st.groupId === RECENT_SEL_GROUP_ID && selCodes.length)
      ? Array.from(new Set([...wlCodes, ...selCodes])).slice(0, 300)
      : wlCodes;
    const mxDoc = mxCodes.length
      ? await st.api.get('/api/p/intraday/watch-metrics?codes=' + encodeURIComponent(mxCodes.join(',')), sig).catch(() => null)
      : null;
    if (!st.alive || ac?.signal.aborted || mySeq !== st.listSeq) return;

    st.rawPoolDoc = wlDoc; st.rawSelDoc = selDoc; st.rawSelQuotesDoc = selQDoc || (selDoc ? st.rawSelQuotesDoc : null);
    st.poolAt = Date.now();
    if (mxDoc && typeof mxDoc === 'object') st.rawMetricsDoc = mxDoc;
    rebuildRowsFromRaw(st);
    st.listLoading = false;
    paintTopStrip(st);
    renderList(st, { livePatch, forcePreview: !livePatch });
  } catch (e) {
    if (!st.alive || ac?.signal.aborted || mySeq !== st.listSeq) return;
    st.listLoading = false;
    if (!st.rows.length && st.dom.empty) { st.dom.empty.hidden = false; st.dom.empty.textContent = '自选池快照暂不可用，请稍后重试'; }
  }
}

export function schedulePreviewLoad(st, code, opts = {}) {
  if (!st?.alive || !st.api || !code) return;
  clearPreviewPending(st);
  const run = () => loadSelectedPreview(st, code, opts);
  if (opts.immediate || !(st.debounceMs > 0)) run();
  else st.previewTimer = setTimeout(run, st.debounceMs);
}

async function fetchSingleIntraday(st, code, row, sig, ac) {
  let res = await st.api.get('/api/p/kline/intraday/' + encodeURIComponent(code), sig)
    .catch((err) => ({ __aborted: !!ac?.signal.aborted, __err: err }));
  if (ac?.signal.aborted || res?.__aborted) return { __aborted: true };
  if ((!res || res.__err || !Array.isArray(res.points) || !res.points.length) && getClockState(st).frozen) {
    const shared = st.getShared() || {};
    const fbD8 = normDate8(row?.quoteAsof) || prevTradingDayOf(normDate8(shared.intraday?.session?.date || st.nowFn().toISOString().slice(0, 10)), calendarDatesOf(shared));
    const fb = await st.api.get('/api/intraday/' + encodeURIComponent(code) + (fbD8 ? `?date=${encodeURIComponent(fbD8)}` : ''), sig)
      .catch((err) => ({ __aborted: !!ac?.signal.aborted, __err: err }));
    if (ac?.signal.aborted || fb?.__aborted) return { __aborted: true };
    if (fb && !fb.__err && Array.isArray(fb.points) && fb.points.length) res = fb;
  }
  return res;
}

export async function loadSelectedPreview(st, code, opts = {}) {
  if (!st?.alive || !st.api || !code || st.selected !== code) return;
  clearPreviewPending(st);
  const ac = typeof AbortController === 'function' ? new AbortController() : null;
  st.previewAc = ac;
  const sig = ac ? { signal: ac.signal } : undefined;
  const mySeq = ++st.previewSeq;
  const row = st.rowMap.get(code) || null;
  const eff = effectiveChartMode(st), needIntra = eff !== 'kline', needKline = eff !== 'intraday';

  const curDay = normDate8(st.getShared()?.intraday?.session?.date || st.nowFn().toISOString().slice(0, 10));
  if (curDay && st.kCacheDay && curDay !== st.kCacheDay) st.kCache = Object.create(null);
  if (curDay) st.kCacheDay = curDay;

  if (needIntra && !opts.silent) {
    const cachedI = st.intraCache[code];
    if (cachedI) paintPreviewIntraday(st, cachedI, row);
    else paintPreviewIntraday(st, null, row, `加载 ${row?.name || code} 分时…`);
  }
  if (needKline) {
    const cachedK = st.kCache[code];
    if (cachedK && !opts.forceKline) paintPreviewKline(st, cachedK);
    else if (!cachedK) paintPreviewKline(st, null, `加载 ${row?.name || code} 日K…`);
  }

  const pIntra = needIntra ? fetchSingleIntraday(st, code, row, sig, ac) : Promise.resolve(null);
  const pKline = (needKline && (!st.kCache[code] || opts.forceKline))
    ? st.api.get('/api/p/kline/bars/' + encodeURIComponent(code) + '?limit=' + KLINE_FETCH_LIMIT + '&adjust=qfq', sig)
      .catch((err) => ({ __aborted: !!ac?.signal.aborted, __err: err }))
    : Promise.resolve(undefined);

  const [intraRes, klineRes] = await Promise.all([pIntra, pKline]);
  if (!st.alive || ac?.signal.aborted || mySeq !== st.previewSeq || st.selected !== code) return;
  if (st.previewAc === ac) st.previewAc = null;

  const latestRow = st.rowMap.get(code) || row;
  if (needIntra && intraRes && !intraRes.__aborted) {
    if (!intraRes.__err) st.intraCache[code] = intraRes;
    paintPreviewIntraday(st, intraRes.__err ? { ok: false, reason: '分时行情暂不可用' } : intraRes, latestRow);
  }
  if (needKline && klineRes !== undefined && !klineRes?.__aborted) {
    const prep = klineRes?.__err ? { ok: false, bars: [] } : prepareKlineBars(klineRes, KLINE_SHOW_N);
    if (prep.ok) st.kCache[code] = prep;
    paintPreviewKline(st, prep);
  }
}

export function selectStock(st, code, opts = {}) {
  if (!st?.alive || !code || !st.rowMap.has(code)) return false;
  const changed = st.selected !== code;
  st.selected = code;
  st.intraHoverIdx = st.kHoverIdx = null;
  st.dom.tbody?.querySelectorAll('tr.itw-tr').forEach((tr) => {
    const on = tr.getAttribute('data-code') === code;
    tr.classList.toggle('is-sel', on);
    if (on && opts.scroll && typeof tr.scrollIntoView === 'function') tr.scrollIntoView({ block: 'nearest' });
  });
  const vis = visibleRowsOf(st, true);
  paintPreviewHeader(st, st.rowMap.get(code), vis.map((r) => ({ code: r.code, name: r.name })));
  if (changed || opts.force) schedulePreviewLoad(st, code, { immediate: !!opts.immediate });
  return true;
}

export function moveSelection(st, delta) {
  const vis = visibleRowsOf(st, true);
  if (!vis.length) return false;
  const curIdx = Math.max(0, vis.findIndex((r) => r.code === st.selected));
  const nextIdx = Math.max(0, Math.min(vis.length - 1, curIdx + delta));
  return selectStock(st, vis[nextIdx].code, { scroll: true, immediate: false });
}

export function applySplitPct(st, pct) {
  const next = clampSplit(pct);
  st.splitPct = next;
  if (st.dom.stage) {
    if (next == null) st.dom.stage.style.removeProperty('--itw-left-w');
    else st.dom.stage.style.setProperty('--itw-left-w', `${next.toFixed(2)}%`);
  }
  writeLs(LS_SPLIT, next == null ? null : next.toFixed(2));
  fitPinnedGroupsDom(st);
}

function saveGroupPrefsAndPaint(st, rebuild = false) {
  writeJsonLs(LS_GRP_ORDER, st.grpOrder);
  writeJsonLs(LS_GRP_PINS, st.grpPins);
  writeLs(LS_GRP_CUR, st.groupId);
  if (rebuild) {
    st.orderedCodes = []; rebuildRowsFromRaw(st); renderList(st, { forcePreview: true });
    if (st.active && st.groupId === RECENT_SEL_GROUP_ID && st.recentMeta?.source?.startsWith('selection') && !st.rawSelQuotesDoc) {
      loadPool(st, { livePatch: false });
    }
  } else syncToolbarAndDrawerDom(st);
}

function saveColPrefsAndPaint(st) {
  writeJsonLs(LS_COL_ORDER, st.colOrder);
  writeJsonLs(LS_COL_HIDE, st.colHidden);
  rebuildRowsFromRaw(st);
  renderList(st);
}

function dispatchOpenKline(targetEl, row, visList) {
  if (!row?.code || typeof CustomEvent !== 'function') return;
  (targetEl || document).dispatchEvent(new CustomEvent('panel:open-kline', {
    bubbles: true, cancelable: true, detail: { code: row.code, name: row.name || '', list: visList },
  }));
}

export async function pollTick(st) {
  const clk = getClockState(st);
  paintTopStrip(st);
  if (!clk.allowPoll || st.listLoading) return { polled: false, reason: clk.reason, phase: clk.phase };
  await loadPool(st, { livePatch: true });
  if (st.alive && getClockState(st).allowPoll && st.selected) await loadSelectedPreview(st, st.selected, { silent: true });
  return { polled: true, reason: clk.reason, phase: clk.phase };
}

function syncPollTimer(st) {
  if (st.pollTimer) { clearInterval(st.pollTimer); st.pollTimer = 0; }
  if (!st.alive || !st.active || !(st.pollMs > 0)) return;
  st.pollTimer = setInterval(() => { pollTick(st); }, st.pollMs);
  st.pollTimer?.unref?.();
}

export function activate(st, opts = {}) {
  if (!st?.alive) return;
  st.active = true;
  st.wideLayout = isWideNow(st.host);
  syncPreviewVisibility(st);
  paintTopStrip(st);
  fitPinnedGroupsDom(st);
  syncPollTimer(st);
  const stale = Boolean(st.poolAt && (Date.now() - st.poolAt > 8000));
  if (!st.mountedOnce || st.dirtyWl || st.simDirty || stale || opts.force) {
    st.mountedOnce = true; st.dirtyWl = false; st.simDirty = false;
    loadPool(st, { livePatch: false });
  } else if (getClockState(st).allowPoll) {
    pollTick(st);
  }
}

export function deactivate(st) {
  if (!st) return;
  st.active = false;
  st.drawerMode = ''; closeNoteEditor(st);
  syncToolbarAndDrawerDom(st);
  if (st.pollTimer) { clearInterval(st.pollTimer); st.pollTimer = 0; }
  clearPreviewPending(st);
  abortCtrl(st, 'listAc');
}

export function syncSimClock(st, ev = {}) {
  if (!st?.alive) return Promise.resolve();
  clearPreviewPending(st);
  abortCtrl(st, 'listAc');
  st.intraCache = Object.create(null); st.rawSelDoc = null; st.rawSelQuotesDoc = null;
  if (ev.dateChanged || ev.revealChanged) st.kCache = Object.create(null);
  if (!st.active) {
    if (st.mountedOnce) st.simDirty = true;
    return Promise.resolve();
  }
  return loadPool(st, { livePatch: false });
}

function bindSplitterDrag(st, sig) {
  const sp = st.dom.splitter, stage = st.dom.stage;
  if (!sp || !stage) return;
  let dragging = false;
  sp.addEventListener('pointerdown', (ev) => {
    if (ev.button !== 0) return;
    ev.preventDefault();
    dragging = true;
    stage.classList.add('is-resizing');
    try { sp.setPointerCapture?.(ev.pointerId); } catch (e) {}
  }, sig);
  sp.addEventListener('pointermove', (ev) => {
    if (!dragging) return;
    const rect = stage.getBoundingClientRect();
    if (rect.width > 200) applySplitPct(st, ((ev.clientX - rect.left) / rect.width) * 100);
  }, sig);
  const stop = (ev) => {
    if (!dragging) return;
    dragging = false;
    stage.classList.remove('is-resizing');
    try { sp.releasePointerCapture?.(ev.pointerId); } catch (e) {}
  };
  sp.addEventListener('pointerup', stop, sig);
  sp.addEventListener('pointercancel', stop, sig);
  sp.addEventListener('dblclick', () => applySplitPct(st, null), sig);
}

function bindDragReorder(st, sig) {
  const clearOver = () => clearRowDragMarks(st.host);
  let lastDownNode = null;
  st.host.addEventListener('pointerdown', (ev) => { lastDownNode = ev.target || null; }, { ...sig, capture: true });
  st.host.addEventListener('pointerup', () => { lastDownNode = null; }, sig);
  st.host.addEventListener('dragstart', (ev) => {
    const th = ev.target?.closest?.('th[data-watch-col]');
    if (th) { st.dragCtx = { kind: 'col', id: th.getAttribute('data-watch-col') }; try { ev.dataTransfer?.setData('text/plain', st.dragCtx.id); } catch (e) {} return; }
    const drw = ev.target?.closest?.('.itw-drw-row[data-drw-kind]');
    if (drw) { st.dragCtx = { kind: drw.getAttribute('data-drw-kind'), id: drw.getAttribute('data-drw-id') }; try { ev.dataTransfer?.setData('text/plain', st.dragCtx.id); } catch (e) {} return; }
    const tr = ev.target?.closest?.('tr.itw-tr[data-code]');
    const blockedByTarget = ev.target?.closest?.('.itw-nm,.itw-cd,[data-watch-note]');
    const blockedByDown = lastDownNode?.closest?.('.itw-nm,.itw-cd,[data-watch-note]');
    lastDownNode = null;
    if (tr && !blockedByTarget && !blockedByDown) {
      st.dragCtx = { kind: 'row', id: tr.getAttribute('data-code') || '', after: false };
      tr.classList.add('is-row-dragging');
      try { ev.dataTransfer?.setData('text/plain', st.dragCtx.id); if (ev.dataTransfer) ev.dataTransfer.effectAllowed = 'move'; } catch (e) {}
    }
  }, sig);
  st.host.addEventListener('dragover', (ev) => {
    if (!st.dragCtx) return;
    if (st.dragCtx.kind === 'row') {
      const tr = ev.target?.closest?.('tr.itw-tr[data-code]');
      if (!tr) return;
      ev.preventDefault();
      const rc = tr.getBoundingClientRect?.() || { top: 0, height: 0 };
      const after = rc.height > 0 ? ((Number(ev.clientY) - rc.top) > rc.height / 2) : false;
      st.dragCtx.after = after;
      st.host.querySelectorAll('.is-row-drop-before,.is-row-drop-after').forEach((n) => n.classList.remove('is-row-drop-before', 'is-row-drop-after'));
      if (tr.getAttribute('data-code') !== st.dragCtx.id) tr.classList.add(after ? 'is-row-drop-after' : 'is-row-drop-before');
      return;
    }
    const th = st.dragCtx.kind === 'col' ? ev.target?.closest?.('th[data-watch-col]') : null;
    const row = ev.target?.closest?.(`.itw-drw-row[data-drw-kind="${st.dragCtx.kind}"]`);
    if (th || row) { ev.preventDefault(); clearOver(); if (th) th.classList.add('is-col-over'); if (row) row.classList.add('is-drag-over'); }
  }, sig);
  st.host.addEventListener('dragend', () => { st.dragCtx = null; clearOver(); }, sig);
  st.host.addEventListener('drop', (ev) => {
    if (!st.dragCtx) return;
    const ctx = st.dragCtx;
    st.dragCtx = null;
    clearOver();
    if (ctx.kind === 'row') {
      const tr = ev.target?.closest?.('tr.itw-tr[data-code]');
      const toId = tr?.getAttribute('data-code') || '';
      if (toId && toId !== ctx.id) { ev.preventDefault(); commitRowReorder(st, ctx.id, toId, !!ctx.after, renderList); }
    } else if (ctx.kind === 'col') {
      const toId = ev.target?.closest?.('th[data-watch-col]')?.getAttribute('data-watch-col') ?? ev.target?.closest?.('.itw-drw-row[data-drw-kind="col"]')?.getAttribute('data-drw-id') ?? null;
      if (toId != null && toId !== ctx.id) { ev.preventDefault(); st.colOrder = reorderIds(st.colOrder, ctx.id, toId); saveColPrefsAndPaint(st); }
    } else if (ctx.kind === 'grp') {
      const toId = ev.target?.closest?.('.itw-drw-row[data-drw-kind="grp"]')?.getAttribute('data-drw-id') ?? null;
      if (toId != null && toId !== ctx.id) { ev.preventDefault(); st.grpOrder = reorderIds(st.grpOrder, ctx.id, toId); saveGroupPrefsAndPaint(st, false); }
    }
  }, sig);
}

export function bind(st) {
  if (!st?.host) return;
  const doc = st.host.ownerDocument || document;
  injectWatchCss(doc);
  unbindListeners(st);
  st.ac = typeof AbortController === 'function' ? new AbortController() : null;
  const sig = st.ac ? { signal: st.ac.signal } : undefined;

  st.host.innerHTML = buildWatchShellHtml(st);
  st.dom = queryWatchDom(st.host); st.noteDom = queryNoteDom(st.host);
  st.pv = bindPreviewDom(st.dom.right);
  st.wideLayout = isWideNow(st.host);
  syncPreviewVisibility(st);
  rebuildRowsFromRaw(st);
  renderList(st);
  bindPreviewHover(st, sig);
  bindSplitterDrag(st, sig);
  bindDragReorder(st, sig);
  bindNoteEvents(st, doc, sig, () => { rebuildRowsFromRaw(st); renderList(st, { livePatch: true }); });

  st.host.addEventListener('click', (ev) => {
    const t = ev.target;
    if (!t?.closest) return;
    if (handleNoteClick(st, t, ev)) return;
    const drwBtn = t.closest('[data-watch-drawer]');
    if (drwBtn) {
      const mode = drwBtn.getAttribute('data-watch-drawer');
      st.drawerMode = st.drawerMode === mode ? '' : mode;
      syncToolbarAndDrawerDom(st); return;
    }
    const dTab = t.closest('[data-watch-dtab]');
    if (dTab) { st.drawerMode = dTab.getAttribute('data-watch-dtab') || 'groups'; syncToolbarAndDrawerDom(st); return; }
    if (t.closest('[data-watch-dclose]')) { st.drawerMode = ''; syncToolbarAndDrawerDom(st); return; }
    if (t.closest('[data-watch-dreset]')) {
      if (st.drawerMode === 'cols') {
        st.colOrder = DEFAULT_COL_ORDER.slice(); st.colHidden = []; saveColPrefsAndPaint(st);
      } else {
        st.grpOrder = []; st.grpPins = null; saveGroupPrefsAndPaint(st, false);
      }
      return;
    }
    const gPin = t.closest('[data-watch-gpin]');
    if (gPin) {
      const gid = gPin.getAttribute('data-watch-gpin') || '';
      const curPins = Array.isArray(st.grpPins) ? st.grpPins.slice() : st.groupOptions.filter((g) => g.pinned).map((g) => g.id);
      st.grpPins = curPins.includes(gid) ? curPins.filter((x) => x !== gid) : [...curPins, gid];
      saveGroupPrefsAndPaint(st, false); return;
    }
    const gMv = t.closest('[data-watch-gmv]');
    if (gMv) {
      st.grpOrder = stepIdOrder(st.grpOrder, gMv.getAttribute('data-watch-gmv') || '', Number(gMv.getAttribute('data-dir')) || 0);
      saveGroupPrefsAndPaint(st, false); return;
    }
    const cTog = t.closest('[data-watch-ctog]');
    if (cTog) {
      const cid = cTog.getAttribute('data-watch-ctog') || '';
      const set = new Set(st.colHidden);
      if (set.has(cid)) set.delete(cid);
      else if (set.size + 1 < st.colOrder.length) set.add(cid);
      st.colHidden = Array.from(set);
      saveColPrefsAndPaint(st); return;
    }
    const cMv = t.closest('[data-watch-cmv]');
    if (cMv) {
      st.colOrder = stepIdOrder(st.colOrder, cMv.getAttribute('data-watch-cmv') || '', Number(cMv.getAttribute('data-dir')) || 0);
      saveColPrefsAndPaint(st); return;
    }
    const grpOpt = t.closest('[data-watch-grp]');
    if (grpOpt) {
      st.groupId = grpOpt.getAttribute('data-watch-grp') || '';
      if (t.closest('.itw-drawer')) st.drawerMode = '';
      saveGroupPrefsAndPaint(st, true); return;
    }
    if (t.closest('.itw-compact-btn')) {
      st.compact = !st.compact; writeLs(LS_COMPACT, st.compact ? '1' : '0');
      renderList(st, { livePatch: true }); return;
    }
    const sortTh = t.closest('[data-watch-sort]');
    if (sortTh) {
      const k = sortTh.getAttribute('data-watch-sort');
      st.sort = (st.sort.key === k) ? { key: st.sort.dir === 'desc' ? k : '', dir: st.sort.dir === 'desc' ? 'asc' : 'desc' } : { key: k, dir: 'desc' };
      st.orderedCodes = []; renderList(st); return;
    }
    const cmBtn = t.closest('[data-watch-cmode]');
    if (cmBtn) {
      const m = cmBtn.getAttribute('data-watch-cmode') || 'intraday';
      if (st.wideLayout) st.userChartMode = m;
      else { st.chartMode = (m === 'kline' || m === 'dual') ? m : 'intraday'; writeLs(LS_CMODE, st.chartMode); }
      syncPreviewVisibility(st);
      if (st.selected) schedulePreviewLoad(st, st.selected, { immediate: true });
      return;
    }
    if (t.closest('[data-open-kline]')) return;
    const tr = t.closest('tr.itw-tr');
    if (tr) selectStock(st, tr.getAttribute('data-code') || '', { immediate: true });
  }, sig);

  st.dom.grpTrigger?.addEventListener('contextmenu', (ev) => {
    if (st.groupOptions.length <= 1) return;
    ev.preventDefault(); ev.stopPropagation();
    const idx = st.groupOptions.findIndex((g) => g.id === st.groupId);
    st.groupId = st.groupOptions[(idx + 1) % st.groupOptions.length].id;
    st.drawerMode = '';
    saveGroupPrefsAndPaint(st, true);
  }, sig);

  st.dom.tbody?.addEventListener('dblclick', (ev) => {
    if (ev.target?.closest?.('[data-watch-note]')) return;
    const tr = ev.target?.closest?.('tr.itw-tr');
    const row = tr ? st.rowMap.get(tr.getAttribute('data-code')) : null;
    if (row) dispatchOpenKline(tr, row, visibleRowsOf(st, true).map((r) => ({ code: r.code, name: r.name })));
  }, sig);

  const onSearch = (val) => {
    st.query = val || '';
    if (st.dom.search && st.dom.search.value !== st.query) st.dom.search.value = st.query;
    if (st.dom.drwSearch && st.dom.drwSearch.value !== st.query) st.dom.drwSearch.value = st.query;
    renderList(st);
  };
  st.dom.search?.addEventListener('input', () => onSearch(st.dom.search.value), sig);
  st.dom.drwSearch?.addEventListener('input', () => onSearch(st.dom.drwSearch.value), sig);

  doc.addEventListener('mousedown', (ev) => {
    if (st.drawerMode && st.dom.left && !st.dom.left.contains(ev.target)) {
      st.drawerMode = ''; syncToolbarAndDrawerDom(st);
    }
  }, sig);

  doc.addEventListener('keydown', (ev) => {
    if (!st.alive || !st.active) return;
    if (ev.key === 'Escape' && st.noteEdit) { ev.preventDefault(); ev.stopPropagation(); closeNoteEditor(st); return; }
    if (ev.key === 'Escape' && st.drawerMode) {
      ev.preventDefault(); ev.stopPropagation(); st.drawerMode = ''; syncToolbarAndDrawerDom(st); return;
    }
    const tag = String(ev.target?.tagName || '').toUpperCase();
    const isOwnSearch = ev.target === st.dom.search || ev.target === st.dom.drwSearch;
    const inOther = (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT' || ev.target?.isContentEditable) && !isOwnSearch;
    if (inOther || ev.altKey || ev.ctrlKey || ev.metaKey) return;
    if (ev.key === 'ArrowDown' || ev.key === 'ArrowUp') {
      ev.preventDefault(); moveSelection(st, ev.key === 'ArrowDown' ? 1 : -1);
    } else if (ev.key === 'Enter' && !isOwnSearch && st.selected) {
      const row = st.rowMap.get(st.selected);
      if (row) { ev.preventDefault(); dispatchOpenKline(st.dom.root, row, visibleRowsOf(st, true).map((r) => ({ code: r.code, name: r.name }))); }
    }
  }, sig);

  const onWlSync = () => {
    if (!st.alive) return;
    st.rawSelDoc = null; st.rawSelQuotesDoc = null;
    if (st.active) loadPool(st, { livePatch: false });
    else if (st.mountedOnce) st.dirtyWl = true;
  };
  doc.addEventListener('panel:watchlist-updated', onWlSync, sig);
  doc.addEventListener('panel:watchlist-changed', onWlSync, sig);
  doc.addEventListener('visibilitychange', () => {
    if (!st.alive || !st.active) return;
    paintTopStrip(st);
    if (!doc.hidden && getClockState(st).allowPoll) pollTick(st);
  }, sig);

  if (typeof ResizeObserver === 'function') {
    st.ro = new ResizeObserver(() => {
      if (!st.alive) return;
      fitPinnedGroupsDom(st);
      const wide = isWideNow(st.host);
      if (wide !== st.wideLayout) {
        st.wideLayout = wide; syncPreviewVisibility(st);
        if (st.active && st.selected && effectiveChartMode(st) !== 'intraday' && !st.kCache[st.selected]) {
          schedulePreviewLoad(st, st.selected, { immediate: true });
        }
      }
    });
    st.ro.observe(st.host);
    if (st.dom.left) st.ro.observe(st.dom.left);
  }
}

function unbindListeners(st) {
  if (st?.ac) { try { st.ac.abort(); } catch (e) {} st.ac = null; }
  if (st?.ro) { try { st.ro.disconnect(); } catch (e) {} st.ro = null; }
}

export function unbind(st) {
  if (!st) return;
  st.alive = false;
  deactivate(st);
  unbindListeners(st);
  st.dom = {}; st.noteDom = null; st.pv = null;
}
