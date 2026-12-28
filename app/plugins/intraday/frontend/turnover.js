// intraday 卡 · 两市量能 · 市场广度一体卡（11柱山峰分布 + 斜切拔河条 + 成交对比/盘面表现/封板中位数三微卡）
import { esc, num, pct, clsUp as cls, fmtAmount } from './format.js';

const fmtInt = (v) => { const n = Number(v); return (v != null && v !== '' && isFinite(n)) ? Math.round(n).toLocaleString('en-US') : '—'; };
const fmtRawInt = (v) => { const n = Number(v); return (v != null && v !== '' && isFinite(n)) ? String(Math.round(n)) : '—'; };
const finOrNull = (v) => {
  if (v == null || v === '' || typeof v === 'boolean') return null;
  const n = Number(v);
  return isFinite(n) ? n : null;
};
const fmtSignedDelta = (prefix, d) => {
  const n = Number(d);
  if (!isFinite(n)) return '';
  return `${prefix}${n > 0 ? '+' : (n < 0 ? '−' : '±')}${Math.abs(Math.round(n))}`;
};

export const br880AmountTxt = (breadth) => { const a = breadth?.today?.amount; return a != null ? fmtAmount(a) : '<span class="muted">无数据</span>'; };
export const isClosed = (t) => t?.progress != null && Number(t.progress) >= 1;

export function forecastRowHtml(t) {
  const o = t || {}, prog = o.progress == null ? null : Number(o.progress);
  const total = o.total_amount == null ? null : Number(o.total_amount), fc = o.forecast_full_day_amount == null ? null : Number(o.forecast_full_day_amount);
  let denom = '';
  if (prog != null) {
    const w = (o.estimate_method === 'profile' && total > 0 && fc > 0) ? (total / fc) : null;
    denom = (w != null && w >= 0.005 && w <= 1.05)
      ? ` <span class="src" title="预估 = 今日累计 ÷ 量能进度（近 20 日同刻中位数）">${num(w * 100, 0)}%</span>`
      : ` <span class="src" title="预估 = 今日累计 ÷ 时间进度">${num(prog * 100, 0)}%</span>`;
  }
  return `<div class="to-kv"><span class="to-lab">预估全天</span><span class="to-val" title="${o.estimated ? '按进度动态估算全天成交额' : '全天成交额'}">${fmtAmount(o.forecast_full_day_amount)}${denom}</span></div>`;
}

function calcTurnoverDiff(to, breadth) {
  const t = to || {}, closed = isClosed(t);
  const curAmt = breadth?.today?.amount != null ? Number(breadth.today.amount) : (t.total_amount != null ? Number(t.total_amount) : null);
  const prevReal = t.prev_time_source === 'qmt-1m' && t.prev_same_time_amount != null;
  const prevAmt = prevReal ? Number(t.prev_same_time_amount) : (closed && breadth?.prev?.amount != null ? Number(breadth.prev.amount) : null);
  if (!(curAmt > 0 && prevAmt > 0)) return null;
  const diffAmt = curAmt - prevAmt;
  const diffPct = (prevReal && t.prev_same_time_diff_pct != null) ? Number(t.prev_same_time_diff_pct) : ((diffAmt / prevAmt) * 100);
  return { curAmt, prevAmt, diffAmt, diffPct, closed };
}

export function turnoverKvHtml(to, breadth) {
  const t = to || {}, prevReal = t.prev_time_source === 'qmt-1m' && t.prev_same_time_amount != null, closed = isClosed(t);
  const fallbackPrev = closed && !prevReal && breadth?.prev?.amount != null ? Number(breadth.prev.amount) : null;
  const prevTxt = prevReal ? fmtAmount(t.prev_same_time_amount) : (fallbackPrev != null ? fmtAmount(fallbackPrev) : '<span class="muted">无数据</span>');
  return `<div class="to-kv"><span class="to-lab">${closed ? '今日全天' : '当前累计'}</span><span class="to-val">${br880AmountTxt(breadth)}</span></div>`
    + `<div class="to-kv"><span class="to-lab">${closed ? '昨日全天' : '昨日同刻'}</span><span class="to-val">${prevTxt}</span></div>`
    + (closed ? '' : forecastRowHtml(t));
}

