// panel-v2 UI 验收体系一期 · 最小可用真浏览器 Playwright 冒烟脚本（v4 终审闭环版）
//
// 铁律：零业务数据写穿（同源全路径拦截非只读 HTTP 请求：仅对 /api/p/watchlist/reorder 与启动期后台 /api/p/ths_sync/sync 提供内存桩，
//       其余任何非预期 POST/PUT/PATCH/DELETE 立即客户端阻断并判测试失败，绝不篡改真实自选池与筛选偏好）。
// 覆盖壳层前置 + 4 条关键链路：
//   0. Doctor & 壳层前置（/api/health + /_plugins/health 全绿、#rail-tabs 渲染、#stage-shield[hidden]、close 后全量零 5xx / pageerror）
//   1. watch 行拖拽排序 + 刷新持久化（合成 DragEvent 直测 watch 自身 .itw-nm 排除 + 真实鼠标拖 .itw-nm 桌宠接管端到端负控；
//      全部分组 key="" localStorage 持久化 + 具名分组 stock_default 清空本地桶后靠内存 grp.item_order 跨 reload 全量回放）
//   2. watch 预览图横竖十字准星线（1920 宽屏双图硬断言：分时 + 55日K 价格区双显与高精度坐标误差核验、量区 hHidden=true 隐横线、移回恢复双显与坐标、移出双清）
//   3. 自选列表「入池以来」列展示与排序（↓降序 / ↑升序单调性、三击恢复完整初始代码序、无条件执行 reload + 重选 __all__ + 持续内存空值注入双向置底与总行数守恒）
//   4. 选股页确认无「超4%弃」徽标（最新 + 全部非最新历史期次 /api/selection 校验无 error/非空 + 完美图 /map + /rows 校验 total_matched 无截断递归扫描；
//      离屏 DOM 金丝雀自检 + stock/pc 双模式 × list/card 双视图逐组强校验 .sel-stat-cnt b 整数覆盖与行内去重徽标正控）
//
// 用法：node app/tests/js/ui_smoke.playwright.mjs [--base http://127.0.0.1:8810] [--shots _vis/ui_smoke]

import assert from 'node:assert/strict';
import crypto from 'node:crypto';
import fs from 'node:fs';
import { createRequire } from 'node:module';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const PANEL_ROOT = path.resolve(HERE, '..', '..', '..');
const WS_ROOT = path.resolve(PANEL_ROOT, '..', '..');

function argVal(flag, fallback) {
  const idx = process.argv.indexOf(flag);
  return (idx >= 0 && process.argv[idx + 1]) ? process.argv[idx + 1] : fallback;
}

const BASE_URL = argVal('--base', process.env.PANEL_V2_BASE || 'http://127.0.0.1:8810').replace(/\/+$/, '');
const BASE_ORIGIN = new URL(BASE_URL).origin;
const SHOTS_DIR = path.resolve(PANEL_ROOT, argVal('--shots', path.join('_vis', 'ui_smoke')));
const RUN_ID = `smoke_${Date.now()}_${crypto.randomBytes(3).toString('hex')}`;

function loadPlaywright() {
  const bases = [
    path.join(PANEL_ROOT, 'package.json'),
    path.join(WS_ROOT, 'package.json'),
    process.env.APPDATA ? path.join(process.env.APPDATA, 'npm', 'node_modules', 'package.json') : '',
  ].filter(Boolean);
  for (const base of bases) {
    const req = createRequire(base);
    for (const pkg of ['playwright-core', 'playwright']) {
      try {
        return req(pkg);
      } catch {
        // try next candidate
      }
    }
  }
  throw new Error('未找到 playwright-core / playwright 客户端库，请先确认工作区 node_modules 已就绪');
}

function resolveChromiumExecutable() {
  const candidates = [];
  if (process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH) {
    candidates.push(process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH);
  }
  const localAppData = process.env.LOCALAPPDATA || '';
  if (localAppData) {
    const msPw = path.join(localAppData, 'ms-playwright');
    if (fs.existsSync(msPw)) {
      const dirs = fs.readdirSync(msPw).filter((d) => d.startsWith('chromium-')).sort().reverse();
      for (const d of dirs) candidates.push(path.join(msPw, d, 'chrome-win64', 'chrome.exe'));
    }
  }
  candidates.push(
    'C:/Program Files/Google/Chrome/Application/chrome.exe',
    'C:/Program Files (x86)/Google/Chrome/Application/chrome.exe',
    'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe',
    'C:/Program Files/Microsoft/Edge/Application/msedge.exe',
  );
  return candidates.find((p) => p && fs.existsSync(p)) || undefined;
}

function writeSummaryAtomic(shotsDir, payload, expectedRunId = '') {
  fs.mkdirSync(shotsDir, { recursive: true });
  const target = path.join(shotsDir, 'summary.json');
  if (expectedRunId && fs.existsSync(target)) {
    const cur = JSON.parse(fs.readFileSync(target, 'utf8'));
    assert.equal(cur?.runId, expectedRunId, `检测到并发 summary.json 代际冲突: 磁盘=${cur?.runId}, 当前=${expectedRunId}`);
  }
  const tmp = path.join(shotsDir, `summary.json.${process.pid}.${crypto.randomBytes(2).toString('hex')}.tmp`);
  fs.writeFileSync(tmp, JSON.stringify(payload, null, 2) + '\n', 'utf8');
  fs.renameSync(tmp, target);
}

function writeSummaryBestEffort(shotsDir, payload) {
  try {
    writeSummaryAtomic(shotsDir, payload);
  } catch {
    // avoid masking original failure if disk IO fails during crash handler
  }
}

function prepareArtifactsDir(shotsDir) {
  fs.mkdirSync(shotsDir, { recursive: true });
  for (const name of fs.readdirSync(shotsDir)) {
    if (/^(?:0\d[a-z]?_.*\.png|summary\.json(?:\..*\.tmp)?)$/.test(name)) {
      fs.rmSync(path.join(shotsDir, name), { force: true });
    }
  }
  writeSummaryAtomic(shotsDir, {
    ok: false,
    status: 'running',
    runId: RUN_ID,
    baseUrl: BASE_URL,
    startedAt: new Date().toISOString(),
  });
}

async function preflightDoctor(baseUrl) {
  const res = await fetch(`${baseUrl}/api/health`, {
    headers: { Accept: 'application/json' },
    signal: AbortSignal.timeout(10000),
  });
  assert.equal(res.status, 200, `${baseUrl}/api/health HTTP 状态异常: ${res.status}`);
  const health = await res.json();
  assert.equal(health?.ok, true, `${baseUrl}/api/health 返回 ok !== true`);
  for (const reqPlugin of ['watchlist', 'intraday', 'kline', 'selection']) {
    assert.ok(Array.isArray(health.plugins) && health.plugins.includes(reqPlugin), `缺少必需插件: ${reqPlugin}`);
  }

  const pRes = await fetch(`${baseUrl}/_plugins/health`, {
    headers: { Accept: 'application/json' },
    signal: AbortSignal.timeout(10000),
  });
  assert.equal(pRes.status, 200, `${baseUrl}/_plugins/health HTTP 状态异常: ${pRes.status}`);
  const pBody = await pRes.json();
  assert.equal(pBody?.ok, true, '/_plugins/health 返回 ok !== true');
  const badPlugins = (Array.isArray(pBody?.plugins) ? pBody.plugins : []).filter((p) => !p?.ok).map((p) => p?.id);
  assert.equal(badPlugins.length, 0, `/_plugins/health 存在不健康插件: ${badPlugins.join(',')}`);
  return { version: health.version, pluginCount: (pBody?.plugins || []).length };
}

function parsePctCell(raw, isEmptyCls) {
  const txt = String(raw || '').trim();
  if (txt === '—') {
    return isEmptyCls ? null : NaN;
  }
  const m = /^([+-]?\d+(?:\.\d+)?)%$/.exec(txt);
  return m ? Number(m[1]) : NaN;
}

