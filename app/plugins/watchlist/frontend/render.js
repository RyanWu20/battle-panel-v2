// 自选池分组体检摘要条、高密度 7 列列表、Bento 三段式个股卡与跨池身份微标渲染
import { ALL_STOCK_GID, esc, code6, num, pct, fmtAmtYi, signCls, DOT_CLS, LV_CN, MOD } from './css.js';

const REGIME_ORD = { '多': 4, '偏多': 3, '偏空': 2, '空': 1 };
const WAVE_PILL = { 1: { cls: 'good', txt: '1波建仓' }, 2: { cls: 'core', txt: '2波鱼身' }, 3: { cls: 'warn', txt: '3波鱼尾' } };
const CORE_HIGHLIGHTS = new Set(['流畅中军', '板块核心']);

export const FILTER_LABELS = { bad: '红灯', buy: '买点', near: '近防线', core: 'S/A核心' };
export const itemGroupsOf = (x) => (Array.isArray(x && x.groups) && x.groups.length ? x.groups : (x && x.group ? [x.group] : []));
export const hintOf = (code) => { const c6 = code6(code); return (c6 && MOD.hints && MOD.hints.map && MOD.hints.map[c6]) || null; };
export const isRiskHit = (hit) => !!(hit && Array.isArray(hit[2]) && hit[2].some((a) => a && a[0] === 'bad'));
export const isCoreHit = (hit) => !!hit && (hit[6] === 'S' || hit[6] === 'A' || hit[9] === 'core');
export const isMmddGroup = (g) => !!g && g.kind === 'stock' && /^(0[1-9]|1[0-2])(0[1-9]|[12]\d|3[01])$/.test(String(g.name || '').trim());
export const fmtMmddName = (nm) => { const s = String(nm || '').trim(); return /^(0[1-9]|1[0-2])(0[1-9]|[12]\d|3[01])$/.test(s) ? `${s.slice(0, 2)}-${s.slice(2)}` : s; };

export const isNearLevel = (S, code) => {
  const lv = S.levels[code] || S.levels[code6(code)];
  return !!(lv && lv.distance_pct != null && isFinite(Number(lv.distance_pct)) && (lv.effective === false || Math.abs(Number(lv.distance_pct)) <= 2));
};
export function buildHintChips(hit, maxCount = 3) {
  if (!hit) return { hasData: false, hasBad: false, chips: [], extraCount: 0, overflowTip: '' };
  const alerts = Array.isArray(hit[2]) ? hit[2] : [], hasBad = alerts.some((a) => a && a[0] === 'bad'), all = [];
  const push = (cls, txt) => { if (txt && !all.some((x) => x.txt === txt)) all.push({ cls, txt }); };
  for (const kind of ['bad', 'warn']) for (const a of alerts) if (a && (kind === 'bad' ? a[0] === 'bad' : a[0] !== 'bad')) push(kind, a[1]);
  const wp = WAVE_PILL[Number(hit[1] || 0)];
  if (wp) push(wp.cls, wp.txt);
  if (!hasBad && Array.isArray(hit[3])) for (const hl of hit[3]) push(CORE_HIGHLIGHTS.has(hl) ? 'core' : 'good', hl);
  const take = (all.length === maxCount + 1 && String(all[maxCount].txt || '').length <= 3) ? all.length : maxCount;
  const overflow = all.slice(take);
  return { hasData: true, hasBad, chips: all.slice(0, take), extraCount: overflow.length, overflowTip: overflow.map((c) => c.txt).join(' · ') };
}
export function hintTip(hit) {
  if (!hit) return '暂无 v6 体检数据';
  const parts = [hit[4], (hit[7] != null && isFinite(Number(hit[7]))) ? ('板块核心分 ' + Number(hit[7]).toFixed(1) + (hit[8] ? '（板块第' + hit[8] + '名）' : '')) : ''].filter(Boolean);
  return parts.join('｜') || '平稳观察';
}
export const klineAttrs = (it) => 'data-role="kline" data-ctx="stock" data-open-kline="' + esc(it.code) + '" data-open-name="' + esc(it.name || '') + '" data-code="' + esc(it.code) + '" data-name="' + esc(it.name) + '"';
const sectorAttrs = (code, name) => 'data-role="sector" data-ctx="sector" data-open-amv="' + esc(code || '') + '" data-open-name="' + esc(name || '') + '" data-code="' + esc(code || '') + '" data-name="' + esc(name || '') + '"';
export function sectorLinksHtml(l2, tc, emptyHtml = '') {
  const mk = (code, name, tip, text) => '<span class="wl-sec-link" ' + sectorAttrs(code, name) + ' title="' + esc(tip) + '">' + esc(text) + '</span>';
  const base = l2 && l2.name ? mk(l2.code, l2.name, '点开板块详情：' + l2.name, l2.name) : emptyHtml;
  if (!tc || !tc.name || tc.name === (l2 && l2.name)) return base;
  const tip = (tc.is_implicit ? '隐性认领主线' : '市场定价实跟主线') + '：' + tc.name + '（20日相关 ' + (tc.ew20 != null ? tc.ew20 : '—') + (tc.driver_name ? ' · 联动 ' + tc.driver_name : '') + '）';
  return base + ' ' + mk(tc.code, tc.name, tip, (tc.is_implicit ? '隐性·' : '实跟·') + tc.name);
}

