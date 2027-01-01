// sector 工作台 v3.0 · 双锚纵向水位尺、去首位主力净额排雷徽标与近60日黄金区对账小组件（<= 250 行，100% 主题 Token，零裸色，零 px 字号）
import { el, esc } from './board.js';

const SV3_STYLE_ID = 'sector-v3-cells-css';
export const SECTOR_V3_CSS = `
.sector-card .sv3-cw,.sector-card .sv3-tag{display:inline-flex;align-items:center;justify-content:center;flex:none;height:1.125rem;padding:0 0.3125rem;border-radius:var(--radius-sm);font-family:var(--font-ui);font-size:0.6875rem;font-weight:600;line-height:1;white-space:nowrap;border:1px solid transparent;vertical-align:middle}
.sector-card .sv3-cw.is-hot{background:var(--danger-bg);color:var(--danger-ink);border-color:color-mix(in srgb,var(--danger-solid) 52%,transparent)}
.sector-card .sv3-cw.is-coolwarn{background:var(--warn-bg);color:var(--warn-ink);border-color:color-mix(in srgb,var(--warn-solid) 55%,transparent)}
.sector-card .sv3-cw.is-norm{background:var(--card2);color:var(--fg);border-color:var(--line-soft);font-weight:500}
.sector-card .sv3-cw.is-cold{background:var(--card2);color:var(--dim);border-color:var(--line);font-weight:500}
.sector-card .sv3-tag.is-gold{background:var(--up-bg);color:var(--up-ink);border-color:color-mix(in srgb,var(--up-solid) 52%,transparent)}
.sector-card .sv3-tag.is-trap{background:var(--warn-bg);color:var(--warn-ink);border-color:color-mix(in srgb,var(--warn-solid) 62%,transparent);border-style:dashed}
.sector-card .sv3-tag.is-proxy{background:var(--card3);color:var(--dim);border-color:var(--line);font-weight:500}
.sector-card .sv3-cell{display:flex;flex-direction:column;align-items:flex-end;gap:0.125rem;line-height:1.2;min-width:0}
.sector-card .sv3-line1{display:inline-flex;align-items:center;gap:0.25rem;white-space:nowrap;max-width:100%}
.sector-card .sv3-sub{font-family:var(--font-mono);font-size:0.6875rem;color:var(--dim);white-space:nowrap;font-variant-numeric:tabular-nums}
.sector-card .sv3-val{font-family:var(--font-mono);font-size:0.75rem;font-weight:600;font-variant-numeric:tabular-nums}
.sector-card .sv3-val.up,.sector-card .svd-gz-row .up{color:var(--up-ink)}
.sector-card .sv3-val.dn,.sector-card .svd-gz-row .dn{color:var(--down-ink)}
.sector-card .sv3-inline-grp{display:inline-flex;align-items:center;gap:0.25rem;flex-wrap:wrap}
.sector-card .svd-gz-bar{display:flex;flex-direction:column;gap:0.3125rem;margin-top:0.5rem;padding:0.5rem 0.6875rem;border-radius:var(--radius-sm);background:var(--card2);border:1px solid color-mix(in srgb,var(--accent-solid) 32%,var(--line))}
.sector-card .svd-gz-row{display:flex;align-items:center;justify-content:space-between;gap:0.5rem;flex-wrap:wrap;font-family:var(--font-ui);font-size:0.75rem;color:var(--fg);font-variant-numeric:tabular-nums}
.sector-card .svd-gz-lbl{display:inline-flex;align-items:center;gap:0.35rem;font-weight:600;color:var(--fg-strong)}
.sector-card .svd-gz-metrics{display:inline-flex;align-items:center;gap:0.625rem;flex-wrap:wrap;font-family:var(--font-mono);font-size:0.6875rem;color:var(--dim)}
.sector-card .svd-gz-metrics b{color:var(--fg-strong)}
`;

export function ensureSectorV3Css(doc) {
  const d = doc || (typeof document !== 'undefined' ? document : null);
  if (!d?.head) return;
  const old = d.getElementById(SV3_STYLE_ID);
  if (old) {
    if (old.textContent !== SECTOR_V3_CSS) old.textContent = SECTOR_V3_CSS;
    return;
  }
  d.head.appendChild(Object.assign(d.createElement('style'), { id: SV3_STYLE_ID, textContent: SECTOR_V3_CSS }));
}

