// app/tests/js/agent_arena_package_b_v093.test.mjs · Package B 3页签合并、一键随机副本、Tier A/B 双层超额Alpha进化、30px大金冠/避险银盾与 ?v=0.9.3 锁单测
import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

import { normalizeArenaTab } from '../../plugins/agent_arena/frontend.js';
import { renderCampaignTabs, renderActiveCampaignBanner, renderInlineActiveCampaignsCard } from '../../plugins/agent_arena/frontend/campaign_view.js';
import { renderTopbar } from '../../plugins/agent_arena/frontend/pet_view.js';
import {
  readDungeonPrefs,
  writeDungeonPrefs,
  resolveDungeonSeatRoster,
  renderDungeonLauncher,
  handleDungeonLauncherAction,
} from '../../plugins/agent_arena/frontend/dungeon_launcher.js';
import {
  bindAlphaChartTheme,
  computeAlphaChartModel,
  drawAlphaChart,
  formatAlphaHoverSummary,
  hitTestAlphaChartX,
  resolveClickedAlphaWindow,
  renderTierAProgressionCard,
} from '../../plugins/agent_arena/frontend/dungeon_alpha_chart.js';
import {
  renderTrophyBadgeSvg,
  renderDungeonDuelSection,
} from '../../plugins/agent_arena/frontend/dungeon_duel_cards.js';
import {
  filterTierBWindows,
  resolveTierBSelection,
  renderDerbyWorkspace,
} from '../../plugins/agent_arena/frontend/derby_view.js';
import { openCampaignDetail } from '../../plugins/agent_arena/frontend/campaign_replay_player.js';
import { CSS } from '../../plugins/agent_arena/frontend/css.js';

const REPO_ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..', '..', '..');

function makeFakeStorage() {
  const map = new Map();
  return {
    getItem: (k) => (map.has(k) ? map.get(k) : null),
    setItem: (k, v) => map.set(k, String(v)),
  };
}

