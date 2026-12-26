// sector 全量排行 v2.1 离线 JSDOM 单测（动态双榜标题、微数据条、五维快筛+L2/L3大类目录折叠、全量宽表左表右舱、PIT历史日期联动、50行分页与悬停铁律）
import test from 'node:test';
import assert from 'node:assert/strict';
import { existsSync } from 'node:fs';
import { createRequire } from 'node:module';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

const HERE = dirname(fileURLToPath(import.meta.url));

function loadJsdom() {
  const req = createRequire(import.meta.url);
  try { return req('jsdom'); } catch { /* climb */ }
  let cur = HERE;
  while (true) {
    const cand = join(cur, 'node_modules', 'jsdom');
    if (existsSync(cand)) return req(cand);
    const parent = dirname(cur);
    if (parent === cur) break;
    cur = parent;
  }
  throw new Error('找不到 jsdom 模块');
}

function installDom() {
  const { JSDOM } = loadJsdom();
  const dom = new JSDOM('<!doctype html><html><head></head><body><div id="host"></div></body></html>', { url: 'http://127.0.0.1:8810/' });
  globalThis.window = dom.window;
  globalThis.document = dom.window.document;
  globalThis.Node = dom.window.Node;
  globalThis.HTMLElement = dom.window.HTMLElement;
  globalThis.CustomEvent = dom.window.CustomEvent;
  globalThis.MouseEvent = dom.window.MouseEvent;
  globalThis.KeyboardEvent = dom.window.KeyboardEvent;
  globalThis.getComputedStyle = dom.window.getComputedStyle;
  return dom;
}

