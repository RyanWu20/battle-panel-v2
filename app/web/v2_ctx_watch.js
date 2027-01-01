// 全局右键菜单 · 自选多池非互斥勾选、序号防竞态回滚、内联建组与键盘/触屏无障碍辅助
import { esc } from './shared/format.js';

export const MMDD_NAME_RE = /^(0[1-9]|1[0-2])(0[1-9]|[12]\d|3[01])$/;
export const isValidMmddName = (s) => MMDD_NAME_RE.test(String(s || '').trim());
export const fmtMmddLabel = (s) => {
  const t = String(s || '').trim();
  return isValidMmddName(t) ? `${t.slice(0, 2)}-${t.slice(2)}` : t;
};
const mmddSortKey = (nm, ref = new Date()) => {
  const s = String(nm || '').trim();
  const curM = ref.getMonth() + 1, curY = ref.getFullYear();
  const mo = isValidMmddName(s) ? Number(s.slice(0, 2)) : curM;
  const diff = mo - curM;
  const yr = diff > 6 ? curY - 1 : (diff < -6 ? curY + 1 : curY);
  return `${yr}-${s}`;
};

export const ciHtml = (act, label, extra = '') => `<div class="ctx-item" tabindex="0" data-act="${act}"${extra}>${label}</div>`;
export const starHtml = (on) => `<span class="ctx-star${on ? ' is-on' : ''}">${on ? '★' : '☆'}</span>`;
const EMPTY_WATCH = { watched: false, groups: [], in_holdings: false, in_watchlist: false, in_mmdd: false, mmdd_group: '', mmdd_name: '' };