const FILTER_PRED = {
  bad: (_S, _it, hit) => isRiskHit(hit),
  buy: (_S, it) => (it.badges || []).length > 0,
  near: (S, it) => isNearLevel(S, it.code),
  core: (_S, _it, hit) => isCoreHit(hit),
};

export function filterGroupItems(S, items, isSec) {
  const pred = !isSec && S.filter ? FILTER_PRED[S.filter] : null;
  let out = pred ? items.filter((it) => pred(S, it, hintOf(it.code))) : items;
  const kw = String(S.q || '').trim().toLowerCase();
  if (kw) {
    const gmap = new Map(((S.data && S.data.groups) || []).map((g) => [g.id, g.name || '']));
    out = out.filter((it) => {
      const sec = it.sector || {}, l2n = (sec.l2 && sec.l2.name) || '', tcn = (sec.true_cluster && sec.true_cluster.name) || '';
      const gnames = itemGroupsOf(it).map((id) => gmap.get(id) || '').join(' ');
      return [it.code, it.name, l2n, tcn, gnames].some((s) => String(s || '').toLowerCase().includes(kw));
    });
  }
  return out;
}

export function summaryBarHtml(S, items, isSec) {
  if (isSec || !items.length) return '';
  const cnt = { bad: 0, buy: 0, near: 0, core: 0 };
  for (const it of items) { const hit = hintOf(it.code); for (const k of Object.keys(cnt)) if (FILTER_PRED[k](S, it, hit)) cnt[k] += 1; }
  const pill = (key, cls, label, count) => {
    const on = key ? (S.filter === key) : !S.filter;
    const dot = key ? `<i class="wl-sdot ${cls}" aria-hidden="true"></i>` : '';
    return '<button type="button" class="wl-sum-pill ' + cls + (on ? ' is-on' : '') + (key && !count ? ' is-zero' : '') + '" data-filter="' + key + '" aria-pressed="' + String(on) + '">' + dot + label + ' <b>' + count + '</b></button>';
  };
  return pill('', '', S.group === ALL_STOCK_GID ? '全池' : '本组', items.length) + '<span class="wl-sum-sep" aria-hidden="true">｜</span>'
    + pill('bad', 'is-bad', '红灯', cnt.bad) + pill('buy', 'is-buy', '买点', cnt.buy) + pill('near', 'is-near', '近防线', cnt.near) + pill('core', 'is-core', 'S/A核心', cnt.core)
    + (MOD.hints && MOD.hints.asof ? '<span class="wl-sum-asof" title="v6 打分与体检收盘口径">v6口径 ' + esc(MOD.hints.asof) + '</span>' : '');
}

export function buildLevelIndex(payload) {
  const out = {};
  for (const row of (payload && payload.items) || []) {
    const lvs = (row.key_levels || []).filter((k) => k && k.distance_pct != null && isFinite(Number(k.distance_pct)));
    if (!lvs.length) continue;
    const eff = lvs.filter((k) => k.effective !== false), near = (eff.length ? eff : lvs).reduce((a, b) => (Math.abs(Number(b.distance_pct)) <= Math.abs(Number(a.distance_pct)) ? b : a));
    if (row.code) out[row.code] = near;
    const bare = code6(row.code);
    if (bare && !out[bare]) out[bare] = near;
  }
  return out;
}