function buildMockEnv(totalL2 = 62) {
  const dates = Array.from({ length: 25 }, (_, i) => `2026-11-${String(i + 1).padStart(2, '0')}`);
  const l1Pool = ['通信', '计算机', '电力设备', '机械设备'];
  const l2Catalog = Array.from({ length: totalL2 }, (_, i) => ({
    code: `88${String(1101 + i)}.TI`,
    name: i === 0 ? '半导体' : (i === 1 ? '通信设备' : (i === 2 ? '光学光电子' : (i === 3 ? '走坏退潮块' : `二级行业${i}`))),
    level: 'L2',
    l1: i < 12 ? '电子' : l1Pool[i % l1Pool.length],
    exclude: false,
    n_members: 40 + (i % 20),
  }));
  const l3Catalog = [
    { code: '884001.TI', name: '数字芯片设计', level: 'L3', l1: '电子', exclude: false, n_members: 35 },
    { code: '884002.TI', name: '光模块制造', level: 'L3', l1: '通信', exclude: false, n_members: 18 },
  ];
  const apiLog = [];

  const api = {
    async get(p) {
      apiLog.push(p);
      if (p === '/catalog') return { l2: l2Catalog, l3: l3Catalog, concept: [], index: [] };
      if (p.startsWith('/rank_recent?level=L3')) {
        return {
          dates,
          codes: l3Catalog.map((x) => x.code),
          total: dates.map(() => 1e12),
          weight: dates.map((_, di) => [16000 + di * 200, 14000 + di * 150]),
        };
      }
      if (p.startsWith('/rank_recent')) {
        return {
          dates,
          codes: l2Catalog.map((x) => x.code),
          total: dates.map(() => 1e12),
          weight: dates.map((_, di) => l2Catalog.map((__, j) => 15000 + (totalL2 - j) * 180 + di * (j === 0 ? 420 : (j === 3 ? -320 : (totalL2 - j) * 8)))),
        };
      }
      if (p.startsWith('/board_flow')) {
        const fc = {}, fm = {}, md = {}, rp = {}, ap = {}, bl = {};
        l2Catalog.forEach((m, i) => {
          fc[m.code] = (30 - i) * 0.2;
          fm[m.code] = i === 1 ? 88000 : (i === 0 ? 54000 : (i === 3 ? -46000 : (20 - i) * 1500));
          md[m.code] = 3;
          ap[m.code] = i === 0 ? 4.6 : (i === 1 ? 3.8 : (i === 2 ? 3.2 : (i === 3 ? -3.5 : 0.6)));
          rp[m.code] = i === 0 ? 1.8 : (i === 1 ? 3.4 : (i === 2 ? 1.5 : (i === 3 ? -3.1 : 0.5)));
          bl[m.code] = i < 15;
        });
        l3Catalog.forEach((m, i) => {
          fc[m.code] = 3.2 - i; fm[m.code] = 25000; md[m.code] = 3; ap[m.code] = 3.5; rp[m.code] = 1.9; bl[m.code] = true;
        });
        return { flow_calc: fc, flow_main: fm, main_days: md, real_pct: rp, amv_pct: ap, bull: bl, st: {} };
      }
      if (p === '/mainline') {
        return {
          available: true,
          version: 'v3',
          asof: '2026-11-25',
          amv_regime: { state: '多', asof: '2026-11-25' },
          mkt_state3: '多',
          macro_themes: [],
          sectors: [
            { code: '881101.TI', name: '半导体', level: 'L2', grade: 'S', label: '主升', badge_key: 'accel', lifecycle_stage: 'MAIN_UP', mainline_score: 92.4, days_in_pool: 5 },
            { code: '881102.TI', name: '通信设备', level: 'L2', grade: 'A', label: '起势', badge_key: 'watch', lifecycle_stage: 'EMERGING', mainline_score: 83.0, days_in_pool: 2 },
            { code: '881104.TI', name: '走坏退潮块', level: 'L2', grade: 'C', label: '走坏', badge_key: 'broken', lifecycle_stage: 'TRUE_BROKEN', mainline_score: 35.0, cooldown_left: 4 },
          ],
          by_code: {
            '881101.TI': { code: '881101.TI', name: '半导体', level: 'L2', grade: 'S', label: '主升', badge_key: 'accel' },
            '881102.TI': { code: '881102.TI', name: '通信设备', level: 'L2', grade: 'A', label: '起势', badge_key: 'watch' },
            '881104.TI': { code: '881104.TI', name: '走坏退潮块', level: 'L2', grade: 'C', label: '走坏', badge_key: 'broken' },
          },
        };
      }
      if (p.startsWith('/series')) {
        const u = new URL('http://x' + p);
        const qDate = u.searchParams.get('date') || '2026-11-25';
        const cut = dates.filter((d) => d <= qDate).slice(-10);
        return {
          code: u.searchParams.get('code'), level: 'L2', ma_n: 10, n_members: 48,
          dates: cut,
          amv: cut.map((_, idx) => 300 + idx * 14),
          ma: cut.map((_, idx) => 292 + idx * 11),
          amv_pct: 4.6, real_pct: 1.8, flow_main: 54000,
        };
      }
      if (p.startsWith('/contrib')) {
        return {
          ok: true, amv_pct: 4.6, px_pct: 1.8,
          struct: { n_calc: 46, breadth: 69.5, eff_n: 16.8, top1: 21.0 },
          parts: { px: 1.8, sh: 0, act: 1.2, new: 0, susp: 0, den: -0.2, total: 2.8 },
        };
      }
      if (p.startsWith('/members/')) {
        const isComm = p.includes('881102.TI');
        return {
          n: 3, n_total: 46, full: true,
          rows: isComm
            ? [
                { stock_code: '300308.SZ', stock_name: '中际旭创 300308', amt_avg: 950, real_pct: 4.5, main_flow: 42000, sigs: ['B2'], role: { key: 'core', label: '军' } },
                { stock_code: '300502.SZ', stock_name: '新易盛', amt_avg: 710, real_pct: 6.2, main_flow: 33000, sigs: ['LP_TREND'], role: { key: 'leader', label: '龙' } },
              ]
            : [
                { stock_code: '688981.SH', stock_name: '中芯国际(688981)', amt_avg: 890, real_pct: 2.1, main_flow: 38000, sigs: ['B1_Y'], sigs_date: '2026-11-25', role: { key: 'core', label: '军' } },
                { stock_code: '688041.SH', stock_name: '海光信息', amt_avg: 640, real_pct: 5.4, main_flow: 29000, sigs: ['B2'], sigs_date: '2026-11-15', role: { key: 'leader', label: '龙' } },
              ],
        };
      }
      if (p === '/api/p/score/map') return { available: true, asof: '2026-11-25', map: { '688981': [83.0, 'S'], '688041': [80.5, 'A'], '300308': [86.0, 'S'], '300502': [82.0, 'A'] } };
      if (p === '/api/p/score/sector_map') return { available: true, map: {} };
      if (p === '/api/p/perfect_chart/badges') return { available: true, asof: '2026-11-25', badges: { '688981': ['BRICK', 87.2, 'S', 'P1'] }, protos: {}, res: {} };
      if (p === '/api/concept.json') return { ok: true, active: [], watch: [], chain: [], archived: [] };
      return {};
    },
  };
  return { api, apiLog, dates };
}

