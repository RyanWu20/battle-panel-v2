// 大霄观测视图 ①（底部区间微舱英雄台 + 锁高零跳变双轴图谱 + 沙盘）与 ②（指数相对位置微舱台 + 晶格表）
import {
  EMO, CAP, EMO_OPTS, CAP_OPTS, FLOW_OPTS, SIM_EMO_OPTS, esc, escAttr, clampPct, num, sgn,
  fmt2, clsNum, zoneOf, pillClsOf, oneLiner, tempOf, miniBar, laserRailHtml, dxDropHtml,
  syncDxDropDom, bindDxDrops, heroCabinHtml, parseInputNumber, thermoBarHtml, sigBadgeHtml, indexCodeMeta,
} from './helpers.js';
import { drawMainTempChart } from './charts.js';

const SIM_FIELDS = [
  ['pe', '沪深300 PE', '估值锚', null], ['pePct', 'PE 历史分位 %', '权重 50%', null], ['gdp', '证券化率 %', '总量参考', null],
  ['cap', '产业资本动向', '资金 1/3', CAP_OPTS], ['hj', '宽基托底资金', '资金 1/3', FLOW_OPTS], ['sb', '长线社保动向', '资金 1/3', FLOW_OPTS],
  ['accounts', '新增开户热度', '情绪 1/4', SIM_EMO_OPTS], ['margin', '融资活跃热度', '情绪 1/4', SIM_EMO_OPTS],
  ['funds', '公募发行热度', '情绪 1/4', SIM_EMO_OPTS], ['turnover', '全A换手热度', '情绪 1/4', SIM_EMO_OPTS],
];
const B2_SIG_COLS = [['cap', CAP_OPTS], ['hj', FLOW_OPTS], ['sb', FLOW_OPTS], ['emo', EMO_OPTS]];
const T1_SPAN_OPTS = [['1', '近1年'], ['2', '近2年'], ['3', '近3年']];
const selHtml = (cls, attr, opts, cur) => `<select class="${cls}" ${attr}>${opts.map((o) => `<option${o === cur ? ' selected' : ''}>${esc(o)}</option>`).join('')}</select>`;
const b2Temp = (st) => tempOf(st.pct, EMO[st.emo], (CAP[st.cap] + CAP[st.hj] + CAP[st.sb]) / 3);
const arrow = (v) => (v == null ? '—' : v > 0 ? '↑' : v < 0 ? '↓' : '→');
const facTonePill = (v) => (v == null ? 'neutral' : (v <= 25 ? 'cool' : (v >= 70 ? 'hot' : 'neutral')));

