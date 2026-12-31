// panel-v2 UI 验收二期 · watch Bombadil 属性不变量单测（正向多步迹 + 5 类故障负控自检 · <= 600 行）
import assert from 'node:assert/strict';
import test from 'node:test';

import { captureCellsFromState, evaluateProperties } from './bombadil/bombadil_shim.mjs';
import { WATCH_BOMBADIL_PROPERTIES } from './bombadil/watch.bombadil.spec.mjs';

function makeValidWatchSnap(overrides = {}) {
  return {
    onIntradayCard: true,
    activeWbTabs: ['watch'],
    visibleWbPanels: ['watch'],
    active: true,
    panelExists: true,
    listLoading: false,
    rootVisible: true,
    panelHasTbody: true,
    theadThCount: 8,
    rowCount: 3,
    rawRowCount: 3,
    codes: ['600519.SH', '000858.SZ', '300750.SZ'],
    rowTdMismatch: false,
    selCount: 1,
    selectedCode: '600519.SH',
    previewCode: '600519.SH',
    klineBtnDisabled: false,
    emptyHidden: true,
    emptyText: '',
    intraEmptyHidden: true,
    colSorted: false,
    hasSearch: false,
    query: '',
    curGroupId: '',
    activeGroupText: '全部分组',
    isRecentGroup: false,
    hasSavedGroupKey: false,
    savedGroupOrder: [],
    grpExpanded: false,
    colExpanded: false,
    drawerHidden: true,
    splitPct: 45,
    hasNanOrUndef: false,
    svgPathHasNan: false,
    http5xxCount: 0,
    intraEmptyForced: false,
    lastAction: { type: 'Init' },
    ...overrides,
  };
}

function buildTrace(snaps, opts = {}) {
  return snaps.map((watchSnapshot, idx) => ({
    step: idx,
    action: watchSnapshot.lastAction || { type: 'Step' },
    watchSnapshot,
    cells: captureCellsFromState({
      watchSnapshot,
      uncaughtExceptions: opts.errorStep === idx ? (opts.uncaughtExceptions || []) : (opts.errorStep === undefined && idx === snaps.length - 1 ? (opts.uncaughtExceptions || []) : []),
      unhandledRejections: opts.rejectionStep === idx ? (opts.unhandledRejections || []) : (opts.rejectionStep === undefined && idx === snaps.length - 1 ? (opts.unhandledRejections || []) : []),
    }),
  }));
}

test('watch Bombadil 五条属性在正常浏览、行拖拽重排、0 行空筛选与 reload 恢复迹上全绿', () => {
  const reordered = ['300750.SZ', '600519.SH', '000858.SZ'];
  const trace = buildTrace([
    makeValidWatchSnap({ lastAction: { type: 'ActivateWatchTab' } }),
    makeValidWatchSnap({
      codes: reordered,
      hasSavedGroupKey: true,
      savedGroupOrder: reordered,
      lastAction: { type: 'DragRowReorder', fromIdx: 2, toIdx: 0, placeAfter: false, expectMoved: true },
    }),
    makeValidWatchSnap({
      rowCount: 0,
      rawRowCount: 0,
      codes: [],
      selCount: 0,
      selectedCode: '',
      previewCode: '',
      klineBtnDisabled: true,
      emptyHidden: false,
      emptyText: '当前筛选无匹配标的',
      intraEmptyHidden: false,
      hasSearch: true,
      query: '__EMPTY__',
      hasSavedGroupKey: true,
      savedGroupOrder: reordered,
      lastAction: { type: 'SearchFilterEmpty', query: '__EMPTY__' },
    }),
    makeValidWatchSnap({
      codes: reordered,
      hasSavedGroupKey: true,
      savedGroupOrder: reordered,
      lastAction: { type: 'ReloadAndReenterWatch' },
    }),
  ]);
  const res = evaluateProperties(WATCH_BOMBADIL_PROPERTIES, trace);
  assert.equal(res.ok, true, `预期全绿但出现违例: ${JSON.stringify(res.violations)}`);
});

test('负控 1（防状态错乱）：双选中行、预览代码失步或分隔条越界突破 72% 必须精确报错', () => {
  const dupSelTrace = buildTrace([
    makeValidWatchSnap(),
    makeValidWatchSnap({ selCount: 2, lastAction: { type: 'SelectRow' } }),
  ]);
  const r1 = evaluateProperties(WATCH_BOMBADIL_PROPERTIES, dupSelTrace);
  assert.equal(r1.ok, false);
  assert.ok(r1.violations.some((v) => v.property === 'watch_state_consistent' && v.failedStep === 1));

  const splitOverflowTrace = buildTrace([
    makeValidWatchSnap({ splitPct: 84.5 }),
  ]);
  const r2 = evaluateProperties(WATCH_BOMBADIL_PROPERTIES, splitOverflowTrace);
  assert.equal(r2.ok, false);
  assert.ok(r2.violations.some((v) => v.property === 'watch_state_consistent'));
});

test('负控 2（防空数据崩溃）：单元格渲染 NaN 或 0 行时丢失空态提示层必须精确报错', () => {
  const nanTrace = buildTrace([
    makeValidWatchSnap(),
    makeValidWatchSnap({ hasNanOrUndef: true }),
  ]);
  const r1 = evaluateProperties(WATCH_BOMBADIL_PROPERTIES, nanTrace);
  assert.equal(r1.ok, false);
  assert.ok(r1.violations.some((v) => v.property === 'watch_empty_data_no_crash' && v.failedStep === 1));

  const silentBlankTrace = buildTrace([
    makeValidWatchSnap({
      rowCount: 0,
      rawRowCount: 0,
      codes: [],
      selCount: 0,
      selectedCode: '',
      previewCode: '',
      klineBtnDisabled: true,
      emptyHidden: true,
    }),
  ]);
  const r2 = evaluateProperties(WATCH_BOMBADIL_PROPERTIES, silentBlankTrace);
  assert.equal(r2.ok, false);
  assert.ok(r2.violations.some((v) => v.property === 'watch_empty_data_no_crash'));
});