export function sinceAddedMeta(it) {
  const sa = it && it.since_added;
  const q = (it && it.quote) || {};
  const ep = (sa && sa.entry_price != null && isFinite(Number(sa.entry_price)) && Number(sa.entry_price) > 0) ? Number(sa.entry_price) : null;
  const qPx = (q.price != null && isFinite(Number(q.price)) && Number(q.price) > 0) ? Number(q.price) : null;
  const cp = qPx != null ? qPx : ((sa && sa.curr_price != null && isFinite(Number(sa.curr_price)) && Number(sa.curr_price) > 0) ? Number(sa.curr_price) : null);
  const pctVal = (ep != null && cp != null)
    ? ((cp / ep - 1) * 100)
    : ((sa && sa.pct != null && isFinite(Number(sa.pct))) ? Number(sa.pct) : null);
  const rawDate = String((sa && sa.entry_date) || (it && it.added_at) || '').trim();
  const shortDate = /^\d{4}-\d{2}-\d{2}/.test(rawDate) ? rawDate.slice(5, 10) : '';
  const hasPct = pctVal != null && isFinite(pctVal);
  const pctTxt = hasPct ? ((pctVal > 0 ? '+' : '') + pctVal.toFixed(2) + '%') : '—';
  const pctCls = hasPct ? (pctVal === 0 ? '' : signCls(pctVal)) : 'is-empty';
  const tip = hasPct && ep != null && cp != null
    ? (`基准 ${rawDate.slice(0, 10)} · ${num(ep, 2)} → ${num(cp, 2)}（前复权）`)
    : (rawDate ? (`入池 ${rawDate.slice(0, 10)} · 暂无前复权基准价`) : '缺入池日期，无法计算累计涨幅');
  return { pctVal: hasPct ? pctVal : null, pctTxt, pctCls, shortDate, tip };
}

export function sortedGroupItems(S, items, isSec) {
  if (!S.sort || S.sort.key === 'order') return items;
  const k = S.sort.key, mul = S.sort.dir === 'asc' ? 1 : -1;
  const valOf = (it) => {
    const q = it.quote || {};
    if (k === 'chg') return isSec ? it.pct : (q.price > 0 ? q.change_pct : null);
    if (k === 'since') return isSec ? null : sinceAddedMeta(it).pctVal;
    if (k === 'amt') return q.amount != null && isFinite(Number(q.amount)) ? Number(q.amount) : (it.flow != null && isFinite(Number(it.flow)) ? Math.abs(Number(it.flow)) * 1e8 : null);
    if (k === 'regime') return REGIME_ORD[it.regime] || 0;
    if (k === 'score' || k === 'hint_tier') {
      const hit = hintOf(it.code);
      return k === 'score' ? ((hit && hit[5] != null) ? Number(hit[5]) : null) : ((hit && hit[0] != null) ? Number(hit[0]) * 1000 + (hit[5] != null ? Number(hit[5]) : 0) : null);
    }
    if (k === 'lv') {
      const lv = S.levels[it.code] || S.levels[code6(it.code)];
      return (!lv || lv.distance_pct == null) ? null : (lv.effective === false ? (-1000 + Math.abs(Number(lv.distance_pct))) : Math.abs(Number(lv.distance_pct)));
    }
    return it.order;
  };
  return items.slice().sort((a, b) => {
    const va = valOf(a), vb = valOf(b), na = va == null || !isFinite(Number(va)), nb = vb == null || !isFinite(Number(vb));
    return na && nb ? 0 : na ? 1 : nb ? -1 : (Number(va) - Number(vb)) * mul;
  });
}

function crossPoolTagsHtml(S, it, limit) {
  const gs = (S.data && S.data.groups) || [], gmap = new Map(gs.map((g) => [g.id, g]));
  const inAll = S.group === ALL_STOCK_GID;
  const cap = limit || (inAll ? 3 : 2);
  const picked = itemGroupsOf(it)
    .map((id) => gmap.get(id))
    .filter((g) => g && g.kind === 'stock' && (inAll || g.id !== S.group))
    .sort((a, b) => {
      const wOf = (g) => (g.id === 'stock_holdings' ? 0 : (/长期/.test(g.name) ? 1 : (isMmddGroup(g) ? 4 : (g.id === 'stock_default' ? 3 : 2))));
      return wOf(a) - wOf(b) || (Number(a.order) || 0) - (Number(b.order) || 0);
    });
  if (!picked.length) return '';
  const shown = picked.slice(0, cap), more = picked.length - shown.length;
  return shown.map((g) => {
    const lbl = isMmddGroup(g) ? ('选' + fmtMmddName(g.name)) : g.name;
    const hi = g.id === 'stock_holdings' || /长期/.test(g.name);
    return '<span class="wl-gtag' + (hi ? ' is-hold' : '') + '" data-jump-gid="' + esc(g.id) + '" title="归属「' + esc(g.name) + '」分组（点击切到该池）">' + esc(lbl) + '</span>';
  }).join('') + (more > 0 ? '<span class="wl-gtag" title="更多所属分组：' + esc(picked.slice(cap).map((g) => g.name).join(' / ')) + '">+' + more + '</span>' : '');
}

