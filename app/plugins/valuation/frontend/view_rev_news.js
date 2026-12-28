// Page 3 (预期修正雷达) + 共用明细弹窗构造器（统一估值页面微舱晶格风格 + 零工程师碎碎念）
import { clampPct, esc, fmtNum, fmtPct, fmtYi, panelHtml as panel, pegTone, valHeroCabinHtml } from './helpers.js';

const PEG_TAG = { down: ['is-ok', '低估'], warn: ['is-warn', '均衡'], up: ['is-up', '偏贵'], dim: ['', '—'] };

const divBarHtml = (v, mx, up = v >= 0) => {
  const half = Math.abs(v) / mx * 48;
  return `<div class="val-div-track"><div class="val-div-mid"></div><div class="val-div-bar ${up ? 'is-up' : 'is-down'}" style="left:${(up ? 50 : 50 - half).toFixed(1)}%;width:${half.toFixed(1)}%"></div></div>`;
};
const fmtSigned = (z) => `${Number(z) > 0 ? '+' : ''}${Number(z).toFixed(2)}%`;

export function renderRevisionPage(container, ctx) {
  const R = ctx.data?.revision || {};
  if (!R.ok) {
    container.innerHTML = panel('预期修正雷达', '机构今年 EPS 一致预期时序变化',
      `<div class="val-empty"><b>本期预期修正暂未就绪</b><br>${esc(R.reason || '同报告期观测样本不足（需 ≥2 期）')}<br>同报告期连续积累 ≥2 期观测后自动启用。</div>`);
    return;
  }
  const d = R.dist || {}, nb = R.neutral || {}, inds = Array.isArray(R.industries) ? R.industries : [], mxInd = Math.max(...inds.map((x) => Math.abs(Number(x.median_pct) || 0)), 1);
  const indHtml = inds.length ? inds.map((x) => {
    const v = Number(x.median_pct) || 0, pCls = v > 0 ? 'is-up' : (v < 0 ? 'is-ok' : '');
    return `<div class="val-div-row"><button type="button" class="val-link-btn" data-open-industry="${esc(x.industry)}" title="点击跳板块卡 · Shift点击过滤">${esc(x.industry)}</button>${divBarHtml(v, mxInd)}<span style="text-align:right;font-family:var(--font-mono);font-variant-numeric:tabular-nums"><span class="val-tag ${pCls}">${fmtSigned(v)}</span> <small class="val-tone-dim">n=${x.n}</small></span></div>`;
  }).join('') : '<div class="val-empty">行业样本均 &lt;3 只，暂不计算行业中位数</div>';

  const stockRowsHtml = (list, isUp) => {
    if (!Array.isArray(list) || !list.length) return '<div class="val-empty">本期无记录</div>';
    const mx = Math.max(...list.map((x) => Math.abs(Number(x.chg_pct) || 0)), 1);
    return list.map((x) => {
      const v = Number(x.chg_pct) || 0;
      return `<div class="val-div-row" style="grid-template-columns:minmax(0,1fr) 92px 76px" data-ctx="stock" data-code="${esc(x.code)}" data-name="${esc(x.name)}">`
        + `<div><button type="button" class="val-link-btn" data-open-kline="${esc(x.code)}" data-open-name="${esc(x.name)}">${esc(x.name)}</button> <span class="val-code-mono">${esc(x.code)}</span><div class="val-tone-dim" style="font-size:0.6875rem">EPS ${esc(x.eps_base)} → ${esc(x.eps_now)} · ${esc(x.industry)} · PEG ${fmtNum(x.peg, 2)}</div></div>`
        + `${divBarHtml(v, mx, isUp)}<span style="text-align:right"><span class="val-tag ${isUp ? 'is-up' : 'is-ok'}">${fmtSigned(v)}</span></span></div>`;
    }).join('');
  };
  const stockTagLines = (arr) => (arr || []).map((x) => `· <button type="button" class="val-link-btn" style="display:inline" data-open-kline="${esc(x.code)}" data-open-name="${esc(x.name)}" data-ctx="stock" data-code="${esc(x.code)}" data-name="${esc(x.name)}">${esc(x.name)}</button> <span class="val-tone-dim">(${esc(x.industry)})</span>：原始 ${fmtSigned(x.raw_pct)} → 中性化 ${fmtSigned(x.neutral_pct)}`).join('<br>');

  const matched = nb.dist_matched;
  const neuHtml = (!matched || !nb.n) ? `<div class="val-empty">行业样本不足（需 ≥${nb.min_industry_n || 3} 只），暂不做行业中性化对照</div>`
    : `<div class="val-rv-cmp"><div class="val-rv-box"><div class="val-kpi-lab">原始上修比例</div><div class="v">${matched.up_pct}%</div><div class="val-tone-dim" style="font-size:0.675rem">上修 ${matched.up} / 下修 ${matched.down}</div></div><div class="val-tone-dim" style="font-size:1.1rem">→</div><div class="val-rv-box"><div class="val-kpi-lab">行业中性化后</div><div class="v">${nb.up_pct}%</div><div class="val-tone-dim" style="font-size:0.675rem">上修 ${nb.up} / 下修 ${nb.down}</div></div></div>`
      + `<div class="val-tone-dim" style="font-size:0.7rem">可比子样本 <b>${nb.n}</b> 只 · 剔除行业共同β后识别个股独立α修正</div>`
      + (nb.camouflage_list?.length ? `<div class="val-rv-note"><b>⚠️ ${nb.camouflage_n} 只「行业共同修正」伪装：</b>扣除行业中位数后不再显著。<br>${stockTagLines(nb.camouflage_list)}</div>` : '<div class="val-rv-note is-info">本窗口无「原始显著、中性化后消失」的行业伪装。</div>')
      + (nb.revealed_list?.length ? `<div class="val-rv-note is-info"><b>🔍 ${nb.revealed_n} 只「独立α显现」：</b>扣除行业反向变动后显现独立上修/下修。<br>${stockTagLines(nb.revealed_list)}</div>` : '');

  const thr = d.move_thr_pct ?? 0.5, settleNote = R.settle_gap && R.n_settle_moved ? ` · 已剔除换季首日(${esc(R.settle_gap)}) ${R.n_settle_moved} 只重估跳变` : '';
  const medNum = Number(d.median_pct) || 0;
  const heroHtml = `<div class="val-rv-kpis">`
    + valHeroCabinHtml({ label: '一致预期上修', val: String(d.up ?? 0), unit: '只', pill: `${d.up_pct ?? 0}%`, pillTone: 'hot', sub: `修正幅度 > +${thr}%`, railPct: d.up_pct ?? 0, railTip: '一致预期上修占比' })
    + valHeroCabinHtml({ label: '预期维持平稳', val: String(d.flat ?? 0), unit: '只', pill: `${d.flat_pct ?? 0}%`, pillTone: '', sub: `波动于 ±${thr}% 区间内`, railPct: d.flat_pct ?? 0, railTip: '一致预期平稳占比' })
    + valHeroCabinHtml({ label: '一致预期下修', val: String(d.down ?? 0), unit: '只', pill: `${d.down_pct ?? 0}%`, pillTone: 'cool', sub: `修正幅度 < −${thr}%`, railPct: d.down_pct ?? 0, railTip: '一致预期下修占比' })
    + valHeroCabinHtml({ label: '修正幅度中位', val: fmtPct(d.median_pct, 2), unit: '', pill: medNum > 0 ? '偏暖上调' : (medNum < 0 ? '偏冷下调' : '持平'), pillTone: medNum > 0 ? 'hot' : (medNum < 0 ? 'cool' : ''), sub: `观测窗 ${R.base_date || '—'} → ${R.latest || '—'}`, railPct: clampPct(50 + medNum * 12), railTip: '全可比样本修正幅度中位数' })
    + valHeroCabinHtml({ label: '同报告期样本', val: String(d.n ?? 0), unit: '只', pill: String(R.report_period || '').slice(0, 10) || '同季', pillTone: '', sub: '同报告期双时点可比池', railPct: 100, railTip: '同报告期有效双观测样本' })
    + `</div>`;

  container.innerHTML =
    heroHtml
    + `<div class="val-grid-2">${panel('行业修正中位数', `窗口 ${esc(R.base_date)} → ${esc(R.latest)}${settleNote}`, indHtml)}${panel('行业中性化对照', '分辨个股独立修正 vs 行业共同变动', neuHtml)}</div>`
    + `<div class="val-grid-2">${panel('上修榜', '预期上调幅度居前 · 点击开 K 线', stockRowsHtml(R.up_top, true))}${panel('下修榜', '预期下调幅度居前 · 点击开 K 线', stockRowsHtml(R.down_top, false))}</div>`;
}

