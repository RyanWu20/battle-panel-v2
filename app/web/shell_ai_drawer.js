// 极简随手问 AI 右侧 Dock 抽屉（30ms 确定性 7 张 SignalCard 直出 + Tier 1 单轮 SSE 闪电快车道 + 工单深挖双轨）
import { esc } from './shared/format.js';
import { copyText } from './shared/dom.js';

const FALLBACK_PROMPTS = [
  { id: 'stock_quick', scope: 'stock', title: '⚡ 闪电定调', default: true, requires_holding: false }, { id: 'stock_deep', scope: 'stock', title: '📊 深度诊断', default: false, requires_holding: false },
  { id: 'stock_risk', scope: 'stock', title: '🚨 排雷与异动归因', default: false, requires_holding: false }, { id: 'stock_holding', scope: 'stock', title: '🛡 持仓处置剧本', default: false, requires_holding: true },
  { id: 'sector_quick', scope: 'sector', title: '🧭 板块主线与虚正体检', default: true, requires_holding: false }, { id: 'news_impact', scope: 'news', title: '⚡ 快讯影响分析', default: true, requires_holding: false }, { id: 'news_chain', scope: 'news', title: '🔗 受益链与预期差', default: false, requires_holding: false },
];
const code6Of = (raw) => (/(\d{6})/.exec(String(raw || '')) || [])[1] || '';

