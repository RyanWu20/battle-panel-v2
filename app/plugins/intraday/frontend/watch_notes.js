// 盘中第 4 Tab「个股盯盘」(watch) 个股备注子模块：紧凑淡色标签、悬停全文气泡、轻量浮层编辑（Enter 保存 / Esc 取消 / 清空即删）与严格 XSS 防护
import { code6, errText, esc } from './format.js';
import { normStockCode } from './watch_recent.js';

export const MAX_WATCH_NOTE_LEN = 120;

export const NOTE_ICON_SVG = '<svg class="itw-note-ico" viewBox="0 0 16 16" fill="none" aria-hidden="true">'
  + '<path d="M11.6 2.4l2 2-7.8 7.8-2.8.8.8-2.8 7.8-7.8z" stroke="currentColor" stroke-width="1.4" stroke-linejoin="round"/></svg>';

const emitToast = (text) => {
  try {
    if (text && typeof document !== 'undefined' && typeof CustomEvent === 'function') {
      document.dispatchEvent(new CustomEvent('panel:toast', { detail: { text: String(text) } }));
    }
  } catch (e) { /* noop */ }
};

export const cleanNoteInput = (raw) => String(raw == null ? '' : raw)
  .replace(/[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]/g, '')
  .replace(/[\r\n\t]+/g, ' ')
  .trim()
  .slice(0, MAX_WATCH_NOTE_LEN);

export function normalizeNotesMap(raw) {
  const out = Object.create(null);
  const src = (raw && typeof raw === 'object' && !Array.isArray(raw))
    ? ((raw.notes && typeof raw.notes === 'object' && !Array.isArray(raw.notes)) ? raw.notes : raw)
    : null;
  if (!src) return out;
  for (const [k, v] of Object.entries(src)) {
    if (k === 'ok' || k === 'updated_at' || k === 'action' || k === 'code' || k === 'note') continue;
    const c = normStockCode(k);
    const txt = cleanNoteInput(typeof v === 'object' && v ? v.text : v);
    if (c && txt) out[c] = txt;
  }
  return out;
}

export function lookupWatchNote(notesMap, code) {
  if (!notesMap || !code) return '';
  const c = normStockCode(code), c6 = code6(c);
  return String(notesMap[c] || (c6 && notesMap[c6]) || '');
}

export function renderRowNoteHtml(r) {
  const c = esc(r.code), nm = esc(r.name);
  if (r.note) {
    const nt = esc(r.note);
    return `<button type="button" class="itw-note-tag" data-watch-note="${c}" data-watch-name="${nm}" title="${nt}" aria-label="编辑 ${nm} 备注">${NOTE_ICON_SVG}<span class="itw-note-tag-txt">${nt}</span></button>`;
  }
  return `<button type="button" class="itw-note-add" data-watch-note="${c}" data-watch-name="${nm}" title="添加 ${nm} 备注" aria-label="添加 ${nm} 备注">${NOTE_ICON_SVG}</button>`;
}

export function buildNoteOverlaysHtml() {
  return `<div class="itw-note-pop" role="dialog" aria-label="编辑个股备注" hidden>`
    + `<div class="itw-np-hd"><span class="itw-np-title"></span><span class="itw-np-cnt">0/${MAX_WATCH_NOTE_LEN}</span></div>`
    + `<input type="text" class="itw-np-inp" maxlength="${MAX_WATCH_NOTE_LEN}" autocomplete="off" spellcheck="false" placeholder="记录盯盘要点（Enter 保存 · 清空即删）" aria-label="个股备注内容"/>`
    + `<div class="itw-np-ft"><span class="itw-np-hint">Enter 保存 · Esc 取消</span>`
    + `<div class="itw-np-acts">`
    + `<button type="button" class="itw-np-btn is-del" data-watch-nact="clear" hidden>清空</button>`
    + `<button type="button" class="itw-np-btn" data-watch-nact="cancel">取消</button>`
    + `<button type="button" class="itw-np-btn is-pri" data-watch-nact="save">保存</button>`
    + `</div></div></div>`
    + `<div class="itw-note-tip" role="tooltip" hidden></div>`;
}

export function queryNoteDom(host) {
  const q = (s) => host.querySelector(s);
  return {
    pop: q('.itw-note-pop'), title: q('.itw-np-title'), cnt: q('.itw-np-cnt'),
    inp: q('.itw-np-inp'), hint: q('.itw-np-hint'),
    clearBtn: q('[data-watch-nact="clear"]'), saveBtn: q('[data-watch-nact="save"]'),
    tip: q('.itw-note-tip'),
  };
}

