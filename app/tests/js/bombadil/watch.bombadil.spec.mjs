// panel-v2 UI 验收二期 · 盘中盯盘 watch（intraday::intraday.main -> watch）Bombadil 最小属性不变量规范（<= 600 行）
//
// 唯一试点页：盘中第 4 工作台 Tab「个股盯盘」(watch)
// 三条核心属性不变量：
//   1. watch_state_consistent   —— 防状态错乱（单激活 Tab/面板自洽、行代码唯一无串行、单选中行与右预览代码严格同步、抽屉互斥、分栏比例 18%~72% 夹紧）
//   2. watch_empty_data_no_crash —— 防空数据崩溃（零 5xx、零 NaN/undefined/Infinity 文本与 SVG 坏路径、0 行筛选/空分组/空分时数据优雅降级不崩 tbody）
//   3. watch_drag_no_lost_order  —— 防拖拽后丢序（行拖拽前后股票代码多重集严格守恒、自动清列排序指示器、非排序/非搜索/非最近选股下 DOM 顺序服从已持久化组序）

import {
  actions, always, and, extract, implies, next,
  noUncaughtExceptions, noUnhandledPromiseRejections, weighted,
} from './bombadil_shim.mjs';

export { noUncaughtExceptions, noUnhandledPromiseRejections };

const BAD_NUMBER_RE = /\b(?:NaN|undefined|Infinity)\b/;

export function isSubsequence(seq, ref) {
  if (!Array.isArray(ref) || !ref.length) return true;
  if (!Array.isArray(seq) || !seq.length) return true;
  let i = 0;
  for (const x of ref) {
    if (i < seq.length && seq[i] === x) i += 1;
  }
  return i === seq.length;
}

export function sameMultiset(a, b) {
  if (!Array.isArray(a) || !Array.isArray(b) || a.length !== b.length) return false;
  const sa = a.map((x) => String(x).toUpperCase()).sort();
  const sb = b.map((x) => String(x).toUpperCase()).sort();
  for (let i = 0; i < sa.length; i += 1) {
    if (sa[i] !== sb[i]) return false;
  }
  return true;
}

