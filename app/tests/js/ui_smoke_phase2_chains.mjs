// panel-v2 UI 验收体系二期 · 板块 / 因子 / 账户工作台子链路真浏览器断言模块（<= 600 行）
import assert from 'node:assert/strict';
import crypto from 'node:crypto';
import fs from 'node:fs';
import path from 'node:path';

import { resolvePanelOutDir } from './ui_smoke_phase2_guard.mjs';

export function snapshotTrialsFile() {
  const trialsFile = path.join(resolvePanelOutDir(), 'factor', 'workbench_trials.json');
  if (!fs.existsSync(trialsFile)) return { path: trialsFile, exists: false, sha256: '', nTrials: null };
  const raw = fs.readFileSync(trialsFile, 'utf8');
  const sha256 = crypto.createHash('sha256').update(raw, 'utf8').digest('hex');
  let nTrials = null;
  try { nTrials = JSON.parse(raw)?.n_trials ?? null; } catch { nTrials = null; }
  return { path: trialsFile, exists: true, sha256, nTrials };
}

export function hostSel(cardKey) {
  return `.card-host[data-card-key="${cardKey}"]:not([hidden]):not([data-keep-alive="1"])`;
}

export async function selectRailCard(page, cardKey) {
  assert.ok(!cardKey.startsWith('concept::') && !cardKey.startsWith('event::'), `禁止访问模块: ${cardKey}`);
  const btn = page.locator(`:is(#rail-tabs,#rail-util-tabs) .rail-btn[data-card-key="${cardKey}"]`);
  await btn.waitFor({ state: 'visible', timeout: 15000 });
  await btn.click();
  await page.waitForFunction((ck) => {
    const shield = document.getElementById('stage-shield');
    const host = document.querySelector(`.card-host[data-card-key="${ck}"]:not([hidden]):not([data-keep-alive="1"])`);
    return Boolean((!shield || shield.hidden) && host);
  }, cardKey, { timeout: 20000 });
}