test('全量排行 v2.1：双榜动态标题+微数据条、五维快筛+大类折叠+光标保护、全量宽表左表右舱+PIT历史联动+悬停铁律', async () => {
  installDom();
  const feMod = (await import('../../frontend.js')).default;
  const card = Object.create(feMod.cards[0]);
  const host = document.getElementById('host');
  const { api, apiLog } = buildMockEnv(62);

  await card.mount(host, { api, card: { id: 'sector.board', args: { view: 'table' } } });
  await new Promise((r) => setTimeout(r, 30));

  // ① split 双榜模式：标题随 sortKey 与 winN 动态联动 + 双向微数据条 + 保留既有 DOM 契约
  assert.equal(card.tableLayout, 'split');
  const getSplitTitles = () => [...host.querySelectorAll('.panels .panel .panel-hd .panel-title-tx')].map((n) => n.textContent.trim());
  assert.deepEqual(getSplitTitles(), ['二级行业 · 3日权重变化 前10%', '二级行业 · 3日权重变化 后10%']);
  assert.ok(host.querySelector('.panel-in .delta.rk-bar-pos')?.getAttribute('style')?.includes('--rk-bar-w:'), '前10%激活列应注入正向微数据条宽度变量');
  assert.ok(host.querySelector('.panel-out .delta.rk-bar-neg')?.getAttribute('style')?.includes('--rk-bar-w:'), '后10%激活列应注入反向微数据条宽度变量');

  // 点击表头切换「主力净流入」排序 + 切换「5天」周期：双榜标题与列头周期文案同步刷新
  host.querySelector('.panel-in .col-hd button.th[data-k="main"]').click();
  assert.deepEqual(getSplitTitles(), ['二级行业 · 3日主力净流入 前10%', '二级行业 · 3日主力净流入 后10%']);
  const p5Btn = [...card.periodSeg.querySelectorAll('.seg-btn')].find((b) => b.textContent.trim() === '5天');
  p5Btn.click();
  await new Promise((r) => setTimeout(r, 25));
  assert.deepEqual(getSplitTitles(), ['二级行业 · 5日主力净流入 前10%', '二级行业 · 5日主力净流入 后10%']);
  assert.equal(host.querySelector('.panel-in .col-hd button.th[data-k="d"]').textContent.trim(), '5日Δpp');

  // ② 切换至「全量宽表工作台」：50行分页 + [展开全表 (62)] + 五维快筛 + 本表搜索光标保护 + L2 一级大类折叠过滤
  const fullBtn = [...host.querySelectorAll('.st-seg .seg-btn')].find((b) => b.textContent.trim() === '全量宽表工作台');
  fullBtn.click();
  await new Promise((r) => setTimeout(r, 25));
  assert.equal(card.tableLayout, 'full');
  assert.equal(host.querySelectorAll('.rk-tbl tbody tr.rk-row').length, 50, '默认每页 50 行轻量分页');
  const showAllBtn = host.querySelector('[data-rk-show-all]');
  assert.ok(showAllBtn && showAllBtn.textContent.includes('展开全表 (62)'));
  showAllBtn.click();
  assert.equal(host.querySelectorAll('.rk-tbl tbody tr.rk-row').length, 62, '展开全表应渲染全部 62 个二级行业');

  // 五维快筛计数与精准过滤（62 总池：仅主线=2 [半导体+通信设备]，双轨多头=15，暗中吸筹=2 [半导体 4.6-1.8=2.8, 光学光电子 3.2-1.5=1.7]，剔走坏=61）
  const qnOf = (k) => Number(host.querySelector(`[data-rk-filter="${k}"] .qn`)?.textContent);
  assert.equal(qnOf('all'), 62);
  assert.equal(qnOf('active'), 2);
  assert.equal(qnOf('bull_only'), 15);
  assert.equal(qnOf('diverge_in'), 2);
  assert.equal(qnOf('no_broken'), 61);

  host.querySelector('[data-rk-filter="diverge_in"]').click();
  assert.equal(host.querySelectorAll('.rk-tbl tbody tr.rk-row').length, 2, '暗中吸筹应精准筛出 amv_pct>0 且 amv-real>=1.2 的板块');
  host.querySelector('[data-rk-reset]').click();
  assert.equal(host.querySelectorAll('.rk-tbl tbody tr.rk-row').length, 62);

  // L2 一级大类折叠条：默认收起，点 [大类目录 ▾] 展开，点「电子」精准过滤 12 个电子二级行业
  assert.equal(card.l1Box.hidden, true, 'L2 默认紧凑折叠一级大类栏');
  const l1Toggle = host.querySelector('[data-rk-l1-toggle]');
  assert.ok(l1Toggle && !l1Toggle.hidden);
  l1Toggle.click();
  assert.equal(card.l1Box.hidden, false, '点击后展开 L2 一级大类胶囊栏');
  const elecChip = card.l1Dir.querySelector('.chip[data-l1="电子"]');
  assert.ok(elecChip && elecChip.textContent.includes('12'));
  elecChip.click();
  assert.equal(card.drillL1, '电子');
  assert.equal(host.querySelectorAll('.rk-tbl tbody tr.rk-row').length, 12);

  // 本表即时搜索框输入时焦点与光标不丢失
  const rkInp = host.querySelector('[data-rk-search]');
  rkInp.focus();
  rkInp.value = '半导';
  rkInp.setSelectionRange(2, 2);
  rkInp.dispatchEvent(new window.Event('input', { bubbles: true }));
  assert.equal(document.activeElement, rkInp, '输入重绘后搜索框焦点不得丢失');
  assert.equal(rkInp.selectionStart, 2, '输入重绘后光标位置不得跳动');
  assert.equal(host.querySelectorAll('.rk-tbl tbody tr.rk-row').length, 1);
  host.querySelector('[data-rk-reset]').click();
  assert.equal(card.drillL1, null);
  assert.equal(card.rkQuery, '');

  // ③ 左表右舱免弹窗解剖 + [深潜 ↗] 全屏弹窗 + 窄屏内联折叠 + 个股悬停锚点铁律 + 历史日期 dayB PIT 透传
  const rows = host.querySelectorAll('.rk-tbl tbody tr.rk-row');
  const targetRow = [...rows].find((r) => r.dataset.code === '881101.TI');
  targetRow.click();
  await new Promise((r) => setTimeout(r, 30));
  assert.equal(document.getElementById('sector-modal'), null, '左键单击宽表行严禁弹出全屏遮罩 #sector-modal');
  const dockIsp = host.querySelector('.rk-detail-dock [data-sec-inspector]');
  const inlineIsp = host.querySelector('tr.rk-inline-row.is-open [data-sec-inspector]');
  assert.ok(dockIsp && dockIsp.textContent.includes('半导体') && dockIsp.textContent.includes('中芯国际'));
  assert.ok(inlineIsp && inlineIsp.querySelectorAll('.isp-pbar').length >= 5, '<1080px 窄屏内联解剖舱必须同步完成数据水合');

  // 悬停与零裸码铁律：宽表行与观察台行均不得挂 data-open-kline，仅 .isp-stk-link 挂载且无 6 位代码裸露
  for (const tr of host.querySelectorAll('tr.rk-row')) assert.equal(tr.hasAttribute('data-open-kline'), false);
  for (const sr of dockIsp.querySelectorAll('.isp-stk-row')) {
    assert.equal(sr.hasAttribute('data-open-kline'), false);
    assert.equal(/\d{6}/.test(sr.querySelector('.isp-stk-nm').textContent), false, '剥离括号/尾缀 6 位股票代码防裸露');
    assert.ok(sr.querySelector('.isp-stk-link')?.getAttribute('data-open-kline'));
  }

  // 历史日期 dayB 回退：右舱 /series、/contrib、/members 请求必须携带历史基准日 &date=2026-11-18，且不泄漏未来完美图徽标
  apiLog.length = 0;
  card.dayB = 17; // 2026-11-18 (< 2026-11-25)
  card.dayA = 12;
  await card._recompute({ reloadFlow: true });
  await new Promise((r) => setTimeout(r, 30));
  const histReqs = apiLog.filter((u) => u.startsWith('/series') || u.startsWith('/contrib') || u.startsWith('/members/'));
  assert.ok(histReqs.length >= 3 && histReqs.every((u) => u.includes('date=2026-11-18')), `右舱三路请求必须对齐历史日 2026-11-18: ${histReqs.join(' | ')}`);
  const histIsp = host.querySelector('.rk-detail-dock [data-sec-inspector]');
  assert.equal(histIsp.querySelector('.pc-stamp'), null, '回看历史日(< asof)时严禁把最新日完美图印章泄漏到历史右舱');
  assert.equal(histIsp.textContent.includes('B1阳'), false, '回看历史日(2026-11-18)时严禁泄漏 sigs_date=2026-11-25 的未来买点信号');
  assert.equal(histIsp.textContent.includes('B2'), true, '早于历史日(sigs_date=2026-11-15)的信号应正常保留');

  // 点击行尾 [深潜 ↗] 唤起全屏 #sector-modal
  host.querySelector('tr.rk-row[data-code="881101.TI"] [data-rk-dive]').click();
  await new Promise((r) => setTimeout(r, 25));
  const modal = document.getElementById('sector-modal');
  assert.ok(modal, '点击 [深潜 ↗] 应正常打开全屏 #sector-modal');
  modal.querySelector('.card-x').click();

  await card.unmount();
});