// 浏览器页面内纯同步 DOM + localStorage 提取函数（可直接传 page.evaluate，也可喂给离线单测虚拟 state）
export function extractWatchSnapshotInBrowser(doc, win, meta = {}) {
  if (meta && meta.preExtractedWatchDom) return meta.preExtractedWatchDom;
  const badNumberRe = /\b(?:NaN|undefined|Infinity)\b/;

  const host = doc.querySelector('.card-host[data-card-key="intraday::intraday.main"]:not([hidden]):not([data-keep-alive="1"])');
  if (!host) {
    return {
      onIntradayCard: false,
      activeWbTabs: [],
      visibleWbPanels: [],
      active: false,
      panelExists: false,
      listLoading: false,
      rootVisible: false,
      panelHasTbody: false,
      theadThCount: 0,
      rowCount: 0,
      rawRowCount: 0,
      codes: [],
      rowTdMismatch: false,
      selCount: 0,
      selectedCode: '',
      previewCode: '',
      klineBtnDisabled: true,
      emptyHidden: true,
      emptyText: '',
      intraEmptyHidden: true,
      colSorted: false,
      hasSearch: false,
      query: '',
      curGroupId: '',
      activeGroupText: '',
      isRecentGroup: false,
      hasSavedGroupKey: false,
      savedGroupOrder: [],
      grpExpanded: false,
      colExpanded: false,
      drawerHidden: true,
      splitPct: null,
      hasNanOrUndef: false,
      svgPathHasNan: false,
      http5xxCount: Number(meta.http5xxCount || 0),
      intraEmptyForced: Boolean(meta.intraEmptyForced),
      lastAction: meta.lastAction || null,
    };
  }

  const activeWbTabs = Array.from(host.querySelectorAll('.it-wb-tabs button.it-wb-tab[aria-selected="true"]'))
    .map((b) => b.getAttribute('data-wb-tab') || '');
  const visibleWbPanels = Array.from(host.querySelectorAll('.it-wb-panel[data-wb-panel]'))
    .filter((p) => !p.hidden)
    .map((p) => p.getAttribute('data-wb-panel') || '');

  const panel = host.querySelector('.it-wb-panel[data-wb-panel="watch"]');
  const active = activeWbTabs.length === 1 && activeWbTabs[0] === 'watch' && Boolean(panel && !panel.hidden);
  const root = panel?.querySelector('.itw-root') || null;
  const rootRect = root?.getBoundingClientRect?.() || { width: 0, height: 0 };
  const rootVisible = Boolean(root && rootRect.width > 0 && rootRect.height > 0);

  const theadThCount = panel ? panel.querySelectorAll('.itw-tbl thead tr th').length : 0;
  const trNodes = panel ? Array.from(panel.querySelectorAll('.itw-tbl tbody tr.itw-tr')) : [];
  const codes = trNodes.map((r) => (r.getAttribute('data-code') || '').trim().toUpperCase()).filter(Boolean);
  const rowTdMismatch = theadThCount > 0 && trNodes.some((r) => r.querySelectorAll(':scope > td').length !== theadThCount);

  const selRows = trNodes.filter((r) => r.classList.contains('is-sel'));
  const selectedCode = (selRows[0]?.getAttribute('data-code') || '').trim().toUpperCase();
  const pvIdEl = panel?.querySelector('.itw-pv-id') || null;
  const previewCode = (pvIdEl?.getAttribute('data-code') || '').trim().toUpperCase();
  const klineBtn = panel?.querySelector('.itw-kbtn') || null;
  const klineBtnDisabled = Boolean(!klineBtn || klineBtn.disabled);

  const emptyEl = panel?.querySelector('.itw-empty') || null;
  const emptyHidden = Boolean(!emptyEl || emptyEl.hidden);
  const emptyText = (emptyEl?.textContent || '').trim();
  const listLoading = !emptyHidden && (
    emptyText.includes('正在同步') || emptyText.includes('切换至个股盯盘后自动同步')
  );

  const intraEmpEl = panel?.querySelector('.itw-emp-intra') || null;
  const intraEmptyHidden = Boolean(!intraEmpEl || intraEmpEl.hidden);

  const colSorted = Boolean(panel && panel.querySelector('th .itw-sort-ind'));
  const activeSortCol = panel?.querySelector('th .itw-sort-ind')?.closest('th[data-watch-sort]')?.getAttribute('data-watch-sort') || '';
  const searchInput = panel?.querySelector('input.itw-tb-search') || null;
  const query = (searchInput?.value || '').trim();

  let curGroupId = '';
  let hasSavedGroupKey = false;
  let savedGroupOrder = [];
  try {
    const rawCur = win.localStorage.getItem('it_watch_grp_cur');
    curGroupId = rawCur == null ? '' : String(rawCur);
    const rawOrd = win.localStorage.getItem('it_watch_row_order');
    if (rawOrd) {
      const parsed = JSON.parse(rawOrd);
      if (parsed && typeof parsed === 'object' && Object.prototype.hasOwnProperty.call(parsed, curGroupId) && Array.isArray(parsed[curGroupId])) {
        hasSavedGroupKey = true;
        savedGroupOrder = parsed[curGroupId].map((x) => String(x || '').trim().toUpperCase()).filter(Boolean);
      }
    }
  } catch {
    hasSavedGroupKey = false;
    savedGroupOrder = [];
  }

  const activeGroupText = (panel?.querySelector('.itw-grp-trigger .itw-drop-lbl')?.textContent || '').trim();
  const isRecentGroup = curGroupId === 'recent_selection' || activeGroupText.includes('最近选股');

  const grpTrigger = panel?.querySelector('.itw-grp-trigger') || null;
  const colTrigger = panel?.querySelector('.itw-col-trigger') || null;
  const drawerEl = panel?.querySelector('.itw-drawer') || null;
  const grpExpanded = grpTrigger?.getAttribute('aria-expanded') === 'true';
  const colExpanded = colTrigger?.getAttribute('aria-expanded') === 'true';
  const drawerHidden = Boolean(!drawerEl || drawerEl.hidden);

  const stageEl = panel?.querySelector('.itw-stage') || null;
  const rawSplit = (stageEl?.style?.getPropertyValue('--itw-left-w') || '').trim();
  let splitPct = null;
  if (rawSplit) {
    const m = /^(-?\d+(?:\.\d+)?)%$/.exec(rawSplit);
    splitPct = m ? Number(m[1]) : NaN;
  }

  const rootText = root?.textContent || '';
  const hasNanOrUndef = badNumberRe.test(rootText);
  const svgPaths = panel ? Array.from(panel.querySelectorAll('svg path[d]')) : [];
  const svgPathHasNan = svgPaths.some((p) => badNumberRe.test(p.getAttribute('d') || ''));

  const groupChoices = panel
    ? Array.from(panel.querySelectorAll('[data-watch-grp]'))
      .map((el) => el.getAttribute('data-watch-grp') ?? '')
      .filter((v, idx, arr) => arr.indexOf(v) === idx)
    : [];
  const sortableCols = panel
    ? Array.from(panel.querySelectorAll('th[data-watch-sort]'))
      .map((el) => el.getAttribute('data-watch-sort') || '')
      .filter(Boolean)
    : [];

  return {
    onIntradayCard: true,
    activeWbTabs,
    visibleWbPanels,
    active,
    panelExists: Boolean(panel),
    listLoading,
    rootVisible,
    panelHasTbody: Boolean(panel && panel.querySelector('.itw-tbl tbody')),
    theadThCount,
    rowCount: codes.length,
    rawRowCount: trNodes.length,
    codes,
    rowTdMismatch,
    selCount: selRows.length,
    selectedCode,
    previewCode,
    klineBtnDisabled,
    emptyHidden,
    emptyText,
    intraEmptyHidden,
    colSorted,
    activeSortCol,
    hasSearch: query.length > 0,
    query,
    curGroupId,
    activeGroupText,
    isRecentGroup,
    hasSavedGroupKey,
    savedGroupOrder,
    grpExpanded,
    colExpanded,
    drawerHidden,
    splitPct,
    hasNanOrUndef,
    svgPathHasNan,
    groupChoices,
    sortableCols,
    http5xxCount: Number(meta.http5xxCount || 0),
    intraEmptyForced: Boolean(meta.intraEmptyForced),
    lastAction: meta.lastAction || null,
  };
}

