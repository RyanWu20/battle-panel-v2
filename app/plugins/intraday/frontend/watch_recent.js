// 盘中第 4 Tab「个股盯盘」(watch) 动态「最近选股」解析器与选股池回退拉取（零外部依赖，纯快照复用不抢 TDX 锁）
export const SNAP_BATCH_SIZE = 80;
export const RECENT_SEL_GROUP_ID = 'recent_selection';

const MMDD_RE = /^(0[1-9]|1[0-2])(0[1-9]|[12]\d|3[01])$/;

export const normDate8 = (raw) => {
  const d = String(raw || '').replace(/\D/g, '');
  return d.length >= 8 ? d.slice(0, 8) : '';
};

export const isMmddName = (s) => MMDD_RE.test(String(s || '').trim());

export function extractMmddOfGroup(grp, gid = '') {
  if (grp && typeof grp === 'object') {
    if (String(grp.kind || 'stock') !== 'stock') return '';
    const nm = String(grp.name || '').trim();
    if (isMmddName(nm)) return nm;
  }
  const m = /^sel_(\d{4})$/i.exec(String(gid || grp?.id || '').trim());
  return (m && isMmddName(m[1])) ? m[1] : '';
}

export function mmddSortScore(mmdd, refNow) {
  const tag = String(mmdd || '').trim();
  if (!isMmddName(tag)) return 0;
  let curY = 0, curM = 0;
  if (refNow instanceof Date && !Number.isNaN(refNow.getTime())) {
    curY = refNow.getFullYear(); curM = refNow.getMonth() + 1;
  } else {
    const d8 = normDate8(refNow);
    if (d8.length === 8) { curY = Number(d8.slice(0, 4)); curM = Number(d8.slice(4, 6)); }
    else { const now = new Date(); curY = now.getFullYear(); curM = now.getMonth() + 1; }
  }
  const mm = Number(tag.slice(0, 2)), dd = Number(tag.slice(2, 4)), diff = mm - curM;
  const yr = diff > 6 ? (curY - 1) : (diff < -6 ? (curY + 1) : curY);
  return yr * 10000 + mm * 100 + dd;
}

export function normStockCode(raw) {
  const s = String(raw || '').trim().toUpperCase();
  if (!s || s.includes('.') || !/^\d{6}$/.test(s)) return s;
  return s.startsWith('6') ? `${s}.SH` : ((s.startsWith('4') || s.startsWith('8') || s.startsWith('92')) ? `${s}.BJ` : `${s}.SZ`);
}

export function extractSelectionCodes(doc) {
  const out = [], seen = new Set();
  const push = (raw) => { const c = normStockCode(raw); if (c && !seen.has(c)) { seen.add(c); out.push(c); } };
  if (Array.isArray(doc?.pool?.items) && doc.pool.items.length) {
    doc.pool.items.forEach((it) => push(it?.code || it?.ts_code || it?.code6));
    if (out.length) return out;
  }
  const gs = Array.isArray(doc?.groups) ? doc.groups.slice() : [];
  if (doc?.leader_pullback_watch?.rows) gs.push(doc.leader_pullback_watch);
  gs.forEach((g) => (Array.isArray(g?.rows) ? g.rows : []).forEach((r) => push(r?.code || r?.ts_code || r?.code6)));
  return out;
}

