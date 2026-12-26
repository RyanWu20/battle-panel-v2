// sector v2.0 视图集成单测（三模导航、左榜右舱 Master-Detail、零裸码解剖舱、近60日效度抽屉、0-100分位迁移与4x4矩阵、全量单表排行）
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
  globalThis.getComputedStyle = dom.window.getComputedStyle;
  return dom;
}

function buildMockApi() {
  const dates = Array.from({ length: 30 }, (_, i) => `2026-11-${String(i + 1).padStart(2, '0')}`);
  const l2Catalog = [
    { code: '881101.TI', name: '通信设备', level: 'L2', l1: '通信', exclude: false, n_members: 48 },
    { code: '881102.TI', name: '半导体', level: 'L2', l1: '电子', exclude: false, n_members: 95 },
    { code: '881103.TI', name: '工业机械', level: 'L2', l1: '机械', exclude: false, n_members: 62 },
  ];
  const migRows = [];
  for (let i = 0; i < 60; i++) {
    const code = `88${String(1101 + i)}.TI`;
    const lv = i < 20 ? 'L2' : (i < 40 ? 'L3' : 'CONCEPT');
    const prev = Number(((i * 17) % 100).toFixed(1));
    const cur = i === 0 ? 95.8 : (i === 1 ? 82.0 : (i === 2 ? 32.0 : Number(((i * 29 + 11) % 100).toFixed(1))));
    const prevFixed = i === 0 ? 42.0 : (i === 1 ? 79.0 : (i === 2 ? 84.0 : prev));
    const delta = Number((cur - prevFixed).toFixed(1));
    const rp = i === 1 ? 0.9 : (i === 0 ? 3.8 : -2.1);
    const tag = i === 0 ? 'new_main' : (i === 1 ? 'latent' : (i === 2 ? 'exit_main' : (cur >= 75 && prevFixed >= 75 ? 'keep_strong' : 'normal')));
    const bOf = (p) => (p < 25 ? 0 : (p < 50 ? 1 : (p < 75 ? 2 : 3)));
    migRows.push({
      code,
      name: i === 0 ? '通信设备' : (i === 1 ? '半导体' : (i === 2 ? '高位退潮块' : `测试板块${i}`)),
      level: lv,
      l1: '科技',
      amv: 3500,
      amv_yi: 350.0 + i * 5,
      weight: 25000,
      share_pct: 2.5,
      amv_pct: i === 0 ? 5.2 : (i === 1 ? 2.8 : -3.4),
      real_pct: rp,
      diverge: 1.4,
      flow_main: i === 0 ? 68000 : -12000,
      flow_main_yi: i === 0 ? 6.8 : -1.2,
      flow_main_3d_yi: i === 0 ? 12.4 : -3.1,
      cur_pct: cur,
      prev_pct: prevFixed,
      delta_pct: delta,
      trail_5d: [35.0, 40.0, prevFixed, prevFixed + 4, cur],
      prev_bucket: bOf(prevFixed),
      cur_bucket: bOf(cur),
      flow_cur_pct: cur,
      flow_prev_pct: prevFixed,
      flow_delta_pct: delta,
      flow_trail_5d: [30.0, 45.0, prevFixed, prevFixed, cur],
      flow_prev_bucket: bOf(prevFixed),
      flow_cur_bucket: bOf(cur),
      state_tag: tag,
      flow_state_tag: tag,
      is_new_main: i === 0,
      is_latent: i === 1,
      is_keep_strong: tag === 'keep_strong',
      is_exit_main: i === 2,
    });
  }

  return {
    async get(p) {
      if (p === '/catalog') return { l2: l2Catalog, l3: [], concept: [], index: [] };
      if (p.startsWith('/rank_recent')) {
        return {
          dates,
          codes: l2Catalog.map((x) => x.code),
          total: dates.map(() => 1e12),
          weight: dates.map((_, di) => [20000 + di * 300, 18000 + di * 120, 15000 - di * 100]),
        };
      }
      if (p.startsWith('/board_flow')) {
        return {
          flow_calc: { '881101.TI': 4.5, '881102.TI': 2.1 },
          flow_main: { '881101.TI': 52000, '881102.TI': 18000 },
          real_pct: { '881101.TI': 3.4, '881102.TI': 0.9 },
          amv_pct: { '881101.TI': 4.8, '881102.TI': 2.4 },
          bull: { '881101.TI': true, '881102.TI': true },
          st: {},
        };
      }
      if (p === '/mainline') {
        return {
          available: true,
          version: 'v3',
          v3_engine_version: 'ml_v3_prod_1.0',
          asof: '2026-11-30',
          amv_regime: { state: '多', asof: '2026-11-30' },
          mkt_state3: '多',
          parasite_blocked_concepts: 12,
          macro_themes: [
            {
              theme_id: 'TH_CPO', rank: 1, theme_name: '光通信·算力', theme_grade: 'S', theme_score: 91.2, theme_pct: 3.4,
              lifecycle_stage: 'MAIN_UP', lifecycle_cn: '主升发酵', crowd_score: 48.0, crowd_warn: false,
              echelon_health: 88.0, echelon_label: '中军带队', ex_topK_breadth: 0.68, top3_ex_ret_5d: 5.2, n_sectors: 2,
              l2_sectors: [{ code: '881101.TI', name: '通信设备', grade: 'S', score: 91.2, pct: 3.4 }],
              l3_sectors: [], core_concepts: [], folded_parasite_concepts: [],
              u40_leaders: [{ code6: '300502', name: '新易盛', streak: 1, zt_15d: 2, pct: 6.8, is_micro_cap: false }],
              micro_cap_leaders: [{ code6: '300999', name: '微盘先锋', streak: 2, zt_15d: 3, pct: 10.2, is_micro_cap: true }],
              core_mids: [{ code6: '300308', name: '中际旭创', rel_w_pct: 18.5, pct: 4.1 }],
            },
            {
              theme_id: 'TH_CHIP', rank: 2, theme_name: '半导体·先进封装', theme_grade: 'A', theme_score: 82.5, theme_pct: 1.2,
              lifecycle_stage: 'EMERGING', lifecycle_cn: '起势萌芽', crowd_score: 36.0, crowd_warn: false,
              echelon_health: 76.0, echelon_label: '梯队齐涨', ex_topK_breadth: 0.61, top3_ex_ret_5d: 3.1, n_sectors: 1,
              l2_sectors: [{ code: '881102.TI', name: '半导体', grade: 'A', score: 82.5, pct: 1.2 }],
              l3_sectors: [], core_concepts: [], folded_parasite_concepts: [],
              u40_leaders: [], micro_cap_leaders: [], core_mids: [{ code6: '688981', name: '中芯国际', rel_w_pct: 22.0, pct: 1.5 }],
            },
          ],
          sectors: [
            { code: '881101.TI', name: '通信设备', level: 'L2', grade: 'S', label: '主升', badge_key: 'accel', lifecycle_stage: 'MAIN_UP', mainline_score: 91.2, days_in_pool: 6, ex_topK_breadth: 0.68, crowd_score: 48.0, leaders: [], core_mids: [] },
            { code: '881102.TI', name: '半导体', level: 'L2', grade: 'A', label: '起势', badge_key: 'accel', lifecycle_stage: 'EMERGING', mainline_score: 82.5, days_in_pool: 2, ex_topK_breadth: 0.61, crowd_score: 36.0, leaders: [], core_mids: [] },
          ],
          by_code: {
            '881101.TI': { code: '881101.TI', name: '通信设备', level: 'L2', grade: 'S', label: '主升', badge_key: 'accel' },
            '881102.TI': { code: '881102.TI', name: '半导体', level: 'L2', grade: 'A', label: '起势', badge_key: 'accel' },
          },
          concept_clusters: [],
        };
      }
      if (p.startsWith('/series')) {
        return {
          code: '881101.TI', level: 'L2', name: '通信设备', ma_n: 10, n_members: 48,
          dates: dates.slice(-10),
          amv: [300, 312, 308, 325, 340, 336, 355, 372, 390, 410],
          ma: [295, 300, 302, 308, 315, 320, 328, 338, 350, 362],
          amv_pct: 5.13, real_pct: 3.4, flow_main: 52000,
        };
      }
      if (p.startsWith('/contrib')) {
        return {
          ok: true, code: '881101.TI', level: 'L2', n: 48, amv_pct: 5.13, px_pct: 3.4,
          struct: { n_calc: 46, breadth: 71.7, eff_n: 18.4, top1: 19.2 },
          parts: { px: 2.1, sh: 0, act: 1.4, new: 0, susp: 0, den: -0.3, total: 3.2, cover: 0.98 },
          top: [],
        };
      }
      if (p.startsWith('/members/')) {
        return {
          code: '881101.TI', level: 'L2', n: 4, n_total: 48, full: true,
          rows: [
            { stock_code: '300308.SZ', stock_name: '中际旭创', amt_avg: 920, real_pct: 4.1, amv_pct: 6.2, main_flow: 45000, sigs: ['B2'], role: { key: 'core', label: '军' } },
            { stock_code: '300502.SZ', stock_name: '新易盛', amt_avg: 680, real_pct: 6.8, amv_pct: 8.5, main_flow: 38000, sigs: ['LP_TREND'], role: { key: 'leader', label: '龙' } },
            { stock_code: '300999.SZ', stock_name: '微盘先锋', amt_avg: 95, real_pct: 10.2, amv_pct: 12.0, main_flow: 9000, sigs: [], role: { key: 'leader', label: '微', is_micro_cap: true } },
            { stock_code: '002281.SZ', stock_name: '光迅科技', amt_avg: 310, real_pct: 0.8, amv_pct: 2.1, main_flow: 11000, sigs: ['B1_Y'], role: null },
          ],
        };
      }
      if (p === '/api/p/score/map') {
        return { available: true, asof: '2026-11-30', map: { '300308': [84.5, 'S'], '300502': [81.2, 'A'], '300999': [42.0, 'C'], '002281': [72.6, 'A'] } };
      }
      if (p === '/api/p/score/sector_map') {
        return { available: true, map: { '300308': [86.0, 1, 'core', ['趋势中军'], 84.5, 'S'], '002281': [74.0, 3, 'core', ['蓄势'], 72.6, 'A'] } };
      }
      if (p === '/api/p/perfect_chart/badges') {
        return { available: true, asof: '2026-11-30', badges: { '002281': ['BRICK', 86.4, 'S', 'PROTO_1'] }, protos: {}, res: {} };
      }
      if (p === '/api/concept.json') {
        return { ok: true, active: [{ name: '光通信/CPO', slug: '光通信CPO', stage_short: '主升', sectors_list: [{ code: '881101.TI', name: '通信设备' }] }], watch: [], chain: [], archived: [] };
      }
      if (p.startsWith('/migration_panel')) {
        return {
          ok: true, date: '2026-11-30', prev_dates: ['2026-11-28', '2026-11-29'],
          trail_dates: ['2026-11-26', '2026-11-27', '2026-11-28', '2026-11-29', '2026-11-30'],
          level: 'ALL', win: 3, n: migRows.length,
          state_counts: { all: migRows.length, new_main: 1, keep_strong: 10, latent: 1, exit_main: 1, normal: 47, uncomparable: 0 },
          flow_state_counts: { all: migRows.length, new_main: 1, keep_strong: 10, latent: 1, exit_main: 1, normal: 47, uncomparable: 0 },
          switch_banner: { new_strong: { count: 1, top3: [] }, keep_strong: { count: 10, top3: [] }, turn_weak: { count: 1, top3: [] } },
          flow_switch_banner: { new_strong: { count: 1, top3: [] }, keep_strong: { count: 10, top3: [] }, turn_weak: { count: 1, top3: [] } },
          matrix_4x4: { buckets: ['0-25', '25-50', '50-75', '75-100'], amv: [[4, 4, 4, 3], [4, 4, 4, 3], [4, 4, 4, 3], [3, 4, 4, 4]], flow: [[4, 4, 4, 3], [4, 4, 4, 3], [4, 4, 4, 3], [3, 4, 4, 4]] },
          rows: migRows,
        };
      }
      if (p.startsWith('/validity_60d')) {
        const mkHz = (ex) => ({
          '1': { horizon: 1, signal_days: 55, eval_days: 54, unclosed_excluded_days: 1, port_mean_pct: 0.45, bench_mean_pct: 0.10, excess_pp: ex, pos_excess_rate: 57.4, last_closed_signal_date: '2026-11-29' },
          '3': { horizon: 3, signal_days: 55, eval_days: 52, unclosed_excluded_days: 3, port_mean_pct: 1.15, bench_mean_pct: 0.25, excess_pp: ex * 2, pos_excess_rate: 61.5, last_closed_signal_date: '2026-11-27' },
          '5': { horizon: 5, signal_days: 55, eval_days: 50, unclosed_excluded_days: 5, port_mean_pct: 1.80, bench_mean_pct: 0.40, excess_pp: ex * 3, pos_excess_rate: 62.0, last_closed_signal_date: '2026-11-25' },
        });
        return {
          ok: true, date: '2026-11-30', from_date: '2026-09-01', days: 60, actual_window_days: 60, level: 'IND',
          horizons: [1, 3, 5], pit_closed_through: '2026-11-30',
          rules: [
            { id: 'keep_strong_top5', name: '0AMV 持续强势·前五', desc: 'prev>=75 & cur>=75', is_inverse: false, horizons: mkHz(0.35) },
            { id: 'new_breakout_top5', name: '0AMV 新晋突围·前五', desc: 'prev<75 & cur>=75', is_inverse: false, horizons: mkHz(0.48) },
            { id: 'latent_top5', name: '0AMV 量价潜伏·前五', desc: 'cur>=75 & pct<=2.5', is_inverse: false, horizons: mkHz(0.52) },
            { id: 'diffuse_2d_top5', name: '连续 2 日高分位扩散', desc: '2d cur>=80', is_inverse: false, horizons: mkHz(0.41) },
            { id: 'non_bear_strong_top5', name: '大盘非空态·强势前五', desc: 'ALL non-bear', is_inverse: false, horizons: mkHz(0.60) },
            { id: 'collapse_exit_top5', name: '高位瓦解退潮组（反向避坑检验）', desc: 'prev>=75 & cur<45', is_inverse: true, horizons: mkHz(-0.44) },
          ],
          disclaimer: '仅采用成分稳定的同花顺二/三级行业与 board_flow.pct 因果序列回算，剔除静态概念后视偏差；未扣交易滑点，供监控近期市场轮动风格（追强 vs 潜伏 vs 避坑）参考',
        };
      }
      return {};
    },
  };
}

