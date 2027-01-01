import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

import { FACTOR_CSS } from '../../frontend/css.js';
import factorPlugin from '../../frontend.js';
import {
  BUILTIN_PLAYBOOK_SHELF, DEFAULT_EXIT_RULES, DEFAULT_MARKET_GATES, FALLBACK_ING,
  analyzeBasketClient, defaultFactorRole, nextFactorRole, normalizeExitSelection,
  resolvePlaybookDefaultHorizon, toggleExitSelection,
} from '../../frontend/market_meta.js';
import { renderMasterPane, renderTopbar, toggleGateSelection, toggleRegimeCapsule } from '../../frontend/workbench_view.js';
import { buildDefaultHypothesis, renderInspectorPane } from '../../frontend/inspector_view.js';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const PLUGIN_ROOT = path.resolve(__dirname, '../..');

const ALL_REGIMES = [
  'STATE_FREEZE', 'STATE_RECOVERY', 'STATE_TREND',
  'STATE_HEAT', 'STATE_DIVERGE', 'STATE_CHAOS',
];

const BANNED_FOOD_WORDS = [
  '五花肉', '牛排', '牛筋', '春笋', '虾仁', '黑松露', '牛柳', '牛腩',
  '花椒', '高汤', '鸡汤', '卤汁', '鲈鱼', '骨汤', '鱼汤', '豆腐',
  '山药', '凉茶', '莲藕', '小米辣', '冬瓜', '苦瓜', '青菜', '金针菇',
  '香葱', '老母鸡', '松茸', '党参', '枸杞', '红枣', '莲子',
];

const BANNED_ENGINEER_CHATTER = [
  'twin_mae_ref.npz', 'panel_5m_compact.npz', 'track_pool.db',
  '(pool_filter)', '(wake_trigger)', '(size_multiplier)', '(risk_veto)',
  '零自动跑算力浪费',
];

test('toggleGateSelection, toggleRegimeCapsule, and resolvePlaybookDefaultHorizon enforce rules cleanly', () => {
  const gateIds = DEFAULT_MARKET_GATES.map((g) => g.gate_id);
  const g1 = toggleGateSelection([], gateIds, 'gate_amv_bull', 'left');
  assert.deepEqual(g1.next, ['gate_amv_bull']);
  const gCap = toggleGateSelection(['gate_amv_bull', 'gate_thermo_no_heat', 'gate_idx_ma20'], gateIds, 'gate_idx_macd_water', 'left');
  assert.equal(gCap.overCap, true);
  assert.equal(gCap.next.length, 3);
  const gSolo = toggleGateSelection(['gate_amv_bull', 'gate_idx_ma20'], gateIds, 'gate_panic_turn', 'right');
  assert.deepEqual(gSolo.next, ['gate_panic_turn']);
  const gClear = toggleGateSelection(['gate_panic_turn'], gateIds, 'gate_panic_turn', 'right');
  assert.deepEqual(gClear.next, []);

  assert.equal(nextFactorRole('score'), 'filter');
  assert.equal(nextFactorRole('filter'), 'veto');
  assert.equal(nextFactorRole('veto'), 'score');

  assert.equal(resolvePlaybookDefaultHorizon('universe_default'), 5);
  assert.equal(resolvePlaybookDefaultHorizon('sel:needle'), 5);
  assert.equal(resolvePlaybookDefaultHorizon('sel:b3'), 5);
  assert.equal(resolvePlaybookDefaultHorizon('sel:b1'), 10);
  assert.equal(resolvePlaybookDefaultHorizon('sel:b2'), 20);
  assert.equal(resolvePlaybookDefaultHorizon('sel:pc_sa'), 20);
  assert.equal(BUILTIN_PLAYBOOK_SHELF.length, 8);

  const solo = toggleRegimeCapsule(ALL_REGIMES, ALL_REGIMES, 'STATE_TREND', 'left');
  assert.deepEqual(solo.next, ['STATE_TREND']);
  assert.deepEqual(toggleRegimeCapsule(solo.next, ALL_REGIMES, 'STATE_TREND', 'left').next, ALL_REGIMES);
});

