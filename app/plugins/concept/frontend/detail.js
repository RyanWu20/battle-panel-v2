// 题材图谱 · 产业链追踪 · 右侧详情分栏（元数据 / 产业链上下游流向 / 成分股多股并列 / MD 跟踪笔记 + K 线股池透传）
import {
  buildConceptStockPool, chainStatusMap, collectStocksFromHtml, detailItems, esc,
  findMatchingChain, findMatchingConceptMeta, heatInfo, splitWatchTitle, watchBiasInfo,
} from './helpers.js';
import { chainChipsHtml, eventBadgeHtml, mainlineBadgeHtml, sectorChipHtml } from './list.js';

export function resolveSelectedSlug(view, item, data) {
  if (!item) return null;
  if (item.slug) return item.slug;
  if (view === 'chain' || view === 'watch') {
    const matched = findMatchingConceptMeta(item.name, data);
    if (matched && matched.item && matched.item.slug) return matched.item.slug;
  }
  return null;
}

export function filterPitTierStocks(pitTiers, pitFilter = 'mainchain') {
  const stocks = Array.isArray(pitTiers?.stocks) ? pitTiers.stocks : [];
  if (pitFilter === 'core') return stocks.filter((s) => s.tier === 'CORE');
  if (pitFilter === 'clue') return stocks.filter((s) => s.tier === 'CLUE');
  if (pitFilter === 'all') return stocks;
  return stocks.filter((s) => s.tier === 'CORE' || s.tier === 'CLUE');
}

const fmtRet = (v) => (v == null || !isFinite(Number(v)) ? '—' : `${Number(v) > 0 ? '+' : ''}${Number(v).toFixed(2)}%`);
const clsRet = (v) => (v == null || !isFinite(Number(v)) ? '' : (Number(v) > 0 ? 'cp-bull' : (Number(v) < 0 ? 'cp-bear' : '')));

