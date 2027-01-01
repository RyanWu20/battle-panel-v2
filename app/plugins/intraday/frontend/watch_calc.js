// 盘中第 4 Tab「个股盯盘」(watch) 纯函数层：A 股交易时钟、自选分组/指标列自定义排序归一、5分涨速/量比/除权停牌归一、对称分时路径
import { intradayPath, sparkPath } from '../../../web/shared/svg.js';
import { code6, num, pct } from './format.js';
import {
  RECENT_SEL_GROUP_ID, SNAP_BATCH_SIZE, extractMmddOfGroup, extractSelectionCodes,
  isMmddName, mmddSortScore, normDate8, normStockCode, resolveRecentSelection,
} from './watch_recent.js';
import { lookupWatchNote } from './watch_notes.js';

export {
  RECENT_SEL_GROUP_ID, SNAP_BATCH_SIZE, extractMmddOfGroup, extractSelectionCodes,
  isMmddName, mmddSortScore, normDate8, normStockCode, resolveRecentSelection,
};
export const WATCH_VIEW_W = 600, WATCH_PRICE_H = 156, WATCH_VOL_H = 38, WATCH_SLOT_N = 241;
export const MIN_STOCK_HALF_PCT = 1.2, MIN_ETF_HALF_PCT = 0.6;
export const SPLIT_MIN_PCT = 18, SPLIT_MAX_PCT = 72;

export const WATCH_ANCHORS = [
  { code: '000001.SH', name: '上证指数' },
  { code: '399006.SZ', name: '创业板指' },
  { code: '000300.SH', name: '沪深300' },
  { code: '880008.SH', name: '全A等权' },
];

export const WATCH_COLUMNS = [
  { id: 'chg', label: '现价 / 涨跌', shortLabel: '涨跌', sortable: true, align: 'r', minW: 112 },
  { id: 'p5', label: '5分涨速', shortLabel: '5分涨速', sortable: true, align: 'r', minW: 68 },
  { id: 'vr', label: '量比', shortLabel: '量比', sortable: true, align: 'r', minW: 56 },
  { id: 'rs', label: '强弱 RS', shortLabel: '强弱RS', sortable: true, align: 'r', minW: 66 },
  { id: 'amt', label: '成交额', shortLabel: '成交额', sortable: true, align: 'r', minW: 68 },
  { id: 'st', label: '状态 / 共振', shortLabel: '共振', sortable: false, align: 'l', minW: 96 },
  { id: 'lv', label: '距预警 / 止损', shortLabel: '距止损', sortable: true, align: 'r', minW: 80 },
];
export const DEFAULT_COL_ORDER = WATCH_COLUMNS.map((c) => c.id);
const COL_MAP = new Map(WATCH_COLUMNS.map((c) => [c.id, c]));

const LV_LABELS = {
  stop_loss: '止损', defense: '防线', support: '支撑', breakout: '突破',
  target: '目标', alert: '预警', ma5: '5日线', ma10: '10日线', ma20: '20日线',
};

export const finite = (v) => {
  if (v == null || v === '' || typeof v === 'boolean') return null;
  const n = Number(v);
  return Number.isFinite(n) ? n : null;
};

export function fmtStockAmount(v) {
  const n = finite(v);
  if (n == null || n < 0) return '—';
  if (n >= 1e12) return `${(n / 1e12).toFixed(2)}万亿`;
  if (n >= 1e8) return `${(n / 1e8).toFixed(n >= 1e10 ? 1 : 2)}亿`;
  if (n >= 1e4) return `${(n / 1e4).toFixed(n >= 1e6 ? 0 : 1)}万`;
  return String(Math.round(n));
}

export const fmtClockStamp = (raw) => {
  const s = String(raw || '').trim();
  if (!s) return '';
  const mFull = /(\d{4})[-/]?(\d{2})[-/]?(\d{2})(?:[ T](\d{2}:\d{2}))?/.exec(s);
  if (mFull) return `${mFull[2]}-${mFull[3]}${mFull[4] ? ' ' + mFull[4] : ''}`;
  const mHm = /(\d{2}:\d{2})/.exec(s);
  return mHm ? mHm[1] : s.slice(0, 16);
};

export function cleanSpatialTipText(raw) {
  return String(raw || '')
    .replace(/(?:VETO|GO)-\d+[：:]\s*/g, '')
    .replace(/处于\s*G2\s*/g, '处于')
    .replace(/（命中\s*G4\s*负共振陷阱）/g, '')
    .replace(/命中\s*G3\s*/g, '命中')
    .replace(/\bG[1-4](?:_SINGLE)?\s*/g, '')
    .replace(/（\+\d+(?:\.\d+)?分）|[，,]\s*\+\d+(?:\.\d+)?分/g, '')
    .replace(/精选Top30/g, '精选池')
    .trim();
}

