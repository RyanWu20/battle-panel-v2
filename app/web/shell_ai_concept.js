// 面板 v2 壳 · 概念追踪 AI 更新工坊弹窗（免 API Key · 复用 /api/ai/hosts & /api/ai/runs · 100% 语义变量）
import { esc } from './shared/format.js';
import { copyText } from './shared/dom.js';
import { hostStatusMeta } from './shell_ai_settings.js';

const TIMEOUT_FAST_MS = 15000;
const POLL_TIER1_MS = 1500, POLL_TIER2_MS = 1000;

async function reqJson(method, url, body, { timeoutMs = TIMEOUT_FAST_MS, signal } = {}) {
  const ctrl = new AbortController();
  let timedOut = false, extAborted = false;
  const onExtAbort = () => { extAborted = true; ctrl.abort(); };
  if (signal) {
    if (signal.aborted) throw Object.assign(new Error('请求已取消'), { aborted: true });
    signal.addEventListener('abort', onExtAbort, { once: true });
  }
  const timer = timeoutMs > 0 ? setTimeout(() => { timedOut = true; ctrl.abort(); }, timeoutMs) : null;
  const hasBody = method === 'POST' || method === 'PUT' || method === 'PATCH';
  const opts = hasBody
    ? { method, headers: { Accept: 'application/json', 'Content-Type': 'application/json' }, body: JSON.stringify(body || {}), signal: ctrl.signal }
    : { method, headers: { Accept: 'application/json' }, signal: ctrl.signal };
  try {
    const res = await fetch(url, opts), txt = await res.text();
    let data = null, isJson = false;
    try { data = txt ? JSON.parse(txt) : null; isJson = data !== null && typeof data === 'object'; } catch {}
    if (!isJson) throw Object.assign(new Error(txt || `HTTP ${res.status}`), { status: res.status });
    if (!res.ok || data.ok === false) throw Object.assign(new Error(data.detail || data.error || data.reason || `HTTP ${res.status}`), { status: res.status, payload: data });
    return data;
  } catch (e) {
    if (extAborted) throw Object.assign(new Error('请求已取消'), { aborted: true });
    if (timedOut || e?.name === 'AbortError') throw Object.assign(new Error(`请求超时（>${Math.round(timeoutMs / 1000)}s）`), { timeout: true });
    throw e;
  } finally { if (timer) clearTimeout(timer); signal?.removeEventListener('abort', onExtAbort); }
}

