// sector 工作台 v2.0 · 顶栏右侧 [近60日效度] 零穿越 PIT 滚动检验滑出抽屉（<= 240 行，纯 Token）
import { el, esc, seg } from './board.js';
import { ensureSectorV3Css, renderGoldenZoneCompareEl } from './sector_v3_cells.js';

const HORIZON_ITEMS = [
  { v: 1, t: '1日' },
  { v: 3, t: '3日' },
  { v: 5, t: '5日' },
];

const LEVEL_ITEMS = [
  { v: 'IND', t: '二+三级合并' },
  { v: 'L2', t: '仅二级行业' },
  { v: 'L3', t: '仅三级行业' },
];

const fmtPct = (v, suffix = '%') => (v == null || !isFinite(Number(v)) ? '—' : `${Number(v) > 0 ? '+' : ''}${Number(v).toFixed(2)}${suffix}`);
const clsSigned = (v) => (v == null || !isFinite(Number(v)) ? 'flat' : (Number(v) > 0 ? 'up' : (Number(v) < 0 ? 'dn' : 'flat')));

function activePitDate(c) {
  if (c.view === 'mainline') return c.mainline?.asof || c.rankRecent?.dates?.[c.dayB] || '';
  if (c.view === 'migration' && c._migDoc?.date) return c._migDoc.date;
  return c.rankRecent?.dates?.[c.dayB] || '';
}

export function createValidityTriggerBtn(c) {
  const btn = el('button', {
    type: 'button',
    class: 'sec-val-btn' + (c.valOpen ? ' on' : ''),
    'aria-expanded': String(!!c.valOpen),
    'data-sec-validity-btn': '1',
    title: '展开/收起近 60 日信号效度检验（L2+L3 行业轨 + board_flow.pct 因果累乘，零穿越防剧透）',
    onclick: () => toggleValidityDrawer(c),
  });
  btn.append(el('i', { class: 'sec-val-dot', 'aria-hidden': 'true' }), document.createTextNode('近60日效度'));
  return btn;
}

export function syncValidityTriggerBtn(c) {
  if (!c.valBtn) return;
  c.valBtn.classList.toggle('on', !!c.valOpen);
  c.valBtn.setAttribute('aria-expanded', String(!!c.valOpen));
}

export function toggleValidityDrawer(c, forceOpen) {
  c.valOpen = typeof forceOpen === 'boolean' ? forceOpen : !c.valOpen;
  syncValidityTriggerBtn(c);
  if (!c.body) return;
  let host = c.body.querySelector(':scope > .sec-val-drawer');
  if (!c.valOpen) {
    if (host) host.hidden = true;
    return;
  }
  if (!host) {
    host = el('div', { class: 'sec-val-drawer', 'data-sec-validity-drawer': '1' });
    c.body.insertBefore(host, c.body.firstChild);
  }
  host.hidden = false;
  loadAndPaintValidity(c, host);
}

export function mountValidityDrawerIfOpen(c) {
  syncValidityTriggerBtn(c);
  if (!c.valOpen || !c.body) return;
  let host = c.body.querySelector(':scope > .sec-val-drawer');
  if (!host) {
    host = el('div', { class: 'sec-val-drawer', 'data-sec-validity-drawer': '1' });
    c.body.insertBefore(host, c.body.firstChild);
  }
  host.hidden = false;
  loadAndPaintValidity(c, host);
}

async function loadAndPaintValidity(c, host) {
  if (!c.valHorizon) c.valHorizon = 3;
  if (!c.valLevel) c.valLevel = 'IND';
  if (!c._valCache) c._valCache = new Map();
  const reqSeq = (c._valSeq = (c._valSeq || 0) + 1);
  const epoch = c._cacheEpoch || 0;
  const ds = activePitDate(c);
  const ck = `${ds || 'latest'}|${c.valLevel}|60`;
  const cached = c._valCache.get(ck);
  if (cached && (Date.now() - cached.ts) < 120000) {
    paintValidityDom(c, host, cached.doc);
    return;
  }
  if (!c.ctx?.api || typeof c.ctx.api.get !== 'function') {
    paintValidityDom(c, host, { ok: false, error: '当前环境未挂载 API 接口' });
    return;
  }
  host.innerHTML = '<div class="svd-hd"><div class="svd-title">近 60 日信号效度检验 <span class="svd-meta">正在计算 L2+L3 因果滚动序列…</span></div></div>';
  try {
    const q = `/validity_60d?days=60&level=${encodeURIComponent(c.valLevel)}${ds ? '&date=' + encodeURIComponent(ds) : ''}`;
    const doc = await c.ctx.api.get(q);
    if (c.destroyed || (c._cacheEpoch || 0) !== epoch || reqSeq !== c._valSeq || !host.isConnected) return;
    if (doc && doc.ok !== false) c._valCache.set(ck, { doc, ts: Date.now() });
    paintValidityDom(c, host, doc);
  } catch (err) {
    if (c.destroyed || reqSeq !== c._valSeq || !host.isConnected) return;
    paintValidityDom(c, host, { ok: false, error: String(err?.message || err) });
  }
}

