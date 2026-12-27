import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

import { FACTOR_CSS } from '../../frontend/css.js';
import factorPlugin from '../../frontend.js';
import { FALLBACK_ING, analyzeBasketClient } from '../../frontend/market_meta.js';
import { renderMasterPane, renderTopbar, toggleRegimeCapsule } from '../../frontend/workbench_view.js';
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

test('toggleRegimeCapsule supports left-click focus/restore and right-click mute/unmute with min-1 guard', () => {
  const solo = toggleRegimeCapsule(ALL_REGIMES, ALL_REGIMES, 'STATE_TREND', 'left');
  assert.deepEqual(solo.next, ['STATE_TREND']);
  assert.equal(solo.blockedLast, false);

  const restored = toggleRegimeCapsule(solo.next, ALL_REGIMES, 'STATE_TREND', 'left');
  assert.deepEqual(restored.next, ALL_REGIMES);

  const r1 = toggleRegimeCapsule(ALL_REGIMES, ALL_REGIMES, 'STATE_FREEZE', 'right');
  assert.equal(r1.next.includes('STATE_FREEZE'), false);
  assert.equal(r1.next.length, 5);

  const r2 = toggleRegimeCapsule(r1.next, ALL_REGIMES, 'STATE_FREEZE', 'right');
  assert.deepEqual(r2.next, ALL_REGIMES);

  const lastGuard = toggleRegimeCapsule(['STATE_RECOVERY'], ALL_REGIMES, 'STATE_RECOVERY', 'right');
  assert.equal(lastGuard.blockedLast, true);
  assert.deepEqual(lastGuard.next, ['STATE_RECOVERY']);
});

test('market_meta has zero food-name pollution and analyzeBasketClient catches overlap, clash, & >3 overload', () => {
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
  );
  const joined = clashNotes.map((n) => n.text).join(' ');
  assert.ok(joined.includes('条件偏多'));
  assert.ok(joined.includes('同类重复'));
  assert.ok(joined.includes('方向打架'));

  const balancedNotes = analyzeBasketClient(['vol_atr_norm_14', 'mom_ret_20_skip5'], catalogFactors);
  assert.equal(balancedNotes[0].level, 'ok');
  assert.ok(balancedNotes[0].text.includes('搭配均衡'));
});