export function cleanUiReason(raw, fb = '暂无分时数据') {
  const s = String(raw || '').trim();
  if (!s) return fb;
  if (/(?:eltdx|qmt|adhoc_ttl|\/api\/|sqlite|duckdb|minute_bars|live_quotes|empty_code|traceback|exception)/i.test(s)) {
    return '分时行情暂不可用';
  }
  return cleanSpatialTipText(s) || fb;
}

export function reorderIds(list, fromId, toId) {
  const arr = Array.isArray(list) ? list.slice() : [];
  const fi = arr.indexOf(fromId), ti = arr.indexOf(toId);
  if (fi < 0 || ti < 0 || fi === ti) return arr;
  const [picked] = arr.splice(fi, 1);
  arr.splice(ti, 0, picked);
  return arr;
}

export function stepIdOrder(list, targetId, delta) {
  const arr = Array.isArray(list) ? list.slice() : [];
  const idx = arr.indexOf(targetId);
  const next = idx + delta;
  if (idx < 0 || next < 0 || next >= arr.length) return arr;
  const tmp = arr[idx];
  arr[idx] = arr[next];
  arr[next] = tmp;
  return arr;
}

export function normalizeColumnPrefs(savedOrder, savedHidden) {
  const seen = new Set();
  const order = [];
  for (const id of (Array.isArray(savedOrder) ? savedOrder : [])) {
    if (COL_MAP.has(id) && !seen.has(id)) { seen.add(id); order.push(id); }
  }
  for (const id of DEFAULT_COL_ORDER) {
    if (!seen.has(id)) { seen.add(id); order.push(id); }
  }
  const hiddenSet = new Set((Array.isArray(savedHidden) ? savedHidden : []).filter((id) => COL_MAP.has(id)));
  if (hiddenSet.size >= order.length) hiddenSet.delete(order[0]);
  const activeCols = order.filter((id) => !hiddenSet.has(id)).map((id) => COL_MAP.get(id));
  return { order, hidden: Array.from(hiddenSet), activeCols };
}

/**
 * 提取自选池自身的股票分组与动态「最近选股」虚拟分组，并按用户保存顺序与顶栏置顶偏好归一。
 */
export function normalizeWatchGroups(doc, savedOrder, savedPins, recentMeta = null) {
  const seenStocks = new Set();
  for (const it of (Array.isArray(doc?.items) ? doc.items : [])) {
    if (it && it.kind === 'stock' && it.code) seenStocks.add(String(it.code).trim().toUpperCase());
  }
  const recent = recentMeta || resolveRecentSelection(doc, null);
  const hitMmdd = (recent.count > 0 && recent.mmdd) ? String(recent.mmdd) : '';
  const recentRawName = hitMmdd ? `最近选股 · ${hitMmdd}` : '最近选股';
  const rawMap = new Map([
    ['', { id: '', rawName: '全部分组', count: seenStocks.size, mmdd: '', dynamic: false }],
    [RECENT_SEL_GROUP_ID, { id: RECENT_SEL_GROUP_ID, rawName: recentRawName, count: recent.count || 0, mmdd: hitMmdd, dynamic: true }],
  ]);
  for (const g of (Array.isArray(doc?.groups) ? doc.groups : [])) {
    if (g && g.kind === 'stock' && g.id) {
      const id = String(g.id).trim();
      if (id && !rawMap.has(id)) {
        rawMap.set(id, { id, rawName: String(g.name || id).trim(), count: finite(g.count) ?? 0, mmdd: extractMmddOfGroup(g, id), dynamic: false });
      }
    }
  }
  const normSaved = Array.isArray(savedOrder) ? savedOrder.map((x) => String(x ?? '')) : [];
  const knownRecent = normSaved.includes(RECENT_SEL_GROUP_ID);
  const seen = new Set(), orderedIds = [];
  for (const k of normSaved) {
    if (rawMap.has(k) && !seen.has(k)) { seen.add(k); orderedIds.push(k); }
  }
  if (normSaved.length && !seen.has(RECENT_SEL_GROUP_ID)) {
    seen.add(RECENT_SEL_GROUP_ID);
    const allIdx = orderedIds.indexOf('');
    orderedIds.splice(allIdx >= 0 ? allIdx + 1 : 0, 0, RECENT_SEL_GROUP_ID);
  }
  for (const k of rawMap.keys()) {
    if (!seen.has(k)) { seen.add(k); orderedIds.push(k); }
  }
  const hasSavedPins = Array.isArray(savedPins);
  const defaultPins = orderedIds.filter((id) => id === '' || id === RECENT_SEL_GROUP_ID || (rawMap.get(id)?.count ?? 0) > 0).slice(0, 5);
  const pinSet = new Set(
    (hasSavedPins ? savedPins.map((x) => String(x ?? '')) : defaultPins).filter((id) => rawMap.has(id)),
  );
  if (hasSavedPins && !knownRecent) pinSet.add(RECENT_SEL_GROUP_ID);
  const groups = orderedIds.map((id) => {
    const g = rawMap.get(id);
    const label = `${g.rawName}${g.count != null ? ` (${g.count})` : ''}`;
    return { id, rawName: g.rawName, count: g.count, mmdd: g.mmdd, dynamic: g.dynamic, name: label, pinned: pinSet.has(id) };
  });
  return { order: orderedIds, pins: Array.from(pinSet), groups, recent };
}

