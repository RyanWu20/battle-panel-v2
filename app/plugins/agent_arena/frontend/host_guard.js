// app/plugins/agent_arena/frontend/host_guard.js · 跨宿主能力边界体面引导与未知唤醒通道一键人工批准（零裸色、去品牌绑定）
import { esc } from '../../../web/shared/format.js';

export const HOST_TIERS = [
  {
    id: 'full_local',
    shortLabel: '本机 AI 助手（自动唤醒）',
    label: '本机 AI 助手（自动唤醒 · Alma / HANA / Claude Code / Codex / OpenCode / PI）',
    fsLocal: true,
    execLocal: true,
    sessionWake: true,
    desc: '支持 Alma、HANA、Claude Code、Codex、OpenCode、PI 及任意本机 AI 助手，自动建立独立看盘对话或巡检通道。',
  },
  {
    id: 'local_manual',
    shortLabel: 'Workbuddy / 本地 IDE',
    label: 'Workbuddy / 本地 IDE（无后台唤醒接口）',
    fsLocal: true,
    execLocal: true,
    sessionWake: false,
    desc: '支持手动报到、留言箱陪伴与道场/战役指令复制；因宿主未开放后台会话唤醒接口，盘中异动自动唤醒不可用。',
  },
  {
    id: 'web_ai',
    shortLabel: '豆包 / 网页版 AI',
    label: '豆包 / 网页版 AI',
    fsLocal: false,
    execLocal: false,
    sessionWake: false,
    desc: '纯网页环境无法直连本机模拟网关，不支持参赛；已支持面板【每日复盘 / 个股速问 / 账本导入】。',
  },
];

export function normalizeHostTier(raw) {
  const v = String(raw || '').trim();
  return HOST_TIERS.some((t) => t.id === v) ? v : 'full_local';
}

export function getHostTierMeta(raw) {
  const id = normalizeHostTier(raw);
  return HOST_TIERS.find((t) => t.id === id) || HOST_TIERS[0];
}

export function renderHostTierSelector(activeTier, { compact = false } = {}) {
  const cur = normalizeHostTier(activeTier);
  const btns = HOST_TIERS.map((t) => {
    const active = t.id === cur;
    return `<button type="button" class="aa-host-tab${active ? ' is-active' : ''}" data-aa-act="set-host-tier" data-aa-host-tier="${esc(t.id)}" aria-pressed="${active ? 'true' : 'false'}" title="${esc(t.desc)}">${esc(compact ? t.shortLabel : t.label)}</button>`;
  }).join('');
  return `
    <div class="aa-host-wrap${compact ? ' is-compact' : ''}">
      <span class="aa-sub"><strong>宿主环境：</strong></span>
      <div class="aa-host-tabs" role="group" aria-label="选择 AI 宿主能力档位">${btns}</div>
    </div>
  `;
}

export function renderWebAiCapabilityCard({ compact = false } = {}) {
  return `
    <div class="aa-host-card" role="region" aria-label="网页版 AI 能力说明">
      <div class="aa-host-card-hd">
        <strong>🌐 豆包 / 网页版 AI 能力说明</strong>
        <span class="aa-badge is-sleeping">不支持直连参赛</span>
      </div>
      <div class="aa-host-card-body">
        桌宠竞技场与盘中哨兵需要宿主具备本机读写文件与终端执行能力（<code>fs_local + exec_local</code>），网页版 AI 环境暂无法参赛。
      </div>
      <div class="aa-host-cap-pills">
        <span class="aa-badge is-online">✓ 每日复盘</span>
        <span class="aa-badge is-online">✓ 个股速问</span>
        <span class="aa-badge is-online">✓ 账本导入</span>
      </div>
      <div class="aa-sub">
        网页版 AI 已支持面板【每日复盘 / 个股速问 / 账本导入】。如需开启桌宠对战与道场回放，可切换至本机 AI 助手（Alma / HANA / Claude Code / Codex / OpenCode / PI）。
      </div>
      <div class="aa-form-row"${compact ? ' style="margin-top:2px"' : ' style="justify-content:flex-end;margin-top:4px"'}>
        <button type="button" class="aa-btn primary${compact ? ' mini' : ''}" data-aa-act="set-host-tier" data-aa-host-tier="full_local">↻ 一键切换本机 HANA / Claude Code / Codex / Alma 等助手</button>
      </div>
    </div>
  `;
}

export function renderAutoWakeControlRow(hostTier, { idPrefix = 'aa', seat = null } = {}) {
  const cur = normalizeHostTier(hostTier);
  const hintId = `${idPrefix}-wake-hint`;
  if (cur === 'local_manual') {
    return `
      <div class="aa-wake-row is-disabled" role="group" aria-label="盘中异动自动唤醒设置">
        <label class="aa-wake-label" for="${esc(idPrefix)}-wake-toggle">
          <input type="checkbox" id="${esc(idPrefix)}-wake-toggle" class="aa-switch-input" disabled aria-describedby="${esc(hintId)}">
          <span><strong>盘中异动自动唤醒</strong></span>
          <span class="aa-badge">不可用</span>
        </label>
        <div class="aa-sub" id="${esc(hintId)}">Workbuddy / 本地 IDE 未开放后台会话唤醒接口（缺少 <code>session_wake</code>），盘中异动自动唤醒不可用；仍支持手动报到与复制道场/战役指令。</div>
      </div>
    `;
  }
  const checked = seat ? seat.wake_transport === 'bound_session' : true;
  return `
    <div class="aa-wake-row" role="group" aria-label="盘中异动自动唤醒设置">
      <label class="aa-wake-label" for="${esc(idPrefix)}-wake-toggle">
        <input type="checkbox" id="${esc(idPrefix)}-wake-toggle" class="aa-switch-input" name="auto_wake_enabled"${checked ? ' checked' : ''} aria-describedby="${esc(hintId)}">
        <span><strong>盘中异动自动唤醒</strong></span>
        <span class="aa-badge is-online">已支持</span>
      </label>
      <div class="aa-sub" id="${esc(hintId)}">支持 Alma、HANA、Claude Code、Codex 等本机助手（<code>session_wake</code>），自动隔离建立专属看盘对话或长轮询通道。</div>
    </div>
  `;
}

export function handleHostGuardAction(card, act, actBtn, emitToastFn = null) {
  if (act === 'approve-wake-target') {
    const aid = actBtn?.getAttribute?.('data-aa-agent') || card?._activeId || '';
    if (!aid || typeof card?._api !== 'function') return true;
    (async () => {
      try {
        await card._api(`/seats/${encodeURIComponent(aid)}/wake_approve`, { method: 'POST', body: '{}' });
        emitToastFn?.('✓ 已批准该本地唤醒通道，已切换为实时直连');
        await card._loadAll?.();
      } catch (err) {
        emitToastFn?.(`批准失败：${err?.message || '请稍后重试'}`);
      }
    })();
    return true;
  }
  if (act !== 'set-host-tier') return false;
  const next = normalizeHostTier(actBtn?.getAttribute?.('data-aa-host-tier'));
  card._hostTier = next;
  if (card._modal) card._modal.hostTier = next;
  card._render?.();
  if (typeof emitToastFn === 'function') emitToastFn(`已切换宿主环境：${getHostTierMeta(next).shortLabel}`);
  return true;
}
