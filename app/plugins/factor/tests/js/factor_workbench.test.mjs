import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

import { FACTOR_CSS } from '../../frontend/css.js';
import factorPlugin from '../../frontend.js';
import { DEFAULT_MARKET_GATES, FALLBACK_ING, analyzeBasketClient, defaultFactorRole, nextFactorRole } from '../../frontend/market_meta.js';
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

test('toggleGateSelection and toggleRegimeCapsule enforce cap, solo, and restore rules cleanly', () => {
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

test('Factor Workbench V1.6 shows Shelf 5 gates, displays locked cards openly with unlock drawer, renders theater & arena, and enforces SIGNATURE/stale guards', () => {
  const mockState = {
    mode: 'fast',
    vizTab: 'nav',
    showNutrition: true,
    basketDirty: false,
    evaluating: false,
    theaterStep: 1,
    justRevealed: true,
    unlockFid: '',
    selectedFactors: ['dl_dist_to_fast', 'vol_atr_norm_14'],
    selectedGates: ['gate_amv_non_bear'],
    factorRoles: { vol_atr_norm_14: 'veto' },
    horizonDays: 5,
    mainlineOnly: false,
    enabledRegimes: ALL_REGIMES,
    collapsedTiers: new Set(),
    ownerPet: '鲸鱼娘',
    equipSlot: 'size_multiplier',
    hypothesis: '',
    activeDishId: 'weather_special',
    arenaSource: 'basket',
    arenaPeerId: 'peer_b2',
    arenaHorizon: 5,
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
        {
          factor_id: 'dl_dist_to_fast', cn_name: '收盘偏离自适应快线', tier: 'A_NATIVE_STRUCTURAL',
          family: 'dual_line', default_neutralize: 'none', available: true, ic_60d: 0.045, icir_60d: 1.25,
        },
        {
          factor_id: 'vol_atr_norm_14', cn_name: '14日标准化真实波幅', tier: 'B_CLEAN_PV_5M',
          family: 'low_vol', default_neutralize: 'ind_and_size', available: true, ic_60d: 0.038, icir_60d: 0.92,
        },
        {
          factor_id: 'twin_exp_ret5', cn_name: '16维历史孪生期望收益', tier: 'A_NATIVE_STRUCTURAL',
          family: 'twin_mae', default_neutralize: 'size_only', available: false,
          unavailable_reason: '待挂载离线特征包 twin_mae_ref.npz', ic_60d: 0, icir_60d: 0,
        },
      ],
      pets: [
        {
          pet_name: '鲸鱼娘', style_title: '低波高质量回踩流',
          allowed_families: ['dual_line', 'chip_waterline', 'low_vol', 'pit_fundamental'],
          forbidden_factors: ['dl_fast_slow_spread'],
          preferred_slot: 'size_multiplier', max_equipped_cards: 2, cumulative_trials: 2, active_equipped_count: 0,
        },
      ],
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
          guard_badge: '✓ 有效样本 N=142天(占59%) · 第2次防过拟合校验通过(置信 96%)',
          guard_passed: true, story: '真材实料过关配方。',
          enabled_regimes: ['STATE_RECOVERY', 'STATE_TREND'],
          enabled_regime_labels: ['行情2', '行情3'],
          metrics: {
            valid_days: 142, ic_mean: 0.0482, icir_ann: 1.38, nw_t_stat: 3.12,
            ann_excess_return: 0.164, excess_max_dd: -0.058, dsr: 0.96, n_trials: 2,
            ann_one_way_turnover: 11.2,
            regime_ic: { STATE_TREND: { days: 40, ic_mean: 0.055, icir: 0.42 } },
          },
          q_terminal_returns: [-0.05, -0.01, 0.03, 0.08, 0.17],
          tradability_audit: { blocked_buy_ratio: 0.012, delayed_sell_ratio: 0.008, avg_invested_share: 0.68 },
          ic_decay: { '1': 0.031, '5': 0.048, '10': 0.041, '20': 0.029 },
          curves: {
            dates: ['2026-06-01', '2026-09-01', '2026-12-25'],
            q_navs: [[1, 0.98, 0.95], [1, 0.99, 0.99], [1, 1.01, 1.03], [1, 1.04, 1.08], [1, 1.09, 1.17]],
            bench_nav: [1, 1.01, 1.02],
            excess_nav: [1, 1.07, 1.15],
          },
          pet_card_md: '[战术因子包: fp_26m12d25_fast | 门禁: PASS]',
        },
        {
          dish_id: 'weather_special', title: '🌤️ 挑天特调版', subtitle: '仅用后半程未见盲测期计分',
          pack_id: 'fp_26m12d25_weat', dish_factors: ['dl_dist_to_fast', 'vol_atr_norm_14'],
          horizon_days: 5, sample_days: 44,
          grade: 'THIN_SAMPLE', status_gate: 'FAIL', badge_text: '⚠️ 样本太少 · 禁封招牌',
          guard_badge: '⚠️ 薄样本 纯盲测样本 N=44天(不足60天硬门槛) · 严禁标为招牌',
          guard_passed: false, story: '有效样本不足60天，按铁律禁封招牌。',
          enabled_regimes: ['STATE_TREND'],
          enabled_regime_labels: ['行情3'],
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
      amv_zones: [
        {
          zone_id: 'amv_bull', zone_title: 'AMV 多头区（增量进攻场）', stamp: '🏆 击败同行 · 主场舒适区', tone: 'good',
          my: { env_days: 92, active_days: 88, hit_count: 880, mean_excess_pct: 1.42, win_rate_pct: 58.5, crash_rate_pct: 4.1 },
          role_peer: { peer_id: 'peer_b2', peer_name: 'B2 放量突破', active_days: 85, hit_count: 410, mean_excess_pct: 1.15, win_rate_pct: 55.0, crash_rate_pct: 6.2 },
          focus_peer: { peer_id: 'peer_b2', peer_name: 'B2 放量突破', active_days: 85, hit_count: 410, mean_excess_pct: 1.15, win_rate_pct: 55.0, crash_rate_pct: 6.2 },
        },
      ],
      sentiment_slices: [
        { slice_id: 'panic_turn', title: '恐慌杀透右侧拐头', my: { env_days: 18, active_days: 16, mean_excess_pct: 1.85 }, peer_name: 'B1 缩量低吸', peer_mean_excess_pct: 1.32 },
      ],
      discipline_ledger: {
        recommended_gates: ['gate_amv_non_bear', 'gate_thermo_no_heat'],
        recommended_gate_names: ['全A·AMV非空头区', '避开温度计高潮过热'],
        unconditional: { active_days: 230, mean_excess_pct: 0.42, crash_rate_pct: 9.8, max_dd_pct: -12.4 },
        gated: { active_days: 156, mean_excess_pct: 1.18, crash_rate_pct: 4.5, max_dd_pct: -5.6 },
        oos_unconditional_excess_pct: 0.31,
        oos_gated_excess_pct: 0.96,
        oos_active_days: 78,
        oos_verified: true,
        summary_text: '焊上环境锁后超额显著提升且暴雷率下降。',
      },
    },
    petCards: [],
  };

  const topHtml = renderTopbar(mockState);
  const masterDefault = renderMasterPane(mockState);
  const masterUnlocked = renderMasterPane({ ...mockState, unlockFid: 'twin_exp_ret5' });
  const inspThin = renderInspectorPane(mockState);
  const inspSig = renderInspectorPane({ ...mockState, activeDishId: 'fast_stir' });
  const inspStale = renderInspectorPane({ ...mockState, activeDishId: 'fast_stir', basketDirty: true });
  const inspTheater = renderInspectorPane({ ...mockState, evaluating: true });
  const arenaMaster = renderMasterPane({ ...mockState, mode: 'arena' });
  const arenaInsp = renderInspectorPane({ ...mockState, mode: 'arena' });
  const hypo = buildDefaultHypothesis(mockState);

  assert.ok(topHtml.includes('策略环境擂台'));
  assert.ok(masterDefault.includes('大盘与情绪总闸门'));
  assert.ok(masterDefault.includes('全A·AMV处于多头区'));
  // V1.6: Unavailable card is openly displayed by default with lock badge; clicking opens inline unlock drawer!
  assert.ok(masterDefault.includes('相似K线看涨'));
  assert.ok(masterDefault.includes('待挂载孪生包'));
  assert.equal(masterDefault.includes('点亮解锁指引'), false);
  assert.ok(masterUnlocked.includes('点亮解锁指引'));
  assert.ok(masterUnlocked.includes('twin_mae_ref.npz'));

  // Two-layer basket + role pill + theater + flip class
  assert.ok(inspSig.includes('🛡️排雷'));
  assert.ok(inspSig.includes('is-flip'));
  assert.ok(inspTheater.includes('合成炉运转中'));
  assert.ok(inspTheater.includes('鲸鱼娘'));

  // Guards: THIN_SAMPLE AND stale dirty basket MUST disable pack-fpack & send-dojo!
  assert.match(inspThin, /data-fw-act="pack-fpack"[^>]*disabled/);
  assert.match(inspThin, /data-fw-act="send-dojo"[^>]*disabled/);
  assert.doesNotMatch(inspSig, /data-fw-act="pack-fpack"[^>]*disabled/);
  assert.doesNotMatch(inspSig, /data-fw-act="send-dojo"[^>]*disabled/);
  assert.match(inspStale, /data-fw-act="pack-fpack"[^>]*disabled/);
  assert.match(inspStale, /data-fw-act="send-dojo"[^>]*disabled/);

  // Arena view & one-click weld lock button + arenaDirty stale lock block
  const arenaInspDirty = renderInspectorPane({ ...mockState, mode: 'arena', arenaDirty: true });
  assert.ok(arenaMaster.includes('B2 放量突破'));
  assert.ok(arenaInsp.includes('管住手增益账单'));
  assert.ok(arenaInsp.includes('焊上这套环境锁回合成篮'));
  assert.doesNotMatch(arenaInsp, /data-fw-act="apply-arena-lock"[^>]*disabled/);
  assert.match(arenaInspDirty, /data-fw-act="apply-arena-lock"[^>]*disabled/);
  assert.ok(hypo.includes('全A·AMV非空头区'));

  const bareTickerRe = /(?<!\d)(?:00\d{4}|30\d{4}|60\d{4}|68\d{4})(?:\.(?:SZ|SH))?(?!\d)/;
  for (const html of [topHtml, masterDefault, masterUnlocked, inspThin, inspSig, inspStale, inspTheater, arenaMaster, arenaInsp, hypo]) {
    assert.equal(bareTickerRe.test(html), false, 'Rendered HTML leaked a bare 6-digit stock code!');
  }
});

