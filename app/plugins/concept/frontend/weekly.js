// 概念追踪 · 每周自动追踪配置 + 绑定专家新开独立会话「立即运行」控制浮层（100% 语义 token · 零裸 fetch）
import { errText, esc } from './helpers.js';

export const WEEKDAY_NAMES = ['周一', '周二', '周三', '周四', '周五', '周六', '周日'];

export function formatWeeklyPill(schedule, statusDoc) {
  const st = String(statusDoc?.status || 'idle');
  if (st === 'running') return { text: '追踪运行中…', cls: 'is-running' };
  const en = schedule ? Boolean(schedule.enabled !== false) : true;
  if (!en) return { text: '自动追踪已暂停', cls: 'is-paused' };
  const wd = Number.isInteger(Number(schedule?.weekday)) ? Number(schedule.weekday) : 4;
  const dayName = WEEKDAY_NAMES[wd] || '周五';
  const hm = String(schedule?.time_hm || '20:30').trim() || '20:30';
  return { text: `每${dayName} ${hm}`, cls: st === 'failed' ? 'is-warn' : 'is-on' };
}

export function filterSelectableExperts(hostsPayload) {
  const raw = Array.isArray(hostsPayload?.ui_hosts)
    ? hostsPayload.ui_hosts
    : (Array.isArray(hostsPayload?.hosts) ? hostsPayload.hosts : []);
  const out = [];
  const seen = new Set();
  for (const h of raw) {
    if (!h || typeof h !== 'object') continue;
    const id = String(h.id || '').trim().toLowerCase();
    if (!id || id === 'alma' || id === 'alma::alma' || seen.has(id)) continue;
    if (Number(h.tier) !== 1 || !h.available) continue;
    seen.add(id);
    out.push({ id, label: String(h.label || h.display_name || id).trim() });
  }
  return out;
}

function shortSessionTag(sid) {
  const s = String(sid || '').trim();
  if (!s) return '待分配';
  return s.length <= 12 ? s : `${s.slice(0, 6)}…${s.slice(-4)}`;
}

function gateSummaryLine(summary) {
  if (!summary || typeof summary !== 'object') return '';
  const hard = Number(summary.admitted_hard || 0);
  const fold = Number(summary.folded_secondary || 0);
  const dup = Number(summary.merged_duplicates || 0);
  const drop = Number(summary.dropped_noise || 0);
  if (!hard && !fold && !dup && !drop) return '';
  return `事件闸门：主轴 +${hard} · 折叠 ${fold} · 合并重讯 ${dup} · 滤噪 ${drop}`;
}

