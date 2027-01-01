// app/plugins/agent_arena/frontend/dungeon_launcher.js · 单行极速随机副本开考舱、偏好持久化与经典剧本抽屉（T1-T8 零豁免）
import { esc } from '../../../web/shared/format.js';
import { renderPetAvatarImg, resolveChibiSkinId } from './companion_sprites.js?v=0.9.3';
import { themeColorClass } from './pixel_avatar.js?v=0.9.3';
import { copyArenaText, startHandshakePoller, stopHandshakePoller } from './spectate_handshake.js?v=0.9.3';

export const DUNGEON_PREFS_KEY = 'panel_v2.aa.dungeon_prefs.v1';

export const DURATION_OPTIONS = [
  { days: 3, label: '3日快闪' },
  { days: 5, label: '5日标准' },
  { days: 10, label: '10日耐力' },
];

export const REGIME_OPTIONS = [
  { key: 'random', label: '随机盲盒' },
  { key: 'tailwind_rally', label: '顺风主升' },
  { key: 'range_rotation', label: '震荡轮动' },
  { key: 'headwind_drop', label: '急跌逆风' },
  { key: 'ice_recovery', label: '冰点修复' },
];

const VALID_DAYS = new Set(DURATION_OPTIONS.map((o) => o.days));
const VALID_REGIMES = new Set(REGIME_OPTIONS.map((o) => o.key));

export function readDungeonPrefs(storage = null) {
  const st = storage || (typeof localStorage !== 'undefined' ? localStorage : null);
  const base = { campaignDays: 5, regimeFilter: 'random', blindMode: true, selectedAgents: null };
  try {
    const raw = st?.getItem?.(DUNGEON_PREFS_KEY);
    if (!raw) return base;
    const obj = JSON.parse(raw);
    if (!obj || typeof obj !== 'object') return base;
    const days = Number(obj.campaignDays);
    const reg = String(obj.regimeFilter || 'random');
    return {
      campaignDays: VALID_DAYS.has(days) ? days : 5,
      regimeFilter: VALID_REGIMES.has(reg) ? reg : 'random',
      blindMode: obj.blindMode !== false,
      selectedAgents: Array.isArray(obj.selectedAgents) ? obj.selectedAgents.map((x) => String(x || '').trim()).filter(Boolean) : null,
    };
  } catch {
    return base;
  }
}

export function writeDungeonPrefs(prefs, storage = null) {
  const st = storage || (typeof localStorage !== 'undefined' ? localStorage : null);
  try {
    st?.setItem?.(DUNGEON_PREFS_KEY, JSON.stringify({
      campaignDays: VALID_DAYS.has(Number(prefs?.campaignDays)) ? Number(prefs.campaignDays) : 5,
      regimeFilter: VALID_REGIMES.has(String(prefs?.regimeFilter)) ? String(prefs.regimeFilter) : 'random',
      blindMode: prefs?.blindMode !== false,
      selectedAgents: Array.isArray(prefs?.selectedAgents) ? prefs.selectedAgents : null,
    }));
  } catch {}
}

export function resolveDungeonSeatRoster(seats, derby = null, prefs = null) {
  const list = Array.isArray(seats) ? seats : [];
  const activeByAgent = new Set(
    (Array.isArray(derby?.active_campaigns) ? derby.active_campaigns : []).map((a) => String(a?.agent_id || '')).filter(Boolean),
  );
  for (const r of (Array.isArray(derby?.leaderboard) ? derby.leaderboard : [])) {
    if (r?.active_replay?.replay_uid) activeByAgent.add(String(r.agent_id || ''));
  }

  const baseRows = list.map((s, idx) => {
    const aid = String(s?.agent_id || '');
    const st = String(s?.status || '').toUpperCase();
    const inActive = activeByAgent.has(aid) || Boolean(s?.active_replay_uid && (!derby || activeByAgent.size === 0));
    let eligible = true;
    let reason = `点击勾选或取消「${s?.name || aid}」参战`;
    let disableTag = '';
    if (st === 'PAUSED') {
      eligible = false;
      reason = `「${s?.name || aid}」当前休战省流中，恢复参战后可入场`;
      disableTag = '休战';
    } else if (st === 'PENDING_CHECKIN') {
      eligible = false;
      reason = `「${s?.name || aid}」尚未完成首次握手报到`;
      disableTag = '待报到';
    } else if (inActive) {
      eligible = false;
      reason = `「${s?.name || aid}」正在另一场活跃副本中，结束归档后可开新局`;
      disableTag = '副本中';
    }
    return { seat: s, slotIdx: idx, agentId: aid, name: s?.name || aid, eligible, reason, disableTag };
  });

  const eligibleIds = baseRows.filter((r) => r.eligible).map((r) => r.agentId);
  const prefList = Array.isArray(prefs?.selectedAgents) ? prefs.selectedAgents : null;
  let selectedSet;
  if (prefList && prefList.length) {
    const kept = prefList.filter((id) => eligibleIds.includes(id));
    selectedSet = new Set(kept.length ? kept : eligibleIds);
  } else {
    selectedSet = new Set(eligibleIds);
  }

  return {
    rows: baseRows.map((r) => ({ ...r, checked: r.eligible && selectedSet.has(r.agentId) })),
    selectedIds: baseRows.filter((r) => r.eligible && selectedSet.has(r.agentId)).map((r) => r.agentId),
    eligibleCount: eligibleIds.length,
  };
}

