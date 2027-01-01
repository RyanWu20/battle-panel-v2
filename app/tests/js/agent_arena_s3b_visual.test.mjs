// app/tests/js/agent_arena_s3b_visual.test.mjs · 战袍主题色、16×16 像素头像与多宠同图 K 线标记 Node 单测
import test from 'node:test';
import assert from 'node:assert/strict';

import {
  cssVarOfThemeColor,
  drawPixelAvatarOnCanvas,
  renderPixelAvatarSvg,
  renderProfileModal,
  resolveThemeColorId,
  themeColorClass,
} from '../../plugins/agent_arena/frontend/pixel_avatar.js?v=0.5.0';

import {
  createArenaMarksAddon,
  createArenaMarksPrimitive,
  matchArenaMarksToBars,
  matchArenaMarksToIntraday,
  paintIntradayArenaMarks,
  resolvePetCanvasColor,
} from '../../plugins/kline/frontend/v2/arena_marks.js?v=0.9.80';
import {
  computeIntradayLayout,
  normalizeIntradayPayload,
  paintIntradayCanvas,
} from '../../plugins/kline/frontend/v2/chart_intraday.js?v=0.9.80';
import { defaultSlots } from '../../plugins/kline/frontend/v2/data_cache.js?v=0.9.80';
import { createKlineStore } from '../../plugins/kline/frontend/v2/store.js?v=0.9.80';
import { createHostAddons } from '../../plugins/kline/frontend/v2/host_addons.js?v=0.9.80';

import {
  renderModal,
  renderPetSoulCard,
  renderTopbar,
} from '../../plugins/agent_arena/frontend/pet_view.js?v=0.5.0';

import {
  renderDerbyWorkspace,
} from '../../plugins/agent_arena/frontend/derby_view.js?v=0.5.0';

import {
  renderSniperCard,
} from '../../plugins/agent_arena/frontend/funnel.js?v=0.5.0';

import {
  CSS as ARENA_CSS,
} from '../../plugins/agent_arena/frontend/css.js?v=0.5.0';