export function renderTab1(self) {
  const b = self._data.branch1, [zone, act] = zoneOf(b.temp), b2Rows = self._data.branch2?.rows || [];
  const dv = b.temp != null && b.temp_prev != null ? b.temp - b.temp_prev : null;
  const d20 = b.temp != null && b.temp_20d_ago != null ? b.temp - b.temp_20d_ago : null;
  const deltas = [
    ['较前一日', clsNum(dv), dv == null ? '—' : `${arrow(dv)} ${num(Math.abs(dv), 1)}°`],
    ['近20交易日', clsNum(d20), d20 == null ? '—' : `${arrow(d20)} ${num(Math.abs(d20), 1)}°`],
    ['指数20D', clsNum(b.index_chg_20d), `${sgn(b.index_chg_20d, 2)}%`],
  ];
  const factorsHtml = (b.factors || []).map((f) => {
    const stale = f.key === 'val' && b.pe_stale, st = stale ? ` · PE截至 ${b.pe_as_of || '—'}` : '';
    const zTag = zoneOf(f.value)[0];
    return `<div class="dx-fac" title="${escAttr((f.hint || f.desc || '') + st)}">`
      + `<div class="dx-fac-top"><span class="dx-fac-name">${esc(f.name)}${stale ? ' <span class="dx-warn">滞后</span>' : ''}</span><span class="dx-p10y-pill ${facTonePill(f.value)}">${esc(zTag)} · ${esc(f.weight)}%</span></div>`
      + `<div class="dx-fac-val-row"><span class="dx-fac-v">${num(f.value, 1)}<small style="font-size:0.7rem;color:var(--dim);font-weight:600;margin-left:2px">分</small></span><span class="dx-fac-contrib">贡献 +${num(f.contrib, 1)}</span></div>`
      + laserRailHtml(f.value, `${f.name}：${num(f.value, 1)} 分（权重 ${f.weight}%）`)
      + `<div class="dx-fac-desc">${esc(f.desc || '')}${esc(st)}</div></div>`;
  }).join('');

  const peCards = b2Rows.map((r) => {
    const im = indexCodeMeta(r.code);
    const kAttrs = im.kline ? ` class="dx-pe-name dx-stock-name" data-open-kline="${escAttr(im.tsCode)}" data-open-name="${escAttr(r.name)}" title="点击打开 K 线"` : ' class="dx-pe-name"';
    const chgPill = r.chg_20d != null ? `<span class="dx-macro-mom-pill ${clsNum(r.chg_20d)}">20D ${sgn(r.chg_20d, 1)}%</span>` : '';
    return `<div class="dx-pe-card" data-ctx="stock" data-code="${escAttr(im.tsCode)}" data-name="${escAttr(r.name)}">`
      + `<div class="dx-pe-top"><span${kAttrs}>${esc(r.name)} <small class="dx-muted dx-mono">${esc(r.code)}</small></span><span class="dx-p10y-pill ${facTonePill(r.pe_pct)}">P${num(r.pe_pct, 0)}</span></div>`
      + `<div class="dx-pe-val-row"><div class="dx-mcard-val-grp"><span class="dx-pe-val">${r.pe == null ? '—' : num(r.pe, 2)}<small style="font-size:0.7rem;color:var(--dim);font-weight:600;margin-left:2px">x PE</small></span>${chgPill}</div><span class="dx-pe-win">${esc(zoneOf(r.pe_pct)[0])}</span></div>`
      + laserRailHtml(r.pe_pct, `PE历史分位 ${num(r.pe_pct, 1)}%（${r.pe_window_type || '2012起'}）`)
      + `<div class="dx-pe-foot"><span>点位 <b class="dx-mono" style="color:var(--fg-strong)">${r.close == null ? '—' : num(r.close, 2)}</b></span><span>3Y点位 P${r.price_pct == null ? '—' : num(clampPct(r.price_pct), 0)}</span></div></div>`;
  }).join('');

  const s = self._sim || {}, simT = tempOf(s.pePct, (EMO[s.accounts] + EMO[s.margin] + EMO[s.funds] + EMO[s.turnover]) / 4, (CAP[s.cap] + CAP[s.hj] + CAP[s.sb]) / 3);
  const pane1 = self._pane('1');
  pane1.innerHTML = `<div class="dx-card"><div class="dx-card-hd"><div class="dx-card-title"><h2>市场位置温度</h2><span class="dx-pill ${pillClsOf(b.temp)}">${esc(zone)}</span><span class="dx-card-sub">${esc(b.index_name || '沪深300')} × 五维情绪估值共振</span></div><div class="dx-card-meta">点位 <b class="dx-mono">${num(b.index_close, 2)}</b> ｜ 截至 <b class="dx-mono">${esc(b.as_of)}</b>${b.pe_stale ? ` · PE ${esc(b.pe_as_of)}` : ''}</div></div>`
    + `<div class="dx-mp-main"><div class="dx-mp-score"><div class="dx-mp-big"><b>${num(b.temp, 1)}</b><span>° / 100</span></div><div class="dx-mp-zone-row"><span class="dx-pill ${pillClsOf(b.temp)}">${esc(zone)}</span><span class="dx-mp-act">${esc(act)}</span></div>${laserRailHtml(b.temp, `当前市场温度 ${num(b.temp, 1)}°`)}<div class="dx-delta-list">${deltas.map(([l, c, v]) => `<div class="dx-delta-item"><span>${l}</span><span class="dx-macro-mom-pill ${c}">${v}</span></div>`).join('')}</div></div>`
    + `<div class="dx-mp-right">${thermoBarHtml(b.temp, `当前温度 ${num(b.temp, 1)}°`, false)}<div class="dx-callout"><span><b>策略纪律：</b>${esc(act)} —— ${esc(oneLiner(b.temp))}。</span><span class="dx-muted">0°极冷播种 ↔ 100°极热兑现</span></div></div></div>`
    + `<div class="dx-facs">${factorsHtml}</div>`
    + `<div class="dx-tchart-bar"><div class="dx-tchart-readout dx-mono" data-tchart-readout="1">正在同步双轴序列…</div>`
      + `<div class="dx-tchart-ctls"><div class="dx-chart-legend"><span class="dx-lg-item"><i class="dx-lg-swatch" style="background:var(--chart-1)"></i>温度</span><span class="dx-lg-item"><i class="dx-lg-swatch" style="background:var(--chart-2)"></i>沪深300</span></div>${dxDropHtml('t1span', '区间', T1_SPAN_OPTS, String(self._spanYears), { rightAlign: true })}</div></div>`
    + `<div class="dx-chart" data-chart="1"></div></div>`
    + `<div class="dx-card"><details class="dx-sim-fold"><summary class="dx-sim-fold-sum"><div class="dx-sim-fold-left"><h2 style="margin:0;font-size:0.9rem">🧪 底部温度 · 极端情景压力推演</h2><span class="dx-pill ${pillClsOf(simT)}" data-sim-head="1">推演 ${num(simT, 1)}° · ${esc(zoneOf(simT)[0])}</span></div><div class="dx-sim-fold-right"><span>展开 / 收起推演参数</span></div></summary>`
      + `<div style="display:flex;justify-content:flex-end;margin-bottom:10px"><button type="button" class="dx-btn mini" data-act="sim-reset">↺ 恢复实盘基准</button></div><div class="dx-sim-grid" data-sim-box="1"></div></details></div>`
    + `<div class="dx-card"><div class="dx-card-hd"><div class="dx-card-title"><h2>📈 核心指数估值晶格</h2><span class="dx-card-sub">宽基 · 双创 · 风格 ${b2Rows.length} 只核心指数 PE 分位与 3 年位置</span></div><div style="display:flex;align-items:center;gap:8px"><span class="dx-card-meta">截至 <b class="dx-mono">${esc(self._data.branch2?.as_of || '—')}</b></span><button type="button" class="dx-btn mini" data-go-tab="2">完整指数矩阵 →</button></div></div><div class="dx-pe-grid">${peCards}</div></div>`;

  const readoutEl = pane1.querySelector('[data-tchart-readout="1"]');
  self._onTempReadout = (r) => {
    if (!readoutEl || !r) return;
    const dtHtml = r.dt == null ? '<span class="dx-muted">—</span>' : `<span class="${clsNum(r.dt)}">${sgn(r.dt, 1)}°</span>`;
    const dpHtml = r.dp == null ? '<span class="dx-muted">—</span>' : `<span class="${clsNum(r.dp)}">${sgn(r.dp, 2)}%</span>`;
    readoutEl.innerHTML = `<span class="dx-muted">${esc(r.date || '—')}</span><i class="dx-mread-sep">|</i>`
      + `<span>温度 <b>${num(r.temp, 1)}°</b> <span class="dx-muted">[${esc(r.zone)}]</span> ${dtHtml}</span><i class="dx-mread-sep">|</i>`
      + `<span class="dx-mread-bench"><i class="dx-mread-dot"></i>沪深300 <b>${num(r.close, 2)}</b> ${dpHtml}</span>`;
  };

  bindDxDrops(pane1, self, (k) => {
    if (k === 't1span') {
      return {
        opts: T1_SPAN_OPTS, cur: String(self._spanYears),
        set: (v) => {
          self._spanYears = Number(v) || 3;
          syncDxDropDom(pane1, 't1span', '区间', T1_SPAN_OPTS, String(self._spanYears));
          drawMainTempChart(self._root?.querySelector('[data-chart="1"]'), self._data.branch1, self._spanYears, self._onTempReadout);
        },
      };
    }
    const sf = SIM_FIELDS.find(([fk, , , fopts]) => `sim_${fk}` === k && fopts);
    if (sf) {
      const fk = sf[0], fopts = sf[3].map((o) => [o, o]);
      return {
        opts: fopts, cur: self._sim[fk],
        set: (v) => {
          self._sim[fk] = v;
          syncDxDropDom(pane1, k, '', fopts, v);
          paintSimOutput(self);
        },
      };
    }
    return null;
  });

  pane1.onclick = (ev) => {
    if (ev.target.closest('[data-go-tab="2"]')) return self._switchTab('2');
    if (ev.target.closest('[data-act="sim-reset"]')) { self._resetSimState(); return renderSim(self); }
  };
  renderSim(self);
  drawMainTempChart(self._root?.querySelector('[data-chart="1"]'), self._data.branch1, self._spanYears, self._onTempReadout);
}