/**
 * A 股交易时钟状态机（P0-1.3）：
 * 仅在连续竞价时段（09:25–11:32、12:58–15:02）且 !docHidden 且 tabActive 且 !replay 时允许轮询。
 */
export function classifyWatchClock(opt = {}) {
  const d = (opt.now instanceof Date) ? opt.now : new Date();
  const alive = opt.alive !== false, tabActive = !!opt.tabActive, docHidden = !!opt.docHidden, replay = !!opt.replay;
  const serverPhase = String(opt.serverPhase || '').trim().toLowerCase();
  const frozenClose = !!opt.frozenClose;
  if (replay) return { phase: 'replay', label: '回放定格', allowPoll: false, frozen: true, reason: 'sim-replay' };
  const wd = d.getDay();
  if (wd === 0 || wd === 6 || serverPhase === 'non_trading' || serverPhase === 'holiday' || serverPhase === 'weekend') {
    return { phase: 'non_trading', label: '非交易日', allowPoll: false, frozen: true, reason: 'non-trading-day' };
  }
  const hm = d.getHours() * 60 + d.getMinutes();
  if (hm < 565) return { phase: 'pre_open', label: '盘前定格', allowPoll: false, frozen: true, reason: 'pre-open' };
  if (hm > 692 && hm < 778) return { phase: 'lunch', label: '午休', allowPoll: false, frozen: true, reason: 'lunch-break' };
  if (hm > 902 || frozenClose || serverPhase === 'post_close_solidified') {
    return { phase: 'post_close', label: '盘后定格', allowPoll: false, frozen: true, reason: 'post-close' };
  }
  const canPoll = alive && tabActive && !docHidden;
  const why = !alive ? 'unmounted' : (!tabActive ? 'tab-inactive' : (docHidden ? 'doc-hidden' : 'continuous-session'));
  return { phase: 'trading', label: '交易中', allowPoll: canPoll, frozen: false, reason: why };
}

export function prevTradingDayOf(tradeDate8, calendarDates = []) {
  const td = normDate8(tradeDate8);
  if (!td) return '';
  const sorted = Array.from(new Set((calendarDates || []).map(normDate8).filter((x) => x.length === 8))).sort();
  const prior = sorted.filter((x) => x < td);
  if (prior.length) return prior[prior.length - 1];
  const dt = new Date(Number(td.slice(0, 4)), Number(td.slice(4, 6)) - 1, Number(td.slice(6, 8)));
  if (Number.isNaN(dt.getTime())) return '';
  do { dt.setDate(dt.getDate() - 1); } while (dt.getDay() === 0 || dt.getDay() === 6);
  return `${dt.getFullYear()}${String(dt.getMonth() + 1).padStart(2, '0')}${String(dt.getDate()).padStart(2, '0')}`;
}

export function detectCrossDayXdxr(opt = {}) {
  if (opt.explicitXdxr === true) return true;
  const entryD8 = normDate8(opt.entryDate8), tradeD8 = normDate8(opt.tradeDate8);
  if (Array.isArray(opt.xdxrDates) && opt.xdxrDates.length) {
    const hit = opt.xdxrDates.map(normDate8).some((d) => d && (entryD8 ? (d > entryD8 && (!tradeD8 || d <= tradeD8)) : (d === tradeD8)));
    if (hit) return true;
  }
  if (!entryD8 || !tradeD8 || tradeD8 <= entryD8) return false;
  const base = finite(opt.prevRawClose ?? opt.baselineClose), pre = finite(opt.preClose);
  if (base != null && base > 0 && pre != null && pre > 0) {
    const tol = Math.max(0.015, base * 0.0015);
    if (Math.abs(pre - base) > tol) return true;
  }
  return false;
}