test('market_meta has zero food-name pollution and analyzeBasketClient catches gate clashes, role tips, & factor overlaps', () => {
  for (const [fid, meta] of Object.entries(FALLBACK_ING)) {
    for (const bad of BANNED_FOOD_WORDS) {
      assert.equal(meta[1].includes(bad), false, `${fid} name polluted with ${bad}`);
      assert.equal(meta[2].includes(bad), false, `${fid} note polluted with ${bad}`);
    }
  }
  const catalogFactors = [
    { factor_id: 'vol_atr_norm_14', family: 'low_vol', available: true, ic_60d: 0.05 },
    { factor_id: 'vol_downside_20d', family: 'low_vol', available: true, ic_60d: 0.04 },
    { factor_id: 'rev_ret_5d', family: 'reversal_short', available: true, ic_60d: 0.03 },
    { factor_id: 'mom_ret_20_skip5', family: 'momentum_clean', available: true, ic_60d: 0.02 },
  ];
  const clashNotes = analyzeBasketClient(
    ['vol_atr_norm_14', 'vol_downside_20d', 'rev_ret_5d', 'mom_ret_20_skip5'],
    catalogFactors,
    ['gate_amv_bull', 'gate_panic_turn'],
    { vol_atr_norm_14: 'filter', vol_downside_20d: 'veto', rev_ret_5d: 'filter', mom_ret_20_skip5: 'veto' },
  );
  const joined = clashNotes.map((n) => n.text).join(' ');
  assert.ok(joined.includes('大盘开关互斥'));
  assert.ok(joined.includes('条件偏多'));
  assert.ok(joined.includes('同类重复'));
  assert.ok(joined.includes('方向打架'));
  assert.ok(joined.includes('角色提示'));

  const balancedNotes = analyzeBasketClient(['vol_atr_norm_14', 'mom_ret_20_skip5'], catalogFactors);
  assert.equal(balancedNotes[0].level, 'ok');
  assert.ok(balancedNotes[0].text.includes('搭配均衡'));
});

