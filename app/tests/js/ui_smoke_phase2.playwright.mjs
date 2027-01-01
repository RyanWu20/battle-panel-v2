// panel-v2 UI 验收体系二期 · 高频重交互页真浏览器 Playwright 冒烟入口（<= 600 行）
//
// 铁律：零业务源码改动、零业务数据写穿、禁碰 host.js / concept / event、零硬编码色值。
// 覆盖顶层回归序 04–08 共 5 条核心链路：
//   04. #klineModal.klv2 跨页真工作台（拒绝 :not([hidden]) 恒真假绿、OHLC HUD 真实数据就绪、d/w 周期响应核验、single/split 分屏、右检查器多页签、右键切模板触发 PUT 写拦截与跨 reload 持久化）
//   05. sector::sector.board 板块轮动 v3（核心 API 200 + .ml-v3-tag 防静默降级、mainline / migration 4x4 精确格点选与清零 / table 宽表双向排序与搜索重置、脏态 reload 全维复位、禁跳概念页）
//   06. review::review.main 每日复盘（精排 sidecar 正主核验 + 502 自动回退金丝雀、末章 TOC 真实滚动、原稿切换、板块六格 6 卡与台账展开收起、历史日期响应核验、six 脏态 reload 复位）
//   07. factor::factor.main 量化因子工作台（四层 Bento 闸门可见展开、录制夹具桩接 /cook 核验 3 方案 + dirty 标记 + trials SHA256 零变动、底盘翻转 react-now、refresh=True 拦截、arena 脏态 reload 复位）
//   08. dashboard::dashboard.main 账户工作台（风控三闸门 + 6 张 KPI、三页签与历史子筛选、sim 插槽新建表单开关、history 脏态 reload 复位、mode=paper 合成活跃单注入 + 精确 ID 撤单载荷核验）
//
// 用法：node app/tests/js/ui_smoke_phase2.playwright.mjs [--base http://127.0.0.1:8810] [--shots _vis/ui_smoke_phase2]

import assert from 'node:assert/strict';
import crypto from 'node:crypto';
import path from 'node:path';

import {
  hostSel, runDashboardChain, runFactorChain, runSectorChain, selectRailCard,
} from './ui_smoke_phase2_chains.mjs';
import {
  PANEL_ROOT, argVal, createPhase2GuardState, installPhase2WriteGuard,
  loadPlaywright, preflightDoctor, prepareArtifactsDir, resolveChromiumExecutable,
  writeSummaryAtomic, writeSummaryBestEffort,
} from './ui_smoke_phase2_guard.mjs';

const BASE_URL = argVal('--base', process.env.PANEL_V2_BASE || 'http://127.0.0.1:8810').replace(/\/+$/, '');
const BASE_ORIGIN = new URL(BASE_URL).origin;
const SHOTS_DIR = path.resolve(PANEL_ROOT, argVal('--shots', path.join('_vis', 'ui_smoke_phase2')));
const RUN_ID = `smoke_p2_${Date.now()}_${crypto.randomBytes(3).toString('hex')}`;

async function waitReviewPaperReady(page, rvHost) {
  await page.waitForFunction((hSel) => {
    const root = document.querySelector(`${hSel} #panel-review`);
    if (!root) return false;
    const paperPill = root.querySelector('button.rv-vpill[data-rvview="paper"]');
    const errEl = root.querySelector('.rv-err');
    const noteEl = root.querySelector('.rv-note-line');
    const doc = root.querySelector('.rv-paper .sheet main.doc');
    const rawMd = root.querySelector('.rv-md');
    const guide = root.querySelector('.rv-guide');
    return Boolean(
      paperPill?.classList.contains('active')
      && doc && doc.children.length > 0 && !rawMd && !guide
      && (!errEl || errEl.hidden) && (!noteEl || noteEl.hidden),
    );
  }, rvHost, { timeout: 20000 });
}

async function openKlineFromReviewOrWatchlist(page, rvHost) {
  const visRvKLinks = page.locator(`${rvHost} .k-name[data-open-kline]:visible`);
  if (await visRvKLinks.count() > 0) {
    await visRvKLinks.first().click();
    return 'review';
  }
  await selectRailCard(page, 'watchlist::watchlist.main');
  const wlHost = hostSel('watchlist::watchlist.main');
  const visWlLinks = page.locator(`${wlHost} [data-open-kline]:visible`);
  await visWlLinks.first().waitFor({ state: 'visible', timeout: 15000 });
  await visWlLinks.first().click();
  return 'watchlist';
}