export async function postWatchJson(url, payload, { toast, okMsg, failPrefix, onInvalidate }) {
  try {
    const res = await fetch(url, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
    let data = null;
    try { data = await res.json(); } catch {}
    if (res.ok && data && data.ok !== false) {
      if (onInvalidate) onInvalidate();
      if (toast && okMsg) toast(okMsg(data));
      try {
        document.dispatchEvent(new CustomEvent('panel:watchlist-updated', { detail: { source: 'ctxmenu' } }));
      } catch {}
      return { ok: true, status: res.status, data };
    }
    if ((res.status === 404 || res.status === 422) && onInvalidate) onInvalidate();
    const detail = (data && (data.detail || data.error)) || `HTTP ${res.status}`;
    if (toast) toast(`${failPrefix}：${detail}`);
    return { ok: false, status: res.status, detail };
  } catch (err) {
    if (toast) toast(`${failPrefix}：${err?.message || err}`);
    return { ok: false, status: 0, detail: String(err?.message || err) };
  }
}

export function createWatchCtxClient({ ctxState, cachedGet, toast }) {
  const ctxGroups = async (kind) => (await cachedGet('groups', 'groupsAt', '/api/p/watchlist/groups', (d) => d?.groups, [])).filter((g) => g?.kind === kind);
  async function ctxWatchState(kind, code) {
    try {
      const r = await fetch(`/api/p/watchlist/state?kind=${encodeURIComponent(kind)}&code=${encodeURIComponent(code)}`, { cache: 'no-store' });
      if (!r.ok) return { ...EMPTY_WATCH };
      const d = await r.json();
      if (!d || typeof d !== 'object') return { ...EMPTY_WATCH };
      return {
        watched: !!d.watched,
        groups: Array.isArray(d.groups) ? d.groups : [],
        in_holdings: !!d.in_holdings,
        in_watchlist: !!d.in_watchlist,
        in_mmdd: !!d.in_mmdd,
        mmdd_group: String(d.mmdd_group || ''),
        mmdd_name: String(d.mmdd_name || ''),
      };
    } catch { return { ...EMPTY_WATCH }; }
  }
  const postWatch = (url, payload, okMsg, failPrefix) => postWatchJson(url, payload, {
    toast, okMsg, failPrefix, onInvalidate: () => { ctxState.groupsAt = 0; },
  });
  const ctxAddWatch = (kind, code, name, group, opts) => {
    const o = opts && typeof opts === 'object' ? opts : {};
    return postWatch(
      '/api/p/watchlist/add',
      o.autoMmdd ? { code, name, kind, autoMmdd: true } : { code, name, kind, group: group || '' },
      (d) => (o.autoMmdd
        ? `已加入选股${d.group_name ? `「${fmtMmddLabel(d.group_name)}」` : ''}：${name || code}`
        : `已加入${d.group_name ? `「${d.group_name}」` : '自选'}：${name || code}`),
      '加入失败',
    );
  };
  const ctxRemoveWatch = (code, name, group, groupName) => postWatch(
    '/api/p/watchlist/remove',
    group ? { code, group } : { code },
    () => `已从${groupName ? `「${groupName}」` : '自选'}移出：${name || code}`,
    '移出失败',
  );
  return { ctxGroups, ctxWatchState, ctxAddWatch, ctxRemoveWatch };
}

export function buildWatchMenuParts(kind, allGroups, watchState) {
  const ws = (watchState && typeof watchState === 'object')
    ? watchState
    : { watched: !!watchState, groups: [], in_holdings: false, in_watchlist: false, in_mmdd: false, mmdd_group: '', mmdd_name: '' };
  const kindGroups = (allGroups || []).filter((g) => g?.kind === kind);
  const regularGroups = kindGroups.filter((g) => !(kind === 'stock' && isValidMmddName(g.name)));
  const mmddGroups = kind === 'stock' ? kindGroups.filter((g) => isValidMmddName(g.name)) : [];
  const activeGids = new Set(Array.isArray(ws.groups) ? ws.groups : []);
  const isOn = (id) => activeGids.has(id) || (id === 'stock_default' && !!ws.in_watchlist) || (id === 'stock_holdings' && !!ws.in_holdings);

  const gHtml = regularGroups.map((x) => {
    const on = isOn(x.id);
    return ciHtml('toggle-group', `<span>${esc(x.name)}</span>${starHtml(on)}`, ` data-group="${esc(x.id)}" data-gname="${esc(x.name)}" data-on="${on ? '1' : '0'}"`);
  }).join('');

  const hasWatch = !!(regularGroups.some((x) => isOn(x.id)) || ws.in_watchlist || ws.in_holdings || (kind === 'sector' && ws.watched));
  const inMmdd = !!ws.in_mmdd;
  const rawMmdd = String(ws.mmdd_name || '').trim();
  const mmddDisp = fmtMmddLabel(rawMmdd);
  const mmddExists = !!(rawMmdd && mmddGroups.some((g) => g.id === ws.mmdd_group || String(g.name).trim() === rawMmdd));
  const willPrune = !inMmdd && !mmddExists && mmddGroups.length >= 3;
  const oldestMmdd = willPrune
    ? mmddGroups.map((g) => String(g.name).trim()).sort((a, b) => mmddSortKey(a).localeCompare(mmddSortKey(b)))[0]
    : '';
  const mmddTip = !inMmdd && !mmddExists && mmddDisp
    ? ` title="${esc(`将新建 ${mmddDisp} 每日选股池${oldestMmdd ? `（最多保留近3期，自动归档清理 ${fmtMmddLabel(oldestMmdd)}）` : ''}`)}"`
    : '';
  const mmddLbl = `${inMmdd ? '已入选股' : '加入选股'}${mmddDisp ? ` ${mmddDisp}` : ''}${!inMmdd && !mmddExists && mmddDisp ? ' · 新期' : ''}`;
  const mmddItem = kind === 'stock'
    ? ciHtml('toggle-mmdd', `<span>${esc(mmddLbl)}</span>${starHtml(inMmdd)}`, ` data-on="${inMmdd ? '1' : '0'}" data-group="${esc(ws.mmdd_group || '')}" data-gname="${esc(rawMmdd)}"${mmddTip}`)
    : '';

  const watchSub = `<div class="ctx-item ctx-sub" tabindex="0" data-sub-toggle="1"><span class="ctx-watch-lbl">${hasWatch ? '自选分组 ★' : '加入自选'}</span><span class="ctx-arrow">›</span><div class="ctx-submenu ctx-menu">${gHtml}<div class="ctx-sep"></div>${ciHtml('newgroup', '新建分组…')}</div></div>`;
  return { ws, watchSub, mmddItem };
}

export function syncWatchItemDom(node, item, nextOn, isMm) {
  item.setAttribute('data-on', nextOn ? '1' : '0');
  const st = item.querySelector('.ctx-star');
  if (st) {
    st.classList.toggle('is-on', nextOn);
    st.textContent = nextOn ? '★' : '☆';
  }
  if (isMm) {
    const gname = fmtMmddLabel(item.getAttribute('data-gname') || '');
    const sp = item.querySelector('span');
    if (sp) sp.textContent = `${nextOn ? '已入选股' : '加入选股'}${gname ? ` ${gname}` : ''}`;
    if (nextOn) item.removeAttribute('title');
  }
  const sub = node?.querySelector?.('.ctx-sub[data-sub-toggle="1"]') || node?.querySelector?.('.ctx-sub');
  const lbl = sub?.querySelector?.('.ctx-watch-lbl');
  if (lbl) {
    const anyOn = !!sub.querySelector('.ctx-submenu .ctx-item[data-on="1"]');
    lbl.textContent = anyOn ? '自选分组 ★' : '加入自选';
  }
}

export function runOptimisticWatchToggle({ node, item, kind, code, name, ctxAddWatch, ctxRemoveWatch }) {
  const isMm = item.getAttribute('data-act') === 'toggle-mmdd';
  const prevOn = item.getAttribute('data-on') === '1';
  const nextOn = !prevOn;
  const group = item.getAttribute('data-group') || '';
  const gname = item.getAttribute('data-gname') || '';
  const reqSeq = String((Number(item.dataset.reqSeq || 0) || 0) + 1);
  item.dataset.reqSeq = reqSeq;
  syncWatchItemDom(node, item, nextOn, isMm);

  const doReq = () => (isMm
    ? ((prevOn && (item.getAttribute('data-group') || group))
      ? ctxRemoveWatch(code, name, item.getAttribute('data-group') || group, '选股 ' + fmtMmddLabel(gname))
      : ctxAddWatch('stock', code, name, '', { autoMmdd: true }))
    : (prevOn ? ctxRemoveWatch(code, name, group, gname) : ctxAddWatch(kind, code, name, group)));

  const queued = (item._watchQ || Promise.resolve()).catch(() => {}).then(doReq);
  item._watchQ = queued;

  queued.then((res) => {
    const ok = typeof res === 'object' ? !!res?.ok : res !== false;
    if (!item.isConnected || item.dataset.reqSeq !== reqSeq) return;
    if (!ok) {
      syncWatchItemDom(node, item, prevOn, isMm);
      return;
    }
    if (isMm && nextOn && res?.data?.group) {
      item.setAttribute('data-group', String(res.data.group));
    }
  });
}

export function openInlineNewGroupInput({ item, node, kind, code, name, toast, invalidateGroups, ctxAddWatch }) {
  if (!item || item.dataset.editing === '1') return;
  item.dataset.editing = '1';
  const restore = () => {
    if (!item.isConnected) return;
    delete item.dataset.editing;
    item.textContent = '新建分组…';
  };
  item.textContent = '';
  const inp = Object.assign(document.createElement('input'), {
    type: 'text',
    placeholder: `输入${kind === 'sector' ? '板块' : '个股'}新组名回车…`,
    maxLength: 18,
  });
  inp.setAttribute('aria-label', '新建自选分组名称');
  inp.style.cssText = 'width:100%;box-sizing:border-box;padding:3px 7px;border:1px solid var(--accent);border-radius:var(--radius-sm);background:var(--card2);color:var(--fg);font:inherit;font-size:0.74rem;outline:none';
  item.append(inp);
  inp.focus();

  let busy = false;
  const submit = async () => {
    if (busy) return;
    const nm = String(inp.value || '').trim();
    if (!nm) { restore(); return; }
    busy = true;
    inp.disabled = true;
    try {
      const res = await fetch('/api/p/watchlist/group/add', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ name: nm, kind }),
      });
      let d = null;
      try { d = await res.json(); } catch {}
      if (!res.ok || d?.ok === false || !d?.group?.id) {
        toast(`建组失败：${d?.detail || ('HTTP ' + res.status)}`);
        busy = false;
        inp.disabled = false;
        inp.focus();
        inp.select();
        return;
      }
      if (invalidateGroups) invalidateGroups();
      const grp = d.group;
      const submenu = item.closest('.ctx-submenu');
      restore();
      const addRes = await ctxAddWatch(kind, code, name, grp.id);
      const ok = typeof addRes === 'object' ? !!addRes?.ok : addRes !== false;
      if (submenu && submenu.isConnected) {
        let row = submenu.querySelector(`.ctx-item[data-act="toggle-group"][data-group="${CSS.escape(grp.id)}"]`);
        if (!row) {
          const wrap = document.createElement('div');
          wrap.innerHTML = ciHtml('toggle-group', `<span>${esc(grp.name)}</span>${starHtml(ok)}`, ` data-group="${esc(grp.id)}" data-gname="${esc(grp.name)}" data-on="${ok ? '1' : '0'}"`);
          row = wrap.firstElementChild;
          const sep = submenu.querySelector('.ctx-sep');
          if (row) submenu.insertBefore(row, sep || item);
        } else {
          syncWatchItemDom(node, row, ok, false);
        }
        if (row) syncWatchItemDom(node, row, ok, false);
      }
      if (d.action === 'exists' && ok) toast(`分组「${grp.name}」已存在，已加入该组`);
    } catch (e) {
      toast(`建组失败：${e?.message || e}`);
      restore();
    }
  };

  for (const evt of ['click', 'mousedown']) inp.addEventListener(evt, (ev) => ev.stopPropagation());
  inp.addEventListener('keydown', (ev) => {
    ev.stopPropagation();
    if (ev.key === 'Enter') { ev.preventDefault(); submit(); }
    else if (ev.key === 'Escape') { ev.preventDefault(); restore(); }
  });
}