export async function runSectorChain(page, shotsDir, shots) {
  const sectorApiStatuses = new Map();
  const onSectorResp = async (resp) => {
    const u = resp.url();
    for (const key of ['/api/p/sector/mainline', '/api/p/sector/board_flow', '/api/p/sector/migration_panel']) {
      if (u.includes(key)) {
        let bodyOk = resp.status() === 200;
        if (bodyOk) {
          try {
            const j = await resp.json();
            bodyOk = j?.ok !== false;
          } catch {
            bodyOk = false;
          }
        }
        sectorApiStatuses.set(key, { status: resp.status(), bodyOk });
      }
    }
  };
  page.on('response', onSectorResp);

  try {
    await selectRailCard(page, 'sector::sector.board');
    const secHost = hostSel('sector::sector.board');

    await page.waitForFunction((hSel) => {
      const card = document.querySelector(`${hSel} .sector-card`);
      const meta = card?.querySelector(':scope > .meta');
      const stage = card?.querySelector('.sec-stage');
      const pool = card?.querySelector('.ml-pool');
      return Boolean(card && meta && meta.hidden && stage && !stage.classList.contains('is-loading') && pool);
    }, secHost, { timeout: 25000 });

    assert.equal(sectorApiStatuses.get('/api/p/sector/mainline')?.status, 200, 'sector /mainline 未返回 HTTP 200');
    assert.equal(sectorApiStatuses.get('/api/p/sector/mainline')?.bodyOk, true, 'sector /mainline 业务响应异常');

    const mlSnap = await page.evaluate((hSel) => {
      const card = document.querySelector(`${hSel} .sector-card`);
      return {
        hasV3Tag: Boolean(card?.querySelector('.ml-v3-tag')),
        themeCards: card?.querySelectorAll('.ml-th-card[data-theme-id]').length || 0,
        itemCards: card?.querySelectorAll('.ml-item[data-code]').length || 0,
        hasBearEmpty: Boolean(card?.querySelector('.ml-bear-empty, .ml-pool > .rb-empty')),
        ctrlsHiddenInMainline: Boolean(card?.querySelector('.sec-board-ctrls')?.hidden),
      };
    }, secHost);
    assert.equal(mlSnap.hasV3Tag, true, '板块主线雷达缺少 .ml-v3-tag（疑似发生 v3 静默回落）');
    assert.ok(
      mlSnap.themeCards > 0 || mlSnap.itemCards > 0 || mlSnap.hasBearEmpty,
      '板块主线雷达未渲染赛道卡、板块卡或明确空态',
    );
    assert.equal(mlSnap.ctrlsHiddenInMainline, true, 'mainline 视图下 .sec-board-ctrls 应隐藏');

    const valBtn = page.locator(`${secHost} [data-sec-validity-btn="1"]`);
    assert.ok(await valBtn.count() > 0, '缺少近 60 日效度抽屉按钮');
    await valBtn.click();
    await page.waitForFunction((hSel) => {
      const drw = document.querySelector(`${hSel} [data-sec-validity-drawer="1"]`);
      return Boolean(drw && !drw.hidden);
    }, secHost, { timeout: 10000 });
    await valBtn.click();
    await page.waitForFunction((hSel) => {
      const drw = document.querySelector(`${hSel} [data-sec-validity-drawer="1"]`);
      return Boolean(!drw || drw.hidden);
    }, secHost, { timeout: 10000 });

    await page.screenshot({ path: path.join(shotsDir, '02_sector_mainline.png'), fullPage: false });
    shots.push('02_sector_mainline.png');

    // 分位迁移 4x4 矩阵：精确点击 (0,0) 格验证该格 .is-on，点击重置后验证全部 .is-on 清零
    await page.locator(`${secHost} .sec-top-l .seg`).first().getByRole('tab', { name: '分位迁移', exact: true }).click();
    await page.waitForFunction((hSel) => {
      const card = document.querySelector(`${hSel} .sector-card`);
      const meta = card?.querySelector(':scope > .meta');
      const stage = card?.querySelector('.sec-stage');
      const cells = card?.querySelectorAll('[data-mig-matrix="1"] .mig-mat-cell[data-mat-r][data-mat-c]');
      return Boolean(meta?.hidden && stage && !stage.classList.contains('is-loading') && cells?.length === 16);
    }, secHost, { timeout: 20000 });
    assert.equal(sectorApiStatuses.get('/api/p/sector/migration_panel')?.status, 200, 'sector /migration_panel 未返回 HTTP 200');

    const targetCell = page.locator(`${secHost} [data-mig-matrix="1"] .mig-mat-cell[data-mat-r="0"][data-mat-c="0"]`);
    await targetCell.click();
    await page.waitForFunction((hSel) => Boolean(
      document.querySelector(`${hSel} [data-mig-matrix="1"] .mig-mat-cell[data-mat-r="0"][data-mat-c="0"].is-on`),
    ), secHost, { timeout: 10000 });
    const migReset = page.locator(`${secHost} .sec-qbtn.is-reset`);
    await migReset.first().waitFor({ state: 'visible', timeout: 10000 });
    await migReset.first().click();
    await page.waitForFunction((hSel) => (
      document.querySelectorAll(`${hSel} [data-mig-matrix="1"] .mig-mat-cell.is-on`).length === 0
    ), secHost, { timeout: 10000 });

    // 全量排行 -> 全量宽表工作台 -> 双击排序表头校验方向箭头翻转 -> 搜索收窄与重置
    await page.locator(`${secHost} .sec-top-l .seg`).first().getByRole('tab', { name: '全量排行', exact: true }).click();
    await page.waitForFunction((hSel) => {
      const card = document.querySelector(`${hSel} .sector-card`);
      const ctrls = card?.querySelector('.sec-board-ctrls');
      const stage = card?.querySelector('.sec-stage');
      return Boolean(ctrls && !ctrls.hidden && stage && !stage.classList.contains('is-loading'));
    }, secHost, { timeout: 20000 });
    assert.equal(sectorApiStatuses.get('/api/p/sector/board_flow')?.status, 200, 'sector /board_flow 未返回 HTTP 200');

    await page.locator(`${secHost} .st-seg`).getByRole('tab', { name: '全量宽表工作台', exact: true }).click();
    await page.waitForFunction((hSel) => (
      document.querySelectorAll(`${hSel} [data-rk-workbench="1"] table.rk-tbl tbody tr.rk-row[data-code]`).length > 0
    ), secHost, { timeout: 15000 });

    const rkInit = await page.evaluate((hSel) => {
      const rows = Array.from(document.querySelectorAll(`${hSel} [data-rk-workbench="1"] tr.rk-row[data-code]`));
      const sampleName = (rows[0]?.getAttribute('data-name') || '').trim().slice(0, 2);
      return { count: rows.length, sampleName };
    }, secHost);
    assert.ok(rkInit.count > 1 && rkInit.sampleName.length > 0, '板块全量宽表初始行数或名称异常');

    const sortTh = page.locator(`${secHost} [data-rk-workbench="1"] th[data-rk-sort="real_pct"]`);
    await sortTh.click();
    const firstSortText = await page.evaluate((hSel) => (
      document.querySelector(`${hSel} [data-rk-workbench="1"] th[data-rk-sort="real_pct"].is-on`)?.textContent || ''
    ), secHost);
    assert.ok(firstSortText.includes('▴') || firstSortText.includes('▾'), '宽表点击 real_pct 后未出现排序方向箭头');
    await sortTh.click();
    await page.waitForFunction(([hSel, prevTxt]) => {
      const cur = document.querySelector(`${hSel} [data-rk-workbench="1"] th[data-rk-sort="real_pct"].is-on`)?.textContent || '';
      return Boolean(cur && cur !== prevTxt);
    }, [secHost, firstSortText], { timeout: 10000 });

    const searchIn = page.locator(`${secHost} input[data-rk-search="1"]`);
    await searchIn.fill(rkInit.sampleName);
    await page.waitForFunction(([hSel, initCnt]) => {
      const n = document.querySelectorAll(`${hSel} [data-rk-workbench="1"] tr.rk-row[data-code]`).length;
      return n >= 1 && n < initCnt;
    }, [secHost, rkInit.count], { timeout: 10000 });
    await page.locator(`${secHost} [data-rk-reset="1"]`).click();
    await page.waitForFunction(([hSel, initCnt]) => (
      document.querySelectorAll(`${hSel} [data-rk-workbench="1"] tr.rk-row[data-code]`).length === initCnt
    ), [secHost, rkInit.count], { timeout: 10000 });

    await page.screenshot({ path: path.join(shotsDir, '03_sector_ranking_workbench.png'), fullPage: false });
    shots.push('03_sector_ranking_workbench.png');

    // 在非默认脏状态（全量排行 + 宽表 + 三级 + 5天 + 搜索词非空）直接 reload，验证全维度确定性复位
    await page.locator(`${secHost} .sec-top-l .seg`).nth(1).getByRole('tab', { name: '三级', exact: true }).click();
    await page.locator(`${secHost} .sec-board-ctrls .seg`).getByRole('tab', { name: '5天', exact: true }).click();
    await searchIn.fill(rkInit.sampleName);
    await page.reload({ waitUntil: 'domcontentloaded' });

    await page.waitForFunction((hSel) => {
      const card = document.querySelector(`${hSel} .sector-card`);
      const meta = card?.querySelector(':scope > .meta');
      const stage = card?.querySelector('.sec-stage');
      const activeTabs = Array.from(card?.querySelectorAll('.seg .seg-btn.active') || []).map((b) => b.textContent.trim());
      const rkVal = card?.querySelector('input[data-rk-search="1"]')?.value ?? '';
      return Boolean(
        meta?.hidden && stage && !stage.classList.contains('is-loading')
        && activeTabs.includes('主线雷达') && activeTabs.includes('二级') && activeTabs.includes('3天')
        && rkVal === '',
      );
    }, secHost, { timeout: 25000 });
    return { themeCards: mlSnap.themeCards, rankingRows: rkInit.count };
  } finally {
    page.off('response', onSectorResp);
  }
}