export function weeklyPopoverHtml(W) {
  const sched = W.schedule || { enabled: true, weekday: 4, time_hm: '20:30', requested_host: '' };
  const st = W.status || { status: 'idle' };
  const isRunning = st.status === 'running';
  const isReplay = Boolean(W.replay);
  const en = Boolean(W.draftEnabled);
  const wd = Number.isInteger(Number(W.draftWeekday)) ? Number(W.draftWeekday) : Number(sched.weekday ?? 4);
  const hm = String(W.draftTime || sched.time_hm || '20:30');
  const selHost = String(W.draftHost ?? sched.requested_host ?? '');
  const experts = Array.isArray(W.experts) ? W.experts : [];

  const phaseBadge = isReplay
    ? '回放只读'
    : (isRunning ? '独立会话运行中' : (en ? '定时已开启' : '定时已暂停'));

  const dayChips = WEEKDAY_NAMES.map((nm, idx) => (
    `<button type="button" class="cp-wk-day${idx === wd ? ' active' : ''}" data-cpact="wk-day" data-wk-day="${idx}" aria-pressed="${idx === wd}"${isReplay ? ' disabled' : ''}>${nm}</button>`
  )).join('');

  const hasSavedInList = !selHost || experts.some((e) => e.id === selHost);
  const hostOpts = [
    '<option value="">自动选用在线首选专家</option>',
    ...(!hasSavedInList && selHost ? [`<option value="${esc(selHost)}" selected>${esc(selHost)}（已保存·当前离线）</option>`] : []),
    ...experts.map((e) => `<option value="${esc(e.id)}"${e.id === selHost ? ' selected' : ''}>${esc(e.label)}</option>`),
  ].join('');

  const stMap = { running: '新开独立会话执行中…', done: '最近一次已完成', failed: '最近一次未完成', idle: '就绪待命' };
  const stTitle = stMap[st.status] || '就绪待命';
  const trigText = st.trigger === 'manual' ? '手动立即运行' : (st.trigger === 'scheduled' ? '每周定时运行' : '');
  const matchedExp = experts.find((e) => e.id === String(st.host_id || '').toLowerCase());
  const hostText = st.host_label || (matchedExp ? matchedExp.label : '') || st.host_id || '';
  const timeText = st.finished_at || st.started_at || '';
  const gateLine = gateSummaryLine(st.event_gate_summary);
  const metaParts = [trigText, hostText ? `专家 ${hostText}` : '', timeText].filter(Boolean);

  return `<div class="cp-wk-hd"><span class="cp-wk-title">概念自动追踪与立即运行</span><span class="cp-wk-phase">${esc(phaseBadge)}</span>`
    + '<button type="button" class="cp-wk-x" data-cpact="close-weekly" title="关闭" aria-label="关闭设置">×</button></div>'
    + `<div class="cp-wk-row"><div class="cp-wk-lbl"><b>每周定时自动运行</b><small>到点自动跑确定性预处理并唤醒专家落盘</small></div>`
    + `<button type="button" class="cp-btn${en ? ' is-primary' : ''}" data-cpact="wk-toggle-enable" aria-pressed="${en}"${isReplay ? ' disabled' : ''}>${en ? '已开启' : '已暂停'}</button></div>`
    + `<div class="cp-wk-sec${en ? '' : ' is-dim'}"><div class="cp-wk-sec-hd"><span>固定运行时间</span><small>北京时间 CST</small></div>`
    + `<div class="cp-wk-days" role="group" aria-label="选择星期">${dayChips}</div>`
    + `<div class="cp-wk-time-row"><input type="time" class="cp-wk-time" data-wk-input="time" value="${esc(hm)}" step="60" aria-label="每周运行时刻"${isReplay ? ' disabled' : ''} />`
    + '<span class="cp-wk-hint">收盘数据齐备后执行效果最佳（推荐 20:30）</span></div></div>'
    + '<div class="cp-wk-sec"><div class="cp-wk-sec-hd"><span>绑定执行专家</span><small>每次触发强制新开独立会话 · 零上下文串味</small></div>'
    + `<select class="cp-wk-sel" data-wk-input="host" aria-label="绑定执行专家"${isReplay ? ' disabled' : ''}>${hostOpts}</select></div>`
    + `<div class="cp-wk-stbox${isRunning ? ' is-running' : (st.status === 'failed' ? ' is-warn' : '')}" data-k="wkStatusBox">`
    + `<div class="cp-wk-st-top"><b>${esc(stTitle)}</b>${st.fresh_session ? '<span class="cp-wk-iso">独立新会话</span>' : ''}</div>`
    + (metaParts.length ? `<div class="cp-wk-st-meta">${esc(metaParts.join(' · '))}</div>` : '')
    + (st.detail ? `<div class="cp-wk-st-det">${esc(st.detail)}</div>` : '')
    + (gateLine ? `<div class="cp-wk-st-meta">${esc(gateLine)}</div>` : '')
    + '</div>'
    + (W.notice ? `<div class="cp-wk-msg${W.noticeWarn ? ' is-warn' : ''}" data-k="wkMsg">${esc(W.notice)}</div>` : '')
    + '<div class="cp-wk-foot">'
    + `<button type="button" class="cp-btn" data-cpact="wk-save"${(W.saving || isReplay) ? ' disabled' : ''}>${W.saving ? '保存中…' : '保存定时设置'}</button>`
    + `<button type="button" class="cp-btn is-primary" data-cpact="wk-run-now"${(W.triggering || isRunning || isReplay) ? ' disabled' : ''}>${isRunning ? '运行中…' : (W.triggering ? '启动中…' : '▶ 立即运行')}</button>`
    + '</div>';
}