function cleanFulfillHeaders(rawHeaders) {
  const out = {};
  for (const [k, v] of Object.entries(rawHeaders || {})) {
    const lk = k.toLowerCase();
    if (lk === 'content-length' || lk === 'content-encoding' || lk === 'transfer-encoding') continue;
    out[k] = v;
  }
  out['content-type'] = 'application/json; charset=utf-8';
  return out;
}

async function installReadOnlyWriteGuard(context, writeLog) {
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
      if (method === 'GET' || method === 'HEAD' || method === 'OPTIONS') {
        await route.continue();
      } else {
        writeLog.unexpectedWrites.push({ method, pathname: req.url(), reason: 'cross_origin_write' });
        await route.abort('blockedbyclient');
      }
      return;
    }

    const pathname = urlObj.pathname;

    try {
      if (method === 'GET' && pathname === '/api/p/watchlist/enriched') {
        const resp = await route.fetch();
        const needOrderPatch = writeLog.reorderByGroup.size > 0;
        const needNullInject = Boolean(writeLog.injectNullActive && writeLog.nullInjectTargetCode);
        if (!needOrderPatch && !needNullInject) {
          await route.fulfill({ response: resp });
          return;
        }
        const doc = await resp.json();
        if (needOrderPatch && Array.isArray(doc?.groups)) {
          for (const g of doc.groups) {
            if (g && writeLog.reorderByGroup.has(g.id)) {
              g.item_order = writeLog.reorderByGroup.get(g.id).slice();
            }
          }
        }
        if (needNullInject && Array.isArray(doc?.items)) {
          for (const it of doc.items) {
            if (it && it.kind === 'stock' && it.code === writeLog.nullInjectTargetCode) {
              it.added_at = '';
              it.since_added = null;
              writeLog.nullInjectHitCount += 1;
            }
          }
        }
        await route.fulfill({
          status: resp.status(),
          headers: cleanFulfillHeaders(resp.headers()),
          body: JSON.stringify(doc),
        });
        return;
      }

      if (method === 'GET' || method === 'HEAD' || method === 'OPTIONS') {
        await route.continue();
        return;
      }

      let payload = null;
      try { payload = req.postDataJSON(); } catch { payload = req.postData() || null; }
      const keys = (payload && typeof payload === 'object' && !Array.isArray(payload)) ? Object.keys(payload) : [];
      writeLog.intercepted.push({ method, pathname, keys });

      if (method === 'POST' && pathname === '/api/p/watchlist/reorder') {
        if (!payload || !Array.isArray(payload.codes)) {
          writeLog.unexpectedWrites.push({ method, pathname, reason: 'malformed_reorder_payload' });
          await route.abort('blockedbyclient');
          return;
        }
        const gid = String(payload.group || '');
        writeLog.reorders.push({ group: gid, codes: payload.codes.slice() });
        if (gid) writeLog.reorderByGroup.set(gid, payload.codes.slice());
        await route.fulfill({
          status: 200,
          contentType: 'application/json; charset=utf-8',
          body: JSON.stringify({ ok: true, stubbed: true }),
        });
        return;
      }

      if (method === 'POST' && pathname === '/api/p/ths_sync/sync') {
        writeLog.stubbedBackgroundSyncs += 1;
        await route.fulfill({
          status: 200,
          contentType: 'application/json; charset=utf-8',
          body: JSON.stringify({ ok: true, stubbed: true, details: [], pending_confirm: {}, panel_changed: false }),
        });
        return;
      }

      writeLog.unexpectedWrites.push({ method, pathname });
      await route.abort('blockedbyclient');
    } catch (err) {
      writeLog.routeErrors.push(`${method} ${pathname}: ${err?.message || err}`);
      await route.abort('failed').catch(() => {});
    }
  });
}

async function verifyCrosshairOnColumn(page, colSel, curVSel, curHSel, outsideBox, label, leftTolPct) {
  const scopedColSel = `.card-host[data-card-key="intraday::intraday.main"] .it-wb-panel[data-wb-panel="watch"]:not([hidden]) ${colSel}`;
  const readCross = () => page.evaluate(([cSel, vSel, hSel]) => {
    const col = document.querySelector(cSel);
    const v = col?.querySelector(vSel);
    const h = col?.querySelector(hSel);
    const strongVis = (el) => {
      if (!el || el.hidden) return false;
      const cs = getComputedStyle(el);
      if (cs.display === 'none' || cs.visibility === 'hidden' || !(Number(cs.opacity) > 0)) return false;
      const rc = el.getBoundingClientRect();
      return rc.width > 0 && rc.height > 0;
    };
    const parsePct = (s) => {
      const m = /^(\d+(?:\.\d+)?)%$/.exec(String(s || '').trim());
      return m ? Number(m[1]) : NaN;
    };
    const colRc = col ? col.getBoundingClientRect() : null;
    return {
      vHidden: Boolean(v?.hidden),
      hHidden: Boolean(h?.hidden),
      vVisible: strongVis(v),
      hVisible: strongVis(h),
      left: v?.style?.left || '',
      top: h?.style?.top || '',
      leftNum: parsePct(v?.style?.left),
      topNum: parsePct(h?.style?.top),
      colBox: colRc ? { x: colRc.x, y: colRc.y, width: colRc.width, height: colRc.height } : null,
    };
  }, [scopedColSel, curVSel, curHSel]);

  await page.mouse.move(outsideBox.x + 24, outsideBox.y + outsideBox.height * 0.5);
  const base = await readCross();
  assert.equal(base.vVisible, false, `${label} 移入前竖准星不应可见`);
  assert.equal(base.hVisible, false, `${label} 移入前横准星不应可见`);

  const priceLoc = page.locator(`${scopedColSel} .itw-svg-price`);
  const pBox = await priceLoc.boundingBox();
  assert.ok(pBox && pBox.width > 30 && pBox.height > 30, `${label} .itw-svg-price 几何尺寸无效`);

  const targetX = pBox.x + pBox.width * 0.52;
  const targetY = pBox.y + pBox.height * 0.44;
  await page.mouse.move(targetX, targetY, { steps: 6 });

  const assertPriceCrossAccuracy = (snap, stageTag) => {
    assert.equal(snap.vVisible, true, `${label}(${stageTag}) 竖准星未显示: ${JSON.stringify(snap)}`);
    assert.equal(snap.hVisible, true, `${label}(${stageTag}) 横准星未显示: ${JSON.stringify(snap)}`);
    assert.equal(snap.vHidden, false, `${label}(${stageTag}) 竖准星 hidden 应为 false`);
    assert.equal(snap.hHidden, false, `${label}(${stageTag}) 横准星 hidden 应为 false`);
    assert.ok(snap.colBox && snap.colBox.width > 30 && snap.colBox.height > 30, `${label} 列容器尺寸无效`);
    const expectedLeftPct = ((targetX - snap.colBox.x) / snap.colBox.width) * 100;
    const expectedTopPct = ((targetY - snap.colBox.y) / snap.colBox.height) * 100;
    assert.ok(
      Math.abs(snap.leftNum - expectedLeftPct) <= leftTolPct,
      `${label}(${stageTag}) 竖准星 left(${snap.leftNum}%) 偏离鼠标期望(${expectedLeftPct.toFixed(2)}%) 超过 ${leftTolPct}%`,
    );
    assert.ok(
      Math.abs(snap.topNum - expectedTopPct) <= 0.6,
      `${label}(${stageTag}) 横准星 top(${snap.topNum}%) 偏离鼠标期望(${expectedTopPct.toFixed(2)}%) 超过 0.6%`,
    );
  };

  const inPrice = await readCross();
  assertPriceCrossAccuracy(inPrice, '初次移入价格区');

  // 滑入下方成交量副图区（硬断言量区存在）：竖线保持显示、横线 hidden=true 自动隐藏，移回价格区后双显与坐标精度原样恢复
  const volLoc = page.locator(`${scopedColSel} .itw-svg-vol`);
  const vBox = await volLoc.boundingBox();
  assert.ok(vBox && vBox.width > 30 && vBox.height > 8, `${label} .itw-svg-vol 成交量副图缺失或高度无效`);

  await page.mouse.move(vBox.x + vBox.width * 0.52, vBox.y + vBox.height * 0.6, { steps: 4 });
  const inVol = await readCross();
  assert.equal(inVol.vVisible, true, `${label} 成交量区内竖准星应保持显示`);
  assert.equal(inVol.hVisible, false, `${label} 成交量区内横准星应自动隐藏`);
  assert.equal(inVol.hHidden, true, `${label} 成交量区内横准星 hidden 属性应为 true`);

  await page.mouse.move(targetX, targetY, { steps: 4 });
  const backInPrice = await readCross();
  assertPriceCrossAccuracy(backInPrice, '量区移回价格区');

  return { inPrice: backInPrice, readCross };
}