test('pixel_avatar renders crisp 16x16 SVG, Canvas blocks, and profile modal without raw colors', () => {
  assert.equal(resolveThemeColorId('cyan'), 'cyan');
  assert.equal(cssVarOfThemeColor('amber'), '--warn');
  assert.equal(themeColorClass('violet'), 'is-tc-violet');

  const svg = renderPixelAvatarSvg(null, 'amber', { size: 24 });
  assert.ok(svg.includes('viewBox="0 0 16 16"'));
  assert.ok(svg.includes('is-tc-amber'));
  assert.ok(svg.includes('class="px-P"'));
  assert.equal(/#[0-9a-fA-F]{3,8}/.test(svg), false);

  let rects = 0;
  const fakeCtx = { fillStyle: '', fillRect: () => { rects += 1; } };
  drawPixelAvatarOnCanvas(fakeCtx, null, 10, 20, 16, { primary: 'var(--warn)' });
  assert.ok(rects > 10);

  const modalHtml = renderProfileModal({ kind: 'profile' }, {
    seat: { agent_id: 'cat1', name: '小乔', theme_color: 'amber', avatar: { preset: 'pixel_cat' } },
    theme_colors: [
      { id: 'amber', label: '琥珀金', available: true, occupied_by: null },
      { id: 'cyan', label: '赛博青', available: false, occupied_by: { agent_id: 'fox2', name: '周瑜' } },
    ],
    avatar_presets: [{ id: 'pixel_cat', label: '像素战猫', rows: Array(16).fill('..PPPPPPPPPPPP..') }],
  });
  assert.ok(modalHtml.includes('琥珀金'));
  assert.ok(modalHtml.includes('周瑜占用'));
  assert.ok(modalHtml.includes('data-aa-profile-form'));
});

test('arena_marks matches daily & minute bars, collapses same-bar marks to 1 badge (B / B×N / S / S×N / T), and hit-tests flags + 1R stop lines', () => {
  const bars = [
    { time: 1, t8: '20261216', low: 58.0, high: 61.0 },
    { time: 2, t8: '20261217', low: 60.0, high: 64.5 },
    { time: 3, t8: '20261218', low: 59.5, high: 63.0 },
    { time: 4, t8: '20261219', low: 60.2, high: 65.0 },
  ];
  const marks = [
    { agent_id: 'a1', name: '小乔', theme_color: 'amber', side: 'BUY', trade_date: '20261217', time_hm: '09:35', price: 61.2, qty: 100, thesis: '早盘低吸' },
    { agent_id: 'a2', name: '周瑜', theme_color: 'cyan', side: 'BUY', trade_date: '20261217', time_hm: '10:10', price: 61.8, qty: 200, thesis: '突破加仓' },
    { agent_id: 'a3', name: '陆逊', theme_color: 'coral', side: 'SELL', trade_date: '20261217', time_hm: '14:40', price: 64.0, qty: 100, thesis: '尾盘兑现' },
    { agent_id: 'a4', name: '小猫', theme_color: 'amber', side: 'SELL', trade_date: '20261218', time_hm: '10:05', price: 62.5, qty: 300, amount: 18750, thesis: '第一次减仓' },
    { agent_id: 'a5', theme_color: 'amber', side: 'SELL', trade_date: '20261218', time_hm: '14:50', price: 61.0, qty: 200, thesis: '第二次清仓' },
    { agent_id: 'a6', name: '单买', theme_color: 'cobalt', side: 'BUY', trade_date: '20261216', time_hm: '09:45', price: 59.0 },
    { agent_id: 'a7', name: '双买1', theme_color: 'amber', side: 'BUY', trade_date: '20261219', time_hm: '09:40', price: 60.8, qty: 100 },
    { agent_id: 'a8', name: '双买2', theme_color: 'cyan', side: 'BUY', trade_date: '20261219', time_hm: '10:20', price: 61.5, qty: 100 },
  ];
  const pts = matchArenaMarksToBars(marks, bars);
  assert.equal(pts.length, 4, 'at most ONE marker per bar: single B, mixed T, S×2, B×2');
  const d16Buy = pts.find((p) => p.time === 1);
  const d17Mix = pts.find((p) => p.time === 2);
  const d18Sell = pts.find((p) => p.time === 3);
  const d19Buy = pts.find((p) => p.time === 4);
  assert.ok(d16Buy && d16Buy.count === 1 && d16Buy.label === 'B' && d16Buy.isBuy && !d16Buy.isMixed && d16Buy.marks.length === 1);
  assert.ok(d17Mix && d17Mix.count === 3 && d17Mix.label === 'T' && d17Mix.isMixed && d17Mix.marks.length === 3);
  assert.ok(d18Sell && d18Sell.count === 2 && d18Sell.label === 'S×2' && !d18Sell.isBuy && !d18Sell.isMixed && d18Sell.marks.length === 2);
  assert.ok(d19Buy && d19Buy.count === 2 && d19Buy.label === 'B×2' && d19Buy.isBuy && !d19Buy.isMixed && d19Buy.marks.length === 2);

  // Minute bar matching
  const minBars = [
    { time: 101, t8: '202612170945', low: 60.5, high: 61.5 },
    { time: 102, t8: '202612171015', low: 61.2, high: 62.2 },
  ];
  const minPts = matchArenaMarksToBars([marks[1]], minBars);
  assert.equal(minPts.length, 1);
  assert.equal(minPts[0].time, 102);
  assert.equal(minPts[0].label, 'B');

  // Primitive draw & hitTest
  const pal = { warn: 'W_COL', cyan: 'C_COL', up: 'U_COL', card: 'CARD', card2: 'CARD2', bg: 'BG', fgStrong: 'FG', mfOrange: 'ORG', accent: 'ACC' };
  assert.equal(resolvePetCanvasColor(pal, 'amber'), 'W_COL');
  assert.equal(resolvePetCanvasColor(pal, 'cyan'), 'C_COL');

  const prim = createArenaMarksPrimitive({
    enabled: true,
    palette: pal,
    points: pts,
    stopLines: [{ agent_id: 'a1', name: '小乔', theme_color: 'amber', stop_loss_1r: 58.5, qty: 1000 }],
  });
  prim.attached({
    chart: { timeScale: () => ({ timeToCoordinate: (t) => t * 100 }) },
    series: { priceToCoordinate: (p) => 300 - (p - 55) * 10 },
    requestUpdate: () => {},
  });
  const drawnTexts = [];
  const noop = () => {};
  const fakeCtx = {
    save: noop, restore: noop, beginPath: noop, moveTo: noop, lineTo: noop, closePath: noop,
    stroke: noop, fill: noop, rect: noop, fillRect: noop, setLineDash: noop,
    fillText: (txt) => drawnTexts.push(String(txt)),
    measureText: (s) => ({ width: s.length * 6 }), globalAlpha: 1,
  };
  prim.paneViews()[0].renderer().draw({
    useBitmapCoordinateSpace(fn) {
      fn({ context: fakeCtx, bitmapSize: { width: 600, height: 400 }, horizontalPixelRatio: 1, verticalPixelRatio: 1 });
    },
  });
  assert.ok(drawnTexts.includes('B'), 'must keep single B badge unchanged');
  assert.ok(drawnTexts.includes('T'), 'must draw single T badge for same-bar B+S');
  assert.ok(drawnTexts.includes('S×2'), 'must draw merged S×2 badge');
  assert.ok(drawnTexts.includes('B×2'), 'must draw merged B×2 badge');
  const boxes = prim.getState().screenBoxes;
  assert.equal(boxes.length, 5, '4 per-bar trade flags + 1 stop-loss right pill');
  const mixBox = boxes.find((b) => b.kind === 'mark' && b.item.agent_id === 'a1');
  assert.equal(mixBox.items.length, 3, 'mixed T screenBox carries all 3 B+S fills');
  const hit = prim.hitTest((mixBox.x0 + mixBox.x1) / 2, (mixBox.y0 + mixBox.y1) / 2);
  assert.ok(hit && hit.hits.length >= 1);
  const sellMergedBox = boxes.find((b) => b.kind === 'mark' && b.item.agent_id === 'a4');
  assert.equal(sellMergedBox.items.length, 2);
  assert.ok((sellMergedBox.x1 - sellMergedBox.x0) > (boxes.find((b) => b.kind === 'mark' && b.item.agent_id === 'a6').x1 - boxes.find((b) => b.kind === 'mark' && b.item.agent_id === 'a6').x0), 'merged badge must be wider than single badge');
});

test('pet_view renders S3-C 3-tier onboarding_mode recruit selector and Soul Card onboarding/capability badges', () => {
  const recruitHtml = renderModal({ kind: 'recruit' });
  assert.ok(recruitHtml.includes('name="onboarding_mode"'));
  assert.ok(recruitHtml.includes('value="novice"'));
  assert.ok(recruitHtml.includes('value="autonomous"'));

  const soulHtml = renderPetSoulCard({
    seat: {
      agent_id: 'coder_cat',
      name: '脚本量化猫',
      sim_uid: 'arena_coder_cat',
      theme_color: 'cyan',
      theme_color_label: '赛博青',
      onboarding: { badge: '🎓 新手营已通关', completed_stages: ['drill_order', 'drill_cond', 'drill_wake', 'drill_script'], total_stages: 4 },
      capabilities: { tags: ['🐍 Python脚本', '📊 自研量化'] },
    },
    mood: { emoji: '😼', label: '冷静', diary: '盘中二次确认中' },
    mcp_port: 8819,
  });
  assert.ok(soulHtml.includes('🎓 新手营已通关'));
  assert.ok(soulHtml.includes('🐍 Python脚本'));
  assert.ok(soulHtml.includes('📊 自研量化'));

  // S3-D + v0.5.3: 顶栏四态胶囊、去运维化菜单、原会话续聊展示与 .aa-field 输入框防撑高回归测试
  const activeSeat = {
    agent_id: 'coder_cat',
    name: '脚本量化猫',
    status: 'ONLINE',
    session_epoch: 2,
    style_profile: 'balanced',
    theme_color: 'cyan',
    session_binding: { state: 'BOUND', label: '🔒 原会话自动续聊（HANA · 小乔）' },
  };
  const topOnline = renderTopbar({ active_agent_id: 'coder_cat', seats: [activeSeat], seat: activeSeat });
  assert.ok(topOnline.includes('🟢 自动参战中'));
  assert.ok(topOnline.includes('data-aa-act="toggle-pause-seat"'));
  assert.ok(topOnline.includes('⏸ 暂停休战'));
  assert.ok(topOnline.includes('🔄 换新会话接续'));
  assert.ok(topOnline.includes('data-aa-act="open-delete-seat"'));
  assert.equal(topOnline.includes('open-wake-config'), false);

  const lostSeat = { ...activeSeat, session_binding: { state: 'LOST', label: '⚠️ 会话待接续' } };
  const topLost = renderTopbar({ active_agent_id: 'coder_cat', seats: [lostSeat], seat: lostSeat });
  assert.ok(topLost.includes('⚠️ 会话待接续'));
  assert.ok(topLost.includes('data-aa-act="copy-resume"'));

  const pausedSeat = { ...activeSeat, status: 'PAUSED' };
  const topPaused = renderTopbar({ active_agent_id: 'coder_cat', seats: [pausedSeat], seat: pausedSeat });
  assert.ok(topPaused.includes('▶ 恢复参战'));
  assert.ok(topPaused.includes('休战省流中'));

  const sniperHtml = renderSniperCard({
    wake_rules: [{ rule_id: 'r1', type: 'price_below', ts_code: '600030.SH', threshold: 24.5, enabled: true }],
    wake_inbox: [{ id: 'wk_1', summary: '旧唤醒记录不应再渲染人工复制按钮', read: false }],
    sentinel: { state_label: '内置哨兵自动巡检中', tone: 'online', age_sec: 5, hits_today: 1, wake_channel_label: '🔒 原会话自动续聊（HANA · 小乔）' },
  });
  assert.ok(sniperHtml.includes('🔒 原会话自动续聊（HANA · 小乔）'));
  assert.equal(sniperHtml.includes('data-aa-copy-wake'), false);
  assert.equal(sniperHtml.includes('open-wake-config'), false);

  assert.ok(ARENA_CSS.includes('.aa-field .aa-input,.aa-field .aa-sel{flex:0 0 auto;width:100%}'));

  const derbyHtml = renderDerbyWorkspace(
    { seats: [activeSeat, { ...pausedSeat, agent_id: 'lazy_cat', name: '休战猫' }] },
    {
      scope: 'live',
      leaderboard: [
        { rank: 1, agent_id: 'coder_cat', name: '脚本量化猫', status: 'ONLINE', participating: true, equity: 102000, return_pct: 2.0 },
        { rank: 2, agent_id: 'lazy_cat', name: '休战猫', status: 'PAUSED', participating: true, equity: 100000, return_pct: 0.0 },
      ],
    },
  );
  assert.ok(derbyHtml.includes('⏸ 休战'));
  assert.ok(derbyHtml.includes('▶ 恢复'));
  assert.ok(derbyHtml.includes('data-aa-act="open-delete-seat"'));

  const delModal = renderModal({ kind: 'delete-seat', agentId: 'coder_cat', seatName: '脚本量化猫' });
  assert.ok(delModal.includes('data-aa-delete-seat-form'));
  assert.ok(delModal.includes('⏸ 改为暂停休战'));
  assert.ok(delModal.includes('name="archive_ledger"'));
});

test('arena_marks intraday: matches 1D/5D/auction/zoom slots, renders flags + 1R stop lines without stretching bounds, and mounts stage tooltip', async () => {
  const slots = defaultSlots();
  const points = slots.map((t, i) => ({
    t,
    close: +(7.89 + Math.sin(i / 35) * 0.18).toFixed(3),
    avg: 7.95,
    volume: 5000 + i * 20,
    amount: 40000 + i * 160,
  }));
  const payload = {
    code: '600256.SH',
    date: '20261221',
    prev_close: 7.89,
    session: { slots },
    auction: [
      { t: '20261221 09:15:00', price: 7.91, matched: 1200 },
      { t: '20261221 09:25:00', price: 7.93, matched: 6800 },
    ],
    points,
  };
  const ser = normalizeIntradayPayload(payload);
  const lay = computeIntradayLayout(900, 420, { preClose: 7.89, halfPct: 2.74, lo: 7.67, hi: 8.11, subPanes: ['vol'] });

  const marks = [
    { agent_id: 'cat1', name: '狙击游资猫', theme_color: 'amber', side: 'BUY', trade_date: '20261221', time_hm: '09:48', price: 8.08, qty: 2400, stop_loss_1r: 7.80, thesis: '煤炭主线突破高点8.07放量试错' },
    { agent_id: 'fox2', name: '量化狐', theme_color: 'cyan', side: 'BUY', trade_date: '20261221', time_hm: '09:50', price: 8.07, qty: 1000, thesis: '相邻2分钟同侧买点自动错位防遮挡' },
    { agent_id: 'owl3', name: '竞价枭', theme_color: 'violet', side: 'BUY', trade_date: '20261221', time_hm: '09:25', price: 7.93, qty: 500, thesis: '竞价抢筹' },
    { agent_id: 'old4', name: '昨日单', theme_color: 'mint', side: 'SELL', trade_date: '20261218', time_hm: '14:30', price: 7.85, qty: 800 },
  ];

  const matched = matchArenaMarksToIntraday(marks, lay, ser);
  assert.equal(matched.length, 3, 'only 20261221 trades match 20261221 single-day intraday');
  assert.equal(matched[0].slotIdx, 18, '09:48 maps to minute slot 18');
  assert.equal(matched[1].slotIdx, 20, '09:50 maps to minute slot 20');
  assert.ok(Math.abs(matched[0].by - matched[1].by) >= 16, 'nearby 2-minute flags must stack without overlapping');
  assert.equal(matched[2].slotIdx, -1, '09:25 maps into call-auction zone when showAuction is enabled');
  assert.ok(lay.inAuctionX(matched[2].xCss), '09:25 xCss lies inside auctionRect');

  // Zoomed view [100..200] clips 09:48 (slot 18)
  const zoomLay = computeIntradayLayout(900, 420, { preClose: 7.89, halfPct: 2.74, lo: 7.67, hi: 8.11, viewStart: 100, viewEnd: 200 });
  assert.equal(matchArenaMarksToIntraday([marks[0]], zoomLay, ser).length, 0);

  // Full paintIntradayCanvas integration: draws flags + in-range 1R stop (7.80), ignores out-of-range 1R stop (5.50) without distorting bounds
  const ops = [];
  const noop = () => {};
  const ctx = {
    globalAlpha: 1, fillStyle: '', strokeStyle: '', lineWidth: 1, font: '10px sans-serif', textAlign: 'left', textBaseline: 'middle',
    save: noop, restore: noop, setTransform: noop, clearRect: noop, beginPath: noop, closePath: noop,
    moveTo: noop, lineTo: noop, quadraticCurveTo: noop, arc: noop, stroke: noop, fill: noop,
    rect: (x, y, w, h) => ops.push({ op: 'rect', x, y, w, h }),
    fillRect: noop, strokeRect: noop, setLineDash: noop,
    fillText: (t) => ops.push({ op: 'text', text: String(t) }),
    measureText: (s) => ({ width: String(s).length * 6 }),
    clip: noop,
  };
  const fakeCanvas = { width: 900, height: 420, clientWidth: 900, clientHeight: 420, getContext: () => ctx };
  const pal = {
    warn: 'W_COL', cyan: 'C_COL', purple: 'V_COL', up: 'U_COL', down: 'D_COL',
    card: 'CARD', card2: 'CARD2', bg: 'BG', fg: 'FG', fgStrong: 'FGS', dim: 'DIM',
    line: 'LN', grid: 'GR', mfOrange: 'ORG', accent: 'ACC', isDark: true,
  };
  const stopLines = [
    { agent_id: 'cat1', name: '狙击游资猫', theme_color: 'amber', stop_loss_1r: 7.80, avg_cost: 8.08, qty: 2400 },
    { agent_id: 'far2', name: '远端宠', theme_color: 'cyan', stop_loss_1r: 5.50, avg_cost: 6.10, qty: 1000 },
  ];
  const res = paintIntradayCanvas(fakeCanvas, payload, {
    width: 900, height: 420, dpr: 1, palette: pal,
    arenaMarks: { enabled: true, marks, stopLines },
  });
  assert.ok(res && Array.isArray(res.arenaBoxes));
  assert.equal(res.arenaBoxes.length, 4, '3 intraday trade flags + 1 in-viewport 1R stop pill');
  assert.ok(res.bounds.lo > 7.5, 'far stop_loss_1r 5.50 must not flatten intraday Y-axis bounds');
  assert.ok(ops.some((o) => o.op === 'text' && o.text.includes('1R 7.80')));

  // Historical intraday before entry date (20261218 < 20261221) must not draw future 20261221 1R stop line
  const histSer = normalizeIntradayPayload({ ...payload, date: '20261218' });
  const histBoxes = paintIntradayArenaMarks(ctx, lay, histSer, { enabled: true, marks: [marks[0]], stopLines: [stopLines[0]] }, pal);
  assert.equal(histBoxes.length, 0);

  // Fallback stopLine without any BUY mark (e.g. open_plans fallback) must fail-closed when isHistorical=true
  const orphanStopBoxes = paintIntradayArenaMarks(ctx, lay, histSer, { enabled: true, marks: [], stopLines: [stopLines[0]], isHistorical: true }, pal);
  assert.equal(orphanStopBoxes.length, 0, 'orphan stop_line must not bleed onto historical intraday review');

  // 5D multi-day intraday + DPR=2: matches marks across days & starts 1R stop dashed line at entry slot (not Day 1)
  const multiPayload = {
    code: '600256.SH',
    session: { slots },
    days: ['20261215', '20261216', '20261217', '20261218', '20261221'].map((d) => ({
      date: d, prev_close: 7.89, points,
    })),
  };
  const res5d = paintIntradayCanvas(fakeCanvas, multiPayload, {
    width: 900, height: 420, dpr: 2, palette: pal,
    arenaMarks: { enabled: true, marks: [marks[0], marks[3]], stopLines: [stopLines[0]] },
  });
  assert.equal(res5d.arenaBoxes.length, 3, '2 marks (12-18 & 12-21) + 1 causal 1R stop pill on 5D tape');
  const stop5d = res5d.arenaBoxes.find((b) => b.kind === 'stop');
  assert.ok(stop5d && stop5d.lineX0 > res5d.layout.slotToX(4 * 241), '5D 1R stop line must start on Day 5 entry slot rather than Day 1');

  // Addon + createHostAddons DOM wiring: tooltip mounts in stage (visible when candlePane is hidden) & responds to onIntraCrosshair
  const mkNode = (tag, rect) => {
    const children = [];
    const listeners = {};
    return {
      tagName: tag, hidden: false, style: {}, dataset: {}, className: '', innerHTML: '', textContent: '',
      clientWidth: rect?.width || 900, clientHeight: rect?.height || 460,
      classList: { toggle: noop, add: noop, remove: noop },
      setAttribute: noop, getAttribute: () => null,
      appendChild(ch) { ch.parentNode = this; children.push(ch); return ch; },
      insertBefore(ch) { ch.parentNode = this; children.push(ch); return ch; },
      removeChild(ch) { const i = children.indexOf(ch); if (i >= 0) children.splice(i, 1); },
      querySelector: () => ({ textContent: '', hidden: true }),
      addEventListener(ev, fn) { (listeners[ev] ||= []).push(fn); },
      removeEventListener: noop,
      getBoundingClientRect: () => rect || { left: 0, top: 0, width: 900, height: 460 },
      children, listeners,
    };
  };
  const stage = mkNode('SECTION', { left: 0, top: 40, width: 1000, height: 500 });
  const candlePane = mkNode('DIV', { left: 0, top: 40, width: 500, height: 500 });
  candlePane.hidden = true; // single-mode intraday hides candlePane!
  const intraCanvas = mkNode('CANVAS', { left: 500, top: 66, width: 500, height: 474 });
  const intradayPane = mkNode('DIV', { left: 500, top: 40, width: 500, height: 500 });
  const head = mkNode('HEADER', { left: 0, top: 0, width: 1000, height: 40 });
  const fakeDoc = {
    head: mkNode('HEAD'),
    documentElement: {
      _attrs: { 'data-theme': 'dark' },
      getAttribute(k) { return this._attrs[k] ?? null; },
      setAttribute(k, v) { this._attrs[k] = String(v); },
      removeAttribute(k) { delete this._attrs[k]; },
    },
    _listeners: {},
    getElementById: () => null,
    createElement: (t) => mkNode(t.toUpperCase()),
    addEventListener(ev, fn) { (this._listeners[ev] ||= []).push(fn); },
    removeEventListener: noop,
  };
  fakeDoc.defaultView = { addEventListener: noop, removeEventListener: noop, getComputedStyle: () => ({ getPropertyValue: () => '' }) };
  const chrome = { root: { ownerDocument: fakeDoc }, els: { head, stage, candlePane, intradayPane }, showToast: noop };
  const store = createKlineStore({ remoteSync: false });

  let pushedArena = null;
  const fakeIntradayChart = {
    setArenaMarks(a) { pushedArena = a; },
    repaint: noop,
    hitTestArena(x, y) {
      const hit = res.arenaBoxes.find((b) => x >= b.x0 && x <= b.x1 && y >= b.y0 && y <= b.y1);
      return hit ? { x, y, hits: [hit], targetEl: intraCanvas } : null;
    },
  };
  let holdNextFetch = null;
  const addon = createArenaMarksAddon(store, chrome, null, {
    doc: fakeDoc,
    win: fakeDoc.defaultView,
    intradayChart: fakeIntradayChart,
    fetch: async (url) => {
      if (url.includes('600519.SH') && holdNextFetch) await holdNextFetch;
      return {
        ok: true, status: 200,
        json: async () => (url.includes('600256.SH')
          ? { marks: [marks[0]], stop_lines: [stopLines[0]] }
          : { marks: [], stop_lines: [] }),
      };
    },
  });
  store.openStock({ code: '600256.SH', period: 't' });
  await addon.onStockChange('600256.SH');
  assert.ok(pushedArena && pushedArena.enabled === true && pushedArena.marks.length === 1 && pushedArena.stopLines.length === 1);

  const tipEl = stage.children.find((c) => String(c.className).includes('klv2-arena-tip'));
  assert.ok(tipEl, 'tipEl must mount inside stage rather than hidden candlePane');
  assert.equal(candlePane.children.length, 0);

  // Split-pane canvas offset (intraCanvas.top=66 vs stage.top=40 -> oy=26) + tall tooltip bottom clamp
  tipEl.offsetHeight = 180;
  const buyBox = res.arenaBoxes.find((b) => b.kind === 'mark' && b.item.agent_id === 'cat1');
  addon.onIntraCrosshairMove((buyBox.x0 + buyBox.x1) / 2, (buyBox.y0 + buyBox.y1) / 2);
  assert.equal(tipEl.hidden, false);
  assert.ok(tipEl.innerHTML.includes('狙击游资猫'));
  assert.ok(tipEl.innerHTML.includes('8.08'));
  assert.ok(tipEl.innerHTML.includes('煤炭主线突破高点8.07放量试错'));
  assert.ok(parseInt(tipEl.style.left, 10) > 500, 'split-pane canvas offset must shift tooltip into right intraday pane');

  // Split-tb bottom pane (intraCanvas shifted to top=390 -> gy near stage bottom 500) clamps tall tooltip inside stage
  const origRect = intraCanvas.getBoundingClientRect;
  intraCanvas.getBoundingClientRect = () => ({ left: 0, top: 390, width: 1000, height: 240 });
  addon.onIntraCrosshairMove((buyBox.x0 + buyBox.x1) / 2, (buyBox.y0 + buyBox.y1) / 2);
  assert.ok(parseInt(tipEl.style.top, 10) <= 500 - 180 - 8, 'tall tooltip must clamp strictly inside stage bottom edge');
  intraCanvas.getBoundingClientRect = origRect;

  // Blind mode & global disable immediately mute intraday marks and hide tooltip
  addon.setBlindMuted(true);
  assert.equal(pushedArena.enabled, false);
  assert.equal(pushedArena.marks.length, 0);
  assert.equal(tipEl.hidden, true);
  addon.setBlindMuted(false);
  assert.equal(pushedArena.enabled, true);

  fakeDoc.documentElement.setAttribute('data-aa-disabled', '1');
  (fakeDoc._listeners['aa:enabled-change'] || []).forEach((fn) => fn());
  assert.equal(pushedArena.enabled, false);
  assert.equal(pushedArena.marks.length, 0);
  fakeDoc.documentElement.removeAttribute('data-aa-disabled');
  await addon.onStockChange('600256.SH');
  assert.equal(pushedArena.marks.length, 1);

  // Switching stock must immediately clear previous stock marks while new fetch is still in-flight (no cross-stock stale marks flash)
  let releaseFetch = null;
  holdNextFetch = new Promise((r) => { releaseFetch = r; });
  store.switchStock('600519.SH', '贵州茅台');
  const pendingP = addon.onStockChange('600519.SH');
  assert.equal(pushedArena.marks.length, 0, 'stale marks from 600256.SH must be cleared immediately upon switching to 600519.SH');
  assert.equal(pushedArena.stopLines.length, 0);
  releaseFetch();
  await pendingP;

  // Period change automatically hides lingering tooltip
  store.setPeriod('d');
  assert.equal(tipEl.hidden, true);

  // Merged K-line same-day same-side marker tooltip expands all fills & owners cleanly
  const kBars = [{ time: 1, t8: '20261218', low: 49.69, high: 52.00 }];
  const s1 = { agent_id: 'cat_a', name: '小橘猫', theme_color: 'amber', side: 'SELL', trade_date: '20261218', time_hm: '10:05', price: 51.8, qty: 200, amount: 10360, thesis: '第一笔止盈' };
  const s2 = { agent_id: 'cat_b', theme_color: 'cyan', side: 'SELL', trade_date: '20261218', time_hm: '14:50', price: 50.2, qty: 300, thesis: '第二笔离场' };
  const primMerged = addon.getArenaPrimitive();
  primMerged.attached({
    chart: { timeScale: () => ({ timeToCoordinate: () => 200 }) },
    series: { priceToCoordinate: (p) => 200 - (p - 50) * 10 },
    requestUpdate: noop,
  });
  primMerged.update({ enabled: true, palette: { warn: 'W', cyan: 'C', card: 'CD', bg: 'BG', fgStrong: 'FG', mfOrange: 'O', accent: 'A' }, points: matchArenaMarksToBars([s1, s2], kBars), stopLines: [] });
  const noop2 = () => {};
  const fakeCtx2 = { save: noop2, restore: noop2, beginPath: noop2, moveTo: noop2, lineTo: noop2, closePath: noop2, stroke: noop2, fill: noop2, rect: noop2, fillRect: noop2, fillText: noop2, setLineDash: noop2, measureText: (s) => ({ width: s.length * 6 }), globalAlpha: 1 };
  primMerged.paneViews()[0].renderer().draw({ useBitmapCoordinateSpace: (fn) => fn({ context: fakeCtx2, bitmapSize: { width: 600, height: 400 }, horizontalPixelRatio: 1, verticalPixelRatio: 1 }) });
  const mb = primMerged.getState().screenBoxes[0];
  addon.onCrosshairMove((mb.x0 + mb.x1) / 2, (mb.y0 + mb.y1) / 2);
  assert.equal(tipEl.hidden, false);
  assert.ok(tipEl.innerHTML.includes('小橘猫') && tipEl.innerHTML.includes('第一笔止盈') && tipEl.innerHTML.includes('10360.00元'));
  assert.ok(tipEl.innerHTML.includes('cat_b') && tipEl.innerHTML.includes('第二笔离场') && tipEl.innerHTML.includes('15060.00元'));

  // createHostAddons forwards onIntraCrosshair cleanly
  const hostAddons = createHostAddons({ store, chrome, candleChart: null, intradayChart: fakeIntradayChart, skipRemoteAddons: true });
  assert.equal(typeof hostAddons.onIntraCrosshair, 'function');
  addon.destroy();
  hostAddons.destroy();
});