export function stockRowMeta(S, it, maxChips) {
  const q = it.quote || {}, hasQuote = !!(it.quote && q.price != null && isFinite(Number(q.price)) && Number(q.price) > 0);
  const sec = it.sector || {}, hit = hintOf(it.code), { hasData, hasBad, chips, extraCount, overflowTip } = buildHintChips(hit, maxChips);
  const c6 = code6(it.code), rawName = String(it.name || '').trim();
  const isCodeName = !rawName || rawName.toUpperCase() === c6.toUpperCase() || rawName.toUpperCase() === String(it.code || '').trim().toUpperCase();
  const dispName = isCodeName ? c6 : rawName, showSubCode = !isCodeName;
  const lv = S.levels[it.code] || S.levels[c6] || null;
  const hasLv = !!(lv && lv.distance_pct != null && isFinite(Number(lv.distance_pct)));
  const lvDist = hasLv ? Number(lv.distance_pct) : null, lvBroken = !!(hasLv && lv.effective === false), lvNear = !!(hasLv && !lvBroken && Math.abs(lvDist) <= 2);
  const lvCls = lvBroken ? 'is-broken' : (lvNear ? 'is-near' : 'is-calm');
  const distTxt = hasLv ? ((lvDist >= 0 ? '+' : '') + lvDist.toFixed(2) + '%') : '';
  const lvTip = hasLv ? ((LV_CN[lv.level_type] || lv.level_type || '关键位') + ' ' + num(lv.price, 2) + (lvBroken ? '（已跌破）' : '（距离 ' + distTxt + '）')) : '';
  const lvListHtml = hasLv
    ? '<div class="wl-lv-cell ' + lvCls + '" title="' + esc(lvTip) + '"><span class="wl-lv-top">' + esc(LV_CN[lv.level_type] || lv.level_type || '—') + ' <b>' + num(lv.price, 2) + '</b></span><span class="wl-lv-pct">' + (lvBroken ? '已破 ' : '') + distTxt + '</span></div>'
    : '<span class="wl-list-lv is-calm">—</span>';
  const lvCardHtml = hasLv
    ? '<span class="wl-card-lv ' + lvCls + '" title="' + esc(lvTip) + '"><span>' + esc(LV_CN[lv.level_type] || lv.level_type || '—') + '</span><b>' + num(lv.price, 2) + '</b><span>' + (lvBroken ? '破 ' : '') + distTxt + '</span></span>'
    : '';
  const rowHasBad = hasBad, muteBuy = rowHasBad || lvBroken;
  const scVal = (hit && hit[5] != null && isFinite(Number(hit[5]))) ? Number(hit[5]).toFixed(1) : '';
  const scGrade = (hit && hit[6]) ? String(hit[6]) : '';
  const baseTip = hasData ? hintTip(hit) : '';
  const tipStr = overflowTip ? ([baseTip, '更多提示：' + overflowTip].filter(Boolean).join('｜')) : baseTip;
  const secRank = (hit && hit[8] != null && Number(hit[8]) > 0) ? '<span class="wl-sec-rk" title="板块核心排名第 ' + esc(String(hit[8])) + ' 名">#' + esc(String(hit[8])) + '</span>' : '';
  const pxTxt = hasQuote ? num(q.price, 2) : '—', chgTxt = hasQuote && q.change_pct != null && isFinite(Number(q.change_pct)) ? pct(q.change_pct) : '—';
  const chgCls = hasQuote && q.change_pct != null && isFinite(Number(q.change_pct)) ? signCls(q.change_pct) : '';
  const hasAmt = q.amount != null && isFinite(Number(q.amount)) && Number(q.amount) > 0;
  const hasFlow = it.flow != null && isFinite(Number(it.flow)) && Math.abs(Number(it.flow)) >= 0.005;
  const amtMain = hasAmt ? fmtAmtYi(q.amount) : '—';
  const hasP5 = S.mode === 'live' && q.pct_5m != null && isFinite(Number(q.pct_5m));
  const amtSub = hasP5 ? ('5m ' + pct(q.pct_5m)) : (hasFlow ? ('主力 ' + (Number(it.flow) > 0 ? '+' : '') + Number(it.flow).toFixed(2) + '亿') : '');
  const amtSubCls = hasP5 ? signCls(q.pct_5m) : (hasFlow ? signCls(it.flow) : '');
  const ka = klineAttrs(it), qsrc = !hasQuote ? '暂无行情' : ((S.mode === 'live' && it.quote_source === 'live') ? '实时（tick_feed）' : ('收盘' + (q.asof ? ' · ' + String(q.asof).slice(0, 10) : '')));
  return { q, hasQuote, pxTxt, chgTxt, chgCls, amtMain, amtSub, amtSubCls, sec, secRank, hit, hasData, rowHasBad, lvBroken, muteBuy, lvListHtml, lvCardHtml, scVal, scGrade, tipStr, overflowTip, allChips: chips, extraCount, c6, dispName, showSubCode, ka, qsrc };
}