export const CROWD_META = {
  TRUE_HOT: { cls: 'is-hot', cn: '真极热', tip: '3年长周期与近期双双极度拥挤（双锚≥82 且 Z_MAD≥+1.5σ），右侧高潮降档防追高' },
  HIGH_COOLING: { cls: 'is-coolwarn', cn: '高位降温', tip: '3年长周期仍处中高位（P750>20）但短期急剧退潮（P120≤15 或 242d<20），严防高位初崩接飞刀' },
  TRUE_COLD: { cls: 'is-cold', cn: '真极冷', tip: '3年长周期低位，仅作水位参考，非左侧买点' },
  NORMAL: { cls: 'is-norm', cn: '常规', tip: '长短周期水位均衡，无极端过热或高位急退失真' },
};

const isFin = (v) => v != null && isFinite(Number(v));
const fmtYi = (v) => (!isFin(v) ? '—' : `${Number(v) > 0 ? '+' : ''}${Number(v).toFixed(2)}亿`);
const fmtPct1 = (v, u = '%') => (!isFin(v) ? '—' : `${Number(v).toFixed(1)}${u}`);
const fmtSign = (v, d = 2, u = '%') => (!isFin(v) ? '—' : `${Number(v) > 0 ? '+' : ''}${Number(v).toFixed(d)}${u}`);
const clsDir = (v) => (!isFin(v) ? 'flat' : (Number(v) > 0 ? 'up' : (Number(v) < 0 ? 'dn' : 'flat')));

export function resolveV3Info(...sources) {
  const out = {};
  for (const s of sources) {
    if (!s || typeof s !== 'object') continue;
    for (const k of [
      'p750', 'p120', 's242', 's_dual', 'z_mad', 'crowd_state', 'crowd_state_cn', 'crowd_state_tip',
      'flow_source', 'ex_top1_yi', 'ex_top1_3d_yi', 'inflow_breadth_pct', 'top1_share_pct',
      'ex_top1_pass', 'ex_top1_3d_pass', 'single_leader_trap', 'is_single_leader_trap', 'is_golden_zone',
    ]) {
      if (out[k] == null && s[k] != null && s[k] !== '') out[k] = s[k];
    }
  }
  if (out.single_leader_trap == null && out.is_single_leader_trap != null) out.single_leader_trap = out.is_single_leader_trap;
  return out;
}

export function buildDualAnchorTip(v3) {
  if (!v3?.crowd_state && !isFin(v3?.s_dual)) return '';
  const m = CROWD_META[v3.crowd_state] || CROWD_META.NORMAL;
  const head = [
    isFin(v3.s_dual) ? `双锚水位 ${Number(v3.s_dual).toFixed(1)}` : '',
    (isFin(v3.p750) || isFin(v3.p120)) ? `长P750=${fmtPct1(v3.p750, '')} / 短P120=${fmtPct1(v3.p120, '')}` : '',
    isFin(v3.z_mad) ? `Z_MAD=${fmtSign(v3.z_mad, 2, 'σ')}` : '',
  ].filter(Boolean).join(' · ');
  const tipBody = v3.crowd_state === 'TRUE_COLD' ? CROWD_META.TRUE_COLD.tip : (v3.crowd_state_tip || m.tip);
  return `${m.cn}${head ? '｜' + head : ''}\n${tipBody}`;
}

export function crowdBadgeEl(v3, skipNormal = false) {
  if (!v3 || (!v3.crowd_state && !isFin(v3.s_dual))) return null;
  const st = v3.crowd_state || 'NORMAL';
  if (skipNormal && st === 'NORMAL') return null;
  const m = CROWD_META[st] || CROWD_META.NORMAL;
  return el('span', { class: `sv3-cw ${m.cls}`, 'data-v3-crowd': st, title: buildDualAnchorTip(v3) }, m.cn);
}