test('Factor frontend CSS and all 6 JS files enforce zero bare colors, motion shield, zero custom scrollbars, and <= 600 lines', () => {
  assert.equal(/#[0-9a-fA-F]{3,8}\b/.test(FACTOR_CSS), false);
  assert.equal(/\brgba?\s*\(|\bhsla?\s*\(/i.test(FACTOR_CSS), false);
  assert.equal(FACTOR_CSS.includes('::-webkit-scrollbar'), false);
  assert.ok(FACTOR_CSS.includes('html[data-userfx="off"]'));
  assert.ok(FACTOR_CSS.includes('prefers-reduced-motion:reduce'));

  const jsFiles = [
    path.join(PLUGIN_ROOT, 'frontend.js'),
    path.join(PLUGIN_ROOT, 'frontend/css.js'),
    path.join(PLUGIN_ROOT, 'frontend/market_meta.js'),
    path.join(PLUGIN_ROOT, 'frontend/workbench_view.js'),
    path.join(PLUGIN_ROOT, 'frontend/inspector_view.js'),
    path.join(PLUGIN_ROOT, 'frontend/arena_view.js'),
    path.join(PLUGIN_ROOT, 'frontend/reaction_view.js'),
  ];
  for (const fp of jsFiles) {
    const src = fs.readFileSync(fp, 'utf8');
    const lines = src.split(/\r?\n/).length;
    assert.ok(lines <= 600, `${path.basename(fp)} exceeded 600-line budget (${lines})`);
  }
});

test('Manual synthesis fires ZERO auto-post on mount/edits, cancels in-flight cook on SimReplay clock switch, and welds arena lock cleanly', async () => {
  const card = Object.create(factorPlugin.cards[0]);
  let currentAsof = '2026-12-25';
  let cookPosts = 0;
  let pendingOldEvalResolve = null;

  const host = { innerHTML: '', addEventListener() {} };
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
              { factor_id: 'dl_dist_to_fast', cn_name: '收盘偏离自适应快线', tier: 'A_NATIVE_STRUCTURAL', family: 'dual_line', default_neutralize: 'none', available: true },
              { factor_id: 'vol_atr_norm_14', cn_name: '14日标准化真实波幅', tier: 'B_CLEAN_PV_5M', family: 'low_vol', default_neutralize: 'ind_and_size', available: true },
            ],
            pets: [],
          };
        }
        return { items: [], cards: [] };
      },
      post(url, body) {
        if (url === '/cook') cookPosts += 1;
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
      },
    },
  };

  await card.mount(host, ctx);
  // V1.6 hard requirement: mount + basket edits must NOT auto-fire /cook!
  assert.equal(cookPosts, 0);
  assert.equal(card.basketDirty, true);
  card.selectedGates = ['gate_amv_bull'];
  card.factorRoles = { vol_atr_norm_14: 'filter' };
  card._markDirty();
  assert.equal(cookPosts, 0);

  // Explicit manual synthesis click starts in-place theater and posts /cook
  const manualCook = card._runEval();
  await new Promise((r) => setTimeout(r, 15));
  assert.equal(cookPosts, 1);
  assert.equal(card.evaluating, true);
  assert.ok(host.innerHTML.includes('合成炉运转中'));

  // SimReplay clock change while manual synthesis is in-flight MUST cancel and discard stale future result
  currentAsof = '2026-06-01';
  const clockSwitch = card.onSimClockChange({ dateChanged: true, session: { mode: 'replay' } });
  pendingOldEvalResolve({
    ok: true, asof: '2026-12-25', recommended_dish_id: 'fast_stir',
    dishes: [{ dish_id: 'fast_stir', title: '未来剧透', pack_id: 'fp_LEAK_FUTURE', grade: 'SIGNATURE', status_gate: 'PASS', badge_text: '招牌', guard_badge: 'N=120天', guard_passed: true, story: '剧透', metrics: {} }],
  });
  await Promise.all([manualCook, clockSwitch]);

  assert.equal(card.catalog.asof, '2026-06-01');
  assert.equal(card.cookResult, null);
  assert.equal(cookPosts, 1); // replay switch did NOT auto-fire an unrequested /cook!

  // Manual cook on replay clock succeeds with replay asof
  await card._runEval();
  assert.equal(card.cookResult.asof, '2026-06-01');
  assert.equal(card.basketDirty, false);

  // Weld arena lock back into basket -> marks dirty, switches to fast mode, zero auto-post (blocked if arenaDirty)
  card.mode = 'arena';
  card.arenaResult = { discipline_ledger: { recommended_gates: ['gate_amv_non_bear', 'gate_thermo_no_heat'] } };
  card.arenaDirty = true;
  card._applyArenaLock();
  assert.equal(card.mode, 'arena'); // blocked while arenaDirty!
  card.arenaDirty = false;
  card._applyArenaLock();
  assert.equal(card.mode, 'fast');
  assert.deepEqual(card.selectedGates, ['gate_amv_non_bear', 'gate_thermo_no_heat']);
  assert.equal(card.basketDirty, true);
  assert.equal(cookPosts, 2);

  const payload = card._buildDishPayload({
    dish_id: 'weather_special', dish_factors: ['vol_atr_norm_14'],
    selected_gates: ['gate_amv_non_bear'], factor_roles: { vol_atr_norm_14: 'veto' },
    style_slice: 'growth', style_norm: 'raw_share',
    horizon_days: 5, enabled_regimes: ['STATE_TREND'],
  });
  assert.equal(payload.recipe_mode, 'weather_special');
  assert.equal(payload.style_slice, 'growth');
  assert.equal(payload.style_norm, 'raw_share');
  assert.deepEqual(payload.selected_gates, ['gate_amv_non_bear']);
  assert.deepEqual(payload.factor_roles, { vol_atr_norm_14: 'veto' });

  // Style slice bar & 5-pool contrast table render cleanly with zero auto-post on slice change
  card.styleSlice = 'whitehorse';
  card._markDirty();
  assert.equal(cookPosts, 2);
  assert.ok(host.innerHTML.includes('绩优白马'));
  assert.ok(host.innerHTML.includes('红利低波'));
  assert.ok(host.innerHTML.includes('游资弹性'));

  await card.unmount();
});