export const turnoverCompareHtml = (to, breadth) => {
  const d = calcTurnoverDiff(to, breadth);
  const badge = d
    ? `<span class="to-delta-pill ${d.diffPct > 0 ? 'is-up' : (d.diffPct < 0 ? 'is-dn' : '')}">${d.diffAmt > 0 ? '+' : (d.diffAmt < 0 ? '−' : '±')}${fmtAmount(Math.abs(d.diffAmt))} (${pct(d.diffPct, 1)})</span>`
    : '';
  return `<div class="it-to-card to-c-vol"><div class="it-to-h"><span>成交对比</span>${badge}</div>${turnoverKvHtml(to, breadth)}</div>`;
};

export const turnoverFootHtml = (to) => `<div class="src to-foot">${esc(to?.asof || '')}${to?.source ? ' · ' + esc(to.source) : ''}</div>`;

const hm2m = (t) => { const p = String(t == null ? '' : t).split(':'), h = +p[0], m = +p[1]; return (isNaN(h) || isNaN(m)) ? null : h * 60 + m; };
const intraSlot = (m) => (m <= 690 ? m - 570 : 120 + (m - 780));

function pickTurnoverSeries(arr) {
  const byMin = new Map();
  (arr || []).forEach((p) => {
    const m = hm2m(p?.t), a = Number(p?.a);
    if (m != null && ((m >= 570 && m <= 690) || (m >= 780 && m <= 900)) && isFinite(a)) byMin.set(m, a);
  });
  const pts = [...byMin.entries()].sort((a, b) => a[0] - b[0]).map(([m, a]) => ({ m, a }));
  if (pts.length >= 1 && pts[0].m > 570 && pts[0].m <= 576) pts.unshift({ m: 570, a: 0 });
  return pts;
}

export function turnoverChart(to) {
  const t = to || {}, st = pickTurnoverSeries(t.series_today), sp = pickTurnoverSeries(t.series_prev);
  if (!st.length && !sp.length) return '<div class="to-mini-empty">分时量能累积后显示</div>';
  const W = 210, H = 68, padX = 4, padY = 5, X = (m) => padX + (intraSlot(m) / 240) * (W - 2 * padX);
  const maxY = Math.max(1, ...st.map((p) => p.a), ...sp.map((p) => p.a));
  const baseY = H - padY, Y = (a) => baseY - (a / maxY) * (H - 2 * padY);
  const path = (arr) => arr.map((p, i) => `${i ? 'L' : 'M'}${num(X(p.m), 1)},${num(Y(p.a), 1)}`).join(' ');
  const midX = num(X(690), 1), pToday = st.length ? path(st) : '', pPrev = sp.length ? path(sp) : '';
  let prevArea = '', dotHtml = '';
  if (sp.length >= 2) {
    const x0 = num(X(sp[0].m), 1), xEnd = num(X(sp[sp.length - 1].m), 1);
    prevArea = `<path class="to-prev-area" d="${pPrev} L${xEnd},${num(baseY, 1)} L${x0},${num(baseY, 1)} Z"/>`;
  }
  if (st.length >= 1) {
    const last = st[st.length - 1];
    dotHtml = `<circle class="to-today-dot" cx="${num(X(last.m), 1)}" cy="${num(Y(last.a), 1)}" r="2.4"/>`;
  }
  return `<svg class="to-chart" viewBox="0 0 ${W} ${H}" preserveAspectRatio="none" role="img" aria-label="今日累计成交额与昨日全天基准曲线">`
    + `<line x1="${midX}" y1="${padY}" x2="${midX}" y2="${baseY}" class="to-mid"/>${prevArea}`
    + (pPrev ? `<path class="to-prev" d="${pPrev}"/>` : '')
    + (pToday ? `<path class="to-today" d="${pToday}"/>${dotHtml}` : '')
    + `</svg>`;
}

