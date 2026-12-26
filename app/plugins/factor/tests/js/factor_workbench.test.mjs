import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

import { FACTOR_CSS } from '../../frontend/css.js';
import factorPlugin from '../../frontend.js';
import { renderMasterPane, renderTopbar, toggleRegimeCapsule } from '../../frontend/workbench_view.js';
import { buildDefaultHypothesis, renderInspectorPane } from '../../frontend/inspector_view.js';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const PLUGIN_ROOT = path.resolve(__dirname, '../..');

const ALL_REGIMES = [
  'STATE_FREEZE', 'STATE_RECOVERY', 'STATE_TREND',
  'STATE_HEAT', 'STATE_DIVERGE', 'STATE_CHAOS',
];

test('toggleRegimeCapsule supports left-click focus/restore and right-click mute/unmute with min-1 guard', () => {
  // Left-click focuses single regime; second left-click on solo regime restores all 6
  const solo = toggleRegimeCapsule(ALL_REGIMES, ALL_REGIMES, 'STATE_TREND', 'left');
  assert.deepEqual(solo.next, ['STATE_TREND']);
  assert.equal(solo.blockedLast, false);

  const restored = toggleRegimeCapsule(solo.next, ALL_REGIMES, 'STATE_TREND', 'left');
  assert.deepEqual(restored.next, ALL_REGIMES);

  // Right-click extinguishes STATE_FREEZE and STATE_CHAOS
  const r1 = toggleRegimeCapsule(ALL_REGIMES, ALL_REGIMES, 'STATE_FREEZE', 'right');
  assert.equal(r1.next.includes('STATE_FREEZE'), false);
  assert.equal(r1.next.length, 5);

  // Right-clicking muted capsule lights it back up in canonical order
  const r2 = toggleRegimeCapsule(r1.next, ALL_REGIMES, 'STATE_FREEZE', 'right');
  assert.deepEqual(r2.next, ALL_REGIMES);

  // Right-clicking the last remaining lit state is blocked
  const lastGuard = toggleRegimeCapsule(['STATE_RECOVERY'], ALL_REGIMES, 'STATE_RECOVERY', 'right');
  assert.equal(lastGuard.blockedLast, true);
  assert.deepEqual(lastGuard.next, ['STATE_RECOVERY']);
});