test('Factor Synthesis V1.5 hides unmounted cards by default, disables pack-fpack & send-dojo on non-SIGNATURE, and blocks forbidden_factors', () => {
  const mockState = {
    mode: 'fast',
    vizTab: 'nav',
    showNutrition: true,
    showUnavailable: false,
    selectedFactors: ['dl_dist_to_fast', 'vol_atr_norm_14'],
    horizonDays: 5,
    mainlineOnly: false,
    enabledRegimes: ['STATE_RECOVERY', 'STATE_TREND'],
    collapsedTiers: new Set(),
    ownerPet: '鲸鱼娘',
    equipSlot: 'size_multiplier',
    hypothesis: '',
    activeDishId: 'weather_special',
    catalog: {
      asof: '2026-12-25',
      is_replay: false,
      current_regime: 'STATE_TREND',
      universe_summary: { active_on_asof: 3206, mainline_on_asof: 122 },
      counts: { fpacks: 1, pending_approval: 1 },
      regimes: ALL_REGIMES.map((id, i) => ({ id, label: `行情${i + 1}`, days: 40 })),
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
          metrics: {
            valid_days: 44, ic_mean: 0.072, icir_ann: 1.9, ann_excess_return: 0.28,
            excess_max_dd: -0.04, dsr: 0.0, n_trials: 10, ann_one_way_turnover: 5.4,
            regime_ic: { STATE_TREND: { days: 44, ic_mean: 0.072, icir: 0.55 } },
          },
          q_terminal_returns: [-0.02, 0.01, 0.03, 0.07, 0.21],
          tradability_audit: { blocked_buy_ratio: 0.005, delayed_sell_ratio: 0.003, avg_invested_share: 0.22 },
          ic_decay: { '1': 0.04, '5': 0.072, '10': 0.05, '20': 0.03 },
          curves: {
            dates: ['2026-09-01', '2026-12-25'],
            q_navs: [[1, 0.98], [1, 1.01], [1, 1.03], [1, 1.07], [1, 1.21]],
            bench_nav: [1, 1.02],
            excess_nav: [1, 1.19],
          },
          pet_card_md: '[战术因子包: fp_26m12d25_weat | 门禁: FAIL]',
        },
      ],
    },
    petCards: [
      {
        card_id: 'gene_whale_ab', owner_pet: '鲸鱼娘', slot: 'size_multiplier',
        status: 'AWAITING_HUMAN_APPROVAL', hypothesis: '低波回踩正超额',
        factors: ['dl_dist_to_fast', 'vol_atr_norm_14'], val_ic_mean: 0.048, val_dsr: 0.97,
        dojo_records: [
          { campaign_id: 'blind_headwind_c1', equipped_net_exp_bps: 18.5, baseline_net_exp_bps: -4.2, equipped_max_dd: -0.041, baseline_max_dd: -0.089 },
        ],
      },
    ],
  };

  const topHtml = renderTopbar(mockState);
  const masterDefault = renderMasterPane(mockState);
  const masterShowUnavail = renderMasterPane({ ...mockState, showUnavailable: true });
  const inspThin = renderInspectorPane(mockState);
  const inspSig = renderInspectorPane({ ...mockState, activeDishId: 'fast_stir' });
  const inspForbidden = renderInspectorPane({
    ...mockState,
    activeDishId: 'fast_stir',
    cookResult: {
      ...mockState.cookResult,
      dishes: [{ ...mockState.cookResult.dishes[0], dish_factors: ['dl_fast_slow_spread', 'vol_atr_norm_14'] }],
    },
  });
  const masterPets = renderMasterPane({ ...mockState, mode: 'pets' });
  const hypo = buildDefaultHypothesis(mockState);

  assert.ok(topHtml.includes('因子合成台'));
  assert.ok(masterDefault.includes('贴着快线低吸'));
  assert.ok(masterDefault.includes('走势平稳低波动'));
  // Unmounted card hidden by default, shown cleanly when showUnavailable=true without raw .npz in card body
  assert.equal(masterDefault.includes('相似K线看涨'), false);
  assert.ok(masterDefault.includes('显示未挂载 (1)'));
  assert.ok(masterShowUnavail.includes('相似K线看涨'));
  assert.ok(masterShowUnavail.includes('暂未挂载'));

  // P1-2: BOTH pack-fpack and send-dojo MUST be disabled on THIN_SAMPLE dish!
  assert.match(inspThin, /data-fw-act="pack-fpack"[^>]*disabled/);
  assert.match(inspThin, /data-fw-act="send-dojo"[^>]*disabled/);
  // SIGNATURE dish unlocks both buttons, unless forbidden_factors hits!
  assert.doesNotMatch(inspSig, /data-fw-act="pack-fpack"[^>]*disabled/);
  assert.doesNotMatch(inspSig, /data-fw-act="send-dojo"[^>]*disabled/);
  assert.match(inspForbidden, /data-fw-act="send-dojo"[^>]*disabled/);
  assert.ok(inspForbidden.includes('禁用'));

  assert.ok(masterPets.includes('批准挂载实盘'));
  assert.ok(hypo.includes('贴着快线低吸'));

  const bareTickerRe = /(?<!\d)(?:00\d{4}|30\d{4}|60\d{4}|68\d{4})(?:\.(?:SZ|SH))?(?!\d)/;
  for (const html of [topHtml, masterDefault, masterShowUnavail, inspThin, inspSig, inspForbidden, masterPets, hypo]) {
    assert.equal(bareTickerRe.test(html), false, 'Rendered HTML leaked a bare 6-digit stock code!');
  }
});