function paintValidityDom(c, host, doc) {
  ensureSectorV3Css(typeof document !== 'undefined' ? document : null);
  host.textContent = '';
  const hd = el('div', { class: 'svd-hd' });
  const titleBox = el('div', { class: 'svd-title' });
  titleBox.append(document.createTextNode('近 60 日信号效度检验'));
  if (doc?.ok) {
    titleBox.append(el('span', { class: 'svd-meta' }, `PIT 截止 ${doc.pit_closed_through || doc.date || '—'} · 样本窗 ${doc.from_date || '—'} → ${doc.date || '—'}（${doc.actual_window_days || 0} 日）`));
  }
  const acts = el('div', { class: 'svd-acts' });
  acts.append(
    seg(LEVEL_ITEMS, c.valLevel || 'IND', (lv) => { c.valLevel = lv; loadAndPaintValidity(c, host); }),
    seg(HORIZON_ITEMS, c.valHorizon || 3, (hz) => { c.valHorizon = hz; paintValidityDom(c, host, doc); }),
    el('button', { type: 'button', class: 'svd-close', 'aria-label': '收起近60日效度抽屉', onclick: () => toggleValidityDrawer(c, false) }, '收起 ✕'),
  );
  hd.append(titleBox, acts);
  host.append(hd);

  if (!doc || doc.ok === false || !Array.isArray(doc.rules) || !doc.rules.length) {
    host.append(el('div', { class: 'rb-empty' }, doc?.error ? `效度加载失败：${doc.error}` : '当前区间有效交易日样本不足，暂无可评效度统计'));
    return;
  }

  const hzKey = String(c.valHorizon || 3);
  const wrap = el('div', { class: 'svd-tbl-wrap' });
  const rowsHtml = doc.rules.map((r) => {
    const h = r.horizons?.[hzKey] || {};
    const ex = h.excess_pp;
    const isInv = !!r.is_inverse;
    const invNote = isInv && ex != null
      ? `<span class="svd-inv-tag" title="反向避坑组：负超额代表信号触发后确实跑输行业基准，规避有效">${Number(ex) < 0 ? '避坑有效' : '近期未跑输'}</span>`
      : (isInv ? '<span class="svd-inv-tag">反向检验</span>' : '');
    const exCls = isInv
      ? (ex == null ? 'flat' : (Number(ex) < 0 ? 'dn' : 'up'))
      : clsSigned(ex);
    const unclosedTip = h.unclosed_excluded_days > 0 ? ` title="已严格剔除末尾 ${h.unclosed_excluded_days} 个未满 ${hzKey} 日闭合窗口的信号日（末个已闭合信号日 ${esc(h.last_closed_signal_date || '—')}）"` : '';
    return `<tr data-rule-id="${esc(r.id)}">`
      + `<td><span class="svd-rname">${esc(r.name)}</span>${invNote}<span class="svd-rdesc">${esc(r.desc || '')}</span></td>`
      + `<td>${h.signal_days ?? 0}</td>`
      + `<td${unclosedTip}><b>${h.eval_days ?? 0}</b>${h.unclosed_excluded_days > 0 ? ` <span style="color:var(--dim)">(-${h.unclosed_excluded_days})</span>` : ''}</td>`
      + `<td class="${clsSigned(h.port_mean_pct)}">${fmtPct(h.port_mean_pct, '%')}</td>`
      + `<td class="${clsSigned(h.bench_mean_pct)}">${fmtPct(h.bench_mean_pct, '%')}</td>`
      + `<td class="${exCls}"><b>${fmtPct(ex, 'pp')}</b></td>`
      + `<td>${h.pos_excess_rate == null ? '—' : `${Number(h.pos_excess_rate).toFixed(1)}%`}</td>`
      + '</tr>';
  }).join('');

  wrap.innerHTML = `<table class="svd-tbl" aria-label="近60日信号效度检验表">`
    + `<thead><tr><th>白盒规则（每日最多 Top 5 等权）</th><th>信号日</th><th>可评日（PIT闭合）</th><th>${hzKey}日组合均值</th><th>${hzKey}日行业均值</th><th>超额 (pp)</th><th>正超额占比</th></tr></thead>`
    + `<tbody>${rowsHtml}</tbody></table>`;
  host.append(wrap);
  const gzEl = renderGoldenZoneCompareEl(doc.golden_zone_compare);
  if (gzEl) host.append(gzEl);
  host.append(el('div', { class: 'svd-foot' }, `口径声明：${doc.disclaimer || '仅采用成分稳定的同花顺二/三级行业与 board_flow.pct 因果序列回算，剔除静态概念后视偏差；未扣交易滑点，供监控近期市场轮动风格（追强 vs 潜伏 vs 避坑）参考'}`));
}