export function renderSim(self) {
  const box = self._pane('1')?.querySelector('[data-sim-box="1"]');
  if (!box || !self._sim) return;
  const s = self._sim;
  box.innerHTML = `<div class="dx-kv-list">${SIM_FIELDS.map(([k, lbl, sub, opts]) => `<div class="dx-kv"><label>${lbl} <small>${sub}</small></label>${opts ? dxDropHtml(`sim_${k}`, '', opts.map((o) => [o, o]), s[k], { rightAlign: true }) : `<input class="dx-kv-inp" type="text" inputmode="decimal" data-sim="${k}" value="${fmt2(s[k])}">`}</div>`).join('')}</div><div class="dx-sim-out" data-sim-out="1"></div>`;
  box.oninput = (ev) => {
    const el = ev.target, k = el?.getAttribute?.('data-sim');
    if (!k) return;
    self._sim[k] = parseInputNumber(el);
    paintSimOutput(self);
  };
  paintSimOutput(self);
}

function paintSimOutput(self) {
  const out = self._pane('1')?.querySelector('[data-sim-out="1"]');
  if (!out || !self._sim) return;
  const s = self._sim, capTemp = Math.round(((CAP[s.cap] + CAP[s.hj] + CAP[s.sb]) / 3) * 10) / 10;
  const emoTemp = Math.round(((EMO[s.accounts] + EMO[s.margin] + EMO[s.funds] + EMO[s.turnover]) / 4) * 10) / 10;
  const valPct = s.pePct == null ? null : clampPct(s.pePct), total = tempOf(valPct, emoTemp, capTemp), [zone, act] = zoneOf(total), pCls = pillClsOf(total);
  out.innerHTML = `<div class="dx-sim-hero"><b style="color:var(--fg-strong);font-variant-numeric:tabular-nums">${total == null ? '缺失' : `${num(total, 1)}°`}</b><div class="lbl">压力推演综合温度（0°冷 ~ 100°热）</div></div>${thermoBarHtml(total, `推演 ${total == null ? '—' : `${num(total, 1)}°`}`, true)}`
    + `<div class="dx-sim-sub3"><div class="dx-sim-box"><span>估值分位(50%)</span><b>${valPct == null ? '—' : num(valPct, 1)}</b></div><div class="dx-sim-box"><span>情绪温度(30%)</span><b>${num(emoTemp, 1)}</b></div><div class="dx-sim-box"><span>资金温度(20%)</span><b>${num(capTemp, 1)}</b></div></div>`
    + `<div class="dx-callout"><span><span class="dx-pill ${pCls}">${esc(zone)}</span> <b>${esc(act)}</b></span><span class="dx-muted">${esc(oneLiner(total))}</span></div>`;
  const head = self._pane('1').querySelector('[data-sim-head="1"]');
  if (head) { head.className = `dx-pill ${pCls}`; head.textContent = `推演 ${total == null ? '缺失' : `${num(total, 1)}°`} · ${zone}`; }
}

