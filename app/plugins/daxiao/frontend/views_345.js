// 大霄观测视图 ③（统一价值好股池：微舱英雄带 + 毛玻璃直选胶囊 + 九维拆解晶格弹窗）与 ④（跨周期宏观经济）
import { createSphere } from './sphere.js';
import {
  MARKETS, ACTS, BABIES, MACRO_CAT_META, MACRO_SPANS, esc, escAttr, normCode6, clampPct, num, sgn,
  clsNum, zoneOf, pillClsOf, gradePillCls, gradeShortOf, tempOf, starsHtml, miniBar, laserRailHtml,
  dxDropHtml, syncDxDropDom, bindDxDrops, heroCabinHtml, scoreColor, mktTag,
} from './helpers.js';
import { macroCardHtml, bindMacroChartTooltips } from './charts.js';
import { showMacroDetailModal } from './macro_detail_modal.js';

const B3_SORT_OPTS = [
  ['temp', '大霄温度 ↑'], ['score', '九维评分 ↓'], ['div', '股息率 ↓'],
  ['pe', 'PE ↑'], ['mcap', '总市值 ↓'], ['pb_ratio', '距最低PB ↑'], ['dist_low', '距1Y低点 ↑'],
];
const B4_SORT_OPTS = [['score', '综合评分'], ['div', '股息率'], ['roe', 'ROE'], ['pe', 'PE'], ['pb', 'PB'], ['mcap', '总市值']];

const sortNullLast = (rows, getV, desc) => rows.sort((a, b) => {
  const va = getV(a), vb = getV(b);
  return va == null && vb == null ? 0 : va == null ? 1 : vb == null ? -1 : (desc ? vb - va : va - vb);
});
const favBtn = (code, isFav, title) => `<button type="button" class="dx-fav-btn${isFav ? ' on' : ''}" data-fav="${escAttr(code)}"${title ? ` title="${isFav ? '取消收藏' : title}"` : ''}>${isFav ? '★' : '☆'}</button>`;
const pegBadgeHtml = (self, code) => {
  const hit = self._valCrossMap?.get?.(normCode6(code));
  return hit ? `<span class="dx-peg-badge ${hit.cls}" data-peg-cross="${escAttr(hit.code)}" title="${escAttr(hit.tip)}">${esc(hit.badge)}</span>` : '';
};
const dimBars = (r, dims) => dims.map((d) => {
  const v = r.dims?.[d.key];
  return v == null ? `<i class="miss" title="${escAttr(`${d.label}：缺失`)}"></i>` : `<i style="height:${Math.max(15, clampPct(v)).toFixed(0)}%;background:${scoreColor(v)}" title="${escAttr(`${d.label}：${num(v, 1)}`)}"></i>`;
}).join('');

function openModal(self, titleHtml, bodyHtml, { aria = '', extraBtns = '' } = {}) {
  const scrim = self._root?.querySelector('[data-modal="score"]');
  if (!scrim) return;
  self._destroyMacroChart?.();
  scrim.classList.remove('is-macro-studio');
  scrim.hidden = false;
  scrim.innerHTML = `<div class="dx-modal-card" role="dialog" aria-modal="true"${aria ? ` aria-label="${escAttr(aria)}"` : ''}><div class="dx-modal-hd"><div class="dx-modal-title">${titleHtml}</div><div style="display:flex;align-items:center;gap:8px">${extraBtns}<button type="button" class="dx-modal-x" data-modal-close="1" aria-label="关闭">✕</button></div></div><div class="dx-modal-bd">${bodyHtml}</div></div>`;
  scrim.querySelector('[data-modal-close="1"]').onclick = () => self._hideScoreModal();
}

function scoreCardInner(self, r, dims, { showFav, isFav, showBarTitle }) {
  const raw = r.raw || {}, g = r.partial ? '部分分' : (r.grade || '缺失'), pill = `<span class="dx-pill ${gradePillCls(r)}">${esc(g)}</span>`, ts = r.ts_code || r.code;
  const pegChip = pegBadgeHtml(self, r.code);
  return `<div class="dx-sc-it-top"><div><div class="dx-sc-it-name dx-stock-name" data-open-kline="${escAttr(ts)}" data-open-name="${escAttr(r.name)}" title="点击打开 K 线">${esc(r.name)}</div><div class="dx-sc-it-code">${esc(showFav ? r.code : ts)}</div></div>${showFav ? `<div style="display:flex;align-items:center;gap:4px">${pill}${favBtn(r.code, isFav, '加入收藏')}</div>` : pill}</div>`
    + (pegChip ? `<div style="display:flex;align-items:center;gap:4px;flex-wrap:wrap">${pegChip}</div>` : '')
    + `<div class="dx-sc-it-mid"><span class="dx-sc-it-score">${num(r.score, 1)}<small style="font-size:0.7rem;color:var(--dim);font-weight:500"> /100</small></span><span>${r.partial ? `<span class="dx-muted" style="font-size:0.7rem">${showFav ? '部分分' : '部分分不评星'}</span>` : starsHtml(r.stars)}</span></div>`
    + laserRailHtml(r.score, `九维综合得分 ${num(r.score, 1)} / 100`)
    + `<div class="dx-sc-it-act">${esc(r.action || '部分维度评估')}</div>`
    + `<div class="dx-sc-kpis"><div class="dx-sc-kpi"><span>股息率</span><b>${num(raw.div, 2)}%</b></div><div class="dx-sc-kpi"><span>市净率</span><b>${num(raw.pb, 2)}</b></div><div class="dx-sc-kpi"><span>总市值</span><b>${num(raw.mcap, 0)}亿</b></div></div>`
    + `${showBarTitle ? '<div><div class="dx-muted" style="font-size:0.6875rem;margin-bottom:3px">九维结构概览</div>' : ''}<div class="dx-sc-mini-bars">${dimBars(r, dims)}</div>${showBarTitle ? '</div>' : ''}`
    + `<div class="dx-sc-it-btns"><button type="button" class="dx-btn primary mini" data-score-detail="${escAttr(r.code)}">九维拆解</button><button type="button" class="dx-btn mini" data-open-kline="${escAttr(ts)}" data-open-name="${escAttr(r.name)}">K线</button></div>`;
}

