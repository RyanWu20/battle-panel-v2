// app/plugins/agent_arena/frontend/note_bar.js · 单槽盘中顺路「💌 捎句话」输入舱（剥离 <form> 禁历史白框、IME 保护、轮询零清字与按席位草稿隔离）
import { esc } from '../../../web/shared/format.js';

export const ACTIVE_PENDING_STATUSES = new Set(['PENDING', 'CLAIMED']);

export function isPendingNoteActive(note) {
  if (!note || typeof note !== 'object') return false;
  const st = String(note.status || '').trim().toUpperCase();
  return ACTIVE_PENDING_STATUSES.has(st) && Boolean(String(note.text || '').trim());
}

export function resolveActivePendingNote(state, hw) {
  const cand = hw?.pending_note !== undefined ? hw.pending_note : state?.pending_note;
  return isPendingNoteActive(cand) ? cand : null;
}

export function renderPendingNoteMeta(state, hw) {
  const seat = state?.seat;
  if (!seat) return '';
  const note = resolveActivePendingNote(state, hw);
  const hhmm = String(note?.created_at || '').slice(11, 16) || '刚刚';
  const pillHtml = note
    ? `<div class="aa-note-pill" data-aa-pending-note><span class="aa-note-pill-txt">💌 待捎带：${esc(note.text)}<span class="aa-sub aa-mono">（${esc(hhmm)}）</span></span><button type="button" class="aa-btn mini" data-aa-act="revoke-note">撤回</button></div>`
    : '';
  const pausedHtml = seat.status === 'PAUSED'
    ? '<div class="aa-note-paused-hint" data-aa-note-paused>当前休战省流中，恢复参战后随下次自然唤醒带到</div>'
    : '';
  return `${pillHtml}${pausedHtml}`;
}

export function renderNoteBar(state, hw, opts = {}) {
  const seat = state?.seat;
  if (!seat) return '';
  const aid = String(seat.agent_id || state?.active_agent_id || '');
  const draft = opts.noteDrafts instanceof Map
    ? String(opts.noteDrafts.get(aid) || '')
    : String(opts.draftText || '');
  const dis = opts.noteBusy ? ' disabled' : '';
  return `
    <div class="aa-note-bar" data-aa-note-host data-aa-note-agent="${esc(aid)}">
      <div class="aa-note-row">
        <input type="text" class="aa-input aa-note-input" data-aa-note-input data-aa-note-agent="${esc(aid)}" maxlength="140" value="${esc(draft)}" placeholder="捎句话给它（下次自然唤醒顺路带到，不额外唤醒）…" autocomplete="new-password" aria-autocomplete="none" autocorrect="off" autocapitalize="off" spellcheck="false" aria-label="捎句话给伙伴">
        <button type="button" class="aa-btn primary" data-aa-act="submit-note"${dis}>💌 捎句话</button>
      </div>
      <div class="aa-note-meta" data-aa-note-meta>${renderPendingNoteMeta(state, hw)}</div>
    </div>
  `;
}

export function shouldIgnoreNoteEnter(ev, isComposing = false) {
  if (!ev || ev.key !== 'Enter') return true;
  if (ev.isComposing || ev.keyCode === 229 || isComposing) return true;
  return false;
}

export function syncNoteDraftFromInput(card, inputEl) {
  if (!card?._noteDrafts || !inputEl) return;
  const aid = String(inputEl.getAttribute?.('data-aa-note-agent') || card._activeId || '').trim();
  if (!aid) return;
  const val = String(inputEl.value || '');
  if (val) card._noteDrafts.set(aid, val);
  else card._noteDrafts.delete(aid);
}