export async function runFactorChain(page, gs, shotsDir, shots) {
  const trialsBefore = snapshotTrialsFile();
  assert.equal(trialsBefore.exists, true, `未找到实盘 trials 计数文件以做零写穿比对: ${trialsBefore.path}`);

  await selectRailCard(page, 'factor::factor.main');
  const fwHost = hostSel('factor::factor.main');

  const waitFactorReady = () => page.waitForFunction((hSel) => {
    const root = document.querySelector(`${hSel} .fw-root`);
    const info = root?.querySelector('.fw-top-r .fw-pill-info')?.textContent || '';
    const syncBtn = root?.querySelector('[data-fw-act="refresh-cube"]');
    const fids = root?.querySelectorAll('[data-fw-fid]');
    return Boolean(
      root && fids && fids.length >= 30 && /截止\s*\d{4}-\d{2}-\d{2}/.test(info)
      && syncBtn && !syncBtn.disabled && !syncBtn.textContent.includes('同步中'),
    );
  }, fwHost, { timeout: 25000 });
  await waitFactorReady();

  // 按当前展开态打开大盘闸门抽屉，断言 aria-expanded 变为 true 且首个闸门节点真实可见
  const gateWasOpen = await page.evaluate((hSel) => (
    document.querySelector(`${hSel} [data-fw-tier="market_gate"]`)?.getAttribute('aria-expanded') === 'true'
  ), fwHost);
  if (!gateWasOpen) {
    await page.locator(`${fwHost} [data-fw-tier="market_gate"]`).click();
  }
  await page.waitForFunction((hSel) => {
    const hd = document.querySelector(`${hSel} [data-fw-tier="market_gate"]`);
    const g = document.querySelector(`${hSel} [data-fw-gate]`);
    const rc = g?.getBoundingClientRect();
    return Boolean(hd?.getAttribute('aria-expanded') === 'true' && rc && rc.width > 20 && rc.height > 14);
  }, fwHost, { timeout: 10000 });

  const initialExitDisabled = await page.evaluate((hSel) => Boolean(
    document.querySelector(`${hSel} [data-fw-shelf="exit-rule"]`)?.classList.contains('is-disabled'),
  ), fwHost);
  assert.equal(initialExitDisabled, true, 'universe_default 下 [data-fw-shelf="exit-rule"] 应带 .is-disabled');

  const clearBtn = page.locator(`${fwHost} [data-fw-act="clear-basket"]`);
  if (await clearBtn.count() > 0 && !(await clearBtn.isDisabled())) {
    await clearBtn.click();
    await page.waitForFunction((hSel) => (
      document.querySelectorAll(`${hSel} [data-fw-panel="receipt"] [data-fw-rm]`).length === 0
    ), fwHost, { timeout: 10000 });
  }

  const twoFids = await page.evaluate((hSel) => (
    Array.from(document.querySelectorAll(`${hSel} .fw-ing[data-fw-fid]:not(.is-locked)`))
      .slice(0, 2)
      .map((b) => b.getAttribute('data-fw-fid'))
      .filter(Boolean)
  ), fwHost);
  assert.equal(twoFids.length, 2, '已解锁因子数量不足 2 个');
  for (const fid of twoFids) {
    await page.locator(`${fwHost} .fw-ing[data-fw-fid="${fid}"]`).click();
    await page.waitForFunction(([hSel, id]) => Boolean(
      document.querySelector(`${hSel} .fw-ing[data-fw-fid="${id}"].is-sel`)
      && document.querySelector(`${hSel} [data-fw-panel="receipt"] [data-fw-rm="${id}"]`),
    ), [fwHost, fid], { timeout: 10000 });
  }

  gs.allowFactorCookOnce = true;
  await page.locator(`${fwHost} [data-fw-act="cook-now"]`).click();
  await page.waitForFunction((hSel) => {
    const dishes = document.querySelectorAll(`${hSel} .fw-dish[data-fw-dish]`);
    const stamps = document.querySelectorAll(`${hSel} .fw-dish .fw-stamp[data-grade]`);
    const cta = document.querySelector(`${hSel} [data-fw-act="cook-now"]`);
    return Boolean(dishes.length === 3 && stamps.length === 3 && cta && !cta.disabled && !cta.classList.contains('is-dirty'));
  }, fwHost, { timeout: 15000 });
  assert.equal(gs.factorCookPayloads.length, 1, '未捕获到 POST /api/p/factor/cook 载荷');
  assert.deepEqual(gs.factorCookPayloads[0]?.factors, twoFids, 'factor cook 提交因子列表与勾选不一致');

  await page.screenshot({ path: path.join(shotsDir, '06_factor_workbench.png'), fullPage: false });
  shots.push('06_factor_workbench.png');

  const thirdFid = await page.evaluate(([hSel, picked]) => {
    const set = new Set(picked);
    const btn = Array.from(document.querySelectorAll(`${hSel} .fw-ing[data-fw-fid]:not(.is-locked)`))
      .find((b) => !set.has(b.getAttribute('data-fw-fid')));
    return btn?.getAttribute('data-fw-fid') || '';
  }, [fwHost, twoFids]);
  assert.ok(thirdFid, '未找到第 3 个可勾选因子');
  await page.locator(`${fwHost} .fw-ing[data-fw-fid="${thirdFid}"]`).click();
  await page.waitForFunction((hSel) => Boolean(
    document.querySelector(`${hSel} [data-fw-act="cook-now"]`)?.classList.contains('is-dirty'),
  ), fwHost, { timeout: 10000 });

  const nonDefaultBase = await page.evaluate((hSel) => {
    const btn = Array.from(document.querySelectorAll(`${hSel} .fw-pb-cap[data-fw-base-pick]`))
      .find((b) => {
        const v = b.getAttribute('data-fw-base-pick') || '';
        return v && v !== 'universe_default' && v !== 'ext:custom_paste';
      });
    return btn?.getAttribute('data-fw-base-pick') || '';
  }, fwHost);
  assert.ok(nonDefaultBase, '未找到非默认底盘战法胶囊');
  await page.locator(`${fwHost} .fw-pb-cap[data-fw-base-pick="${nonDefaultBase}"]`).click();
  await page.waitForFunction((hSel) => {
    const reactBtn = document.querySelector(`${hSel} [data-fw-act="react-now"]`);
    const exitShelf = document.querySelector(`${hSel} [data-fw-shelf="exit-rule"]`);
    return Boolean(reactBtn && exitShelf && !exitShelf.classList.contains('is-disabled'));
  }, fwHost, { timeout: 10000 });

  // 写守卫负向金丝雀：精确绑定 URL 校验客户端阻断（连带验证 H1 大写/非1 refresh 参数亦被拦截）
  gs.expectCanaryBlockPath = '/api/p/factor/fpacks';
  const blockedOk = await page.evaluate(async () => {
    let postBlocked = false;
    let refreshBlocked = false;
    try {
      await fetch('/api/p/factor/fpacks', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: '{}' });
    } catch { postBlocked = true; }
    try {
      await fetch('/api/p/factor/catalog?refresh=True');
    } catch { refreshBlocked = true; }
    return postBlocked && refreshBlocked;
  });
  assert.equal(blockedOk, true, '未授权写请求或 refresh=True 未被路由守卫阻断');
  assert.equal(gs.canaryBlockedWrites[0]?.pathname, '/api/p/factor/fpacks', '写守卫金丝雀捕获路径不匹配');
  const refreshCanaryIdx = gs.unexpectedWrites.findIndex((x) => x.reason === 'expensive_refresh_query' && x.pathname.includes('refresh=True'));
  assert.ok(refreshCanaryIdx >= 0, '路由守卫未记录 refresh=True 拦截');
  gs.unexpectedWrites.splice(refreshCanaryIdx, 1);

  // 停留在非默认模式（arena + 已改底盘 + 已选自定义因子）直接 reload，验证真实复位到 fast + universe_default
  for (const mode of ['fpacks', 'pets', 'arena']) {
    await page.locator(`${fwHost} .fw-mode-btn[data-fw-mode="${mode}"]`).click();
    await page.waitForFunction(([hSel, m]) => {
      const btn = document.querySelector(`${hSel} .fw-mode-btn[data-fw-mode="${m}"]`);
      if (!btn || !btn.classList.contains('is-on') || btn.getAttribute('aria-selected') !== 'true') return false;
      return m !== 'arena' || Boolean(document.querySelector(`${hSel} [data-fw-act="run-arena"]`));
    }, [fwHost, mode], { timeout: 10000 });
  }

  await page.reload({ waitUntil: 'domcontentloaded' });
  await waitFactorReady();
  const factorResetSnap = await page.evaluate((hSel) => ({
    fastOn: Boolean(document.querySelector(`${hSel} .fw-mode-btn[data-fw-mode="fast"].is-on`)),
    defaultBaseOn: Boolean(document.querySelector(`${hSel} .fw-pb-cap[data-fw-base-pick="universe_default"].is-on`)),
    exitDisabled: Boolean(document.querySelector(`${hSel} [data-fw-shelf="exit-rule"].is-disabled`)),
    cookDirtyInit: Boolean(document.querySelector(`${hSel} [data-fw-act="cook-now"].is-dirty`)),
  }), fwHost);
  assert.deepEqual(factorResetSnap, {
    fastOn: true,
    defaultBaseOn: true,
    exitDisabled: true,
    cookDirtyInit: true,
  }, `factor 从 arena 非默认态 reload 后未完全复位: ${JSON.stringify(factorResetSnap)}`);

  const trialsAfter = snapshotTrialsFile();
  assert.equal(trialsAfter.sha256, trialsBefore.sha256, 'workbench_trials.json SHA256 发生变化（违反零写穿红线）');
  return { cookedFactors: twoFids, baseSwitched: nonDefaultBase, trialsUnchanged: trialsBefore.nTrials };
}