function b3Rows(self) {
  const f = self._b3, q = (f.q || '').toLowerCase(), tOf = (r) => tempOf(r.pe_pct, f.emo, f.cap), sMap = self._scoreMap(), vMap = self._valCrossMap;
  const out = (self._data.branch3?.rows || []).filter((r) => {
    const c6 = normCode6(r.code), sc = sMap.get(c6) || sMap.get(String(r.code)), vh = vMap?.get?.(c6);
    if (f.scope === 'fav' && !self._favs.has(c6) && !self._favs.has(String(r.code))) return false;
    if (f.scope === 'scored' && !sc) return false;
    if (f.scope === 'notrap' && vh?.isTrap) return false;
    return (!f.market || r.market === f.market) && (!f.baby || r.baby === f.baby)
      && (!q || String(r.code).toLowerCase().includes(q) || String(r.name).toLowerCase().includes(q)) && (!f.act || zoneOf(tOf(r))[1] === f.act);
  });
  const getSortVal = (r) => {
    if (f.sort === 'temp') return tOf(r);
    if (f.sort === 'score') return (sMap.get(normCode6(r.code)) || sMap.get(String(r.code)))?.score ?? null;
    return r[f.sort];
  };
  return sortNullLast(out, getSortVal, f.sort === 'div' || f.sort === 'mcap' || f.sort === 'score');
}

export function paintTab3Rows(self) {
  const pane = self._pane('3');
  if (!pane) return;
  const tbody = pane.querySelector('[data-b3-tbody="1"]');
  if (!tbody) return;
  const totalPool = Math.max(1, (self._data.branch3?.rows || []).length);
  const rows = b3Rows(self), sMap = self._scoreMap(), vMap = self._valCrossMap, babyMap = { '贴合婴儿底': 'baby', '已脱离底部': 'fair', '已反弹': 'top' };
  let buyN = 0, babyN = 0, trapN = 0, primeN = 0;
  for (const r of rows) {
    const t = tempOf(r.pe_pct, self._b3.emo, self._b3.cap), vh = vMap?.get?.(normCode6(r.code));
    if (t != null && t <= 45) buyN++;
    if (r.baby === '贴合婴儿底') babyN++;
    if (vh?.isTrap) trapN++;
    else if (vh && (vh.cls === 'prime' || vh.cls === 'good')) primeN++;
  }
  const sumBox = pane.querySelector('[data-b3-sum="1"]');
  if (sumBox) {
    const denom = Math.max(1, rows.length);
    sumBox.innerHTML = `<div class="dx-hero-grid">`
      + heroCabinHtml({ title: '筛选命中好股', sub: `全池 ${totalPool} 只`, pill: '非ST·股息≥3%', pillCls: 'neutral', valHtml: `<b data-out="count">${rows.length}</b><small>只</small>`, rightSub: `市值≥200亿`, railPct: rows.length / totalPool * 100, railTip: '当前筛选命中占比' })
      + heroCabinHtml({ title: '底部买入区间', sub: '大霄温度 ≤45°', pill: buyN > 0 ? '分批播种' : '暂无', pillCls: buyN > 0 ? 'cool' : 'neutral', valHtml: `${buyN}<small>只</small>`, rightSub: `占比 ${Math.round(buyN / denom * 100)}%`, railPct: buyN / denom * 100, railTip: '底部买入区间占比' })
      + heroCabinHtml({ title: '贴合婴儿底', sub: '近1Y低位区间', pill: babyN > 0 ? '低位护城河' : '暂无', pillCls: babyN > 0 ? 'cool' : 'neutral', valHtml: `${babyN}<small>只</small>`, rightSub: `占比 ${Math.round(babyN / denom * 100)}%`, railPct: babyN / denom * 100, railTip: '贴合婴儿底标的占比' })
      + heroCabinHtml({ title: 'PEG 攻守共振', sub: '低PEG × 预期稳增', pill: primeN > 0 ? '成长共振' : '待交叉', pillCls: primeN > 0 ? 'cool' : 'neutral', valHtml: `${primeN}<small>只</small>`, rightSub: `占比 ${Math.round(primeN / denom * 100)}%`, railPct: primeN / denom * 100, railTip: 'PEG 攻守共振占比' })
      + heroCabinHtml({ title: '预期下修预警', sub: '警惕高息价值陷阱', pill: trapN > 0 ? '⚠ 预期下修' : '零陷阱', pillCls: trapN > 0 ? 'hot' : 'neutral', valHtml: `${trapN}<small>只</small>`, rightSub: `占比 ${Math.round(trapN / denom * 100)}%`, railPct: trapN / denom * 100, railTip: '盈利预期下修标的占比' })
      + `</div>`;
  }
  const miss = (v, fn, d) => (v == null ? '<span class="miss">缺失</span>' : fn(v, d));
  tbody.innerHTML = rows.map((r) => {
    const c6 = normCode6(r.code), sc = sMap.get(c6) || sMap.get(String(r.code));
    const t = tempOf(r.pe_pct, self._b3.emo, self._b3.cap), [zone, act] = zoneOf(t), [mCh, mCls] = mktTag(r.code, r.market), ts = r.ts_code || r.code;
    const scHtml = sc
      ? `<span class="dx-pill ${gradePillCls(sc)}" data-score-detail="${escAttr(r.code)}" title="点击查看九维评分拆解">${num(sc.score, 1)} · ${esc(gradeShortOf(sc))}</span>`
      : `<span class="dx-link dx-muted" data-score-detail="${escAttr(r.code)}" title="点击查看好股指标拆解">好股池</span>`;
    const distCls = r.dist_low == null ? 'dx-flat' : (r.dist_low <= 10 ? 'dx-down' : (r.dist_low > 25 ? 'dx-up' : 'dx-flat'));
    return `<tr data-ctx="stock" data-code="${escAttr(ts)}" data-raw-code="${escAttr(r.code)}" data-name="${escAttr(r.name)}"><td><div class="dx-stock-cell">${favBtn(c6, self._favs.has(c6) || self._favs.has(String(r.code)), '加入我的收藏')}<span class="dx-mkt-tag ${mCls}">${mCh}</span><span class="dx-stock-name" data-open-kline="${escAttr(ts)}" data-open-name="${escAttr(r.name)}" title="点击打开 K 线">${esc(r.name)}</span><span class="dx-muted dx-mono" style="font-size:0.6875rem">${esc(r.code)}</span>${pegBadgeHtml(self, r.code)}</div></td>`
      + `<td class="n dx-mono" style="color:var(--fg-strong);font-weight:600">${num(r.price, 2)}</td><td class="n"><span class="dx-macro-mom-pill ${clsNum(r.chg)}">${sgn(r.chg, 2)}%</span></td><td class="n dx-mono" style="color:var(--fg-strong)">${num(r.pe, 2)}</td><td class="n dx-mono" style="color:var(--fg-strong)">${num(r.pb, 2)}</td><td class="n dx-mono" title="10Y最低PB ${r.min_pb ?? '—'}（${escAttr(r.min_pb_date || '—')}）">${miss(r.pb_ratio, (v) => `${num(v, 2)}x`)}</td><td class="n dx-mono"><b style="color:var(--fg-strong)">${num(r.div, 2)}%</b></td><td class="n dx-mono" title="5Y截至 ${escAttr(r.pe_window || '—')}，样本 ${esc(r.pe_n || 0)} 天">${miss(r.pe_pct, (v) => `${num(v, 1)}%`)}</td><td class="n">${miss(r.dist_low, (v) => `<span class="dx-macro-mom-pill ${distCls}">${sgn(v, 1)}%</span>`)}</td><td class="n">${miniBar(t, '°')}</td><td class="c"><span class="dx-pill ${pillClsOf(t)}">${esc(zone)}</span></td><td>${esc(act)}</td><td class="c">${r.baby ? `<span class="dx-pill ${babyMap[r.baby] || 'neutral'}">${esc(r.baby)}</span>` : '<span class="miss">缺失</span>'}</td><td class="c">${scHtml}</td><td class="c"><span class="dx-link" data-score-detail="${escAttr(r.code)}">评分</span> · <span class="dx-link" data-open-kline="${escAttr(ts)}" data-open-name="${escAttr(r.name)}">K线</span></td></tr>`;
  }).join('') || '<tr><td colspan="15" class="dx-empty">当前筛选条件下无匹配好股票</td></tr>';
}

