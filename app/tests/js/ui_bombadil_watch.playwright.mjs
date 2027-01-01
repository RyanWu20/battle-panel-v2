// panel-v2 UI 验收二期 · 盘中 watch Bombadil 属性不变量本地真浏览器执行器（<= 600 行）
// 退出码：0 = 属性全绿通过，2 = 捕获属性违例（落盘 trace + 截图），1 = 运行器/环境错误。
// 用法：node app/tests/js/ui_bombadil_watch.playwright.mjs [--steps 48] [--seed 20261230] [--inject-fault revert-order]

import assert from 'node:assert/strict';
import crypto from 'node:crypto';
import fs from 'node:fs';
import path from 'node:path';

import {
  captureCellsFromState, evaluateProperties, mulberry32, sampleAction,
} from './bombadil/bombadil_shim.mjs';
import {
  WATCH_BOMBADIL_PROPERTIES, extractWatchSnapshotInBrowser, pilotActions,
} from './bombadil/watch.bombadil.spec.mjs';
import {
  PANEL_ROOT, argVal, cleanFulfillHeaders, isTruthyQueryFlag, loadPlaywright, preflightDoctor,
  prepareArtifactsDir, resolveChromiumExecutable, writeSummaryAtomic, writeSummaryBestEffort,
} from './ui_smoke_phase2_guard.mjs';

const BASE_URL = argVal('--base', process.env.PANEL_V2_BASE || 'http://127.0.0.1:8810').replace(/\/+$/, '');
const BASE_ORIGIN = new URL(BASE_URL).origin;
const SHOTS_DIR = path.resolve(PANEL_ROOT, argVal('--shots', path.join('_vis', 'ui_bombadil_watch')));
const MAX_STEPS = Math.max(16, Number(argVal('--steps', '48')) || 48);
const SEED = Number(argVal('--seed', '20261230')) || 20261230;
const TIME_LIMIT_MS = Math.max(15, Number(argVal('--time-limit-sec', '90')) || 90) * 1000;
const INJECT_FAULT = argVal('--inject-fault', 'none');
const RUN_ID = `bombadil_watch_${Date.now()}_${crypto.randomBytes(3).toString('hex')}`;

async function installWatchSandboxGuard(context, state) {
  await context.route('**/*', async (route) => {
    const req = route.request();
    const method = req.method().toUpperCase();
    let urlObj = null;
    try {
      urlObj = new URL(req.url());
    } catch {
      await route.continue();
      return;
    }
    if (urlObj.origin !== BASE_ORIGIN) {
      if (method === 'GET' || method === 'HEAD' || method === 'OPTIONS') await route.continue();
      else {
        state.unexpectedWrites.push({ method, pathname: req.url(), reason: 'cross_origin_write' });
        await route.abort('blockedbyclient');
      }
      return;
    }

    const { pathname, searchParams } = urlObj;
    if (/^\/(?:api\/p|plugins)\/(?:concept|event)(?:\/|$)/.test(pathname)) {
      state.forbiddenPluginHits.push(`${method} ${pathname}`);
      await route.abort('blockedbyclient');
      return;
    }

    try {
      if (method === 'GET' || method === 'HEAD' || method === 'OPTIONS') {
        if (isTruthyQueryFlag(searchParams, 'refresh') || isTruthyQueryFlag(searchParams, 'force')) {
          state.unexpectedWrites.push({ method, pathname: `${pathname}${urlObj.search}`, reason: 'refresh_blocked' });
          await route.abort('blockedbyclient');
          return;
        }
        if (method === 'GET' && pathname === '/api/p/watchlist/enriched') {
          const resp = await route.fetch();
          if (state.reorderByGroup.size === 0) {
            await route.fulfill({ response: resp });
            return;
          }
          const doc = await resp.json();
          if (Array.isArray(doc?.groups)) {
            for (const g of doc.groups) {
              if (g && state.reorderByGroup.has(g.id)) g.item_order = state.reorderByGroup.get(g.id).slice();
            }
          }
          await route.fulfill({
            status: resp.status(),
            headers: cleanFulfillHeaders(resp.headers()),
            body: JSON.stringify(doc),
          });
          return;
        }
        if (
          method === 'GET'
          && state.forceEmptyIntradayCode
          && (pathname.startsWith('/api/p/kline/intraday/') || pathname.startsWith('/api/intraday/'))
          && decodeURIComponent(pathname).toUpperCase().endsWith(`/${state.forceEmptyIntradayCode}`)
        ) {
          state.emptyIntradayInjectedCount += 1;
          await route.fulfill({
            status: 200,
            contentType: 'application/json; charset=utf-8',
            body: JSON.stringify({ ok: true, points: [], bars: [], reason: 'bombadil_synthetic_empty_intraday' }),
          });
          return;
        }
        await route.continue();
        return;
      }

      let payload = null;
      try { payload = req.postDataJSON(); } catch { payload = req.postData() || null; }

      if (method === 'POST' && pathname === '/api/p/watchlist/reorder') {
        if (!payload || !Array.isArray(payload.codes)) {
          state.unexpectedWrites.push({ method, pathname, reason: 'bad_reorder_payload' });
          await route.abort('blockedbyclient');
          return;
        }
        const gid = String(payload.group || '');
        state.reorders.push({ group: gid, count: payload.codes.length });
        if (gid) state.reorderByGroup.set(gid, payload.codes.slice());
        await route.fulfill({
          status: 200,
          contentType: 'application/json; charset=utf-8',
          body: JSON.stringify({ ok: true, stubbed: true }),
        });
        return;
      }
      if (method === 'POST' && (pathname === '/api/p/ths_sync/sync' || pathname === '/api/amv_refresh')) {
        state.stubbedBackgroundPosts += 1;
        await route.fulfill({
          status: 200,
          contentType: 'application/json; charset=utf-8',
          body: JSON.stringify({ ok: true, stubbed: true, details: [], pending_confirm: {}, panel_changed: false }),
        });
        return;
      }

      state.unexpectedWrites.push({ method, pathname });
      await route.abort('blockedbyclient');
    } catch (err) {
      state.routeErrors.push(`${method} ${pathname}: ${err?.message || err}`);
      await route.abort('failed').catch(() => {});
    }
  });
}