export function handleCtxMenuKeydown(ev, node, { openSubOf, closeAllSub, ctxClose, onRunAction }) {
  if (!node || node.hidden) return false;
  if (ev.target?.tagName === 'INPUT') {
    if (ev.key === 'Escape') { ev.preventDefault(); ev.target.blur(); }
    return true;
  }
  if (ev.key === 'Escape') { ev.preventDefault(); ctxClose(); return true; }
  const active = document.activeElement;
  const inSub = active?.closest?.('.ctx-submenu');
  const scope = inSub || node;
  const items = [...scope.children].filter((el) => el.classList?.contains('ctx-item'));
  if (!items.length) return false;
  const idx = items.indexOf(active?.closest?.('.ctx-item'));
  if (ev.key === 'ArrowDown' || ev.key === 'ArrowUp') {
    ev.preventDefault();
    const step = ev.key === 'ArrowDown' ? 1 : -1;
    const next = items[(idx < 0 ? (step > 0 ? 0 : items.length - 1) : (idx + step + items.length) % items.length)];
    next?.focus?.();
    return true;
  }
  const cur = idx >= 0 ? items[idx] : null;
  if (ev.key === 'ArrowRight' && cur?.classList.contains('ctx-sub')) {
    ev.preventDefault();
    openSubOf(cur);
    cur.querySelector('.ctx-submenu > .ctx-item')?.focus?.();
    return true;
  }
  if (ev.key === 'ArrowLeft' && inSub) {
    ev.preventDefault();
    const parentSub = inSub.closest('.ctx-sub');
    closeAllSub();
    parentSub?.focus?.();
    return true;
  }
  if ((ev.key === 'Enter' || ev.key === ' ') && cur) {
    ev.preventDefault();
    if (cur.classList.contains('ctx-sub')) {
      openSubOf(cur);
      cur.querySelector('.ctx-submenu > .ctx-item')?.focus?.();
    } else if (cur.hasAttribute('data-act')) {
      onRunAction(cur);
    }
    return true;
  }
  return false;
}