export function constituentSectionHtml(pool, unresolvedTargets, pitTiers = null, pitFilter = 'mainchain') {
  if (pitTiers && pitTiers.fail_closed) {
    return `<section class="cp-det-sec" data-k="pit-tiers"><div class="cp-det-sec-hd"><span class="cp-det-sec-t"><span>三层 PIT 产业链成分池</span><span class="cp-cnt-pill">回放保护</span></span></div><div class="cp-empty">${esc(pitTiers.reason || 'SimReplay 回放水位未就绪，已封存静态成分池（fail-closed）')}</div></section>`;
  }
  if (pitTiers && pitTiers.available && Array.isArray(pitTiers.stocks) && pitTiers.stocks.length) {
    const cnt = pitTiers.counts || {}, n1 = cnt.CORE || 0, n2 = cnt.CLUE || 0, n3 = cnt.PERIPHERAL || 0;
    const curF = ['mainchain', 'core', 'clue', 'all'].includes(pitFilter) ? pitFilter : 'mainchain';
    const shown = filterPitTierStocks(pitTiers, curF);
    const compareBtn = shown.length >= 2
      ? `<button type="button" class="cp-btn is-primary" data-cpact="open-kline-pool" title="直接进入 K 线多股并列日线，带入当前筛选的 ${shown.length} 只 PIT 成分股">多股并列看盘 (${shown.length})</button>`
      : (shown.length === 1 ? '<button type="button" class="cp-btn is-primary" data-cpact="open-kline-pool">打开 K 线</button>' : '');
    const caps = [
      ['mainchain', `实战主链 (核心 ${n1} + 线索 ${n2})`, '默认聚焦主营核心+链位线索，自动折叠外围蹭概念标的（左/右键即时切换）'],
      ['core', `仅主营核心 (${n1})`, '最新生效财报非地区单条直接主营占比 ≥ 20%'],
      ['clue', `链位线索 (${n2})`, '命中产业链词典、合并披露分部或股权参股映射子标'],
      ['all', `含外围概念 (+${n3})`, `展开外围概念成分（共 ${n1 + n2 + n3} 只）`],
    ].map(([k, txt, tip]) => `<button type="button" class="cp-pit-cap${curF === k ? ' active' : ''}" data-cppit="${k}" aria-pressed="${curF === k}" title="${esc(tip)}">${esc(txt)}</button>`).join('');
    const rc = pitTiers.return_compare || {};
    const mkSeg = (tk, lbl) => {
      const o = rc[tk] || {};
      return `<span class="cp-pit-rseg"><b>${lbl}</b> 当日 <em class="${clsRet(o.ret_1d)}">${fmtRet(o.ret_1d)}</em> / 5日 <em class="${clsRet(o.ret_5d)}">${fmtRet(o.ret_5d)}</em></span>`;
    };
    const retBar = `<div class="cp-pit-retbar" data-k="pit-ret-bar"><span class="cp-cnt-stat">三层等权对账（PIT ${esc(pitTiers.asof || '—')}）</span>${mkSeg('CORE', '主营核心')}${mkSeg('CLUE', '链位线索')}${mkSeg('PERIPHERAL', '外围概念')}</div>`;
    const cards = shown.map((s) => {
      const tierCls = s.tier === 'CORE' ? 'is-core' : (s.tier === 'CLUE' ? 'is-clue' : 'is-peri');
      const roleTxt = s.sub_tag === '参股映射' ? '参股映射' : (s.tier_cn || '成分股');
      const retHtml = s.ret_1d != null ? `<span class="cp-stk-ret ${clsRet(s.ret_1d)}">${fmtRet(s.ret_1d)}</span>` : '';
      return `<span class="cp-stk-mini ${tierCls}" data-pit-tier="${esc(s.tier)}" data-open-kline="${esc(s.code)}" data-open-name="${esc(s.name)}" title="${esc(`${s.name} (${s.code}) ｜ ${roleTxt} · ${s.reason || s.pit_badge || ''}`)}"><span class="cp-stk-mini-top"><span class="cp-stk-nm">${esc(s.name)}</span><span class="cp-stk-role ${tierCls}">${esc(roleTxt)}</span></span><span class="cp-pit-cred ${tierCls}">${esc(s.pit_badge || roleTxt)}</span><span class="cp-stk-mini-bot"><span class="cp-stk-code">${esc(s.code)}</span>${retHtml}<span class="cp-stk-go">K线 ›</span></span></span>`;
    }).join('');
    return `<section class="cp-det-sec" data-k="pit-tiers"><div class="cp-det-sec-hd"><span class="cp-det-sec-t"><span>三层 PIT 产业链成分池</span><span class="cp-cnt-pill">${esc(`展示 ${shown.length} / 总计 ${n1 + n2 + n3} 只`)}</span></span>${compareBtn}</div><div class="cp-pit-caps" role="group" aria-label="三层PIT产业链纯度筛选">${caps}</div>${retBar}${cards ? `<div class="cp-stk-grid">${cards}</div>` : '<div class="cp-empty">当前 PIT 纯度层级下暂无命中标的。</div>'}</section>`;
  }
  const list = Array.isArray(pool) ? pool : [], unresolved = Array.isArray(unresolvedTargets) ? unresolvedTargets : [];
  const compareBtn = list.length >= 2
    ? `<button type="button" class="cp-btn is-primary" data-cpact="open-kline-pool" title="直接进入 K 线多股并列日线，带入全部 ${list.length} 只成分股（退出后自动恢复原设置）">多股并列看盘 (${list.length})</button>`
    : (list.length === 1 ? '<button type="button" class="cp-btn is-primary" data-cpact="open-kline-pool">打开 K 线</button>' : '');
  const cards = list.map((s) => `<span class="cp-stk-mini" data-open-kline="${esc(s.code)}" data-open-name="${esc(s.name)}" title="${esc(`${s.name} (${s.code}) · 点击看 K 线，透传 ${list.length} 只成分股`)}"><span class="cp-stk-mini-top"><span class="cp-stk-nm">${esc(s.name)}</span><span class="cp-stk-role">${esc(s.role || '成分股')}</span></span><span class="cp-stk-mini-bot"><span class="cp-stk-code">${esc(s.code)}</span><span class="cp-stk-go">K线 ›</span></span></span>`).join('');
  const off = unresolved.map((name) => `<span class="cp-stk-mini is-off cp-chip-off" title="暂未匹配到 A 股代码，不可直接跳转"><span class="cp-stk-mini-top"><span class="cp-stk-nm">${esc(name)}</span><span class="cp-stk-role">未解析</span></span><span class="cp-stk-mini-bot"><span>无代码</span><span>—</span></span></span>`).join('');
  return `<section class="cp-det-sec"><div class="cp-det-sec-hd"><span class="cp-det-sec-t"><span>概念成分股</span><span class="cp-cnt-pill">${esc(list.length ? `${list.length} 只可看盘` : '暂无可跳转标的')}</span></span>${compareBtn}</div>${(cards || off) ? `<div class="cp-stk-grid">${cards}${off}</div>` : '<div class="cp-empty">该概念暂未登记可跳转的成分股代码。</div>'}</section>`;
}