export function renderLiveViewPreservingNoteInput(card, parts) {
  const view = card?._view;
  if (!view) return { preserved: false, mode: 'none', input: null };
  const doc = parts.doc || (typeof document !== 'undefined' ? document : null);
  const activeId = String(parts.activeAgentId || '');
  const prevInput = view.querySelector?.('[data-aa-note-input]') || null;
  const prevAgent = String(prevInput?.getAttribute?.('data-aa-note-agent') || '');
  const isFocused = Boolean(prevInput && doc?.activeElement === prevInput);
  const shouldPreserve = Boolean(prevInput && activeId && prevAgent === activeId && (isFocused || card._noteComposing));

  const buildFullLiveHtml = () => `
    <div class="aa-slot-stack" data-aa-slot="head">${parts.topHtml}${parts.invitesHtml}${parts.tabsHtml}</div>
    <div class="aa-slot-stack" data-aa-slot="banner">${parts.bannerHtml}</div>
    <div class="aa-grid">
      <div class="aa-col" data-aa-slot="left">${parts.leftHtml}</div>
      <div class="aa-col" data-aa-slot="right">${parts.hwParts.fullCardHtml}</div>
    </div>
    <div class="aa-modal-scrim"${parts.hasModal ? '' : ' hidden'} data-aa-slot="modal">${parts.modalInnerHtml}</div>
  `;

  if (shouldPreserve) {
    syncNoteDraftFromInput(card, prevInput);
    const selStart = typeof prevInput.selectionStart === 'number' ? prevInput.selectionStart : null;
    const selEnd = typeof prevInput.selectionEnd === 'number' ? prevInput.selectionEnd : null;
    const sHead = view.querySelector?.('[data-aa-slot="head"]');
    const sBanner = view.querySelector?.('[data-aa-slot="banner"]');
    const sLeft = view.querySelector?.('[data-aa-slot="left"]');
    const sHwHd = view.querySelector?.('[data-aa-slot="hw-hd"]');
    const sNoteMeta = view.querySelector?.('[data-aa-note-meta]');
    const sHwList = view.querySelector?.('[data-aa-slot="hw-list"]');
    const sModal = view.querySelector?.('[data-aa-slot="modal"]');

    if (sHead && sBanner && sLeft && sHwHd && sNoteMeta && sHwList && sModal) {
      sHead.innerHTML = `${parts.topHtml}${parts.invitesHtml}${parts.tabsHtml}`;
      sBanner.innerHTML = parts.bannerHtml;
      sLeft.innerHTML = parts.leftHtml;
      sHwHd.innerHTML = parts.hwParts.hdInnerHtml;
      sNoteMeta.innerHTML = parts.hwParts.noteMetaHtml;
      sHwList.innerHTML = parts.hwParts.itemsHtml;
      sModal.innerHTML = parts.modalInnerHtml;
      if (parts.hasModal) sModal.removeAttribute?.('hidden');
      else sModal.setAttribute?.('hidden', '');
      return { preserved: true, mode: 'slot-patch', input: prevInput };
    }

    view.innerHTML = buildFullLiveHtml();
    const freshInput = view.querySelector?.('[data-aa-note-input]');
    if (freshInput && typeof freshInput.replaceWith === 'function') {
      freshInput.replaceWith(prevInput);
      if (isFocused) prevInput.focus?.({ preventScroll: true });
      if (selStart !== null && selEnd !== null) {
        try { prevInput.setSelectionRange?.(selStart, selEnd); } catch {}
      }
      return { preserved: true, mode: 'graft', input: prevInput };
    }
  }

  view.innerHTML = buildFullLiveHtml();
  return { preserved: false, mode: 'full', input: view.querySelector?.('[data-aa-note-input]') || null };
}

export async function submitPendingNote(card, emitToast) {
  const aid = String(card?._activeId || card?._state?.seat?.agent_id || '').trim();
  if (!aid || card._noteBusy) return false;
  const inp = card._view?.querySelector?.('[data-aa-note-input]') || null;
  const raw = inp ? String(inp.value || '') : String(card._noteDrafts?.get?.(aid) || '');
  const text = raw.trim();
  if (!text) {
    emitToast('请输入要捎给它的一句话');
    inp?.focus?.();
    return false;
  }
  card._noteBusy = true;
  const btn = card._view?.querySelector?.('[data-aa-act="submit-note"]');
  if (btn) btn.disabled = true;
  try {
    const res = await card._ctx.api.post(`/seats/${encodeURIComponent(aid)}/coach`, { action: 'note', text });
    if (card._unmounted) return false;
    card._noteDrafts?.delete?.(aid);
    if (inp && String(inp.value || '').trim() === text) inp.value = '';
    const pnote = res?.pending_note || null;
    if (card._state && card._state.active_agent_id === aid) card._state.pending_note = pnote;
    if (card._homework && (!card._homework.agent_id || card._homework.agent_id === aid)) card._homework.pending_note = pnote;
    const metaEl = card._view?.querySelector?.('[data-aa-note-meta]');
    if (metaEl) metaEl.innerHTML = renderPendingNoteMeta(card._state, card._homework);
    emitToast('💌 已记下捎话，下次自然唤醒顺路带到');
    return true;
  } catch (err) {
    if (!card._unmounted) emitToast(`捎话保存失败：${err?.message || err}`);
    return false;
  } finally {
    card._noteBusy = false;
    const liveBtn = card._view?.querySelector?.('[data-aa-act="submit-note"]');
    if (liveBtn) liveBtn.disabled = false;
  }
}

export async function revokePendingNote(card, emitToast) {
  const aid = String(card?._activeId || card?._state?.seat?.agent_id || '').trim();
  if (!aid || card._noteBusy) return false;
  card._noteBusy = true;
  try {
    await card._ctx.api.post(`/seats/${encodeURIComponent(aid)}/coach`, { action: 'revoke_note' });
    if (card._unmounted) return false;
    if (card._state && card._state.active_agent_id === aid) card._state.pending_note = null;
    if (card._homework && (!card._homework.agent_id || card._homework.agent_id === aid)) card._homework.pending_note = null;
    const metaEl = card._view?.querySelector?.('[data-aa-note-meta]');
    if (metaEl) metaEl.innerHTML = renderPendingNoteMeta(card._state, card._homework);
    emitToast('已撤回待捎带的话');
    return true;
  } catch (err) {
    if (!card._unmounted) emitToast(`撤回失败：${err?.message || err}`);
    return false;
  } finally {
    card._noteBusy = false;
  }
}