export function isEtfOrIndexCode(code) {
  const m = /^(\d{6})(?:\.(SH|SZ|BJ))?$/.exec(String(code || '').trim().toUpperCase());
  if (!m) return false;
  const c6 = m[1], mkt = m[2] || '';
  if (c6.startsWith('880')) return mkt === '' || mkt === 'SH';
  if ((mkt === 'SH' || mkt === '') && /^(?:51|52|56|58)/.test(c6)) return true;
  if (mkt === 'SH' && c6.startsWith('000')) return true;
  if ((mkt === 'SZ' || mkt === '') && c6.startsWith('15')) return true;
  return mkt === 'SZ' && c6.startsWith('399');
}

function resolveLevelMeta(code, price, levelsMap, holdingsMap, rowDefense = null) {
  const c6 = code6(code);
  const lv = (levelsMap && (levelsMap[code] || levelsMap[c6])) || null;
  if (lv) {
    const lvPx = finite(lv.price);
    const dist = (price != null && price > 0 && lvPx != null && lvPx > 0) ? ((price / lvPx - 1) * 100) : finite(lv.distance_pct);
    if (dist != null) {
      const broken = lv.effective === false || (lv.level_type === 'stop_loss' && dist < 0);
      const near = !broken && Math.abs(dist) <= 2.0;
      const lbl = LV_LABELS[lv.level_type] || lv.level_type || '关键位';
      const txt = `${broken ? '破 ' : ''}${dist >= 0 ? '+' : ''}${dist.toFixed(1)}%`;
      return { text: txt, cls: broken ? 'is-broken' : (near ? 'is-near' : ''), tip: `${lbl} ${lvPx != null ? num(lvPx, 2) : ''}（距离 ${txt}）`.trim(), dist, broken };
    }
  }
  const hold = (holdingsMap && (holdingsMap[code] || holdingsMap[c6])) || null;
  if (hold && finite(hold.dist_stop_pct) != null) {
    const d = Number(hold.dist_stop_pct), broken = d < 0, near = !broken && Math.abs(d) <= 2.0;
    const txt = `${broken ? '破 ' : ''}${d >= 0 ? '+' : ''}${d.toFixed(1)}%`;
    return { text: txt, cls: broken ? 'is-broken' : (near ? 'is-near' : ''), tip: `持仓止损锚距离 ${txt}`, dist: d, broken };
  }
  if (rowDefense && finite(rowDefense.distance_pct) != null) {
    const d = Number(rowDefense.distance_pct), broken = rowDefense.status === 'broken_all' || d < 0, near = !broken && Math.abs(d) <= 2.0;
    const txt = `${broken ? '破 ' : ''}${d >= 0 ? '+' : ''}${d.toFixed(1)}%`;
    return { text: txt, cls: broken ? 'is-broken' : (near ? 'is-near' : ''), tip: `${rowDefense.label || '防线'}距离 ${txt}`, dist: d, broken };
  }
  return { text: '—', cls: '', tip: '', dist: null, broken: false };
}

function extractSpatialAndBadges(item, lvBroken) {
  const pills = [], hasRisk = !!(item?.risk_badge && (item.risk_badge.level === 'bad' || item.risk_badge.bad)), muteBuy = hasRisk || !!lvBroken;
  const sb = item?.spatial_badge, sp = item?.spatial_resonance;
  if (sb?.active && sb.label) {
    const isVeto = sb.kind === 'veto' || sb.tone === 'warn';
    pills.push({ label: String(sb.label), cls: isVeto ? 'is-sp-veto' : (sb.tone === 'up' ? 'is-sp-up' : 'is-sp-acc') + (!isVeto && muteBuy ? ' is-muted' : ''), tip: cleanSpatialTipText(sb.tip || sb.label) });
  } else if (sp?.vetoed) {
    pills.push({ label: String(sp.veto_badge || '降观察'), cls: 'is-sp-veto', tip: cleanSpatialTipText(sp.veto_reason || '空间压制观察') });
  } else if (Array.isArray(sp?.badges) && sp.badges[0]?.label) {
    pills.push({ label: String(sp.badges[0].label), cls: 'is-sp-up' + (muteBuy ? ' is-muted' : ''), tip: cleanSpatialTipText(sp.badges[0].tip || sp.badges[0].desc || sp.badges[0].label) });
  }
  const seen = new Set(pills.map((p) => p.label));
  for (const b of [item?.badge, ...(Array.isArray(item?.badges) ? item.badges : [])]) {
    if (pills.length >= 2) break;
    if (b?.label && !seen.has(b.label)) {
      seen.add(b.label);
      pills.push({ label: String(b.label), cls: 'is-sig' + (muteBuy ? ' is-muted' : ''), tip: cleanSpatialTipText(b.desc || b.label) });
    }
  }
  return pills;
}