export function resolveRecentSelection(wlDoc, selDoc = null, opt = {}) {
  const ref = opt.now || wlDoc?.quote_asof || selDoc?.meta?.live_asof || selDoc?.date || '';
  const codesByGid = new Map();
  for (const it of (Array.isArray(wlDoc?.items) ? wlDoc.items : [])) {
    if (!it || it.kind !== 'stock') continue;
    const c = String(it.code || '').trim().toUpperCase();
    if (!c) continue;
    const igs = Array.isArray(it.groups) && it.groups.length ? it.groups : (it.group ? [it.group] : []);
    for (const rawG of igs) {
      const gid = String(rawG || '').trim();
      if (!gid) continue;
      if (!codesByGid.has(gid)) codesByGid.set(gid, new Set());
      codesByGid.get(gid).add(c);
    }
  }
  const cands = [], seenGid = new Set();
  for (const g of (Array.isArray(wlDoc?.groups) ? wlDoc.groups : [])) {
    if (!g || g.kind !== 'stock' || !g.id) continue;
    const gid = String(g.id).trim(), mmdd = extractMmddOfGroup(g, gid);
    if (!gid || !mmdd || seenGid.has(gid)) continue;
    seenGid.add(gid);
    const cnt = codesByGid.get(gid)?.size ?? 0;
    if (cnt > 0) cands.push({ id: gid, mmdd, count: cnt, score: mmddSortScore(mmdd, ref) });
  }
  for (const [gid, set] of codesByGid.entries()) {
    if (seenGid.has(gid) || !set.size) continue;
    const mmdd = extractMmddOfGroup(null, gid);
    if (mmdd) { seenGid.add(gid); cands.push({ id: gid, mmdd, count: set.size, score: mmddSortScore(mmdd, ref) }); }
  }
  if (cands.length) {
    cands.sort((a, b) => (b.score - a.score) || b.mmdd.localeCompare(a.mmdd));
    const top = cands[0];
    return { source: 'watchlist', targetGroupId: top.id, mmdd: top.mmdd, date8: String(top.score), count: top.count };
  }
  if (selDoc && typeof selDoc === 'object') {
    const poolCodes = extractSelectionCodes({ pool: selDoc.pool });
    if (poolCodes.length) {
      const d8 = normDate8(selDoc.pool?.date || selDoc.date || selDoc.meta?.active_date || selDoc.meta?.signal_date);
      const rawTag = selDoc.pool?.mmdd?.[0]?.name;
      const mmdd = isMmddName(rawTag) ? String(rawTag).trim() : (d8.length === 8 ? d8.slice(4, 8) : '');
      return { source: 'selection_pool', targetGroupId: '', mmdd, date8: d8, count: poolCodes.length };
    }
    const snapCodes = extractSelectionCodes({ ...selDoc, pool: null });
    if (snapCodes.length) {
      const d8 = normDate8(selDoc.date || selDoc.meta?.active_date || selDoc.meta?.signal_date);
      return { source: 'selection_snap', targetGroupId: '', mmdd: d8.length === 8 ? d8.slice(4, 8) : '', date8: d8, count: snapCodes.length };
    }
  }
  return { source: 'none', targetGroupId: '', mmdd: '', date8: '', count: 0 };
}

export async function fetchBatchSelQuotes(api, codes, signal) {
  const uniq = Array.from(new Set((codes || []).filter(Boolean)));
  if (!uniq.length) return null;
  const merged = Object.create(null);
  let metaDoc = null;
  for (let i = 0; i < uniq.length; i += SNAP_BATCH_SIZE) {
    if (signal?.aborted) return null;
    const d = await api.get('/api/selection_quotes?codes=' + encodeURIComponent(uniq.slice(i, i + SNAP_BATCH_SIZE).join(',')), signal ? { signal } : undefined);
    if (!metaDoc) metaDoc = d;
    if (d?.quotes && typeof d.quotes === 'object') Object.assign(merged, d.quotes);
  }
  return metaDoc ? { ...metaDoc, quotes: merged } : null;
}

export async function resolveSelFallback(st, wlDoc, livePatch, sig, ac) {
  if (resolveRecentSelection(wlDoc, null, { now: st.nowFn() }).count > 0) return { selDoc: null, selQDoc: null, selCodes: [] };
  let selDoc = (livePatch && st.rawSelDoc) ? st.rawSelDoc : await st.api.get('/api/selection?track=1', sig).catch(() => null);
  if (ac?.signal.aborted) return { selDoc: null, selQDoc: null, selCodes: [] };
  if (selDoc && !extractSelectionCodes(selDoc).length && Array.isArray(selDoc.meta?.periods)) {
    const curD8 = normDate8(selDoc.date || selDoc.meta?.active_date);
    const fbP = selDoc.meta.periods.find((p) => Number(p?.hits) > 0 && normDate8(p?.date) && normDate8(p.date) !== curD8);
    if (fbP) {
      const fbDoc = await st.api.get('/api/selection?date=' + encodeURIComponent(fbP.date) + '&track=1', sig).catch(() => null);
      if (fbDoc && extractSelectionCodes(fbDoc).length) selDoc = fbDoc;
    }
  }
  const selCodes = extractSelectionCodes(selDoc);
  const selQDoc = (st.groupId === RECENT_SEL_GROUP_ID && selCodes.length)
    ? await fetchBatchSelQuotes(st.api, selCodes, ac?.signal).catch(() => null)
    : null;
  return { selDoc, selQDoc, selCodes };
}