export function chainFlowHtml(chainItem, statusBadge) {
  if (!chainItem) return '';
  const step = (label, raw, cls, detail) => {
    const items = detailItems(detail, raw);
    return `<div class="cp-flow-step ${cls}"><div class="cp-flow-l">${label}</div><div class="cp-flow-chips">${items.length ? chainChipsHtml(items, '点击看 K 线') : '<span class="cp-empty-chip">—</span>'}</div></div>`;
  };
  return `<section class="cp-det-sec" data-k="chain-flow"><div class="cp-det-sec-hd"><span class="cp-det-sec-t"><span>产业链映射</span>${statusBadge ? `<span class="cp-badge ${esc(statusBadge.cls)}">${esc(statusBadge.txt)}</span>` : ''}</span><span class="cp-cnt-stat">上游 → 中游（本环节） → 下游</span></div><div class="cp-flow">${step('上游', chainItem.up, 'up', chainItem.up_detail)}<div class="cp-flow-arrow">→</div>${step('中游 · 本环节', chainItem.mid, 'mid', chainItem.mid_detail)}<div class="cp-flow-arrow">→</div>${step('下游', chainItem.down, 'down', chainItem.down_detail)}</div></section>`;
}

export function markdownBodyHtml(slug, detailEntry) {
  if (!slug) return '<section class="cp-notes-wrap"><div class="cp-notes-hd"><span class="cp-notes-t">概念跟踪笔记</span></div><div class="cp-state-box"><div class="cp-empty">该条目暂无独立的 <code>概况.md</code> 文档，以上为总表与产业链信息。</div></div></section>';
  const ent = detailEntry || { status: 'loading' };
  const body = ent.status === 'loading' ? '<div class="cp-state-box"><div class="cp-empty">概念跟踪笔记加载中…</div></div>'
    : ent.status === 'error'
      ? `<div class="cp-state-box"><div class="cp-empty">${esc(ent.httpStatus === 404 ? '概念跟踪笔记不可用（无 概况.md）' : '概念跟踪笔记加载失败')}：${esc(ent.error || '未知错误')}</div><button type="button" class="cp-btn is-primary" data-cpact="retry-detail" data-slug="${esc(slug)}">重试加载</button></div>`
      : '<div class="cp-md">' + (ent.html || '<p class="cp-empty">暂无正文内容</p>') + '</div>';
  return `<section class="cp-notes-wrap"><div class="cp-notes-hd"><span class="cp-notes-t">概念跟踪笔记</span><span class="cp-notes-sub">${esc(slug)}/概况.md <button type="button" class="cp-btn" data-cpact="open-ai-card" data-slug="${esc(slug)}" title="更新或重构该单概念概况卡（支持全宿主含豆包网页端）">✨ 更新本卡</button></span></div>${body}</section>`;
}