async function verifySelectionForbiddenDetectorCanary(page) {
  const canaryOk = await page.evaluate(() => {
    const scanRoot = (root) => {
      const hits = [];
      const rowNodes = Array.from(root.querySelectorAll('.sel-r[data-code], .sel-bcard[data-code]'));
      const badgeNodes = Array.from(root.querySelectorAll('.sel-zg, .sel-sg, .sel-role, .sel-htag, .sel-ml, .sel-dk, .sel-pc'));
      for (const el of [...rowNodes, ...badgeNodes]) {
        const txt = el.textContent || '';
        const tip = el.getAttribute('title') || '';
        const aria = el.getAttribute('aria-label') || '';
        if (txt.includes('超4%弃') || tip.includes('超4%弃') || aria.includes('超4%弃')) {
          hits.push(`${el.tagName}.${el.className}`);
        }
      }
      for (const row of rowNodes) {
        row.querySelectorAll('[title], [aria-label]').forEach((sub) => {
          const tip = sub.getAttribute('title') || '';
          const aria = sub.getAttribute('aria-label') || '';
          if (tip.includes('超4%弃') || aria.includes('超4%弃')) {
            hits.push(`${sub.tagName}.${sub.className}`);
          }
        });
      }
      return hits;
    };
    const detached = document.createElement('div');
    detached.innerHTML = [
      '<div class="sel-r" data-code="000001.SZ"><span class="sel-zg">正常</span><span class="custom-sub" title="触发超4%弃提示">x</span></div>',
      '<article class="sel-bcard" data-code="000002.SZ"><span class="sel-sg">超4%弃</span></article>',
    ].join('');
    const positiveHits = scanRoot(detached);
    detached.innerHTML = '<div class="sel-r" data-code="000001.SZ"><span class="sel-zg" title="B1候选">B1</span></div>';
    const cleanHits = scanRoot(detached);
    return positiveHits.length >= 2 && cleanHits.length === 0;
  });
  assert.equal(canaryOk, true, '选股禁词检测器离屏 DOM 金丝雀自检未通过');
}

async function sweepSelectionModeAndView(page, selHost, mode, viewMode) {
  await selHost.locator(`.sel-modebtn[data-mode="${mode}"]`).click();
  await page.waitForFunction(
    (m) => Boolean(document.querySelector(`.card-host[data-card-key="selection::selection.main"] .sel-modebtn[data-mode="${m}"].on`)),
    mode,
    { timeout: 10000 },
  );

  if (mode === 'pc') {
    await page.waitForFunction(() => {
      const host = document.querySelector('.card-host[data-card-key="selection::selection.main"]');
      const tabs = host ? host.querySelectorAll('.sel-tabs button[data-pc-tab]') : [];
      const loadingTxt = host?.querySelector('.sel-rows .sel-hint')?.textContent || '';
      return tabs.length >= 6 && !loadingTxt.includes('正在加载');
    }, null, { timeout: 15000 });
  } else {
    await page.waitForFunction(() => {
      const host = document.querySelector('.card-host[data-card-key="selection::selection.main"]');
      return Boolean(host && host.querySelectorAll('.sel-tabs button:not([data-pc-tab])').length > 0);
    }, null, { timeout: 10000 });
  }

  await selHost.locator(`.sel-modebtn[data-viewmode="${viewMode}"]`).click();
  await page.waitForFunction(
    (vm) => Boolean(document.querySelector(`.card-host[data-card-key="selection::selection.main"] .sel-modebtn[data-viewmode="${vm}"].on`)),
    viewMode,
    { timeout: 8000 },
  );

  const tabCount = await selHost.locator('.sel-tabs button').count();
  assert.ok(tabCount > 0, `选股 ${mode}/${viewMode} 下分组标签数为 0`);

  const uniqueCodes = new Set();
  const rowBadgeCountByCode = new Map();
  let nonEmptyTabs = 0;
  const tabSummaries = [];

  for (let ti = 0; ti < tabCount; ti += 1) {
    const tabBtn = selHost.locator('.sel-tabs button').nth(ti);
    const tabLabel = (
      (await tabBtn.getAttribute('data-g'))
      || (await tabBtn.getAttribute('data-pc-tab'))
      || ((await tabBtn.textContent()) || `#${ti}`).trim()
    );
    await tabBtn.click();
    await page.waitForFunction(
      (idx) => {
        const host = document.querySelector('.card-host[data-card-key="selection::selection.main"]');
        const b = host?.querySelectorAll('.sel-tabs button')?.[idx];
        const hint = host?.querySelector('.sel-rows .sel-hint')?.textContent || '';
        return Boolean(b && b.classList.contains('on') && !hint.includes('正在加载'));
      },
      ti,
      { timeout: 12000 },
    );
    await page.evaluate(() => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r))));

    const tabMeta = await page.evaluate(() => {
      const host = document.querySelector('.card-host[data-card-key="selection::selection.main"]');
      const vp = host?.querySelector('.sel-vp');
      const boldEl = host?.querySelector('.sel-stat-cnt b');
      const rawShownTxt = boldEl ? (boldEl.textContent || '').trim() : '';
      const validShown = Boolean(boldEl && /^\d+$/.test(rawShownTxt));
      const shownRows = validShown ? Number(rawShownTxt) : NaN;
      const realCh = vp ? (vp.clientHeight || 0) : 0;
      const max = (vp && realCh > 0) ? Math.max(0, vp.scrollHeight - realCh) : 0;
      const step = Math.max(120, (realCh || 320) - 80);
      return { validShown, rawShownTxt, shownRows, max, step };
    });

    assert.equal(
      tabMeta.validShown && Number.isInteger(tabMeta.shownRows) && tabMeta.shownRows >= 0,
      true,
      `选股 ${mode}/${viewMode} 分组「${tabLabel}」统计计数 .sel-stat-cnt b 缺失或非负整数无效: "${tabMeta.rawShownTxt}"`,
    );

    const stops = [0];
    for (let y = tabMeta.step; y < tabMeta.max; y += tabMeta.step) stops.push(y);
    if (tabMeta.max > 0) stops.push(tabMeta.max);

    const tabCodes = new Set();
    let tabRowsWithBadges = 0;

    for (const targetY of stops) {
      await page.evaluate((y) => {
        const vp = document.querySelector('.card-host[data-card-key="selection::selection.main"] .sel-vp');
        if (vp) vp.scrollTop = y;
      }, targetY);
      await page.waitForFunction((y) => {
        const vp = document.querySelector('.card-host[data-card-key="selection::selection.main"] .sel-vp');
        if (!vp) return false;
        const maxNow = Math.max(0, vp.scrollHeight - vp.clientHeight);
        const expected = Math.min(y, maxNow);
        return Math.abs(vp.scrollTop - expected) <= 4;
      }, targetY, { timeout: 5000 });
      await page.evaluate(() => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r))));

      const snap = await page.evaluate(() => {
        const host = document.querySelector('.card-host[data-card-key="selection::selection.main"]');
        const rowNodes = host ? Array.from(host.querySelectorAll('.sel-r[data-code], .sel-bcard[data-code]')) : [];
        const hostBadges = host
          ? Array.from(host.querySelectorAll('.sel-zg, .sel-sg, .sel-role, .sel-htag, .sel-ml, .sel-dk, .sel-pc'))
          : [];
        const hits = [];
        for (const el of [...rowNodes, ...hostBadges]) {
          const txt = el.textContent || '';
          const tip = el.getAttribute('title') || '';
          const aria = el.getAttribute('aria-label') || '';
          if (txt.includes('超4%弃') || tip.includes('超4%弃') || aria.includes('超4%弃')) {
            hits.push(`${el.tagName}.${el.className}`);
          }
        }
        const rowsDetail = [];
        for (const row of rowNodes) {
          const code = row.getAttribute('data-code') || '';
          const inRowBadges = row.querySelectorAll('.sel-zg, .sel-sg, .sel-role, .sel-htag, .sel-ml, .sel-dk, .sel-pc').length;
          if (code) rowsDetail.push({ code, inRowBadges });
          row.querySelectorAll('[title], [aria-label]').forEach((sub) => {
            const tip = sub.getAttribute('title') || '';
            const aria = sub.getAttribute('aria-label') || '';
            if (tip.includes('超4%弃') || aria.includes('超4%弃')) {
              hits.push(`${sub.tagName}.${sub.className}`);
            }
          });
        }
        return { rowsDetail, hits };
      });

      assert.equal(
        snap.hits.length,
        0,
        `选股 ${mode}/${viewMode} 分组「${tabLabel}」(scroll=${targetY}) 检出「超4%弃」: ${snap.hits.join(',')}`,
      );
      for (const rd of snap.rowsDetail) {
        if (!tabCodes.has(rd.code) && rd.inRowBadges > 0) {
          tabRowsWithBadges += 1;
        }
        tabCodes.add(rd.code);
        uniqueCodes.add(rd.code);
        const prev = rowBadgeCountByCode.get(rd.code) || 0;
        if (rd.inRowBadges > prev) rowBadgeCountByCode.set(rd.code, rd.inRowBadges);
      }
    }

    assert.equal(
      tabCodes.size,
      tabMeta.shownRows,
      `选股 ${mode}/${viewMode} 分组「${tabLabel}」步进滚动去重覆盖数(${tabCodes.size}) 与统计栏显示行数(${tabMeta.shownRows}) 不一致`,
    );
    if (tabMeta.shownRows > 0) {
      nonEmptyTabs += 1;
    }
    tabSummaries.push({
      tab: tabLabel,
      shownRows: tabMeta.shownRows,
      visitedCodes: tabCodes.size,
      rowsWithBadges: tabRowsWithBadges,
      stops: stops.length,
    });
  }

  let deduplicatedRowBadges = 0;
  for (const cnt of rowBadgeCountByCode.values()) deduplicatedRowBadges += cnt;

  assert.ok(nonEmptyTabs > 0, `选股 ${mode}/${viewMode} 下所有分组均为空，无法构成有效验收`);
  assert.ok(uniqueCodes.size > 0, `选股 ${mode}/${viewMode} 去重检查标的数为 0`);
  assert.ok(deduplicatedRowBadges > 0, `选股 ${mode}/${viewMode} 行/卡片内未检出任何真实徽标节点（行内徽标正向控制失败）`);

  return {
    tabCount,
    nonEmptyTabs,
    uniqueCodesCount: uniqueCodes.size,
    deduplicatedRowBadges,
    tabs: tabSummaries,
  };
}