async function waitWatchSettled(page) {
  await page.waitForFunction(() => {
    const host = document.querySelector('.card-host[data-card-key="intraday::intraday.main"]:not([hidden]):not([data-keep-alive="1"])');
    const panel = host?.querySelector('.it-wb-panel[data-wb-panel="watch"]:not([hidden])');
    if (!panel) return false;
    const emptyEl = panel.querySelector('.itw-empty');
    const txt = (emptyEl?.textContent || '').trim();
    const loading = emptyEl && !emptyEl.hidden && (txt.includes('正在同步') || txt.includes('切换至个股盯盘后自动同步'));
    if (loading) return false;
    if (panel.querySelectorAll('.itw-tbl tbody tr.itw-tr').length === 0) return true;
    const intraEmp = panel.querySelector('.itw-emp-intra');
    const klineEmp = panel.querySelector('.itw-emp-kline');
    const intraLoading = intraEmp && !intraEmp.hidden && (intraEmp.textContent || '').trim().startsWith('加载');
    const klineLoading = klineEmp && !klineEmp.hidden && (klineEmp.textContent || '').trim().startsWith('加载');
    return !intraLoading && !klineLoading;
  }, null, { timeout: 20000 });
}

async function activateWatchTab(page) {
  const railBtn = page.locator(':is(#rail-tabs,#rail-util-tabs) .rail-btn[data-card-key="intraday::intraday.main"]');
  await railBtn.waitFor({ state: 'visible', timeout: 15000 });
  const onCard = await page.evaluate(() => Boolean(
    document.querySelector('.card-host[data-card-key="intraday::intraday.main"]:not([hidden]):not([data-keep-alive="1"])'),
  ));
  if (!onCard) await railBtn.click();
  await page.waitForFunction(() => {
    const shield = document.getElementById('stage-shield');
    const host = document.querySelector('.card-host[data-card-key="intraday::intraday.main"]:not([hidden]):not([data-keep-alive="1"])');
    return Boolean((!shield || shield.hidden) && host?.querySelector('.it-wb-tabs button.it-wb-tab[data-wb-tab="watch"]'));
  }, null, { timeout: 20000 });
  await page.locator('.card-host[data-card-key="intraday::intraday.main"]:not([hidden]) button.it-wb-tab[data-wb-tab="watch"]').click();
  await waitWatchSettled(page);
}