function linkEntities(html, entities) {
  if (!html || !Array.isArray(entities) || !entities.length) return html;
  const segs = html.split(/(<[^>]+>)/g), seen = new Set();
  for (const ent of entities) {
    if (!ent?.code || !ent.code6 || seen.has(ent.code6)) continue;
    seen.add(ent.code6);
    const re = new RegExp(`(?<![0-9A-Za-z="])(${ent.code6}(?:\\.(?:SH|SZ|BJ))?)(?![0-9A-Za-z"])`, 'g'), chip = `<button type="button" class="aid-stk" data-open-kline="${esc(ent.code)}" data-open-name="${esc(ent.name || ent.code)}">${esc(ent.name || ent.code)}</button>`;
    for (let i = 0; i < segs.length; i += 2) segs[i] = segs[i].replace(re, chip);
  }
  return segs.join('');
}
function renderSafeMarkdown(rawText, entities) {
  const parts = []; let inList = false; const closeList = () => { if (inList) { parts.push('</ul>'); inList = false; } };
  const fmt = (s) => linkEntities(s.replace(/`([^`]+)`/g, '<code>$1</code>').replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>').replace(/\[([^\]]+)\]\((https?:\/\/[^)\s]+)\)/g, '<a href="$2" target="_blank" rel="noopener">$1</a>'), entities);
  for (const ln of esc(String(rawText || '')).split(/\r?\n/)) {
    const t = ln.trim(); if (!t) { closeList(); continue; }
    const hm = /^(#{1,4})\s+(.+)$/.exec(t), lm = !hm && /^(?:[-*•]|\d+[.)])\s+(.+)$/.exec(t);
    if (hm) { closeList(); const tag = hm[1].length <= 2 ? 'h3' : 'h4'; parts.push(`<${tag}>${fmt(hm[2])}</${tag}>`); }
    else if (lm) { if (!inList) { parts.push('<ul>'); inList = true; } parts.push(`<li>${fmt(lm[1])}</li>`); }
    else { closeList(); parts.push(`<p>${fmt(t)}</p>`); }
  }
  closeList(); return `<div class="aid-md">${parts.join('')}</div>`;
}

export function initShellAiDrawer({ openSettings, toast }) {
  const metaState = { prompts: FALLBACK_PROMPTS.slice(), holdings: new Set(), activeHost: null, loaded: false };
  let root = null, els = null, pollTimer = null, pollToken = 0, activeRunId = '', fastAbort = null, snapAbort = null, running = false;
  let curReq = null, curCards = [], curEntities = [], curSnapshot = '', curPromptText = '', turns = [], askSeq = 0, rafId = 0;

  async function refreshMeta() {
    try {
      const res = await fetch('/api/ai/ask/prompts', { headers: { Accept: 'application/json' }, cache: 'no-store' });
      const data = res.ok ? await res.json() : null; if (!data || data.ok === false) return;
      if (Array.isArray(data.prompts) && data.prompts.length) metaState.prompts = data.prompts;
      metaState.holdings = new Set((data.holding_codes || []).map(code6Of).filter(Boolean));
      metaState.activeHost = data.active_host || null; metaState.loaded = true;
    } catch {}
  }
  const hasTier1 = () => !!(metaState.activeHost && Number(metaState.activeHost.tier) === 1 && metaState.activeHost.available);
  const getMenuMeta = () => ({ isHolding: (code) => { const c6 = code6Of(code); return !!c6 && metaState.holdings.has(c6); }, getPrompts: (scope) => metaState.prompts.filter((p) => p?.scope === (scope || 'stock')) });
  const stopPoll = () => { pollToken += 1; askSeq += 1; if (pollTimer) { clearTimeout(pollTimer); pollTimer = null; } if (snapAbort) { try { snapAbort.abort(); } catch {} snapAbort = null; } if (fastAbort) { try { fastAbort.abort(); } catch {} fastAbort = null; } };
  const syncControls = () => { if (els) { els.btnStop.hidden = !running; els.btnSend.disabled = running; els.inp.disabled = running; } };
  const close = () => { if (activeRunId || fastAbort || snapAbort) cancelActiveRun(true); else { stopPoll(); running = false; syncControls(); } if (root) root.hidden = true; document.documentElement.removeAttribute('data-ai-dock'); };

  async function cancelActiveRun(silent = false) {
    const rid = activeRunId; stopPoll(); running = false; activeRunId = ''; syncControls();
    if (rid) { try { await fetch(`/api/ai/runs/${encodeURIComponent(rid)}/cancel`, { method: 'POST' }); } catch {} }
    if (!silent) { toast?.('已停止当前分析'); renderBody(); }
  }
  function renderBody() {
    if (!els) return;
    const hostLabel = metaState.activeHost?.label || '';
    const deck = curCards.length ? `<div class="aid-deck">${curCards.map((c) => `<div class="aid-sc"><div class="aid-sc-hd"><span class="aid-sc-t"><span class="aid-tier">${esc(c.tier || 'T1')}</span>${esc(c.title || '')}</span><span class="aid-sc-b${['up', 'down', 'warn', 'accent'].includes(c.tone) ? ` is-${c.tone}` : ''}">${esc(c.badge || '')}</span></div><div class="aid-sc-ln">${esc(c.summary_line || '')}</div></div>`).join('')}</div>` : '';
    const chips = curEntities.length ? `<div class="aid-chips">${curEntities.map((e) => `<button type="button" class="aid-stk" data-open-kline="${esc(e.code)}" data-open-name="${esc(e.name || e.code)}">${esc(e.name || e.code)}</button>`).join('')}</div>` : '';
    const ops = hasTier1() ? `<button type="button" class="aid-btn is-primary" data-aid="run-fast"${running ? ' disabled' : ''}>⚡ 闪电直答</button><button type="button" class="aid-btn" data-aid="run-host"${running ? ' disabled' : ''} title="走多轮工单沙箱深度查库">🔬 工单深挖（${esc(hostLabel)}）</button>` : '<button type="button" class="aid-btn is-primary" data-aid="settings">⚙ 选定宿主</button>';
    const snapCard = (curPromptText || curCards.length) ? `<div class="aid-snap-card">${deck}<div class="aid-snap-ops">${ops}</div>${chips}${curSnapshot ? `<details class="aid-snap-fold"><summary>查看原始信号卡文本（${curSnapshot.length} 字）</summary><pre class="aid-snap-pre">${esc(curSnapshot)}</pre></details>` : ''}</div>` : '';
    const turnHtml = turns.map((t) => {
      if (t.role === 'user') return `<div class="aid-msg is-user">${esc(t.text)}</div>`;
      if (t.err) return `<div class="aid-msg is-err"><div>${esc(t.err)}</div><div class="aid-err-ops"><button type="button" class="aid-btn" data-aid="copy-prompt">📋 复制含数据提示词</button><button type="button" class="aid-btn" data-aid="settings">⚙ 宿主设置</button></div></div>`;
      return `<div class="aid-msg is-ai">${t.text ? renderSafeMarkdown(t.text, curEntities) : `<div class="aid-status">${esc(t.status || '⚡ 正在连接宿主流式快车道…')}</div>`}${t.doneMeta ? `<div class="aid-status">${esc(t.doneMeta)}</div>` : ''}</div>`;
    }).join('');
    els.body.innerHTML = snapCard + (turnHtml || '<div class="aid-status">7 张确定性信号卡已就绪：可一键复制提示词粘贴至外部 AI，或选定 Tier 1 宿主开启秒级流式直答。</div>');
    els.body.scrollTop = els.body.scrollHeight;
  }

  const schedulePaint = () => { if (!rafId) rafId = requestAnimationFrame(() => { rafId = 0; renderBody(); }); };
  function renderPills() {
    if (!els || !curReq) return;
    const list = metaState.prompts.filter((p) => p.scope === curReq.scope);
    const ordered = curReq.scope === 'stock' && getMenuMeta().isHolding(curReq.code) ? list.slice().sort((a, b) => (b.requires_holding ? 1 : 0) - (a.requires_holding ? 1 : 0)) : list;
    els.pills.innerHTML = ordered.map((p) => `<button type="button" class="aid-pill${p.id === curReq.promptId ? ' is-on' : ''}" data-aid-prompt="${esc(p.id)}">${esc(p.title)}</button>`).join('');
  }
  const buildRequestBody = (userQuery) => ({
    scope: curReq.scope, prompt_id: curReq.promptId, code: curReq.code || '', name: curReq.name || '',
    uid: curReq.uid || '', fallback_title: curReq.fallbackTitle || '', fallback_text: curReq.fallbackText || '',
    user_query: userQuery || '', history: userQuery ? turns.filter((t) => !t.err && t.text).map((t) => ({ role: t.role, content: t.text })).slice(-6) : [],
  });

  async function runFastAsk(userQuery = '') {
    if (!curReq || !hasTier1() || running || root?.hidden) return;
    const reqBody = buildRequestBody(userQuery);
    stopPoll(); const tok = pollToken, ctrl = new AbortController(); fastAbort = ctrl; running = true; syncControls();
    if (userQuery) turns.push({ role: 'user', text: userQuery });
    const aiTurn = { role: 'assistant', text: '', err: '', status: `⚡ ${metaState.activeHost.label} 单轮闪电连接中…`, doneMeta: '' };
    turns.push(aiTurn); renderBody();
    let reader = null, gotDone = false;
    const handleBlk = (blk) => {
      const dataLn = blk.split(/\r?\n/).filter((l) => l.startsWith('data:')).map((l) => l.slice(5).trim()).join('\n'); if (!dataLn) return;
      let ev; try { ev = JSON.parse(dataLn); } catch { return; } if (tok !== pollToken) return;
      if (ev.type === 'cards' && Array.isArray(ev.cards) && ev.cards.length) { curCards = ev.cards; schedulePaint(); }
      else if (ev.type === 'status' && ev.text && !aiTurn.text) { aiTurn.status = ev.text; schedulePaint(); }
      else if (ev.type === 'delta' && ev.text) { aiTurn.text += ev.text; if (ev.first_token_ms && !aiTurn.doneMeta) aiTurn.doneMeta = `⚡ 首字 ${(ev.first_token_ms / 1000).toFixed(1)}s · 流式输出中…`; schedulePaint(); }
      else if (ev.type === 'error') { gotDone = true; aiTurn.err = ev.detail || '快车道调用失败'; }
      else if (ev.type === 'done') { gotDone = true; aiTurn.doneMeta = `⚡ ${ev.host_label || metaState.activeHost.label} · 首字 ${((ev.first_token_ms || 0) / 1000).toFixed(1)}s · 全文 ${((ev.elapsed_ms || 0) / 1000).toFixed(1)}s`; }
    };
    try {
      const res = await fetch('/api/ai/ask/fast', { method: 'POST', headers: { 'Content-Type': 'application/json', Accept: 'text/event-stream' }, body: JSON.stringify({ ...reqBody, requested_host: metaState.activeHost.id }), signal: ctrl.signal });
      if (!res.ok || !res.body) { const errDoc = await res.json().catch(() => ({})); throw new Error(errDoc.detail || `HTTP ${res.status}`); }
      reader = res.body.getReader(); const dec = new TextDecoder(); let buf = '';
      for (;;) {
        const { value, done } = await reader.read(); buf += done ? dec.decode() : dec.decode(value, { stream: true });
        const parts = buf.split(/\r?\n\r?\n/); buf = done ? '' : (parts.pop() || '');
        for (const p of parts) if (p.trim()) handleBlk(p.trim()); if (done) break;
      }
      if (!gotDone && tok === pollToken && !ctrl.signal.aborted) { if (aiTurn.text) aiTurn.doneMeta = '⚠ 流式连接提前中断（内容可能不完整）'; else aiTurn.err = '流式响应提前中断'; }
    } catch (e) { if (ctrl.signal.aborted || tok !== pollToken) return; aiTurn.err = `快车道异常：${e?.message || String(e)}`; }
    finally { try { reader?.cancel(); } catch {} if (tok === pollToken) { fastAbort = null; running = false; syncControls(); renderBody(); } }
  }

  async function loadSnapshot(userQuery = '', autoCopy = false, autoRun = true) {
    if (!curReq) return false;
    if (snapAbort) { try { snapAbort.abort(); } catch {} }
    const sCtrl = new AbortController(); snapAbort = sCtrl; const seq = ++askSeq;
    if (!metaState.loaded) await refreshMeta();
    try {
      const res = await fetch('/api/ai/ask/prompt', { method: 'POST', headers: { 'Content-Type': 'application/json', Accept: 'application/json' }, body: JSON.stringify(buildRequestBody(userQuery)), signal: sCtrl.signal });
      const data = await res.json(); if (seq !== askSeq || sCtrl.signal.aborted || root?.hidden) return false;
      if (!res.ok || !data || data.ok === false) { turns = [{ role: 'assistant', err: data?.detail || `HTTP ${res.status}` }]; renderBody(); return false; }
      curPromptText = String(data.prompt_text || ''); const m = data.meta || {};
      curCards = Array.isArray(m.cards) ? m.cards : []; curEntities = Array.isArray(m.entities) ? m.entities : []; curSnapshot = String(m.snapshot_preview || '');
      if (m.target_label && els) els.title.textContent = m.target_label;
      if (els) els.sub.textContent = `${m.prompt_title || '实时信号卡'} · ${curCards.length}卡/${m.context_chars || 0}字${hasTier1() ? ` · ${metaState.activeHost.label} 闪电就绪` : ' · 剪贴板零配置'}`;
      renderBody();
      if (autoCopy) toast?.((await copyText(curPromptText)) ? '✓ 已复制含实时信号卡的完整提示词' : '复制失败，请检查剪贴板权限');
      else if (autoRun && hasTier1() && !root?.hidden && curReq) runFastAsk(userQuery);
      return true;
    } catch (e) { if (sCtrl.signal.aborted || seq !== askSeq) return false; turns = [{ role: 'assistant', err: `组装快照失败：${e?.message || String(e)}` }]; renderBody(); return false; }
    finally { if (snapAbort === sCtrl) snapAbort = null; }
  }

  async function runTier1Ask(userQuery) {
    if (!curReq || !hasTier1() || running) return;
    const reqBody = buildRequestBody(userQuery);
    stopPoll(); const tok = pollToken, startedAt = Date.now(); running = true; syncControls();
    if (userQuery) turns.push({ role: 'user', text: userQuery });
    const aiTurn = { role: 'assistant', text: '', err: '', status: `🔬 正在派发深度工单至 ${metaState.activeHost.label}…`, doneMeta: '' };
    turns.push(aiTurn); renderBody();
    try {
      const res = await fetch('/api/ai/runs', { method: 'POST', headers: { 'Content-Type': 'application/json', Accept: 'application/json' }, body: JSON.stringify({ task_type: 'stock_deep', requested_host: metaState.activeHost.id, ask_payload: reqBody }) });
      const data = await res.json();
      if (tok !== pollToken) { if (data?.run_id) fetch(`/api/ai/runs/${encodeURIComponent(data.run_id)}/cancel`, { method: 'POST' }).catch(() => {}); return; }
      if (!res.ok || !data || data.ok === false) { aiTurn.err = data?.detail || data?.error || `HTTP ${res.status}`; running = false; syncControls(); return renderBody(); }
      activeRunId = data.run_id || '';
      const poll = async () => {
        if (!activeRunId || tok !== pollToken) return;
        try {
          const stDoc = await (await fetch(`/api/ai/runs/${encodeURIComponent(activeRunId)}`, { headers: { Accept: 'application/json' } })).json();
          if (tok !== pollToken || !activeRunId) return;
          const st = String(stDoc.status || '').toUpperCase();
          if (st === 'DONE' || st === 'COMMITTED') { aiTurn.text = String(stDoc.content || '已完成。'); aiTurn.doneMeta = `🔬 ${metaState.activeHost?.label || stDoc.host_id} · 工单深挖完成`; running = false; activeRunId = ''; syncControls(); return renderBody(); }
          if (['FAILED', 'CANCELLED', 'EXPIRED', 'CONFLICT'].includes(st)) { aiTurn.err = stDoc.error || `任务状态：${st}`; running = false; activeRunId = ''; syncControls(); return renderBody(); }
          aiTurn.status = `⏳ ${metaState.activeHost?.label || '宿主'} 正在工单查库深挖中（已 ${Math.max(1, Math.round((Date.now() - startedAt) / 1000))}s）…`; renderBody(); pollTimer = setTimeout(poll, 1200);
        } catch (e) { if (tok !== pollToken) return; aiTurn.err = `轮询失败：${e?.message || String(e)}`; running = false; activeRunId = ''; syncControls(); renderBody(); }
      };
      if (data.status === 'DONE' && data.content) { aiTurn.text = String(data.content); aiTurn.doneMeta = `${metaState.activeHost?.label || ''} · 完成`; running = false; activeRunId = ''; syncControls(); renderBody(); }
      else pollTimer = setTimeout(poll, 1200);
    } catch (e) { if (tok !== pollToken) return; aiTurn.err = `调用失败：${e?.message || String(e)}`; running = false; activeRunId = ''; syncControls(); renderBody(); }
  }

  function ensureDrawer() {
    if (root?.isConnected) return root;
    const node = Object.assign(document.createElement('aside'), { id: 'ai-ask-drawer', className: 'ai-ask-drawer', hidden: true });
    node.setAttribute('data-un', '1'); node.setAttribute('aria-label', 'AI 随手问');
    node.innerHTML = '<div class="aid-hd"><div class="aid-hd-l"><div class="aid-title" data-aid-el="title">✨ AI 随手问</div><div class="aid-sub" data-aid-el="sub">30ms 确定性信号卡 + 闪电直答</div></div><div class="aid-hd-ops"><button type="button" class="aid-btn" data-aid="copy-prompt" title="复制含实时数据的完整提示词">📋 提示词</button><button type="button" class="aid-btn is-danger" data-aid="stop" hidden>⏹ 停止</button><button type="button" class="aid-btn" data-aid="close" aria-label="关闭">✕</button></div></div><div class="aid-pills" data-aid-el="pills"></div><div class="aid-body" data-aid-el="body"></div><form class="aid-ft" data-aid-el="form"><input type="text" class="aid-inp" data-aid-el="inp" placeholder="输入追问（Tier 1 流式秒回 / 否则复制提示词）" autocomplete="off" /><button type="submit" class="aid-btn is-primary" data-aid-el="send">发送</button></form>';
    document.body.append(node);
    const q = (s) => node.querySelector(s);
    els = { title: q('[data-aid-el="title"]'), sub: q('[data-aid-el="sub"]'), pills: q('[data-aid-el="pills"]'), body: q('[data-aid-el="body"]'), form: q('[data-aid-el="form"]'), inp: q('[data-aid-el="inp"]'), btnSend: q('[data-aid-el="send"]'), btnStop: q('[data-aid="stop"]') };
    node.addEventListener('click', async (ev) => {
      const btn = ev.target?.closest?.('[data-aid], [data-aid-prompt]'); if (!btn) return;
      const pid = btn.getAttribute('data-aid-prompt');
      if (pid && curReq) { if (running || snapAbort) await cancelActiveRun(true); curReq = { ...curReq, promptId: pid }; turns = []; renderPills(); return loadSnapshot('', false, true); }
      const act = btn.getAttribute('data-aid');
      if (act === 'close') close(); else if (act === 'stop') await cancelActiveRun();
      else if (act === 'copy-prompt') toast?.((await copyText(curPromptText)) ? '✓ 已复制含面板实时快照的完整提示词' : '复制失败，请检查剪贴板权限');
      else if (act === 'run-fast') { turns = []; await runFastAsk(''); }
      else if (act === 'run-host') await runTier1Ask('');
      else if (act === 'settings') openSettings?.();
    });
    els.form.addEventListener('submit', async (ev) => {
      ev.preventDefault(); const query = String(els.inp.value || '').trim(); if (!query || running || !curReq) return;
      els.inp.value = ''; if (hasTier1()) await runFastAsk(query); else await loadSnapshot(query, true, false);
    });
    node.addEventListener('keydown', (ev) => { if (ev.key === 'Escape') { ev.stopPropagation(); running ? cancelActiveRun() : close(); } });
    return (root = node);
  }

  function ask(detail) {
    if (running || snapAbort) cancelActiveRun(true);
    const d = detail && typeof detail === 'object' ? detail : {}, scope = (d.scope === 'news' || d.scope === 'sector') ? d.scope : 'stock';
    const defPrompt = (metaState.prompts.find((p) => p.scope === scope && p.default) || FALLBACK_PROMPTS[0]).id;
    curReq = { scope, promptId: String(d.promptId || defPrompt), code: String(d.code || ''), name: String(d.name || ''), uid: String(d.uid || d.newsUid || ''), fallbackTitle: String(d.fallbackTitle || d.name || ''), fallbackText: String(d.fallbackText || '') };
    curCards = []; curEntities = []; curSnapshot = ''; curPromptText = ''; turns = []; ensureDrawer();
    root.hidden = false; document.documentElement.setAttribute('data-ai-dock', 'open');
    els.title.textContent = curReq.name || curReq.code || '✨ AI 随手问'; els.sub.textContent = '正在提取本地确定性信号卡…';
    renderPills(); loadSnapshot(String(d.userQuery || ''), false, d.autoRun !== false);
  }

  const onAskEv = (ev) => ask(ev?.detail), onRefresh = () => refreshMeta(), refreshEvs = ['panel:watchlist-updated', 'panel:real-ledger-updated', 'panel:ai-hosts-updated'];
  document.addEventListener('panel:ai-ask', onAskEv); refreshEvs.forEach((ev) => document.addEventListener(ev, onRefresh)); setTimeout(refreshMeta, 300);
  return { ask, close, getMenuMeta, refreshMeta, destroy() { close(); document.removeEventListener('panel:ai-ask', onAskEv); refreshEvs.forEach((ev) => document.removeEventListener(ev, onRefresh)); root?.remove(); root = els = null; } };
}