async function run() {
  prepareArtifactsDir(SHOTS_DIR);
  const writeLog = {
    intercepted: [],
    reorders: [],
    reorderByGroup: new Map(),
    stubbedBackgroundSyncs: 0,
    unexpectedWrites: [],
    routeErrors: [],
    injectNullActive: false,
    nullInjectTargetCode: '',
    nullInjectHitCount: 0,
  };
  const pageErrors = [];
  const server5xx = [];
  const results = [];

  let doctor = null;
  let executablePath = '';
  let browser = null;

  try {
    doctor = await preflightDoctor(BASE_URL);
    const { chromium } = loadPlaywright();
    executablePath = resolveChromiumExecutable() || '';
    browser = await chromium.launch({
      headless: true,
      ...(executablePath ? { executablePath } : {}),
    });

    const context = await browser.newContext({
      viewport: { width: 1920, height: 1080 },
      deviceScaleFactor: 1.5,
    });
    await installReadOnlyWriteGuard(context, writeLog);
    const page = await context.newPage();
    page.setDefaultTimeout(25000);
    page.on('pageerror', (err) => pageErrors.push(String(err?.stack || err)));
    page.on('response', (resp) => {
      if (resp.url().startsWith(BASE_ORIGIN) && resp.status() >= 500) {
        server5xx.push(`${resp.status()} ${resp.url()}`);
      }
    });

    // =========================================================================
    // 链路 0 & 1：壳层前置 + 盘中盯盘 watch 行拖拽排序与刷新持久化（覆盖全池 key="" 与具名组 stock_default 双分支）
    // =========================================================================
    await page.goto(`${BASE_URL}/#card=intraday%3A%3Aintraday.main`, { waitUntil: 'domcontentloaded' });
    await page.waitForFunction(() => {
      const shield = document.getElementById('stage-shield');
      const rails = document.querySelectorAll('#rail-tabs .rail-btn');
      return Boolean(shield && shield.hidden && rails.length >= 4);
    }, null, { timeout: 25000 });

    const watchTabBtn = page.locator('.card-host[data-card-key="intraday::intraday.main"] .it-wb-tabs button.it-wb-tab[data-wb-tab="watch"]');
    const watchPanel = page.locator('.card-host[data-card-key="intraday::intraday.main"] .it-wb-panel[data-wb-panel="watch"]');
    const openWatchTabAndWait = async () => {
      await watchTabBtn.waitFor({ state: 'visible' });
      await watchTabBtn.click();
      await page.waitForFunction(() => {
        const btn = document.querySelector('.card-host[data-card-key="intraday::intraday.main"] button.it-wb-tab[data-wb-tab="watch"]');
        const pnl = document.querySelector('.card-host[data-card-key="intraday::intraday.main"] .it-wb-panel[data-wb-panel="watch"]');
        const rows = pnl ? pnl.querySelectorAll('.itw-tbl tbody tr.itw-tr[data-code]') : [];
        return Boolean(btn?.getAttribute('aria-selected') === 'true' && pnl && !pnl.hidden && rows.length >= 2);
      });
    };

    await openWatchTabAndWait();

    const readWatchCodes = () => watchPanel.locator('.itw-tbl tbody tr.itw-tr[data-code]').evaluateAll((trs) => trs.map((tr) => tr.getAttribute('data-code')));
    const beforeAllCodes = await readWatchCodes();
    assert.ok(beforeAllCodes.length >= 2, `watch 全池至少需 2 行股票以验拖拽，当前: ${beforeAllCodes.length}`);
    const [firstAllBefore, secondAllBefore] = beforeAllCodes;
    const expectedAllOrder = [secondAllBefore, firstAllBefore, ...beforeAllCodes.slice(2)];

    // 负控 ①（直测 watch 自身逻辑）：以 .itw-nm 为 target 派发合成 DragEvent('dragstart')，断言 watch 未建立任何行拖拽标记
    const directWatchExcludeHeld = await page.evaluate((code) => {
      const pnl = document.querySelector('.card-host[data-card-key="intraday::intraday.main"] .it-wb-panel[data-wb-panel="watch"]:not([hidden])');
      const tr = pnl?.querySelector(`tr.itw-tr[data-code="${code}"]`);
      const nm = tr?.querySelector('.itw-nm');
      if (!pnl || !tr || !nm) return false;
      nm.dispatchEvent(new DragEvent('dragstart', { bubbles: true, cancelable: true, dataTransfer: new DataTransfer() }));
      const marks = pnl.querySelectorAll('.is-row-dragging, .is-row-drop-before, .is-row-drop-after').length;
      nm.dispatchEvent(new DragEvent('dragend', { bubbles: true, cancelable: true }));
      return marks === 0;
    }, firstAllBefore);
    assert.equal(directWatchExcludeHeld, true, 'watch bindDragReorder 未排除 .itw-nm 合成 dragstart');

    // 负控 ②（用户端到端交互，含上游桌宠投喂控制器挂起 draggable 接管）：真实鼠标拖股名 .itw-nm 不改变行序
    const firstNm = watchPanel.locator(`.itw-tbl tbody tr.itw-tr[data-code="${firstAllBefore}"] .itw-nm`);
    const secondRow = watchPanel.locator(`.itw-tbl tbody tr.itw-tr[data-code="${secondAllBefore}"]`);
    const secondBox = await secondRow.boundingBox();
    assert.ok(secondBox, '未找到次行几何尺寸');
    await firstNm.dragTo(secondRow, {
      targetPosition: { x: Math.min(36, secondBox.width * 0.25), y: secondBox.height * 0.85 },
    });
    assert.deepEqual(await readWatchCodes(), beforeAllCodes, '端到端拖拽股名 .itw-nm 不应改变 watch 行顺序');

    // 分支 A（key === '' 全部分组）：从 .itw-row-grip 拖拽首行至次行下半区 -> 校验 localStorage[""] 与 POST(group="") -> reload 保持
    const dragFirstBelowSecond = async (code0, code1) => {
      const grip = watchPanel.locator(`.itw-tbl tbody tr.itw-tr[data-code="${code0}"] .itw-row-grip`);
      const targetRow = watchPanel.locator(`.itw-tbl tbody tr.itw-tr[data-code="${code1}"]`);
      const gBox = await grip.boundingBox();
      const tBox = await targetRow.boundingBox();
      assert.ok(gBox && tBox, '无法获取 watch 拖拽行几何尺寸');
      await grip.dragTo(targetRow, {
        sourcePosition: { x: gBox.width * 0.5, y: gBox.height * 0.5 },
        targetPosition: { x: Math.min(36, tBox.width * 0.25), y: tBox.height * 0.82 },
      });
    };

    await dragFirstBelowSecond(firstAllBefore, secondAllBefore);
    assert.deepEqual(await readWatchCodes(), expectedAllOrder, 'watch 全部分组拖拽后整表顺序与预期全量数组不一致');

    const lsAfterAll = JSON.parse((await page.evaluate(() => localStorage.getItem('it_watch_row_order'))) || '{}');
    assert.deepEqual(lsAfterAll[''], expectedAllOrder, 'localStorage["it_watch_row_order"][""] 全量顺序不匹配');
    assert.equal(writeLog.reorders.length, 1, '全部分组拖拽预期触发 1 次 /api/p/watchlist/reorder');
    assert.equal(writeLog.reorders[0].group, '', '全部分组 reorder 请求 group 应为空串 ""');
    assert.deepEqual(writeLog.reorders[0].codes, expectedAllOrder, '全部分组 reorder 请求 codes 全量顺序不匹配');

    await page.reload({ waitUntil: 'domcontentloaded' });
    await page.waitForFunction(() => Boolean(document.getElementById('stage-shield')?.hidden));
    await openWatchTabAndWait();
    const afterReloadAllCodes = await readWatchCodes();
    assert.deepEqual(afterReloadAllCodes, expectedAllOrder, 'reload 重进 watch 后全部分组整表顺序未能全量保持');

    const shot1 = path.join(SHOTS_DIR, '01_watch_drag_persisted.png');
    await page.screenshot({ path: shot1 });

    // 分支 B（具名自选分组 key === "stock_default"）：独立真值 key 校验 POST(group="stock_default")，且故意删掉本地桶证明 reload 靠服务端 grp.item_order 回放恢复
    await watchPanel.locator('.itw-grp-trigger[data-watch-drawer="groups"]').click();
    const namedGrpBtn = watchPanel.locator('.itw-drw-main[data-watch-grp="stock_default"]');
    await namedGrpBtn.waitFor({ state: 'visible' });
    await namedGrpBtn.click();
    await page.waitForFunction(() => localStorage.getItem('it_watch_grp_cur') === 'stock_default');

    const beforeNamedCodes = await readWatchCodes();
    assert.ok(beforeNamedCodes.length >= 2, `stock_default 组至少需 2 行股票，当前: ${beforeNamedCodes.length}`);
    const [firstNamed, secondNamed] = beforeNamedCodes;
    const expectedNamedOrder = [secondNamed, firstNamed, ...beforeNamedCodes.slice(2)];

    await dragFirstBelowSecond(firstNamed, secondNamed);
    assert.deepEqual(await readWatchCodes(), expectedNamedOrder, 'stock_default 拖拽后整表顺序不匹配');
    assert.equal(writeLog.reorders.length, 2, '具名组拖拽后预期累计 2 次 /api/p/watchlist/reorder');
    assert.equal(writeLog.reorders[1].group, 'stock_default', '具名组 reorder 请求 group 必须精确等于独立真值 stock_default');
    assert.deepEqual(writeLog.reorders[1].codes, expectedNamedOrder, '具名组 reorder 请求 codes 全量顺序不匹配');

    const lsNamed = JSON.parse((await page.evaluate(() => localStorage.getItem('it_watch_row_order'))) || '{}');
    assert.deepEqual(lsNamed.stock_default, expectedNamedOrder, 'localStorage["it_watch_row_order"]["stock_default"] 顺序不匹配');

    // 刻意清除本地 stock_default 缓存桶后 reload，验证 savedRowOrderFor 确实从 /api/p/watchlist/enriched 的 grp.item_order 恢复
    await page.evaluate(() => {
      const obj = JSON.parse(localStorage.getItem('it_watch_row_order') || '{}');
      delete obj.stock_default;
      localStorage.setItem('it_watch_row_order', JSON.stringify(obj));
    });
    await page.reload({ waitUntil: 'domcontentloaded' });
    await page.waitForFunction(() => Boolean(document.getElementById('stage-shield')?.hidden));
    await openWatchTabAndWait();
    const afterReloadNamedCodes = await readWatchCodes();
    assert.deepEqual(afterReloadNamedCodes, expectedNamedOrder, '清除本地桶后 stock_default 未能从 enriched grp.item_order 恢复拖拽序');

    results.push({
      chain: '1_watch_row_drag_and_reload_persistence',
      ok: true,
      allGroupRowsVerified: afterReloadAllCodes.length,
      allGroupBeforeTop2: [firstAllBefore, secondAllBefore],
      allGroupAfterReloadTop2: afterReloadAllCodes.slice(0, 2),
      namedGroupVerified: 'stock_default',
      namedGroupRowsVerified: afterReloadNamedCodes.length,
      namedGroupServerItemOrderReplayVerified: true,
      interceptedReorders: writeLog.reorders.length,
      screenshot: path.relative(PANEL_ROOT, shot1).replace(/\\/g, '/'),
    });

    // =========================================================================
    // 链路 2：watch 预览图横竖十字准星线（1920 宽屏双图硬断言：分时 + 55日K 高精度坐标、量区 hHidden=true、移回恢复、移出双清）
    // =========================================================================
    await page.waitForFunction(() => {
      const pnl = document.querySelector('.card-host[data-card-key="intraday::intraday.main"] .it-wb-panel[data-wb-panel="watch"]:not([hidden])');
      const empI = pnl?.querySelector('.itw-col-intra .itw-emp-intra');
      const pxI = pnl?.querySelector('.itw-col-intra .itw-px-ln');
      const boxK = pnl?.querySelector('.itw-box-kline');
      const empK = pnl?.querySelector('.itw-col-kline .itw-emp-kline');
      return Boolean(
        empI && empI.hidden
        && pxI && (pxI.getAttribute('d') || '').length > 4
        && boxK && !boxK.hidden
        && empK && empK.hidden,
      );
    }, null, { timeout: 20000 });

    const kBoxVisible = await watchPanel.locator('.itw-box-kline').isVisible();
    assert.equal(kBoxVisible, true, '1920 宽屏视口下 .itw-box-kline 双图右栏必须可见');

    const pvHdBox = await watchPanel.locator('.itw-pv-hd').boundingBox();
    assert.ok(pvHdBox, '未找到 .itw-pv-hd');

    // 分时 241 点离散吸附步长 ~0.41%，55日K 离散吸附步长 ~1.82%：分别按 <=1.2% 与 <=2.0% 高精度阈值硬校验
    const intraCheck = await verifyCrosshairOnColumn(page, '.itw-col-intra', '.itw-cur-intra', '.itw-cur-h-intra', pvHdBox, '分时预览', 1.2);
    const shot2a = path.join(SHOTS_DIR, '02a_watch_crosshair_in.png');
    await page.screenshot({ path: shot2a });

    await page.mouse.move(pvHdBox.x + 24, pvHdBox.y + pvHdBox.height * 0.5, { steps: 6 });
    const intraOut = await intraCheck.readCross();
    assert.equal(intraOut.vVisible, false, '移出分时图后竖准星未清除');
    assert.equal(intraOut.hVisible, false, '移出分时图后横准星未清除');
    assert.equal(intraOut.vHidden && intraOut.hHidden, true, '移出分时图后准星 hidden 属性未置 true');

    const kCheck = await verifyCrosshairOnColumn(page, '.itw-col-kline', '.itw-cur-kline', '.itw-cur-h-kline', pvHdBox, '55日K预览', 2.0);
    const klineHoverPos = { left: kCheck.inPrice.left, top: kCheck.inPrice.top };
    await page.mouse.move(pvHdBox.x + 24, pvHdBox.y + pvHdBox.height * 0.5, { steps: 6 });
    const kOut = await kCheck.readCross();
    assert.equal(kOut.vVisible, false, '移出 55日K 图后竖准星未清除');
    assert.equal(kOut.hVisible, false, '移出 55日K 图后横准星未清除');
    assert.equal(kOut.vHidden && kOut.hHidden, true, '移出 55日K 图后准星 hidden 属性未置 true');

    const shot2b = path.join(SHOTS_DIR, '02b_watch_crosshair_out.png');
    await page.screenshot({ path: shot2b });
    results.push({
      chain: '2_watch_preview_crosshair_in_out',
      ok: true,
      intradayHoverPos: { left: intraCheck.inPrice.left, top: intraCheck.inPrice.top },
      klinePaneVerified: true,
      volumePaneHorzHideVerified: true,
      klineHoverPos,
      screenshots: [
        path.relative(PANEL_ROOT, shot2a).replace(/\\/g, '/'),
        path.relative(PANEL_ROOT, shot2b).replace(/\\/g, '/'),
      ],
    });

    // =========================================================================
    // 链路 3：自选列表「入池以来」列展示、升降序单调性、三击恢复原序 + 无条件 reload 重选 __all__ 持续内存空值注入双向置底
    // =========================================================================
    await page.locator('#rail-tabs .rail-btn[data-card-key="watchlist::watchlist.main"]').click();
    const wlHost = page.locator('.card-host[data-card-key="watchlist::watchlist.main"] .wl-root');
    await wlHost.waitFor({ state: 'visible' });
    await page.waitForFunction(() => document.querySelectorAll('.card-host[data-card-key="watchlist::watchlist.main"] .wl-groups .wl-group[data-gid]').length > 0);

    const selectWatchlistAllList = async () => {
      await wlHost.locator('.wl-groups .wl-group[data-gid="__all__"]').click();
      await page.waitForFunction(() => Boolean(document.querySelector('.card-host[data-card-key="watchlist::watchlist.main"] .wl-groups .wl-group[data-gid="__all__"].is-on')));
      await wlHost.locator('[data-wl-view="list"]').click();
      await page.waitForFunction(() => Boolean(document.querySelector('.card-host[data-card-key="watchlist::watchlist.main"] [data-wl-view="list"].is-on')));
    };

    await selectWatchlistAllList();

    const sinceTh = wlHost.locator('.wl-list-tbl:not(.is-sec-tbl) thead th[data-sort="since"]');
    await sinceTh.waitFor({ state: 'visible' });
    assert.ok(((await sinceTh.textContent()) || '').includes('入池以来'), '表头缺少「入池以来」文案');

    const readSinceState = async (checkTailNulls = true) => {
      const rows = await wlHost.locator('.wl-list-tbl:not(.is-sec-tbl) tbody tr.wl-tr[data-kind="stock"]').evaluateAll((trs) => trs.map((tr) => ({
        code: tr.getAttribute('data-code') || '',
        txt: (tr.querySelector('.wl-sa-pct')?.textContent || '').trim(),
        isEmptyCls: Boolean(tr.querySelector('.wl-sa-pct')?.classList.contains('is-empty')),
      })));
      const parsed = rows.map((r) => parsePctCell(r.txt, r.isEmptyCls));
      assert.ok(
        parsed.every((v) => v === null || !Number.isNaN(v)),
        `入池以来列存在非法或缺失 .is-empty 的单元文本: ${JSON.stringify(rows.filter((_, i) => Number.isNaN(parsed[i])).slice(0, 3))}`,
      );
      if (checkTailNulls) {
        const firstNull = parsed.indexOf(null);
        if (firstNull >= 0) {
          assert.ok(parsed.slice(firstNull).every((v) => v === null), '排序态下空值「—」未统一排在末尾');
        }
      }
      const nullRows = rows.filter((_, i) => parsed[i] === null);
      for (const nr of nullRows) {
        assert.ok(nr.isEmptyCls && nr.txt === '—', `空值行未渲染 .is-empty「—」: ${JSON.stringify(nr)}`);
      }
      return {
        rows,
        parsed,
        codes: rows.map((r) => r.code),
        nums: parsed.filter((v) => v !== null),
        nullRows,
      };
    };

    const initialWl = await readSinceState(false);
    assert.ok(initialWl.codes.length >= 3 && initialWl.nums.length >= 3, '自选有效行数不足 3 行');

    // 第 1 击：降序 ↓
    await sinceTh.click();
    await page.waitForFunction(() => {
      const th = document.querySelector('.card-host[data-card-key="watchlist::watchlist.main"] .wl-list-tbl:not(.is-sec-tbl) thead th[data-sort="since"]');
      return Boolean(th && th.classList.contains('is-on') && (th.textContent || '').includes('↓'));
    });
    const descWl = await readSinceState(true);
    for (let i = 0; i < descWl.nums.length - 1; i += 1) {
      assert.ok(descWl.nums[i] >= descWl.nums[i + 1], `降序违背单调性 idx=${i}: ${descWl.nums[i]} < ${descWl.nums[i + 1]}`);
    }
    assert.ok(descWl.nums[0] > descWl.nums[descWl.nums.length - 1], '降序首尾无区分度');

    const shot3 = path.join(SHOTS_DIR, '03_watchlist_since_added_sort.png');
    await page.screenshot({ path: shot3 });

    // 第 2 击：升序 ↑
    await sinceTh.click();
    await page.waitForFunction(() => {
      const th = document.querySelector('.card-host[data-card-key="watchlist::watchlist.main"] .wl-list-tbl:not(.is-sec-tbl) thead th[data-sort="since"]');
      return Boolean(th && th.classList.contains('is-on') && (th.textContent || '').includes('↑'));
    });
    const ascWl = await readSinceState(true);
    for (let i = 0; i < ascWl.nums.length - 1; i += 1) {
      assert.ok(ascWl.nums[i] <= ascWl.nums[i + 1], `升序违背单调性 idx=${i}: ${ascWl.nums[i]} > ${ascWl.nums[i + 1]}`);
    }
    assert.ok(ascWl.nums[0] < ascWl.nums[ascWl.nums.length - 1], '升序首尾无区分度');

    // 第 3 击：恢复原序（同时核对表头状态与全量行代码顺序 100% 复原）
    await sinceTh.click();
    await page.waitForFunction(() => {
      const host = document.querySelector('.card-host[data-card-key="watchlist::watchlist.main"]');
      const sTh = host?.querySelector('thead th[data-sort="since"]');
      const oTh = host?.querySelector('thead th[data-sort="order"]');
      return Boolean(sTh && !sTh.classList.contains('is-on') && oTh && oTh.classList.contains('is-on'));
    });
    const restoredWl = await readSinceState(false);
    assert.deepEqual(restoredWl.codes, initialWl.codes, '第三次点击后自选列表未恢复至点击前的完整手动序');

    // 无条件执行确定性空值置底专项：选取原本拥有有效数值的首只股票注入缺基准态，reload 重选 __all__ 验证 ↓/↑ 双向置底、空值增量与总行数守恒
    const firstNonNullIdx = initialWl.parsed.findIndex((v) => v !== null);
    assert.ok(firstNonNullIdx >= 0, '未找到可用于空值注入的原本非空样本');
    const injectedNullSampleCode = initialWl.codes[firstNonNullIdx];
    const baseNullCount = initialWl.nullRows.length;

    writeLog.nullInjectTargetCode = injectedNullSampleCode;
    writeLog.nullInjectHitCount = 0;
    writeLog.injectNullActive = true;

    try {
      await page.reload({ waitUntil: 'domcontentloaded' });
      await page.waitForFunction(() => Boolean(document.getElementById('stage-shield')?.hidden));
      await wlHost.waitFor({ state: 'visible' });
      await page.waitForFunction(() => document.querySelectorAll('.card-host[data-card-key="watchlist::watchlist.main"] .wl-groups .wl-group[data-gid]').length > 0);
      await selectWatchlistAllList();
      await sinceTh.waitFor({ state: 'visible' });

      await page.waitForFunction((targetCode) => {
        const tr = document.querySelector(`.card-host[data-card-key="watchlist::watchlist.main"] tr.wl-tr[data-code="${targetCode}"]`);
        const cell = tr?.querySelector('.wl-sa-pct');
        return Boolean(cell && cell.classList.contains('is-empty') && (cell.textContent || '').trim() === '—');
      }, injectedNullSampleCode, { timeout: 10000 });
      assert.ok(writeLog.nullInjectHitCount >= 1, '内存空值拦截桩未被主表请求命中');

      await sinceTh.click(); // ↓
      await page.waitForFunction(() => {
        const th = document.querySelector('.card-host[data-card-key="watchlist::watchlist.main"] thead th[data-sort="since"]');
        return Boolean(th && th.classList.contains('is-on') && (th.textContent || '').includes('↓'));
      });
      const nullDesc = await readSinceState(true);
      assert.equal(nullDesc.codes.length, initialWl.codes.length, '降序空值注入后 __all__ 总行数不守恒');
      assert.equal(nullDesc.nullRows.length, baseNullCount + 1, '降序空值注入后空值行数未精确 +1');
      for (let i = 0; i < nullDesc.nums.length - 1; i += 1) {
        assert.ok(nullDesc.nums[i] >= nullDesc.nums[i + 1], `空值注入后降序数值前缀违背单调性 idx=${i}`);
      }
      const descTailCodes = nullDesc.codes.slice(nullDesc.codes.length - nullDesc.nullRows.length);
      assert.ok(descTailCodes.includes(injectedNullSampleCode), `降序下注入空值行(${injectedNullSampleCode})未落入末尾空值区`);

      await sinceTh.click(); // ↑
      await page.waitForFunction(() => {
        const th = document.querySelector('.card-host[data-card-key="watchlist::watchlist.main"] thead th[data-sort="since"]');
        return Boolean(th && th.classList.contains('is-on') && (th.textContent || '').includes('↑'));
      });
      const nullAsc = await readSinceState(true);
      assert.equal(nullAsc.codes.length, initialWl.codes.length, '升序空值注入后 __all__ 总行数不守恒');
      assert.equal(nullAsc.nullRows.length, baseNullCount + 1, '升序空值注入后空值行数未精确 +1');
      for (let i = 0; i < nullAsc.nums.length - 1; i += 1) {
        assert.ok(nullAsc.nums[i] <= nullAsc.nums[i + 1], `空值注入后升序数值前缀违背单调性 idx=${i}`);
      }
      const ascTailCodes = nullAsc.codes.slice(nullAsc.codes.length - nullAsc.nullRows.length);
      assert.ok(ascTailCodes.includes(injectedNullSampleCode), `升序下注入空值行(${injectedNullSampleCode})未落入末尾空值区`);
    } finally {
      writeLog.injectNullActive = false;
    }

    results.push({
      chain: '3_watchlist_since_added_display_and_sort',
      ok: true,
      totalRows: descWl.codes.length,
      numericRows: descWl.nums.length,
      naturalNullRows: baseNullCount,
      descRange: [descWl.nums[0], descWl.nums[descWl.nums.length - 1]],
      ascRange: [ascWl.nums[0], ascWl.nums[ascWl.nums.length - 1]],
      exactOrderRestoredOn3rdClick: true,
      nullBottomVerified: true,
      injectedNullSampleCode,
      screenshot: path.relative(PANEL_ROOT, shot3).replace(/\\/g, '/'),
    });

    // =========================================================================
    // 链路 4：选股页确认无「超4%弃」徽标
    //   a) 最新 + meta.periods 内全部非最新历史期次 /api/selection（强校验无 error、groups/rows 非空、active_date 匹配）
    //      + 完美图 /map + /rows（强校验 ok=true 且 rows.length === total_matched 无截断）全量递归扫描
    //   b) 离屏 DOM 金丝雀自检（确保禁词检测器对文本与 title/aria-label 具备真实检出能力）
    //   c) stock 与 pc 双模式 × list 与 card 双视图全分组步进滚动（逐组强校验 .sel-stat-cnt b 整数覆盖 + 行内去重徽标正控）
    // =========================================================================
    await page.locator('#rail-tabs .rail-btn[data-card-key="selection::selection.main"]').click();
    const selHost = page.locator('.card-host[data-card-key="selection::selection.main"]');
    await page.waitForFunction(() => {
      const h = document.querySelector('.card-host[data-card-key="selection::selection.main"]');
      return Boolean(h && h.hasAttribute('data-paint-ms') && h.querySelector('.sel-card'));
    });

    await verifySelectionForbiddenDetectorCanary(page);

    const apiAudit = await page.evaluate(async () => {
      const findForbidden = (val, pathKey = '$', out = []) => {
        if (typeof val === 'string') {
          if (val.includes('超4%弃')) out.push(pathKey);
        } else if (Array.isArray(val)) {
          val.forEach((item, idx) => findForbidden(item, `${pathKey}[${idx}]`, out));
        } else if (val && typeof val === 'object') {
          for (const [k, v] of Object.entries(val)) {
            if (k.includes('超4%弃')) out.push(`${pathKey}<key:${k}>`);
            findForbidden(v, `${pathKey}.${k}`, out);
          }
        }
        return out;
      };

      const rLatest = await fetch('/api/selection', { headers: { Accept: 'application/json' } });
      if (rLatest.status !== 200) {
        return { ok: false, reason: `/api/selection status=${rLatest.status}` };
      }
      const latestDoc = await rLatest.json();
      if (latestDoc?.error) {
        return { ok: false, reason: `/api/selection payload error=${latestDoc.error}` };
      }
      const groups = Array.isArray(latestDoc?.groups) ? latestDoc.groups : [];
      const latestRows = groups.reduce((acc, g) => acc + (Array.isArray(g?.rows) ? g.rows.length : 0), 0);
      const hits = findForbidden(latestDoc, 'latest');

      const allPeriods = Array.isArray(latestDoc?.meta?.periods) ? latestDoc.meta.periods : [];
      const nonLatest = allPeriods.filter((p) => p && !p.is_latest && p.date);
      const histPeriodsChecked = [];
      for (const p of nonLatest) {
        const dt = String(p.date);
        const rHist = await fetch(`/api/selection?date=${encodeURIComponent(dt)}`, { headers: { Accept: 'application/json' } });
        if (rHist.status !== 200) {
          return { ok: false, reason: `/api/selection?date=${dt} status=${rHist.status}` };
        }
        const histDoc = await rHist.json();
        if (histDoc?.error) {
          return { ok: false, reason: `/api/selection?date=${dt} payload error=${histDoc.error}` };
        }
        const hGroups = Array.isArray(histDoc?.groups) ? histDoc.groups : [];
        const hRows = hGroups.reduce((acc, g) => acc + (Array.isArray(g?.rows) ? g.rows.length : 0), 0);
        const activeDate = String(histDoc?.meta?.active_date || histDoc?.date || '');
        if (hGroups.length === 0 || hRows === 0 || activeDate !== dt || histDoc?.meta?.is_latest_period !== false) {
          return {
            ok: false,
            reason: `/api/selection?date=${dt} 历史快照载荷失真: groups=${hGroups.length}, rows=${hRows}, activeDate=${activeDate}, isLatest=${histDoc?.meta?.is_latest_period}`,
          };
        }
        findForbidden(histDoc, `hist(${dt})`, hits);
        histPeriodsChecked.push({ date: dt, groups: hGroups.length, rows: hRows });
      }

      const rPcMap = await fetch('/api/p/perfect_chart/map', { headers: { Accept: 'application/json' } });
      if (rPcMap.status !== 200) {
        return { ok: false, reason: `/api/p/perfect_chart/map status=${rPcMap.status}` };
      }
      const pcMapDoc = await rPcMap.json();
      if (!pcMapDoc?.ok) {
        return { ok: false, reason: `/api/p/perfect_chart/map ok=${pcMapDoc?.ok}` };
      }
      findForbidden(pcMapDoc, 'pc_map', hits);

      const rPcRows = await fetch('/api/p/perfect_chart/rows?strategy=ALL&min_score=0&exclude_dirty=0&limit=6000', {
        headers: { Accept: 'application/json' },
      });
      if (rPcRows.status !== 200) {
        return { ok: false, reason: `/api/p/perfect_chart/rows status=${rPcRows.status}` };
      }
      const pcRowsDoc = await rPcRows.json();
      const pcTotalRows = Array.isArray(pcRowsDoc?.rows) ? pcRowsDoc.rows.length : 0;
      const pcTotalMatched = Number(pcRowsDoc?.total_matched ?? -1);
      if (!pcRowsDoc?.ok || pcTotalRows <= 0 || pcTotalRows !== pcTotalMatched) {
        return {
          ok: false,
          reason: `/api/p/perfect_chart/rows 完整性失败: ok=${pcRowsDoc?.ok}, rows=${pcTotalRows}, total_matched=${pcTotalMatched}`,
        };
      }
      findForbidden(pcRowsDoc, 'pc_rows', hits);

      return {
        ok: true,
        groupCount: groups.length,
        latestRows,
        nonLatestAvailable: nonLatest.length,
        histPeriodsChecked,
        pcTotalRows,
        pcTotalMatched,
        hits,
      };
    });

    assert.equal(apiAudit.ok, true, `选股相关 API 审计失败: ${apiAudit.reason || JSON.stringify(apiAudit)}`);
    assert.ok(apiAudit.groupCount > 0 && apiAudit.latestRows > 0, `/api/selection 返回空选股数据: ${JSON.stringify(apiAudit)}`);
    if (apiAudit.nonLatestAvailable > 0) {
      assert.equal(apiAudit.histPeriodsChecked.length, apiAudit.nonLatestAvailable, '未完整核验 meta.periods 中全部非最新历史期次快照');
    }
    assert.equal(apiAudit.hits.length, 0, `选股/完美图 API JSON 检出「超4%弃」: ${apiAudit.hits.slice(0, 5).join(', ')}`);

    const stockListSweep = await sweepSelectionModeAndView(page, selHost, 'stock', 'list');
    const stockCardSweep = await sweepSelectionModeAndView(page, selHost, 'stock', 'card');
    const pcListSweep = await sweepSelectionModeAndView(page, selHost, 'pc', 'list');
    const pcCardSweep = await sweepSelectionModeAndView(page, selHost, 'pc', 'card');

    // 切回规则选股首组首屏留存清晰验收截图
    await selHost.locator('.sel-modebtn[data-mode="stock"]').click();
    await page.waitForFunction(() => Boolean(document.querySelector('.card-host[data-card-key="selection::selection.main"] .sel-modebtn[data-mode="stock"].on')));
    await selHost.locator('.sel-tabs button').first().click();
    await page.evaluate(() => { const vp = document.querySelector('.sel-vp'); if (vp) vp.scrollTop = 0; });
    await page.evaluate(() => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r))));

    const shot4 = path.join(SHOTS_DIR, '04_selection_no_over4_badge.png');
    await page.screenshot({ path: shot4 });

    results.push({
      chain: '4_selection_no_over4pct_abandon_badge',
      ok: true,
      detectorCanaryVerified: true,
      apiGroups: apiAudit.groupCount,
      apiRows: apiAudit.latestRows,
      histPeriodsChecked: apiAudit.histPeriodsChecked,
      pcApiRowsChecked: apiAudit.pcTotalRows,
      pcApiTotalMatched: apiAudit.pcTotalMatched,
      stockList: stockListSweep,
      stockCard: stockCardSweep,
      pcList: pcListSweep,
      pcCard: pcCardSweep,
      deduplicatedRowBadgesTotal:
        stockListSweep.deduplicatedRowBadges
        + stockCardSweep.deduplicatedRowBadges
        + pcListSweep.deduplicatedRowBadges
        + pcCardSweep.deduplicatedRowBadges,
      pcModeChecked: pcListSweep.nonEmptyTabs > 0 && pcCardSweep.nonEmptyTabs > 0,
      screenshot: path.relative(PANEL_ROOT, shot4).replace(/\\/g, '/'),
    });

    // 先完整关闭 context 与 browser 以排空 teardown 窗口期事件，再做最终零异常断言与原子 passed 落盘
    await context.close();
    await browser.close();
    browser = null;

    assert.equal(writeLog.unexpectedWrites.length, 0, `捕获到未授权的写接口请求: ${JSON.stringify(writeLog.unexpectedWrites)}`);
    assert.equal(writeLog.routeErrors.length, 0, `路由拦截器内部异常: ${writeLog.routeErrors.join(' | ')}`);
    assert.equal(server5xx.length, 0, `运行期出现服务端 5xx 响应: ${server5xx.join(' | ')}`);
    assert.equal(pageErrors.length, 0, `页面运行期出现未捕获 JS 异常: ${pageErrors.join(' | ')}`);

    const summary = {
      ok: true,
      status: 'passed',
      runId: RUN_ID,
      baseUrl: BASE_URL,
      coreVersion: doctor.version,
      healthyPlugins: doctor.pluginCount,
      chromiumExecutable: executablePath || 'playwright-default',
      finishedAt: new Date().toISOString(),
      interceptedWrites: writeLog.intercepted,
      stubbedBackgroundSyncs: writeLog.stubbedBackgroundSyncs,
      pageErrorsCount: pageErrors.length,
      server5xxCount: server5xx.length,
      results,
    };
    writeSummaryAtomic(SHOTS_DIR, summary, RUN_ID);
    console.log(JSON.stringify(summary, null, 2));
  } catch (err) {
    if (browser) {
      await browser.close().catch(() => {});
      browser = null;
    }
    writeSummaryBestEffort(SHOTS_DIR, {
      ok: false,
      status: 'failed',
      runId: RUN_ID,
      baseUrl: BASE_URL,
      failedAt: new Date().toISOString(),
      error: String(err?.stack || err),
      interceptedWrites: writeLog.intercepted,
      unexpectedWrites: writeLog.unexpectedWrites,
      routeErrors: writeLog.routeErrors,
      pageErrors,
      server5xx,
      partialResults: results,
    });
    throw err;
  }
}

run().catch((err) => {
  console.error('[UI_SMOKE_FAIL]', err?.stack || err);
  process.exitCode = 1;
});