const buyBadgesHtml = (it, muteBuy, limit) => (it.badges || []).slice(0, limit).map((b) => {
  const desc = (b && b.desc) || '';
  const tip = muteBuy ? ('存在红灯或破防线风险，买点信号已降权｜' + desc) : desc;
  return '<span class="wl-bd' + (muteBuy ? ' is-muted' : '') + '" title="' + esc(tip) + '">' + esc(b && b.label) + '</span>';
}).join('');

const spatialBadgeHtml = (it, muteBuy) => {
  const sb = it && it.spatial_badge;
  if (!sb || !sb.active || !sb.label) return '';
  const isVeto = sb.kind === 'veto' || sb.tone === 'warn', muted = !isVeto && !!muteBuy;
  const toneCls = isVeto ? ' is-sp-veto' : (sb.tone === 'up' ? ' is-sp-up' : '');
  const rawTip = String(sb.tip || sb.label);
  const tip = muted ? ('存在红灯或破防线风险，空间共振信号已降权｜' + rawTip) : rawTip;
  return '<span class="wl-bd is-sp' + toneCls + (muted ? ' is-muted' : '') + '" title="' + esc(tip) + '">' + esc(sb.label) + '</span>';
};

export function stockCardHtml(S, it) {
  const m = stockRowMeta(S, it, 3), isCore = !m.rowHasBad && !m.lvBroken && isCoreHit(m.hit), fullTip = m.tipStr || '暂无 v6 体检数据';
  const scBadge = m.scVal ? '<span class="wl-card-sc" title="v6 通用打分"><b>' + esc(m.scVal) + '</b>' + (m.scGrade ? '<i class="wl-dsg g-' + esc(m.scGrade) + '">' + esc(m.scGrade) + '</i>' : '') + '</span>' : '';
  const crossHtml = crossPoolTagsHtml(S, it), subParts = (m.showSubCode ? '<span class="wl-cd is-link" ' + m.ka + ' title="点代码看 K 线">' + esc(m.c6) + '</span>' : '') + crossHtml;
  const eodRec = S.eod.get(it.code);
  const cachedChart = S.mode === 'live' ? S.live.has(it.code) : !!(eodRec && !eodRec.failed);
  const moreTag = m.extraCount > 0 ? '<span class="wl-htag more" title="更多提示：' + esc(m.overflowTip) + '">+' + m.extraCount + '</span>' : '';
  const hintsInner = m.allChips.map((c) => '<span class="wl-htag ' + c.cls + '">' + esc(c.txt) + '</span>').join('') + moreTag;
  const rmTip = S.group === ALL_STOCK_GID ? '从全部自选分组移出' : '从当前分组移出';
  return '<div class="wl-wc' + (m.lvBroken ? ' is-broken' : (m.rowHasBad ? ' is-risk' : (isCore ? ' is-core' : ''))) + '" draggable="true" data-ctx="stock" data-code="' + esc(it.code) + '" data-name="' + esc(m.dispName) + '" data-kind="stock" data-group="' + esc(S.group || it.group || '') + '">'
    + '<div class="wl-wc-top"><div class="wl-wc-id"><div class="wl-wc-id-row"><span class="wl-nm is-link" ' + m.ka + ' title="点名称看 K 线（' + esc(m.c6) + '）">' + esc(m.dispName) + '</span>' + buyBadgesHtml(it, m.muteBuy, 1) + spatialBadgeHtml(it, m.muteBuy) + '</div>'
    + (subParts ? '<div class="wl-wc-sub">' + subParts + '</div>' : '') + '</div>'
    + '<div class="wl-wc-px" title="' + esc(m.qsrc) + '"><div class="wl-wc-px-row"><span class="wl-price">' + m.pxTxt + '</span><span class="wl-chg ' + m.chgCls + '">' + m.chgTxt + '</span>'
    + '<span class="wl-wc-ops"><span class="wl-grip" aria-hidden="true" title="拖拽可改顺序 / 拖到分组标签换组">⋮⋮</span><button type="button" class="wl-x" data-role="remove" data-code="' + esc(it.code) + '" title="' + rmTip + '">✕</button></span></div></div></div>'
    + '<div class="wl-chart-box is-stock' + (cachedChart ? '' : ' is-pending') + '"><svg class="wl-main" viewBox="0 0 100 64" preserveAspectRatio="none" aria-hidden="true"></svg><svg class="wl-sub" viewBox="0 0 100 22" preserveAspectRatio="none" aria-hidden="true"></svg></div>'
    + '<div class="wl-wc-ft"><div class="wl-wc-meta">' + scBadge + m.lvCardHtml + '<span class="wl-wc-sec">' + sectorLinksHtml(m.sec.l2, m.sec.true_cluster) + m.secRank + '</span></div>'
    + '<div class="wl-wc-hints" title="' + esc(fullTip) + '">' + (hintsInner || '<span class="wl-hint-calm">' + (m.hit ? '平稳观察' : '—') + '</span>') + '</div></div></div>';
}