export function classifySizeStyle(lPct, mPct, sPct) {
  const L = Number(lPct), M = Number(mPct), S = Number(sPct);
  if (!isFinite(L) || !isFinite(M) || !isFinite(S)) return { text: '指数待就绪', tone: '' };
  const maxV = Math.max(L, M, S), minV = Math.min(L, M, S), span = maxV - minV;
  const avg = (L + M + S) / 3, spread = L - S;
  if (span < 0.25) {
    if (avg >= 0.35) return { text: '大小盘同步走强', tone: 'is-up' };
    if (avg <= -0.35) return { text: '大小盘同步走弱', tone: 'is-dn' };
    return { text: '大小盘窄幅均衡', tone: '' };
  }
  if (L > 0.1 && S < -0.1 && spread >= 0.35) return { text: '大盘强 · 小盘弱', tone: '' };
  if (S > 0.1 && L < -0.1 && -spread >= 0.35) return { text: '小盘强 · 大盘弱', tone: '' };
  if (minV >= 0) {
    if (spread >= 0.35 && L >= M) return { text: '大盘权重领涨', tone: 'is-up' };
    if (-spread >= 0.35 && S >= M) return { text: '中小盘更活跃', tone: 'is-up' };
    return { text: M >= L && M >= S ? '中盘股相对占优' : '大小盘普涨', tone: 'is-up' };
  }
  if (maxV <= 0) {
    if (spread <= -0.3 && L <= M) return { text: '大盘股更弱', tone: 'is-dn' };
    if (spread >= 0.3 && S <= M) return { text: '中小盘股更弱', tone: 'is-dn' };
    return { text: M <= L && M <= S ? '中盘股更弱' : '大小盘普跌', tone: 'is-dn' };
  }
  if (L <= minV && L <= S - 0.25) return { text: '大盘股更弱', tone: 'is-dn' };
  if (S <= minV && S <= L - 0.25) return { text: '中小盘股更弱', tone: 'is-dn' };
  if (S >= maxV && S >= L + 0.25) return { text: '中小盘更活跃', tone: 'is-up' };
  if (L >= maxV && L >= S + 0.25) return { text: '大盘权重抗跌', tone: 'is-up' };
  return { text: '大小盘温和分化', tone: '' };
}