function paintSpotCard(self, code) {
  const box = self._pane('3')?.querySelector('[data-spot="1"]');
  if (!box) return;
  const r = self._scoreMap().get(String(code)) || self._scoreMap().get(normCode6(code)) || (self._data.branch4?.rows || [])[0];
  if (r) {
    box.setAttribute('data-ctx', 'stock');
    box.setAttribute('data-code', String(r.ts_code || r.code || ''));
    box.setAttribute('data-name', String(r.name || ''));
  } else {
    box.removeAttribute('data-ctx'); box.removeAttribute('data-code'); box.removeAttribute('data-name');
  }
  box.innerHTML = r ? scoreCardInner(self, r, self._data.branch4?.dims || [], { showFav: false, showBarTitle: true }) : '<div class="dx-empty">暂无评分对象</div>';
}

function ensureSphereMounted(self, pane) {
  const host = pane?.querySelector('[data-sphere-host="1"]');
  if (!host || self._sphere) return;
  const rows = self._data.branch4?.rows || [];
  const cands = rows.filter((r) => !r.partial).concat(rows.filter((r) => r.partial)).slice(0, 42);
  if (!self._b4.spot && cands.length) self._b4.spot = cands[0].code;
  paintSpotCard(self, self._b4.spot);
  self._sphere = createSphere(host, cands, {
    onHover: (code) => { self._b4.spot = code; paintSpotCard(self, code); },
    onPick: (code) => { self._b4.spot = code; paintSpotCard(self, code); showScoreModal(self, code); },
  });
  self._sphere.setAutoSpin(self._b4.autoSpin);
  self._sphere.setActive(self._tab === '3' && self._poolView === 'sphere');
}

export function renderTab4List(self) {
  const host = self._pane('3')?.querySelector('[data-b4-list="1"]');
  if (!host) return;
  const f = self._b4, q = (f.q || '').toLowerCase(), dims = self._data.branch4?.dims || [], gradeMap = { best: '极品好股', good: '优质好股', mid: '一般好股' };
  const rows = sortNullLast((self._data.branch4?.rows || []).filter((r) => {
    const c6 = normCode6(r.code), vh = self._valCrossMap?.get?.(c6);
    if (gradeMap[f.filter] && (r.partial || r.grade !== gradeMap[f.filter])) return false;
    if (f.filter === 'other' && !r.partial && r.grade !== '谨慎观察' && r.grade !== '回避') return false;
    if (f.filter === 'fav' && !self._favs.has(c6) && !self._favs.has(String(r.code))) return false;
    if (f.filter === 'notrap' && vh?.isTrap) return false;
    return !q || String(r.code).toLowerCase().includes(q) || String(r.name).toLowerCase().includes(q);
  }), (r) => (f.sort === 'score' ? r.score : (r.raw || {})[f.sort]), f.dir === 'desc');

  if (!rows.length) { host.innerHTML = '<div class="dx-empty">当前筛选或搜索无匹配标的</div>'; return; }
  host.innerHTML = `<div class="dx-score-grid">${rows.map((r) => {
    const c6 = normCode6(r.code);
    return `<div class="dx-sc-item" data-ctx="stock" data-code="${escAttr(r.ts_code || r.code)}" data-raw-code="${escAttr(r.code)}" data-name="${escAttr(r.name)}">${scoreCardInner(self, r, dims, { showFav: true, isFav: self._favs.has(c6) || self._favs.has(String(r.code)) })}</div>`;
  }).join('')}</div>`;
}