export function exTop1BadgesEl(v3, { showGold = true, showTrap = true, showProxy = true } = {}) {
  if (!v3) return null;
  const nodes = [];
  if (showGold && v3.is_golden_zone) {
    nodes.push(el('span', {
      class: 'sv3-tag is-gold', 'data-v3-gold': '1',
      title: '主升黄金区：同层 0AMV≥75 × 双锚未过热 × 去首位主力净额>0 且流入广度达标',
    }, '主升黄金区'));
  }
  if (showTrap && (v3.single_leader_trap || v3.is_single_leader_trap)) {
    nodes.push(el('span', {
      class: 'sv3-tag is-trap', 'data-v3-trap': '1',
      title: '单股独舞排雷：板块总资金净流入>0，但剔除榜首单股后净额≤0，警惕龙头虹吸独舞补跌',
    }, '单股独舞'));
  }
  if (showProxy && v3.flow_source === 'OHLCV代理') {
    nodes.push(el('span', {
      class: 'sv3-tag is-proxy', 'data-v3-proxy': '1',
      title: '[OHLCV代理] 当前日期无真 L2 覆盖，降级采用 OHLCV 涨跌成交额差去首位代理口径',
    }, '代理'));
  }
  if (!nodes.length) return null;
  const wrap = el('span', { class: 'sv3-inline-grp' });
  nodes.forEach((n) => wrap.append(n));
  return wrap;
}

export function renderDualAnchorCellEl(v3) {
  if (!v3 || (!isFin(v3.s_dual) && !v3.crowd_state)) return el('span', { class: 'sv3-sub' }, '—');
  const tip = buildDualAnchorTip(v3);
  const box = el('div', { class: 'sv3-cell', title: tip });
  const l1 = el('span', { class: 'sv3-line1' });
  if (isFin(v3.s_dual)) l1.append(el('span', { class: 'sv3-val' }, Number(v3.s_dual).toFixed(1)));
  const pill = crowdBadgeEl(v3, false);
  if (pill) l1.append(pill);
  box.append(l1);
  if (isFin(v3.p750) || isFin(v3.p120)) {
    box.append(el('span', { class: 'sv3-sub' }, `P${isFin(v3.p750) ? Number(v3.p750).toFixed(0) : '—'}/${isFin(v3.p120) ? Number(v3.p120).toFixed(0) : '—'}`));
  }
  return box;
}

export function buildExTop1Tip(v3) {
  if (!v3 || (!isFin(v3.ex_top1_yi) && !v3.flow_source)) return '';
  const srcLbl = v3.flow_source === 'OHLCV代理' ? '[OHLCV代理]' : '真L2主力';
  return [
    `${srcLbl} 去榜首净额 1d：${fmtYi(v3.ex_top1_yi)}`,
    isFin(v3.ex_top1_3d_yi) ? `3d累计：${fmtYi(v3.ex_top1_3d_yi)}` : '',
    isFin(v3.inflow_breadth_pct) ? `净流入广度：${fmtPct1(v3.inflow_breadth_pct)}` : '',
    isFin(v3.top1_share_pct) ? `榜首单股吸金占比：${fmtPct1(v3.top1_share_pct)}` : '',
    (v3.single_leader_trap || v3.is_single_leader_trap) ? '触发「单股独舞」排雷警示' : '',
  ].filter(Boolean).join(' · ');
}

export function renderExTop1CellEl(v3) {
  if (!v3 || !isFin(v3.ex_top1_yi)) return el('span', { class: 'sv3-sub' }, '—');
  const box = el('div', { class: 'sv3-cell', title: buildExTop1Tip(v3) });
  const l1 = el('span', { class: 'sv3-line1' });
  l1.append(el('span', { class: `sv3-val ${clsDir(v3.ex_top1_yi)}` }, fmtYi(v3.ex_top1_yi)));
  if (v3.flow_source === 'OHLCV代理') l1.append(el('span', { class: 'sv3-tag is-proxy' }, '代理'));
  box.append(l1);
  const subBits = [];
  if (isFin(v3.inflow_breadth_pct)) subBits.push(`广${Number(v3.inflow_breadth_pct).toFixed(0)}%`);
  if (isFin(v3.ex_top1_3d_yi)) subBits.push(`3d ${Number(v3.ex_top1_3d_yi) > 0 ? '+' : ''}${Number(v3.ex_top1_3d_yi).toFixed(1)}亿`);
  if (subBits.length) box.append(el('span', { class: 'sv3-sub' }, subBits.join('·')));
  return box;
}