export function initShellAiConcept({ openHostSettings, doRestart, toast }) {
  let hostsSnap = { hosts: [], ui_hosts: [], by_id: {}, active_host_id: 'clipboard::web_default', preferred_host: '', recommended_host: 'clipboard::web_default' };
  let modal = null, bundle = null, loadState = 'idle', loadError = null, activeTab = 'workshop';
  let mode = 'master', conceptName = '', extraNote = '', forceOverwrite = false, busyDispatch = false;
  let selectedHostId = '', activeRun = null, statusMsg = '', statusKind = '', pasteOpen = false, pasteDraft = '';
  let openSeq = 0, loadAbortCtrl = null, pollTimer = null, pollToken = 0;

  const say = (m) => toast?.(m);
  const stopPoll = () => { pollToken += 1; if (pollTimer) { clearTimeout(pollTimer); pollTimer = null; } };
  const isHostAllowed = (h) => !!h && (mode === 'card' || Number(h.tier || 3) <= 2);
  const rosterHosts = () => (Array.isArray(hostsSnap.ui_hosts) && hostsSnap.ui_hosts.length ? hostsSnap.ui_hosts : (Array.isArray(hostsSnap.hosts) ? hostsSnap.hosts : []));
  const curHostObj = () => {
    const hosts = rosterHosts();
    const hit = hosts.find((h) => h.id === selectedHostId && h.available && isHostAllowed(h));
    if (hit) return hit;
    return hosts.find((h) => h.available && isHostAllowed(h)) || hosts.find((h) => isHostAllowed(h)) || null;
  };
  const emitConceptUpdated = (res) => {
    try { document.dispatchEvent(new CustomEvent('panel:concept-updated', { detail: res })); } catch {}
  };

  const renderHostBar = () => {
    const hosts = rosterHosts();
    if (!hosts.length) return '';
    const cur = curHostObj();
    if (cur && cur.id !== selectedHostId) selectedHostId = cur.id;
    const pills = hosts.map((h) => {
      const m = hostStatusMeta(h), allowed = isHostAllowed(h), canUse = h.available && allowed, on = cur && h.id === cur.id;
      const tip = !allowed ? '（全量总表需本地文件权限 Tier 1/2；单卡模式可用网页端）' : '';
      return `<button type="button" class="air-seg-b${on ? ' active' : ''}${canUse ? '' : ' is-off'}" data-aic-host="${esc(h.id)}" aria-pressed="${!!on}" title="${esc(h.label + tip)}"${canUse ? '' : ' disabled'}>${esc(m.dot)} ${esc(h.label)}</button>`;
    }).join('');
    return `<div class="air-hostbar"><div class="air-seg" role="group" aria-label="选择概念追踪宿主">${pills}</div><button type="button" class="air-link" data-aic="open-settings">⚙ 宿主设置</button></div>`;
  };

  const renderModeBar = () => {
    const opts = ((bundle && bundle.concepts_list) || []).map((c) =>
      `<option value="${esc(c.slug)}"${c.slug === conceptName ? ' selected' : ''}>${esc(c.name)}（${esc(c.stage)}）</option>`
    ).join('');
    const cardPicker = mode === 'card'
      ? `<div class="air-ops" style="margin-top:6px"><select id="aic-card-sel" class="air-inp" style="max-width:260px">${opts}<option value="__custom__"${!opts || !bundle?.concepts_list?.some((c) => c.slug === conceptName) ? ' selected' : ''}>+ 新建/手输概念目录名…</option></select><input type="text" id="aic-card-inp" class="air-inp" style="max-width:220px" value="${esc(conceptName)}" placeholder="概念目录名（禁斜杠）" /><button type="button" class="btn" data-aic="reload-bundle">↻ 载入该卡切片</button></div>`
      : '';
    return `<div class="air-hostbar"><div class="air-seg" role="group" aria-label="更新范围">`
      + `<button type="button" class="air-seg-b${mode === 'master' ? ' active' : ''}" data-aic-mode="master">📊 全量总表周更（Tier 1/2）</button>`
      + `<button type="button" class="air-seg-b${mode === 'card' ? ' active' : ''}" data-aic-mode="card">🗂 单概念概况卡（全宿主含网页端）</button>`
      + `</div></div>${cardPicker}`;
  };

  const renderConflictBanner = () => {
    if (!activeRun) return '';
    const st = String(activeRun.status || '').toUpperCase(), code = String(activeRun.error_code || '');
    if (st === 'CONFLICT' || code === 'CONTENT_SHRINK_GUARD') {
      return `<div class="air-warn"><div><b>⚠ ${esc(activeRun.error || '检测到并发乐观锁冲突或行数大幅缩减，已暂停覆盖')}</b></div>`
        + `<label class="air-chk"><input type="checkbox" id="aic-force"${forceOverwrite ? ' checked' : ''} /> 我已核对无误，确认强制覆盖并保存写前快照</label>`
        + `<div class="air-ops"><button type="button" class="btn danger" data-aic="force-commit"${forceOverwrite ? '' : ' disabled'}>↻ 确认覆盖落盘</button><button type="button" class="btn" data-aic="cancel-run">取消</button></div></div>`;
    }
    return '';
  };

  const renderWorkshop = () => {
    const host = curHostObj(), tier = Number(host?.tier || 3), hName = esc(host?.label || '未就绪宿主');
    const isActive = activeRun && ['RUNNING', 'WAITING_OUTPUT', 'WAITING_PASTE', 'CREATED'].includes(String(activeRun.status || '').toUpperCase());
    const targetDesc = mode === 'master' ? '夏天-activity/概念追踪/概念与催化总表.md' : `夏天-activity/概念追踪/${bundle.concept_name || conceptName}/概况.md`;
    const extraBox = `<label class="air-lbl" for="aic-extra">补充线索或核销指示（可选）：</label><input type="text" id="aic-extra" class="air-inp" value="${esc(extraNote)}" placeholder="例如：重点核销某龙头最新公告证伪，或登记新题材进观察池…" />`;
    let actionBlock = '';

    if (!host || !host.available) {
      actionBlock = `<div class="air-warn">当前所选模式下暂无在线本地宿主（Tier 1/2）。可点下方一键复制完整提示词手动执行，或切换至「单概念概况卡」使用网页端闭环。</div>`
        + `<div class="air-ops"><button type="button" class="btn primary" data-aic="copy-standalone">📋 复制完整提示词（含契约+简报包）</button></div>`;
    } else if (tier === 1) {
      actionBlock = `<div class="air-ops"><button type="button" class="btn primary" data-aic="dispatch"${busyDispatch || isActive ? ' disabled' : ''}>${isActive ? `⏳ ${hName} 正在后台执行…` : `✨ 通过 ${hName} 后台更新并校验落盘`}</button>`
        + `${isActive ? '<button type="button" class="btn danger" data-aic="cancel-run">⏹ 取消工单</button>' : ''}`
        + `<button type="button" class="btn" data-aic="copy-standalone">📋 复制独立提示词</button></div>`;
    } else if (tier === 2) {
      const watchCmd = activeRun?.watch_command || '';
      actionBlock = `<div class="air-hint">半自动本地闭环：生成沙箱工单并复制 3 行指令，面板每秒轮询 <code>output/draft.md</code>，四表校验通过即原子替换并刷新概念页。</div>`
        + `<div class="air-ops"><button type="button" class="btn primary" data-aic="dispatch"${busyDispatch ? ' disabled' : ''}>📋 创建工单并复制 3 行指令（自动监听）</button>`
        + `${watchCmd ? '<button type="button" class="btn" data-aic="copy-watch">↻ 重复制指令</button>' : ''}`
        + `${isActive ? '<button type="button" class="btn danger" data-aic="cancel-run">⏹ 停止监听</button>' : ''}</div>`
        + `${watchCmd ? `<pre class="air-pre">${esc(watchCmd)}</pre>` : ''}`;
    } else {
      const hasCb = Boolean(activeRun?.clipboard_prompt) || activeRun?.status === 'WAITING_PASTE';
      const pasteBox = pasteOpen ? `<div class="air-paste-box"><label class="air-lbl" for="aic-paste-in">粘贴网页端完整回复（含首尾 BP-RUN 信封）：</label><textarea id="aic-paste-in" class="rl-ta" rows="5" placeholder="Ctrl+V 粘贴完整回复…">${esc(pasteDraft)}</textarea><div class="air-ops"><button type="button" class="btn primary" data-aic="submit-paste">✓ 校验信封与章节并落盘</button><button type="button" class="btn" data-aic="toggle-paste">收起</button></div></div>` : '';
      actionBlock = `<div class="air-hint">剪贴板闭环（单概念卡）：内置前复权量化切片与防串台 <code>BP-RUN</code> 信封，生成后一键粘贴即完成溯源校验与原子落盘。</div>`
        + `<div class="air-ops"><button type="button" class="btn primary" data-aic="dispatch"${busyDispatch ? ' disabled' : ''}>📋 生成并复制完整提示词（含 BP-RUN 信封）</button>`
        + `${hasCb ? '<button type="button" class="btn" data-aic="copy-clip">↻ 重复制提示词</button>' : ''}</div>`
        + `<div class="air-paste-bar"><span>📥 已复制网页端回复？</span><div class="air-ops"><button type="button" class="btn primary" data-aic="paste-commit"${!hasCb ? ' disabled' : ''}>📥 一键读取剪贴板提交</button><button type="button" class="btn" data-aic="toggle-paste"${!hasCb ? ' disabled' : ''}>手动粘贴框</button></div></div>${pasteBox}`;
    }

    return `<div class="air-pane">${renderModeBar()}${renderHostBar()}`
      + `<div class="air-hint">目标产物：<code>${esc(targetDesc)}</code>（自动保存写前快照，支持乐观锁与一键回滚）。</div>`
      + `${renderConflictBanner()}${extraBox}${actionBlock}`
      + `<div class="msg${statusKind === 'err' ? ' err' : (statusKind === 'ok' ? ' ok' : '')}" aria-live="polite">${esc(statusMsg)}</div>`
      + `<details class="air-fold"><summary>预览本次自动注入的确定性预处理简报（${bundle.digest_bytes || 0} 字节 ≤ 15KB）</summary><pre class="air-pre">${esc(bundle.data_digest || '')}</pre></details></div>`;
  };

  const paintModal = () => {
    if (!modal) return;
    const sub = modal.querySelector('#aic-sub'), meta = modal.querySelector('#aic-meta'), bd = modal.querySelector('#aic-bd');
    modal.querySelectorAll('.air-tab').forEach((t) => { const on = t.getAttribute('data-aictab') === activeTab; t.classList.toggle('active', on); t.setAttribute('aria-selected', String(on)); });
    if (loadState === 'error') {
      if (sub) sub.textContent = '加载概念追踪预处理包失败';
      if (meta) meta.innerHTML = '';
      if (bd) bd.innerHTML = `<div class="air-pane"><div class="air-warn"><b>读取概念追踪数据包失败</b><div class="air-err-desc">${esc(loadError?.message || String(loadError || '未知错误'))}</div></div><div class="air-ops"><button type="button" class="btn primary" data-aic="reload-bundle">↻ 重试</button>${typeof doRestart === 'function' ? '<button type="button" class="btn" data-aic="restart">⚡ 一键重启面板</button>' : ''}</div></div>`;
      return;
    }
    if (loadState !== 'ready' || !bundle) {
      if (sub) sub.textContent = '正在执行只读确定性预处理与跨源对齐校验…';
      if (meta) meta.innerHTML = '';
      if (bd) bd.innerHTML = '<div class="air-empty">正在读取概念追踪前复权量化简报与宿主状态…</div>';
      return;
    }
    const ps = bundle.prep_summary || {}, host = curHostObj(), hm = hostStatusMeta(host);
    if (sub) sub.textContent = `数据日 ${bundle.date}（${bundle.weekday || ''}）· 前复权 qfq + 880008 价格基准 · 免 API Key`;
    if (meta) meta.innerHTML = `<div class="air-chip"><b>活跃概念</b> ${ps.active_count || 0} 条</div><div class="air-chip"><b>去重标的</b> ${ps.unique_stocks || 0}/${ps.raw_slots || 0} 只（破线 ${ps.dedup_broken || 0} · 陈旧 ${ps.dedup_stale || 0}）</div><div class="air-chip air-chip-api${hm.cls === 'is-ok' ? ' is-ok' : ''}">${esc(hm.dot)} ${esc(host?.label || '无可用本地宿主')}</div>`;
    if (!bd) return;
    if (activeTab === 'workshop') bd.innerHTML = renderWorkshop();
    else bd.innerHTML = `<div class="air-pane"><div class="air-hint">${esc(bundle.skill_install_prompt || '')}</div><div class="air-ops"><button type="button" class="btn primary" data-aic="copy-contract">📄 复制概念追踪权威契约全文</button></div><pre class="air-pre">${esc(bundle.skill_contract_md || '')}</pre></div>`;
  };

  const handleTerminal = (res) => {
    stopPoll(); activeRun = res;
    const st = String(res.status || '').toUpperCase();
    if (st === 'COMMITTED') {
      forceOverwrite = false; statusKind = 'ok';
      statusMsg = `✓ 已通过四表/章节闸门校验并原子落盘（快照 ${res.snapshot_id || '已保存'}）`;
      say(statusMsg); emitConceptUpdated(res);
    } else if (st === 'CONFLICT' || res.error_code === 'CONTENT_SHRINK_GUARD') {
      statusKind = 'err'; statusMsg = res.error || '触发乐观锁或行数缩减熔断，请核对后确认';
    } else if (st === 'CANCELLED') {
      statusKind = ''; statusMsg = '已取消当前工单并释放槽位';
    } else {
      statusKind = 'err'; statusMsg = `✗ ${res.error || '执行未通过校验'}${res.error_detail ? `（${res.error_detail}）` : ''}`;
    }
    paintModal();
  };

  const schedulePoll = (runId, delayMs) => {
    stopPoll();
    const tok = pollToken;
    const alive = () => tok === pollToken && modal && !modal.hidden && activeRun && activeRun.run_id === runId;
    pollTimer = setTimeout(async () => {
      if (!alive()) return;
      try {
        const res = await reqJson('GET', `/api/ai/runs/${encodeURIComponent(runId)}`);
        if (!alive()) return;
        activeRun = res;
        const st = String(res.status || '').toUpperCase();
        if (['COMMITTED', 'DONE', 'FAILED', 'CANCELLED', 'CONFLICT', 'EXPIRED'].includes(st)) return handleTerminal(res);
        statusMsg = st === 'WAITING_OUTPUT' ? '⏳ 正在监听 output/draft.md 落盘（1s 级轮询）…' : `⏳ 正在等待 ${curHostObj()?.label || '宿主'} 写入产物…`;
        paintModal(); schedulePoll(runId, delayMs);
      } catch (e) {
        if (!alive()) return;
        statusKind = 'err'; statusMsg = `⚠ 轮询异常：${e?.message || String(e)}`;
        paintModal(); schedulePoll(runId, Math.max(delayMs, 2000));
      }
    }, delayMs);
  };

  const runDispatch = async () => {
    if (busyDispatch || !bundle) return;
    const host = curHostObj();
    if (!host || !host.available) return say('请先选择可用宿主或复制独立提示词');
    if (mode === 'card' && !String(conceptName || bundle.concept_name || '').trim()) return say('请输入概念目录名');
    busyDispatch = true; statusKind = ''; statusMsg = `⏳ 正在向 ${host.label} 创建概念追踪工单…`; paintModal();
    try {
      const res = await reqJson('POST', '/api/ai/runs', {
        task_type: mode === 'card' ? 'concept_card' : 'concept_master',
        requested_host: host.id, date: bundle.date,
        concept_name: mode === 'card' ? String(conceptName || bundle.concept_name).trim() : '',
        extra_note: String(extraNote || '').trim(), force_overwrite: !!forceOverwrite,
      });
      activeRun = res;
      if (res.status === 'WAITING_OUTPUT') {
        const copied = await copyText(res.watch_command || '');
        statusKind = 'ok'; statusMsg = copied ? '✓ 已复制 3 行工单指令并开启 1s 落盘监听' : '✓ 工单已创建，请手动复制下方指令';
        say(statusMsg); schedulePoll(res.run_id, POLL_TIER2_MS);
      } else if (res.status === 'WAITING_PASTE') {
        const copied = await copyText(res.clipboard_prompt || '');
        statusKind = 'ok'; statusMsg = copied ? '✓ 已复制含 BP-RUN 信封提示词，生成后点下方粘贴上屏' : '✓ 提示词已就绪，请复制后回填';
        say(statusMsg);
      } else if (res.status === 'RUNNING') {
        statusMsg = `⏳ 已派发至 ${host.label}（工单 ${res.run_id}），正在轮询结果…`;
        schedulePoll(res.run_id, POLL_TIER1_MS);
      } else handleTerminal(res);
    } catch (e) {
      statusKind = 'err'; statusMsg = `✗ 派发失败：${e?.message || String(e)}`;
    } finally { busyDispatch = false; paintModal(); }
  };

  const runCommit = async (text, force = false) => {
    if (!activeRun?.run_id) return;
    statusKind = ''; statusMsg = '⏳ 正在执行四表/溯源闸门校验并原子落盘…'; paintModal();
    try {
      const payload = { force_overwrite: !!force };
      if (text !== null && text !== undefined) payload.pasted_text = String(text);
      const res = await reqJson('POST', `/api/ai/runs/${encodeURIComponent(activeRun.run_id)}/commit`, payload);
      pasteOpen = false; pasteDraft = ''; handleTerminal(res);
    } catch (e) {
      if (e?.payload?.error_code === 'CONTENT_SHRINK_GUARD' || e?.payload?.status === 'CONFLICT') {
        activeRun = { ...activeRun, status: 'CONFLICT', error_code: e.payload.error_code, error: e.message };
      }
      statusKind = 'err'; statusMsg = `✗ 校验拦截：${e?.message || String(e)}`; paintModal();
    }
  };

  const loadBundle = async () => {
    try { loadAbortCtrl?.abort(); } catch {}
    loadAbortCtrl = new AbortController();
    const { signal } = loadAbortCtrl, seq = ++openSeq;
    loadState = 'loading'; loadError = null; paintModal();
    const qs = new URLSearchParams({ mode });
    if (mode === 'card' && conceptName) qs.set('concept_name', conceptName);
    const [hRes, pRes] = await Promise.allSettled([
      reqJson('GET', '/api/ai/hosts', null, { signal }),
      reqJson('GET', `/api/ai/concept/prompt?${qs.toString()}`, null, { signal }),
    ]);
    if (seq !== openSeq || signal.aborted) return;
    if (hRes.status === 'fulfilled') {
      hostsSnap = hRes.value;
      if (!selectedHostId) selectedHostId = hostsSnap.preferred_host || hostsSnap.active_host_id || hostsSnap.recommended_host || 'clipboard::web_default';
    }
    if (pRes.status === 'fulfilled') {
      bundle = pRes.value;
      if (mode === 'card' && !conceptName && bundle.concept_name) conceptName = bundle.concept_name;
      loadState = 'ready'; loadError = null;
    } else {
      bundle = null; loadState = 'error'; loadError = pRes.reason || new Error('读取失败');
    }
    paintModal();
  };

  const closeModal = () => { stopPoll(); try { loadAbortCtrl?.abort(); } catch {} loadAbortCtrl = null; if (modal) modal.hidden = true; };

  const ensureModal = () => {
    if (modal) return modal;
    const el = Object.assign(document.createElement('div'), { id: 'ai-concept-modal', className: 'air-mask', hidden: true });
    el.innerHTML = '<div class="air-dlg" role="dialog" aria-modal="true" aria-label="AI 概念追踪更新工坊"><div class="air-hd"><div class="air-hd-l"><span class="air-title">✨ 概念追踪 AI 更新工坊（免 API Key）</span><span class="air-sub" id="aic-sub">正在读取确定性预处理简报…</span></div><button type="button" class="air-x" data-aic="close" aria-label="关闭">✕</button></div><div class="air-meta" id="aic-meta"></div><div class="air-tabs" role="tablist"><button type="button" class="air-tab" data-aictab="workshop" role="tab">✨ 概念更新工坊</button><button type="button" class="air-tab" data-aictab="skill" role="tab">🧩 内置权威契约（concept-tracker）</button></div><div class="air-bd" id="aic-bd"></div></div>';
    document.body.append(el);
    el.addEventListener('input', (ev) => {
      if (ev.target?.id === 'aic-extra') extraNote = ev.target.value;
      else if (ev.target?.id === 'aic-paste-in') pasteDraft = ev.target.value;
      else if (ev.target?.id === 'aic-card-inp') conceptName = ev.target.value.trim();
    });
    el.addEventListener('change', (ev) => {
      if (ev.target?.id === 'aic-force') { forceOverwrite = !!ev.target.checked; paintModal(); }
      else if (ev.target?.id === 'aic-card-sel' && ev.target.value !== '__custom__') { conceptName = ev.target.value; loadBundle(); }
    });
    el.addEventListener('click', async (ev) => {
      if (ev.target === el) return closeModal();
      const btn = ev.target?.closest?.('[data-aic], [data-aictab], [data-aic-host], [data-aic-mode]');
      if (!btn) return;
      if (btn.hasAttribute('data-aictab')) { activeTab = btn.getAttribute('data-aictab') || 'workshop'; return paintModal(); }
      if (btn.hasAttribute('data-aic-host')) { if (!btn.disabled) { selectedHostId = btn.getAttribute('data-aic-host') || selectedHostId; paintModal(); } return; }
      if (btn.hasAttribute('data-aic-mode')) {
        const nextM = btn.getAttribute('data-aic-mode') === 'card' ? 'card' : 'master';
        if (nextM !== mode) { mode = nextM; activeRun = null; statusMsg = ''; loadBundle(); }
        return;
      }
      const act = btn.getAttribute('data-aic');
      if (act === 'close') closeModal();
      else if (act === 'open-settings') { closeModal(); openHostSettings?.(); }
      else if (act === 'reload-bundle') await loadBundle();
      else if (act === 'restart') { closeModal(); doRestart?.(); }
      else if (act === 'dispatch') await runDispatch();
      else if (act === 'cancel-run' && activeRun?.run_id) { stopPoll(); handleTerminal(await reqJson('POST', `/api/ai/runs/${encodeURIComponent(activeRun.run_id)}/cancel`, {})); }
      else if (act === 'force-commit') await runCommit(null, true);
      else if (act === 'toggle-paste') { pasteOpen = !pasteOpen; paintModal(); }
      else if (act === 'submit-paste') await runCommit(pasteDraft, forceOverwrite);
      else if (act === 'paste-commit') {
        try { const t = await navigator.clipboard?.readText?.(); if (t && t.trim()) return runCommit(t, forceOverwrite); } catch {}
        pasteOpen = true; statusMsg = '请在下方文本框 Ctrl+V 粘贴完整回复后点击提交'; paintModal();
      }
      else if (act === 'copy-standalone') say((await copyText(bundle?.standalone_prompt || '')) ? '✓ 已复制完整概念追踪提示词' : '✗ 复制失败');
      else if (act === 'copy-contract') say((await copyText(bundle?.skill_contract_md || '')) ? '✓ 已复制概念追踪权威契约全文' : '✗ 复制失败');
      else if (act === 'copy-watch') say((await copyText(activeRun?.watch_command || '')) ? '✓ 已重新复制 3 行工单指令' : '✗ 复制失败');
      else if (act === 'copy-clip') say((await copyText(activeRun?.clipboard_prompt || '')) ? '✓ 已重新复制含信封提示词' : '✗ 复制失败');
    });
    return (modal = el);
  };

  const openModal = (detail) => {
    ensureModal();
    mode = detail?.mode === 'card' ? 'card' : 'master';
    if (detail?.conceptName) conceptName = String(detail.conceptName).trim();
    activeTab = detail?.tab === 'skill' ? 'skill' : 'workshop';
    forceOverwrite = false; statusMsg = ''; statusKind = ''; pasteOpen = false;
    modal.hidden = false;
    loadBundle();
  };

  const onOpen = (ev) => openModal(ev?.detail);
  const onKey = (ev) => { if (ev.key === 'Escape' && modal && !modal.hidden) closeModal(); };
  document.addEventListener('panel:open-ai-concept', onOpen);
  document.addEventListener('keydown', onKey);
  return {
    openModal, closeModal,
    destroy() { closeModal(); document.removeEventListener('panel:open-ai-concept', onOpen); document.removeEventListener('keydown', onKey); modal?.remove(); modal = null; },
  };
}