function calcB2Row(tr, st) {
  const t = b2Temp(st), [zone, act] = zoneOf(t);
  tr.querySelector('[data-out="temp"]').innerHTML = miniBar(t, '°');
  tr.querySelector('[data-out="zone"]').innerHTML = `<span class="dx-pill ${pillClsOf(t)}">${esc(zone)}</span>`;
  tr.querySelector('[data-out="act"]').textContent = act;
}

function paintB2Summary(self) {
  const box = self._pane('2')?.querySelector('[data-b2-sum="1"]');
  if (!box) return;
  const rows = self._data.branch2?.rows || [], temps = [], cnt = [0, 0, 0, 0];
  let cheapest = null;
  rows.forEach((r, i) => {
    const st = self._b2[i], t = b2Temp(st);
    if (st?.pct != null && (!cheapest || st.pct < cheapest.pct)) cheapest = { name: r.name, pe: st.pe, pct: st.pct };
    if (t == null) return;
    temps.push(t);
    if (t <= 25) cnt[0]++; else if (t <= 45) cnt[1]++; else if (t <= 65) cnt[2]++; else cnt[3]++;
  });
  const sortedT = temps.slice().sort((a, b) => a - b);
  const medT = sortedT.length ? sortedT[Math.floor(sortedT.length / 2)] : null;
  const tot = Math.max(1, temps.length), lowCnt = cnt[0] + cnt[1];
  box.innerHTML = `<div class="dx-hero-grid">`
    + heroCabinHtml({ title: '指数中位温度', sub: `${rows.length} 只核心指数`, pill: zoneOf(medT)[0], pillCls: facTonePill(medT), valHtml: `${medT == null ? '—' : num(medT, 1)}<small>°</small>`, rightSub: temps.length ? `${num(sortedT[0], 0)}°~${num(sortedT[sortedT.length - 1], 0)}°` : '', railPct: medT ?? 50, railTip: '全指数中位温度位置' })
    + heroCabinHtml({ title: '底部播种区', sub: `钻石底 ${cnt[0]} · 婴儿底 ${cnt[1]}`, pill: lowCnt > 0 ? '低估接筹' : '暂无', pillCls: lowCnt > 0 ? 'cool' : 'neutral', valHtml: `${lowCnt}<small>只</small>`, rightSub: `占比 ${Math.round(lowCnt / tot * 100)}%`, railPct: lowCnt / tot * 100, railTip: '温度 ≤45° 指数占比' })
    + heroCabinHtml({ title: '合理持有区', sub: '温度 45°~65°', pill: '均衡配置', pillCls: 'neutral', valHtml: `${cnt[2]}<small>只</small>`, rightSub: `占比 ${Math.round(cnt[2] / tot * 100)}%`, railPct: cnt[2] / tot * 100, railTip: '合理估值区指数占比' })
    + heroCabinHtml({ title: '地球顶预警', sub: '温度 >65°', pill: cnt[3] > 0 ? '分批止盈' : '零过热', pillCls: cnt[3] > 0 ? 'hot' : 'neutral', valHtml: `${cnt[3]}<small>只</small>`, rightSub: `占比 ${Math.round(cnt[3] / tot * 100)}%`, railPct: cnt[3] / tot * 100, railTip: '地球顶区指数占比' })
    + heroCabinHtml({ title: '最低估值锚', sub: cheapest ? cheapest.name : '—', pill: cheapest ? `P${num(cheapest.pct, 0)}` : '—', pillCls: cheapest && cheapest.pct <= 25 ? 'cool' : 'neutral', valHtml: cheapest?.pe != null ? `${num(cheapest.pe, 2)}<small>x</small>` : '—', rightSub: cheapest ? `分位 ${num(cheapest.pct, 1)}%` : '', railPct: cheapest ? cheapest.pct : 0, railTip: '当前 PE 历史分位最低指数' })
    + `</div>`;
}