export function turnoverBreadthVisualHtml(breadth, dist) {
  const dOk = Boolean(dist && dist.available), bt = breadth?.today || {}, bp = breadth?.prev || {};
  const hasBt = bt.up != null && bt.down != null;
  if (!dOk && !hasBt) return '';

  const up = Number(dOk ? dist.up : bt.up) || 0;
  const down = Number(dOk ? dist.down : bt.down) || 0;
  const rawTotal = Number(dOk ? dist.total : bt.total) || 0;
  const flat = dOk ? (Number(dist.flat) || 0) : (bt.flat != null ? Number(bt.flat) : Math.max(0, rawTotal - up - down));
  const total = Math.max(1, up + flat + down);
  const upPct = ((up / total) * 100).toFixed(1), dnPct = ((down / total) * 100).toFixed(1);

  const byKey = Object.create(null);
  if (dOk && Array.isArray(dist.tiers)) dist.tiers.forEach((r) => { if (r?.key) byKey[r.key] = r; });
  const ztVal = dOk && dist.limit_up != null ? Number(dist.limit_up) : (bt.limit_up != null ? Number(bt.limit_up) : null);
  const dtVal = dOk && dist.limit_down != null ? Number(dist.limit_down) : (bt.limit_down != null ? Number(bt.limit_down) : null);

  const cols = [
    { lbl: '涨停', val: ztVal, role: 'up-lim', tip: dOk ? `非ST涨停 ${dist.limit_up} 家 · ST涨停 ${dist.st_limit_up ?? 0} 家` : '880006 涨停家数' },
    { lbl: '≥7%', val: dOk ? Number(byKey['7p']?.up || 0) : null, role: 'up' },
    { lbl: '5-7', val: dOk ? Number(byKey['5_7']?.up || 0) : null, role: 'up' },
    { lbl: '3-5', val: dOk ? Number(byKey['3_5']?.up || 0) : null, role: 'up' },
    { lbl: '0-3', val: dOk ? Number(byKey['0_3']?.up || 0) : null, role: 'up-main' },
    { lbl: '平', val: flat, role: 'flat', tip: `平盘 ${fmtInt(flat)} 家` },
    { lbl: '0-3', val: dOk ? Number(byKey['0_3']?.down || 0) : null, role: 'dn-main' },
    { lbl: '3-5', val: dOk ? Number(byKey['3_5']?.down || 0) : null, role: 'dn' },
    { lbl: '5-7', val: dOk ? Number(byKey['5_7']?.down || 0) : null, role: 'dn' },
    { lbl: '≥7%', val: dOk ? Number(byKey['7p']?.down || 0) : null, role: 'dn' },
    { lbl: '跌停', val: dtVal, role: 'dn-lim', tip: dOk ? `非ST跌停 ${dist.limit_down} 家 · ST跌停 ${dist.st_limit_down ?? 0} 家` : (dist?.sim_replay ? '1m 契约留空' : '跌停家数') },
  ];
  const maxSqrt = Math.sqrt(Math.max(1, ...cols.map((c) => (c.val != null && c.val > 0 ? c.val : 0))));
  const mtnHtml = `<div class="to-mtn" role="group" aria-label="全市场11档涨跌分布柱状图">${cols.map((c) => {
    const na = c.val == null || !isFinite(c.val);
    const ratio = na ? 0.08 : (c.val <= 0 ? 0.05 : Math.max(0.10, Math.min(1, Math.sqrt(c.val) / maxSqrt)));
    const tip = c.tip ? ` title="${esc(c.tip)}"` : '';
    return `<div class="to-hm-col is-${c.role}${na ? ' is-na' : ''}"${tip}>`
      + `<span class="to-hm-n">${na ? '—' : fmtRawInt(c.val)}</span>`
      + `<span class="to-hm-stage"><i class="to-hm-bar" style="height:${(ratio * 100).toFixed(1)}%"></i></span>`
      + `<span class="to-hm-lbl">${esc(c.lbl)}</span></div>`;
  }).join('')}</div>`;

  const W = 400, slant = 5, gap = 2.2;
  let polys = '';
  if (up <= 0 && flat <= 0) {
    polys = `<polygon class="to-tug-dn" points="0,0 ${W},0 ${W},10 0,10"/>`;
  } else if (down <= 0 && flat <= 0) {
    polys = `<polygon class="to-tug-up" points="0,0 ${W},0 ${W},10 0,10"/>`;
  } else if (flat <= 0) {
    const cut = Math.min(W - 4, Math.max(slant + 4, (up / total) * W));
    polys = `<polygon class="to-tug-up" points="0,0 ${num(cut - gap / 2, 1)},0 ${num(cut - gap / 2 - slant, 1)},10 0,10"/>`
      + `<polygon class="to-tug-dn" points="${num(cut + gap / 2, 1)},0 ${W},0 ${W},10 ${num(cut + gap / 2 - slant, 1)},10"/>`;
  } else if (up <= 0) {
    const fEnd = Math.min(W - 4, Math.max(slant + 6, (flat / total) * W));
    polys = `<polygon class="to-tug-flat" points="0,0 ${num(fEnd - gap / 2, 1)},0 ${num(fEnd - gap / 2 - slant, 1)},10 0,10"/>`
      + (down > 0 ? `<polygon class="to-tug-dn" points="${num(fEnd + gap / 2, 1)},0 ${W},0 ${W},10 ${num(fEnd + gap / 2 - slant, 1)},10"/>` : '');
  } else if (down <= 0) {
    const uEnd = Math.min(W - 6, Math.max(slant + 4, (up / total) * W));
    polys = `<polygon class="to-tug-up" points="0,0 ${num(uEnd - gap / 2, 1)},0 ${num(uEnd - gap / 2 - slant, 1)},10 0,10"/>`
      + `<polygon class="to-tug-flat" points="${num(uEnd + gap / 2, 1)},0 ${W},0 ${W},10 ${num(uEnd + gap / 2 - slant, 1)},10"/>`;
  } else {
    const fSpan = Math.max(6, Math.min(64, (flat / total) * W));
    const cMid = Math.min(W - fSpan / 2 - 2, Math.max(fSpan / 2 + slant + 2, (up / total) * W));
    const x1 = cMid - fSpan / 2, x2 = cMid + fSpan / 2;
    polys = `<polygon class="to-tug-up" points="0,0 ${num(x1, 1)},0 ${num(x1 - slant, 1)},10 0,10"/>`
      + `<polygon class="to-tug-flat" points="${num(x1 + gap, 1)},0 ${num(x2 - gap, 1)},0 ${num(x2 - gap - slant, 1)},10 ${num(x1 + gap - slant, 1)},10"/>`
      + `<polygon class="to-tug-dn" points="${num(x2, 1)},0 ${W},0 ${W},10 ${num(x2 - slant, 1)},10"/>`;
  }
  const tugTip = `上涨 ${fmtInt(up)} (${upPct}%) ｜ 平盘 ${fmtInt(flat)} ｜ 下跌 ${fmtInt(down)} (${dnPct}%)${bp.up != null ? ` · 昨涨 ${fmtInt(bp.up)}/跌 ${fmtInt(bp.down)}` : ''}`;
  const tugHtml = `<div class="to-tug" title="${esc(tugTip)}">`
    + `<span class="to-tug-n is-up">${fmtRawInt(up)}</span>`
    + `<div class="to-tug-track"><svg class="to-tug-svg" viewBox="0 0 ${W} 10" preserveAspectRatio="none" aria-hidden="true">${polys}</svg></div>`
    + `<span class="to-tug-n is-dn">${fmtRawInt(down)}</span></div>`;

  const replayHint = (!dOk && dist?.sim_replay)
    ? `<div class="to-mtn-note">回放防未来态：1m 历史仅开放指数级涨跌与涨停（880005/880006），个股分档与跌停留空</div>`
    : '';
  return mtnHtml + tugHtml + replayHint;
}

