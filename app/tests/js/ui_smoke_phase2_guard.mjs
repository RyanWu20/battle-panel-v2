// panel-v2 UI 验收二期 · Playwright 运行环境探测、原子摘要落盘与按用例授权的零写穿路由守卫（<= 600 行）
import assert from 'node:assert/strict';
import crypto from 'node:crypto';
import fs from 'node:fs';
import { createRequire } from 'node:module';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

export const HERE = path.dirname(fileURLToPath(import.meta.url));
export const PANEL_ROOT = path.resolve(HERE, '..', '..', '..');
export const WS_ROOT = path.resolve(PANEL_ROOT, '..', '..');

export function argVal(flag, fallback) {
  const idx = process.argv.indexOf(flag);
  return (idx >= 0 && process.argv[idx + 1]) ? process.argv[idx + 1] : fallback;
}

export function resolvePanelOutDir() {
  if (process.env.PANEL_V2_OUT_DIR) return path.resolve(process.env.PANEL_V2_OUT_DIR);
  if (process.env.PANEL_V2_DATA_DIR) return path.join(path.resolve(process.env.PANEL_V2_DATA_DIR), 'panel_v2');
  return path.join(WS_ROOT, 'data', 'panel_v2');
}

export function isTruthyQueryFlag(searchParams, key) {
  if (!searchParams || !searchParams.has(key)) return false;
  const allVals = searchParams.getAll(key);
  return allVals.some((raw) => {
    const norm = String(raw ?? '').trim().toLowerCase();
    return !['', '0', 'false', 'no', 'off'].includes(norm);
  });
}

export function loadPlaywright() {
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
  throw new Error('未找到 playwright-core / playwright 客户端库，请确认工作区 node_modules 已就绪');
}