function dimSubText(key, r, b4) {
  const raw = r.raw || {};
  if (r.dims?.[key] == null) return b4.missing_reasons?.[key] ? `缺失：${b4.missing_reasons[key]}` : '当期财报缺项，未计入权重';
  const md = raw.margin_detail || {}, rd = md.period || raw.report_date || '—';
  switch (key) {
    case 'valuation': return `PE ${num(raw.pe, 2)} (P${num(raw.pe_pct, 0)}) · PB ${num(raw.pb, 2)} (P${num(raw.pb_pct, 0)})`;
    case 'roe': return `扣非ROE ${num(raw.roe, 1)}% · 5Y均 ${num(raw.roe_avg5, 1)}%`;
    case 'profit': return `净利率 ${num(raw.net_margin, 1)}% · 现金比 ${num(raw.cash, 2)}`;
    case 'margin': return md.broker ? `扣非同比 ${sgn(md.kf_yoy, 1)}% · 营收 ${sgn(md.rev_yoy, 1)}% (${rd})`
      : md.base_neg ? `${md.turn_pos ? '本期扭亏' : md.narrowing ? '亏损收窄' : '亏损扩大'} · 营收 ${sgn(md.rev_yoy, 1)}%`
      : `扣非同比 ${sgn(md.kf_yoy, 1)}% · 营收 ${sgn(md.rev_yoy, 1)}% (${rd})`;
    case 'financial_health': return raw.fh?.bank ? `核心一级 ${num(raw.fh.bank.core_tier1, 2)}% · 不良 ${num(raw.fh.bank.npl, 2)}%`
      : raw.fh?.debt != null ? `负债率 ${num(raw.fh.debt, 1)}% · 有息债 ${num(raw.fh.ib, 1)}%` : '';
    case 'mine_risk': return raw.mine ? `商誉/净资 ${num(raw.mine.goodwill, 2)}% · 减值 ${num(raw.mine.impairment, 2)}%` : '';
    case 'dividend': return `股息 ${num(raw.div, 2)}% · 连续 ${raw.years ?? '—'} 年分红`;
    case 'stability': return `营收CAGR ${num(raw.cagr, 1)}% · 波动CV ${num(raw.cv, 2)}`;
    case 'lowpoint': return `年内低点 ${num(raw.year_low, 2)} → 现价 ${num(raw.price, 2)} (+${num(r.pct_from_low, 1)}%)`;
    default: return '';
  }
}

export function showScoreModal(self, code) {
  const c6 = normCode6(code), b4 = self._data.branch4 || {}, r = self._scoreMap().get(String(code)) || self._scoreMap().get(c6);
  const vHit = self._valCrossMap?.get?.(c6);
  const crossBoxHtml = vHit ? `<div class="dx-concl-box${vHit.isTrap ? ' trap' : ''}"><b>PEG × 一致预期交叉：</b>${esc(vHit.badge)} —— ${esc(vHit.tip)}</div>` : '';

  if (!r) {
    const b3Row = (self._data.branch3?.rows || []).find((x) => normCode6(x.code) === c6 || String(x.code) === String(code));
    if (!b3Row) return;
    const t = tempOf(b3Row.pe_pct, self._b3.emo, self._b3.cap), [zone, act] = zoneOf(t), ts = b3Row.ts_code || b3Row.code;
    const metrics = [
      ['逐股大霄温度', t == null ? '缺失' : `${num(t, 1)}°`, zone, t ?? 50],
      ['TTM 股息率', `${num(b3Row.div, 2)}%`, '分红护城河', Math.min(100, (b3Row.div || 0) * 15)],
      ['PE / 5Y分位', `${num(b3Row.pe, 2)}x`, `P${num(b3Row.pe_pct, 0)}`, b3Row.pe_pct ?? 50],
      ['PB / 10Y最低比', `${num(b3Row.pb, 2)}x`, b3Row.pb_ratio == null ? '—' : `${num(b3Row.pb_ratio, 2)}x最低`, clampPct(100 - ((b3Row.pb_ratio || 1) - 1) * 50)],
      ['距近1年低点', b3Row.dist_low == null ? '—' : `${sgn(b3Row.dist_low, 1)}%`, b3Row.baby || '—', clampPct(b3Row.dist_low ?? 50)],
      ['策略纪律', act, zone, t ?? 50],
    ];
    return openModal(
      self, `<span data-ctx="stock" data-code="${escAttr(ts)}" data-name="${escAttr(b3Row.name)}" style="display:inline-flex;align-items:center;gap:8px"><b>${esc(b3Row.name)}</b><span class="dx-modal-code">${esc(ts)}</span><span class="dx-pill ${pillClsOf(t)}">${esc(zone)}</span></span>`,
      `<div class="dx-dim-list">${metrics.map(([k, v, tag, p]) => `<div class="dx-dim-row"><div class="dx-dim-top"><span class="dx-dim-name">${esc(k)}</span><span class="dx-p10y-pill">${esc(tag)}</span></div><div class="dx-dim-val">${esc(v)}</div>${laserRailHtml(p)}</div>`).join('')}</div>${crossBoxHtml}<div class="dx-concl-box warn">该标的已入选价值好股票池（市值≥200亿 · 0&lt;PE≤25 · 股息率≥3%），暂不在 ${esc((b4.rows || []).length)} 只九维深度评分样本内。</div>`,
      { aria: `${b3Row.name} 好股价值拆解`, extraBtns: `<button type="button" class="dx-btn mini" data-open-kline="${escAttr(ts)}" data-open-name="${escAttr(b3Row.name)}">📈 打开 K 线</button>` },
    );
  }

  const dims = b4.dims || [], raw = r.raw || {}, g = r.partial ? '部分分' : (r.grade || '缺失'), ts = r.ts_code || r.code;
  const availDims = dims.filter((d) => r.dims?.[d.key] != null), availW = availDims.reduce((s, d) => s + d.weight, 0);
  const dimRowsHtml = dims.map((d) => {
    const v = r.dims?.[d.key], missing = v == null;
    const tone = missing ? 'neutral' : (v >= 80 ? 'cool' : (v < 50 ? 'hot' : 'neutral'));
    return `<div class="dx-dim-row"><div class="dx-dim-top"><span class="dx-dim-name">${esc(d.label)}<span class="dx-dim-w">${Math.round(d.weight * 100)}%</span></span><span class="dx-p10y-pill ${tone}">${missing ? '缺失' : `${num(v, 1)}分`}</span></div>${laserRailHtml(missing ? 0 : v, `${d.label}：${missing ? '缺失' : num(v, 1) + '分'}`)}<div class="dx-dim-sub">${esc(dimSubText(d.key, r, b4))}</div></div>`;
  }).join('');
  const rd = String(raw.report_date || ''), rdText = rd ? (rd.includes('-') ? rd : `${rd.slice(0, 4)}-${rd.slice(4, 6)}-${rd.slice(6, 8)}`) : '—';
  const conclText = r.partial
    ? `有效覆盖 ${availDims.length}/9 维（权重 ${num(availW, 2)}），当前总分为有效权重归一化评分。`
    : `九维命中 ${availDims.length}/9 维（权重 ${num(availW, 2)}），评定「${g}」·「${r.action || '—'}」｜ 财报期 ${rdText} · 总市值 ${num(raw.mcap, 0)} 亿。`;
  openModal(
    self, `<span data-ctx="stock" data-code="${escAttr(ts)}" data-name="${escAttr(r.name)}" style="display:inline-flex;align-items:center;gap:8px"><b>${esc(r.name)}</b><span class="dx-modal-code">${esc(ts)}</span><span class="dx-pill ${gradePillCls(r)}">${esc(g)}</span></span>`,
    `<div class="dx-total-row"><div style="display:flex;flex-direction:column;gap:6px;min-width:210px"><div class="dx-total-num"><b>${num(r.score, 1)}</b><span class="dx-muted">/ 100</span>${r.partial ? '' : starsHtml(r.stars)}</div>${laserRailHtml(r.score, `综合九维得分 ${num(r.score, 1)}`)}</div><div class="dx-total-meta"><b style="color:var(--fg-strong)">${esc(r.action || '部分维度评估')}</b><span>有效 ${availDims.length}/9 维（权重 ${num(availW, 2)}） · 财报期 ${esc(rdText)}</span></div></div>${crossBoxHtml}<div class="dx-dim-list">${dimRowsHtml}</div><div class="dx-concl-box${r.partial ? ' warn' : ''}">${esc(conclText)}</div>`,
    { aria: `${r.name} 九维评分详情`, extraBtns: `<button type="button" class="dx-btn mini" data-open-kline="${escAttr(ts)}" data-open-name="${escAttr(r.name)}">📈 打开 K 线</button>` },
  );
}