export const watchDom = extract((state) => {
  if (state?.watchSnapshot) return state.watchSnapshot;
  return extractWatchSnapshotInBrowser(state.document, state.window, state.meta || {});
});

// 不变量 1：防状态错乱（watch_state_consistent）
export const watch_state_consistent = always(() => {
  const w = watchDom.current;
  if (!w || !w.onIntradayCard) return true;

  // 工作台 Tab 激活唯一且与唯一可见 panel 严格一致
  if (w.activeWbTabs.length !== 1 || w.visibleWbPanels.length !== 1) return false;
  if (w.activeWbTabs[0] !== w.visibleWbPanels[0]) return false;

  if (!w.panelExists) return true;

  // 所有行必须有非空唯一股票代码，且单元格列数与表头列数一致
  if (w.rawRowCount !== w.rowCount) return false;
  if (new Set(w.codes).size !== w.codes.length) return false;
  if (w.active && !w.listLoading && w.theadThCount < 2) return false;
  if (w.rowTdMismatch) return false;

  // 抽屉互斥与显隐一致
  if (w.grpExpanded && w.colExpanded) return false;
  if (w.drawerHidden !== !(w.grpExpanded || w.colExpanded)) return false;

  // 左右分隔条宽度变量必须夹紧在 [18%, 72%]
  if (w.splitPct !== null) {
    if (!Number.isFinite(w.splitPct) || w.splitPct < 17.95 || w.splitPct > 72.05) return false;
  }

  // 激活且非加载态下：选中行唯一且与右侧预览头 data-code 严格同步
  if (w.active && !w.listLoading) {
    if (w.rowCount > 0) {
      if (!w.emptyHidden) return false;
      if (w.selCount !== 1 || !w.selectedCode) return false;
      if (w.previewCode !== w.selectedCode) return false;
    } else {
      if (w.selCount !== 0) return false;
      if (w.previewCode !== '') return false;
      if (!w.klineBtnDisabled) return false;
    }
  }
  return true;
});

// 不变量 2：防空数据崩溃（watch_empty_data_no_crash）
export const watch_empty_data_no_crash = always(() => {
  const w = watchDom.current;
  if (!w) return true;
  if (w.http5xxCount > 0) return false;
  if (w.panelExists && (w.hasNanOrUndef || w.svgPathHasNan)) return false;
  if (!w.active) return true;

  if (!w.rootVisible || !w.panelHasTbody) return false;

  if (!w.listLoading && w.rowCount === 0) {
    if (w.emptyHidden || !w.emptyText) return false;
    if (w.intraEmptyHidden) return false;
  }
  if (!w.listLoading && w.rowCount > 0 && w.intraEmptyForced) {
    if (w.intraEmptyHidden) return false;
  }
  return true;
});

// 不变量 3：防拖拽后丢序（watch_drag_no_lost_order）
const savedOrderRespected = always(() => {
  const w = watchDom.current;
  if (!w || !w.active || w.listLoading) return true;
  if (w.colSorted || w.isRecentGroup) return true;
  if (!w.hasSavedGroupKey || !w.savedGroupOrder.length || !w.codes.length) return true;

  // 非搜索过滤态下，可见行必须与已持久化组序严格等长且逐项一一相等（杜绝非拖拽步意外丢行漏检）
  if (!w.hasSearch) {
    if (w.codes.length !== w.savedGroupOrder.length) return false;
    for (let i = 0; i < w.codes.length; i += 1) {
      if (w.codes[i] !== w.savedGroupOrder[i]) return false;
    }
    return true;
  }
  return isSubsequence(w.codes, w.savedGroupOrder);
});

const sameGroupFullListConserved = always(
  implies(
    () => {
      const prev = watchDom.current;
      const nxt = watchDom.at(1);
      return Boolean(
        prev && nxt && prev.active && nxt.active && !prev.listLoading && !nxt.listLoading
        && prev.curGroupId === nxt.curGroupId
        && !prev.hasSearch && !nxt.hasSearch,
      );
    },
    next(() => {
      const prev = watchDom.at(-1);
      const curr = watchDom.current;
      return Boolean(!prev || !curr || sameMultiset(prev.codes, curr.codes));
    }),
  ),
);