const listSparkInitialHtml = (S, code) => {
  const s = S.eod.get(code);
  if (!s) return '<line x1="4" y1="12" x2="84" y2="12" class="wl-lsp-wait"/>';
  if (s.failed) return '<text x="44" y="15" text-anchor="middle" class="wl-lsp-err" data-act="retry-spark">重试</text>';
  if (s.empty || !s.listHtml) return '<text x="44" y="15" text-anchor="middle" class="wl-empty">—</text>';
  return s.listHtml;
};

function listStockRowHtml(S, it, idx) {
  const m = stockRowMeta(S, it, 3);
  const secHtml = sectorLinksHtml(m.sec.l2, m.sec.true_cluster, '');
  let scoreCol;
  if (!m.scVal && !secHtml) {
    scoreCol = '<span class="wl-hint-calm">—</span>';
  } else {
    const scTop = m.scVal ? '<div class="wl-sc-top"><span class="wl-sc-val">' + esc(m.scVal) + '</span>' + (m.scGrade ? '<i class="wl-dsg g-' + esc(m.scGrade) + '">' + esc(m.scGrade) + '</i>' : '') + '</div>' : '';
    const secRow = secHtml ? '<div class="wl-sc-sec">' + secHtml + m.secRank + '</div>' : '';
    scoreCol = '<div class="wl-sc-cell">' + scTop + secRow + '</div>';
  }
  const moreTag = m.extraCount > 0 ? '<span class="wl-htag more" title="更多提示：' + esc(m.overflowTip) + '">+' + m.extraCount + '</span>' : '';
  const hintsCol = m.hasData
    ? (m.allChips.length ? '<div class="wl-hints" title="' + esc(m.tipStr) + '">' + m.allChips.map((c) => '<span class="wl-htag ' + c.cls + '">' + esc(c.txt) + '</span>').join('') + moreTag + '</div>' : '<span class="wl-hint-calm" title="' + esc(m.tipStr) + '">平稳观察</span>')
    : '<span class="wl-hint-calm">—</span>';
  const crossHtml = crossPoolTagsHtml(S, it), subRow = (m.showSubCode ? '<span class="wl-cd is-link" ' + m.ka + '>' + esc(m.c6) + '</span>' : '') + crossHtml;
  const rmTip = S.group === ALL_STOCK_GID ? '点击两次从全部自选分组移出' : '点击两次从当前分组移出';
  const sa = sinceAddedMeta(it);
  const saHtml = '<div class="wl-sa-cell" title="' + esc(sa.tip) + '"><span class="wl-sa-pct ' + sa.pctCls + '">' + esc(sa.pctTxt) + '</span>' + (sa.shortDate ? '<span class="wl-sa-dt">' + esc(sa.shortDate) + '</span>' : '') + '</div>';
  return '<tr class="wl-tr' + (m.lvBroken ? ' is-broken' : '') + (m.rowHasBad ? ' is-risk' : '') + '" draggable="true" data-ctx="stock" data-code="' + esc(it.code) + '" data-name="' + esc(m.dispName) + '" data-kind="stock" data-group="' + esc(S.group || it.group || '') + '">'
    + '<td><div class="wl-stk-cell"><div class="wl-stk-top"><span class="wl-nm is-link" ' + m.ka + '>' + esc(m.dispName) + '</span>' + buyBadgesHtml(it, m.muteBuy, 2) + spatialBadgeHtml(it, m.muteBuy) + '</div>'
    + (subRow ? '<div class="wl-stk-sub">' + subRow + '</div>' : '') + '</div></td>'
    + '<td class="n"><div class="wl-px-cell" title="' + esc(m.qsrc) + '"><span class="wl-px-main">' + m.pxTxt + '</span><span class="wl-px-chg ' + m.chgCls + '">' + m.chgTxt + '</span></div></td>'
    + '<td class="n">' + saHtml + '</td>'
    + '<td class="n"><div class="wl-amt-cell"><span class="wl-amt-main">' + esc(m.amtMain) + '</span>' + (m.amtSub ? '<span class="wl-amt-sub ' + m.amtSubCls + '">' + esc(m.amtSub) + '</span>' : '') + '</div></td>'
    + '<td class="c"><svg class="wl-list-spark" viewBox="0 0 88 24" preserveAspectRatio="none" aria-hidden="true">' + listSparkInitialHtml(S, it.code) + '</svg></td>'
    + '<td>' + scoreCol + '</td><td class="wl-col-hints">' + hintsCol + '</td><td class="n">' + m.lvListHtml + '</td>'
    + '<td class="wl-list-act"><div class="wl-act-box"><span class="wl-ord" title="拖拽可改序或拖到分组标签换组">' + (idx + 1)
    + '</span><button type="button" class="wl-x" data-role="remove" data-code="' + esc(it.code) + '" title="' + rmTip + '">✕</button></div></td></tr>';
}