export function renderTab3(self) {
  const b3 = self._data.branch3 || {}, b4 = self._data.branch4 || {}, b3All = b3.rows || [], b4All = b4.rows || [], pane = self._pane('3');
  if (!pane) return;
  const pv = self._poolView || 'list', hasCross = (self._valCrossMap?.size || 0) > 0;
  const dropSpecs = {
    market: { prefix: '市场', opts: [['', '全部'], ...MARKETS.map((m) => [m, m])], activeWhenNot: '', get: () => self._b3.market, set: (v) => { self._b3.market = v; paintTab3Rows(self); } },
    act: { prefix: '纪律', opts: [['', '全部'], ...ACTS.map((a) => [a, a])], activeWhenNot: '', get: () => self._b3.act, set: (v) => { self._b3.act = v; paintTab3Rows(self); } },
    baby: { prefix: '形态', opts: [['', '全部'], ...BABIES.map((b) => [b, b])], activeWhenNot: '', get: () => self._b3.baby, set: (v) => { self._b3.baby = v; paintTab3Rows(self); } },
    sort: { prefix: '排序', opts: B3_SORT_OPTS, activeWhenNot: null, get: () => self._b3.sort, set: (v) => { self._b3.sort = v; paintTab3Rows(self); } },
    b4sort: { prefix: '排序', opts: B4_SORT_OPTS, activeWhenNot: null, get: () => self._b4.sort, set: (v) => { self._b4.sort = v; renderTab4List(self); } },
  };
  const filterDrops = ['market', 'act', 'baby', 'sort'].map((k) => {
    const sp = dropSpecs[k];
    return dxDropHtml(k, sp.prefix, sp.opts, sp.get(), { activeWhenNot: sp.activeWhenNot });
  }).join('');
  const sliders = [['emo', '市场情绪假设（恐惧 ↔ 贪婪）', ['0 极度恐惧', '50 中性', '100 极度贪婪']], ['cap', '长线资金假设（入场 ↔ 退出）', ['0 积极入场', '50 观望不动', '100 减持退出']]]
    .map(([k, title, marks]) => `<div class="dx-slider-item"><div class="dx-slider-hd"><b>${title}</b><span class="dx-slider-val" data-out="${k}">${self._b3[k]}</span></div><input type="range" min="0" max="100" step="1" data-sl="${k}" value="${self._b3[k]}"><div class="dx-slider-scale">${marks.map((m) => `<span>${m}</span>`).join('')}</div></div>`).join('');

  const cntBy = (fn) => b4All.filter(fn).length;
  const b4Chips = [['all', '全部', b4All.length], ['best', '极品好股', cntBy((r) => !r.partial && r.grade === '极品好股')], ['good', '优质好股', cntBy((r) => !r.partial && r.grade === '优质好股')], ['mid', '一般好股', cntBy((r) => !r.partial && r.grade === '一般好股')], ['other', '观察与部分分', cntBy((r) => r.partial || r.grade === '谨慎观察' || r.grade === '回避')]];
  const scope = self._b3.scope || 'all';

  pane.innerHTML = `<div class="dx-card"><div class="dx-card-hd"><div class="dx-card-title"><h2>价值好股池 · 低估高息 × 九维财报排雷</h2><span class="dx-card-sub">好股池 ${b3All.length} 只 ｜ 九维池 ${b4All.length} 只（财报期 ${esc(b4.report_max || b4.as_of || '—')}）</span></div>`
    + `<div class="dx-span-seg" data-pv-glide="pill" data-pool-view="1">${[['list', '📋 好股列表'], ['cards', '🃏 评分卡'], ['sphere', '🪐 3D星图']].map(([v, l]) => `<button type="button" data-pv="${v}"${pv === v ? ' class="on"' : ''}>${l}</button>`).join('')}</div></div>`
    + `<div data-pool-list-sec="1"${pv === 'list' ? '' : ' hidden'}>`
      + `<div class="dx-summary-strip" data-b3-sum="1" style="margin-bottom:10px"></div>`
      + `<div class="dx-sliders-box" style="margin-bottom:10px">${sliders}</div>`
      + `<div class="dx-filter-bar" style="margin-bottom:10px"><button type="button" class="dx-chip${scope === 'all' ? ' on' : ''}" data-b3scope="all">全部好股 ${b3All.length}</button><button type="button" class="dx-chip${scope === 'scored' ? ' on' : ''}" data-b3scope="scored">⭐ 九维已评</button>${hasCross ? `<button type="button" class="dx-chip${scope === 'notrap' ? ' on' : ''}" data-b3scope="notrap">🛡 排掉预期下修</button>` : ''}<button type="button" class="dx-chip${scope === 'fav' ? ' on' : ''}" data-b3scope="fav">★ 收藏 <span data-fav-cnt="3">${self._favs.size}</span></button>${filterDrops}<input class="dx-ctl-inp" type="text" data-f="q" placeholder="代码 / 名称检索" value="${escAttr(self._b3.q)}" style="width:136px"><button type="button" class="dx-btn mini" data-act="b3-reset">↺ 默认滑块</button></div>`
      + `<div class="dx-tbl-wrap"><table class="dx-tbl"><thead><tr><th>名称 / 代码 / PEG交叉</th><th class="n">现价</th><th class="n">当日%</th><th class="n">PE</th><th class="n">PB</th><th class="n" title="现PB ÷ 10Y最低PB">PB÷最低</th><th class="n">股息率%</th><th class="n">PE分位%</th><th class="n">距1Y低点</th><th class="n">大霄温度</th><th class="c">区间</th><th>操作纪律</th><th class="c">底部形态</th><th class="c">九维评分</th><th class="c">操作</th></tr></thead><tbody data-b3-tbody="1"></tbody></table></div>`
    + `</div>`
    + `<div data-pool-cards-sec="1"${pv !== 'list' ? '' : ' hidden'}>`
      + `<div class="dx-sc-toolbar" style="margin-bottom:10px"><input class="dx-ctl-inp" type="text" data-f="scq" placeholder="输入池内代码或名称，回车直看九维拆解" value="${escAttr(self._b4.q)}" style="width:240px"><button type="button" class="dx-btn primary mini" data-act="score">🔍 查看拆解</button>${dxDropHtml('b4sort', '排序', B4_SORT_OPTS, self._b4.sort)}<button type="button" class="dx-btn mini" data-act="b4dir">${self._b4.dir === 'desc' ? '↓ 从高到低' : '↑ 从低到高'}</button></div>`
      + `<div class="dx-sc-chips" style="margin-bottom:12px">${b4Chips.map(([k, l, c]) => `<button type="button" class="dx-chip${self._b4.filter === k ? ' on' : ''}" data-b4f="${k}">${l} ${c}</button>`).join('')}${hasCross ? `<button type="button" class="dx-chip${self._b4.filter === 'notrap' ? ' on' : ''}" data-b4f="notrap">🛡 排掉预期下修</button>` : ''}<button type="button" class="dx-chip${self._b4.filter === 'fav' ? ' on' : ''}" data-b4f="fav">★ 收藏 <span data-fav-cnt="4">${self._favs.size}</span></button></div>`
      + `<div class="dx-sphere-wrap" data-sphere-wrap="1"${pv === 'sphere' ? '' : ' hidden'}><div class="dx-sphere-stage"><div class="dx-sphere-hud"><span class="dx-sphere-hud-tag">🪐 好股票 3D 星图（拖动旋转 · 点击节点看九维拆解）</span><button type="button" class="dx-btn mini" data-act="spin-toggle">${self._b4.autoSpin ? '⏸ 暂停自转' : '▶ 开启自转'}</button></div><div data-sphere-host="1"></div><div class="dx-sphere-foot"><span>绿：极品/优质 · 黄：一般 · 红：观察 · 灰：部分分</span><span>前 42 强样本</span></div></div><div class="dx-spot-card" data-spot="1"></div></div>`
      + `<div data-b4-list="1"></div>`
    + `</div></div>`;

  bindDxDrops(pane, self, (k) => {
    const sp = dropSpecs[k];
    if (!sp) return null;
    return {
      opts: sp.opts, cur: sp.get(),
      set: (v) => { sp.set(v); syncDxDropDom(pane, k, sp.prefix, sp.opts, v, sp.activeWhenNot); },
    };
  });

  const runPick = () => {
    const q = (self._b4.q = (pane.querySelector('[data-f="scq"]').value || '').trim());
    if (!q) return;
    const hit = b4All.find((r) => String(r.code) === q || normCode6(r.code) === q) || b4All.find((r) => String(r.name) === q)
      || b4All.find((r) => String(r.code).startsWith(q) || String(r.name).includes(q))
      || b3All.find((r) => String(r.code) === q || String(r.name) === q || String(r.code).startsWith(q) || String(r.name).includes(q));
    if (hit) showScoreModal(self, hit.code);
    else openModal(self, '<b>未命中好股池</b>', `<div class="dx-empty">价值好股池与九维评分池内未找到「${esc(q)}」。</div>`);
  };

  const scq = pane.querySelector('[data-f="scq"]');
  if (scq) scq.onkeydown = (ev) => { if (ev.key === 'Enter') runPick(); };

  pane.oninput = (ev) => {
    const sl = ev.target.getAttribute?.('data-sl'), f = ev.target.getAttribute?.('data-f');
    if (sl) { self._b3[sl] = Number(ev.target.value); pane.querySelector(`[data-out="${sl}"]`).textContent = ev.target.value; paintTab3Rows(self); }
    else if (f === 'q') { self._b3.q = self._b4.q = ev.target.value.trim(); if (scq) scq.value = self._b4.q; paintTab3Rows(self); renderTab4List(self); }
    else if (f === 'scq') { self._b4.q = self._b3.q = ev.target.value.trim(); const lq = pane.querySelector('[data-f="q"]'); if (lq) lq.value = self._b3.q; renderTab4List(self); paintTab3Rows(self); }
  };

  pane.onclick = (ev) => {
    const t = ev.target;
    if (!t?.closest || t.closest('[data-open-kline]') || t.closest('[data-dxdrop]')) return;
    const toggleOn = (attr, el) => pane.querySelectorAll(`[${attr}]`).forEach((x) => x.classList.toggle('on', x === el));
    const pvBtn = t.closest('[data-pv]');
    if (pvBtn) {
      const nextPv = pvBtn.getAttribute('data-pv');
      self._poolView = nextPv; toggleOn('data-pv', pvBtn);
      pane.querySelector('[data-pool-list-sec="1"]').hidden = nextPv !== 'list';
      pane.querySelector('[data-pool-cards-sec="1"]').hidden = nextPv === 'list';
      pane.querySelector('[data-sphere-wrap="1"]').hidden = nextPv !== 'sphere';
      if (nextPv === 'sphere') ensureSphereMounted(self, pane);
      self._sphere?.setActive(self._tab === '3' && nextPv === 'sphere');
      return;
    }
    const scBtn = t.closest('[data-b3scope]');
    if (scBtn) { self._b3.scope = scBtn.getAttribute('data-b3scope'); toggleOn('data-b3scope', scBtn); return paintTab3Rows(self); }
    if (t.closest('[data-act="b3-reset"]')) {
      const d3 = b3.slider_default || { emo: 75, cap: 10 };
      ['emo', 'cap'].forEach((k) => { self._b3[k] = d3[k]; pane.querySelector(`[data-sl="${k}"]`).value = pane.querySelector(`[data-out="${k}"]`).textContent = String(d3[k]); });
      return paintTab3Rows(self);
    }
    if (t.closest('[data-act="score"]')) return runPick();
    const dir = t.closest('[data-act="b4dir"]'), sp = t.closest('[data-act="spin-toggle"]');
    if (dir) { self._b4.dir = self._b4.dir === 'desc' ? 'asc' : 'desc'; dir.textContent = self._b4.dir === 'desc' ? '↓ 从高到低' : '↑ 从低到高'; return renderTab4List(self); }
    if (sp) { self._b4.autoSpin = !self._b4.autoSpin; sp.textContent = self._b4.autoSpin ? '⏸ 暂停自转' : '▶ 开启自转'; return self._sphere?.setAutoSpin(self._b4.autoSpin); }
    const b4f = t.closest('[data-b4f]'), fav = t.closest('[data-fav]'), det = t.closest('[data-score-detail]') || t.closest('[data-jump-score]');
    if (b4f) { toggleOn('data-b4f', b4f); self._b4.filter = b4f.getAttribute('data-b4f'); return renderTab4List(self); }
    if (fav) { ev.stopPropagation(); self._toggleFav(normCode6(fav.getAttribute('data-fav'))); self._syncFavBadges(); paintTab3Rows(self); return renderTab4List(self); }
    if (det) return showScoreModal(self, det.getAttribute('data-score-detail') || det.getAttribute('data-jump-score'));
    const rowOrCard = t.closest('tr[data-raw-code], .dx-sc-item[data-raw-code]');
    if (rowOrCard && !t.closest('input, select, button')) showScoreModal(self, rowOrCard.getAttribute('data-raw-code'));
  };

  paintTab3Rows(self);
  renderTab4List(self);
  if (pv === 'sphere') ensureSphereMounted(self, pane);
}