test('Master-Detail views render cleanly with zero bare 6-digit stock codes', () => {
  const mockState = {
    mode: 'fast',
    vizTab: 'nav',
    selectedFactors: ['dl_quadrant_score', 'vol_atr_norm_14'],
    horizonDays: 5,
    neutralizeMode: 'default',
    combineMode: 'equal',
    mainlineOnly: false,
    enabledRegimes: ['STATE_RECOVERY', 'STATE_TREND'],
    collapsedTiers: new Set(),
    ownerPet: '鲸鱼娘',
    equipSlot: 'size_multiplier',
    hypothesis: '',
    catalog: {
      asof: '2026-12-25',
      is_replay: false,
      current_regime: 'STATE_TREND',
      universe_summary: { active_on_asof: 1420, mainline_on_asof: 310 },
      counts: { fpacks: 1, pending_approval: 1 },
      regimes: ALL_REGIMES.map((id, i) => ({ id, label: `状态${i + 1}`, days: 40 })),
      factors: [
        {
          factor_id: 'dl_quadrant_score', cn_name: '双线四象限状态分', tier: 'A_NATIVE_STRUCTURAL',
          family: 'dual_line', default_neutralize: 'none', available: true, ic_60d: 0.045, icir_60d: 1.25,
          description: '自适应双线多空共振分',
        },
        {
          factor_id: 'vol_atr_norm_14', cn_name: '14日标准化真实波幅', tier: 'B_CLEAN_PV_5M',
          family: 'low_vol', default_neutralize: 'ind_and_size', available: true, ic_60d: 0.038, icir_60d: 0.92,
          description: '低波动防御因子',
        },
        {
          factor_id: 'twin_exp_ret5', cn_name: '16维历史孪生期望收益', tier: 'A_NATIVE_STRUCTURAL',
          family: 'twin_mae', default_neutralize: 'size_only', available: false,
          unavailable_reason: '待挂载离线特征包 twin_mae_ref.npz', ic_60d: 0, icir_60d: 0,
          description: '孪生期望',
        },
      ],
      pets: [
        {
          pet_name: '鲸鱼娘', style_title: '低波高质量回踩流',
          allowed_families: ['dual_line', 'chip_waterline', 'low_vol', 'pit_fundamental'],
          preferred_slot: 'size_multiplier', max_equipped_cards: 2, cumulative_trials: 2, active_equipped_count: 0,
        },
      ],
    },
    evalResult: {
      pack_id: 'fp_26m12d25_abcdef',
      status_gate: 'PASS',
      elapsed_ms: 412.5,
      metrics: {
        ic_mean: 0.0482, ic_pos_rate: 0.64, icir_ann: 1.38, nw_t_stat: 3.12,
        ann_excess_return: 0.164, excess_max_dd: -0.058, dsr: 0.972, n_trials: 2,
        ann_one_way_turnover: 14.2,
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
      enabled_regimes: ['STATE_RECOVERY', 'STATE_TREND'],
      pet_card_md: '[战术因子包: fp_26m12d25_abcdef | 门禁: PASS]\n样本外表现: RankIC=+0.0482',
    },
    petCards: [
      {
        card_id: 'gene_whale_ab', owner_pet: '鲸鱼娘', slot: 'size_multiplier',
        status: 'AWAITING_HUMAN_APPROVAL', hypothesis: '低波回踩正超额',
        factors: ['dl_quadrant_score', 'vol_atr_norm_14'], val_ic_mean: 0.048, val_dsr: 0.97,
        dojo_records: [
          { campaign_id: 'blind_headwind_c1', equipped_net_exp_bps: 18.5, baseline_net_exp_bps: -4.2, equipped_max_dd: -0.041, baseline_max_dd: -0.089 },
        ],
      },
    ],
  };

  const topHtml = renderTopbar(mockState);
  const masterFast = renderMasterPane(mockState);
  const inspNav = renderInspectorPane(mockState);
  const inspReg = renderInspectorPane({ ...mockState, vizTab: 'regime' });
  const inspDec = renderInspectorPane({ ...mockState, vizTab: 'decay' });
  const masterPets = renderMasterPane({ ...mockState, mode: 'pets' });
  const hypo = buildDefaultHypothesis(mockState);

  assert.ok(topHtml.includes('量化因子工作台'));
  assert.ok(masterFast.includes('is-muted'));
  assert.ok(masterFast.includes('待挂载离线特征包'));
  assert.ok(inspNav.includes('<svg class="fw-svg"'));
  assert.ok(inspReg.includes('+0.0550'));
  assert.ok(inspDec.includes('涨停禁买率'));
  assert.ok(masterPets.includes('批准挂载实盘'));
  assert.ok(hypo.includes('双线四象限状态分'));

  const bareTickerRe = /(?<!\d)(?:00\d{4}|30\d{4}|60\d{4}|68\d{4})(?:\.(?:SZ|SH))?(?!\d)/;
  for (const html of [topHtml, masterFast, inspNav, inspReg, inspDec, masterPets, hypo]) {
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
    path.join(PLUGIN_ROOT, 'frontend/workbench_view.js'),
    path.join(PLUGIN_ROOT, 'frontend/inspector_view.js'),
  ];
  for (const fp of jsFiles) {
    const src = fs.readFileSync(fp, 'utf8');
    const lines = src.split(/\r?\n/).length;
    assert.ok(lines <= 600, `${path.basename(fp)} exceeded 600-line budget (${lines})`);
  }
});

test('onSimClockChange cancels in-flight _runEval so stale live evaluation never overwrites replay state', async () => {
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
            factors: [{ factor_id: 'dl_quadrant_score', cn_name: '双线四象限状态分', tier: 'A_NATIVE_STRUCTURAL', family: 'dual_line', default_neutralize: 'none', available: true }],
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
        return Promise.resolve({ ok: true, pack_id: `fp_${snapAsof}`, asof: snapAsof, status_gate: 'PASS', metrics: {} });
      },
    },
  };

  // Mount triggers initial load; manually start a slow live _runEval that stays in-flight during clock switch
  const mountPromise = card.mount(host, ctx);
  await new Promise((r) => setTimeout(r, 15));
  assert.equal(typeof pendingOldEvalResolve, 'function');

  // Switch SimReplay clock to historical watermark while live /eval_fast is still in flight
  currentAsof = '2026-06-01';
  const clockSwitch = card.onSimClockChange({ dateChanged: true, session: { mode: 'replay' } });
  // Now resolve the stale future '2026-12-25' response AFTER clock switch started
  pendingOldEvalResolve({ ok: true, pack_id: 'fp_LEAK_FUTURE', asof: '2026-12-25', status_gate: 'PASS', metrics: {} });
  await Promise.all([mountPromise, clockSwitch]);

  assert.equal(card.catalog.asof, '2026-06-01');
  assert.equal(card.evalResult.asof, '2026-06-01');
  assert.notEqual(card.evalResult.pack_id, 'fp_LEAK_FUTURE');

  // Same-day intraday -> post-close timeChanged (14:30 -> 15:05 crossing 15:00 watermark, dateChanged=false) MUST reload
  currentAsof = '2026-06-02';
  await card.onSimClockChange({ dateChanged: false, timeChanged: true, session: { mode: 'replay' }, prev: { mode: 'replay' } });
  assert.equal(card.catalog.asof, '2026-06-02');
  await card.unmount();
});