const kv = (label, valHtml, cls = '') => `<div class="cp-det-kv${cls ? ' ' + cls : ''}"><span>${label}</span><b>${valHtml}</b></div>`;
const head = (title, badges, body = '') => `<header class="cp-det-head"><div class="cp-det-top"><h2 class="cp-det-title">${esc(title)}</h2><div class="cp-det-badges">${badges}</div></div>${body}</header>`;

function headerSectionHtml(view, item, data) {
  if (view === 'active') {
    const hi = heatInfo(item), ml = item.mainline || null, ev = item.event || null;
    const secs = (Array.isArray(item.sectors_list) ? item.sectors_list : []).map(sectorChipHtml).join('');
    const mlText = ml ? `${ml.grade || '—'} 级 · ${ml.score != null ? Number(ml.score).toFixed(1) : '—'} 分${ml.amv_state ? ' · AMV ' + ml.amv_state : ''}${ml.lifecycle ? ' · ' + ml.lifecycle : ''}${ml.crowd_warn ? ' · 高位拥挤' : ''}` : '';
    const evText = ev ? `${ev.status || '—'} · 最近 ${ev.last || '—'}${ev.days_ago != null ? `（${ev.days_ago}天前）` : ''} · ${ev.node_count || 0} 节点` : '';
    return head(item.name, `<span class="cp-badge ${hi.cls}">${esc(item.stage_short || item.stage || '—')}</span>${ml ? mainlineBadgeHtml(ml) : ''}${ev ? eventBadgeHtml(ev) : ''}<span class="cp-cnt-pill">更新 ${esc(item.updated || '—')}</span>`,
      `<div class="cp-heat-row"><span class="cp-heat-lbl">${esc(hi.label)}</span><div class="cp-heat-track"><div class="cp-heat-fill ${hi.cls}" style="transform:scaleX(${Math.max(0, Math.min(1, Number(hi.pct || 0) / 100)).toFixed(3)})"></div></div>${secs ? `<div class="cp-mcard-chips">${secs}</div>` : ''}</div><div class="cp-det-meta-grid">${kv('逻辑类型', esc(item.logic || '—'))}${kv('持续性', esc(item.duration || '—'))}${kv('下一验证节点', esc(item.next_node || '—'), 'is-warn')}${ml ? kv(`0AMV 主线雷达（${esc(ml.name || ml.code)}）`, esc(mlText)) : ''}${ev ? kv('关联事件时间轴', `${esc(evText)} <button type="button" class="cp-ev-link" data-open-event="${esc(ev.id)}">查看时间轴 →</button>`) : ''}</div>`);
  }
  if (view === 'watch') {
    const bi = watchBiasInfo(item), { title, note } = splitWatchTitle(item.name);
    const secs = (Array.isArray(item.sectors_list) && item.sectors_list.length) ? item.sectors_list.map(sectorChipHtml).join('') : `<span class="cp-chip cp-chip-off">▤ ${esc(item.sectors || '—')}</span>`;
    const deltas = (Array.isArray(item.deltas) ? item.deltas : []).map((v) => `<span class="cp-delta ${v >= 0 ? 'cp-bull' : 'cp-bear'}">${v >= 0 ? '+' : '−'}${Math.abs(v).toFixed(5).replace(/0+$/, '').replace(/\.$/, '')}</span>`).join('');
    return head(title, `<span class="cp-badge ${bi.cls}">${esc(bi.label)}</span>`,
      `<div class="cp-mcard-chips">${secs}</div><div class="cp-det-meta-grid">${note ? kv('演变轨迹', esc(note)) : ''}${kv('AMV 多空口径', esc(item.amv || '—'))}${kv('待验证问题', esc(item.question || '—'), 'is-warn')}</div>${deltas ? `<div class="cp-deltas"><span class="cp-cnt-stat">数值切片</span>${deltas}</div>` : ''}`);
  }
  if (view === 'chain') {
    const st = chainStatusMap(data).get(String(item.name || '').trim());
    return head(item.name, `<span class="cp-badge ${esc(st ? st.cls : 'cool')}">${esc(st ? st.txt : '链位映射')}</span>`);
  }
  return head(item.name, `<span class="cp-badge cool">已归档</span>${item.mainline ? mainlineBadgeHtml(item.mainline) : ''}${item.event ? eventBadgeHtml(item.event) : ''}`, kv('归档与复检记录', esc(item.note || '—')));
}