function turnoverVolTileHtml(to, breadth, chartHtml) {
  const t = to || {}, closed = isClosed(t), d = calcTurnoverDiff(t, breadth);
  let pillHtml = '';
  if (d) {
    const verb = d.diffAmt > 0 ? '放量' : (d.diffAmt < 0 ? '缩量' : '持平');
    const tone = d.diffPct > 0 ? 'is-up' : (d.diffPct < 0 ? 'is-dn' : '');
    pillHtml = `<span class="to-delta-pill ${tone}" title="较昨日${closed ? '全天' : '同时刻'}成交额增减">${verb}${fmtAmount(Math.abs(d.diffAmt))} ${pct(d.diffPct, 1)}</span>`;
  } else {
    pillHtml = `<span class="to-hd-sub">${closed ? '收盘定格' : '待昨对比'}</span>`;
  }
  const innerChart = chartHtml != null ? chartHtml : turnoverChart(t);
  return `<div class="it-to-card to-c-vol"><div class="it-to-h"><span>成交对比</span>${pillHtml}</div>`
    + `<div class="to-vol-viz">${innerChart}</div>`
    + `<div class="to-kv-list">${turnoverKvHtml(t, breadth)}</div></div>`;
}

export function turnoverStyleTileHtml(quotes) {
  const byCode = Object.create(null);
  (quotes || []).forEach((q) => { if (q?.code) byCode[String(q.code).trim().toUpperCase()] = q; });
  const qL = byCode['000300.SH'] || byCode['000016.SH'];
  const qM = byCode['000905.SH'];
  const qS = byCode['000852.SH'] || byCode['399303.SZ'];
  const pL = finOrNull(qL?.change_pct), pM = finOrNull(qM?.change_pct), pS = finOrNull(qS?.change_pct);
  const ready = pL != null && pM != null && pS != null;
  const vd = ready ? classifySizeStyle(pL, pM, pS) : { text: '指数待就绪', tone: '' };

  let vizHtml = '<div class="to-mini-empty">等待宽基指数截面</div>';
  let footHtml = '<div class="to-mini-rows"><div class="to-mini-r"><span>大小差</span><b>—</b></div><div class="to-mini-r"><span>强弱</span><b>—</b></div></div>';
  if (ready) {
    const items = [
      { k: '大', name: qL.name || '沪深300', v: pL },
      { k: '中', name: qM.name || '中证500', v: pM },
      { k: '小', name: qS.name || '中证1000', v: pS },
    ];
    const maxAbs = Math.max(0.5, ...items.map((x) => Math.abs(x.v)));
    const midY = 40, maxH = 22, xs = [32, 90, 148];
    const bars = items.map((it, i) => {
      const h = Math.max(3, Math.min(maxH, (Math.abs(it.v) / maxAbs) * maxH));
      const up = it.v >= 0, y = up ? (midY - h) : midY;
      const pctY = up ? (y - 4.5) : (y + h + 10.5);
      const lblY = up ? (midY + 12) : (midY - 5);
      const toneCls = it.v > 0 ? 'is-up' : (it.v < 0 ? 'is-dn' : '');
      return `<rect class="${up ? 'to-sb-up' : 'to-sb-dn'}" x="${xs[i] - 14}" y="${num(y, 1)}" width="28" height="${num(h, 1)}" rx="2.5"/>`
        + `<text class="to-sb-val ${toneCls}" x="${xs[i]}" y="${num(pctY, 1)}" text-anchor="middle">${esc(pct(it.v, 2))}</text>`
        + `<text class="to-sb-lbl" x="${xs[i]}" y="${num(lblY, 1)}" text-anchor="middle">${it.k}</text>`;
    }).join('');
    const tip = items.map((it) => `${it.k}(${it.name}) ${pct(it.v, 2)}`).join(' ｜ ');
    vizHtml = `<div class="to-style-viz"><svg class="to-style-svg" viewBox="0 0 180 80" role="img" aria-label="${esc(tip)}"><title>${esc(tip)}</title>`
      + `<line class="to-sb-zero" x1="10" y1="${midY}" x2="170" y2="${midY}"/>${bars}</svg></div>`;
    const spread = pL - pS;
    const sorted = items.slice().sort((a, b) => b.v - a.v);
    footHtml = `<div class="to-mini-rows">`
      + `<div class="to-mini-r"><span>大−小差</span><b><em class="${cls(spread)}">${esc(pct(spread, 2))}</em></b></div>`
      + `<div class="to-mini-r"><span>领涨</span><b>${esc(sorted[0].k)}盘 <em class="${cls(sorted[0].v)}">${esc(pct(sorted[0].v, 2))}</em></b></div>`
      + `<div class="to-mini-r"><span>领跌</span><b>${esc(sorted[2].k)}盘 <em class="${cls(sorted[2].v)}">${esc(pct(sorted[2].v, 2))}</em></b></div>`
      + `</div>`;
  }
  const pillCls = vd.tone ? ` ${vd.tone}` : '';
  return `<div class="it-to-card to-c-style"><div class="it-to-h"><span>盘面表现</span><span class="to-delta-pill${pillCls}">${esc(vd.text)}</span></div>${vizHtml}${footHtml}</div>`;
}