const regimeChipHtml = (rg, tip = '') => '<span class="wl-chip' + (rg === '多' ? ' is-bull' : (rg === '空' ? ' is-bear' : '')) + '"' + (tip ? ' title="' + tip + '"' : '') + '><i class="wl-dot ' + (DOT_CLS[rg] || 'dot-flat') + '"></i>' + esc(rg || '—') + '</span>';

function listSectorRowHtml(it, idx) {
  return '<tr class="wl-tr is-sec" draggable="true" data-ctx="sector" data-code="' + esc(it.code) + '" data-name="' + esc(it.name || it.code) + '" data-kind="sector" data-level="' + esc(it.level || 'L2') + '" data-group="' + esc(it.group || '') + '">'
    + '<td class="wl-ord">' + (idx + 1) + '</td><td><span class="wl-nm is-link" ' + sectorAttrs(it.code, it.name) + '>' + esc(it.name || it.code) + '</span></td>'
    + '<td>' + (it.level ? '<span class="wl-chip">' + esc(it.level) + '</span>' : '—') + '</td><td>' + regimeChipHtml(it.regime || '') + '</td>'
    + '<td class="n"><span class="' + signCls(it.pct) + '">' + pct(it.pct) + '</span></td><td class="n"><span class="wl-list-lv">' + esc(it.quote_date || '—') + '</span></td>'
    + '<td class="wl-list-act"><button type="button" class="wl-x" data-role="remove" data-code="' + esc(it.code) + '" title="从当前分组移出">✕</button></td></tr>';
}

export function listTableHtml(S, items, isSec) {
  const th = (label, key, cls, tip) => {
    const on = S.sort && S.sort.key === key, arr = on ? (S.sort.dir === 'asc' ? ' ↑' : ' ↓') : '';
    return '<th class="' + (cls || '') + (key ? ' is-sort' : '') + (on ? ' is-on' : '') + '"' + (key ? ' data-sort="' + key + '"' : '') + (tip ? ' title="' + esc(tip) + '"' : '') + '>' + label + arr + '</th>';
  };
  const pxTitle = S.mode === 'live' ? '现价 / 涨跌%' : '收盘 / 涨跌%';
  const cols = isSec ? '' : '<colgroup><col class="c-stk"><col class="c-px"><col class="c-sa"><col class="c-amt"><col class="c-spk"><col class="c-sc"><col class="c-ht"><col class="c-lv"><col class="c-act"></colgroup>';
  const head = isSec
    ? th('#', 'order') + th('板块') + th('层级') + th('多空', 'regime') + th('涨幅', 'chg', 'n') + th('日期', '', 'n') + '<th></th>'
    : th('标的', '', '', '股名 + 买点短标 + 代码与跨池分组标签') + th(pxTitle, 'chg', 'n', '点击按涨跌幅排序')
      + th('入池以来', 'since', 'n', '点击按进入自选以来的累计涨幅排序（前复权基准，缺日期或基准价显 —）')
      + th('成交额 / 动量', 'amt', 'n', '点击按成交额排序；盘中显示5m涨速，盘后显示主力净额')
      + th('近20日走势', '', 'c', '最近20个交易日收盘趋势与黄线参考')
      + th('v6打分 & 板块位', 'score', '', '点击按 v6 通用打分排序；点击板块名直达板块详情')
      + th('体检与要点提示', 'hint_tier', 'wl-col-hints', '点击按清爽度/风险等级排序（与选股页同源）')
      + th('关键防线', 'lv', 'n', '直显防线价位与偏离度；首次点击将已破与 ≤2% 临近防线置顶') + th('#', 'order', 'n', '点击恢复手动拖拽序');
  const rows = sortedGroupItems(S, items, isSec).map((it, idx) => (isSec ? listSectorRowHtml(it, idx) : listStockRowHtml(S, it, idx))).join('');
  return '<div class="wl-list-wrap"><table class="wl-list-tbl' + (isSec ? ' is-sec-tbl' : '') + '">' + cols + '<thead><tr>' + head + '</tr></thead><tbody>' + rows + '</tbody></table></div>';
}

