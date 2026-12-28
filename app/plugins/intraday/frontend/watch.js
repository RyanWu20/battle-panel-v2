// 盘中第 4 Tab「个股盯盘」(watch) 主控制器：按需懒激活、批量快照池拉取、AbortController 单票右预览、A 股交易时钟轮询与键盘秒切
import { prepareKlineBars } from './indexgrid_kline.js';
import { injectWatchCss } from './watch.css.js';
import { SNAP_BATCH_SIZE, WATCH_POOLS, normDate8, prevTradingDayOf } from './watch_calc.js';
import {
  buildLevelsLookup, buildWatchShellHtml, calendarDatesOf, extractGroupOptions, getClockState,
  paintTopStrip, queryWatchDom, rebuildRowsFromRaw, renderList as renderListDom,
  syncGroupPillDom, visibleRowsOf,
} from './watch_list.js';
import {
  KLINE_FETCH_LIMIT, KLINE_SHOW_N, bindPreviewDom, bindPreviewHover,
  effectiveChartMode, paintPreviewHeader, paintPreviewIntraday, paintPreviewKline, syncPreviewVisibility,
} from './watch_preview.js';

export { getClockState, paintTopStrip };

const POLL_MS = 10000, LEVELS_TTL_MS = 60000, PREVIEW_DEBOUNCE_MS = 80;
const LS_POOL = 'it_watch_pool', LS_COMPACT = 'it_watch_compact', LS_CMODE = 'it_watch_cmode';
const readLs = (k, fb) => { try { const v = localStorage.getItem(k); return v == null ? fb : v; } catch (e) { return fb; } };
const writeLs = (k, v) => { try { localStorage.setItem(k, String(v)); } catch (e) {} };
const isWideNow = (host) => {
  const w = host?.getBoundingClientRect?.().width || 0;
  return w > 0 ? w >= 1640 : (typeof window !== 'undefined' && Number(window.innerWidth) >= 1760);
};
const abortCtrl = (st, key) => { if (st[key]) { try { st[key].abort(); } catch (e) {} st[key] = null; } };
const clearPreviewPending = (st) => {
  if (st.previewTimer) { clearTimeout(st.previewTimer); st.previewTimer = 0; }
  abortCtrl(st, 'previewAc');
};

export function createState(host, opts = {}) {
  const rawPool = readLs(LS_POOL, 'watchlist');
  const pool = WATCH_POOLS.some((p) => p.id === rawPool) ? rawPool : 'watchlist';
  const rawCmode = readLs(LS_CMODE, 'intraday');
  return {
    host: host || null, api: opts.api || null,
    getShared: typeof opts.getShared === 'function' ? opts.getShared : () => ({}),
    isReplay: typeof opts.isReplay === 'function' ? opts.isReplay : () => false,
    nowFn: typeof opts.now === 'function' ? opts.now : () => new Date(),
    debounceMs: opts.debounceMs != null ? Number(opts.debounceMs) : PREVIEW_DEBOUNCE_MS,
    pollMs: opts.pollMs != null ? Number(opts.pollMs) : POLL_MS,
    alive: true, active: false, mountedOnce: false, dirtyWl: false, simDirty: false,
    pool, groupId: '', groupOptions: [], menuOpen: false, query: '',
    compact: readLs(LS_COMPACT, '0') === '1',
    chartMode: rawCmode === 'kline' ? 'kline' : 'intraday', userChartMode: '',
    wideLayout: false, sort: { key: '', dir: 'desc' },
    rawPoolDoc: null, rawQuotesDoc: null, levelsMap: Object.create(null), levelsAt: 0,
    rows: [], rowMap: new Map(), orderedCodes: [], prevPrices: new Map(),
    selected: '', listLoading: false, listSeq: 0, listAc: null,
    previewAc: null, previewTimer: 0, previewSeq: 0,
    intraCache: Object.create(null), kCache: Object.create(null), kCacheDay: '',
    intraModel: null, kPrep: null, intraHoverIdx: null, kHoverIdx: null,
    pollTimer: 0, ac: null, ro: null, dom: {}, pv: null, topSig: '',
  };
}

export const renderList = (st, opts = {}) => renderListDom(st, opts, (code) => schedulePreviewLoad(st, code, { immediate: true }));

async function fetchBatchSelectionQuotes(api, codes, signal) {
  const uniq = Array.from(new Set((codes || []).filter(Boolean)));
  if (!uniq.length) return null;
  const merged = Object.create(null);
  let metaDoc = null;
  for (let i = 0; i < uniq.length; i += SNAP_BATCH_SIZE) {
    if (signal?.aborted) return null;
    const chunk = uniq.slice(i, i + SNAP_BATCH_SIZE);
    const d = await api.get('/api/selection_quotes?codes=' + encodeURIComponent(chunk.join(',')), signal ? { signal } : undefined);
    if (!metaDoc) metaDoc = d;
    if (d?.quotes && typeof d.quotes === 'object') Object.assign(merged, d.quotes);
  }
  return metaDoc ? { ...metaDoc, quotes: merged } : null;
}