export function createWeeklyController({ api, el, isAlive, onCompleted }) {
  const W = {
    open: false, replay: false, saving: false, triggering: false, hostsLoaded: false,
    schedule: { enabled: true, weekday: 4, time_hm: '20:30', requested_host: '' },
    status: { status: 'idle' }, experts: [],
    draftEnabled: true, draftWeekday: 4, draftTime: '20:30', draftHost: '', dirty: false,
    notice: '', noticeWarn: false, pollTimer: null,
  };

  const syncPill = () => {
    if (!el.wkBtn || !el.wkLabel) return;
    const pill = formatWeeklyPill(W.schedule, W.status);
    el.wkLabel.textContent = pill.text;
    el.wkBtn.classList.toggle('is-on', pill.cls === 'is-on');
    el.wkBtn.classList.toggle('is-paused', pill.cls === 'is-paused');
    el.wkBtn.classList.toggle('is-running', pill.cls === 'is-running');
    el.wkBtn.classList.toggle('is-warn', pill.cls === 'is-warn');
    el.wkBtn.classList.toggle('is-open', W.open);
    el.wkBtn.setAttribute('aria-expanded', String(W.open));
  };

  const renderPop = () => {
    syncPill();
    if (!el.wkPop) return;
    el.wkPop.hidden = !W.open;
    if (W.open) el.wkPop.innerHTML = weeklyPopoverHtml(W);
  };

  const stopPoll = () => {
    if (W.pollTimer) { clearInterval(W.pollTimer); W.pollTimer = null; }
  };

  const ensurePoll = () => {
    if (W.status?.status !== 'running') { stopPoll(); return; }
    if (W.pollTimer) return;
    W.pollTimer = setInterval(() => { refreshState({ fromPoll: true }); }, 2500);
  };

  const applyServerState = (res, { fromPoll = false } = {}) => {
    if (!res || res.ok === false) return;
    const wasRunning = W.status?.status === 'running';
    W.replay = Boolean(res.replay);
    if (res.schedule && typeof res.schedule === 'object') {
      W.schedule = { ...W.schedule, ...res.schedule };
      if (!W.dirty) {
        W.draftEnabled = Boolean(W.schedule.enabled !== false);
        W.draftWeekday = Number.isInteger(Number(W.schedule.weekday)) ? Number(W.schedule.weekday) : 4;
        W.draftTime = String(W.schedule.time_hm || '20:30');
        W.draftHost = String(W.schedule.requested_host || '');
      }
    }
    if (res.status && typeof res.status === 'object') W.status = { ...W.status, ...res.status };
    ensurePoll();
    renderPop();
    if (fromPoll && wasRunning && W.status?.status === 'done' && typeof onCompleted === 'function') onCompleted();
  };

  async function refreshState({ fromPoll = false } = {}) {
    if (!isAlive()) { stopPoll(); return; }
    try {
      const res = await api.get('/api/concept.json?weekly=1');
      if (!isAlive()) return;
      applyServerState(res, { fromPoll });
    } catch { /* 兼容仅桩 /api/concept.json 的离线单测 */ }
  }

  async function ensureHostsLoaded() {
    if (W.hostsLoaded || !isAlive()) return;
    W.hostsLoaded = true;
    try {
      const snap = await api.get('/api/ai/hosts');
      if (!isAlive()) return;
      W.experts = filterSelectableExperts(snap);
      if (!W.draftHost && W.experts.length) {
        const summer = W.experts.find((e) => e.id === 'alma::summer');
        W.draftHost = summer ? summer.id : W.experts[0].id;
      }
      renderPop();
    } catch { /* ignore */ }
  }

  const syncInputsFromDom = () => {
    if (!el.wkPop || W.open === false) return;
    const tInp = el.wkPop.querySelector('[data-wk-input="time"]');
    const hSel = el.wkPop.querySelector('[data-wk-input="host"]');
    if (tInp && tInp.value) W.draftTime = String(tInp.value).slice(0, 5);
    if (hSel) W.draftHost = String(hSel.value || '');
  };

  return {
    state: W,
    async syncOnMount() { syncPill(); await refreshState(); },
    toggle() {
      W.open = !W.open; W.notice = '';
      renderPop();
      if (W.open) { refreshState(); ensureHostsLoaded(); }
    },
    close() { if (W.open) { W.open = false; W.notice = ''; renderPop(); } },
    onInputChange(target) {
      if (!target) return;
      const k = target.getAttribute('data-wk-input');
      if (k === 'time') { W.draftTime = String(target.value || '20:30').slice(0, 5); W.dirty = true; }
      else if (k === 'host') { W.draftHost = String(target.value || ''); W.dirty = true; }
    },
    pickDay(dayIdx) {
      const n = Number(dayIdx);
      if (Number.isInteger(n) && n >= 0 && n <= 6) {
        syncInputsFromDom(); W.draftWeekday = n; W.dirty = true; W.notice = ''; renderPop();
      }
    },
    toggleEnable() {
      syncInputsFromDom(); W.draftEnabled = !W.draftEnabled; W.dirty = true; W.notice = ''; renderPop();
    },
    async saveSchedule() {
      if (W.saving || W.replay || typeof api.post !== 'function') return;
      syncInputsFromDom();
      if (!/^\d{2}:\d{2}$/.test(W.draftTime)) {
        W.notice = '请填写合法的 HH:MM 运行时刻'; W.noticeWarn = true; renderPop(); return;
      }
      W.saving = true; W.notice = ''; renderPop();
      try {
        const res = await api.post('/api/ops/tasks/concept_weekly/schedule', {
          enabled: Boolean(W.draftEnabled),
          weekday: W.draftWeekday,
          weekdays: [W.draftWeekday],
          time_hm: W.draftTime,
          requested_host: W.draftHost,
        });
        if (!isAlive()) return;
        if (res?.schedule) W.schedule = { ...W.schedule, ...res.schedule };
        W.dirty = false; W.notice = '定时配置与绑定专家已保存'; W.noticeWarn = false;
      } catch (e) {
        if (!isAlive()) return;
        W.notice = '保存失败：' + errText(e); W.noticeWarn = true;
      } finally {
        W.saving = false;
        if (isAlive()) renderPop();
      }
    },
    async runNow() {
      if (W.triggering || W.replay || W.status?.status === 'running' || typeof api.post !== 'function') return;
      syncInputsFromDom();
      W.triggering = true; W.notice = ''; renderPop();
      try {
        const res = await api.post('/api/ops/tasks/concept_weekly/run', {
          async_run: true,
          force: true,
          requested_host: W.draftHost,
        });
        if (!isAlive()) return;
        if (res?.ok) {
          W.status = {
            ...W.status, status: 'running', trigger: 'manual',
            host_id: W.draftHost || W.schedule.requested_host || '',
            fresh_session: true, detail: res.message || '已新开独立会话后台执行…',
          };
          W.notice = '已启动全新独立专家会话，完成后将自动刷新页面'; W.noticeWarn = false;
          ensurePoll();
          await refreshState();
        } else {
          W.notice = String(res?.detail || res?.message || '触发未成功'); W.noticeWarn = true;
        }
      } catch (e) {
        if (!isAlive()) return;
        W.notice = '触发失败：' + errText(e); W.noticeWarn = true;
      } finally {
        W.triggering = false;
        if (isAlive()) renderPop();
      }
    },
    destroy() { stopPoll(); W.open = false; },
  };
}