export function resolveChromiumExecutable() {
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

export function writeSummaryAtomic(shotsDir, payload, expectedRunId = '') {
  fs.mkdirSync(shotsDir, { recursive: true });
  const target = path.join(shotsDir, 'summary.json');
  if (expectedRunId && fs.existsSync(target)) {
    const cur = JSON.parse(fs.readFileSync(target, 'utf8'));
    assert.equal(cur?.runId, expectedRunId, `并发 summary.json 代际冲突: 磁盘=${cur?.runId}, 当前=${expectedRunId}`);
  }
  const tmp = path.join(shotsDir, `summary.json.${process.pid}.${crypto.randomBytes(2).toString('hex')}.tmp`);
  fs.writeFileSync(tmp, JSON.stringify(payload, null, 2) + '\n', 'utf8');
  fs.renameSync(tmp, target);
}

export function writeSummaryBestEffort(shotsDir, payload) {
  try {
    writeSummaryAtomic(shotsDir, payload);
  } catch {
    // avoid masking original failure if disk IO fails during crash handler
  }
}

export function prepareArtifactsDir(shotsDir, runId, baseUrl) {
  fs.mkdirSync(shotsDir, { recursive: true });
  for (const name of fs.readdirSync(shotsDir)) {
    if (/^(?:0\d[a-z]?_.*\.png|trace\.json|summary\.json(?:\..*\.tmp)?)$/.test(name)) {
      fs.rmSync(path.join(shotsDir, name), { force: true });
    }
  }
  writeSummaryAtomic(shotsDir, {
    ok: false,
    status: 'running',
    runId,
    baseUrl,
    startedAt: new Date().toISOString(),
  });
}

export async function preflightDoctor(baseUrl, requiredPlugins) {
  const res = await fetch(`${baseUrl}/api/health`, {
    headers: { Accept: 'application/json' },
    signal: AbortSignal.timeout(10000),
  });
  assert.equal(res.status, 200, `${baseUrl}/api/health HTTP 状态异常: ${res.status}`);
  const health = await res.json();
  assert.equal(health?.ok, true, `${baseUrl}/api/health 返回 ok !== true`);
  for (const reqPlugin of requiredPlugins) {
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

export function cleanFulfillHeaders(rawHeaders) {
  const out = {};
  for (const [k, v] of Object.entries(rawHeaders || {})) {
    const lk = k.toLowerCase();
    if (lk === 'content-length' || lk === 'content-encoding' || lk === 'transfer-encoding') continue;
    out[k] = v;
  }
  out['content-type'] = 'application/json; charset=utf-8';
  return out;
}

export function buildFactorCookFixture(factors = []) {
  const fList = Array.isArray(factors) && factors.length ? factors.slice(0, 3) : ['dl_dist_to_fast', 'vol_atr_norm_14'];
  const baseCurves = {
    dates: ['2026-01-05', '2026-06-30', '2026-12-30'],
    q_navs: [
      [1.0, 0.97, 0.94],
      [1.0, 0.99, 0.98],
      [1.0, 1.01, 1.03],
      [1.0, 1.04, 1.08],
      [1.0, 1.09, 1.18],
    ],
    excess_nav: [1.0, 1.06, 1.15],
  };
  const mkDish = (id, title, sub, hDays, grade, badge, ex, dd) => ({
    dish_id: id,
    title,
    subtitle: sub,
    dish_factors: fList,
    horizon_days: hDays,
    sample_days: 242,
    grade,
    status_gate: grade === 'SIGNATURE' ? 'PASS' : 'WARN_OVERFIT',
    badge_text: badge,
    guard_badge: '✓ 有效样本 N=242天 · 防过拟合置信 96%（冒烟桩接夹具）',
    guard_passed: grade === 'SIGNATURE',
    story: '二期 UI 冒烟确定性回放夹具，零触达服务端 trials 计数器。',
    metrics: {
      ann_excess_return: ex,
      excess_max_dd: dd,
      valid_days: 242,
      ic_mean: 0.0325,
      dsr: 0.96,
      n_trials: 1,
      ann_one_way_turnover: 16.2,
    },
    q_terminal_returns: [-0.06, -0.02, 0.03, 0.08, 0.18],
    tradability_audit: { blocked_buy_ratio: 0.007, delayed_sell_ratio: 0.003, avg_invested_share: 0.91 },
    ic_decay: { '1': 0.027, '5': 0.033, '10': 0.028, '20': 0.021 },
    curves: baseCurves,
  });
  return {
    ok: true,
    stubbed: true,
    elapsed_ms: 18,
    recommended_dish_id: 'fast_stir',
    matched_pets: [{ pet_name: '鲸鱼娘' }],
    dishes: [
      mkDish('fast_stir', '⚡ 快炒短打 · 拿5天', '全市场轮动触发', 5, 'SIGNATURE', '🏆 招牌好配方', 0.156, -0.064),
      mkDish('slow_stew', '🍲 慢炖波段 · 拿10天', '中期换手压降', 10, 'SIGNATURE', '🏆 招牌好配方', 0.131, -0.058),
      mkDish('weather_special', '🌤️ 择时特调 · 拿5天', '多头/震荡环境触发', 5, 'WARN_OVERFIT', '⚠️ 样本偏窄', 0.094, -0.049),
    ],
  };
}

export function createPhase2GuardState() {
  return {
    intercepted: [],
    unexpectedWrites: [],
    canaryBlockedWrites: [],
    forbiddenPluginHits: [],
    routeErrors: [],
    stubbedBackgroundSyncs: 0,
    stubbedAmvRefreshes: 0,
    stubbedKlineSettingsPuts: 0,
    klineSettingsPutPayloads: [],
    factorCookPayloads: [],
    dashboardCanceledOrders: [],
    allowKlineSettingsPut: false,
    allowFactorCookOnce: false,
    expectedDashboardCancelId: '',
    expectCanaryBlockPath: '',
    injectDashboardActiveOrder: false,
    failReviewPaperOnce: false,
    reviewPaperFaultInjected: 0,
  };
}

export async function installPhase2WriteGuard(context, baseOrigin, gs) {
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

    if (urlObj.origin !== baseOrigin) {
      if (method === 'GET' || method === 'HEAD' || method === 'OPTIONS') {
        await route.continue();
      } else {
        gs.unexpectedWrites.push({ method, pathname: req.url(), reason: 'cross_origin_write' });
        await route.abort('blockedbyclient');
      }
      return;
    }

    const { pathname, searchParams } = urlObj;
    if (/^\/(?:api\/p|plugins)\/(?:concept|event)(?:\/|$)/.test(pathname)) {
      gs.forbiddenPluginHits.push(`${method} ${pathname}`);
      await route.abort('blockedbyclient');
      return;
    }

    try {
      if (method === 'GET' || method === 'HEAD' || method === 'OPTIONS') {
        if (isTruthyQueryFlag(searchParams, 'refresh') || isTruthyQueryFlag(searchParams, 'force')) {
          gs.unexpectedWrites.push({ method, pathname: `${pathname}${urlObj.search}`, reason: 'expensive_refresh_query' });
          await route.abort('blockedbyclient');
          return;
        }
        if (method === 'GET' && pathname === '/api/review.md' && isTruthyQueryFlag(searchParams, 'paper') && gs.failReviewPaperOnce) {
          gs.failReviewPaperOnce = false;
          gs.reviewPaperFaultInjected += 1;
          await route.fulfill({
            status: 502,
            contentType: 'application/json; charset=utf-8',
            body: JSON.stringify({ ok: false, detail: 'synthetic_paper_sidecar_502_canary' }),
          });
          return;
        }
        if (
          method === 'GET'
          && pathname === '/api/ledger'
          && (searchParams.get('mode') || 'paper') === 'paper'
          && gs.injectDashboardActiveOrder
        ) {
          const resp = await route.fetch();
          const doc = await resp.json();
          if (doc && typeof doc === 'object') {
            doc.ok = doc.ok !== false;
            doc.book = doc.book && typeof doc.book === 'object' ? doc.book : {};
            const act = Array.isArray(doc.book.active) ? doc.book.active.slice() : [];
            act.unshift({
              id: 'SYNTH_ORD_001',
              kind: 'order',
              raw_status: 'ACTIVE',
              status: '已报待成',
              time: '14:35:00',
              code: '600519.SH',
              name: '贵州茅台',
              side: 'BUY',
              price: 1500.0,
              qty: 100,
            });
            doc.book.active = act;
          }
          await route.fulfill({
            status: resp.status(),
            headers: cleanFulfillHeaders(resp.headers()),
            body: JSON.stringify(doc),
          });
          return;
        }
        await route.continue();
        return;
      }

      let payload = null;
      try { payload = req.postDataJSON(); } catch { payload = req.postData() || null; }
      const keys = (payload && typeof payload === 'object' && !Array.isArray(payload)) ? Object.keys(payload) : [];
      gs.intercepted.push({ method, pathname, keys });

      if (method === 'POST' && pathname === '/api/p/ths_sync/sync') {
        gs.stubbedBackgroundSyncs += 1;
        await route.fulfill({
          status: 200,
          contentType: 'application/json; charset=utf-8',
          body: JSON.stringify({ ok: true, stubbed: true, details: [], pending_confirm: {}, panel_changed: false }),
        });
        return;
      }
      if (method === 'POST' && pathname === '/api/amv_refresh') {
        gs.stubbedAmvRefreshes += 1;
        await route.fulfill({
          status: 200,
          contentType: 'application/json; charset=utf-8',
          body: JSON.stringify({ ok: true, stubbed: true }),
        });
        return;
      }
      if (method === 'PUT' && pathname === '/api/kline-indicator-settings' && gs.allowKlineSettingsPut) {
        gs.stubbedKlineSettingsPuts += 1;
        gs.klineSettingsPutPayloads.push(payload);
        await route.fulfill({
          status: 200,
          contentType: 'application/json; charset=utf-8',
          body: JSON.stringify({ ok: true, stubbed: true }),
        });
        return;
      }
      if (method === 'POST' && pathname === '/api/p/factor/cook' && gs.allowFactorCookOnce) {
        gs.allowFactorCookOnce = false;
        gs.factorCookPayloads.push(payload);
        await route.fulfill({
          status: 200,
          contentType: 'application/json; charset=utf-8',
          body: JSON.stringify(buildFactorCookFixture(payload?.factors)),
        });
        return;
      }
      if (
        method === 'POST'
        && pathname === '/api/order/cancel'
        && gs.expectedDashboardCancelId
        && payload?.order_id === gs.expectedDashboardCancelId
      ) {
        const expectedId = gs.expectedDashboardCancelId;
        gs.expectedDashboardCancelId = '';
        gs.dashboardCanceledOrders.push(payload);
        gs.injectDashboardActiveOrder = false;
        await route.fulfill({
          status: 200,
          contentType: 'application/json; charset=utf-8',
          body: JSON.stringify({ ok: true, stubbed: true, order_id: expectedId }),
        });
        return;
      }
      if (gs.expectCanaryBlockPath && pathname === gs.expectCanaryBlockPath) {
        gs.expectCanaryBlockPath = '';
        gs.canaryBlockedWrites.push({ method, pathname });
        await route.abort('blockedbyclient');
        return;
      }

      gs.unexpectedWrites.push({ method, pathname });
      await route.abort('blockedbyclient');
    } catch (err) {
      gs.routeErrors.push(`${method} ${pathname}: ${err?.message || err}`);
      await route.abort('failed').catch(() => {});
    }
  });
}
