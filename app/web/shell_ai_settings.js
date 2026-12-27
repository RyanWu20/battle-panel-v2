// 侧边栏 AI 协作宿主（免 API Key）· 动态自注册名册、180s 两步握手轮询、网页 BP-PAIR 回执挂载与行内门牌/解绑
import { esc } from './shared/format.js';
const TIMEOUT_FAST_MS = 12000, PAIR_POLL_MS = 1500, GROUP_PRIMARY_KEY = 'bp_ai_group_primary_v1';
const MODE_TEXT = { hana: '已挂载 · 本机会话', http: '已挂载 · HTTP 直连', cli: '已挂载 · CLI 无头', 'file-semi-auto': '已挂载 · 文件半自动', clipboard: '已挂载 · 剪贴板闭环' };
const hostGroupKey = (h) => String(h?.locator_host || (String(h?.id || '').includes('::') ? String(h.id).split('::')[0] : '') || h?.host_name || h?.id || '').trim().toLowerCase();
const readGroupPrimary = () => { try { const v = JSON.parse(localStorage.getItem(GROUP_PRIMARY_KEY) || '{}'); return v && typeof v === 'object' ? v : {}; } catch { return {}; } };
const writeGroupPrimary = (m) => { try { localStorage.setItem(GROUP_PRIMARY_KEY, JSON.stringify(m || {})); } catch {} };
export function groupHostRoster(hosts, { primaryByGroup = {}, activeId = '', preferredHost = '' } = {}) {
  const buckets = new Map();
  for (const h of Array.isArray(hosts) ? hosts : []) {
    if (!h) continue;
    const gk = ['CONNECTING', 'EXPIRED'].includes(String(h.status || '').toUpperCase()) ? `__p__:${h.pair_id || h.id}` : hostGroupKey(h);
    (buckets.get(gk) || buckets.set(gk, []).get(gk)).push(h);
  }
  return Array.from(buckets.entries()).map(([key, items]) => {
    const primary = items.find((x) => x.id === primaryByGroup[key]) || items.find((x) => x.id === activeId || x.id === preferredHost) || (key === 'hana' ? items.find((x) => x.sub_agent_name === 'hanako' || x.id === 'hana::hanako') : null) || items.find((x) => x.sub_agent_name === 'default') || items.find((x) => x.available) || items[0];
    return { key, primary, items, siblings: items.filter((x) => x.id !== primary.id), multi: items.length > 1 };
  });
}
export function hostStatusMeta(host) {
  if (!host) return { dot: '⚪', text: '未检测到', short: '未选定', cls: '' };
  const st = String(host.status || '').toUpperCase(), mode = String(host.call_mode || '').toLowerCase();
  if (st === 'CONNECTING') {
    const left = Math.max(0, Number(host.expires_in_s || 0));
    return { dot: '🟡', text: left > 0 ? `连接中（${left}s）` : '连接中…', short: `${host.label} 连接中`, cls: 'is-warn' };
  }
  if (st === 'EXPIRED') return { dot: '⚪', text: '连接超时已回收', short: '连接已超时', cls: 'is-exp' };
  if (mode === 'hana' || host.id === 'hana' || String(host.id || '').startsWith('hana::')) {
    return host.available ? { dot: '🟢', text: '已挂载 · 本机会话', short: host.label || 'HANA', cls: 'is-ok' } : { dot: '⚪', text: host.reason || '未运行', short: 'HANA 未运行', cls: '' };
  }
  if (mode === 'cli' || (Number(host.tier) === 1 && mode !== 'http')) {
    if (!host.available) return { dot: '⚪', text: host.reason || '未检测到 CLI', short: `${host.label} 不可用`, cls: '' };
    if (host.likely_authed === false && host.source === 'builtin_seed') return { dot: '🟡', text: '已安装 · 待登录', short: `${host.label} 待登录`, cls: 'is-warn' };
    return { dot: '🟢', text: MODE_TEXT.cli, short: `${host.label} 已就绪`, cls: 'is-ok' };
  }
  if (!host.available) return { dot: '⚪', text: host.reason || '当前不可用', short: `${host.label} 不可用`, cls: '' };
  if (host.source === 'builtin_fallback') return { dot: '🟢', text: '通用剪贴板兜底', short: host.label || '网页端剪贴板', cls: 'is-ok' };
  return { dot: '🟢', text: MODE_TEXT[mode] || '已挂载就绪', short: host.label || '已就绪', cls: 'is-ok' };
}
export function initShellAiSettings({ reqJson, copyText, toast, onHostsChange }) {
  const byId = (id) => (typeof document !== 'undefined' ? document.getElementById(id) : null);
  const ui = { drawer: byId('drawer'), sec: byId('sec-ai-settings'), fold: byId('ai-settings-fold'), pill: byId('ai-status-pill'), hostList: byId('ai-host-list'), btnPairOpen: byId('btn-ai-pair-open'), btnRescan: byId('btn-ai-rescan'), pairBox: byId('ai-pair-box'), msg: byId('ai-msg'), mcpUrl: byId('ai-mcp-url'), btnMcpUrl: byId('btn-mcp-copy-url'), btnMcpCfg: byId('btn-mcp-copy-cfg') };
  const evCtrl = new AbortController(), evSig = { signal: evCtrl.signal };
  let snap = { hosts: [], ui_hosts: [], by_id: {}, active_host_id: 'clipboard::web_default', active_host: null, preferred_host: '', recommended_host: 'clipboard::web_default' };
  let busy = false, destroyed = false, pairState = null, pollTimer = null, tickTimer = null, drawerObs = null;
  const expandedGroups = new Set(), groupPrimary = readGroupPrimary();
  const isDrawerOpen = () => !ui.drawer || ui.drawer.classList.contains('on');
  const rosterOf = (s = snap) => (Array.isArray(s.ui_hosts) && s.ui_hosts.length ? s.ui_hosts : (Array.isArray(s.hosts) ? s.hosts : []));
  const hasConnecting = (s = snap) => rosterOf(s).some((h) => String(h.status || '').toUpperCase() === 'CONNECTING');
  const pairLeftSec = () => (pairState ? Math.max(0, Math.ceil((pairState.deadlineMs - Date.now()) / 1000)) : 0);
  const setMsg = (text, kind = '') => { if (ui.msg) { ui.msg.textContent = text || ''; ui.msg.className = `msg${kind === 'err' ? ' err' : (kind === 'ok' ? ' ok' : '')}`; } };
  const emitUpdated = () => {
    onHostsChange?.(snap);
    try { document.dispatchEvent(new CustomEvent('panel:ai-hosts-updated', { detail: snap })); } catch {}
  };
  const stopTimers = () => {
    if (pollTimer) { clearTimeout(pollTimer); pollTimer = null; }
    if (tickTimer) { clearTimeout(tickTimer); tickTimer = null; }
  };
  const paintPairBox = () => {
    if (!ui.pairBox) return;
    if (!pairState) { ui.pairBox.hidden = true; ui.pairBox.innerHTML = ''; return; }
    const left = pairLeftSec(), expired = left <= 0;
    const pasteBlk = pairState.pasteOpen
      ? `<div class="ai-pair-paste"><textarea id="ai-pair-paste-in" class="ai-pair-ta" rows="3" placeholder="粘贴包含 <!-- BP-PAIR:... --> 的网页端回复…">${esc(pairState.pasteText || '')}</textarea>`
        + `<div class="ai-pair-ops"><button type="button" class="aid-btn is-primary" data-pair-act="submit-paste"${busy ? ' disabled' : ''}>✓ 校验回执并挂载</button><button type="button" class="aid-btn" data-pair-act="toggle-paste">收起输入</button></div></div>`
      : '';
    ui.pairBox.hidden = false;
    ui.pairBox.innerHTML = `<div class="ai-pair-hd"><span>🔑 ${expired ? '本次配对口令已超时作废' : `等待 Agent 握手（<b data-pair-left>${left}s</b> · 单次即焚）`}</span><button type="button" class="aid-btn" data-pair-act="close">收起</button></div>`
      + `<div class="ai-host-desc">${expired ? '请点击「换新口令」重新生成自注册提示词。' : '提示词已生成：直接发给本地 Agent（自动黄灯→绿灯两步握手），或发给网页端 AI 后粘贴 BP-PAIR 回执。'}</div>`
      + `<div class="ai-pair-ops"><button type="button" class="aid-btn is-primary" data-pair-act="copy"${expired ? ' disabled' : ''}>📋 复制自注册提示词</button>`
      + `<button type="button" class="aid-btn" data-pair-act="paste-clip"${busy || expired ? ' disabled' : ''}>📥 粘贴网页回执</button>`
      + `<button type="button" class="aid-btn" data-pair-act="reinit"${busy ? ' disabled' : ''}>🔄 换新口令</button></div>`
      + pasteBlk
      + `<details class="aid-snap-fold"><summary>预览本次通用自注册提示词</summary><pre class="aid-snap-pre">${esc(pairState.promptText || '')}</pre></details>`;
  };
  const paintHosts = () => {
    const hosts = rosterOf();
    const activeId = snap.active_host_id || snap.preferred_host || snap.recommended_host || 'clipboard::web_default';
    const active = snap.active_host || (snap.by_id || {})[activeId] || hosts.find((h) => h.id === activeId) || null;
    if (ui.pill) {
      const m = hostStatusMeta(active);
      ui.pill.textContent = active ? `${m.dot} ${m.short}` : '未选定';
      ui.pill.className = `ai-pill${m.cls === 'is-ok' ? ' is-ok' : ''}`;
    }
    if (!ui.hostList) return;
    const groups = groupHostRoster(hosts, { primaryByGroup: groupPrimary, activeId, preferredHost: snap.preferred_host });
    const renderRow = (h, g, isSub = false) => {
      const m = hostStatusMeta(h), st = String(h.status || '').toUpperCase();
      const isOn = h.id === activeId && h.available, isPref = h.id === snap.preferred_host;
      const badge = isPref ? '默认' : (h.id === snap.recommended_host && !snap.preferred_host && h.available ? '当前推荐' : '');
      const locTag = h.locator_installed ? ' · 已挂门牌' : '', exp = g?.multi && !isSub && expandedGroups.has(g.key);
      const rowCls = `ai-host-row${isSub ? ' is-sub' : ''}${isOn ? ' is-on' : ''}${st === 'CONNECTING' ? ' is-connecting' : (st === 'EXPIRED' ? ' is-expired' : (!h.available ? ' is-off' : ''))}`;
      const locBtn = !isSub && h.locator_supported ? `<button type="button" class="ai-host-ic${h.locator_installed ? ' is-on' : ''}" data-locator-host="${esc(h.locator_host || h.id)}" data-locator-on="${h.locator_installed ? '1' : '0'}" title="${h.locator_installed ? '已挂载极轻口头门牌（点击卸载）' : '挂载极轻口头门牌（SKILL.md ≤30行）'}" aria-label="切换口头门牌"${busy ? ' disabled' : ''}>📌</button>` : '';
      const delBtn = h.removable ? `<button type="button" class="ai-host-ic is-del" data-remove-host="${esc(h.agent_key || h.id)}" data-remove-label="${esc(h.label)}" title="解绑移除 ${esc(h.label)}" aria-label="解绑 ${esc(h.label)}"${busy ? ' disabled' : ''}>✕</button>` : '';
      const ops = (locBtn || delBtn) ? `<div class="ai-host-ops">${locBtn}${delBtn}</div>` : '';
      const subTog = g?.multi && !isSub ? `<button type="button" class="ai-group-tog" data-group-toggle="${esc(g.key)}" aria-expanded="${exp}">${exp ? '▴ 收起' : `▾ 共 ${g.items.length} 个`}</button>` : '';
      const pickAttr = isSub ? ` data-group-pick="${esc(g.key)}"` : '';
      return `<div class="${rowCls}"><button type="button" class="ai-host-card${isOn ? ' is-on' : ''}${h.available ? '' : ' is-off'}" data-host-id="${esc(h.id)}"${pickAttr} aria-pressed="${isOn}"${busy || !h.available ? ' disabled' : ''}><span class="ai-host-top"><span class="ai-host-name">${esc(h.label)}</span><span class="ai-host-state${m.cls ? ` ${m.cls}` : ''}">${esc(m.dot)} ${esc(m.text)}</span></span><span class="ai-host-sub">${esc(h.description || '')}${badge ? ` · ${badge}` : ''}${locTag}</span></button>${ops}</div>${subTog}`;
    };
    ui.hostList.innerHTML = groups.map((g) => (!g.multi ? renderRow(g.primary, g, false) : `<div class="ai-host-grp">${renderRow(g.primary, g, false)}${expandedGroups.has(g.key) ? `<div class="ai-host-subs">${g.siblings.map((s) => renderRow(s, g, true)).join('')}</div>` : ''}</div>`)).join('');
  };
  const detectNewMount = (nextSnap) => {
    if (!pairState) return null;
    return rosterOf(nextSnap).find((h) => h.source === 'self_registered' && String(h.status || '').toUpperCase() === 'MOUNTED' && (pairState.knownMounted.get(h.id) === undefined || (h.mounted_at && h.mounted_at !== pairState.knownMounted.get(h.id)))) || null;
  };
  const scheduleLoops = () => {
    stopTimers();
    if (destroyed || !isDrawerOpen() || !((pairState && pairLeftSec() > 0) || hasConnecting())) return;
    if (pairState && pairLeftSec() > 0) {
      tickTimer = setTimeout(() => {
        if (destroyed || !isDrawerOpen()) return stopTimers();
        const left = pairLeftSec(), elLeft = ui.pairBox?.querySelector?.('[data-pair-left]');
        if (left <= 0) paintPairBox(); else if (elLeft) elLeft.textContent = `${left}s`;
      }, 1000);
    }
    pollTimer = setTimeout(() => { if (!destroyed && isDrawerOpen()) loadHosts({ silent: true }); }, PAIR_POLL_MS);
  };
  const loadHosts = async (opts = {}) => {
    try {
      const { silent, ...reqOpts } = opts || {};
      const res = await reqJson('GET', '/api/ai/hosts', null, { timeoutMs: TIMEOUT_FAST_MS, ...reqOpts });
      if (res?.ok) {
        snap = res;
        const hit = detectNewMount(res);
        if (hit) {
          pairState = null; paintPairBox();
          const okTxt = `✓ 握手完成：${hit.label} 已挂载就绪`;
          setMsg(okTxt, 'ok'); toast?.(okTxt);
        }
        paintHosts(); emitUpdated();
        if (silent || pairState || hasConnecting()) scheduleLoops();
      }
    } catch {}
    return snap;
  };
  const selectHost = async (hostId, extra = {}) => {
    if (busy) return;
    busy = true; paintHosts(); setMsg('正在保存 AI 协作宿主设置…');
    try {
      const res = await reqJson('POST', '/api/ai/hosts/select', { host_id: hostId, ...extra }, { timeoutMs: TIMEOUT_FAST_MS });
      if (res?.ok) {
        snap = res;
        const lbl = res.active_host?.label || hostId;
        const txt = extra.locator_action === 'install' ? '✓ 已挂载极轻口头门牌（SKILL.md ≤30 行）' : (extra.locator_action === 'remove' ? '✓ 已卸载极轻口头门牌' : `✓ 已切换默认宿主：${lbl}`);
        setMsg(txt, 'ok'); toast?.(txt); emitUpdated();
      }
    } catch (e) { setMsg(`✗ ${e?.message || String(e)}`, 'err'); }
    finally { busy = false; paintHosts(); }
  };
  const startPairing = async () => {
    if (busy) return;
    busy = true; setMsg('正在签发一次性配对口令…');
    try {
      const knownMounted = new Map();
      for (const h of rosterOf()) if (h.source === 'self_registered' && String(h.status || '').toUpperCase() === 'MOUNTED') knownMounted.set(h.id, h.mounted_at || '');
      const res = await reqJson('POST', '/api/ai/hosts/pair/init', {}, { timeoutMs: TIMEOUT_FAST_MS });
      if (res?.ok) {
        pairState = { pairId: res.pair_id, promptText: res.prompt_text || '', deadlineMs: Date.now() + Number(res.expires_in_s || 180) * 1000, knownMounted, pasteOpen: false, pasteText: '' };
        const copied = await copyText(pairState.promptText);
        paintPairBox(); scheduleLoops();
        const txt = copied ? '✓ 已生成并复制自注册提示词（180s 内单次有效），发给 Agent 即可自动握手' : '✓ 已生成自注册提示词，请点「复制自注册提示词」发给 Agent';
        setMsg(txt, 'ok'); toast?.(txt);
      }
    } catch (e) { setMsg(`✗ 签发配对口令失败：${e?.message || String(e)}`, 'err'); }
    finally { busy = false; paintHosts(); paintPairBox(); }
  };
  const submitClipboardPair = async (rawText) => {
    const txt = String(rawText || '').trim();
    if (!txt) return setMsg('请先粘贴包含 BP-PAIR 标记的网页端回复', 'err');
    busy = true; paintPairBox(); setMsg('正在核销配对口令并挂载网页端 Agent…');
    try {
      const res = await reqJson('POST', '/api/ai/hosts/pair/clipboard', { pasted_text: txt }, { timeoutMs: TIMEOUT_FAST_MS });
      if (res?.ok) {
        pairState = null; stopTimers(); paintPairBox(); await loadHosts();
        const okTxt = `✓ 已以纯剪贴板安全模式挂载：${res.host?.label || res.agent_key}`;
        setMsg(okTxt, 'ok'); toast?.(okTxt);
      }
    } catch (e) { setMsg(`✗ 回执核销失败：${e?.message || String(e)}`, 'err'); }
    finally { busy = false; paintHosts(); paintPairBox(); }
  };
  const removeHost = async (agentKey, label) => {
    if (busy || !agentKey) return;
    busy = true; paintHosts(); setMsg(`正在解绑 ${label || agentKey}…`);
    try {
      const res = await reqJson('DELETE', `/api/ai/hosts/${encodeURIComponent(agentKey)}`, null, { timeoutMs: TIMEOUT_FAST_MS });
      if (res?.ok) { snap = res; const txt = `✓ 已解绑移除：${label || agentKey}`; setMsg(txt, 'ok'); toast?.(txt); emitUpdated(); }
    } catch (e) { setMsg(`✗ 解绑失败：${e?.message || String(e)}`, 'err'); }
    finally { busy = false; paintHosts(); }
  };
  ui.hostList?.addEventListener('click', (ev) => {
    const tog = ev.target?.closest?.('[data-group-toggle]');
    if (tog) { const gk = tog.getAttribute('data-group-toggle'); if (gk) { expandedGroups.has(gk) ? expandedGroups.delete(gk) : expandedGroups.add(gk); paintHosts(); } return; }
    const delBtn = ev.target?.closest?.('[data-remove-host]');
    if (delBtn && !delBtn.disabled) return removeHost(delBtn.getAttribute('data-remove-host'), delBtn.getAttribute('data-remove-label'));
    const locBtn = ev.target?.closest?.('[data-locator-host]');
    if (locBtn && !locBtn.disabled) return selectHost(snap.preferred_host || snap.active_host_id, { locator_host: locBtn.getAttribute('data-locator-host') || '', locator_action: locBtn.getAttribute('data-locator-on') === '1' ? 'remove' : 'install' });
    const card = ev.target?.closest?.('[data-host-id]');
    if (card && !card.disabled && card.getAttribute('data-host-id')) {
      const pk = card.getAttribute('data-group-pick');
      if (pk) { groupPrimary[pk] = card.getAttribute('data-host-id'); writeGroupPrimary(groupPrimary); expandedGroups.delete(pk); }
      selectHost(card.getAttribute('data-host-id'));
    }
  }, evSig);
  ui.btnPairOpen?.addEventListener('click', startPairing, evSig);
  ui.btnRescan?.addEventListener('click', async () => {
    if (busy) return;
    busy = true; setMsg('正在刷新 AI 协作宿主状态…');
    try { await loadHosts(); setMsg('✓ 宿主名册已刷新', 'ok'); toast?.('✓ 已刷新 AI 协作宿主名册'); }
    finally { busy = false; paintHosts(); }
  }, evSig);
  ui.pairBox?.addEventListener('input', (ev) => { if (ev.target?.id === 'ai-pair-paste-in' && pairState) pairState.pasteText = ev.target.value; }, evSig);
  ui.pairBox?.addEventListener('click', async (ev) => {
    const btn = ev.target?.closest?.('[data-pair-act]');
    if (!btn || btn.disabled) return;
    const act = btn.getAttribute('data-pair-act');
    if (act === 'close') { pairState = null; stopTimers(); paintPairBox(); if (hasConnecting()) scheduleLoops(); }
    else if (act === 'reinit') await startPairing();
    else if (act === 'copy' && pairState) toast?.((await copyText(pairState.promptText)) ? '✓ 已复制通用自注册提示词' : '✗ 复制失败');
    else if (act === 'toggle-paste' && pairState) { pairState.pasteOpen = !pairState.pasteOpen; paintPairBox(); }
    else if (act === 'submit-paste' && pairState) await submitClipboardPair(pairState.pasteText);
    else if (act === 'paste-clip' && pairState) {
      try { const clip = await navigator.clipboard?.readText?.(); if (clip && clip.includes('BP-PAIR:')) return submitClipboardPair(clip); } catch {}
      pairState.pasteOpen = true; paintPairBox(); ui.pairBox?.querySelector?.('#ai-pair-paste-in')?.focus?.();
    }
  }, evSig);
  if (ui.drawer && typeof MutationObserver !== 'undefined') {
    drawerObs = new MutationObserver(() => { if (!isDrawerOpen()) stopTimers(); else if ((pairState && pairLeftSec() > 0) || hasConnecting()) loadHosts({ silent: true }); });
    drawerObs.observe(ui.drawer, { attributes: true, attributeFilter: ['class'] });
  }
  const mcpUrl = (typeof location !== 'undefined' && location.origin && location.origin !== 'null') ? `${location.origin}/mcp` : 'http://127.0.0.1:8810/mcp';
  if (ui.mcpUrl) ui.mcpUrl.textContent = mcpUrl;
  ui.btnMcpUrl?.addEventListener('click', async () => toast?.((await copyText(mcpUrl)) ? '✓ 已复制 MCP 地址' : '复制失败'), evSig);
  ui.btnMcpCfg?.addEventListener('click', async () => toast?.((await copyText(JSON.stringify({ mcpServers: { 'battle-panel': { type: 'streamableHttp', url: mcpUrl } } }, null, 2))) ? '✓ 已复制 MCP 客户端配置 JSON' : '复制失败'), evSig);
  return {
    getHosts: () => snap, loadHosts, loadConfig: loadHosts, stopPolling: stopTimers,
    focusHostPicker() { const fold = ui.fold || byId('ai-settings-fold'); if (fold) fold.open = true; setTimeout(() => { (fold || ui.sec || byId('sec-ai-settings'))?.scrollIntoView?.({ behavior: 'smooth', block: 'center' }); ui.hostList?.querySelector('button:not(:disabled)')?.focus?.(); }, 120); },
    focusApiKey() { this.focusHostPicker(); },
    destroy() { destroyed = true; pairState = null; stopTimers(); drawerObs?.disconnect?.(); drawerObs = null; try { evCtrl.abort(); } catch {} },
  };
}