function extractSelectionCodes(doc) {
  const out = [], seen = new Set();
  const gs = Array.isArray(doc?.groups) ? doc.groups.slice() : [];
  if (doc?.leader_pullback_watch?.rows) gs.push(doc.leader_pullback_watch);
  for (const g of gs) {
    for (const r of (Array.isArray(g?.rows) ? g.rows : [])) {
      const c = String(r?.code || r?.ts_code || r?.code6 || '').trim().toUpperCase();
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
    const needLevels = !st.levelsAt || (Date.now() - st.levelsAt > LEVELS_TTL_MS);
    const pLevels = needLevels ? st.api.get('/api/p/watchlist/levels', sig).catch(() => null) : Promise.resolve(null);

    if (st.pool === 'watchlist') {
      const [wlDoc, lvDoc] = await Promise.all([st.api.get('/api/p/watchlist/enriched?mode=live', sig), pLevels]);
      if (!st.alive || ac?.signal.aborted || mySeq !== st.listSeq) return;
      if (lvDoc?.items) { st.levelsMap = buildLevelsLookup(lvDoc); st.levelsAt = Date.now(); }
      st.rawPoolDoc = wlDoc; st.rawQuotesDoc = null;
    } else if (livePatch && st.rawPoolDoc) {
      const codes = extractSelectionCodes(st.rawPoolDoc);
      const [qDoc, lvDoc] = await Promise.all([fetchBatchSelectionQuotes(st.api, codes, ac?.signal).catch(() => null), pLevels]);
      if (!st.alive || ac?.signal.aborted || mySeq !== st.listSeq) return;
      if (lvDoc?.items) { st.levelsMap = buildLevelsLookup(lvDoc); st.levelsAt = Date.now(); }
      if (qDoc) st.rawQuotesDoc = qDoc;
    } else {
      const url = st.pool === 'public_classic' ? '/api/selection?slot=public_classic&track=1' : '/api/selection?track=1';
      const [selDoc, lvDoc] = await Promise.all([st.api.get(url, sig), pLevels]);
      if (!st.alive || ac?.signal.aborted || mySeq !== st.listSeq) return;
      if (lvDoc?.items) { st.levelsMap = buildLevelsLookup(lvDoc); st.levelsAt = Date.now(); }
      const codes = extractSelectionCodes(selDoc);
      const qDoc = codes.length ? await fetchBatchSelectionQuotes(st.api, codes, ac?.signal).catch(() => null) : null;
      if (!st.alive || ac?.signal.aborted || mySeq !== st.listSeq) return;
      st.rawPoolDoc = selDoc; st.rawQuotesDoc = qDoc;
    }

    st.groupOptions = extractGroupOptions(st.pool, st.rawPoolDoc);
    if (st.groupId && !st.groupOptions.some((g) => g.id === st.groupId)) st.groupId = '';
    rebuildRowsFromRaw(st);
    st.listLoading = false;
    paintTopStrip(st);
    renderList(st, { livePatch, forcePreview: !livePatch });
  } catch (e) {
    if (!st.alive || ac?.signal.aborted || mySeq !== st.listSeq) return;
    st.listLoading = false;
    if (!st.rows.length && st.dom.empty) { st.dom.empty.hidden = false; st.dom.empty.textContent = '池快照暂不可用，请稍后重试'; }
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
    const qStr = fbD8 ? `?date=${encodeURIComponent(fbD8)}` : '';
    const fb = await st.api.get('/api/intraday/' + encodeURIComponent(code) + qStr, sig)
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
  syncPollTimer(st);
  if (!st.mountedOnce || st.dirtyWl || st.simDirty || opts.force) {
    st.mountedOnce = true; st.dirtyWl = false; st.simDirty = false;
    loadPool(st, { livePatch: false });
  } else if (getClockState(st).allowPoll) {
    pollTick(st);
  }
}

export function deactivate(st) {
  if (!st) return;
  st.active = false;
  st.menuOpen = false;
  syncGroupPillDom(st);
  if (st.pollTimer) { clearInterval(st.pollTimer); st.pollTimer = 0; }
  clearPreviewPending(st);
  abortCtrl(st, 'listAc');
}

export function syncSimClock(st, ev = {}) {
  if (!st?.alive) return Promise.resolve();
  clearPreviewPending(st);
  abortCtrl(st, 'listAc');
  st.intraCache = Object.create(null);
  if (ev.dateChanged || ev.revealChanged) st.kCache = Object.create(null);
  if (!st.active) {
    if (st.mountedOnce) st.simDirty = true;
    return Promise.resolve();
  }
  return loadPool(st, { livePatch: false });
}

export function bind(st) {
  if (!st?.host) return;
  const doc = st.host.ownerDocument || document;
  injectWatchCss(doc);
  unbindListeners(st);
  st.ac = typeof AbortController === 'function' ? new AbortController() : null;
  const sig = st.ac ? { signal: st.ac.signal } : undefined;

  st.host.innerHTML = buildWatchShellHtml(st);
  st.dom = queryWatchDom(st.host);
  st.pv = bindPreviewDom(st.dom.right);
  st.wideLayout = isWideNow(st.host);
  syncPreviewVisibility(st);
  bindPreviewHover(st, sig);

  st.host.addEventListener('click', (ev) => {
    const t = ev.target;
    if (!t?.closest) return;
    const poolBtn = t.closest('[data-watch-pool]');
    if (poolBtn) {
      const next = poolBtn.getAttribute('data-watch-pool');
      if (next && next !== st.pool) {
        st.pool = next; st.groupId = ''; st.menuOpen = false; st.orderedCodes = [];
        writeLs(LS_POOL, next); loadPool(st, { livePatch: false });
      }
      return;
    }
    if (t.closest('.itw-drop-pill')) { st.menuOpen = !st.menuOpen; syncGroupPillDom(st); return; }
    const grpOpt = t.closest('[data-watch-grp]');
    if (grpOpt) {
      st.groupId = grpOpt.getAttribute('data-watch-grp') || '';
      st.menuOpen = false; st.orderedCodes = [];
      rebuildRowsFromRaw(st); renderList(st, { forcePreview: true });
      return;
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
      else { st.chartMode = m === 'kline' ? 'kline' : 'intraday'; writeLs(LS_CMODE, st.chartMode); }
      syncPreviewVisibility(st);
      if (st.selected) schedulePreviewLoad(st, st.selected, { immediate: true });
      return;
    }
    if (t.closest('[data-open-kline]')) return;
    const tr = t.closest('tr.itw-tr');
    if (tr) selectStock(st, tr.getAttribute('data-code') || '', { immediate: true });
  }, sig);

  st.dom.dropPill?.addEventListener('contextmenu', (ev) => {
    if (st.groupOptions.length <= 1) return;
    ev.preventDefault(); ev.stopPropagation();
    const idx = st.groupOptions.findIndex((g) => g.id === st.groupId);
    st.groupId = st.groupOptions[(idx + 1) % st.groupOptions.length].id;
    st.menuOpen = false; st.orderedCodes = [];
    rebuildRowsFromRaw(st); renderList(st, { forcePreview: true });
  }, sig);

  st.dom.tbody?.addEventListener('dblclick', (ev) => {
    const tr = ev.target?.closest?.('tr.itw-tr');
    if (!tr || ev.target?.closest?.('[data-open-kline]')) return;
    const row = st.rowMap.get(tr.getAttribute('data-code'));
    if (row) dispatchOpenKline(tr, row, visibleRowsOf(st, true).map((r) => ({ code: r.code, name: r.name })));
  }, sig);

  st.dom.search?.addEventListener('input', () => { st.query = st.dom.search.value || ''; renderList(st); }, sig);

  doc.addEventListener('mousedown', (ev) => {
    if (st.menuOpen && st.dom.dropWrap && !st.dom.dropWrap.contains(ev.target)) { st.menuOpen = false; syncGroupPillDom(st); }
  }, sig);

  doc.addEventListener('keydown', (ev) => {
    if (!st.alive || !st.active) return;
    if (ev.key === 'Escape' && st.menuOpen) {
      ev.preventDefault(); ev.stopPropagation(); st.menuOpen = false; syncGroupPillDom(st); return;
    }
    const tag = String(ev.target?.tagName || '').toUpperCase();
    const inOther = (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT' || ev.target?.isContentEditable) && ev.target !== st.dom.search;
    if (inOther || ev.altKey || ev.ctrlKey || ev.metaKey) return;
    if (ev.key === 'ArrowDown' || ev.key === 'ArrowUp') {
      ev.preventDefault(); moveSelection(st, ev.key === 'ArrowDown' ? 1 : -1);
    } else if (ev.key === 'Enter' && ev.target !== st.dom.search && st.selected) {
      const row = st.rowMap.get(st.selected);
      if (row) { ev.preventDefault(); dispatchOpenKline(st.dom.root, row, visibleRowsOf(st, true).map((r) => ({ code: r.code, name: r.name }))); }
    }
  }, sig);

  const onWlSync = () => {
    if (!st.alive || st.pool !== 'watchlist') return;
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
      const wide = isWideNow(st.host);
      if (wide !== st.wideLayout) {
        st.wideLayout = wide; syncPreviewVisibility(st);
        if (st.active && st.selected && effectiveChartMode(st) !== 'intraday' && !st.kCache[st.selected]) {
          schedulePreviewLoad(st, st.selected, { immediate: true });
        }
      }
    });
    st.ro.observe(st.host);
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
  st.dom = {}; st.pv = null;
}