export function buildStockListTableHtml(list) {
  if (!list?.length) return '<div class="val-empty">无匹配标的</div>';
  const trs = list.slice(0, 150).map((r, i) => {
    const [ptCls, ptTxt] = PEG_TAG[pegTone(r.peg)] || ['', ''];
    return `<tr data-ctx="stock" data-code="${esc(r.code)}" data-name="${esc(r.name)}"><td class="l">${i + 1}</td><td class="l"><button type="button" class="val-link-btn" data-open-kline="${esc(r.code)}" data-open-name="${esc(r.name)}">${esc(r.name)}</button> <span class="val-code-mono">${esc(r.code)}</span></td><td class="l val-tone-dim">${esc(r.industry || '—')}</td><td>${fmtNum(r.price, 2)}</td><td>${fmtNum(r.pe_fwd, 1)}x</td><td>${fmtPct(r.g_pct, 1, false)}</td><td><b>${fmtNum(r.peg, 2)}</b> ${ptCls ? `<span class="val-tag ${ptCls}">${ptTxt}</span>` : ''}</td><td>${fmtNum(r.peg_cagr, 2)}</td><td>${fmtNum(r.peg_cons, 2)}</td><td>${fmtYi(r.mcap_yi)}</td></tr>`;
  }).join('');
  return `<table class="val-cmp-tbl"><thead><tr><th class="l">#</th><th class="l">标的</th><th class="l">行业</th><th>现价</th><th>前向PE</th><th>增速G</th><th>PEG(1Y)</th><th>PEG(CAGR)</th><th>PEG(保守)</th><th>市值</th></tr></thead><tbody>${trs}</tbody></table>`;
}