const sliceMacroSeries = (ind, spObj) => {
  const e = Object.entries(ind.series || {});
  if (!e.length || !spObj || spObj.key === 'all') return e;
  const lastKey = String(e[e.length - 1][0]);
  if (/^\d{4}-\d{2}/.test(lastKey) && spObj.years) {
    const cutYr = Number(lastKey.slice(0, 4)) - spObj.years;
    const cutStr = `${String(cutYr).padStart(4, '0')}${lastKey.slice(4)}`;
    const filtered = e.filter(([k]) => String(k) >= cutStr);
    if (filtered.length >= 2) return filtered;
  }
  return e.slice(Math.max(0, e.length - (String(e[0][0]).includes('Q') ? spObj.quarters : spObj.months)));
};

function resolveMacroCats(inds) {
  const known = new Set(MACRO_CAT_META.map((c) => c.key));
  const extra = [];
  for (const x of inds) {
    if (x.cat && !known.has(x.cat)) {
      known.add(x.cat);
      extra.push({ key: x.cat, title: x.cat, icon: '📊', cls: 'cat-cn' });
    }
  }
  return [...MACRO_CAT_META.filter((c) => inds.some((x) => x.cat === c.key)), ...extra];
}

function paintMacroBody(self) {
  const host = self._pane('4')?.querySelector('[data-macro-body="1"]');
  if (!host) return;
  const allInds = self._data.macro?.indicators || [];
  const q = String(self._macro.q || '').trim().toLowerCase();
  const inds = q
    ? allInds.filter((x) => String(x.name || '').toLowerCase().includes(q) || String(x.key || '').toLowerCase().includes(q))
    : allInds;
  if (!inds.length) {
    host.innerHTML = '<div class="dx-card"><div class="dx-empty">未匹配到对应宏观或资金指标，请清空筛选词重试</div></div>';
    return;
  }
  const spObj = MACRO_SPANS.find((s) => s.key === self._macro.span) || MACRO_SPANS[2];
  const allCats = resolveMacroCats(inds);
  const cats = self._macro.cat === 'all' ? allCats : allCats.filter((c) => c.key === self._macro.cat);
  let uidCounter = 0;
  host.innerHTML = cats.map((cat) => {
    const items = inds.filter((x) => x.cat === cat.key);
    if (!items.length) return '';
    const isHeroSec = cat.key === '核心共振' || items.every((x) => x.is_hero);
    if (isHeroSec) {
      return `<section class="dx-macro-cat dx-hero-sec"><div class="dx-macro-cat-hd"><h3><span>${cat.icon}</span><span>${esc(cat.title)}</span></h3><span class="dx-muted">点击微舱展开 BOLL / 四态 MACD / 指数无前视叠图 ↗</span></div><div class="dx-hero-grid">${items.map((ind) => macroCardHtml(ind, cat.cls, spObj, sliceMacroSeries, uidCounter++)).join('')}</div></section>`;
    }
    const prim = items.filter((x) => !x.secondary), sec = items.filter((x) => x.secondary);
    const primHtml = prim.length ? `<div class="dx-macro-grid">${prim.map((ind) => macroCardHtml(ind, cat.cls, spObj, sliceMacroSeries, uidCounter++)).join('')}</div>` : '';
    const secHtml = sec.length
      ? `<details class="dx-sim-fold dx-macro-fold"${q ? ' open' : ''}><summary class="dx-sim-fold-sum"><div class="dx-sim-fold-left"><span class="dx-pill neutral">次级细分</span><b>更多低频与辅助细分指标（${sec.length} 项：固投 / 贷款 / 进口 / 消费信心 / 工业利润 / 用电 / R007）</b></div><span class="dx-sim-fold-right">展开 / 收起细分指标</span></summary><div class="dx-macro-grid">${sec.map((ind) => macroCardHtml(ind, cat.cls, spObj, sliceMacroSeries, uidCounter++)).join('')}</div></details>`
      : '';
    return `<section class="dx-macro-cat"><div class="dx-macro-cat-hd"><h3><span>${cat.icon}</span><span>${esc(cat.title)}</span></h3><span class="dx-muted">${prim.length} 项核心${sec.length ? ` + ${sec.length} 项细分` : ''}</span></div>${primHtml}${secHtml}</section>`;
  }).join('');
  bindMacroChartTooltips(host, inds, spObj, sliceMacroSeries);
}