async function waitKlineModalDataReady(page) {
  await page.waitForFunction(() => {
    const m = document.getElementById('klineModal');
    if (!m || !m.classList.contains('klv2') || getComputedStyle(m).display === 'none') return false;
    const code = (m.querySelector('[data-el="codeEl"]')?.textContent || '').trim();
    const pane = m.querySelector('#klv2CandlePane');
    const hud = m.querySelector('[data-el="candleHudLine1"]');
    const hudTxt = (hud && !hud.hidden) ? (hud.textContent || '').trim() : '';
    const hasMainCanvas = pane ? Array.from(pane.querySelectorAll('canvas')).some((cv) => {
      const rc = cv.getBoundingClientRect();
      return rc.width > 300 && rc.height > 150;
    }) : false;
    const prog = m.querySelector('[data-el="prog"]');
    return Boolean(
      code && code !== '—' && pane && !pane.hidden && !pane.classList.contains('is-loading')
      && (!prog || !prog.classList.contains('is-busy'))
      && hasMainCanvas && hudTxt.includes('开') && hudTxt.includes('收'),
    );
  }, null, { timeout: 25000 });
}

async function runReviewAndKlineChain(page, gs, shots) {
  await selectRailCard(page, 'review::review.main');
  const rvHost = hostSel('review::review.main');
  await waitReviewPaperReady(page, rvHost);

  const paperSnap = await page.evaluate((hSel) => {
    const root = document.querySelector(`${hSel} #panel-review`);
    const toc = root?.querySelector('nav.rv-paper-toc');
    const tocBtns = toc && !toc.hidden ? Array.from(toc.querySelectorAll('button.rv-paper-toc-btn[data-rvjump]')) : [];
    const lastBtn = tocBtns[tocBtns.length - 1] || null;
    const lastJump = lastBtn?.getAttribute('data-rvjump') || '';
    const targetSec = lastJump ? root?.querySelector(`[data-rvsec="${lastJump}"]`) : null;
    return {
      hasPaperCss: Boolean(document.getElementById('review-paper-css')?.textContent?.trim()),
      docChildren: root?.querySelector('.rv-paper .sheet main.doc')?.children.length || 0,
      tocCount: tocBtns.length,
      lastJump,
      targetTopBefore: targetSec ? targetSec.getBoundingClientRect().top : null,
    };
  }, rvHost);
  assert.equal(paperSnap.hasPaperCss, true, '复盘精排缺少 #review-paper-css 样式注入');
  assert.ok(paperSnap.docChildren > 0, '复盘精排 main.doc 子节点为空');
  assert.ok(paperSnap.tocCount >= 3 && paperSnap.lastJump, '复盘精排缺少章节快跳按钮');

  await page.locator(`${rvHost} button.rv-paper-toc-btn[data-rvjump="${paperSnap.lastJump}"]`).first().click();
  await page.waitForFunction(([hSel, key, beforeTop]) => {
    const sec = document.querySelector(`${hSel} [data-rvsec="${key}"]`);
    if (!sec) return false;
    return Math.abs(sec.getBoundingClientRect().top - beforeTop) > 20;
  }, [rvHost, paperSnap.lastJump, paperSnap.targetTopBefore], { timeout: 10000 });

  await page.screenshot({ path: path.join(SHOTS_DIR, '04_review_paper.png'), fullPage: false });
  shots.push('04_review_paper.png');

  // --- Chain 04: #klineModal.klv2 跨页真工作台 ---
  gs.allowKlineSettingsPut = true;
  await openKlineFromReviewOrWatchlist(page, rvHost);
  await waitKlineModalDataReady(page);

  const openedSnap = await page.evaluate(() => ({
    code: (document.querySelector('#klineModal [data-el="codeEl"]')?.textContent || '').trim(),
    hiddenAttr: document.getElementById('klineModal')?.hasAttribute('hidden') || false,
    dailyHud: (document.querySelector('#klineModal [data-el="candleHudLine1"]')?.textContent || '').trim(),
  }));
  assert.equal(openedSnap.hiddenAttr, false, '#klineModal 不使用 hidden 属性，必须用 computed display 判显隐');

  // 切周线：精确等待 period=w 网络响应完成（避免误匹配日线 backfill ?period=d&before=...）与周线激活态
  const weeklyRespP = page.waitForResponse((r) => (
    r.url().startsWith(BASE_ORIGIN) && r.status() === 200
    && (r.url().includes('/api/kline') || r.url().includes('/api/p/kline'))
    && r.url().includes('period=w')
  ), { timeout: 15000 });
  await page.locator('#klineModal .klv2-seg-btn[data-period="w"]').click();
  await weeklyRespP;
  await page.waitForFunction(() => {
    const m = document.getElementById('klineModal');
    const wBtn = m?.querySelector('.klv2-seg-btn[data-period="w"]');
    const pane = m?.querySelector('#klv2CandlePane');
    const hud = m?.querySelector('[data-el="candleHudLine1"]');
    const curTxt = (hud && !hud.hidden) ? (hud.textContent || '').trim() : '';
    return Boolean(
      wBtn?.classList.contains('is-on') && pane && !pane.classList.contains('is-loading')
      && curTxt.includes('收'),
    );
  }, null, { timeout: 15000 });

  await page.locator('#klineModal .klv2-seg-btn[data-period="d"]').click();
  await page.waitForFunction(() => {
    const m = document.getElementById('klineModal');
    const dBtn = m?.querySelector('.klv2-seg-btn[data-period="d"]');
    const pane = m?.querySelector('#klv2CandlePane');
    const hud = m?.querySelector('[data-el="candleHudLine1"]');
    const hudTxt = (hud && !hud.hidden) ? (hud.textContent || '').trim() : '';
    return Boolean(
      dBtn?.classList.contains('is-on') && pane && !pane.classList.contains('is-loading')
      && hudTxt.includes('收'),
    );
  }, null, { timeout: 15000 });

  // 分屏切换：核验分时窗格画布与分时 HUD 数据同步就绪
  await page.locator('#klineModal .klv2-seg-btn[data-mode="split"]').click();
  await page.waitForFunction(() => {
    const m = document.getElementById('klineModal');
    const modeAttr = m?.getAttribute('data-mode') || '';
    const intra = m?.querySelector('#klv2IntradayPane');
    const intraHud = m?.querySelector('[data-el="intraHudLine1"]');
    const hasIntraCanvas = intra ? Array.from(intra.querySelectorAll('canvas')).some((cv) => {
      const rc = cv.getBoundingClientRect();
      return rc.width > 180 && rc.height > 120;
    }) : false;
    return Boolean(
      modeAttr.startsWith('split-') && intra && !intra.hidden && hasIntraCanvas
      && intraHud && !intraHud.hidden && (intraHud.textContent || '').includes('价'),
    );
  }, null, { timeout: 20000 });
  await page.screenshot({ path: path.join(SHOTS_DIR, '01_kline_modal_split.png'), fullPage: false });
  shots.push('01_kline_modal_split.png');

  await page.locator('#klineModal .klv2-seg-btn[data-mode="single"]').click();
  await page.waitForFunction(() => {
    const m = document.getElementById('klineModal');
    return Boolean(m?.getAttribute('data-mode') === 'single' && m?.querySelector('#klv2IntradayPane')?.hidden);
  }, null, { timeout: 15000 });

  // 右键切指标模板（循环 ①→②→③→①）真实触发 localStorage['kline_lc_settings_v1'] 落盘与 PUT /api/kline-indicator-settings 拦截
  const TPL_LABELS = ['指标①', '指标②', '指标③'];
  const beforeIndTxt = (await page.locator('#klineModal [data-act="ind"]').textContent()) || '';
  const curTplIdx = Math.max(0, TPL_LABELS.findIndex((lbl) => beforeIndTxt.includes(lbl)));
  const nextTplIdx = (curTplIdx + 1) % TPL_LABELS.length;
  const nextTplLabel = TPL_LABELS[nextTplIdx];
  await page.locator('#klineModal [data-act="ind"]').click({ button: 'right' });
  await page.waitForFunction((lbl) => (
    (document.querySelector('#klineModal [data-act="ind"]')?.textContent || '').includes(lbl)
  ), nextTplLabel, { timeout: 10000 });
  const deadlineMs = Date.now() + 5000;
  while (gs.stubbedKlineSettingsPuts < 1 && Date.now() < deadlineMs) {
    await page.waitForTimeout(80);
  }
  assert.ok(gs.stubbedKlineSettingsPuts >= 1, '切换指标模板未触发 PUT /api/kline-indicator-settings 拦截');
  assert.equal(gs.klineSettingsPutPayloads[0]?.kline_lc?.tpl?.active, nextTplIdx, `PUT /api/kline-indicator-settings 载荷 tpl.active 不等于 ${nextTplIdx}`);

  const isRightOpen = await page.evaluate(() => Boolean(
    document.querySelector('#klineModal [data-el="rightDrawer"]')?.classList.contains('is-open'),
  ));
  if (!isRightOpen) {
    await page.locator('#klineModal [data-act="toggle-right"]').click();
    await page.waitForFunction(() => Boolean(
      document.querySelector('#klineModal [data-el="rightDrawer"].is-open'),
    ), null, { timeout: 10000 });
  }
  for (const rtab of ['overview', 'quote', 'f10']) {
    await page.locator(`#klineModal .klv2-rtab[data-rtab="${rtab}"]`).click();
    await page.waitForFunction((tk) => {
      const btn = document.querySelector(`#klineModal .klv2-rtab[data-rtab="${tk}"]`);
      const panel = document.querySelector(`#klineModal [data-rpanel="${tk}"]`);
      return Boolean(
        btn?.classList.contains('is-on') && btn.getAttribute('aria-selected') === 'true'
        && panel && !panel.hidden && panel.textContent.trim().length > 0,
      );
    }, rtab, { timeout: 15000 });
  }

  await page.locator('#klineModal [data-act="back"]').click();
  await page.waitForFunction(() => {
    const m = document.getElementById('klineModal');
    return Boolean(m && getComputedStyle(m).display === 'none');
  }, null, { timeout: 10000 });

  const klinePersist = await page.evaluate(() => {
    const raw = localStorage.getItem('kline_lc_settings_v1');
    let parsedActiveTpl = null;
    try { parsedActiveTpl = raw ? JSON.parse(raw)?.tpl?.active ?? null : null; } catch { parsedActiveTpl = 'INVALID'; }
    return {
      rightTab: localStorage.getItem('v2.kline.rightTab'),
      hasSettingsKey: raw !== null,
      parsedActiveTpl,
    };
  });
  assert.equal(klinePersist.rightTab, 'f10', 'K 线右检查器页签未写入 v2.kline.rightTab');
  assert.equal(klinePersist.hasSettingsKey, true, 'localStorage 缺少 kline_lc_settings_v1');
  assert.equal(klinePersist.parsedActiveTpl, nextTplIdx, `kline_lc_settings_v1 未记录模板 ${nextTplLabel}`);

  // reload 后无条件重开 #klineModal 核验 f10 页签与指标模板跨刷新恢复
  await page.reload({ waitUntil: 'domcontentloaded' });
  await selectRailCard(page, 'review::review.main');
  await waitReviewPaperReady(page, rvHost);
  await openKlineFromReviewOrWatchlist(page, rvHost);
  await waitKlineModalDataReady(page);
  const restoredInModal = await page.evaluate((lbl) => ({
    f10On: Boolean(document.querySelector('#klineModal .klv2-rtab[data-rtab="f10"].is-on')),
    tplOn: (document.querySelector('#klineModal [data-act="ind"]')?.textContent || '').includes(lbl),
  }), nextTplLabel);
  assert.deepEqual(restoredInModal, { f10On: true, tplOn: true }, `reload 重开 K 线后右页签或指标模板 ${nextTplLabel} 未持久化恢复`);
  await page.locator('#klineModal [data-act="back"]').click();
  await page.waitForFunction(() => getComputedStyle(document.getElementById('klineModal')).display === 'none', null, { timeout: 10000 });
  await selectRailCard(page, 'review::review.main');
  await waitReviewPaperReady(page, rvHost);
  gs.allowKlineSettingsPut = false;

  // --- Chain 06 (续): review 原稿切换、历史日期请求核验、502 回退金丝雀、板块六格与台账展开、six 脏态 reload 复位 ---
  const rawBtn = page.locator(`${rvHost} button.rv-btn-raw[data-rv-raw="1"]`);
  await rawBtn.click();
  await page.waitForFunction((hSel) => {
    const root = document.querySelector(`${hSel} #panel-review`);
    const btn = root?.querySelector('button.rv-btn-raw[data-rv-raw="1"]');
    return Boolean(
      btn?.getAttribute('aria-pressed') === 'true'
      && root?.querySelector('.rv-md')?.textContent?.trim().length > 20
      && !root?.querySelector('.rv-paper'),
    );
  }, rvHost, { timeout: 15000 });
  await rawBtn.click();
  await waitReviewPaperReady(page, rvHost);

  const histDate = await page.evaluate((hSel) => {
    const sel = document.querySelector(`${hSel} select.rv-date-sel[data-rvdate-sel="1"]`);
    if (!sel) return '';
    const opts = Array.from(sel.options).map((o) => o.value).filter(Boolean);
    return opts.find((v) => v !== sel.value) || '';
  }, rvHost);
  assert.ok(histDate, '复盘历史日期下拉缺少可切换历史日期');
  const histRespP = page.waitForResponse((r) => (
    r.url().startsWith(BASE_ORIGIN) && r.url().includes('/api/review.md') && r.url().includes(`date=${encodeURIComponent(histDate)}`) && r.status() === 200
  ), { timeout: 15000 });
  await page.locator(`${rvHost} select.rv-date-sel[data-rvdate-sel="1"]`).selectOption(histDate);
  await histRespP;
  await page.waitForFunction(([hSel, targetDate]) => {
    const sel = document.querySelector(`${hSel} select.rv-date-sel[data-rvdate-sel="1"]`);
    const latestBtn = document.querySelector(`${hSel} button.rv-date-latest[data-rvdate-latest="1"]`);
    return Boolean(sel?.value === targetDate && latestBtn && !latestBtn.hidden);
  }, [rvHost, histDate], { timeout: 15000 });
  await page.locator(`${rvHost} button.rv-date-latest[data-rvdate-latest="1"]`).click();
  await waitReviewPaperReady(page, rvHost);

  // 502 金丝雀：精排异常时自动回退 .rv-md（非空且 .rv-err 隐藏）并点亮 .rv-note-line
  gs.failReviewPaperOnce = true;
  await page.reload({ waitUntil: 'domcontentloaded' });
  await page.waitForFunction((hSel) => {
    const root = document.querySelector(`${hSel} #panel-review`);
    const note = root?.querySelector('.rv-note-line');
    const errEl = root?.querySelector('.rv-err');
    const mdLen = root?.querySelector('.rv-md')?.textContent?.trim().length || 0;
    return Boolean(
      root && !root.querySelector('.rv-paper') && mdLen > 20
      && (!errEl || errEl.hidden) && note && !note.hidden && note.textContent.includes('回退'),
    );
  }, rvHost, { timeout: 20000 });
  assert.equal(gs.reviewPaperFaultInjected, 1, '复盘精排 502 负向金丝雀未命中');

  // 切板块六格 + 台账带展开/收起状态真翻转 -> 保持在 six 脏态直接 reload 验证确定性复位回 paper
  await page.locator(`${rvHost} button.rv-vpill[data-rvview="six"]`).click();
  await page.waitForFunction((hSel) => {
    const root = document.querySelector(`${hSel} #panel-review`);
    const pill = root?.querySelector('button.rv-vpill[data-rvview="six"]');
    const cards = root?.querySelectorAll('.rv-six .rv-six-card[data-key]');
    return Boolean(pill?.getAttribute('aria-selected') === 'true' && cards && cards.length === 6);
  }, rvHost, { timeout: 15000 });

  const lgToggle = page.locator(`${rvHost} .rv-ledger-bar:not([hidden]) [data-rvlg-toggle="1"]`);
  assert.ok(await lgToggle.count() > 0, '复盘判断台账兑现带展开按钮缺失');
  await lgToggle.first().click();
  await page.waitForFunction((hSel) => Boolean(
    document.querySelector(`${hSel} [data-rvlg-toggle="1"][aria-expanded="true"]`)
    && document.querySelector(`${hSel} ul.rv-lg-list`),
  ), rvHost, { timeout: 10000 });
  await lgToggle.first().click();
  await page.waitForFunction((hSel) => Boolean(
    document.querySelector(`${hSel} [data-rvlg-toggle="1"][aria-expanded="false"]`)
    && !document.querySelector(`${hSel} ul.rv-lg-list`),
  ), rvHost, { timeout: 10000 });

  await page.screenshot({ path: path.join(SHOTS_DIR, '05_review_six.png'), fullPage: false });
  shots.push('05_review_six.png');

  // 直接从 six 视图执行 reload，验证页内视图确定性复位回最新交易日 paper 精排正文
  await page.reload({ waitUntil: 'domcontentloaded' });
  await waitReviewPaperReady(page, rvHost);
  return { openedKlineCode: openedSnap.code, reviewDocChildren: paperSnap.docChildren, histDate };
}

