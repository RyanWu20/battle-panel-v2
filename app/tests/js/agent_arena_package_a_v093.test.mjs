// app/tests/js/agent_arena_package_a_v093.test.mjs · Package A 单槽「捎句话」防清字/禁历史框、IME 保护、鱼干木鱼纯主人玩具与桌宠 2s 气泡联动单测
import test from 'node:test';
import assert from 'node:assert/strict';

import {
  isPendingNoteActive,
  renderLiveViewPreservingNoteInput,
  renderNoteBar,
  revokePendingNote,
  shouldIgnoreNoteEnter,
  submitPendingNote,
  syncNoteDraftFromInput,
} from '../../plugins/agent_arena/frontend/note_bar.js';
import { renderHomeworkCard, renderHomeworkParts } from '../../plugins/agent_arena/frontend/homework.js';
import { commitStampBatch, formatToyStampToast } from '../../plugins/agent_arena/frontend/stamps.js';
import { createCompanionOverlayController } from '../../plugins/agent_arena/frontend/companion_overlay.js';

test('note_bar strips <form> and static name, enforces anti-autofill attributes, shows pending capsule and PAUSED hint', () => {
  const state = {
    active_agent_id: 'xq',
    seat: { agent_id: 'xq', name: '小乔', status: 'PAUSED' },
    pending_note: {
      note_id: 'pn_1',
      agent_id: 'xq',
      text: '下午盯紧前排分歧承接',
      created_at: '2026-12-28 11:42:09',
      status: 'PENDING',
    },
  };
  const drafts = new Map([['xq', '正在输入的半句话'], ['other_cat', '另一只猫的草稿']]);
  const html = renderNoteBar(state, {}, { noteDrafts: drafts });

  assert.doesNotMatch(html, /<form\b/i);
  assert.doesNotMatch(html, /\sname=/i);
  assert.match(html, /data-aa-note-host/);
  assert.match(html, /type="text"/);
  assert.match(html, /autocomplete="new-password"/);
  assert.match(html, /aria-autocomplete="none"/);
  assert.match(html, /autocorrect="off"/);
  assert.match(html, /autocapitalize="off"/);
  assert.match(html, /spellcheck="false"/);
  assert.match(html, /value="正在输入的半句话"/);
  assert.equal(html.includes('另一只猫的草稿'), false);
  assert.match(html, /捎句话给它（下次自然唤醒顺路带到，不额外唤醒）…/);
  assert.match(html, /💌 捎句话/);
  assert.match(html, /💌 待捎带：下午盯紧前排分歧承接/);
  assert.match(html, /（11:42）/);
  assert.match(html, /data-aa-act="revoke-note">撤回</);
  assert.match(html, /当前休战省流中，恢复参战后随下次自然唤醒带到/);

  // 已送达或跨日过期捎话不展示待捎带胶囊
  assert.equal(isPendingNoteActive({ status: 'DELIVERED', text: '旧话' }), false);
  assert.equal(isPendingNoteActive({ status: 'EXPIRED', text: '旧话' }), false);
  assert.equal(isPendingNoteActive({ status: 'CLAIMED', text: '认领中' }), true);
});

test('shouldIgnoreNoteEnter protects Chinese IME composition (isComposing / keyCode 229)', () => {
  assert.equal(shouldIgnoreNoteEnter({ key: 'a', isComposing: false, keyCode: 65 }, false), true);
  assert.equal(shouldIgnoreNoteEnter({ key: 'Enter', isComposing: true, keyCode: 13 }, false), true);
  assert.equal(shouldIgnoreNoteEnter({ key: 'Enter', isComposing: false, keyCode: 229 }, false), true);
  assert.equal(shouldIgnoreNoteEnter({ key: 'Enter', isComposing: false, keyCode: 13 }, true), true);
  assert.equal(shouldIgnoreNoteEnter({ key: 'Enter', isComposing: false, keyCode: 13 }, false), false);
});