export function renderTab4(self) {
  const pane = self._pane('4'), macro = self._data.macro || {}, inds = macro.indicators || [];
  if (!pane) return;
  if (!inds.length) { pane.innerHTML = '<div class="dx-card"><div class="dx-empty"><b>宏观经济序列暂未就绪</b><br>请稍后点击右上角「重新载入」</div></div>'; return; }
  const activeCats = resolveMacroCats(inds);
  const catCounts = { all: inds.length, ...Object.fromEntries(activeCats.map((c) => [c.key, inds.filter((x) => x.cat === c.key).length])) };
  pane.innerHTML = `<div class="dx-card dx-macro-head-card"><div class="dx-card-hd" style="margin-bottom:8px"><div class="dx-card-title"><h2>🌐 跨周期宏观共振与资金温度台</h2><span class="dx-pill neutral">法定披露滞后防前视</span></div><div class="dx-card-meta">最新数据日 <b class="dx-mono">${esc(macro.as_of || '—')}</b> · 共 ${inds.length} 项${macro.stale_cache ? ' <span class="dx-warn">（历史快照）</span>' : ''}</div></div>`
    + `<div class="dx-macro-bar" style="margin-top:0"><div class="dx-sc-chips" data-macro-cats="1"><button type="button" class="dx-chip${self._macro.cat === 'all' ? ' on' : ''}" data-mcat="all">全部 ${catCounts.all}</button>${activeCats.map((c) => `<button type="button" class="dx-chip${self._macro.cat === c.key ? ' on' : ''}" data-mcat="${escAttr(c.key)}">${c.icon} ${esc(c.key)} ${catCounts[c.key]}</button>`).join('')}</div>`
    + `<div class="dx-macro-bar-r"><input class="dx-ctl-inp" type="text" data-macro-q="1" placeholder="搜索宏观或资金指标" value="${escAttr(self._macro.q || '')}" style="width:152px"><div class="dx-span-seg" data-pv-glide="pill" data-macro-spans="1">${MACRO_SPANS.map((sp) => `<button type="button" data-mspan="${sp.key}"${self._macro.span === sp.key ? ' class="on"' : ''}>${esc(sp.label)}</button>`).join('')}</div></div></div></div>`
    + '<div data-macro-body="1" style="display:flex;flex-direction:column;gap:12px"></div>';

  const qInp = pane.querySelector('[data-macro-q="1"]');
  if (qInp) qInp.oninput = () => { self._macro.q = qInp.value; paintMacroBody(self); };
  pane.onclick = (ev) => {
    const mc = ev.target.closest('[data-mcat]'), ms = ev.target.closest('[data-mspan]'), card = ev.target.closest('[data-open-macro]');
    if (mc) { self._macro.cat = mc.getAttribute('data-mcat'); pane.querySelectorAll('[data-mcat]').forEach((x) => x.classList.toggle('on', x === mc)); paintMacroBody(self); }
    else if (ms) { self._macro.span = ms.getAttribute('data-mspan'); pane.querySelectorAll('[data-mspan]').forEach((x) => x.classList.toggle('on', x === ms)); paintMacroBody(self); }
    else if (card) { showMacroDetailModal(self, card.getAttribute('data-open-macro')); }
  };
  pane.onkeydown = (ev) => {
    if (ev.key !== 'Enter' && ev.key !== ' ') return;
    const card = ev.target.closest?.('[data-open-macro]');
    if (card) { ev.preventDefault(); showMacroDetailModal(self, card.getAttribute('data-open-macro')); }
  };
  paintMacroBody(self);
}

export const renderTab5 = renderTab4;