test('板块工作台 v2.0：三模导航、左榜右舱免弹窗联动、四角色零裸码、近60日效度抽屉与分位迁移4x4矩阵全链路', async () => {
  installDom();
  const feMod = (await import('../../frontend.js')).default;
  const card = Object.create(feMod.cards[0]);
  const host = document.getElementById('host');
  const api = buildMockApi();

  await card.mount(host, { api, card: { id: 'sector.board', args: {} } });
  await new Promise((r) => setTimeout(r, 30));

  // 1. 顶栏三模一体：主线雷达 | 分位迁移 | 全量排行（已砍网格与旧四象）
  const viewBtns = [...card.viewSeg.querySelectorAll('.seg-btn')].map((b) => b.textContent.trim());
  assert.deepEqual(viewBtns, ['主线雷达', '分位迁移', '全量排行']);
  assert.equal(card.view, 'mainline');

  // 2. 主线雷达：三格 Bento 战报带 + 左榜右舱 Master-Detail 默认选中第 1 赛道 + 零全屏弹窗打断
  assert.equal(host.querySelectorAll('[data-ml-bento] .sec-bento-card').length, 3);
  const isp = host.querySelector('.ml-detail-dock [data-sec-inspector]');
  assert.ok(isp, '右侧常驻解剖舱应自动挂载');
  assert.ok(isp.textContent.includes('光通信·算力'));
  assert.ok(isp.querySelectorAll('.isp-pbar').length >= 5, '应渲染近 8 日红绿量价脉冲柱');
  assert.ok(isp.textContent.includes('18.4 只'), '应渲染 1/HHI 有效出力股数对账格');

  // 窄屏内联解剖舱与宽屏右舱必须同时完成异步数据水合，严禁共用单全局序号互相作废
  const inlineIsp = host.querySelector('.ml-inline-isp.is-open [data-sec-inspector]');
  assert.ok(inlineIsp, '选中卡下方应同时备妥窄屏内联解剖舱');
  assert.ok(inlineIsp.querySelectorAll('.isp-pbar').length >= 5, '窄屏内联解剖舱同样必须拿到脉冲柱与成分股数据，不能停在骨架空壳');
  assert.ok(inlineIsp.querySelector('[data-isp-role="buy"]').textContent.includes('光迅科技'));

  // 四角色观察台：容量中军 / 领涨主龙(.role-micro) / 买点共振 / 滞涨潜伏，且可见文本零 6 位股票代码裸露
  assert.equal(isp.querySelectorAll('[data-isp-role]').length, 4);
  assert.ok(isp.querySelector('[data-isp-role="leader"] .role-badge.role-micro'), '微盘龙头应挂 .role-micro 虚线黄标');
  assert.ok(isp.querySelector('[data-isp-role="buy"]').textContent.includes('光迅科技'), '买点共振应聚合 B1/完美图命中标的');
  assert.ok(isp.querySelector('[data-isp-role="latent"]').textContent.includes('光迅科技'), '滞涨潜伏应筛选 v6>=65 且当日未大涨标的');
  for (const nmNode of isp.querySelectorAll('.isp-stk-nm')) {
    assert.equal(/\d{6}/.test(nmNode.textContent), false, `个股可见名称严禁裸露 6 位代码: ${nmNode.textContent}`);
  }
  for (const rowNode of isp.querySelectorAll('.isp-stk-row')) {
    assert.equal(rowNode.hasAttribute('data-open-kline'), false, '整行 .isp-stk-row 严禁挂载 data-open-kline，防止悬停空白/数值列误弹个股体检卡');
    const linkNode = rowNode.querySelector('.isp-stk-link');
    assert.ok(linkNode && linkNode.getAttribute('data-open-kline'), '仅左侧个股名 .isp-stk-link 挂载 data-open-kline 触发悬停体检与点击开 K 线');
  }
  const colHd = isp.querySelector('.isp-col-hd');
  assert.ok(colHd && colHd.textContent.includes('核心分') && colHd.textContent.includes('活跃市值') && colHd.textContent.includes('涨跌幅'), '四角色观察台必须渲染对齐的四列标题头');

  // 左键单击第 2 张赛道卡：平滑刷新右舱，绝不弹出 #sector-modal
  const thCards = host.querySelectorAll('.ml-th-card');
  assert.equal(thCards.length, 2);
  thCards[1].click();
  await new Promise((r) => setTimeout(r, 20));
  assert.equal(document.getElementById('sector-modal'), null, '单击左榜卡片严禁弹出全屏遮罩弹窗');
  assert.ok(host.querySelector('.ml-detail-dock [data-sec-inspector]').textContent.includes('半导体·先进封装'));

  // 3. 顶栏右侧 [近60日效度] 滑出抽屉与 1日/3日/5日 瞬切
  const valBtn = host.querySelector('[data-sec-validity-btn]');
  assert.ok(valBtn);
  valBtn.click();
  await new Promise((r) => setTimeout(r, 20));
  const drawer = host.querySelector('[data-sec-validity-drawer]');
  assert.ok(drawer && !drawer.hidden, '近60日效度抽屉应展开');
  assert.equal(drawer.querySelectorAll('tbody tr').length, 6, '应渲染 6 条白盒检验规则');
  assert.ok(drawer.textContent.includes('避坑有效'), '反向退潮组负超额应标避坑有效');
  assert.ok(drawer.textContent.includes('board_flow.pct 因果序列回算'));
  const hz5Btn = [...drawer.querySelectorAll('.seg-btn')].find((b) => b.textContent.trim() === '5日');
  hz5Btn.click();
  assert.ok(drawer.textContent.includes('5日组合均值'));

  // 4. 切换至「分位迁移」视图：散点图琥珀潜伏环、双圈瞄准环、4x4 矩阵点击筛选与 25 行分页器
  const migTab = [...card.viewSeg.querySelectorAll('.seg-btn')].find((b) => b.textContent.trim() === '分位迁移');
  migTab.click();
  await new Promise((r) => setTimeout(r, 25));
  assert.equal(card.view, 'migration');
  assert.ok(host.querySelector('.mig-svg .mig-latent-ring'), '0AMV潜伏板块应绘制琥珀金外环');
  assert.ok(host.querySelector('.mig-svg .mig-aim-outer'), '当前选中气泡应绘制双圈瞄准环');
  assert.equal(host.querySelectorAll('.mig-tbl tbody tr.mig-row').length, 25, '700+ 板块明细表必须按每页 25 行轻量分页防 DOM 膨胀');

  // 点击 4x4 矩阵 [前 25-50 (r=1) -> 今 >=75 (c=3)] 升档格（通信设备 42.0 -> 95.8 落在此格），联动过滤散点与明细表
  const cell13 = host.querySelector('.mig-mat-cell[data-mat-r="1"][data-mat-c="3"]');
  assert.ok(cell13);
  cell13.click();
  const filteredRows = host.querySelectorAll('.mig-tbl tbody tr.mig-row');
  assert.ok(filteredRows.length >= 1 && filteredRows.length < 25, '点击 4x4 矩阵格子应精准过滤明细表与散点图');
  // 再点同一格取消筛选
  host.querySelector('.mig-mat-cell[data-mat-r="1"][data-mat-c="3"]').click();
  assert.equal(host.querySelectorAll('.mig-tbl tbody tr.mig-row').length, 25);

  // 5. 切换至「全量排行」视图：支持 [前/后10%双榜对照 | 全量宽表工作台] 一键切换与左表右舱同屏解剖
  const tblTab = [...card.viewSeg.querySelectorAll('.seg-btn')].find((b) => b.textContent.trim() === '全量排行');
  tblTab.click();
  assert.equal(card.view, 'table');
  assert.equal(host.querySelectorAll('.panels .panel').length, 2, '默认保持前/后 10% 双榜对照');
  const fullModeBtn = [...host.querySelectorAll('.st-seg .seg-btn')].find((b) => b.textContent.trim() === '全量宽表工作台');
  assert.ok(fullModeBtn);
  fullModeBtn.click();
  assert.ok(host.querySelector('.rk-workbench'), '切换后应挂载 58%/42% 全量宽表工作台（左表右舱）');
  assert.ok(host.querySelector('.rk-detail-dock [data-sec-inspector]'), '右侧常驻解剖舱应同步挂载');
  assert.ok(host.querySelector('.foot').textContent.includes('4×4 档位迁移矩阵'));

  await card.unmount();

  // 6. 外部入参 view === 'quad' / 'grid' 自动映射至 'migration'，且跨层切换慢请求严禁错写 _rrCache
  const card2 = Object.create(feMod.cards[0]);
  await card2.mount(host, { api, card: { id: 'sector.board', args: { view: 'quad' } } });
  assert.equal(card2.view, 'migration', '外部旧入参 view=quad 必须无缝自动映射至 migration');
  let resolveSlowL3;
  const raceApi = {
    get: (p) => {
      if (p.includes('/rank_recent?level=L3')) {
        return new Promise((res) => { resolveSlowL3 = () => res({ dates: ['2026-12-23', '2026-12-24', '2026-12-25'], codes: ['884001.TI'], names: ['通信传输'], ranks: [[1, 1, 1]] }); });
      }
      if (p.includes('/rank_recent?level=CONCEPT')) {
        return Promise.resolve({ dates: ['2026-12-23', '2026-12-24', '2026-12-25'], codes: ['885001.TI'], names: ['CPO概念'], ranks: [[1, 1, 1]] });
      }
      return api.get(p);
    },
  };
  card2.ctx.api = raceApi;
  card2.level = 'L3';
  const pSlow = card2._loadAll({ silent: true });
  card2.level = 'CONCEPT';
  const pFast = card2._loadAll({ silent: true });
  await pFast;
  resolveSlowL3();
  await pSlow;
  assert.equal(card2._rrCache.get('CONCEPT').data.codes[0], '885001.TI', '慢返回的 L3 请求严禁污染当前 CONCEPT 层缓存');
  assert.equal(card2._rrCache.has('L3'), false, '已被新序号取代的过期慢请求严禁在 seq 校验前抢写 _rrCache');

  // 同层跨回放水位（D1 慢请求 -> _clearCaches(true) 切 D2 -> D1 慢返回）严禁把 D1 旧数据回写进当前缓存
  let resolveD1;
  let l2Call = 0;
  card2.ctx.api = {
    get: (p) => {
      if (p.includes('/rank_recent?level=L2')) {
        l2Call += 1;
        if (l2Call === 1) return new Promise((res) => { resolveD1 = () => res({ dates: ['2026-12-20'], codes: ['D1_OLD'], names: ['旧水位'], ranks: [[1]] }); });
        return Promise.resolve({ dates: ['2026-12-25'], codes: ['D2_NEW'], names: ['新水位'], ranks: [[1]] });
      }
      return api.get(p);
    },
  };
  card2.level = 'L2';
  const pD1 = card2._loadAll({ silent: true });
  card2._clearCaches(true);
  const pD2 = card2._loadAll({ silent: true });
  await pD2;
  resolveD1();
  await pD1;
  assert.equal(card2._rrCache.get('L2').data.codes[0], 'D2_NEW', '跨水位慢返回的 D1 请求严禁回写覆盖 D2 缓存');
  await card2.unmount();
});