test('3-tab consolidation maps legacy campaign to derby, adds [全部伙伴] capsule on derby, and opens replay inside derby', async () => {
  assert.equal(normalizeArenaTab('live'), 'live');
  assert.equal(normalizeArenaTab('perf'), 'perf');
  assert.equal(normalizeArenaTab('derby'), 'derby');
  assert.equal(normalizeArenaTab('campaign'), 'derby');
  assert.equal(normalizeArenaTab('unknown'), 'live');

  const state = {
    active_agent_id: 'xiaoqiao',
    seat: { agent_id: 'xiaoqiao', name: '天才游资猫', status: 'ONLINE' },
    seats: [
      { agent_id: 'xiaoqiao', name: '天才游资猫', status: 'ONLINE' },
      { agent_id: 'xiatian', name: '夏天猫猫', status: 'ONLINE' },
    ],
    active_replay: {
      replay_uid: 'tm_rnd_1',
      name: '神秘随机副本 #4821',
      is_random_dungeon: true,
      blind_mode: true,
      day_index: 2,
      campaign_days: 5,
      trade_date: '20250410',
      sim_time: '10:35',
      phase_label: '盘中推演',
      return_pct: 1.85,
    },
    derby_brief: { seat_count: 2, active_replay_seats: 1, total_campaigns: 14 },
  };

  const tabsHtml = renderCampaignTabs(state, 'campaign');
  const tabMatches = tabsHtml.match(/data-aa-act="switch-tab"/g) || [];
  assert.equal(tabMatches.length, 3, 'must render strictly 3 primary tabs');
  assert.match(tabsHtml, /data-aa-tab="derby"[^>]*>🏰 模拟副本与战绩/);
  assert.match(tabsHtml, /aa-tab is-active"[^>]*data-aa-tab="derby"/);

  // Live banner hides real date for active blind random dungeon & jumps to derby
  const bannerHtml = renderActiveCampaignBanner(state, '');
  assert.match(bannerHtml, /神秘随机副本 #4821/);
  assert.match(bannerHtml, /盲测保密中/);
  assert.equal(bannerHtml.includes('20250410'), false);
  assert.match(bannerHtml, /data-aa-tab="derby"/);

  // Topbar shows [👥 全部伙伴] only when activeTab === 'derby'
  const topLive = renderTopbar(state, { activeTab: 'live' });
  assert.doesNotMatch(topLive, /set-derby-agent/);
  const topDerby = renderTopbar(state, { activeTab: 'derby', derbyAgentFilter: 'all' });
  assert.match(topDerby, /aa-desk-all is-active"[^>]*data-aa-act="set-derby-agent"[^>]*data-aa-agent="all"/);
  assert.match(topDerby, /👥 全部伙伴/);

  // openCampaignDetail routes to derby tab and renderDerbyWorkspace renders inline replay workspace
  const fakeCard = {
    _tab: 'live',
    _activeId: 'xiaoqiao',
    _unmounted: false,
    _ctx: { api: { get: async () => ({ agent_id: 'xiaoqiao', agent_name: '天才游资猫', replay_uid: 'tm_1', summary: { name: '五日副本' }, timeline: [], stocks: [], trades: [], equity_curve: [] }) } },
    _render() {},
  };
  await openCampaignDetail(fakeCard, 'xiaoqiao', 'tm_1');
  assert.equal(fakeCard._tab, 'derby');
  const inlineReplayHtml = renderDerbyWorkspace(state, {}, { campReplay: fakeCard._campReplay });
  assert.match(inlineReplayHtml, /← 返回模拟副本战绩台/);
});

test('dungeon_launcher persists prefs, disables ineligible pets with hover reasons, and enforces client_request_id anti-double-click', async () => {
  const prevStorage = globalThis.localStorage;
  const fakeSt = makeFakeStorage();
  globalThis.localStorage = fakeSt;
  try {
    const defPrefs = readDungeonPrefs(fakeSt);
    assert.equal(defPrefs.campaignDays, 5);
    assert.equal(defPrefs.regimeFilter, 'random');
    assert.equal(defPrefs.blindMode, true);

    writeDungeonPrefs({ campaignDays: 10, regimeFilter: 'headwind_drop', blindMode: false, selectedAgents: ['xiatian'] }, fakeSt);
    const loaded = readDungeonPrefs(fakeSt);
    assert.equal(loaded.campaignDays, 10);
    assert.equal(loaded.regimeFilter, 'headwind_drop');
    assert.equal(loaded.blindMode, false);
    assert.deepEqual(loaded.selectedAgents, ['xiatian']);

    const seats = [
      { agent_id: 'xiatian', name: '夏天猫猫', status: 'ONLINE' },
      { agent_id: 'zhixia', name: '趋势跟随猫', status: 'PAUSED' },
      { agent_id: 'newbie', name: '新报到猫', status: 'PENDING_CHECKIN' },
      { agent_id: 'xiaoqiao', name: '天才游资猫', status: 'ONLINE' },
    ];
    const derby = { active_campaigns: [{ agent_id: 'xiaoqiao', replay_uid: 'tm_busy' }] };
    const roster = resolveDungeonSeatRoster(seats, derby, { selectedAgents: null });
    assert.deepEqual(roster.selectedIds, ['xiatian']);
    assert.equal(roster.rows.find((r) => r.agentId === 'zhixia').disableTag, '休战');
    assert.equal(roster.rows.find((r) => r.agentId === 'newbie').disableTag, '待报到');
    assert.equal(roster.rows.find((r) => r.agentId === 'xiaoqiao').disableTag, '副本中');

    const html = renderDungeonLauncher({ seats }, derby, { prefs: readDungeonPrefs(fakeSt), drawerOpen: false });
    assert.match(html, /🎲 一键随机开考/);
    assert.match(html, /⚙ 经典剧本 \/ 自定义日期/);
    assert.doesNotMatch(html, /经典剧本[^<]*▾/, 'drawer toggle must not carry pseudo-dropdown caret ▾');
    assert.match(html, /休战省流中/);
    assert.match(html, /正在另一场活跃副本中/);

    // Anti-double-click + client_request_id verification
    let postCalls = 0;
    let postedPayload = null;
    let releasePost;
    const card = {
      _state: { seats: [{ agent_id: 'xiatian', name: '夏天猫猫', status: 'ONLINE' }] },
      _derby: {},
      _dungeonPrefs: { campaignDays: 5, regimeFilter: 'ice_recovery', blindMode: true, selectedAgents: ['xiatian'] },
      _ctx: {
        api: {
          post: async (url, body) => {
            postCalls += 1;
            postedPayload = { url, body };
            await new Promise((r) => { releasePost = r; });
            return {
              title: '神秘随机副本 #7391',
              auto_woken_count: 1,
              items: [{ agent_id: 'xiatian', name: '夏天猫猫', auto_wake: true, ticket_id: 'tk_1', cursor_seq: 3, exam_prompt: 'PROMPT' }],
            };
          },
        },
      },
      _render() {},
    };
    const toasts = [];
    const p1 = handleDungeonLauncherAction(card, 'random-dungeon-launch', { getAttribute: () => null }, (t) => toasts.push(t), () => {});
    assert.equal(card._randomLaunchBusy, true);
    // Second click while inflight must be ignored
    await handleDungeonLauncherAction(card, 'random-dungeon-launch', { getAttribute: () => null }, (t) => toasts.push(t), () => {});
    assert.equal(postCalls, 1);
    releasePost();
    await p1;
    if (card._hsTimer) clearInterval(card._hsTimer);
    assert.equal(card._randomLaunchBusy, false);
    assert.equal(postedPayload.url, '/derby/random_launch');
    assert.equal(postedPayload.body.regime_filter, 'ice_recovery');
    assert.equal(postedPayload.body.blind_mode, true);
    assert.match(postedPayload.body.client_request_id, /^rnd_\d+_/);
  } finally {
    globalThis.localStorage = prevStorage;
  }
});

test('dungeon_alpha_chart auto-buckets >60 runs with min/max whiskers, supports subscribeTheme, and links clicked bar/bucket to Tier B', () => {
  // Generate 150 synthetic runs to test >60 equal-width bucketing
  const runs150 = Array.from({ length: 150 }, (_, idx) => {
    const a = Number((Math.sin(idx / 6) * 4.5 + (idx / 150) * 1.8).toFixed(2));
    return {
      run_index: idx + 1,
      window_key: `coh_run_${idx + 1}`,
      title: `随机副本 #${1000 + idx}`,
      start_date: '2025-06-01',
      regime_label: idx % 3 === 0 ? '顺风主升' : '急跌逆风',
      excess_alpha_pct: a,
      return_pct: Number((a + 0.5).toFixed(2)),
      daily_excess_pct: Number((a / 5).toFixed(2)),
      rolling_alpha_10: Number((a * 0.6).toFixed(2)),
      rolling_return_10: Number((a * 0.7).toFixed(2)),
      rolling_daily_10: Number((a * 0.12).toFixed(2)),
    };
  });
  const progression = {
    agent_filter: 'all',
    summary: {
      finished_runs: 150,
      sample_count: 300,
      avg_excess_alpha_pct: 1.42,
      tailwind_win_rate_pct: 72.5,
      tailwind_count: 50,
      range_win_rate_pct: 61.0,
      range_count: 55,
      adversity_win_rate_pct: 58.3,
      adversity_count: 45,
    },
    runs: runs150,
    pet_ma_lines: [
      { agent_id: 'xiatian', name: '夏天猫猫', slot_idx: 0, theme_color: 'coral', points: runs150.map((r, i) => ({ x_idx: i, alpha_ma: r.rolling_alpha_10 + 0.4, return_ma: r.rolling_return_10, daily_ma: r.rolling_daily_10 })) },
      { agent_id: 'xiaoqiao', name: '天才游资猫', slot_idx: 1, theme_color: 'amber', points: runs150.map((r, i) => ({ x_idx: i, alpha_ma: r.rolling_alpha_10 - 0.3, return_ma: r.rolling_return_10, daily_ma: r.rolling_daily_10 })) },
    ],
  };

  // Zoom '20' -> 20 direct bars (unbucketed)
  const m20 = computeAlphaChartModel(progression, { zoom: '20', metric: 'alpha', selectedWindow: 'coh_run_150' });
  assert.equal(m20.bucketed, false);
  assert.equal(m20.bars.length, 20);
  assert.equal(m20.maLines.length, 2);
  assert.equal(m20.bars[19].isSelected, true);

  // Zoom 'all' on 150 runs -> auto-bucketed into <= 45 buckets with minVal <= meanVal <= maxVal
  const mAll = computeAlphaChartModel(progression, { zoom: 'all', metric: 'alpha', selectedWindow: 'coh_run_150' });
  assert.equal(mAll.bucketed, true);
  assert.ok(mAll.bars.length >= 35 && mAll.bars.length <= 50);
  assert.ok(mAll.bars.every((b) => b.minVal <= b.meanVal && b.meanVal <= b.maxVal));
  const hitIdx = hitTestAlphaChartX(mAll, mAll.bars[mAll.bars.length - 1].cx + 1);
  assert.equal(hitIdx, mAll.bars.length - 1);
  // Clicking bucket steps through its windowKeys deterministically
  const firstClick = resolveClickedAlphaWindow(mAll, hitIdx, '');
  assert.equal(firstClick, 'coh_run_150');
  const secondClick = resolveClickedAlphaWindow(mAll, hitIdx, 'coh_run_150');
  assert.equal(secondClick, 'coh_run_149');
  assert.match(formatAlphaHoverSummary(mAll, hitIdx), /分桶/);

  // Tier A HTML renders Valuation Micro-Bento Hero strip & laser rails
  const tierAHtml = renderTierAProgressionCard(progression, { metric: 'alpha', zoom: 'all', selectedWindow: 'coh_run_150' });
  assert.match(tierAHtml, /aa-hero-cabin/);
  assert.match(tierAHtml, /aa-hero-rail/);
  assert.match(tierAHtml, /等宽分桶聚合 \+ 极值须线/);
  assert.match(tierAHtml, /150 场/);

  // Canvas draw + subscribeTheme verification
  const prevDoc = globalThis.document;
  const prevGcs = globalThis.getComputedStyle;
  const listeners = new Map();
  globalThis.document = {
    documentElement: { getAttribute: () => 'light' },
    addEventListener: (ev, fn) => listeners.set(ev, fn),
    removeEventListener: (ev, fn) => { if (listeners.get(ev) === fn) listeners.delete(ev); },
  };
  globalThis.getComputedStyle = () => ({ getPropertyValue: () => 'rgb(40, 110, 220)' });
  try {
    let rectCount = 0;
    let strokeCount = 0;
    const ctx = {
      save() {}, restore() {}, scale() {}, clearRect() {}, setLineDash() {},
      beginPath() {}, moveTo() {}, lineTo() {}, arc() {}, fill() {}, fillText() {},
      fillRect() { rectCount += 1; }, strokeRect() {}, stroke() { strokeCount += 1; },
    };
    const drawn = drawAlphaChart({ clientWidth: 760, clientHeight: 208, getContext: () => ctx }, progression, { zoom: 'all', hoverIdx: 3 });
    assert.equal(drawn.bucketed, true);
    assert.equal(rectCount, drawn.bars.length);
    assert.ok(strokeCount > drawn.bars.length, 'must draw grid + bucket whiskers + 2 pet Rolling MA lines');

    let themeFires = 0;
    const unsub = bindAlphaChartTheme(() => { themeFires += 1; });
    listeners.get('panel:theme-change')?.({ detail: { id: 'eyecare' } });
    assert.equal(themeFires, 1);
    unsub();
    assert.equal(listeners.has('panel:theme-change'), false);
  } finally {
    globalThis.document = prevDoc;
    globalThis.getComputedStyle = prevGcs;
  }
});

test('Tier B filter/stepper auto-fallback and 30px tilted SVG Gold Crown vs Silver Shield duel cards', () => {
  const wins = [
    { window_key: 'coh_3', label: '随机盲测局', is_multi_pk: true, is_random: true, has_crossfire: false, regime_label: '急跌逆风' },
    { window_key: 'coh_2', label: '紫光三宠交锋局', is_multi_pk: true, is_random: false, has_crossfire: true, regime_label: '顺风主升' },
    { window_key: 'solo_1', label: '单宠独闯局', is_multi_pk: false, is_random: false, has_crossfire: false, regime_label: '震荡轮动' },
  ];
  assert.equal(filterTierBWindows(wins, 'crossfire').length, 1);
  assert.equal(filterTierBWindows(wins, 'random').length, 1);
  assert.equal(filterTierBWindows(wins, 'classic').length, 2);

  // Selected 'coh_3' is excluded by 'crossfire' -> auto-fallback to 'coh_2'
  const selFallback = resolveTierBSelection(wins, 'coh_3', 'crossfire');
  assert.equal(selFallback.fallbackTriggered, true);
  assert.equal(selFallback.current.window_key, 'coh_2');

  // Stepper navigation on 'all' from middle item 'coh_2'
  const selMid = resolveTierBSelection(wins, 'coh_2', 'all');
  assert.equal(selMid.prevKey, 'solo_1');
  assert.equal(selMid.nextKey, 'coh_3');

  // Gold Crown vs Silver Shield SVG & card rendering
  assert.match(renderTrophyBadgeSvg('gold_crown'), /aa-trophy-svg is-gold-crown" width="30" height="30"/);
  assert.match(renderTrophyBadgeSvg('silver_shield'), /aa-trophy-svg is-silver-shield" width="30" height="30"/);

  const duelHtml = renderDungeonDuelSection({
    items: [
      {
        id: 'cf_gold', category: 'co_hold', icon: '🤝', category_label: '同票交锋 · 实盘真金',
        trade_date: '2026-11-27', ts_code: '000938.SZ', stock_name: '紫光股份',
        crown_state: 'gold_crown', verdict_badge: '👑 夏天猫猫 盈利胜出 (+3.48%)', verdict: '持仓锁盈完胜短差',
        sides: [
          { agent_id: 'xiatian', agent_name: '夏天猫猫', role: '重仓锁盈', role_tone: 'up', is_winner: true, badge_kind: 'gold_crown', badge_label: '盈利胜出 +3.48%', account_contribution_pct: 3.48, stock_return_pct: 17.8, peak_position_pct: 19.6, price: 22.14, reason: '主线锁仓' },
          { agent_id: 'xiaoqiao', agent_name: '天才游资猫', role: '冲高止损', role_tone: 'down', is_winner: false, is_loser: true, account_contribution_pct: -0.16, stock_return_pct: -0.9, peak_position_pct: 16.8, price: 22.60, reason: '分歧先撤' },
        ],
      },
      {
        id: 'cf_shield', category: 'co_hold', icon: '🤝', category_label: '同票交锋 · 逆风避险',
        trade_date: '2026-12-04', ts_code: '300308.SZ', stock_name: '中际旭创',
        crown_state: 'silver_shield', verdict_badge: '🛡️ 夏天猫猫 止损少亏 (+1.11%)', verdict: '果断砍仓少亏 1.11%',
        sides: [
          { agent_id: 'xiatian', agent_name: '夏天猫猫', role: '铁血止损', role_tone: 'down', is_winner: true, badge_kind: 'silver_shield', badge_label: '止损少亏 +1.11%', account_contribution_pct: -1.30, stock_return_pct: -4.1, peak_position_pct: 31.2, price: 148.2, reason: '触及1R立斩' },
          { agent_id: 'zhixia', agent_name: '趋势跟随猫', role: '深套止损', role_tone: 'down', is_winner: false, is_loser: true, account_contribution_pct: -2.41, stock_return_pct: -7.6, peak_position_pct: 31.8, price: 149.0, reason: '尾盘被动砍仓' },
        ],
      },
    ],
  }, { cfFilter: 'all', seatCount: 3 });

  assert.match(duelHtml, /is-gold-crown/);
  assert.match(duelHtml, /is-silver-shield/);
  assert.match(duelHtml, /aa-cf-side is-winner"/);
  assert.match(duelHtml, /aa-cf-side is-winner is-shield"/);
  assert.match(duelHtml, /净值贡献/);
  assert.match(duelHtml, /峰值仓位/);
  assert.match(duelHtml, /止损少亏 \+1\.11%/);

  // Inline active campaign card + expanded detail fold + active blind replay workspace strictly hide real dates & K-line jumps
  const inlineAct = renderInlineActiveCampaignsCard(
    [{ agent_id: 'xiatian', agent_name: '夏天猫猫', replay_uid: 'tm_a1', display_title: '神秘随机副本 #9102', blind_mode: true, day_index: 2, campaign_days: 5, display_date: '盲测保密中', sim_time: '10:00', equity: 502300, return_pct: 0.46 }],
    { replay_uid: 'tm_a1', name: '神秘随机副本 #9102', blind_mode: true, status: 'ACTIVE', day_index: 2, campaign_days: 5, start_date: '', trade_date: 'Day-002', sim_time: '10:00', equity: 502300, cash: 482300, return_pct: 0.46, day_pnl_pct: 0.46, positions: [{ ts_code: 'STK-A', name: 'STK-A', blind_alias: 'STK-A', qty: 1000, available_qty: 1000, avg_cost: 20, last_price: 20.23, pnl_pct: 1.15 }] },
  );
  assert.match(inlineAct, /进行中模拟副本实况/);
  assert.match(inlineAct, /神秘随机副本 #9102/);
  assert.match(inlineAct, /起始日 完赛揭晓/);
  assert.match(inlineAct, /Day-002 · 10:00/);
  assert.doesNotMatch(inlineAct, /data-aa-kline/);

  const activeBlindReplayHtml = renderDerbyWorkspace(
    { seats: [{ agent_id: 'xiatian', name: '夏天猫猫', status: 'ONLINE' }] },
    {},
    {
      campReplay: {
        loading: false,
        agentId: 'xiatian',
        replayUid: 'tm_a1',
        viewMode: 'single',
        ledgerTab: 'timeline',
        filterCat: 'all',
        filterCode: 'all',
        cursorIdx: 0,
        detail: {
          agent_id: 'xiatian',
          agent_name: '夏天猫猫',
          replay_uid: 'tm_a1',
          summary: { name: '神秘随机副本 #9102', blind_mode: true, sealed_blind: true, status: 'ACTIVE', status_label: '进行中', start_date: '', end_date: '', days_completed: 2, campaign_days: 5, initial_cash: 500000, final_equity: 502300, return_pct: 0.46 },
          siblings: [],
          stocks: [{ ts_code: 'STK-A', name: 'STK-A', trade_count: 1, realized_pnl: 0, has_kline: false }],
          equity_curve: [{ date: 'Day-002', time: '10:00', label: 'Day-002 10:00', equity: 502300, return_pct: 0.46 }],
          timeline: [{ idx: 0, at: 'Day-002 10:00', kind: '买入成交', tone: 'up', category: 'buy', is_trade: true, ts_code: 'STK-A', stock_name: 'STK-A', price: 20.0, qty: 1000, detail: '买入 STK-A' }],
          trades: [],
        },
      },
    },
  );
  assert.match(activeBlindReplayHtml, /盲测区间保密中（第 2\/5 日）/);
  assert.doesNotMatch(activeBlindReplayHtml, /打开完整K线/);
  assert.doesNotMatch(activeBlindReplayHtml, /data-aa-kline/);
});

test('version lock v0.9.3, zero raw color literals, and <=600L file budget across agent_arena', () => {
  const pluginJson = JSON.parse(fs.readFileSync(path.join(REPO_ROOT, 'app/plugins/agent_arena/plugin.json'), 'utf8'));
  assert.equal(pluginJson.version, '0.9.3');

  const checkFiles = [
    'app/plugins/agent_arena/frontend.js',
    'app/plugins/intraday/frontend.js',
    'app/plugins/kline/frontend/v2/arena_marks.js',
    'app/plugins/sim/frontend/dashboard_slot.js',
  ];
  for (const rel of checkFiles) {
    const src = fs.readFileSync(path.join(REPO_ROOT, rel), 'utf8');
    assert.doesNotMatch(src, /\?v=0\.9\.2\b/, `${rel} must not contain ?v=0.9.2`);
    assert.match(src, /\?v=0\.9\.3\b/, `${rel} must upgrade to ?v=0.9.3`);
  }

  // Check all JS/PY files in agent_arena and tools/agent_arena for <=600L & zero ?v=0.9.2
  const dirs = [
    path.join(REPO_ROOT, 'app/plugins/agent_arena'),
    path.join(REPO_ROOT, 'app/plugins/agent_arena/frontend'),
    path.join(REPO_ROOT, 'tools/agent_arena'),
  ];
  for (const dir of dirs) {
    for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
      if (!entry.isFile() || !/\.(py|js)$/.test(entry.name)) continue;
      const full = path.join(dir, entry.name);
      const src = fs.readFileSync(full, 'utf8');
      const lines = src.split('\n').length;
      assert.ok(lines <= 600, `${path.relative(REPO_ROOT, full)} exceeds 600 lines (${lines}L)`);
      assert.doesNotMatch(src, /\?v=0\.9\.2\b/, `${entry.name} still references ?v=0.9.2`);
    }
  }

  // Zero raw color literals in new modules & CSS
  for (const name of ['dungeon_launcher.js', 'dungeon_alpha_chart.js', 'dungeon_duel_cards.js', 'derby_view.js', 'css.js']) {
    const src = fs.readFileSync(path.join(REPO_ROOT, 'app/plugins/agent_arena/frontend', name), 'utf8');
    assert.doesNotMatch(src, /#[0-9a-fA-F]{3,8}\b|rgba?\(|hsla?\(/, `${name} contains raw color literal`);
  }
  assert.doesNotMatch(CSS, /#[0-9a-fA-F]{3,8}\b|rgba?\(|hsla?\(/);
});