export function syncPreviewNoteDom(pv, row) {
  const btn = pv?.noteBtn, txt = pv?.noteTxt;
  if (!btn || !txt) return;
  if (!row || !row.note) {
    btn.hidden = true;
    btn.setAttribute('data-watch-note', '');
    btn.setAttribute('data-watch-name', '');
    btn.removeAttribute('title');
    txt.textContent = '';
    return;
  }
  btn.hidden = false;
  btn.setAttribute('data-watch-note', row.code);
  btn.setAttribute('data-watch-name', row.name);
  btn.setAttribute('title', row.note);
  btn.setAttribute('aria-label', `编辑 ${row.name} 备注`);
  txt.textContent = row.note;
}

function positionFloatingBox(rootEl, boxEl, anchorEl, defW, defH, gap = 5) {
  const rr = rootEl?.getBoundingClientRect?.();
  const ar = anchorEl?.getBoundingClientRect?.();
  if (!rr || !ar || !(rr.width > 0)) {
    boxEl.style.left = '12px'; boxEl.style.top = '44px';
    return;
  }
  const bw = boxEl.offsetWidth || defW, bh = boxEl.offsetHeight || defH;
  const maxL = Math.max(8, rr.width - bw - 8);
  const left = Math.max(8, Math.min(maxL, ar.left - rr.left));
  let top = ar.bottom - rr.top + gap;
  if (rr.height > 120 && top + bh > rr.height - 8 && (ar.top - rr.top) > bh + gap) {
    top = Math.max(8, ar.top - rr.top - bh - gap);
  }
  boxEl.style.left = `${Math.round(left)}px`;
  boxEl.style.top = `${Math.round(Math.max(8, top))}px`;
}

export function hideNoteTip(st) {
  if (st?.noteDom?.tip) st.noteDom.tip.hidden = true;
  if (st) st.noteTipAnchor = null;
}

export function showNoteTip(st, anchorEl, text) {
  const tip = st?.noteDom?.tip, root = st?.dom?.root;
  if (!tip || !root || !text || st.noteEdit) return;
  st.noteTipAnchor = anchorEl;
  tip.textContent = text;
  tip.hidden = false;
  positionFloatingBox(root, tip, anchorEl, 220, 34, 4);
}

export function closeNoteEditor(st) {
  if (!st) return;
  hideNoteTip(st);
  st.noteEdit = null;
  st.noteSaving = false;
  if (st.noteDom?.pop) st.noteDom.pop.hidden = true;
  if (st.noteDom?.saveBtn) st.noteDom.saveBtn.disabled = false;
}

export function openNoteEditor(st, rawCode, rawName, anchorEl) {
  const nd = st?.noteDom;
  const code = normStockCode(rawCode);
  if (!nd?.pop || !code) return false;
  if (st.noteEdit && st.noteEdit.code === code && st.noteEdit.anchor === anchorEl && !nd.pop.hidden) {
    closeNoteEditor(st);
    return false;
  }
  hideNoteTip(st);
  const row = st.rowMap?.get(code);
  const name = String(rawName || row?.name || code).trim();
  const cur = lookupWatchNote(st.notesMap, code);
  const replay = !!st.isReplay?.();
  st.noteEdit = { code, name, orig: cur, anchor: anchorEl || null };
  st.noteSaving = false;
  nd.title.textContent = `${name} · 备注`;
  nd.inp.value = cur;
  nd.cnt.textContent = `${cur.length}/${MAX_WATCH_NOTE_LEN}`;
  nd.clearBtn.hidden = !cur;
  nd.saveBtn.disabled = replay;
  nd.hint.textContent = replay ? '回放态只读，暂不修改备注' : 'Enter 保存 · Esc 取消';
  nd.hint.classList.toggle('is-err', replay);
  nd.pop.hidden = false;
  positionFloatingBox(st.dom.root, nd.pop, anchorEl, 280, 108, 5);
  try {
    nd.inp.focus({ preventScroll: true });
    nd.inp.setSelectionRange(cur.length, cur.length);
  } catch (e) { try { nd.inp.focus(); } catch (_) {} }
  return true;
}