const fmtP5Cls = (p5) => p5 == null ? 'is-mut' : (p5 >= 1.0 ? 'is-hot' : (p5 <= -1.0 ? 'is-cold' : (p5 > 0 ? 'is-up' : (p5 < 0 ? 'is-dn' : 'is-mut'))));
const fmtVrCls = (vr) => !(vr != null && vr > 0) ? 'is-mut' : (vr >= 1.8 ? 'is-hot' : (vr < 0.7 ? 'is-mut' : ''));

export function normalizeWatchlistRows(doc, opt = {}) {
  const items = Array.isArray(doc?.items) ? doc.items : [];
  const gFilter = String(opt.groupId || '').trim();
  const bench = finite(opt.benchPct);
  const metricsMap = opt.metricsMap || {};
  const rows = [], seen = new Set();

  for (const it of items) {
    if (!it || it.kind !== 'stock') continue;
    const code = String(it.code || '').trim().toUpperCase();
    if (!code) continue;
    const igs = Array.isArray(it.groups) && it.groups.length ? it.groups : (it.group ? [it.group] : []);
    if (gFilter && !igs.includes(gFilter)) continue;
    if (seen.has(code)) continue;
    seen.add(code);

    const c6 = code6(code);
    const q = it.quote || {};
    const mx = metricsMap[code] || metricsMap[c6] || {};
    const rawPx = finite(q.price), pre = finite(q.pre_close ?? q.prev_close);
    const susp = it.suspended === true || q.suspended === true || !(rawPx != null && rawPx > 0);
    const xdxrUnaligned = !susp && (it.xdxr === true || q.xdxr === true) && !(pre != null && pre > 0);

    let chg = !susp && !xdxrUnaligned ? finite(q.change_pct ?? q.pct) : null;
    if (chg == null && !susp && !xdxrUnaligned && rawPx != null && pre != null && pre > 0) chg = ((rawPx / pre) - 1) * 100;
    const effChg = (!susp && !xdxrUnaligned && chg != null && (pre == null || pre > 0)) ? chg : null;

    const p5 = (!susp && !xdxrUnaligned) ? (finite(mx.pct_5m) ?? finite(q.pct_5m)) : null;
    const vr = !susp ? (finite(mx.vol_ratio) ?? finite(q.vol_ratio ?? q.vr)) : null;
    const amt = !susp && finite(q.amount) > 0 ? Number(q.amount) : null;
    const rs = (effChg != null && bench != null) ? (effChg - bench) : null;
    const lv = resolveLevelMeta(code, susp ? null : rawPx, opt.levelsMap, opt.holdingsMap);
    const isHold = igs.includes('stock_holdings') || Boolean(opt.holdingsMap && (opt.holdingsMap[code] || opt.holdingsMap[c6]));
    const rawNm = String(it.name || '').trim(), note = lookupWatchNote(opt.notesMap, code);

    rows.push({
      code, code6: c6, name: (!rawNm || rawNm.toUpperCase() === code) ? c6 : rawNm, note,
      groups: igs, dotCls: isHold ? 'is-hold' : '',
      price: susp ? null : rawPx, preClose: (pre != null && pre > 0) ? pre : null,
      priceText: susp ? '—' : num(rawPx, 2),
      chgPct: effChg,
      chgText: xdxrUnaligned ? '除权·—' : (effChg != null ? pct(effChg, 2) : '—'),
      chgCls: xdxrUnaligned ? 'is-xdxr' : (effChg > 0 ? 'is-up' : (effChg < 0 ? 'is-dn' : '')),
      p5Pct: p5, p5Text: p5 != null ? `${p5 > 0 ? '+' : ''}${p5.toFixed(2)}%` : '—', p5Cls: fmtP5Cls(p5),
      vrVal: (vr != null && vr > 0) ? vr : null, vrText: (vr != null && vr > 0) ? vr.toFixed(2) : '—', vrCls: fmtVrCls(vr),
      rsPct: rs, rsText: rs != null ? `${rs > 0 ? '+' : ''}${rs.toFixed(2)}%` : '—',
      rsCls: rs > 0 ? 'is-up' : (rs < 0 ? 'is-dn' : 'is-mut'),
      amount: amt, amountText: amt != null ? fmtStockAmount(amt) : '—',
      pills: extractSpatialAndBadges(it, lv.broken),
      lv, suspended: susp, xdxr: xdxrUnaligned,
      quoteAsof: String(q.asof || doc?.quote_asof || ''),
    });
  }
  return rows;
}