export function sectorCardHtml(it) {
  return '<div class="wl-wc is-sec" draggable="true" data-ctx="sector" data-code="' + esc(it.code) + '" data-name="' + esc(it.name || it.code) + '" data-kind="sector" data-level="' + esc(it.level || 'L2') + '" data-group="' + esc(it.group || '') + '" title="拖拽卡片空白处可改序换组">'
    + '<div class="wl-wc-hd"><span class="wl-nm is-link" ' + sectorAttrs(it.code, it.name) + ' title="点开板块详情">' + esc(it.name || it.code) + '</span>'
    + regimeChipHtml(it.regime || '', '板块多空（AMV 双轨）') + (it.level ? '<span class="wl-chip">' + esc(it.level) + '</span>' : '')
    + '<button type="button" class="wl-x" data-role="remove" data-code="' + esc(it.code) + '" title="从当前分组移出">✕</button></div>'
    + '<div class="wl-chart-box"><svg class="wl-main" viewBox="0 0 100 40" preserveAspectRatio="none" aria-hidden="true"></svg>'
    + '<div class="wl-kv2" data-kv="0">涨幅 <b class="' + signCls(it.pct) + '">' + pct(it.pct) + '</b></div>'
    + '<svg class="wl-sub" viewBox="0 0 100 20" preserveAspectRatio="none" aria-hidden="true"></svg><div class="wl-kv2" data-kv="1">AMV <b>—</b></div></div></div>';
}

export function groupBarHtml(S, groupsOf, totalUniqueStocks = 0) {
  const mk = (g, isAll = false) => {
    const cnt = Number(g.count) || 0;
    const isDefault = g.id === 'stock_default' || g.id === 'sector_default', isHoldings = g.id === 'stock_holdings', isLocked = isAll || isDefault || isHoldings;
    const tip = isAll ? '全部个股去重总览（跨池不重复展示 · 拖卡片到右侧分组可直接加池 · 右键可复制全池代码或连播K线）'
      : (isHoldings ? '内置持仓池（右键可设置同花顺只读同步 / 复制代码）· 直连真实账本与 K 线 B/S 点'
        : (isDefault ? '默认自选（与其它分组非互斥自由共存）· 右键可复制代码 / 同步' : '右键管理（改名 / 同花顺同步 / 复制 / 删除）· 双击改名 · 拖卡片入池'));
    return '<span class="wl-group' + (g.id === S.group ? ' is-on' : '') + (!isAll && cnt === 0 ? ' is-empty' : '') + '" data-gid="' + esc(g.id) + '"' + (isAll ? '' : ' draggable="true"') + ' data-gkind="' + esc(g.kind)
      + '" data-gname="' + esc(g.name) + '" data-gdefault="' + (isLocked ? '1' : '0') + '" title="' + esc(tip) + '">'
      + esc(g.name) + '<span class="wl-gn">' + cnt + '</span></span>';
  };
  const gs = groupsOf();
  const allPill = mk({ id: ALL_STOCK_GID, name: '全部', kind: 'stock', count: totalUniqueStocks }, true);
  return allPill + gs.filter((g) => g.kind === 'stock' && !isMmddGroup(g)).map((g) => mk(g, false)).join('')
    + '<button type="button" class="wl-gadd" data-act="gadd" title="新建个股分组">＋</button><span class="wl-gsep"></span>'
    + gs.filter((g) => g.kind === 'sector').map((g) => mk(g, false)).join('');
}