test('Factor Workbench V1.9 renders 3 Left Micro-Bento Shelves, Receipt Card, Deep Verify Plateau, and zero engineer chatter', () => {
  const mockState = {
    mode: 'fast',
    vizTab: 'nav',
    showNutrition: true,
    basketDirty: false,
    evaluating: false,
    theaterStep: 1,
    justRevealed: true,
    unlockFid: '',
    fpackMenuOpen: false,
    styleSlice: 'whitehorse',
    styleNorm: 'size_neutral',
    baseStrategyId: 'universe_default',
    selectedFactors: ['dl_dist_to_fast', 'vol_atr_norm_14'],
    selectedGates: ['gate_amv_non_bear'],
    factorRoles: { vol_atr_norm_14: 'veto' },
    horizonDays: 5,
    reactTightness: 'standard',
    mainlineOnly: false,
    enabledRegimes: ALL_REGIMES,
    collapsedTiers: new Set(['market_gate']),
    ownerPet: '鲸鱼娘',
    equipSlot: 'size_multiplier',
    hypothesis: '',
    activeDishId: 'weather_special',
    arenaSource: 'basket',
    arenaPeerId: 'peer_b2',
    arenaHorizon: 5,
    deepVerifyLoading: false,
    deepVerifyResult: {
      ok: true,
      verify_mode: 'FREE_SYNTHESIS',
      metric_label: '头组单笔净超额 Ex',
      horizon_days: 5,
      tightness: 'standard',
      oos_split_date: '2025-04-01',
      elapsed_ms: 92.4,
      plateau: {
        verdict_code: 'PLATEAU_ROBUST',
        verdict_label: '🏔️ 稳健高原 · 非凑巧参数',
        verdict_tone: 'good',
        verdict_summary: '9 档粗格中有 8/9 档在盲测期保持正收益。',
        recommended_horizon_days: 10,
        recommended_tightness: 'standard',
        recommended_tightness_label: '标准提纯',
        horizons: [5, 10, 20],
        tightness_gears: [
          { id: 'loose', label: '宽松排雷' },
          { id: 'standard', label: '标准提纯' },
          { id: 'strict', label: '严选掐尖' },
        ],
        cells: [5, 10, 20].flatMap((h) => ['loose', 'standard', 'strict'].map((g) => ({
          horizon_days: h, tightness: g, oos_n: 48, oos_metric_pct: 1.15,
          oos_win_rate_pct: 57.2, oos_positive: true, is_recommended: h === 10 && g === 'standard',
        }))),
      },
      stress_audit: {
        standard_18bps: { n: 120, delta_ex_pct: 1.42, win_rate_pct: 58.1, passed: true },
        double_friction_36bps: { n: 120, delta_ex_pct: 1.06, win_rate_pct: 55.4, passed: true },
        ex_top3_outliers: { removed_count: 3, n: 117, delta_ex_pct: 0.94, win_rate_pct: 57.0, passed: true },
      },
      yearly_breakdown: {
        positive_years: 2, total_years: 2,
        rows: [
          { year: '2025', active_days: 80, n: 400, ex_pct: 1.25, delta_ex_pct: 1.25, win_rate_pct: 57.5, mtm_max_dd_pct: -6.2, is_positive: true },
          { year: '2026', active_days: 62, n: 310, ex_pct: 1.52, delta_ex_pct: 1.52, win_rate_pct: 58.8, mtm_max_dd_pct: -5.4, is_positive: true },
        ],
      },
    },
    catalog: {
      asof: '2026-12-25',
      is_replay: false,
      current_regime: 'STATE_TREND',
      current_market: { amv_state: '多', thermo_score: 62.5, l2_breadth_pct: 58.2, panic_score: 61.0, up_count: 3320, above_ma20: true, macd_above_water: true },
      universe_summary: { active_on_asof: 3206, mainline_on_asof: 122 },
      counts: { fpacks: 1, pending_approval: 1 },
      regimes: ALL_REGIMES.map((id, i) => ({ id, label: `行情${i + 1}`, days: 40 })),
      market_gates: DEFAULT_MARKET_GATES.map((g, i) => ({ ...g, trigger_days: 90 + i, total_days: 242, active_on_asof: i % 2 === 0 })),
      factors: [
        { factor_id: 'dl_dist_to_fast', cn_name: '收盘偏离自适应快线', tier: 'A_NATIVE_STRUCTURAL', family: 'dual_line', default_neutralize: 'none', available: true, ic_60d: 0.045, icir_60d: 1.25 },
        { factor_id: 'vol_atr_norm_14', cn_name: '14日标准化真实波幅', tier: 'B_CLEAN_PV_5M', family: 'low_vol', default_neutralize: 'ind_and_size', available: true, ic_60d: 0.038, icir_60d: 0.92 },
        {
          factor_id: 'twin_exp_ret5', cn_name: '16维历史孪生期望收益', tier: 'A_NATIVE_STRUCTURAL',
          family: 'twin_mae', default_neutralize: 'size_only', available: false,
          unavailable_reason: '待挂载离线特征包 twin_mae_ref.npz',
          unlock_guide: { badge: '🔒 待挂载', artifact: 'data/panel_v2/factor/twin_mae_ref.npz', steps: 'export twin_mae_ref.npz' },
          ic_60d: 0, icir_60d: 0,
        },
      ],
      pets: [{
        pet_name: '鲸鱼娘', style_title: '低波高质量回踩流',
        allowed_families: ['dual_line', 'chip_waterline', 'low_vol', 'pit_fundamental'],
        forbidden_factors: ['dl_fast_slow_spread'],
        preferred_slot: 'size_multiplier', max_equipped_cards: 2, cumulative_trials: 2, active_equipped_count: 0,
      }],
    },
    cookResult: {
      elapsed_ms: 618.4,
      recommended_dish_id: 'fast_stir',
      basket_notes: [{ level: 'ok', text: '搭配均衡：进攻与防跌互补！' }],
      matched_pets: [{ pet_name: '鲸鱼娘', style_title: '低波高质量回踩流', preferred_slot: 'size_multiplier' }],
      dishes: [
        {
          dish_id: 'fast_stir', title: '⚡ 短线快做版', subtitle: 'T+1 开盘拿 5 天',
          pack_id: 'fp_26m12d25_fast', dish_factors: ['dl_dist_to_fast', 'vol_atr_norm_14'],
          selected_gates: ['gate_amv_non_bear'], factor_roles: { vol_atr_norm_14: 'veto' },
          horizon_days: 5, sample_days: 142,
          grade: 'SIGNATURE', status_gate: 'PASS', badge_text: '🏆 招牌好配方',
          guard_badge: '✓ 有效样本 N=142天 · 防过拟合置信 96%',
          guard_passed: true, story: '真材实料过关配方。',
          enabled_regimes: ['STATE_RECOVERY', 'STATE_TREND'], enabled_regime_labels: ['行情2', '行情3'],
          metrics: { valid_days: 142, ic_mean: 0.0482, icir_ann: 1.38, nw_t_stat: 3.12, ann_excess_return: 0.164, excess_max_dd: -0.058, dsr: 0.96, n_trials: 2, ann_one_way_turnover: 11.2, regime_ic: { STATE_TREND: { days: 40, ic_mean: 0.055, icir: 0.42 } } },
          q_terminal_returns: [-0.05, -0.01, 0.03, 0.08, 0.17],
          tradability_audit: { blocked_buy_ratio: 0.012, delayed_sell_ratio: 0.008, avg_invested_share: 0.68 },
          ic_decay: { '1': 0.031, '5': 0.048, '10': 0.041, '20': 0.029 },
          curves: { dates: ['2026-06-01', '2026-09-01', '2026-12-25'], q_navs: [[1, 0.98, 0.95], [1, 0.99, 0.99], [1, 1.01, 1.03], [1, 1.04, 1.08], [1, 1.09, 1.17]], bench_nav: [1, 1.01, 1.02], excess_nav: [1, 1.07, 1.15] },
          pet_card_md: '[战术因子包: fp_26m12d25_fast | 门禁: PASS]',
        },
        {
          dish_id: 'weather_special', title: '🌤️ 挑天特调版', subtitle: '仅用后半程未见盲测期计分',
          pack_id: 'fp_26m12d25_weat', dish_factors: ['dl_dist_to_fast', 'vol_atr_norm_14'],
          horizon_days: 5, sample_days: 44,
          grade: 'THIN_SAMPLE', status_gate: 'FAIL', badge_text: '⚠️ 样本太少 · 禁封招牌',
          guard_badge: '⚠️ 薄样本 纯盲测样本 N=44天',
          guard_passed: false, story: '有效样本不足60天。',
          enabled_regimes: ['STATE_TREND'], enabled_regime_labels: ['行情3'],
          metrics: { valid_days: 44, ic_mean: 0.072, icir_ann: 1.9, ann_excess_return: 0.28, excess_max_dd: -0.04, dsr: 0.0, n_trials: 10 },
          q_terminal_returns: [-0.02, 0.01, 0.03, 0.07, 0.21],
          tradability_audit: {}, ic_decay: {}, curves: { dates: [], q_navs: [], bench_nav: [], excess_nav: [] },
          pet_card_md: '[战术因子包: fp_26m12d25_weat | 门禁: FAIL]',
        },
      ],
    },
    arenaResult: {
      arena_kind: 'HISTORICAL_PK',
      strategy_label: '我的自建合成策略（2项条件）',
      horizon_days: 5,
      elapsed_ms: 280.5,
      amv_zones: [{
        zone_id: 'amv_bull', zone_title: 'AMV 多头区（增量进攻场）', stamp: '🏆 击败同行 · 主场舒适区', tone: 'good',
        my: { env_days: 92, active_days: 88, hit_count: 880, mean_excess_pct: 1.42, win_rate_pct: 58.5, crash_rate_pct: 4.1 },
        role_peer: { peer_id: 'peer_b2', peer_name: 'B2 放量突破', active_days: 85, hit_count: 410, mean_excess_pct: 1.15, win_rate_pct: 55.0, crash_rate_pct: 6.2 },
        focus_peer: { peer_id: 'peer_b2', peer_name: 'B2 放量突破', active_days: 85, hit_count: 410, mean_excess_pct: 1.15, win_rate_pct: 55.0, crash_rate_pct: 6.2 },
      }],
      sentiment_slices: [{ slice_id: 'panic_turn', title: '恐慌杀透右侧拐头', my: { env_days: 18, active_days: 16, mean_excess_pct: 1.85 }, peer_name: 'B1 缩量低吸', peer_mean_excess_pct: 1.32 }],
      discipline_ledger: {
        recommended_gates: ['gate_amv_non_bear', 'gate_thermo_no_heat'],
        recommended_gate_names: ['全A·AMV非空头区', '避开情绪高潮过热'],
        unconditional: { active_days: 230, mean_excess_pct: 0.42, crash_rate_pct: 9.8, max_dd_pct: -12.4 },
        gated: { active_days: 156, mean_excess_pct: 1.18, crash_rate_pct: 4.5, max_dd_pct: -5.6 },
        oos_unconditional_excess_pct: 0.31, oos_gated_excess_pct: 0.96, oos_active_days: 78, oos_verified: true,
        summary_text: '焊上环境锁后超额显著提升且暴雷率下降。',
      },
    },
    petCards: [],
  };

  const topHtml = renderTopbar(mockState);
  const masterCollapsedGate = renderMasterPane(mockState);
  const masterExpandedGate = renderMasterPane({ ...mockState, collapsedTiers: new Set() });
  const masterUnlocked = renderMasterPane({ ...mockState, unlockFid: 'twin_exp_ret5' });
  const inspThin = renderInspectorPane(mockState);
  const inspSig = renderInspectorPane({ ...mockState, activeDishId: 'fast_stir' });
  const inspStale = renderInspectorPane({ ...mockState, activeDishId: 'fast_stir', basketDirty: true });
  const inspTheater = renderInspectorPane({ ...mockState, evaluating: true });
  const arenaMaster = renderMasterPane({ ...mockState, mode: 'arena' });
  const arenaInsp = renderInspectorPane({ ...mockState, mode: 'arena' });
  const hypo = buildDefaultHypothesis(mockState);

  // V1.9 Left-Shelf Scheme A verification
  assert.ok(masterCollapsedGate.includes('股票范围（股性池）'));
  assert.ok(masterCollapsedGate.includes('选股起点（底盘战法）'));
  assert.ok(masterCollapsedGate.includes('大盘开仓总闸门'));
  assert.ok(masterCollapsedGate.includes('B1 缩量低吸'));
  assert.ok(masterCollapsedGate.includes('多战法共振'));
  assert.ok(masterCollapsedGate.includes('展开 10 道闸门'));
  assert.ok(masterExpandedGate.includes('全A·AMV处于多头区'));
  assert.ok(masterUnlocked.includes('16维历史相似K线离线预制数据'));

  // Right receipt card (zero `<select data-fw-base-sel>` dropdown!) + Deep Verify 3x3 Plateau
  assert.ok(inspSig.includes('当前配方检查单'));
  assert.equal(inspSig.includes('data-fw-base-sel'), false);
  assert.ok(inspSig.includes('🔬 深度验真'));
  assert.ok(inspSig.includes('稳健高原 · 非凑巧参数'));
  assert.ok(inspSig.includes('双倍滑点冲击 (36bps)'));
  assert.ok(inspSig.includes('剔除前3大暴利票'));
  assert.ok(inspTheater.includes('合成炉运转中'));

  // Guards: THIN_SAMPLE & dirty state block save/dojo
  assert.match(inspThin, /data-fw-act="pack-fpack"[^>]*disabled/);
  assert.match(inspThin, /data-fw-act="send-dojo"[^>]*disabled/);
  assert.doesNotMatch(inspSig, /data-fw-act="pack-fpack"[^>]*disabled/);
  assert.doesNotMatch(inspSig, /data-fw-act="send-dojo"[^>]*disabled/);
  assert.match(inspStale, /data-fw-act="pack-fpack"[^>]*disabled/);

  const bareTickerRe = /(?<!\d)(?:00\d{4}|30\d{4}|60\d{4}|68\d{4})(?:\.(?:SZ|SH))?(?!\d)/;
  for (const html of [topHtml, masterCollapsedGate, masterExpandedGate, masterUnlocked, inspThin, inspSig, inspStale, inspTheater, arenaMaster, arenaInsp, hypo]) {
    assert.equal(bareTickerRe.test(html), false, 'Rendered HTML leaked a bare 6-digit stock code!');
    for (const bad of BANNED_ENGINEER_CHATTER) {
      assert.equal(html.includes(bad), false, `Rendered HTML leaked engineer chatter: ${bad}`);
    }
  }
});