export async function commitNoteEdit(st, overrideText) {
  const nd = st?.noteDom, edit = st?.noteEdit;
  if (!nd || !edit || st.noteSaving) return false;
  if (st.isReplay?.()) {
    nd.hint.textContent = '回放态只读，暂不修改备注';
    nd.hint.classList.add('is-err');
    return false;
  }
  const clean = cleanNoteInput(overrideText != null ? overrideText : nd.inp.value);
  if (clean === edit.orig) {
    closeNoteEditor(st);
    return true;
  }
  if (typeof st.api?.post !== 'function') {
    nd.hint.textContent = '备注保存接口未就绪';
    nd.hint.classList.add('is-err');
    return false;
  }
  st.noteSaving = true;
  st.notesVer = (st.notesVer || 0) + 1;
  nd.saveBtn.disabled = true;
  nd.hint.textContent = '正在保存…';
  nd.hint.classList.remove('is-err');
  try {
    const res = await st.api.post('/api/p/intraday/watch-notes', { code: edit.code, note: clean });
    if (!st.alive) return false;
    if (res?.notes && typeof res.notes === 'object') {
      st.notesMap = normalizeNotesMap(res.notes);
    } else {
      if (!st.notesMap) st.notesMap = Object.create(null);
      if (clean) st.notesMap[edit.code] = clean;
      else { delete st.notesMap[edit.code]; delete st.notesMap[code6(edit.code)]; }
    }
    st.notesAt = Date.now();
    closeNoteEditor(st);
    st.onNoteApplied?.();
    emitToast(clean ? `已保存 ${edit.name} 备注` : `已清除 ${edit.name} 备注`);
    return true;
  } catch (err) {
    if (!st.alive) return false;
    st.noteSaving = false;
    nd.saveBtn.disabled = false;
    const msg = String(err?.payload?.detail || errText(err) || '保存失败').replace(/^POST\s+\S+\s*->\s*\d+:\s*/i, '');
    nd.hint.textContent = msg.slice(0, 42);
    nd.hint.classList.add('is-err');
    return false;
  }
}

export function handleNoteClick(st, t, ev) {
  const nAct = t.closest('[data-watch-nact]');
  if (nAct) {
    ev.stopPropagation();
    const act = nAct.getAttribute('data-watch-nact');
    if (act === 'cancel') closeNoteEditor(st);
    else if (act === 'clear') commitNoteEdit(st, '');
    else if (act === 'save') commitNoteEdit(st, null);
    return true;
  }
  if (t.closest('.itw-note-pop')) return true;
  const noteBtn = t.closest('[data-watch-note]');
  if (noteBtn) {
    ev.stopPropagation();
    openNoteEditor(st, noteBtn.getAttribute('data-watch-note') || '', noteBtn.getAttribute('data-watch-name') || '', noteBtn);
    return true;
  }
  return false;
}

export function bindNoteEvents(st, doc, sig, onApplied) {
  st.onNoteApplied = onApplied;
  const nd = st.noteDom;
  if (!nd?.pop) return;
  nd.inp.addEventListener('input', () => {
    nd.cnt.textContent = `${nd.inp.value.length}/${MAX_WATCH_NOTE_LEN}`;
    if (!st.isReplay?.()) { nd.hint.textContent = 'Enter 保存 · Esc 取消'; nd.hint.classList.remove('is-err'); }
  }, sig);
  nd.inp.addEventListener('keydown', (ev) => {
    if (ev.isComposing || ev.keyCode === 229) return;
    if (ev.key === 'Enter') { ev.preventDefault(); ev.stopPropagation(); commitNoteEdit(st, null); }
    else if (ev.key === 'Escape') { ev.preventDefault(); ev.stopPropagation(); closeNoteEditor(st); }
  }, sig);
  st.host.addEventListener('pointerover', (ev) => {
    const btn = ev.target?.closest?.('.itw-note-tag,.itw-pv-note');
    if (!btn) return;
    const txt = lookupWatchNote(st.notesMap, btn.getAttribute('data-watch-note') || '');
    if (txt) showNoteTip(st, btn, txt);
  }, sig);
  st.host.addEventListener('pointerout', (ev) => {
    if (st.noteTipAnchor && ev.target?.closest?.('.itw-note-tag,.itw-pv-note') === st.noteTipAnchor) {
      if (!st.noteTipAnchor.contains(ev.relatedTarget)) hideNoteTip(st);
    }
  }, sig);
  st.dom.tblWrap?.addEventListener('scroll', () => hideNoteTip(st), sig);
  doc.addEventListener('mousedown', (ev) => {
    if (st.noteEdit && nd.pop && !nd.pop.contains(ev.target) && !ev.target?.closest?.('[data-watch-note]')) closeNoteEditor(st);
  }, sig);
}