function pickPanicMedian(panic) {
  const items = Array.isArray(panic?.items) ? panic.items : [];
  const hit = items.find((x) => x && x.key === 'median');
  return finOrNull(hit?.value);
}

export function turnoverSealTileHtml(breadth, dist, panic) {
  const dOk = Boolean(dist && dist.available), bt = breadth?.today || {}, bp = breadth?.prev || {};
  const med = (dOk && dist.median_pct != null) ? finOrNull(dist.median_pct) : pickPanicMedian(panic);
  const medOk = med != null;
  const ztVal = (dOk && dist.limit_up != null) ? finOrNull(dist.limit_up) : finOrNull(bt.limit_up);
  const dtVal = (dOk && dist.limit_down != null) ? finOrNull(dist.limit_down) : finOrNull(bt.limit_down);

  let pillHtml = '<span class="to-hd-sub">待快照</span>';
  if (medOk) {
    const tone = med > 0 ? 'is-up' : (med < 0 ? 'is-dn' : '');
    pillHtml = `<span class="to-delta-pill ${tone}">中位 ${pct(med, 2)}</span>`;
  } else if (ztVal != null) {
    pillHtml = `<span class="to-delta-pill is-up">涨停 ${fmtRawInt(ztVal)}家</span>`;
  }

  let bodyHtml = '';
  if (dOk) {
    const sealed = Number(dist.limit_up) || 0, broken = Number(dist.broken) || 0;
    const segs = [];
    if (sealed > 0) segs.push(`<span class="to-sl-seg is-up" style="flex:${sealed} 1 0%"></span>`);
    if (broken > 0) segs.push(`<span class="to-sl-seg is-dn" style="flex:${broken} 1 0%"></span>`);
    const barInner = segs.length ? segs.join('') : `<span class="to-sl-seg is-flat" style="flex:1 1 0%"></span>`;
    const ztDelta = (ztVal != null && bp.limit_up != null) ? fmtSignedDelta('较昨', ztVal - Number(bp.limit_up)) : '';
    const brkTxt = dist.broken_rate != null ? `炸${num(dist.broken_rate, 0)}%` : '—';
    const sealTxt = dist.seal_rate != null ? `封${num(dist.seal_rate, 0)}%` : '—';
    bodyHtml = `<div class="to-seal-viz" title="自适应 5%/10%/20%/30% 涨跌停（剔除无限制新股）">`
      + `<div class="to-seal-meta"><span class="up">封 <b>${fmtRawInt(sealed)}</b> <small>${esc(sealTxt)}</small></span><span class="down">炸 <b>${fmtRawInt(broken)}</b> <small>${esc(brkTxt)}</small></span></div>`
      + `<div class="to-seal-bar">${barInner}</div>`
      + `</div>`
      + `<div class="to-mini-rows">`
      + `<div class="to-mini-r"><span>封板 / 炸板</span><b><em class="up">${fmtRawInt(sealed)}</em> / <em class="down">${fmtRawInt(broken)}</em></b></div>`
      + `<div class="to-mini-r"><span>封板率</span><b>${dist.seal_rate != null ? num(dist.seal_rate, 0) + '%' : '—'}${ztDelta ? ' <i class="src">' + esc(ztDelta) + '</i>' : ''}</b></div>`
      + `<div class="to-mini-r"><span>触板</span><b>${fmtRawInt(dist.zt_ever)} 家</b></div>`
      + `</div>`;
  } else {
    const isReplay = Boolean(dist?.sim_replay);
    const note = isReplay ? '回放防未来留空炸板率' : '待实盘个股截面就绪';
    const dtFallback = isReplay ? '<b class="muted">1m 留空</b>' : `<b>${dtVal != null ? fmtRawInt(dtVal) + '家 / 待就绪' : '<span class="muted">待快照</span>'}</b>`;
    bodyHtml = `<div class="to-mini-empty is-dashed">${esc(note)}</div>`
      + `<div class="to-mini-rows"><div class="to-mini-r"><span>880006 涨停</span><b>${ztVal != null ? fmtRawInt(ztVal) + '家' : '—'}</b></div>`
      + `<div class="to-mini-r"><span>跌停 / 炸板</span>${dtFallback}</div></div>`;
  }
  return `<div class="it-to-card to-c-seal"><div class="it-to-h"><span>封板 · 中位数</span>${pillHtml}</div>${bodyHtml}</div>`;
}