export async function runDashboardChain(page, gs, shotsDir, shots) {
  await selectRailCard(page, 'dashboard::dashboard.main');
  const dbHost = hostSel('dashboard::dashboard.main');

  const waitDashboardReady = () => page.waitForFunction((hSel) => {
    const root = document.querySelector(`${hSel} .db-root`);
    const st = root?.querySelector('.db-status');
    const gates = root?.querySelectorAll('.gate-lamp[data-gate-key]');
    const kpis = root?.querySelectorAll('.lg-kpis .lg-sum .kpi');
    return Boolean(
      st && !st.classList.contains('is-err') && st.textContent.includes('模拟盘账本')
      && gates?.length === 3 && kpis?.length === 6,
    );
  }, dbHost, { timeout: 20000 });
  await waitDashboardReady();

  for (const tab of ['active', 'history', 'positions', 'history']) {
    await page.locator(`${dbHost} button.db-tab[data-tab="${tab}"]`).click();
    await page.waitForFunction(([hSel, tk]) => {
      const btn = document.querySelector(`${hSel} button.db-tab[data-tab="${tk}"]`);
      return Boolean(btn?.classList.contains('active') && btn.getAttribute('aria-selected') === 'true');
    }, [dbHost, tab], { timeout: 10000 });
  }
  for (const sub of ['trades', 'orders', 'all', 'orders']) {
    await page.locator(`${dbHost} button.db-seg-btn[data-hist-sub="${sub}"]`).click();
    await page.waitForFunction(([hSel, sk]) => Boolean(
      document.querySelector(`${hSel} button.db-seg-btn[data-hist-sub="${sk}"].active`),
    ), [dbHost, sub], { timeout: 10000 });
  }

  // 等待顶部 sim 扩展插槽异步挂载后验证展开/收起新建实验舱表单（绝不点 confirm-create）
  const simToolbar = `${dbHost} [data-slot="dashboard-toolbar"]:not([hidden])`;
  const simOpenCreateBtn = page.locator(`${simToolbar} [data-ds-act="toggle-create"]`).first();
  await simOpenCreateBtn.waitFor({ state: 'visible', timeout: 15000 });
  await simOpenCreateBtn.click();
  await page.locator(`${simToolbar} [data-ds="cname"]`).waitFor({ state: 'visible', timeout: 10000 });
  await page.locator(`${simToolbar} [data-ds-act="toggle-create"]`).last().click();
  await page.locator(`${simToolbar} [data-ds="cname"]`).waitFor({ state: 'hidden', timeout: 10000 });

  // 停留在 history + orders 脏状态，注入合成活跃委托单后直接 reload -> 验证复位到 positions -> 切 active 精确拦截撤单
  gs.injectDashboardActiveOrder = true;
  gs.expectedDashboardCancelId = 'SYNTH_ORD_001';
  await page.reload({ waitUntil: 'domcontentloaded' });
  await waitDashboardReady();
  const resetToPositions = await page.evaluate((hSel) => Boolean(
    document.querySelector(`${hSel} button.db-tab[data-tab="positions"].active`),
  ), dbHost);
  assert.equal(resetToPositions, true, 'dashboard 从 history 脏态 reload 后未复位到默认 positions 页签');

  await page.locator(`${dbHost} button.db-tab[data-tab="active"]`).click();
  const cancelBtn = page.locator(`${dbHost} button.bk-mini[data-cancel="SYNTH_ORD_001"]`);
  await cancelBtn.waitFor({ state: 'visible', timeout: 10000 });

  await page.screenshot({ path: path.join(shotsDir, '07_dashboard_workbench.png'), fullPage: false });
  shots.push('07_dashboard_workbench.png');

  await cancelBtn.click();
  await page.waitForFunction((hSel) => !document.querySelector(`${hSel} [data-cancel="SYNTH_ORD_001"]`), dbHost, { timeout: 15000 });
  assert.equal(gs.dashboardCanceledOrders.length, 1, '未拦截到合成委托撤单 POST /api/order/cancel');
  assert.equal(gs.dashboardCanceledOrders[0]?.order_id, 'SYNTH_ORD_001', '撤单请求 order_id 不匹配');
  return { canceledOrderId: gs.dashboardCanceledOrders[0].order_id };
}