export function normalizeSelectionRows(doc, quotesDoc, opt = {}) {
  const rawGroups = Array.isArray(doc?.groups) ? doc.groups.slice() : [];
  if (doc?.leader_pullback_watch && Array.isArray(doc.leader_pullback_watch.rows)) rawGroups.push(doc.leader_pullback_watch);
  const gFilter = String(opt.groupId || '').trim(), bench = finite(opt.benchPct), metricsMap = opt.metricsMap || {};
  const qMap = (quotesDoc && typeof quotesDoc.quotes === 'object' && quotesDoc.quotes) || {};
  const hasLiveBatch = quotesDoc != null && typeof quotesDoc === 'object' && Object.keys(qMap).length > 0;
  const hasLiveData = hasLiveBatch || Boolean(doc?.meta?.live_pct_applied);
  const snapDate8 = normDate8(opt.usePoolItems ? (doc?.pool?.date || doc?.date || doc?.meta?.active_date) : (doc?.date || doc?.meta?.active_date || doc?.meta?.signal_date));
  const tradeDate8 = normDate8(quotesDoc?.trade_date || doc?.meta?.live_trade_date || (hasLiveData ? opt.fallbackTradeDate8 : '') || snapDate8);
  const prevTradeD8 = prevTradingDayOf(tradeDate8, opt.calendarDates);
  const trackingMap = (doc?.meta && typeof doc.meta.tracking === 'object' && doc.meta.tracking) || {};

  const snapByCode = new Map();
  for (const g of rawGroups) {
    if (!g || !Array.isArray(g.rows)) continue;
    const gKey = String(g.key || g.name || '').trim();
    if (gFilter && gKey !== gFilter) continue;
    for (const r of g.rows) {
      if (!r || typeof r !== 'object') continue;
      const code = normStockCode(r.code || r.ts_code || r.code6);
      if (code && !snapByCode.has(code)) snapByCode.set(code, { ...r, code, _gkeys: [gKey] });
    }
  }
  const byCode = new Map();
  if (opt.usePoolItems && Array.isArray(doc?.pool?.items) && doc.pool.items.length) {
    for (const it of doc.pool.items) {
      const code = normStockCode(it?.code || it?.ts_code || it?.code6);
      if (!code || byCode.has(code)) continue;
      const rich = snapByCode.get(code) || {};
      byCode.set(code, { ...rich, ...it, name: it?.name || rich.name || '', code, _gkeys: rich._gkeys || ['pool'] });
    }
  } else {
    snapByCode.forEach((v, k) => byCode.set(k, v));
  }

  const rows = [];
  for (const [code, r] of byCode.entries()) {
    const c6 = code6(code), tk = trackingMap[code] || trackingMap[c6] || {}, lq = qMap[code] || qMap[c6] || null;
    const mx = metricsMap[code] || metricsMap[c6] || {};
    const entryD8 = normDate8(r.entry_date || tk.entry_date || snapDate8);
    const entryPx = finite(r.entry_price ?? tk.entry_price ?? (!doc?.meta?.live_pct_applied ? (r.close ?? r.price) : null));
    const isCrossDay = Boolean(entryD8 && tradeDate8 && tradeDate8 > entryD8);
    const lqPx = finite(lq?.last ?? lq?.price), lqPre = finite(lq?.pre ?? lq?.pre_close);
    const lqVol = finite(lq?.vol ?? lq?.volume), lqAmt = finite(lq?.amount);
    const suspFromQuote = lq != null && ((lq.suspended === true) || (lqVol != null && lqVol <= 0 && (lqAmt == null || lqAmt <= 0)) || !(lqPx > 0));
    const missingFromLiveBatch = isCrossDay && hasLiveBatch && lq == null;
    const fallbackPx = (isCrossDay && hasLiveData)
      ? (lqPx ?? ((tk.suspended || missingFromLiveBatch) ? null : finite(r.curr_price ?? tk.curr_price)))
      : (lqPx ?? finite(r.curr_price ?? tk.curr_price ?? r.price ?? r.close));
    const prevRawClose = finite(opt.prevCloseMap?.[code] ?? opt.prevCloseMap?.[c6] ?? r.prev_raw_close ?? r.raw_close ?? r.prev_close_raw ?? (entryD8 && entryD8 === prevTradeD8 ? r.close : null));
    const hasXdxr = detectCrossDayXdxr({
      entryDate8: entryD8, tradeDate8, prevTradeDate8: prevTradeD8, prevRawClose, preClose: lqPre,
      explicitXdxr: Boolean(r.xdxr || r.has_xdxr || lq?.xdxr), xdxrDates: r.xdxr_dates || opt.xdxrMap?.[code],
    });
    const susp = r.suspended === true || tk.suspended === true || suspFromQuote || (!hasXdxr && missingFromLiveBatch) || !(fallbackPx != null && fallbackPx > 0);
    let chgPct = null, chgText = hasXdxr ? '除权·—' : '—', chgCls = hasXdxr ? 'is-xdxr' : '', crossText = '', crossXdxr = hasXdxr;
    if (!susp) {
      if (lqPre != null && lqPre > 0) {
        chgPct = finite(lq?.pct) ?? (((fallbackPx / lqPre) - 1) * 100);
        if (isCrossDay && hasXdxr) { crossText = '除权·—'; crossXdxr = true; }
        else if (isCrossDay && entryPx != null && entryPx > 0 && entryD8 !== prevTradeD8) {
          const sp = ((fallbackPx / entryPx) - 1) * 100;
          crossText = `累${sp >= 0 ? '+' : ''}${sp.toFixed(1)}%`;
        }
      } else if (isCrossDay) {
        if (hasXdxr) { chgText = '除权·—'; chgCls = 'is-xdxr'; crossXdxr = true; }
        else if (!hasLiveBatch && (doc?.meta?.live_pct_applied || !hasLiveData) && finite(r.pct) != null) chgPct = Number(r.pct);
      } else chgPct = finite(lq?.pct ?? r.pct);
      if (chgPct != null) { chgText = pct(chgPct, 2); chgCls = chgPct > 0 ? 'is-up' : (chgPct < 0 ? 'is-dn' : ''); }
    }
    const p5 = (!susp && !(hasXdxr && chgPct == null)) ? (finite(mx.pct_5m) ?? finite(lq?.pct_5m) ?? finite(r.pct_5m)) : null;
    const vr = !susp ? (finite(mx.vol_ratio) ?? finite(lq?.vol_ratio ?? lq?.vr) ?? finite(r.vol_ratio)) : null;
    const amt = !susp ? (lqAmt != null && lqAmt > 0 ? lqAmt : (finite(r.amount) > 0 ? Number(r.amount) : null)) : null;
    const rs = (chgPct != null && bench != null) ? (chgPct - bench) : null;
    const lv = resolveLevelMeta(code, susp ? null : fallbackPx, opt.levelsMap, opt.holdingsMap, r.defense);
    const isHold = Boolean(opt.holdingsMap && (opt.holdingsMap[code] || opt.holdingsMap[c6]));
    const rawNm = String(r.name || '').trim(), note = lookupWatchNote(opt.notesMap, code);
    rows.push({
      code, code6: c6, name: (!rawNm || rawNm.toUpperCase() === code) ? c6 : rawNm, note,
      groups: r._gkeys || [], dotCls: isHold ? 'is-hold' : '',
      price: susp ? null : fallbackPx, preClose: (lqPre != null && lqPre > 0) ? lqPre : null,
      priceText: susp ? '—' : num(fallbackPx, 2), chgPct, chgText, chgCls, crossText, crossXdxr,
      p5Pct: p5, p5Text: p5 != null ? `${p5 > 0 ? '+' : ''}${p5.toFixed(2)}%` : '—', p5Cls: fmtP5Cls(p5),
      vrVal: (vr != null && vr > 0) ? vr : null, vrText: (vr != null && vr > 0) ? vr.toFixed(2) : '—', vrCls: fmtVrCls(vr),
      rsPct: rs, rsText: rs != null ? `${rs > 0 ? '+' : ''}${rs.toFixed(2)}%` : '—', rsCls: rs > 0 ? 'is-up' : (rs < 0 ? 'is-dn' : 'is-mut'),
      amount: amt, amountText: amt != null ? fmtStockAmount(amt) : '—',
      pills: extractSpatialAndBadges(r, lv.broken), lv, suspended: susp, xdxr: hasXdxr,
      quoteAsof: String(quotesDoc?.asof || doc?.meta?.live_asof || snapDate8 || ''),
    });
  }
  return rows;
}