async function performDragRowReorder(page, fromIdx, toIdx, placeAfter) {
  return page.evaluate(({ fIdx, tIdx, after }) => {
    const panel = document.querySelector('.card-host[data-card-key="intraday::intraday.main"]:not([hidden]) .it-wb-panel[data-wb-panel="watch"]:not([hidden])');
    const rows = panel ? Array.from(panel.querySelectorAll('.itw-tbl tbody tr.itw-tr')) : [];
    const fromTr = rows[fIdx];
    const toTr = rows[tIdx];
    if (!fromTr || !toTr || fromTr === toTr) return { executed: false, expectMoved: false };
    const grip = fromTr.querySelector('.itw-row-grip') || fromTr;
    const toRect = toTr.getBoundingClientRect();
    const clientX = toRect.left + 24;
    const clientY = after ? (toRect.top + toRect.height * 0.82) : (toRect.top + toRect.height * 0.18);
    const dt = new DataTransfer();
    grip.dispatchEvent(new DragEvent('dragstart', { bubbles: true, cancelable: true, dataTransfer: dt, clientX, clientY: fromTr.getBoundingClientRect().top + 10 }));
    toTr.dispatchEvent(new DragEvent('dragover', { bubbles: true, cancelable: true, dataTransfer: dt, clientX, clientY }));
    toTr.dispatchEvent(new DragEvent('drop', { bubbles: true, cancelable: true, dataTransfer: dt, clientX, clientY }));
    grip.dispatchEvent(new DragEvent('dragend', { bubbles: true, cancelable: true, dataTransfer: dt }));
    const expectMoved = !(after && fIdx === tIdx + 1) && !(!after && fIdx + 1 === tIdx);
    return {
      executed: true,
      expectMoved,
      fromCode: fromTr.getAttribute('data-code') || '',
      toCode: toTr.getAttribute('data-code') || '',
    };
  }, { fIdx: fromIdx, tIdx: toIdx, after: Boolean(placeAfter) });
}