export function detailPaneHtml(S, selectedItem, detailEntry) {
  if (!selectedItem) return '<div class="cp-state-box"><div class="cp-empty">请在左侧选择题材卡，查看上游/中游/下游产业链映射、多股并列看盘与概念跟踪笔记。</div></div>';
  const d = S.data || {}, view = S.view, pool = buildConceptStockPool(view, selectedItem, d);
  const unresolved = view === 'active' ? ((Array.isArray(selectedItem.targets_detail) ? selectedItem.targets_detail : []).filter((t) => t && t.name && !t.code).map((t) => t.name)) : [];
  const chainItem = view === 'chain' ? selectedItem : findMatchingChain(selectedItem, d);
  const chainBadge = chainItem ? chainStatusMap(d).get(String(chainItem.name || '').trim()) : null;
  const pitTiers = detailEntry && detailEntry.pitTiers ? detailEntry.pitTiers : null;
  return headerSectionHtml(view, selectedItem, d) + (chainItem ? chainFlowHtml(chainItem, chainBadge) : '') + constituentSectionHtml(pool, unresolved, pitTiers, S.pitFilter || 'mainchain') + markdownBodyHtml(resolveSelectedSlug(view, selectedItem, d), detailEntry);
}

export function syncConceptKlineLists(root, S, filtered, selectedItem) {
  if (!root || !root.querySelectorAll) return { detailPool: null };
  const d = S.data || {}, list = Array.isArray(filtered) ? filtered : [];
  for (const card of root.querySelectorAll('.cp-master .cp-mcard[data-cpidx]')) {
    const idx = Number(card.getAttribute('data-cpidx'));
    const pool = buildConceptStockPool(S.view, Number.isInteger(idx) ? list[idx] : null, d), pass = pool.length >= 2 ? pool : null;
    for (const node of card.querySelectorAll('[data-open-kline]')) node._klineList = pass;
  }
  const detailEl = root.querySelector('.cp-detail');
  if (!detailEl || !selectedItem) return { detailPool: null };
  const slug = resolveSelectedSlug(S.view, selectedItem, d);
  const ent = slug && S.detailCache ? S.detailCache.get(slug) : null;
  let detailPool = (ent && ent.pitTiers && ent.pitTiers.fail_closed)
    ? []
    : ((ent && ent.pitTiers && ent.pitTiers.available)
      ? filterPitTierStocks(ent.pitTiers, S.pitFilter || 'mainchain').map((s) => ({ code: s.code, name: s.name, role: s.pit_badge || s.tier_cn }))
      : buildConceptStockPool(S.view, selectedItem, d));
  if (detailPool.length < 2 && !(ent && ent.pitTiers && ent.pitTiers.fail_closed)) {
    const htmlStocks = collectStocksFromHtml(detailEl.querySelector('.cp-md'));
    if (htmlStocks.length) {
      const seen = Object.create(null);
      detailPool = detailPool.concat(htmlStocks).filter((s) => s && s.code && !seen[s.code] && (seen[s.code] = 1));
    }
  }
  const passDetail = detailPool.length >= 2 ? detailPool : null;
  for (const node of detailEl.querySelectorAll('[data-open-kline]')) node._klineList = passDetail;
  return { detailPool };
}