export function turnoverHtml(to, breadth, opts) {
  const o = opts || {};
  if (o.chart == null && o.breadth == null && o.dist == null && o.quotes == null) {
    return turnoverCompareHtml(to, breadth) + turnoverFootHtml(to);
  }
  const blocks = [];
  const visualBreadth = turnoverBreadthVisualHtml(breadth, o.dist);
  if (visualBreadth) {
    const dOk = Boolean(o.dist && o.dist.available);
    const asofHm = dOk && o.dist.asof ? String(o.dist.asof).slice(11, 16) : (breadth?.today?.date || '');
    const badge = dOk
      ? `<span class="to-hd-sub">沪深京 ${fmtInt(o.dist.total)}只${asofHm ? ' · ' + esc(asofHm) : ''}</span>`
      : `<span class="to-hd-sub">${o.dist?.sim_replay ? '880005/880006 回放态' : esc(String(asofHm))}</span>`;
    blocks.push(`<div class="it-to-card to-c-breadth"><div class="it-to-h"><span>涨跌分布</span>${badge}</div>${visualBreadth}</div>`);
  } else if (o.breadth != null) {
    blocks.push(`<div class="it-to-card to-c-breadth"><div class="it-to-h"><span>涨跌家数 · 涨跌停（今日 ｜ 昨日）</span></div>${o.breadth}</div>`);
  }
  blocks.push(`<div class="to-bento-trio">${turnoverVolTileHtml(to, breadth, o.chart)}${turnoverStyleTileHtml(o.quotes)}${turnoverSealTileHtml(breadth, o.dist, o.panic)}</div>`);
  return `<div class="to-cards">${blocks.join('')}</div>${turnoverFootHtml(to)}`;
}