async function executeActionOnPage(page, action, guardState, stats) {
  const panelSel = '.card-host[data-card-key="intraday::intraday.main"]:not([hidden]) .it-wb-panel[data-wb-panel="watch"]:not([hidden])';
  guardState.intraEmptyForcedNow = false;

  switch (action.type) {
    case 'ActivateWatchTab':
      await activateWatchTab(page);
      return action;

    case 'DragRowReorder': {
      const res = await performDragRowReorder(page, action.fromIdx, action.toIdx, action.placeAfter);
      return { ...action, ...res };
    }

    case 'SelectRow': {
      const rows = page.locator(`${panelSel} .itw-tbl tbody tr.itw-tr`);
      const cnt = await rows.count();
      if (cnt > 0) {
        const idx = Math.min(action.rowIdx, cnt - 1);
        await rows.nth(idx).click();
        stats.rowSelections += 1;
      }
      return action;
    }

    case 'CycleColumnSort': {
      const th = page.locator(`${panelSel} th[data-watch-sort="${action.colId}"]`);
      if (await th.count() > 0) {
        await th.first().click();
        stats.sortTransitions += 1;
      }
      return action;
    }

    case 'SearchFilterEmpty':
    case 'SearchFilterMatch': {
      const input = page.locator(`${panelSel} input.itw-tb-search`);
      await input.fill(action.query);
      return action;
    }

    case 'SearchFilterClear': {
      const input = page.locator(`${panelSel} input.itw-tb-search`);
      await input.fill('');
      return action;
    }

    case 'ToggleDrawer': {
      const btn = page.locator(`${panelSel} [data-watch-drawer="${action.drawer}"]`);
      if (await btn.count() > 0) {
        await btn.first().click();
        stats.drawerToggles += 1;
      }
      return action;
    }

    case 'DragSplitter': {
      await page.evaluate(({ pSel, pct }) => {
        const panel = document.querySelector(pSel);
        const sp = panel?.querySelector('.itw-splitter');
        const stage = panel?.querySelector('.itw-stage');
        if (!sp || !stage) return;
        const rc = stage.getBoundingClientRect();
        const startX = rc.left + rc.width * 0.45;
        const endX = rc.left + (rc.width * pct) / 100;
        const y = rc.top + 40;
        sp.dispatchEvent(new PointerEvent('pointerdown', { bubbles: true, button: 0, pointerId: 1, clientX: startX, clientY: y }));
        sp.dispatchEvent(new PointerEvent('pointermove', { bubbles: true, button: 0, pointerId: 1, clientX: endX, clientY: y }));
        sp.dispatchEvent(new PointerEvent('pointerup', { bubbles: true, button: 0, pointerId: 1, clientX: endX, clientY: y }));
      }, { pSel: panelSel, pct: action.targetPct });
      return action;
    }

    case 'ToggleCompact': {
      const btn = page.locator(`${panelSel} .itw-compact-btn`);
      if (await btn.count() > 0 && await btn.first().isVisible()) await btn.first().click();
      return action;
    }

    case 'SwitchGroup': {
      const drawerHidden = await page.evaluate((pSel) => Boolean(
        document.querySelector(`${pSel} .itw-drawer`)?.hidden,
      ), panelSel);
      if (drawerHidden) await page.locator(`${panelSel} .itw-grp-trigger`).click();
      const targetBtn = page.locator(`${panelSel} .itw-drawer [data-watch-grp="${action.groupId}"]`);
      if (await targetBtn.count() > 0) {
        await targetBtn.first().click();
        await waitWatchSettled(page);
        stats.groupSwitches += 1;
      } else {
        await page.locator(`${panelSel} .itw-grp-trigger`).click();
      }
      return action;
    }

    case 'InjectEmptyPreviewData': {
      const rows = page.locator(`${panelSel} .itw-tbl tbody tr.itw-tr`);
      const cnt = await rows.count();
      if (cnt >= 2) {
        const targetIdx = cnt - 1 - (stats.emptyPreviewVisited % Math.min(cnt, 10));
        const targetCode = ((await rows.nth(targetIdx).getAttribute('data-code')) || '').trim().toUpperCase();
        if (targetCode) {
          const beforeHits = guardState.emptyIntradayInjectedCount;
          guardState.forceEmptyIntradayCode = targetCode;
          await rows.nth(targetIdx).click();
          await page.waitForFunction((pSel) => {
            const emp = document.querySelector(`${pSel} .itw-emp-intra`);
            const txt = (emp?.textContent || '').trim();
            return Boolean(emp && !emp.hidden && !txt.startsWith('加载'));
          }, panelSel, { timeout: 10000 }).catch(() => {});
          guardState.forceEmptyIntradayCode = '';
          if (guardState.emptyIntradayInjectedCount > beforeHits) {
            guardState.intraEmptyForcedNow = true;
            stats.emptyPreviewVisited += 1;
          }
        }
      }
      return action;
    }

    case 'ReloadAndReenterWatch': {
      await page.reload({ waitUntil: 'domcontentloaded' });
      await activateWatchTab(page);
      stats.reloadRoundtrips += 1;
      return action;
    }

    default:
      return { type: 'Wait' };
  }
}

async function applyOptionalFaultInjection(page, faultKind) {
  const panelSel = '.card-host[data-card-key="intraday::intraday.main"]:not([hidden]) .it-wb-panel[data-wb-panel="watch"]:not([hidden])';
  if (faultKind === 'drop-code') {
    await page.evaluate((pSel) => {
      document.querySelector(`${pSel} .itw-tbl tbody tr.itw-tr`)?.remove();
    }, panelSel);
  } else if (faultKind === 'revert-order') {
    await page.evaluate((pSel) => {
      const tbody = document.querySelector(`${pSel} .itw-tbl tbody`);
      const rows = tbody ? Array.from(tbody.querySelectorAll('tr.itw-tr')) : [];
      if (rows.length >= 2) tbody.insertBefore(rows[1], rows[0]);
    }, panelSel);
  } else if (faultKind === 'nan-cell') {
    await page.evaluate((pSel) => {
      const cell = document.querySelector(`${pSel} .itw-tbl tbody tr.itw-tr td:last-child`);
      if (cell) cell.textContent = 'NaN%';
    }, panelSel);
  } else if (faultKind === 'dup-select') {
    await page.evaluate((pSel) => {
      const rows = document.querySelectorAll(`${pSel} .itw-tbl tbody tr.itw-tr`);
      if (rows.length >= 2) {
        rows[0].classList.add('is-sel');
        rows[1].classList.add('is-sel');
      }
    }, panelSel);
  }
}