test('renderLiveViewPreservingNoteInput physically preserves active input DOM node across 15s polling (both slot-patch and graft modes)', async () => {
  const mkSlot = (name) => ({ name, innerHTML: '', attrs: new Map(), setAttribute(k, v) { this.attrs.set(k, v); }, removeAttribute(k) { this.attrs.delete(k); } });
  const liveInput = {
    value: '敲了一半的拼音与汉字',
    selectionStart: 5,
    selectionEnd: 5,
    focused: true,
    getAttribute: (k) => (k === 'data-aa-note-agent' ? 'cat_a' : null),
    focus() { this.focused = true; },
    setSelectionRange(s, e) { this.selectionStart = s; this.selectionEnd = e; },
  };
  const slots = {
    '[data-aa-note-input]': liveInput,
    '[data-aa-slot="head"]': mkSlot('head'),
    '[data-aa-slot="banner"]': mkSlot('banner'),
    '[data-aa-slot="left"]': mkSlot('left'),
    '[data-aa-slot="hw-hd"]': mkSlot('hw-hd'),
    '[data-aa-note-meta]': mkSlot('meta'),
    '[data-aa-slot="hw-list"]': mkSlot('hw-list'),
    '[data-aa-slot="modal"]': mkSlot('modal'),
  };
  let fullHtmlWriteCount = 0;
  const fakeView = {
    set innerHTML(v) { this._html = v; fullHtmlWriteCount += 1; },
    get innerHTML() { return this._html || ''; },
    querySelector: (sel) => slots[sel] || null,
  };
  const fakeDoc = { activeElement: liveInput };
  const card = { _view: fakeView, _noteDrafts: new Map(), _noteComposing: false, _activeId: 'cat_a', _noteBusy: false };
  const stateA = { active_agent_id: 'cat_a', seat: { agent_id: 'cat_a', name: '橘猫', status: 'ONLINE' } };

  // 1) Slot-patch 模式：聚焦输入时 15s 轮询零重写外层 view.innerHTML，原 input 节点与文字、光标 100% 原位保留
  const res1 = renderLiveViewPreservingNoteInput(card, {
    doc: fakeDoc,
    activeAgentId: 'cat_a',
    topHtml: '<header>新顶栏</header>',
    invitesHtml: '',
    tabsHtml: '<nav>页签</nav>',
    bannerHtml: '',
    leftHtml: '<div>更新后的持仓盈亏 +5.2%</div>',
    hwParts: renderHomeworkParts(stateA, { fish_count: 12 }, { noteDrafts: card._noteDrafts }),
    hasModal: false,
    modalInnerHtml: '',
  });
  assert.equal(res1.preserved, true);
  assert.equal(res1.mode, 'slot-patch');
  assert.equal(res1.input, liveInput);
  assert.equal(fullHtmlWriteCount, 0);
  assert.equal(liveInput.value, '敲了一半的拼音与汉字');
  assert.equal(card._noteDrafts.get('cat_a'), '敲了一半的拼音与汉字');
  assert.match(slots['[data-aa-slot="left"]'].innerHTML, /\+5\.2%/);
  assert.match(slots['[data-aa-slot="hw-hd"]'].innerHTML, /12/);

  // 2) Graft replaceWith 回退模式：即使槽位尚未挂载，也会将原 liveInput 节点原位 replaceWith 嫁接回去
  let replacedWithNode = null;
  const freshStub = { replaceWith(node) { replacedWithNode = node; } };
  const graftView = {
    _phase: 0,
    set innerHTML(v) { this._html = v; this._phase = 1; },
    get innerHTML() { return this._html || ''; },
    querySelector(sel) {
      if (sel === '[data-aa-note-input]') return this._phase === 0 ? liveInput : freshStub;
      return null;
    },
  };
  const graftCard = { _view: graftView, _noteDrafts: new Map(), _noteComposing: true, _activeId: 'cat_a' };
  const res2 = renderLiveViewPreservingNoteInput(graftCard, {
    doc: { activeElement: null },
    activeAgentId: 'cat_a',
    topHtml: 'T', invitesHtml: '', tabsHtml: '', bannerHtml: '', leftHtml: 'L',
    hwParts: renderHomeworkParts(stateA, {}, { noteDrafts: graftCard._noteDrafts }),
    hasModal: false, modalInnerHtml: '',
  });
  assert.equal(res2.preserved, true);
  assert.equal(res2.mode, 'graft');
  assert.equal(replacedWithNode, liveInput);

  // 3) 提交与撤回捎话闭环 + 按席位隔离草稿不串台
  syncNoteDraftFromInput(card, { value: '猫B专属草稿', getAttribute: () => 'cat_b' });
  assert.equal(card._noteDrafts.get('cat_a'), '敲了一半的拼音与汉字');
  assert.equal(card._noteDrafts.get('cat_b'), '猫B专属草稿');

  const posted = [];
  const toasts = [];
  card._ctx = {
    api: {
      post: async (url, body) => {
        posted.push([url, body]);
        if (body.action === 'note') {
          return { ok: true, pending_note: { note_id: 'pn_9', agent_id: 'cat_a', text: body.text, created_at: '2026-12-28 13:20:00', status: 'PENDING' } };
        }
        return { ok: true, revoked: true, pending_note: null };
      },
    },
  };
  card._state = { ...stateA };
  card._homework = { agent_id: 'cat_a', items: [] };
  await submitPendingNote(card, (msg) => toasts.push(msg));
  assert.equal(posted[0][0], '/seats/cat_a/coach');
  assert.deepEqual(posted[0][1], { action: 'note', text: '敲了一半的拼音与汉字' });
  assert.equal(liveInput.value, '');
  assert.equal(card._noteDrafts.has('cat_a'), false);
  assert.equal(card._noteDrafts.get('cat_b'), '猫B专属草稿');
  assert.match(slots['[data-aa-note-meta]'].innerHTML, /💌 待捎带：敲了一半的拼音与汉字/);

  await revokePendingNote(card, (msg) => toasts.push(msg));
  assert.deepEqual(posted[1][1], { action: 'revoke_note' });
  assert.equal(card._state.pending_note, null);
  assert.equal(slots['[data-aa-note-meta]'].innerHTML, '');
});

