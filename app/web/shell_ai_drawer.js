// 极简随手问 AI 右侧抽屉（25ms 确定性 7 张客观底牌完整铺开 + 零越权单次直问 + 工具心跳续期）
import { esc } from './shared/format.js';
import { copyText } from './shared/dom.js';

const QUICK_CHIPS = {
  stock: [
    { id: 'stock_holding', holdOnly: true, label: '🛡 持仓怎么应对', q: '结合我的持仓情况、当前盘面结构与基本面底色，给出客观的去留评估、关键观察价位与风险底线。' },
    { id: 'stock_quick', label: '⚡ 盘面博弈与关键位', q: '结合快照评判当前多空分歧、关键攻防位置与赔率性价比，指出最容易踩坑的盲点。' },
    { id: 'stock_fund', label: '📊 拆解基本面与财务', q: '拆解这家公司的主营业务护城河、最新财报质量（营收利润、现金流、资产负债与大股东动向）及估值性价比，并与当前股价位置交叉印证。' },
    { id: 'stock_risk', label: '🚨 排雷与潜在风险', q: '重点排查该标的在财务隐患、解禁减持、估值拥挤度、异动毒性或技术破位上的潜在风险点与规避条件。' },
  ],
  sector: [
    { id: 'sector_quick', label: '🧭 主线持续性与成色', q: '结合快照与产业逻辑，评估该板块主线持续性、资金真实度（含下跌日虚正换手排查）及退潮信号。' },
    { id: 'sector_leader', label: '🏆 龙头与中军梯队', q: '梳理该板块核心领涨龙头、容量中军与后排跟风的分化特征及当前参与性价比。' },
  ],
  news: [
    { id: 'news_impact', label: '⚡ 实质影响与持续性', q: '评估这条快讯的实质含金量与持续性（真催化还是情绪噪音）、关联标的受益或受损逻辑及后续盘面验证点。' },
    { id: 'news_chain', label: '🔗 受益链与预期差', q: '梳理这条快讯传导的产业链上下游受益与受损环节、市场当前预期差与后续跟踪指标。' },
  ],
};
const DEFAULT_OPEN_QUESTION = '请结合以上客观快照与你的分析体系，直接给出有增量的综合判断、关键观察位与风险提示。';
const code6Of = (raw) => (/(\d{6})/.exec(String(raw || '')) || [])[1] || '';
const stripInternalTags = (s) => String(s || '').replace(/<(?:mood|think)>[\s\S]*?(?:<\/(?:mood|think)>|$)/gi, '').trim();
const isTblSep = (s) => /^\|?[\s:-]+(?:\|[\s:-]+)+\|?$/.test(s);
const splitTblRow = (s) => s.replace(/^\||\|$/g, '').split('|').map((c) => c.trim());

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
export function renderSafeMarkdown(rawText, entities) {
  const lines = esc(stripInternalTags(rawText)).split(/\r?\n/), parts = [];
  let inList = false;
  const closeList = () => { if (inList) { parts.push('</ul>'); inList = false; } };
  const fmt = (s) => linkEntities(s.replace(/`([^`]+)`/g, '<code>$1</code>').replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>').replace(/\[([^\]]+)\]\((https?:\/\/[^)\s]+)\)/g, '<a href="$2" target="_blank" rel="noopener">$1</a>'), entities);
  for (let i = 0; i < lines.length; i += 1) {
    const t = lines[i].trim(); if (!t) { closeList(); continue; }
    if (t.includes('|') && i + 1 < lines.length && isTblSep(lines[i + 1].trim())) {
      closeList(); const hd = splitTblRow(t), rows = [];
      for (i += 2; i < lines.length && lines[i].trim().includes('|'); i += 1) rows.push(splitTblRow(lines[i].trim()));
      i -= 1;
      parts.push(`<div class="aid-tbl-wrap"><table class="aid-tbl"><thead><tr>${hd.map((c) => `<th>${fmt(c)}</th>`).join('')}</tr></thead><tbody>${rows.map((r) => `<tr>${r.map((c) => `<td>${fmt(c)}</td>`).join('')}</tr>`).join('')}</tbody></table></div>`);
      continue;
    }
    const hm = /^(#{1,4})\s+(.+)$/.exec(t), lm = !hm && /^(?:[-*•]|\d+[.)])\s+(.+)$/.exec(t);
    if (hm) { closeList(); const tag = hm[1].length <= 2 ? 'h3' : 'h4'; parts.push(`<${tag}>${fmt(hm[2])}</${tag}>`); }
    else if (lm) { if (!inList) { parts.push('<ul>'); inList = true; } parts.push(`<li>${fmt(lm[1])}</li>`); }
    else { closeList(); parts.push(`<p>${fmt(t)}</p>`); }
  }
  closeList(); return `<div class="aid-md">${parts.join('')}</div>`;
}

export function initShellAiDrawer({ openSettings, toast }) {
  const metaState = { prompts: [], holdings: new Set(), activeHost: null, loaded: false };
  let root = null, els = null, tickTimer = null, streamToken = 0, fastAbort = null, snapAbort = null, running = false;
  let curReq = null, curCards = [], curEntities = [], curSnapshot = '', curPromptText = '', curTurn = null, askSeq = 0, rafId = 0;

  async function refreshMeta() {
    try {
      const res = await fetch('/api/ai/ask/prompts', { headers: { Accept: 'application/json' }, cache: 'no-store' });
      const data = res.ok ? await res.json() : null; if (!data || data.ok === false) return;
      if (Array.isArray(data.prompts)) metaState.prompts = data.prompts;
      metaState.holdings = new Set((data.holding_codes || []).map(code6Of).filter(Boolean));
      metaState.activeHost = data.active_host || null; metaState.loaded = true; syncControls();
    } catch {}
  }
  const hasTier1 = () => !!(metaState.activeHost && Number(metaState.activeHost.tier) === 1 && metaState.activeHost.available);
  const hostName = () => metaState.activeHost?.label || 'AI';
  const getMenuMeta = () => ({ isHolding: (code) => { const c6 = code6Of(code); return !!c6 && metaState.holdings.has(c6); }, getPrompts: (scope) => metaState.prompts.filter((p) => p?.scope === (scope || 'stock')) });
  const stopAll = () => {
    streamToken += 1; askSeq += 1; if (tickTimer) { clearInterval(tickTimer); tickTimer = null; }
    for (const ab of [snapAbort, fastAbort]) { if (ab) { try { ab.abort(); } catch {} } } snapAbort = fastAbort = null;
  };
  const syncControls = () => {
    if (!els) return;
    els.btnStop.hidden = !running; els.btnSend.disabled = running; els.inp.disabled = running;
    els.btnSend.textContent = hasTier1() ? `✨ 问 ${hostName().replace(/^HANA\s*·\s*/, '')}` : '📋 复制提问';
    for (const b of els.qchips.querySelectorAll('button')) b.disabled = running;
  };
  const close = () => { stopAll(); running = false; syncControls(); if (root) root.hidden = true; document.documentElement.removeAttribute('data-ai-dock'); };
  const composePromptForCopy = (qOverride = '') => {
    const q = String(qOverride || els?.inp?.value || curTurn?.query || '').trim();
    if (!q || !curPromptText) return curPromptText;
    const idx = curPromptText.lastIndexOf('\n【问题】\n');
    return idx >= 0 ? `${curPromptText.slice(0, idx)}\n【问题】\n${q}` : `${curPromptText}\n\n【问题】\n${q}`;
  };

  function renderSnap() {
    if (!els) return;
    const deck = curCards.length ? `<div class="aid-deck">${curCards.map((c) => `<div class="aid-sc"><div class="aid-sc-hd"><span class="aid-sc-t"><span class="aid-tier">${esc(c.tier || 'T1')}</span>${esc(c.title || '')}</span><span class="aid-sc-b${['up', 'down', 'warn', 'accent'].includes(c.tone) ? ` is-${c.tone}` : ''}">${esc(c.badge || '')}</span></div><div class="aid-sc-ln">${esc(c.summary_line || '')}</div></div>`).join('')}</div>` : '';
    const chips = curEntities.length ? `<div class="aid-chips">${curEntities.map((e) => `<button type="button" class="aid-stk" data-open-kline="${esc(e.code)}" data-open-name="${esc(e.name || e.code)}">${esc(e.name || e.code)}</button>`).join('')}</div>` : '';
    els.snap.innerHTML = (curPromptText || curCards.length) ? `<div class="aid-snap-card">${deck}${chips}${curSnapshot ? `<details class="aid-snap-fold"><summary>查看原始快照文本（${curSnapshot.length} 字）</summary><pre class="aid-snap-pre">${esc(curSnapshot)}</pre></details>` : ''}</div>` : '';
    const scope = curReq?.scope || 'stock', isHold = scope === 'stock' && getMenuMeta().isHolding(curReq?.code);
    els.qchips.innerHTML = (QUICK_CHIPS[scope] || QUICK_CHIPS.stock).filter((x) => !x.holdOnly || isHold).map((x) => `<button type="button" class="aid-pill" data-aid-q="${esc(x.q)}"${running ? ' disabled' : ''}>${esc(x.label)}</button>`).join('');
    syncControls();
  }
  function renderAns() {
    if (!els) return;
    const nearBot = (els.body.scrollHeight - els.body.scrollTop - els.body.clientHeight) < 72;
    if (!curTurn) {
      els.ans.innerHTML = `<div class="aid-status">${hasTier1() ? `客观底牌已就绪：点上方问题或直接输入提问，由 ${esc(hostName())} 自由调用自身工具与体系解答（零格式束缚）。` : '客观底牌已就绪：点问题或右上角「📋 提示词」即可复制数据包到外部 AI。'}</div>`;
      return;
    }
    const qHead = curTurn.query ? `<div class="aid-qhead">💬 ${esc(curTurn.query)}</div>` : '';
    if (curTurn.err) {
      els.ans.innerHTML = `${qHead}<div class="aid-msg is-err"><div>${esc(curTurn.err)}</div><div class="aid-err-ops"><button type="button" class="aid-btn" data-aid="copy-prompt">📋 复制含数据提示词</button><button type="button" class="aid-btn" data-aid="settings">⚙ 宿主设置</button></div></div>`;
    } else {
      const cleanTxt = stripInternalTags(curTurn.text);
      const waitSec = curTurn.startedAt && !cleanTxt ? `（已 ${Math.max(1, Math.round((Date.now() - curTurn.startedAt) / 1000))}s）` : '';
      const bodyHtml = cleanTxt ? renderSafeMarkdown(cleanTxt, curEntities) : `<div class="aid-status">${esc(curTurn.status || `⚡ 正在连接 ${hostName()}…`)}${esc(waitSec)}</div>`;
      els.ans.innerHTML = `${qHead}<div class="aid-msg is-ai">${bodyHtml}${curTurn.doneMeta ? `<div class="aid-status">${esc(curTurn.doneMeta)}</div>` : ''}</div>`;
    }
    if (nearBot) els.body.scrollTop = els.body.scrollHeight;
  }

  const scheduleAnsPaint = () => { if (!rafId) rafId = requestAnimationFrame(() => { rafId = 0; renderAns(); }); };
  const buildReq = (userQuery = '') => ({ scope: curReq.scope, prompt_id: curReq.promptId, code: curReq.code || '', name: curReq.name || '', uid: curReq.uid || '', fallback_title: curReq.fallbackTitle || '', fallback_text: curReq.fallbackText || '', user_query: userQuery });

  async function runSingleAsk(rawQuery = '') {
    if (!curReq || root?.hidden) return;
    const query = String(rawQuery || '').trim() || DEFAULT_OPEN_QUESTION;
    if (!hasTier1()) { toast?.((await copyText(composePromptForCopy(query))) ? '✓ 已复制客观快照 + 提问，可直接粘贴给 AI' : '复制失败，请检查剪贴板权限'); return; }
    stopAll(); const tok = streamToken, ctrl = new AbortController(); fastAbort = ctrl; running = true;
    curTurn = { query, text: '', err: '', status: `⚡ 正在连接 ${hostName()}…`, doneMeta: '', startedAt: Date.now() };
    syncControls(); renderAns(); els.body.scrollTop = els.body.scrollHeight;
    tickTimer = setInterval(() => { if (running && curTurn && !stripInternalTags(curTurn.text)) renderAns(); }, 1000);
    let reader = null, gotDone = false;
    const normHostTxt = (s) => (metaState.activeHost?.id?.startsWith('hana::') ? String(s || '').replace(/HANA\s*·\s*[A-Za-z0-9_-]+/g, hostName()) : String(s || ''));
    const handleBlk = (blk) => {
      const dataLn = blk.split(/\r?\n/).filter((l) => l.startsWith('data:')).map((l) => l.slice(5).trim()).join('\n'); if (!dataLn) return;
      let ev; try { ev = JSON.parse(dataLn); } catch { return; } if (tok !== streamToken) return;
      if (ev.type === 'cards' && Array.isArray(ev.cards) && ev.cards.length) { curCards = ev.cards; renderSnap(); }
      else if (ev.type === 'status' && ev.text && !stripInternalTags(curTurn.text)) { curTurn.status = normHostTxt(ev.text); scheduleAnsPaint(); }
      else if (ev.type === 'delta' && ev.text) { curTurn.text += ev.text; if (ev.first_token_ms && !curTurn.doneMeta) curTurn.doneMeta = `⚡ 首字 ${(ev.first_token_ms / 1000).toFixed(1)}s · 流式生成中…`; scheduleAnsPaint(); }
      else if (ev.type === 'error') { gotDone = true; curTurn.err = ev.detail || '调用失败'; }
      else if (ev.type === 'done') { gotDone = true; curTurn.doneMeta = `⚡ ${hostName()} · 耗时 ${((ev.elapsed_ms || 0) / 1000).toFixed(1)}s${ev.tool_calls > 0 ? ` · 调用 ${ev.tool_calls} 步工具` : ''} · 多轮深聊请直接在宿主会话继续`; }
    };
    try {
      const res = await fetch('/api/ai/ask/fast', { method: 'POST', headers: { 'Content-Type': 'application/json', Accept: 'text/event-stream' }, body: JSON.stringify({ ...buildReq(query), requested_host: metaState.activeHost.id }), signal: ctrl.signal });
      if (!res.ok || !res.body) { const errDoc = await res.json().catch(() => ({})); throw new Error(errDoc.detail || `HTTP ${res.status}`); }
      reader = res.body.getReader(); const dec = new TextDecoder(); let buf = '';
      for (;;) {
        const { value, done } = await reader.read(); buf += done ? dec.decode() : dec.decode(value, { stream: true });
        const parts = buf.split(/\r?\n\r?\n/); buf = done ? '' : (parts.pop() || '');
        for (const p of parts) if (p.trim()) handleBlk(p.trim()); if (done) break;
      }
      if (!gotDone && tok === streamToken && !ctrl.signal.aborted) { if (curTurn.text) curTurn.doneMeta = '⚠ 流式连接提前中断（内容可能不完整）'; else curTurn.err = '流式响应提前中断'; }
    } catch (e) { if (ctrl.signal.aborted || tok !== streamToken) return; curTurn.err = `请求异常：${e?.message || String(e)}`; }
    finally { try { reader?.cancel(); } catch {} if (tok === streamToken) { if (tickTimer) { clearInterval(tickTimer); tickTimer = null; } fastAbort = null; running = false; syncControls(); renderAns(); } }
  }

  async function loadSnapshot(initialQuery = '', autoRun = false) {
    if (!curReq) return false;
    if (snapAbort) { try { snapAbort.abort(); } catch {} }
    const sCtrl = new AbortController(); snapAbort = sCtrl; const seq = ++askSeq;
    if (!metaState.loaded) await refreshMeta();
    try {
      const res = await fetch('/api/ai/ask/prompt', { method: 'POST', headers: { 'Content-Type': 'application/json', Accept: 'application/json' }, body: JSON.stringify(buildReq(initialQuery)), signal: sCtrl.signal });
      const data = await res.json(); if (seq !== askSeq || sCtrl.signal.aborted || root?.hidden) return false;
      if (!res.ok || !data || data.ok === false) { curTurn = { query: initialQuery, err: data?.detail || `HTTP ${res.status}` }; renderAns(); return false; }
      curPromptText = String(data.prompt_text || ''); const m = data.meta || {};
      curCards = Array.isArray(m.cards) ? m.cards : []; curEntities = Array.isArray(m.entities) ? m.entities : []; curSnapshot = String(m.snapshot_preview || '');
      if (m.target_label && els) els.title.textContent = m.target_label;
      if (els) els.sub.textContent = `${curCards.length}卡客观快照/${m.context_chars || 0}字 · ${hasTier1() ? `${hostName()} 就绪` : '剪贴板模式'}`;
      renderSnap(); renderAns();
      if ((autoRun || initialQuery) && hasTier1() && !root?.hidden) runSingleAsk(initialQuery);
      return true;
    } catch (e) { if (sCtrl.signal.aborted || seq !== askSeq) return false; curTurn = { query: initialQuery, err: `组装快照失败：${e?.message || String(e)}` }; renderAns(); return false; }
    finally { if (snapAbort === sCtrl) snapAbort = null; }
  }

  function ensureDrawer() {
    if (root?.isConnected) return root;
    const node = Object.assign(document.createElement('aside'), { id: 'ai-ask-drawer', className: 'ai-ask-drawer', hidden: true });
    node.setAttribute('data-un', '1'); node.setAttribute('aria-label', 'AI 随手问');
    node.innerHTML = '<div class="aid-hd"><div class="aid-hd-l"><div class="aid-title" data-aid-el="title">✨ AI 随手问</div><div class="aid-sub" data-aid-el="sub">本地前复权客观快照</div></div><div class="aid-hd-ops"><button type="button" class="aid-btn" data-aid="copy-prompt" title="复制含面板客观快照的完整提示词">📋 提示词</button><button type="button" class="aid-btn" data-aid="settings" title="切换 AI 协作宿主">⚙ 宿主</button><button type="button" class="aid-btn is-danger" data-aid="stop" hidden>⏹ 停止</button><button type="button" class="aid-btn" data-aid="close" aria-label="关闭">✕</button></div></div><div class="aid-body" data-aid-el="body"><div data-aid-el="snap"></div><div class="aid-ask-box"><div class="aid-qchips" data-aid-el="qchips"></div><form class="aid-ask-row" data-aid-el="form"><input type="text" class="aid-inp" data-aid-el="inp" placeholder="输入问题回车直问（留空点按钮 = 自由综合点评）" autocomplete="off" /><button type="submit" class="aid-btn is-primary" data-aid-el="send">✨ 提问</button></form></div><div data-aid-el="ans"></div></div>';
    document.body.append(node); const q = (s) => node.querySelector(s);
    els = { title: q('[data-aid-el="title"]'), sub: q('[data-aid-el="sub"]'), body: q('[data-aid-el="body"]'), snap: q('[data-aid-el="snap"]'), qchips: q('[data-aid-el="qchips"]'), form: q('[data-aid-el="form"]'), inp: q('[data-aid-el="inp"]'), btnSend: q('[data-aid-el="send"]'), ans: q('[data-aid-el="ans"]'), btnStop: q('[data-aid="stop"]') };
    node.addEventListener('click', async (ev) => {
      const qBtn = ev.target?.closest?.('[data-aid-q]'); if (qBtn && !running) return runSingleAsk(qBtn.getAttribute('data-aid-q') || '');
      const act = ev.target?.closest?.('[data-aid]')?.getAttribute('data-aid');
      if (act === 'close') close(); else if (act === 'settings') openSettings?.();
      else if (act === 'stop') { stopAll(); running = false; if (curTurn && !curTurn.text) curTurn = null; syncControls(); renderAns(); toast?.('已停止当前提问'); }
      else if (act === 'copy-prompt') toast?.((await copyText(composePromptForCopy())) ? '✓ 已复制含面板客观快照的提示词' : '复制失败，请检查剪贴板权限');
    });
    els.form.addEventListener('submit', async (ev) => { ev.preventDefault(); if (running || !curReq) return; const query = String(els.inp.value || '').trim(); els.inp.value = ''; await runSingleAsk(query); });
    node.addEventListener('keydown', (ev) => { if (ev.key === 'Escape') { ev.stopPropagation(); if (running) { stopAll(); running = false; syncControls(); renderAns(); } else close(); } });
    return (root = node);
  }

  function ask(detail) {
    stopAll(); running = false;
    const d = detail && typeof detail === 'object' ? detail : {}, scope = (d.scope === 'news' || d.scope === 'sector') ? d.scope : 'stock';
    curReq = { scope, promptId: String(d.promptId || (scope === 'news' ? 'news_impact' : (scope === 'sector' ? 'sector_quick' : 'stock_quick'))), code: String(d.code || ''), name: String(d.name || ''), uid: String(d.uid || d.newsUid || ''), fallbackTitle: String(d.fallbackTitle || d.name || ''), fallbackText: String(d.fallbackText || '') };
    curCards = []; curEntities = []; curSnapshot = ''; curPromptText = ''; curTurn = null; ensureDrawer();
    root.hidden = false; document.documentElement.setAttribute('data-ai-dock', 'open');
    els.title.textContent = curReq.name || curReq.code || '✨ AI 随手问'; els.sub.textContent = '正在提取本地前复权客观快照…';
    els.inp.value = ''; renderSnap(); renderAns(); loadSnapshot(String(d.userQuery || ''), d.autoRun === true);
  }

  const onAskEv = (ev) => ask(ev?.detail), onRefresh = () => refreshMeta(), refreshEvs = ['panel:watchlist-updated', 'panel:real-ledger-updated', 'panel:ai-hosts-updated'];
  document.addEventListener('panel:ai-ask', onAskEv); refreshEvs.forEach((ev) => document.addEventListener(ev, onRefresh)); setTimeout(refreshMeta, 300);
  return { ask, close, getMenuMeta, refreshMeta, destroy() { close(); document.removeEventListener('panel:ai-ask', onAskEv); refreshEvs.forEach((ev) => document.removeEventListener(ev, onRefresh)); root?.remove(); root = els = null; } };
}