async function captureStepSnapshot(page, guardState, uncaughtExceptions, unhandledRejections, lastAction) {
  const fnSource = extractWatchSnapshotInBrowser.toString();
  const watchSnapshot = await page.evaluate(({ src, meta }) => {
    const fn = new Function(`return (${src});`)();
    return fn(document, window, meta);
  }, {
    src: fnSource,
    meta: {
      http5xxCount: guardState.server5xx.length,
      intraEmptyForced: Boolean(guardState.intraEmptyForcedNow),
      lastAction,
    },
  });

  const cells = captureCellsFromState({
    watchSnapshot,
    uncaughtExceptions: uncaughtExceptions.slice(),
    unhandledRejections: unhandledRejections.slice(),
  });
  return { step: 0, timestamp: new Date().toISOString(), action: lastAction, cells, watchSnapshot };
}

function buildGuidedAction(step, latestSnap, stats) {
  // 确定性骨架锚点步 + 其余步数完全交由 Bombadil pilotActions 加权随机采样，兼顾探索广度与非空洞边界覆盖
  if (step === 1) return { type: 'ActivateWatchTab' };
  if (step === 3 && latestSnap.rowCount >= 3) return { type: 'DragRowReorder', fromIdx: 0, toIdx: 2, placeAfter: true };
  if (step === 6) return { type: 'DragSplitter', targetPct: 9 };
  if (step === 7) return { type: 'DragSplitter', targetPct: 88 };
  if (step === 8) return { type: 'DragSplitter', targetPct: 45 };
  if (step === 11) return { type: 'SearchFilterEmpty', query: '__BOMBADIL_EMPTY_999999__' };
  if (step === 12) return { type: 'SearchFilterClear' };
  if (step === 15) return { type: 'InjectEmptyPreviewData' };
  if (step === 18 && latestSnap.sortableCols?.length) return { type: 'CycleColumnSort', colId: latestSnap.sortableCols[0] };
  if (step === 19 && latestSnap.rowCount >= 3) return { type: 'DragRowReorder', fromIdx: 1, toIdx: 0, placeAfter: false };
  if (step === 24 && stats.reloadRoundtrips === 0) return { type: 'ReloadAndReenterWatch' };
  if (step >= MAX_STEPS - 6 && latestSnap.colSorted && latestSnap.activeSortCol) {
    return { type: 'CycleColumnSort', colId: latestSnap.activeSortCol };
  }
  if (step === MAX_STEPS - 3 && latestSnap.hasSearch) return { type: 'SearchFilterClear' };
  if (step === MAX_STEPS - 2 && stats.emptySearchStatesVisited < 2) return { type: 'SearchFilterEmpty', query: '__BOMBADIL_FINAL_EMPTY__' };
  if (step === MAX_STEPS - 1 && latestSnap.hasSearch) return { type: 'SearchFilterClear' };
  return null;
}