test('Factor frontend CSS and all 9 JS files enforce zero bare colors, motion shield, zero custom scrollbars, and <= 600 lines', () => {
  assert.equal(/#[0-9a-fA-F]{3,8}\b/.test(FACTOR_CSS), false);
  assert.equal(/\brgba?\s*\(|\bhsla?\s*\(/i.test(FACTOR_CSS), false);
  assert.equal(FACTOR_CSS.includes('::-webkit-scrollbar'), false);
  assert.ok(FACTOR_CSS.includes('html[data-userfx="off"]'));
  assert.ok(FACTOR_CSS.includes('prefers-reduced-motion:reduce'));

  const jsFiles = [
    path.join(PLUGIN_ROOT, 'frontend.js'),
    path.join(PLUGIN_ROOT, 'frontend/css.js'),
    path.join(PLUGIN_ROOT, 'frontend/market_meta.js'),
    path.join(PLUGIN_ROOT, 'frontend/shelf_view.js'),
    path.join(PLUGIN_ROOT, 'frontend/exit_view.js'),
    path.join(PLUGIN_ROOT, 'frontend/workbench_view.js'),
    path.join(PLUGIN_ROOT, 'frontend/inspector_view.js'),
    path.join(PLUGIN_ROOT, 'frontend/arena_view.js'),
    path.join(PLUGIN_ROOT, 'frontend/reaction_view.js'),
    path.join(PLUGIN_ROOT, 'frontend/deep_verify_view.js'),
  ];
  for (const fp of jsFiles) {
    const src = fs.readFileSync(fp, 'utf8');
    const lines = src.split(/\r?\n/).length;
    assert.ok(lines <= 600, `${path.basename(fp)} exceeded 600-line budget (${lines})`);
  }
});

test('Manual synthesis, SimReplay race cancel, 4-step waterfall reaction, Deep Verify, and Arena context work end-to-end', async () => {
  const card = Object.create(factorPlugin.cards[0]);
  let currentAsof = '2026-12-25';
  let cookPosts = 0, reactPosts = 0, deepPosts = 0, lastArenaBody = null, lastReactBody = null;
  let pendingOldEvalResolve = null;

  const host = { innerHTML: '', addEventListener() {} };
  const userStrategies = [
    { strategy_id: 'universe_default', label: '全市场自由合成', source_kind: 'default', default_horizon: 5 },
    { strategy_id: 'sel:b2', label: 'B2 放量突破', source_kind: 'panel_selection', default_horizon: 20, desc: '多头放量突破' },
    { strategy_id: 'ext:custom_paste', label: '导入历史信号', source_kind: 'external_paste', default_horizon: 10 },
  ];
  const ctx = {
    api: {
      async get(url) {
        if (url.startsWith('/catalog')) {
          return {
            asof: currentAsof,
            is_replay: currentAsof !== '2026-12-25',
            regimes: [{ id: 'STATE_TREND', label: '主升顺风', days: 30 }],
            market_gates: DEFAULT_MARKET_GATES,
            factors: [
              { factor_id: 'sp_skel_chip_res', cn_name: '骨架筹码强共振', tier: 'A_NATIVE_STRUCTURAL', family: 'dual_line', default_neutralize: 'none', available: true },
              { factor_id: 'sp_anti_chase_brk', cn_name: '防半空追高破轨', tier: 'A_NATIVE_STRUCTURAL', family: 'dual_line', default_neutralize: 'none', available: true },
            ],
            user_strategies: userStrategies,
            pets: [],
          };
        }
        if (url.startsWith('/user_strategies')) return { ok: true, strategies: userStrategies };
        return { items: [], cards: [] };
      },
      post(url, body) {
        if (url === '/cook') {
          cookPosts += 1;
          const snapAsof = currentAsof;
          if (snapAsof === '2026-12-25' && !pendingOldEvalResolve) {
            return new Promise((resolve) => { pendingOldEvalResolve = resolve; });
          }
          return Promise.resolve({
            ok: true, asof: snapAsof, recommended_dish_id: 'fast_stir',
            dishes: [{
              dish_id: 'fast_stir', title: '短线快做版', pack_id: `fp_${snapAsof}`,
              dish_factors: body.factors, selected_gates: body.selected_gates, factor_roles: body.factor_roles,
              horizon_days: 5, enabled_regimes: ['STATE_TREND'],
              grade: 'SIGNATURE', status_gate: 'PASS', badge_text: '招牌', guard_badge: 'N=120天', guard_passed: true, story: '过关', metrics: {},
            }],
          });
        }
        if (url === '/react') {
          reactPosts += 1;
          lastReactBody = body;
          return Promise.resolve({
            ok: true, reaction_mode: 'HISTORICAL_REACTION', asof: currentAsof, horizon_days: body.horizon_days, elapsed_ms: 88.2,
            base_strategy: { strategy_id: 'sel:b2', label: 'B2 放量突破', source_kind: 'panel_selection' },
            eval_window: { total_days: 420, oos_split_date: '2025-04-01', cost_rt_bps: 18.0 },
            purification_waterfall: {
              full: [
                { step_id: 'raw_playbook', label: '① 裸战法基线', n: 200, keep_rate_pct: 100, ex_h_pct: 0.80, step_delta_ex_pct: 0 },
                { step_id: 'after_style_pool', label: '② +股票范围', n: 150, keep_rate_pct: 75, ex_h_pct: 1.15, step_delta_ex_pct: 0.35 },
                { step_id: 'after_market_gate', label: '③ +开仓闸门', n: 130, keep_rate_pct: 65, ex_h_pct: 1.55, step_delta_ex_pct: 0.40 },
                { step_id: 'after_factors', label: '④ +因子提纯', n: 90, keep_rate_pct: 45, ex_h_pct: 2.25, step_delta_ex_pct: 0.70 },
              ],
            },
            three_col_ledger: {
              full: {
                horizon_days: body.horizon_days,
                baseline: { n: 200, win_rate_pct: 51.0, ex_h_pct: 0.80, ex10_pct: 0.45, ex20_pct: 0.80, cr5_pct: 9.2, mtm_max_dd_pct: -14.2 },
                kept: { n: 90, keep_rate_pct: 45.0, win_rate_pct: 58.5, ex_h_pct: 2.25, ex10_pct: 1.25, ex20_pct: 2.25, cr5_pct: 5.4, mtm_max_dd_pct: -8.6 },
                dropped: { n: 110, keep_rate_pct: 55.0, win_rate_pct: 44.8, ex_h_pct: -0.39, ex10_pct: -0.20, ex20_pct: -0.39, cr5_pct: 12.3, mtm_max_dd_pct: -17.5 },
                delta_ex_h_pct: 1.45, delta_cr5_pct: -3.8, delta_dd_pct: 5.6,
              },
            },
            curves: { curve_kind: 'purify3col', dates: ['2025-01-02', '2026-12-25'], baseline_nav: [1.0, 1.12], kept_nav: [1.0, 1.31], dropped_nav: [1.0, 0.92] },
            orthogonal_slices: { style_pools: [], amv_weather: [] },
            single_factor_scan: { scanned_count: 30, best_partners: [], worst_clashes: [] },
            pack_preview: { pack_id: 'fp_26m12d25_react', guard_passed: true, sample_days: 65, dsr: 0.91 },
          });
        }
        if (url === '/deep_verify') {
          deepPosts += 1;
          return Promise.resolve({
            ok: true, verify_mode: 'STRATEGY_PURIFICATION', asof: currentAsof, horizon_days: body.horizon_days, tightness: body.tightness,
            oos_split_date: '2025-04-01', oos_end_date: '2026-11-30', elapsed_ms: 75.0,
            plateau: { verdict_code: 'PLATEAU_ROBUST', verdict_label: '🏔️ 稳健高原', verdict_tone: 'good', verdict_summary: '高原稳健', horizons: [5, 10, 20], tightness_gears: [{ id: 'loose', label: '宽松排雷' }, { id: 'standard', label: '标准提纯' }, { id: 'strict', label: '严选掐尖' }], cells: [] },
            stress_audit: { standard_18bps: { n: 90, ex_pct: 1.22, delta_ex_pct: 1.45, win_rate_pct: 58.5, passed: true }, double_friction_36bps: { n: 90, ex_pct: 1.04, delta_ex_pct: 1.27, passed: true }, ex_top3_outliers: { removed_count: 3, ex_pct: 0.85, delta_ex_pct: 0.98, passed: true } },
            yearly_breakdown: { positive_years: 2, total_years: 2, rows: [] },
          });
        }
        if (url === '/arena') {
          lastArenaBody = body;
          return Promise.resolve({ ok: true, arena_kind: 'HISTORICAL_PK', asof: currentAsof, amv_zones: [], sentiment_slices: [] });
        }
        return Promise.resolve({ ok: true });
      },
    },
  };

  await card.mount(host, ctx);
  assert.equal(cookPosts, 0);
  assert.equal(card.collapsedTiers.has('market_gate'), true);

  const manualCook = card._runEval();
  await new Promise((r) => setTimeout(r, 15));
  currentAsof = '2026-06-01';
  const clockSwitch = card.onSimClockChange({ dateChanged: true, session: { mode: 'replay' } });
  pendingOldEvalResolve({ ok: true, asof: '2026-12-25', recommended_dish_id: 'fast_stir', dishes: [] });
  await Promise.all([manualCook, clockSwitch]);
  assert.equal(card.catalog.asof, '2026-06-01');
  assert.equal(card.cookResult, null);

  // Switch to sel:b2 with horizonDays=10, run Reaction + Deep Verify + Arena
  card.baseStrategyId = 'sel:b2';
  card.horizonDays = 10;
  card.selectedGates = ['gate_amv_non_bear'];
  card.factorRoles = { sp_anti_chase_brk: defaultFactorRole('sp_anti_chase_brk') };
  card._markDirty();
  assert.equal(reactPosts, 0);

  await card._runReaction();
  assert.equal(reactPosts, 1);
  assert.equal(lastReactBody.horizon_days, 10);
  assert.ok(host.innerHTML.includes('① 裸战法基线'));
  assert.ok(host.innerHTML.includes('④ +因子提纯'));
  assert.ok(host.innerHTML.includes('Ex10 净超额'));
  assert.ok(host.innerHTML.includes('18.0bps'));

  await card._runDeepVerify();
  assert.equal(deepPosts, 1);
  assert.ok(host.innerHTML.includes('🏔️ 稳健高原'));
  assert.ok(host.innerHTML.includes('+1.22%'));
  assert.ok(host.innerHTML.includes('+1.04%'));
  assert.equal(host.innerHTML.includes('fw-md-pre'), false);

  card.reactTightness = 'strict';
  assert.equal(card._buildReactionSavePayload().tightness, 'strict');

  await card._runArena();
  assert.equal(lastArenaBody.base_strategy_id, 'sel:b2');
  assert.deepEqual(lastArenaBody.selected_gates, ['gate_amv_non_bear']);

  // V1.10 Exit & Risk-Control rules: 2-group x 3-rule auto-switch, 5-step waterfall, +1d stress KPI, Free-Synthesis suspension & fpack reload
  assert.equal(DEFAULT_EXIT_RULES.length, 6);
  const ex1 = toggleExitSelection([], 'stop_atr2', 'left');
  assert.deepEqual(ex1.next, ['stop_atr2']);
  const exSwitch = toggleExitSelection(ex1.next, 'stop_struct35', 'left');
  assert.deepEqual(exSwitch.next, ['stop_struct35']);
  assert.equal(exSwitch.replacedName, '2倍ATR止损');
  const exBoth = toggleExitSelection(exSwitch.next, 'trend_st2', 'left');
  assert.deepEqual(exBoth.next, ['stop_struct35', 'trend_st2']);
  const exSolo = toggleExitSelection(exBoth.next, 'circuit_amv_bear', 'right');
  assert.deepEqual(exSolo.next, ['circuit_amv_bear']);
  assert.deepEqual(normalizeExitSelection(['trend_st2', 'stop_atr2', 'trail_atr3']), ['trail_atr3', 'trend_st2']);

  const b1ExitWarn = analyzeBasketClient([], [], [], {}, 'sel:b1', ['trend_st2'], 'dividend');
  assert.ok(b1ExitWarn.some((n) => n.text.includes('双日破快线护航')));

  card.selectedExits = ['stop_atr2', 'trend_st2'];
  card.exitDrawerOpen = true;
  card._markDirty();
  assert.ok(host.innerHTML.includes('离场与风控规则'));
  assert.ok(host.innerHTML.includes('2倍ATR硬止损'));
  assert.ok(host.innerHTML.includes('双日破快线护航'));
  assert.ok(host.innerHTML.includes('最长周期'));

  // Free-Synthesis (`universe_default`) suspends exits without erasing them
  card.baseStrategyId = 'universe_default';
  card.exitDrawerOpen = false;
  card._markDirty();
  assert.deepEqual(card._activeExits(), []);
  assert.ok(host.innerHTML.includes('仅战法可用'));
  assert.ok(host.innerHTML.includes('已暂存 2 项'));

  // Restore playbook -> exits automatically reactivate and flow into /react, /deep_verify & 5-step waterfall
  card.baseStrategyId = 'sel:b2';
  assert.deepEqual(card._activeExits(), ['stop_atr2', 'trend_st2']);
  card.reactionResult = {
    ok: true, reaction_mode: 'HISTORICAL_REACTION', asof: currentAsof, horizon_days: 20, elapsed_ms: 64.0,
    base_strategy: { strategy_id: 'sel:b2', label: 'B2 放量突破', source_kind: 'panel_selection' },
    selected_factors: ['sp_skel_chip_res'], selected_exits: ['stop_atr2', 'trend_st2'],
    eval_window: { total_days: 420, oos_split_date: '2025-04-01', cost_rt_bps: 18.0 },
    purification_waterfall: {
      full: [
        { step_id: 'raw_playbook', label: '① 裸战法基线', n: 200, keep_rate_pct: 100, ex_h_pct: 0.80, step_delta_ex_pct: 0 },
        { step_id: 'after_style_pool', label: '② +股票范围', n: 150, keep_rate_pct: 75, ex_h_pct: 1.10, step_delta_ex_pct: 0.30 },
        { step_id: 'after_market_gate', label: '③ +开仓闸门', n: 130, keep_rate_pct: 65, ex_h_pct: 1.45, step_delta_ex_pct: 0.35 },
        { step_id: 'after_factors', label: '④ +因子提纯', n: 90, keep_rate_pct: 45, ex_h_pct: 2.05, step_delta_ex_pct: 0.60 },
        { step_id: 'after_exits', label: '⑤ +离场风控', n: 90, keep_rate_pct: 45, ex_h_pct: 2.48, step_delta_ex_pct: 0.43 },
      ],
    },
    three_col_ledger: {
      full: {
        horizon_days: 20,
        baseline: { n: 200, win_rate_pct: 51.0, ex_h_pct: 0.80, ex10_pct: 0.45, ex20_pct: 0.80, cr5_pct: 9.2, mtm_max_dd_pct: -18.2 },
        kept: { n: 90, keep_rate_pct: 45.0, win_rate_pct: 60.2, ex_h_pct: 2.48, ex10_pct: 1.25, ex20_pct: 2.05, cr5_pct: 4.1, mtm_max_dd_pct: -9.4 },
        dropped: { n: 110, keep_rate_pct: 55.0, win_rate_pct: 44.8, ex_h_pct: -0.39, ex10_pct: -0.20, ex20_pct: -0.39, cr5_pct: 12.3, mtm_max_dd_pct: -17.5 },
        delta_ex_h_pct: 1.68, delta_cr5_pct: -5.1, delta_dd_pct: 8.8,
      },
    },
    exit_ablation: {
      full: {
        n: 90, fixed_hold_days: 20.0, avg_hold_days: 10.4, early_exit_count: 58, early_exit_rate_pct: 64.4,
        net_exit_lift_pct: 0.43, exit_bps_per_day: 14.9, fixed_payoff: 1.51, exit_payoff: 2.42,
        fixed_mtm_dd_pct: -15.6, exit_mtm_dd_pct: -9.4, dd_cut_pct: 6.2, avg_invested_pct: 68.0,
        fixed_calmar_1x: 0.24, exit_calmar_1x: 0.58, cash_dilution_warn: false,
        save_count: 22, save3_pct: 24.4, regret_count: 9, regret5_pct: 10.0,
      },
    },
    exit_rule_scan: {
      split_date: '2025-04-01', horizon_days: 20, best_exit_id: 'trend_st2',
      items: [{
        exit_id: 'trend_st2', name: '双日破快线护航', fit_track: 'alpha', fit_label: '⚡ 盲测增厚',
        oos_avg_hold_days: 10.2, oos_early_exit_rate_pct: 63.0, oos_lift_pct: 0.45, oos_dd_cut_pct: 7.4,
        oos_save3_pct: 26.0, oos_regret5_pct: 11.0,
      }],
    },
    curves: { curve_kind: 'purify3col', dates: ['2025-01-02', '2026-06-01'], baseline_nav: [1.0, 1.12], kept_nav: [1.0, 1.36], dropped_nav: [1.0, 0.92] },
    orthogonal_slices: { style_pools: [], amv_weather: [] },
    single_factor_scan: { scanned_count: 30, best_partners: [], worst_clashes: [] },
    pack_preview: { pack_id: 'fp_26m06d01_exit', status_gate: 'PASS', guard_passed: true, dojo_ready: true, sample_days: 65, dsr: 0.93 },
  };
  card.deepVerifyResult = {
    ok: true, verify_mode: 'STRATEGY_PURIFICATION', horizon_days: 20, tightness: 'standard', oos_split_date: '2025-04-01',
    plateau: { verdict_code: 'PLATEAU_ROBUST', verdict_label: '🏔️ 稳健高原', verdict_tone: 'good', verdict_summary: '高原稳健', horizons: [5, 10, 20], tightness_gears: [{ id: 'loose', label: '宽松排雷' }, { id: 'standard', label: '标准提纯' }, { id: 'strict', label: '严选掐尖' }], cells: [] },
    stress_audit: {
      standard_18bps: { n: 90, ex_pct: 2.48, delta_ex_pct: 1.68, passed: true },
      double_friction_36bps: { n: 90, ex_pct: 2.30, delta_ex_pct: 1.50, passed: true },
      ex_top3_outliers: { removed_count: 3, ex_pct: 1.92, delta_ex_pct: 1.12, passed: true },
      delayed_exit_plus1d: { n: 90, ex_pct: 2.15, delta_ex_pct: 1.35, avg_hold_days: 11.3, passed: true },
    },
    yearly_breakdown: { positive_years: 2, total_years: 2, rows: [] },
  };
  card.basketDirty = false;
  card.reactScanTab = 'exit';
  card._paint();
  assert.ok(host.innerHTML.includes('⑤ +离场风控'));
  assert.ok(host.innerHTML.includes('离场风控体检'));
  assert.ok(host.innerHTML.includes('晚卖1日冲击 (+1d)'));
  assert.ok(host.innerHTML.includes('离场风控盲测配伍榜'));

  await card.unmount();
});