const dragStepConservesMultisetAndOrder = always(
  implies(
    () => {
      const prev = watchDom.current;
      const nxt = watchDom.at(1);
      return Boolean(
        prev && nxt && prev.active && nxt.active && !prev.listLoading && !nxt.listLoading
        && nxt.lastAction?.type === 'DragRowReorder'
        && prev.curGroupId === nxt.curGroupId
        && prev.query === nxt.query,
      );
    },
    next(() => {
      const prev = watchDom.at(-1);
      const curr = watchDom.current;
      if (!prev || !curr) return true;
      if (!sameMultiset(prev.codes, curr.codes)) return false;
      if (curr.colSorted) return false;
      if (!curr.isRecentGroup && !curr.hasSearch && curr.lastAction?.expectMoved) {
        if (!curr.hasSavedGroupKey || !curr.savedGroupOrder.length) return false;
        if (curr.codes.length !== curr.savedGroupOrder.length) return false;
      }
      return true;
    }),
  ),
);

export const watch_drag_no_lost_order = and(
  savedOrderRespected,
  sameGroupFullListConserved,
  dragStepConservesMultisetAndOrder,
);

export const WATCH_BOMBADIL_PROPERTIES = {
  noUncaughtExceptions,
  noUnhandledPromiseRejections,
  watch_state_consistent,
  watch_empty_data_no_crash,
  watch_drag_no_lost_order,
};

// 受限安全动作空间（替代 Bombadil 默认全量 clicks，聚焦 watch 状态机与拖拽/空数据边界）
export const pilotActions = weighted([
  [6, actions(() => {
    const w = watchDom.current;
    if (!w || !w.onIntradayCard || !w.active) return [{ type: 'ActivateWatchTab' }];
    return [];
  })],
  [4, actions(() => {
    const w = watchDom.current;
    if (!w?.active || w.listLoading || w.rowCount < 2) return [];
    const maxSpan = Math.min(w.rowCount, 12);
    const out = [];
    for (let i = 0; i < Math.min(maxSpan, 6); i += 1) {
      for (const delta of [1, 2, -1, -2]) {
        const j = i + delta;
        if (j >= 0 && j < maxSpan && j !== i) {
          out.push({ type: 'DragRowReorder', fromIdx: i, toIdx: j, placeAfter: delta > 0 });
        }
      }
    }
    return out;
  })],
  [3, actions(() => {
    const w = watchDom.current;
    if (!w?.active || w.listLoading || w.rowCount === 0) return [];
    const cap = Math.min(w.rowCount, 8);
    return Array.from({ length: cap }, (_, idx) => ({ type: 'SelectRow', rowIdx: idx }));
  })],
  [5, actions(() => {
    const w = watchDom.current;
    if (!w?.active || !w.colSorted || !w.activeSortCol) return [];
    return [{ type: 'CycleColumnSort', colId: w.activeSortCol }];
  })],
  [2, actions(() => {
    const w = watchDom.current;
    if (!w?.active || w.colSorted || !w.sortableCols?.length) return [];
    return w.sortableCols.map((colId) => ({ type: 'CycleColumnSort', colId }));
  })],
  [3, actions(() => {
    const w = watchDom.current;
    if (!w?.active) return [];
    if (w.hasSearch) return [{ type: 'SearchFilterClear' }];
    const samplePrefix = (w.codes[0] || '').slice(0, 3);
    const list = [{ type: 'SearchFilterEmpty', query: '__BOMBADIL_EMPTY_999999__' }];
    if (samplePrefix) list.push({ type: 'SearchFilterMatch', query: samplePrefix });
    return list;
  })],
  [2, actions(() => {
    const w = watchDom.current;
    if (!w?.active) return [];
    return [
      { type: 'ToggleDrawer', drawer: 'groups' },
      { type: 'ToggleDrawer', drawer: 'cols' },
      { type: 'DragSplitter', targetPct: 10 },
      { type: 'DragSplitter', targetPct: 44 },
      { type: 'DragSplitter', targetPct: 86 },
      { type: 'ToggleCompact' },
    ];
  })],
  [1, actions(() => {
    const w = watchDom.current;
    if (!w?.active) return [];
    const grpActs = (w.groupChoices || [])
      .filter((g) => g !== 'recent_selection')
      .slice(0, 4)
      .map((gid) => ({ type: 'SwitchGroup', groupId: gid }));
    return [
      ...grpActs,
      { type: 'InjectEmptyPreviewData' },
      { type: 'ReloadAndReenterWatch' },
    ];
  })],
]);