export function renderDungeonLauncher(state, derby, opts = {}) {
  const seats = Array.isArray(state?.seats) ? state.seats : [];
  if (!seats.length) return '';
  const prefs = opts.prefs || readDungeonPrefs();
  const busy = Boolean(opts.busy);
  const drawerOpen = Boolean(opts.drawerOpen);
  const presets = Array.isArray(opts.presets) ? opts.presets : [];
  const roster = resolveDungeonSeatRoster(seats, derby, prefs);
  const modeHint = roster.selectedIds.length >= 2
    ? `${roster.selectedIds.length}宠同卷PK`
    : (roster.selectedIds.length === 1 ? '单宠独闯' : '暂无空闲伙伴');

  const daysHtml = DURATION_OPTIONS.map((o) => (
    `<button type="button" class="aa-seg-pill${prefs.campaignDays === o.days ? ' is-on' : ''}" data-aa-act="set-dungeon-days" data-aa-days="${o.days}">${esc(o.label)}</button>`
  )).join('');

  const regHtml = REGIME_OPTIONS.map((o) => (
    `<button type="button" class="aa-seg-pill${prefs.regimeFilter === o.key ? ' is-on' : ''}" data-aa-act="set-dungeon-regime" data-aa-regime="${o.key}">${esc(o.label)}</button>`
  )).join('');

  const blindHtml = `
    <button type="button" class="aa-seg-pill${prefs.blindMode ? ' is-on' : ''}" data-aa-act="set-dungeon-blind" data-aa-blind="1" title="隐藏真实日期与股票名称（保持真实价格与50万本金），完赛后揭晓行情体制">🕶️ 盲测</button>
    <button type="button" class="aa-seg-pill${!prefs.blindMode ? ' is-on' : ''}" data-aa-act="set-dungeon-blind" data-aa-blind="0" title="展示真实历史日期与股票名称">👁️ 明牌</button>
  `;

  const petPillsHtml = roster.rows.map((r) => {
    const skin = resolveChibiSkinId(r.seat.chibi_skin || '', r.seat, r.slotIdx);
    const tcCls = themeColorClass(r.seat.theme_color, r.slotIdx);
    const cls = `aa-dl-pet ${tcCls}${r.checked ? ' is-checked' : ''}${!r.eligible ? ' is-disabled' : ''}`;
    return `
      <button type="button" class="${cls}" data-aa-act="toggle-dungeon-pet" data-aa-agent="${esc(r.agentId)}"
        data-aa-disabled="${r.eligible ? '0' : '1'}" data-aa-reason="${esc(r.reason)}"
        aria-pressed="${r.checked ? 'true' : 'false'}" title="${esc(r.reason)}">
        ${renderPetAvatarImg(skin, { size: 17 })}
        <span>${esc(r.name)}</span>
        ${r.checked ? '<i class="aa-dl-mark">✓</i>' : (!r.eligible ? `<i class="aa-dl-tag">${esc(r.disableTag)}</i>` : '')}
      </button>
    `;
  }).join('');

  const defStart = presets[0]?.start_date || '';
  const defTitle = presets[0]?.title || '';
  const drawerHtml = drawerOpen ? `
    <div class="aa-dlaunch-drawer" data-aa-classic-drawer>
      <form class="aa-list" data-aa-campaign-form>
        ${roster.selectedIds.map((id) => `<input type="hidden" name="agent_ids" value="${esc(id)}">`).join('')}
        <input type="hidden" name="preset_id" value="${esc(presets[0]?.id || '')}">
        <input type="hidden" name="initial_cash" value="500000">
        <input type="hidden" name="blind_mode" value="${prefs.blindMode ? '1' : '0'}">
        ${presets.length ? `
          <div class="aa-preset-grid">
            ${presets.slice(0, 6).map((p) => {
              const pDays = Math.max(2, Number(p.campaign_days || p.days || 5));
              return `
                <button type="button" class="aa-preset-btn" data-aa-pick-preset="${esc(p.id)}" data-aa-pdate="${esc(p.start_date)}" data-aa-pdays="${esc(pDays)}" data-aa-ptitle="${esc(p.title || p.name || '')}">
                  <div class="aa-form-row" style="justify-content:space-between">
                    <strong>${esc(p.title || p.name || p.id)}</strong>
                    <span class="aa-badge">${esc(p.tier_label || '经典剧本')}</span>
                  </div>
                  <div class="aa-sub">${esc(p.start_date_iso || p.start_date || '')} · ${esc(pDays)}日 · ${esc((p.subtitle || '').slice(0, 38))}</div>
                </button>
              `;
            }).join('')}
          </div>
        ` : '<div class="aa-sub">经典剧本加载中，也可直接手动输入合法历史交易日开考。</div>'}
        <div class="aa-form-row">
          <input class="aa-input" name="title" value="${esc(defTitle)}" placeholder="剧本标题（可选）" style="flex:1.4">
          <input class="aa-input aa-mono" name="start_date" value="${esc(defStart)}" placeholder="起始日 YYYYMMDD" required style="flex:0 0 140px">
          <input class="aa-input aa-num" type="number" name="campaign_days" value="${esc(prefs.campaignDays)}" min="2" max="30" style="flex:0 0 82px" aria-label="推演交易日数">
          <button type="submit" class="aa-btn primary"${!roster.selectedIds.length ? ' disabled' : ''}>🚀 启动所选剧本（${esc(modeHint)}）</button>
        </div>
      </form>
    </div>
  ` : '';

  return `
    <section class="aa-card aa-dlaunch-card" aria-label="一键随机副本开考舱">
      <div class="aa-dlaunch-bar">
        <button type="button" class="aa-btn primary aa-dlaunch-go" data-aa-act="random-dungeon-launch"${(busy || !roster.selectedIds.length) ? ' disabled' : ''}>
          ${busy ? '⏳ 正在抽签唤醒…' : '🎲 一键随机开考'}
        </button>
        <div class="aa-dlaunch-mid">
          <div class="aa-seg-grp" role="group" aria-label="副本时长">${daysHtml}</div>
          <div class="aa-seg-grp" role="group" aria-label="盲盒行情体制">${regHtml}</div>
          <div class="aa-seg-grp" role="group" aria-label="盲测开关">${blindHtml}</div>
          <div class="aa-dl-pets" role="group" aria-label="参战伙伴勾选">
            ${petPillsHtml}
            <span class="aa-sub aa-num">${esc(modeHint)}</span>
          </div>
        </div>
        <button type="button" class="aa-btn mini${drawerOpen ? ' primary' : ''}" data-aa-act="toggle-classic-drawer" aria-expanded="${drawerOpen ? 'true' : 'false'}">
          ⚙ 经典剧本 / 自定义日期
        </button>
      </div>
      ${drawerHtml}
    </section>
  `;
}