export function renderTab2(self) {
  const b2 = self._data.branch2 || {}, rows = b2.rows || [], cats = ['宽基', '双创', '风格'];
  const catCounts = { all: rows.length, ...Object.fromEntries(cats.map((c) => [c, rows.filter((r) => (r.type || '宽基') === c).length])) };
  const activeCat = self._b2Cat || 'all', sandbox = !!self._b2Sandbox;
  const catOpts = [['all', `全部 (${catCounts.all})`], ...cats.map((c) => [c, `${c} (${catCounts[c]})`])];
  const numCell = (f, val, viewHtml, titleAttr = '') => sandbox
    ? `<td class="n"><input class="dx-cell-inp" type="text" inputmode="decimal" data-f="${f}"${titleAttr} value="${fmt2(val)}"></td>` : `<td class="n"${titleAttr}>${viewHtml}</td>`;
  const body = rows.map((r, i) => {
    const cat = r.type || '宽基';
    if (activeCat !== 'all' && cat !== activeCat) return '';
    const st = self._b2[i], catCls = cat === '双创' ? 'sc' : (cat === '风格' ? 'st' : '');
    const peAttr = ` title="${escAttr(`分位窗口：${r.pe_window_type || '2012起'}（样本 ${r.pe_n || 0} 交易日${r.pe_as_of ? `，截至 ${r.pe_as_of}` : ''}）`)}"`;
    const im = indexCodeMeta(r.code);
    const nmHtml = im.kline
      ? `<b class="dx-stock-name" data-open-kline="${escAttr(im.tsCode)}" data-open-name="${escAttr(r.name)}" title="点击打开 K 线">${esc(r.name)}</b>`
      : `<b>${esc(r.name)}</b>`;
    const chgPill = r.chg_20d != null ? ` <span class="dx-macro-mom-pill ${clsNum(r.chg_20d)}">${sgn(r.chg_20d, 1)}%</span>` : '';
    return `<tr data-i="${i}" data-ctx="stock" data-code="${escAttr(im.tsCode)}" data-name="${escAttr(r.name)}"><td>${nmHtml} <span class="dx-muted dx-mono">${esc(r.code)}</span></td><td class="c"><span class="dx-cat-pill ${catCls}">${esc(cat)}</span></td>`
      + `<td class="n">${r.close == null ? '<span class="miss">缺失</span>' : `<b class="dx-mono" style="color:var(--fg-strong)">${num(r.close, 2)}</b>${chgPill}`}</td><td class="n">${miniBar(r.price_pct, '%')}</td>`
      + numCell('pe', st.pe, `<b class="dx-mono" style="color:var(--fg-strong)">${st.pe == null ? '—' : num(st.pe, 2)}</b>`)
      + numCell('pct', st.pct, `${miniBar(st.pct, '%')}`, peAttr)
      + numCell('gdp', st.gdp, st.gdp == null ? '<span class="dx-muted">—</span>' : `<span class="dx-mono">${num(st.gdp, 1)}%</span>`)
      + B2_SIG_COLS.map(([f, opts]) => `<td class="c">${sandbox ? selHtml('dx-cell-sel', `data-f="${f}"`, opts, st[f]) : sigBadgeHtml(st[f])}</td>`).join('')
      + '<td class="n" data-out="temp"></td><td class="c" data-out="zone"></td><td data-out="act"></td></tr>';
  }).join('');

  const pane = self._pane('2');
  pane.innerHTML = `<div class="dx-card"><div class="dx-card-hd"><div class="dx-card-title"><h2>📈 指数相对位置</h2><span class="dx-card-sub">宽基 · 双创 · 风格 ${rows.length} 只核心指数估值分位与温度矩阵</span></div>`
    + `<div style="display:flex;align-items:center;gap:6px;flex-wrap:wrap">${dxDropHtml('b2cat', '分类', catOpts, activeCat, { activeWhenNot: 'all', rightAlign: true })}${sandbox ? '<button type="button" class="dx-btn mini" data-act="b2-reset">↺ 恢复实盘值</button>' : ''}<button type="button" class="dx-btn mini${sandbox ? ' primary' : ''}" data-act="b2-sandbox">${sandbox ? '🔒 退出沙盘试算' : '🧪 沙盘试算'}</button></div></div>`
    + `${sandbox ? '<div class="dx-sandbox-banner"><span>🧪 当前处于<b>沙盘试算模式</b>：可直接修改 PE / 分位 / 资金情绪信号观察温度变化，退出或恢复即还原实盘读数。</span></div>' : ''}`
    + `<div class="dx-summary-strip" data-b2-sum="1" style="margin-bottom:10px"></div>`
    + `<div class="dx-sc-chips" style="margin-bottom:10px"><button type="button" class="dx-chip${activeCat === 'all' ? ' on' : ''}" data-b2cat="all">全部指数 ${catCounts.all}</button>${cats.map((c) => `<button type="button" class="dx-chip${activeCat === c ? ' on' : ''}" data-b2cat="${escAttr(c)}">${esc(c)} ${catCounts[c]}</button>`).join('')}</div>`
    + `<div class="dx-tbl-wrap" style="max-height:none"><table class="dx-tbl"><thead><tr><th>指数</th><th class="c">分类</th><th class="n">最新点位 / 20D</th><th class="n">近3Y点位分位</th><th class="n">当前PE</th><th class="n">PE分位%</th><th class="n">占GDP%</th><th class="c">产业资本</th><th class="c">托底资金</th><th class="c">社保长钱</th><th class="c">情绪信号</th><th class="n">大霄温度</th><th class="c">区间定位</th><th>操作纪律</th></tr></thead><tbody>${body}</tbody></table></div></div>`;

  bindDxDrops(pane, self, (k) => {
    if (k === 'b2cat') return { opts: catOpts, cur: activeCat, set: (v) => { self._b2Cat = v; renderTab2(self); } };
    return null;
  });
  pane.onclick = (ev) => {
    const cat = ev.target.closest('[data-b2cat]');
    if (cat) { self._b2Cat = cat.getAttribute('data-b2cat'); return renderTab2(self); }
    if (ev.target.closest('[data-act="b2-sandbox"]')) { self._b2Sandbox = !self._b2Sandbox; return renderTab2(self); }
    if (ev.target.closest('[data-act="b2-reset"]')) { self._resetB2State(); renderTab2(self); }
  };
  if (sandbox) {
    pane.querySelector('tbody').oninput = (ev) => {
      const tr = ev.target.closest('tr'), f = ev.target.getAttribute('data-f');
      if (!tr || !f) return;
      const i = Number(tr.getAttribute('data-i'));
      self._b2[i][f] = ['cap', 'hj', 'sb', 'emo'].includes(f) ? ev.target.value : parseInputNumber(ev.target);
      calcB2Row(tr, self._b2[i]); paintB2Summary(self);
    };
  }
  pane.querySelectorAll('tbody tr').forEach((tr) => calcB2Row(tr, self._b2[Number(tr.getAttribute('data-i'))]));
  paintB2Summary(self);
}