async function main() {
  prepareArtifactsDir(SHOTS_DIR, RUN_ID, BASE_URL);
  const startedMs = Date.now();
  const rng = mulberry32(SEED);
  const trace = [];
  const shots = [];
  const uncaughtExceptions = [];
  const unhandledRejections = [];
  const guardState = {
    reorderByGroup: new Map(),
    reorders: [],
    stubbedBackgroundPosts: 0,
    unexpectedWrites: [],
    forbiddenPluginHits: [],
    routeErrors: [],
    server5xx: [],
    forceEmptyIntradayCode: '',
    emptyIntradayInjectedCount: 0,
    intraEmptyForcedNow: false,
  };
  const stats = {
    stepsExecuted: 0,
    dragReordersExecuted: 0,
    rowSelections: 0,
    sortTransitions: 0,
    emptySearchStatesVisited: 0,
    matchSearchStatesVisited: 0,
    emptyPreviewVisited: 0,
    drawerToggles: 0,
    splitterClampsTested: 0,
    groupSwitches: 0,
    reloadRoundtrips: 0,
    savedOrderActiveSteps: 0,
  };
  let faultInjected = false;
  let browser = null;

  try {
    const doctor = await preflightDoctor(BASE_URL, ['intraday', 'watchlist', 'kline']);
    const pw = loadPlaywright();
    browser = await pw.chromium.launch({ headless: true, executablePath: resolveChromiumExecutable() });
    const context = await browser.newContext({ viewport: { width: 1920, height: 1080 }, deviceScaleFactor: 2 });
    await context.addInitScript(() => {
      window.__bombadilRejections = [];
      window.addEventListener('unhandledrejection', (ev) => {
        window.__bombadilRejections.push(String(ev?.reason?.message || ev?.reason || 'unhandledrejection'));
      });
    });
    await installWatchSandboxGuard(context, guardState);

    const page = await context.newPage();
    page.on('pageerror', (err) => uncaughtExceptions.push(err?.message || String(err)));
    page.on('response', (resp) => {
      if (resp.status() >= 500 && resp.url().startsWith(BASE_ORIGIN)) {
        guardState.server5xx.push(`${resp.status()} ${resp.url()}`);
      }
    });

    await page.goto(`${BASE_URL}/#card=intraday%3A%3Aintraday.main`, { waitUntil: 'domcontentloaded', timeout: 25000 });
    await page.waitForFunction(() => {
      const shield = document.getElementById('stage-shield');
      const host = document.querySelector('.card-host[data-card-key="intraday::intraday.main"]:not([hidden]):not([data-keep-alive="1"])');
      return Boolean((!shield || shield.hidden) && host);
    }, null, { timeout: 20000 });

    const initialStep = await captureStepSnapshot(page, guardState, uncaughtExceptions, unhandledRejections, { type: 'Init' });
    initialStep.step = 0;
    trace.push(initialStep);

    let evalRes = evaluateProperties(WATCH_BOMBADIL_PROPERTIES, trace);
    for (let step = 1; step <= MAX_STEPS && evalRes.ok; step += 1) {
      if (Date.now() - startedMs > TIME_LIMIT_MS) break;

      const latestSnap = trace[trace.length - 1].watchSnapshot;
      const guided = buildGuidedAction(step, latestSnap, stats);
      const chosen = guided || sampleAction(pilotActions, trace, trace.length - 1, rng);
      const executedAction = await executeActionOnPage(page, chosen, guardState, stats);
      stats.stepsExecuted = step;

      const pageRejs = await page.evaluate(() => (Array.isArray(window.__bombadilRejections) ? window.__bombadilRejections.slice() : []));
      unhandledRejections.length = 0;
      unhandledRejections.push(...pageRejs);

      let stepSnap = await captureStepSnapshot(page, guardState, uncaughtExceptions, unhandledRejections, executedAction);
      const sw = stepSnap.watchSnapshot;
      if (executedAction.type === 'DragRowReorder' && latestSnap.codes.join(',') !== sw.codes.join(',')) {
        stats.dragReordersExecuted += 1;
      }
      if (sw.hasSearch && sw.rowCount === 0 && !sw.emptyHidden) stats.emptySearchStatesVisited += 1;
      if (sw.hasSearch && sw.rowCount > 0) stats.matchSearchStatesVisited += 1;
      if (executedAction.type === 'DragSplitter' && sw.splitPct !== null && (Math.abs(sw.splitPct - 18) < 0.1 || Math.abs(sw.splitPct - 72) < 0.1)) {
        stats.splitterClampsTested += 1;
      }
      if (sw.active && !sw.listLoading && !sw.colSorted && sw.hasSavedGroupKey && sw.savedGroupOrder.length > 0) {
        stats.savedOrderActiveSteps += 1;
      }

      if (
        INJECT_FAULT !== 'none' && !faultInjected && step >= 4
        && sw.active && !sw.listLoading && !sw.colSorted && !sw.hasSearch && sw.hasSavedGroupKey && sw.rowCount >= 3
      ) {
        faultInjected = true;
        await applyOptionalFaultInjection(page, INJECT_FAULT);
        stepSnap = await captureStepSnapshot(page, guardState, uncaughtExceptions, unhandledRejections, executedAction);
      }

      stepSnap.step = step;
      trace.push(stepSnap);

      if (step === 1) {
        await page.screenshot({ path: path.join(SHOTS_DIR, '01_watch_loaded.png') });
        shots.push('01_watch_loaded.png');
      } else if (executedAction.type === 'ReloadAndReenterWatch' && !shots.includes('02_watch_drag_persisted.png')) {
        await page.screenshot({ path: path.join(SHOTS_DIR, '02_watch_drag_persisted.png') });
        shots.push('02_watch_drag_persisted.png');
      } else if (executedAction.type === 'SearchFilterEmpty' && !shots.includes('03_watch_empty_degrade.png')) {
        await page.screenshot({ path: path.join(SHOTS_DIR, '03_watch_empty_degrade.png') });
        shots.push('03_watch_empty_degrade.png');
      }

      evalRes = evaluateProperties(WATCH_BOMBADIL_PROPERTIES, trace);
    }

    const compactTrace = trace.map((t) => ({
      step: t.step, timestamp: t.timestamp, action: t.action, active: t.watchSnapshot.active,
      curGroupId: t.watchSnapshot.curGroupId, rowCount: t.watchSnapshot.rowCount,
      selectedCode: t.watchSnapshot.selectedCode, previewCode: t.watchSnapshot.previewCode,
      colSorted: t.watchSnapshot.colSorted, hasSearch: t.watchSnapshot.hasSearch, splitPct: t.watchSnapshot.splitPct,
      top5Codes: t.watchSnapshot.codes.slice(0, 5), top5SavedOrder: t.watchSnapshot.savedGroupOrder.slice(0, 5),
    }));
    fs.writeFileSync(path.join(SHOTS_DIR, 'trace.json'), JSON.stringify(compactTrace, null, 2) + '\n', 'utf8');

    if (!evalRes.ok) {
      await page.screenshot({ path: path.join(SHOTS_DIR, '09_violation.png') }).catch(() => {});
      shots.push('09_violation.png');
      await context.close(); await browser.close(); browser = null;
      writeSummaryAtomic(SHOTS_DIR, {
        ok: false, status: 'property_violation', exitCode: 2, runId: RUN_ID, seed: SEED, injectFault: INJECT_FAULT,
        elapsedMs: Date.now() - startedMs, stats, violations: evalRes.violations, screenshots: shots,
      }, RUN_ID);
      console.error(JSON.stringify({ ok: false, exitCode: 2, violations: evalRes.violations }, null, 2));
      process.exit(2);
    }

    await context.close();
    await browser.close();
    browser = null;

    assert.equal(INJECT_FAULT, 'none', `注入了故障 ${INJECT_FAULT} 但未触发任何属性违例（退出码 2 负控失灵）`);
    assert.deepEqual(guardState.forbiddenPluginHits, [], `触碰了禁入插件: ${guardState.forbiddenPluginHits.join('; ')}`);
    assert.deepEqual(guardState.unexpectedWrites, [], `检测到非预期写穿透: ${JSON.stringify(guardState.unexpectedWrites)}`);
    assert.deepEqual(guardState.routeErrors, [], `路由守卫异常: ${guardState.routeErrors.join('; ')}`);
    assert.ok(stats.dragReordersExecuted >= 3, `行拖拽真实换序次数不足（防空洞绿灯）: ${stats.dragReordersExecuted}`);
    assert.ok(stats.savedOrderActiveSteps >= 20, `顺序不变量生效步数不足: ${stats.savedOrderActiveSteps}`);
    assert.ok(stats.emptySearchStatesVisited >= 2, `空筛选 0 行状态覆盖不足: ${stats.emptySearchStatesVisited}`);
    assert.ok(stats.emptyPreviewVisited >= 1, `空分时预览降级覆盖不足: ${stats.emptyPreviewVisited}`);
    assert.ok(stats.splitterClampsTested >= 2, `分栏越界夹紧覆盖不足: ${stats.splitterClampsTested}`);
    assert.ok(stats.reloadRoundtrips >= 1, `reload 持久化回放覆盖不足: ${stats.reloadRoundtrips}`);

    const summary = {
      ok: true, status: 'passed', exitCode: 0, runId: RUN_ID, seed: SEED, maxSteps: MAX_STEPS,
      elapsedMs: Date.now() - startedMs, doctor, propertiesChecked: Object.keys(WATCH_BOMBADIL_PROPERTIES), stats,
      writeAudit: {
        reordersIntercepted: guardState.reorders.length,
        stubbedBackgroundPosts: guardState.stubbedBackgroundPosts,
        unexpectedWrites: guardState.unexpectedWrites,
      },
      screenshots: shots,
    };
    writeSummaryAtomic(SHOTS_DIR, summary, RUN_ID);
    console.log(JSON.stringify({ ok: true, runId: RUN_ID, elapsedMs: summary.elapsedMs, stats, shots }, null, 2));
  } catch (err) {
    if (browser) await browser.close().catch(() => {});
    writeSummaryBestEffort(SHOTS_DIR, {
      ok: false, status: 'error', exitCode: 1, runId: RUN_ID, seed: SEED,
      elapsedMs: Date.now() - startedMs, error: err?.stack || err?.message || String(err), stats, screenshots: shots,
    });
    console.error(err);
    process.exit(1);
  }
}

main();