export function openCalcModal(modalApi, r, data, dxHit = null) {
  if (!r) return;
  const meta = data?.meta || {}, pm = meta.peg_metrics || {};
  const pegBadge = (v) => { const [c, t] = PEG_TAG[pegTone(v)] || ['', '']; return c ? ` <span class="val-tag ${c}">${t}</span>` : ''; };
  const cell = ([k, vHtml, note]) => `<div class="val-calc-cell"><div class="k">${k}</div><div class="v">${vHtml}</div>${note ? `<div class="val-tone-dim" style="font-size:0.6875rem;margin-top:2px">${note}</div>` : ''}</div>`;
  const row1 = [
    ['最新现价', esc(fmtNum(r.price, 2))], ['今年一致预期 EPS', esc(fmtNum(r.eps_cur, 3))],
    ['预测区间 min~max', esc(`${fmtNum(r.eps_min, 2)} ~ ${fmtNum(r.eps_max, 2)}`)], ['覆盖机构数', esc(r.analyst_count == null ? '—' : `${r.analyst_count} 家`)],
    ['前向 PE', esc(r.pe_fwd == null ? '—' : fmtNum(r.pe_fwd, 1) + 'x')], ['明年增速 G', esc(fmtPct(r.g_pct, 1, false))],
    ['未来2年 CAGR', esc(fmtPct(r.cagr_fwd2y_pct, 1, false))], ['PE 历史分位', esc(r.pe3y_pct == null ? '—' : Math.round(r.pe3y_pct) + '%')],
  ];
  const row2 = [
    ['PEG · 1年G', `${esc(fmtNum(r.peg, 2))}${pegBadge(r.peg)}`],
    ['PEG · 2年CAGR', `${esc(fmtNum(r.peg_cagr, 2))}${pegBadge(r.peg_cagr)}`],
    ['PEG · 保守', `${esc(fmtNum(r.peg_cons, 2))}${pegBadge(r.peg_cons)}`, '分母取更慢增速'],
    ['六维打分', esc(r.score_total == null ? '—' : `${fmtNum(r.score_total, 1)} (${r.score_grade || '—'})`), '全A横截面综合评级'],
  ];
  if (dxHit) row2.push(['大霄价值交叉', `<span class="val-tag ${dxHit.tone}">${esc(dxHit.badge)}</span>`, esc(dxHit.grade)]);
  modalApi.open(`PEG 估值拆解 · ${r.name}`, `${r.code} · ${r.industry || '未知行业'}`,
    `<div class="val-formula">PEG = 前向PE ÷ (增速 × 100) · 三口径分母分别为 明年增速G / 2年CAGR / 保守取更慢者</div><div class="val-calc-grid">${row1.map(cell).join('')}</div><div class="val-calc-grid">${row2.map(cell).join('')}</div><div class="val-tone-dim" style="font-size:0.71rem">口径一致性：${r.peg_consistent == null ? '—' : (r.peg_consistent ? '一致' : '分歧')}${r.rank_spread != null ? `（名次离散度 ${r.rank_spread} / 容差 ${pm.rank_tol || '—'}）` : ''} · 报告期：${esc(meta.report_period_short || '—')}</div>`);
}