test('负控 3（防拖拽后丢序 A）：行拖拽后丢行、非拖拽步（reload/轮询）意外丢行或拖拽后残留列排序指示器均精确报错', () => {
  const droppedCodeTrace = buildTrace([
    makeValidWatchSnap(),
    makeValidWatchSnap({
      rowCount: 2,
      rawRowCount: 2,
      codes: ['000858.SZ', '600519.SH'],
      hasSavedGroupKey: true,
      savedGroupOrder: ['000858.SZ', '600519.SH'],
      lastAction: { type: 'DragRowReorder', fromIdx: 1, toIdx: 0, placeAfter: false, expectMoved: true },
    }),
  ]);
  const res = evaluateProperties(WATCH_BOMBADIL_PROPERTIES, droppedCodeTrace);
  assert.equal(res.ok, false);
  assert.ok(res.violations.some((v) => v.property === 'watch_drag_no_lost_order' && v.failedStep === 1));

  const nonDragDropTrace = buildTrace([
    makeValidWatchSnap({
      rowCount: 4,
      rawRowCount: 4,
      codes: ['600519.SH', '000858.SZ', '300750.SZ', '601888.SH'],
      hasSavedGroupKey: true,
      savedGroupOrder: ['600519.SH', '000858.SZ', '300750.SZ', '601888.SH'],
    }),
    makeValidWatchSnap({
      rowCount: 3,
      rawRowCount: 3,
      codes: ['600519.SH', '000858.SZ', '601888.SH'],
      hasSavedGroupKey: true,
      savedGroupOrder: ['600519.SH', '000858.SZ', '300750.SZ', '601888.SH'],
      lastAction: { type: 'ReloadAndReenterWatch' },
    }),
  ]);
  const rNonDrag = evaluateProperties(WATCH_BOMBADIL_PROPERTIES, nonDragDropTrace);
  assert.equal(rNonDrag.ok, false);
  assert.ok(rNonDrag.violations.some((v) => v.property === 'watch_drag_no_lost_order' && v.failedStep === 1));

  const residualSortTrace = buildTrace([
    makeValidWatchSnap({ colSorted: true }),
    makeValidWatchSnap({
      codes: ['000858.SZ', '600519.SH', '300750.SZ'],
      colSorted: true,
      hasSavedGroupKey: true,
      savedGroupOrder: ['000858.SZ', '600519.SH', '300750.SZ'],
      lastAction: { type: 'DragRowReorder', fromIdx: 1, toIdx: 0, placeAfter: false, expectMoved: true },
    }),
  ]);
  const rSort = evaluateProperties(WATCH_BOMBADIL_PROPERTIES, residualSortTrace);
  assert.equal(rSort.ok, false);
  assert.ok(rSort.violations.some((v) => v.property === 'watch_drag_no_lost_order' && v.failedStep === 1));
});

test('负控 4（防拖拽后丢序 B）：拖拽落盘后后续重绘或刷新回跳旧顺序必须精确报错', () => {
  const saved = ['000858.SZ', '600519.SH', '300750.SZ'];
  const revertedDom = ['600519.SH', '000858.SZ', '300750.SZ'];
  const revertTrace = buildTrace([
    makeValidWatchSnap({
      codes: saved,
      hasSavedGroupKey: true,
      savedGroupOrder: saved,
      lastAction: { type: 'DragRowReorder', fromIdx: 1, toIdx: 0, placeAfter: false, expectMoved: true },
    }),
    makeValidWatchSnap({
      codes: revertedDom,
      selectedCode: '600519.SH',
      previewCode: '600519.SH',
      hasSavedGroupKey: true,
      savedGroupOrder: saved,
      lastAction: { type: 'ReloadAndReenterWatch' },
    }),
  ]);
  const res = evaluateProperties(WATCH_BOMBADIL_PROPERTIES, revertTrace);
  assert.equal(res.ok, false);
  assert.ok(res.violations.some((v) => v.property === 'watch_drag_no_lost_order' && v.failedStep === 1));
});

test('负控 5（运行时异常与空迹守门）：空 trace 拒绝通过，中间步未捕获异常与未处理 Promise 拒绝精确报错', () => {
  const emptyRes = evaluateProperties(WATCH_BOMBADIL_PROPERTIES, []);
  assert.equal(emptyRes.ok, false);

  const errTrace = buildTrace(
    [makeValidWatchSnap(), makeValidWatchSnap(), makeValidWatchSnap()],
    { errorStep: 1, uncaughtExceptions: ['TypeError: cannot read x'] },
  );
  const res = evaluateProperties(WATCH_BOMBADIL_PROPERTIES, errTrace);
  assert.equal(res.ok, false);
  assert.ok(res.violations.some((v) => v.property === 'noUncaughtExceptions' && v.failedStep === 1));

  const rejTrace = buildTrace(
    [makeValidWatchSnap(), makeValidWatchSnap()],
    { rejectionStep: 0, unhandledRejections: ['Unhandled fetch abort'] },
  );
  const rejRes = evaluateProperties(WATCH_BOMBADIL_PROPERTIES, rejTrace);
  assert.equal(rejRes.ok, false);
  assert.ok(rejRes.violations.some((v) => v.property === 'noUnhandledPromiseRejections' && v.failedStep === 0));
});