export function renderInspectorV3Kpis(gridEl, v3) {
  if (!gridEl || !v3 || (!isFin(v3.s_dual) && !isFin(v3.ex_top1_yi))) return;
  const stMeta = CROWD_META[v3.crowd_state] || CROWD_META.NORMAL;
  const dualHtml = `${isFin(v3.s_dual) ? `<b>${Number(v3.s_dual).toFixed(1)}</b> ` : ''}`
    + `<span class="sv3-cw ${stMeta.cls}">${esc(stMeta.cn)}</span>`
    + `<span class="sv3-sub" style="margin-left:0.25rem">${esc(`P${fmtPct1(v3.p750, '')}/${fmtPct1(v3.p120, '')}${isFin(v3.z_mad) ? ` · Z ${fmtSign(v3.z_mad, 2, '')}` : ''}`)}</span>`;
  gridEl.append(el('div', {
    class: 'isp-kv', 'data-isp-v3-dual': '1', title: buildDualAnchorTip(v3),
    html: `<span class="isp-k">双锚水位 (0.65×750d+0.35×120d / Z_MAD)</span><div class="isp-v">${dualHtml}</div>`,
  }));

  const proxyHtml = v3.flow_source === 'OHLCV代理' ? ' <span class="sv3-tag is-proxy" title="[OHLCV代理]">[OHLCV代理]</span>' : '';
  const trapHtml = (v3.single_leader_trap || v3.is_single_leader_trap) ? ' <span class="sv3-tag is-trap">单股独舞</span>' : '';
  const goldHtml = v3.is_golden_zone ? ' <span class="sv3-tag is-gold">主升黄金区</span>' : '';
  const exHtml = `<span class="${clsDir(v3.ex_top1_yi)}">${esc(fmtYi(v3.ex_top1_yi))}</span>`
    + (isFin(v3.ex_top1_3d_yi) ? ` <span class="sv3-sub">(3d ${esc(fmtYi(v3.ex_top1_3d_yi))})</span>` : '')
    + ` <span style="color:var(--dim)">/</span> <span>广度 ${esc(fmtPct1(v3.inflow_breadth_pct))}</span>`
    + (isFin(v3.top1_share_pct) ? ` <span class="sv3-sub">· 榜首${esc(fmtPct1(v3.top1_share_pct))}</span>` : '')
    + proxyHtml + trapHtml + goldHtml;
  gridEl.append(el('div', {
    class: 'isp-kv', 'data-isp-v3-extop1': '1', title: buildExTop1Tip(v3),
    html: `<span class="isp-k">去榜首净额 & 流入广度 (榜首吸金比)</span><div class="isp-v">${exHtml}</div>`,
  }));
}

export function renderGoldenZoneCompareEl(gz) {
  if (!gz?.available || !gz.golden_zone || !gz.baseline_75) return null;
  const g = gz.golden_zone, b = gz.baseline_75;
  const srcTag = gz.flow_source === 'OHLCV代理'
    ? '<span class="sv3-tag is-proxy">[OHLCV代理]</span>'
    : ((gz.flow_source === 'L2+OHLCV混合' || gz.flow_source === 'L2为主') && isFin(gz.l2_coverage_pct)
      ? `<span class="sv3-tag is-proxy" title="真L2覆盖 ${gz.l2_coverage_pct}%，缺口期回退 OHLCV 代理">[L2 ${Number(gz.l2_coverage_pct).toFixed(0)}%+代理]</span>`
      : '');
  const fmtGrp = (o) => `5d(N=${o.n_5d ?? o.signal_n ?? 0}) 超额 <b class="${clsDir(o.ex5_pp)}">${esc(fmtSign(o.ex5_pp, 2, 'pp'))}</b> · 胜率 <b>${esc(fmtPct1(o.win5_pct))}</b> · 大跌 <b>${esc(fmtPct1(o.crash5_pct))}</b> ｜ 10d(N=${o.n_10d ?? 0}) 超额 <b class="${clsDir(o.ex10_pp)}">${esc(fmtSign(o.ex10_pp, 2, 'pp'))}</b> · 胜率 <b>${esc(fmtPct1(o.win10_pct))}</b> · 大跌 <b>${esc(fmtPct1(o.crash10_pct))}</b>`;
  const box = el('div', { class: 'svd-gz-bar', 'data-sec-golden-cmp': '1' });
  box.append(el('div', {
    class: 'svd-gz-row',
    html: `<span class="svd-gz-lbl"><span class="sv3-tag is-gold">主升黄金区</span><span>0AMV≥75 × 双锚未过热 × 去首位&gt;0</span>${srcTag}</span>`
      + `<span class="svd-gz-metrics">${fmtGrp(g)}</span>`
      + `<span class="svd-gz-metrics" title="未加双锚与去首位排雷前的原始 0AMV≥75 对照基准">vs 原始0AMV≥75基准：${fmtGrp(b)}</span>`,
  }));
  return box;
}