async function main() {
  prepareArtifactsDir(SHOTS_DIR, RUN_ID, BASE_URL);
  const startedMs = Date.now();
  const shots = [];
  const pageErrors = [];
  const apiErrors = [];
  const gs = createPhase2GuardState();
  let browser = null;

  try {
    const doctor = await preflightDoctor(BASE_URL, ['kline', 'sector', 'review', 'factor', 'dashboard', 'intraday']);
    const pw = loadPlaywright();
    browser = await pw.chromium.launch({ headless: true, executablePath: resolveChromiumExecutable() });
    const context = await browser.newContext({ viewport: { width: 1920, height: 1080 }, deviceScaleFactor: 2 });
    await installPhase2WriteGuard(context, BASE_ORIGIN, gs);

    const page = await context.newPage();
    page.on('pageerror', (err) => pageErrors.push(err?.message || String(err)));
    page.on('response', (resp) => {
      if (resp.status() >= 400 && resp.url().startsWith(`${BASE_ORIGIN}/api/`)) {
        const isExpectedCanary = resp.status() === 502 && resp.url().includes('/api/review.md') && resp.url().includes('paper=1');
        // Unrelated shell polling 404 on :8810; keep all other 4xx/5xx fatal.
        const isLauncherPoll404 = resp.status() === 404 && resp.url().includes('/api/launcher/status');
        if (!isExpectedCanary && !isLauncherPoll404) apiErrors.push(`${resp.status()} ${resp.url()}`);
      }
    });

    await page.goto(`${BASE_URL}/`, { waitUntil: 'domcontentloaded', timeout: 25000 });
    await page.waitForFunction(() => {
      const shield = document.getElementById('stage-shield');
      return Boolean((!shield || shield.hidden) && document.querySelectorAll('#rail-tabs .rail-btn').length >= 8);
    }, null, { timeout: 25000 });

    const reviewAndKline = await runReviewAndKlineChain(page, gs, shots);
    const sector = await runSectorChain(page, SHOTS_DIR, shots);
    const factor = await runFactorChain(page, gs, SHOTS_DIR, shots);
    const dashboard = await runDashboardChain(page, gs, SHOTS_DIR, shots);

    await context.close();
    await browser.close();
    browser = null;

    assert.deepEqual(gs.forbiddenPluginHits, [], `触碰了禁入插件路由: ${gs.forbiddenPluginHits.join('; ')}`);
    assert.deepEqual(gs.unexpectedWrites, [], `检测到非预期写请求: ${JSON.stringify(gs.unexpectedWrites)}`);
    assert.deepEqual(gs.routeErrors, [], `路由守卫内部异常: ${gs.routeErrors.join('; ')}`);
    assert.deepEqual(pageErrors, [], `页面未捕获异常: ${pageErrors.join('; ')}`);
    assert.deepEqual(apiErrors, [], `同源 API >=400 错误响应: ${apiErrors.join('; ')}`);

    const summary = {
      ok: true,
      status: 'passed',
      runId: RUN_ID,
      baseUrl: BASE_URL,
      elapsedMs: Date.now() - startedMs,
      doctor,
      chains: { reviewAndKline, sector, factor, dashboard },
      writeAudit: {
        interceptedCount: gs.intercepted.length,
        stubbedBackgroundSyncs: gs.stubbedBackgroundSyncs,
        stubbedAmvRefreshes: gs.stubbedAmvRefreshes,
        stubbedKlineSettingsPuts: gs.stubbedKlineSettingsPuts,
        canaryBlockedCount: gs.canaryBlockedWrites.length,
        unexpectedWrites: gs.unexpectedWrites,
      },
      screenshots: shots,
    };
    writeSummaryAtomic(SHOTS_DIR, summary, RUN_ID);
    console.log(JSON.stringify({ ok: true, runId: RUN_ID, elapsedMs: summary.elapsedMs, shots }, null, 2));
  } catch (err) {
    if (browser) await browser.close().catch(() => {});
    writeSummaryBestEffort(SHOTS_DIR, {
      ok: false,
      status: 'failed',
      runId: RUN_ID,
      baseUrl: BASE_URL,
      elapsedMs: Date.now() - startedMs,
      error: err?.stack || err?.message || String(err),
      pageErrors,
      apiErrors,
      unexpectedWrites: gs.unexpectedWrites,
      forbiddenPluginHits: gs.forbiddenPluginHits,
      screenshots: shots,
    });
    console.error(err);
    process.exit(1);
  }
}

main();