export async function handleDungeonLauncherAction(card, act, actBtn, emitToast, onConnected) {
  if (!card._dungeonPrefs) card._dungeonPrefs = readDungeonPrefs();
  const prefs = card._dungeonPrefs;

  if (act === 'set-dungeon-days') {
    const d = Number(actBtn.getAttribute('data-aa-days') || 5);
    if (VALID_DAYS.has(d)) { prefs.campaignDays = d; writeDungeonPrefs(prefs); card._render(); }
    return true;
  }
  if (act === 'set-dungeon-regime') {
    const r = String(actBtn.getAttribute('data-aa-regime') || 'random');
    if (VALID_REGIMES.has(r)) { prefs.regimeFilter = r; writeDungeonPrefs(prefs); card._render(); }
    return true;
  }
  if (act === 'set-dungeon-blind') {
    prefs.blindMode = actBtn.getAttribute('data-aa-blind') !== '0';
    writeDungeonPrefs(prefs);
    card._render();
    return true;
  }
  if (act === 'toggle-dungeon-pet') {
    if (actBtn.getAttribute('data-aa-disabled') === '1') {
      emitToast(`⚠️ ${actBtn.getAttribute('data-aa-reason') || '该伙伴当前不可参战'}`);
      return true;
    }
    const aid = String(actBtn.getAttribute('data-aa-agent') || '').trim();
    if (!aid) return true;
    const roster = resolveDungeonSeatRoster(card._state?.seats, card._derby, prefs);
    const cur = new Set(roster.selectedIds);
    if (cur.has(aid)) {
      if (cur.size <= 1) { emitToast('请至少保留 1 只参战伙伴'); return true; }
      cur.delete(aid);
    } else {
      cur.add(aid);
    }
    prefs.selectedAgents = Array.from(cur);
    writeDungeonPrefs(prefs);
    card._render();
    return true;
  }
  if (act === 'toggle-classic-drawer') {
    card._classicDrawerOpen = !card._classicDrawerOpen;
    card._render();
    if (card._classicDrawerOpen && !Array.isArray(card._classicPresets)) {
      try {
        const resp = await fetch('/api/p/sim/replay/windows');
        if (resp.ok) {
          const doc = await resp.json();
          card._classicPresets = Array.isArray(doc?.presets) ? doc.presets : [];
          if (!card._unmounted) card._render();
        }
      } catch {}
    }
    return true;
  }
  if (act === 'random-dungeon-launch') {
    if (card._randomLaunchBusy) return true;
    const roster = resolveDungeonSeatRoster(card._state?.seats, card._derby, prefs);
    if (!roster.selectedIds.length) {
      emitToast('当前没有空闲可参战伙伴，请先恢复休战席位或结束进行中的副本');
      return true;
    }
    card._randomLaunchBusy = true;
    const reqId = `rnd_${Date.now()}_${Math.random().toString(36).slice(2, 8)}`;
    card._render();
    emitToast(`🎲 正在分层抽签并唤醒 ${roster.selectedIds.length} 只伙伴…`);
    try {
      const res = await card._ctx.api.post('/derby/random_launch', {
        agent_ids: roster.selectedIds,
        campaign_days: prefs.campaignDays,
        regime_filter: prefs.regimeFilter,
        blind_mode: prefs.blindMode,
        initial_cash: 500000,
        notify_inbox: true,
        auto_wake: true,
        client_request_id: reqId,
      });
      card._randomLaunchBusy = false;
      stopHandshakePoller(card);
      const items = (Array.isArray(res?.items) ? res.items : []).map((it) => ({ ...it, stage: it.auto_wake ? 'awake' : 'waiting', replayUid: '' }));
      const campaignTitle = res?.title || '神秘随机副本';
      if (items.length <= 1) {
        const first = items[0] || {};
        const aid = first.agent_id || roster.selectedIds[0];
        const autoWake = Boolean(first.auto_wake);
        const copied = autoWake ? false : await copyArenaText(first.exam_prompt || '');
        card._activeId = aid;
        card._modal = {
          kind: 'spectate-handshake', stage: 'waiting', autoWake,
          agentId: aid, agentName: first.name || aid,
          ticketId: first.ticket_id || '', cursorSeq: Number(first.cursor_seq || 0),
          campaignTitle, blindMode: prefs.blindMode,
          text: first.exam_prompt || '', copied, items, results: items,
          startedMs: Date.now(), nowMs: Date.now(), statusMessage: autoWake ? '' : (first.wake_label || ''), connectedPoll: null,
        };
      } else {
        card._modal = {
          kind: 'spectate-handshake',
          stage: items.some((x) => x.auto_wake) ? 'awake' : 'waiting',
          campaignTitle, blindMode: prefs.blindMode, items, results: items,
          startedMs: Date.now(), nowMs: Date.now(), connectedPoll: null,
        };
      }
      card._render();
      emitToast(`🎲 已开启「${campaignTitle}」（自动唤醒 ${res?.auto_woken_count || 0}/${items.length} 宠）`);
      void card._loadAll?.(true);
      void card._companion?.pollOnce?.();
      startHandshakePoller(card, onConnected);
    } catch (err) {
      card._randomLaunchBusy = false;
      card._render();
      emitToast(`随机副本开考失败：${err?.message || err}`);
    }
    return true;
  }
  return false;
}