test('Factor frontend CSS and JS strictly enforce zero bare colors, zero custom scrollbars, and <= 600 lines', () => {
  assert.equal(/#[0-9a-fA-F]{3,8}\b/.test(FACTOR_CSS), false);
  assert.equal(/\brgba?\s*\(|\bhsla?\s*\(/i.test(FACTOR_CSS), false);
  assert.equal(FACTOR_CSS.includes('::-webkit-scrollbar'), false);
  assert.ok(FACTOR_CSS.includes('minmax(0,58fr) minmax(0,42fr)'));
  assert.ok(FACTOR_CSS.includes('1079px'));

  const jsFiles = [
    path.join(PLUGIN_ROOT, 'frontend.js'),
    path.join(PLUGIN_ROOT, 'frontend/css.js'),
    path.join(PLUGIN_ROOT, 'frontend/market_meta.js'),
    path.join(PLUGIN_ROOT, 'frontend/workbench_view.js'),
    path.join(PLUGIN_ROOT, 'frontend/inspector_view.js'),
  ];
  for (const fp of jsFiles) {
    const src = fs.readFileSync(fp, 'utf8');
    const lines = src.split(/\r?\n/).length;
    assert.ok(lines <= 600, `${path.basename(fp)} exceeded 600-line budget (${lines})`);
  }
});

test('onSimClockChange and _scheduleEval cancel in-flight _runEval and _buildDishPayload preserves dish_factors + recipe_mode', async () => {
  const card = Object.create(factorPlugin.cards[0]);
  let currentAsof = '2026-12-25';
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
            factors: [{ factor_id: 'dl_dist_to_fast', cn_name: '收盘偏离自适应快线', tier: 'A_NATIVE_STRUCTURAL', family: 'dual_line', default_neutralize: 'none', available: true }],
            pets: [],
          };
        }
        return { items: [], cards: [] };
      },
      post(_url, _body) {
        const snapAsof = currentAsof;
        if (snapAsof === '2026-12-25' && !pendingOldEvalResolve) {
          return new Promise((resolve) => { pendingOldEvalResolve = resolve; });
        }
        return Promise.resolve({
          ok: true, asof: snapAsof, recommended_dish_id: 'fast_stir',
          dishes: [{
            dish_id: 'fast_stir', title: '短线快做版', pack_id: `fp_${snapAsof}`,
            dish_factors: ['dl_dist_to_fast'], horizon_days: 5, enabled_regimes: ['STATE_TREND'],
            grade: 'SIGNATURE', status_gate: 'PASS', badge_text: '招牌', guard_badge: 'N=120天', guard_passed: true, story: '过关', metrics: {},
          }],
        });
      },
    },
  };

  const mountPromise = card.mount(host, ctx);
  await new Promise((r) => setTimeout(r, 15));
  assert.equal(typeof pendingOldEvalResolve, 'function');

  // Verify _scheduleEval immediately bumps _evalSeq before debounce timer fires
  const prevEvalSeq = card._evalSeq;
  card._scheduleEval();
  assert.ok(card._evalSeq > prevEvalSeq);

  currentAsof = '2026-06-01';
  const clockSwitch = card.onSimClockChange({ dateChanged: true, session: { mode: 'replay' } });
  pendingOldEvalResolve({
    ok: true, asof: '2026-12-25', recommended_dish_id: 'fast_stir',
    dishes: [{ dish_id: 'fast_stir', title: '未来剧透', pack_id: 'fp_LEAK_FUTURE', grade: 'SIGNATURE', status_gate: 'PASS', badge_text: '招牌', guard_badge: 'N=120天', guard_passed: true, story: '剧透', metrics: {} }],
  });
  await Promise.all([mountPromise, clockSwitch]);

  assert.equal(card.catalog.asof, '2026-06-01');
  assert.equal(card.cookResult.asof, '2026-06-01');
  assert.notEqual(card.cookResult.dishes[0].pack_id, 'fp_LEAK_FUTURE');

  const payload = card._buildDishPayload({
    dish_id: 'weather_special', dish_factors: ['vol_atr_norm_14'], horizon_days: 5, enabled_regimes: ['STATE_TREND'],
  });
  assert.equal(payload.recipe_mode, 'weather_special');
  assert.deepEqual(payload.factors, ['vol_atr_norm_14']);

  await card.unmount();
});