export function openKpiModal(modalApi, kpiId, derived) {
  const byPeg = (arr) => arr.slice().sort((a, b) => (a.peg ?? 999) - (b.peg ?? 999));
  const thr = derived.quant.threshold != null ? derived.quant.threshold.toFixed(2) : '—', lowSpec = ['本期低估名单（分位口径）', `PEG ≤ ${thr} · 共 ${derived.ok.length} 只`, byPeg(derived.ok)];
  const specs = {
    pool: ['候选股池明细', `共 ${derived.pool.length} 只`, derived.pool], valid: ['有效 PEG 标的', `共 ${derived.valid.length} 只`, byPeg(derived.valid)], quantile: lowSpec, median: lowSpec,
    steep: ['增速陡峭预警', `G − 2Y CAGR > 10pct · 共 ${derived.steepList.length} 只`, derived.steepList], def: ['防御溢价标的', `G < 8% 且 PEG ≥ 3 · 共 ${derived.defList.length} 只`, derived.defList],
    pelow: ['PE 历史低位（<25%）', `共 ${derived.peLowList.length} 只`, derived.peLowList], pefwd: ['前向 PE 升序明细', `有效样本 ${derived.valid.length} 只`, derived.valid.slice().sort((a, b) => (a.pe_fwd ?? 999) - (b.pe_fwd ?? 999))],
    gavg: ['预期增速 G 降序明细', `有效样本 ${derived.valid.length} 只`, derived.valid.slice().sort((a, b) => (b.g_pct ?? -999) - (a.g_pct ?? -999))],
    cagr: ['未来 2 年 CAGR 降序', '有效样本', derived.valid.filter((r) => r.cagr_fwd2y_pct != null).sort((a, b) => b.cagr_fwd2y_pct - a.cagr_fwd2y_pct)],
    small: ['小盘标的（<100亿）', '中小市值成长样本', derived.pool.filter((r) => r.mcap_yi != null && r.mcap_yi < 100)],
  };
  if (specs[kpiId]) { const [t, sub, list] = specs[kpiId]; return modalApi.open(t, sub, buildStockListTableHtml(list)); }
  const { pm, neu } = derived;
  modalApi.open('多口径一致性与分层摘要', `PEG<1 共 ${derived.okHard.length} 只（${derived.okRatio.toFixed(1)}%）`,
    `<div class="val-formula">三口径齐全 ${pm.n_triple || 0} 只 · Spearman(1Y vs CAGR) = ${pm.spearman_1y_cagr ?? '—'} · 口径一致 ${pm.consistent_n || 0} 只（${pm.consistent_pct ?? '—'}%）</div>${neu.overlap ? `<p style="margin-top:8px">原始榜与行业中性榜重合 <b>${neu.overlap.hit_n}/${neu.overlap.k}（${neu.overlap.hit_pct}%）</b>。</p>` : ''}`);
}