export function resolveIntradayPreClose(payload, snapshotQuote) {
  const snapPre = finite(snapshotQuote?.preClose ?? snapshotQuote?.pre_close ?? snapshotQuote?.pre);
  const payDate8 = normDate8(payload?.date);
  const snapDate8 = normDate8(snapshotQuote?.quoteAsof ?? snapshotQuote?.asof ?? snapshotQuote?.trade_date);
  if (snapPre != null && snapPre > 0 && (!payDate8 || !snapDate8 || payDate8 === snapDate8)) return snapPre;
  const payPre = finite(payload?.pre_close ?? payload?.prev_close);
  return (payPre != null && payPre > 0) ? payPre : ((snapPre != null && snapPre > 0) ? snapPre : null);
}

function defaultSlots241() {
  const out = [];
  const hhmm = (m) => `${String(Math.floor(m / 60)).padStart(2, '0')}:${String(m % 60).padStart(2, '0')}`;
  for (let m = 570; m <= 690; m += 1) out.push(hhmm(m));
  for (let m = 781; m <= 900; m += 1) out.push(hhmm(m));
  return out;
}

export function buildStockIntradayModel(payload, snapshotQuote, w = WATCH_VIEW_W, priceH = WATCH_PRICE_H, volH = WATCH_VOL_H) {
  const p = (payload && typeof payload === 'object') ? payload : {};
  const slots = (Array.isArray(p.session?.slots) && p.session.slots.length) ? p.session.slots.slice() : defaultSlots241();
  const preClose = resolveIntradayPreClose(p, snapshotQuote);
  const byT = Object.create(null);
  (Array.isArray(p.points) ? p.points : []).forEach((pt) => { if (pt?.t) byT[String(pt.t).slice(-5)] = pt; });

  const slotPoints = [];
  let maxDevPct = 0, maxAmt = 0, filled = 0, firstIdx = -1, lastIdx = -1, lastPt = null, cLo = null, cHi = null;
  slots.forEach((t, i) => {
    const pt = byT[t], c = pt ? finite(pt.close) : null, rawAvg = pt ? finite(pt.avg) : null;
    const amt = pt ? (finite(pt.amount) ?? finite(pt.volume) ?? 0) : 0;
    if (c != null && c > 0) {
      filled += 1;
      if (firstIdx < 0) firstIdx = i;
      lastIdx = i;
      if (cLo == null || c < cLo) cLo = c;
      if (cHi == null || c > cHi) cHi = c;
    }
    if (amt > maxAmt) maxAmt = amt;
    slotPoints.push({ t, close: (c != null && c > 0) ? c : null, rawAvg, amount: amt > 0 ? amt : 0 });
  });

  if (!filled || !(preClose > 0)) {
    return { ok: false, reason: cleanUiReason(p.reason, '暂无分时数据'), preClose, slots, slotPoints: [], priceD: '', avgD: '', areaD: '', volUpD: '', volDnD: '', halfPct: MIN_STOCK_HALF_PCT, lo: 0, hi: 0, lastPt: null, date: String(p.date || '') };
  }

  slotPoints.forEach((sp) => {
    const a = sp.rawAvg;
    sp.avg = (a != null && a > 0 && cLo != null && a >= cLo * 0.8 && a <= cHi * 1.2) ? a : null;
    if (sp.close != null) {
      sp.pct = ((sp.close / preClose) - 1) * 100;
      maxDevPct = Math.max(maxDevPct, Math.abs(sp.pct));
      lastPt = sp;
    } else sp.pct = null;
    if (sp.avg != null) maxDevPct = Math.max(maxDevPct, Math.abs(((sp.avg / preClose) - 1) * 100));
  });

  const codeStr = String(p.code || snapshotQuote?.code || '');
  const minHalf = isEtfOrIndexCode(codeStr) ? MIN_ETF_HALF_PCT : MIN_STOCK_HALF_PCT;
  const halfPct = Math.max(minHalf, Math.ceil(Math.max(minHalf, maxDevPct * 1.1) * 100) / 100);
  const lo = preClose * (1 - halfPct / 100), hi = preClose * (1 + halfPct / 100);

  const priceD = intradayPath(slotPoints, 'close', lo, hi, priceH, w);
  const avgD = intradayPath(slotPoints, 'avg', lo, hi, priceH, w);
  const n = slotPoints.length, midY = (priceH / 2).toFixed(2);
  let areaD = '';
  if (priceD && lastIdx > firstIdx && n > 1) {
    areaD = `${priceD} L${((lastIdx / (n - 1)) * w).toFixed(2)} ${midY} L${((firstIdx / (n - 1)) * w).toFixed(2)} ${midY} Z`;
  }

  const volUp = [], volDn = [];
  let prevC = preClose;
  for (let i = 0; i < n; i += 1) {
    const sp = slotPoints[i], up = sp.close != null ? (sp.close >= prevC) : true;
    if (sp.close != null) prevC = sp.close;
    if (maxAmt > 0 && sp.amount > 0) {
      const x = (n > 1 ? (i / (n - 1)) * w : 0).toFixed(1);
      const y = (volH - Math.max(0.8, (sp.amount / maxAmt) * volH)).toFixed(1);
      (up ? volUp : volDn).push(`M${x} ${volH}V${y}`);
    }
  }

  return {
    ok: true, date: String(p.date || ''), preClose, halfPct, lo, hi, slots, slotPoints,
    priceD, avgD, areaD, volUpD: volUp.join(' '), volDnD: volDn.join(' '), filled, lastIdx, lastPt,
  };
}

export function buildAnchorMiniPath(values, centerVal, w = 64, h = 24) {
  const arr = Array.isArray(values) ? values.map(finite) : [];
  const valid = arr.filter((v) => v != null);
  if (valid.length < 2) return '';
  const base = finite(centerVal) ?? 0;
  let maxDev = 0.25;
  valid.forEach((v) => { maxDev = Math.max(maxDev, Math.abs(v - base) * 1.12); });
  return sparkPath(arr, base - maxDev, base + maxDev, h, w);
}