test('Factor Workbench V1.8 mounts user base strategies with 0ms dirty switch, renders Mode A 3-col ledger & scan + Mode B zero-bare-code capsules', async () => {
  assert.equal(FALLBACK_ING.sp_skel_chip_res[1], '骨架筹码强共振');
  assert.equal(FALLBACK_ING.sp_anti_chase_brk[1], '防半空追高破轨');

  const card = Object.create(factorPlugin.cards[0]);
  let cookPosts = 0, reactPosts = 0;
  const host = { innerHTML: '', addEventListener() {} };
  const userStrategies = [
    { strategy_id: 'universe_default', label: '全市场自由选股 (默认)', source_kind: 'default' },
    { strategy_id: 'sel:b2', label: '面板选股 · B2 放量突破', source_kind: 'panel_selection', desc: '多头放量突破' },
    { strategy_id: 'wl:grp:ths_today', label: '自选分组 · 同花顺今日精选（2只）', source_kind: 'watchlist_group' },
  ];
  const ctx = {
    api: {
      async get(url) {
        if (url.startsWith('/catalog')) {
          return {
            asof: '2026-12-25', is_replay: false,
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
      async post(url, body) {
        if (url === '/cook') cookPosts += 1;
        if (url === '/react') {
          reactPosts += 1;
          if (body.base_strategy_id === 'wl:grp:ths_today') {
            return {
              ok: true, reaction_mode: 'SNAPSHOT_REACTION', asof: '2026-12-25', elapsed_ms: 42.1,
              anti_hindsight_note: '严禁拿今日股池倒推过去一年的伪造历史净值',
              total_stocks: 2, hit_count: 1, missed_count: 1, warning_count: 1,
              style_distribution: [{ pool_id: 'whitehorse', label: '🏛️ 绩优白马', count: 1, share_pct: 50 }],
              hit_capsules: [{ code: '002371.SZ', name: '北方华创', capsule: '北方华创 002371.SZ', style_label: '🏛️ 绩优白马', spatial_group: 'G3', factor_summary: '骨架筹码强共振 P88' }],
              missed_capsules: [{ code: '600519.SH', name: '贵州茅台', capsule: '贵州茅台 600519.SH', miss_reason: '触发排雷' }],
              warning_capsules: [{ code: '600519.SH', name: '贵州茅台', capsule: '贵州茅台 600519.SH', style_label: '🏛️ 绩优白马', warning_text: '空间G4：放量跌穿骨架下沿外轨飞刀' }],
            };
          }
          return {
            ok: true, reaction_mode: 'HISTORICAL_REACTION', asof: '2026-12-25', elapsed_ms: 128.5,
            base_strategy: { strategy_id: 'sel:b2', label: '面板选股 · B2 放量突破', source_kind: 'panel_selection' },
            eval_window: { total_days: 420, oos_split_date: '2025-04-01', cost_rt_bps: 25.2 },
            three_col_ledger: {
              full: {
                baseline: { n: 200, win_rate_pct: 51.0, ex10_pct: 0.45, ex20_pct: 0.80, cr5_pct: 9.2, mtm_max_dd_pct: -14.2 },
                kept: { n: 120, keep_rate_pct: 60.0, win_rate_pct: 57.5, ex10_pct: 1.12, ex20_pct: 2.05, cr5_pct: 5.8, mtm_max_dd_pct: -9.4 },
                dropped: { n: 80, keep_rate_pct: 40.0, win_rate_pct: 41.2, ex10_pct: -0.55, ex20_pct: -1.08, cr5_pct: 14.3, mtm_max_dd_pct: -18.6 },
                delta_ex20_pct: 1.25, delta_cr5_pct: -3.4, delta_dd_pct: 4.8,
              },
            },
            curves: { dates: ['2025-01-02', '2026-12-25'], baseline_nav: [1.0, 1.12], kept_nav: [1.0, 1.28], dropped_nav: [1.0, 0.91] },
            orthogonal_slices: { style_pools: [], amv_weather: [] },
            single_factor_scan: {
              scanned_count: 30,
              best_partners: [{ factor_id: 'sp_skel_chip_res', ingredient_name: '骨架筹码强共振', recommended_role: 'score', disc_delta_ex20_pct: 1.1, oos_delta_ex20_pct: 1.35, oos_keep_rate_pct: 58.0, oos_verified: true }],
              worst_clashes: [{ factor_id: 'rev_ret_5d', ingredient_name: '短线跌透反弹', recommended_role: 'filter', disc_delta_ex20_pct: -0.6, oos_delta_ex20_pct: -0.95, oos_keep_rate_pct: 48.0, oos_verified: false }],
            },
            pack_preview: { pack_id: 'fp_26m12d25_react', guard_passed: true, sample_days: 85, guard_badge: '✓ 提纯有效' },
          };
        }
        return { ok: true };
      },
    },
  };

  await card.mount(host, ctx);
  // sp_anti_chase_brk defaults to veto role ('🛡️排雷'), and switching baseStrategyId fires ZERO auto POST!
  assert.equal(defaultFactorRole('sp_anti_chase_brk'), 'veto');
  assert.equal(defaultFactorRole('sp_skel_chip_res'), 'score');
  card.selectedFactors = ['sp_skel_chip_res', 'sp_anti_chase_brk'];
  card.factorRoles = { sp_anti_chase_brk: defaultFactorRole('sp_anti_chase_brk') };
  card.baseStrategyId = 'sel:b2';
  card._markDirty();
  assert.equal(cookPosts, 0);
  assert.equal(reactPosts, 0);
  assert.ok(host.innerHTML.includes('测试策略×因子反应'));

  // Manual trigger runs /react Mode A
  await card._runReaction();
  assert.equal(reactPosts, 1);
  assert.equal(cookPosts, 0);
  assert.ok(host.innerHTML.includes('《三列提纯对照账单》'));
  assert.ok(host.innerHTML.includes('《单因子化学反应扫描榜'));
  assert.ok(host.innerHTML.includes('+ 一键加入合成篮'));

  // Switching to static watchlist pool + manual trigger renders Mode B zero-hindsight capsules with ZERO bare 6-digit codes!
  card.baseStrategyId = 'wl:grp:ths_today';
  card._markDirty();
  assert.equal(reactPosts, 1);
  await card._runReaction();
  assert.equal(reactPosts, 2);
  assert.ok(host.innerHTML.includes('北方华创 002371.SZ'));
  assert.ok(host.innerHTML.includes('贵州茅台 600519.SH'));
  const bareNoSuffixRe = /(?<!\d)(?:00\d{4}|30\d{4}|60\d{4}|68\d{4})(?!\.(?:SZ|SH)\b|\d)/;
  assert.equal(bareNoSuffixRe.test(host.innerHTML), false);

  await card.unmount();
});