test('homework card removes Top5 gems/mistakes/coach-log, renders per-row stamps, and desktop pet pops 2s toy bubble with 0 fetch', async () => {
  const hwHtml = renderHomeworkCard(
    { seat: { agent_id: 'xq', name: '小乔', status: 'ONLINE' } },
    {
      fish_count: 9,
      woodfish_count: 4,
      reaction_tallies: { '2026-12-28 10:05:00': { fish: 3, woodfish: 2 } },
      items: [{
        ts: '2026-12-28 10:05:00', trade_date: '20261228', action: 'BUY',
        chosen_ts_code: '300308.SZ', chosen_name: '中际旭创',
        chosen_entry_price: 150, chosen_last_price: 156, chosen_ret_pct: 4.0, base_price_source: 'fill',
        thesis: '主线共振突破买点', rejected: [],
      }],
      summary: { avg_pick_alpha_pct: 3.2, win_vs_rejected_count: 2, compared_pairs: 3 },
    },
  );
  assert.match(hwHtml, /💬 盘中捎话与交易互动/);
  assert.doesNotMatch(hwHtml, /小鱼干绝学|敲木鱼错题|最近批改与投喂|data-aa-gems|data-aa-mistakes|data-aa-coach-log/);
  assert.match(hwHtml, /🐟 3/);
  assert.match(hwHtml, /🪵 2/);

  // stamps.js 纯主人解压提示
  assert.equal(formatToyStampToast('gem', 3), '🐟 投喂小鱼干 +3（纯主人印章，不干扰宠物策略）');
  assert.equal(formatToyStampToast('mistake', 1), '🔔 敲木鱼定心 +1（纯主人印章，不干扰宠物策略）');

  const stampToasts = [];
  const hostObj = {
    _activeId: 'xq', _unmounted: false, _fishDelta: 2, _woodfishDelta: 0,
    _rowStampDeltas: new Map([['2026-12-28 10:05:00', { fish: 2, woodfish: 0 }]]),
    _state: { soul_capsule: {} }, _homework: { items: [], summary: {} },
    _runSilent: (fn) => fn(),
    _patchHomeworkTail() { this._patched = true; },
    _ctx: {
      api: {
        post: async () => ({
          ok: true,
          soul_capsule: { fish_count: 5, woodfish_count: 0, top_gems: [], top_mistakes: [], reaction_tallies: { '2026-12-28 10:05:00': { fish: 5, woodfish: 0 } } },
        }),
      },
    },
  };
  await commitStampBatch(hostObj, { agentId: 'xq', action: 'gem', text: '买入', ts_code: '300308.SZ', ref_event_ts: '2026-12-28 10:05:00', count: 2 }, (t) => stampToasts.push(t));
  assert.equal(hostObj._fishDelta, 0);
  assert.equal(hostObj._rowStampDeltas.has('2026-12-28 10:05:00'), false);
  assert.equal(hostObj._homework.fish_count, 5);
  assert.match(stampToasts[0], /纯主人印章，不干扰宠物策略/);

  // 桌宠纯前端 triggerToyReaction：2000ms 轻巧气泡，零后端网络请求
  let fetchCalls = 0;
  const timers = [];
  const mkNode = (tag = 'DIV') => ({
    tagName: tag, id: '', className: '', hidden: false, children: [], style: { setProperty() {} },
    set innerHTML(v) { this._h = v; }, get innerHTML() { return this._h || this.children.map((c) => c.innerHTML).join(''); },
    setAttribute() {}, removeAttribute() {}, getAttribute() { return null; }, hasAttribute() { return false; },
    appendChild(c) { c.parentNode = this; this.children.push(c); return c; }, remove() {}, addEventListener() {}, removeEventListener() {},
    querySelector() { return null; },
  });
  const doc = {
    visibilityState: 'visible', head: mkNode('HEAD'), body: mkNode('BODY'), documentElement: mkNode('HTML'),
    createElement: (t) => mkNode(t), getElementById: () => null, querySelector: () => null, querySelectorAll: () => [],
    addEventListener() {}, removeEventListener() {}, dispatchEvent() { return true; },
  };
  const win = { innerWidth: 1440, innerHeight: 900, addEventListener() {}, removeEventListener() {} };
  const ctl = createCompanionOverlayController({
    win, doc, autoPoll: false,
    storage: { getItem: () => null, setItem() {} },
    setTimer: (fn, ms) => { const item = { fn, ms, cleared: false }; timers.push(item); return item; },
    clearTimer: (item) => { if (item) item.cleared = true; },
    fetchFn: async () => {
      fetchCalls += 1;
      return {
        ok: true,
        json: async () => ({
          ok: true, arena_enabled: true, has_seats: true, active_agent_id: 'xq',
          seat: { agent_id: 'xq', name: '小乔', status: 'ONLINE', desktop_enabled: true },
          companion: { pose_state: 'SNIPER_WATCH', event_seq: 1 },
        }),
      };
    },
  });
  await ctl.pollOnce();
  const baseFetches = fetchCalls;

  assert.equal(ctl.triggerToyReaction('xq', 'gem'), true);
  assert.equal(ctl.getPetInstance('xq').getState().activeBubble.text, '🐟 喵～谢赏！');
  assert.equal(fetchCalls, baseFetches, 'triggerToyReaction must fire 0 backend requests');

  assert.equal(ctl.triggerToyReaction('xq', 'mistake'), true);
  assert.equal(ctl.getPetInstance('xq').getState().activeBubble.text, '🔔 定心看盘…');
  const bubTimer = timers.find((t) => !t.cleared && t.ms === 2000);
  assert.ok(bubTimer, 'toy bubble timer should be scheduled for 2000ms');
  bubTimer.fn();
  assert.equal(ctl.getPetInstance('xq').getState().activeBubble, null);
  ctl.destroy();
});
