// 宽屏毛玻璃「宏观技术图谱工作舱」（挂载于 .dx-root 顶层 .dx-modal-scrim，严格独立于 .dx-pane 之外）
import { esc, escAttr, num, sgn, clsNum } from './helpers.js';
import { defaultMacdParams } from './macro_math.js';
import { createMacroSeriesChart } from './macro_series_chart.js';

const MAIN_OPS = [
  ['BOLL', 'BOLL云带'],
  ['PCT10Y', '10Y分位带'],
  ['LINE', '纯净折线'],
];
const BENCH_OPS = [
  ['000300', '叠: 沪深300'],
  ['000922', '叠: 中证红利'],
  ['399006', '叠: 创业板指'],
  ['NONE', '无叠图'],
];
const SPANS = [['1y', '1Y'], ['3y', '3Y'], ['5y', '5Y'], ['10y', '10Y'], ['all', '全量']];

function buildFallbackSeriesEntry(ind) {
  const entries = Object.entries(ind.series || {});
  const dates = entries.map(([k]) => (k.length === 7 ? `${k}-28` : String(k).slice(0, 10)));
  const lag = Number(ind.lag_days || 15);
  const avail = dates.map((d) => {
    if (!/^\d{4}-\d{2}-\d{2}$/.test(d)) return d;
    const ms = Date.UTC(+d.slice(0, 4), +d.slice(5, 7) - 1, +d.slice(8, 10)) + Math.max(1, lag) * 86400000;
    return new Date(ms).toISOString().slice(0, 10);
  });
  return {
    key: ind.key, tdx_code: ind.tdx_code || ind.key, name: ind.name, cat: ind.cat,
    freq: ind.freq || 'MONTHLY', unit: ind.unit || '', raw_unit: ind.raw_unit || ind.unit || '',
    threshold: ind.threshold ?? null, lag_days: lag, lock_raw_osc: Boolean(ind.lock_raw_osc),
    invert_mom: Boolean(ind.invert_mom), dates, avail_dates: avail,
    values: entries.map(([, v]) => Number(v)), raw_values: null,
  };
}

function modeOptionsFor(entry) {
  const hasRaw = Array.isArray(entry?.raw_values) && entry.raw_values.length === (entry?.dates?.length || 0);
  const sameAsRaw = hasRaw && entry.values.every((v, i) => Math.abs(v - entry.raw_values[i]) < 1e-6);
  const opts = [['DEFAULT', entry?.unit === '%' ? '同比/比率%' : `主口径(${entry?.unit || '原值'})`]];
  if (hasRaw && !sameAsRaw) opts.push(['RAW', `原值(${entry.raw_unit || '总量'})`]);
  if (hasRaw && sameAsRaw && entry.raw_values.every((v) => v > 0)) opts.push(['YOY', '同比%']);
  opts.push(['MOM', entry?.freq === 'DAILY' ? '20D变化' : '环比差']);
  return opts;
}

function subOptionsFor(freq) {
  const mp = defaultMacdParams(freq);
  return [
    ['MACD_AGILE', `MACD(${mp.agile.join(',')})`],
    ['MACD_CLASSIC', `MACD(${mp.classic.join(',')})`],
    ['RSI', 'RSI(14)'],
    ['ROC', 'ROC动量'],
    ['CCI', '均值偏离CCI'],
    ['NONE', '收起副图'],
  ];
}

function cycleItem(arr, curKey, step) {
  const idx = Math.max(0, arr.findIndex(([k]) => k === curKey));
  return arr[(idx + step + arr.length) % arr.length][0];
}

export async function showMacroDetailModal(self, indKey) {
  const scrim = self._root?.querySelector('[data-modal="score"]');
  const inds = self._data?.macro?.indicators || [];
  const ind = inds.find((x) => x.key === indKey);
  if (!scrim || !ind) return;

  self._destroyMacroChart?.();
  if (!self._macroStudioPref) {
    self._macroStudioPref = { span: self._macro?.span || '5y', mainOp: 'BOLL', benchCode: '000300', benchScale: 'right', subOp: 'MACD_AGILE', showInflect: true };
  }
  const pref = self._macroStudioPref;
  let seriesDoc = self._macroSeriesDoc || null;
  let entry = seriesDoc?.series?.[indKey] || buildFallbackSeriesEntry(ind);
  let modeOpts = modeOptionsFor(entry);
  let subOpts = subOptionsFor(entry.freq);
  let curMode = 'DEFAULT';
  if (!subOpts.some(([k]) => k === pref.subOp)) pref.subOp = 'MACD_AGILE';

  const freqMap = { DAILY: '日频', WEEKLY: '周频', MONTHLY: '月频', QUARTERLY: '季频' };
  const freqTxt = freqMap[ind.freq] || '月频';

  scrim.hidden = false;
  scrim.classList.add('is-macro-studio');
  scrim.innerHTML = `<div class="dx-modal-card dx-mstudio-card" role="dialog" aria-modal="true" aria-label="${escAttr(ind.name)} 宏观技术图谱">`
    + `<div class="dx-modal-hd dx-mstudio-hd">`
      + `<div class="dx-mstudio-title">`
        + `<b>${esc(ind.name)}</b>`
        + `<span class="dx-modal-code">${esc(ind.tdx_code || ind.key)}</span>`
        + `<span class="dx-pill neutral">${esc(freqTxt)} · 滞后+${esc(ind.lag_days || 1)}d · 可用日 ${esc(ind.available_date || ind.last || '—')}</span>`
        + `${ind.p10y != null ? `<span class="dx-pill accent">${esc(ind.p10y_label || `10Y P${Math.round(ind.p10y)}`)}</span>` : ''}`
      + `</div>`
      + `<div class="dx-mstudio-hd-r">`
        + `<div class="dx-span-seg" data-mstudio-spans="1">${SPANS.map(([k, l]) => `<button type="button" data-msspan="${k}"${pref.span === k ? ' class="on"' : ''}>${l}</button>`).join('')}</div>`
        + `<button type="button" class="dx-modal-x" data-modal-close="1" aria-label="关闭">✕</button>`
      + `</div>`
    + `</div>`
    + `<div class="dx-mstudio-bar">`
      + `<div class="dx-mstudio-readout dx-mono" data-mstudio-readout="1">正在对齐时间轴…</div>`
      + `<div class="dx-mstudio-ctls" title="左键正向切换 · 右键反向切换">`
        + `<button type="button" class="dx-mctl-pill" data-msctl="mode"></button>`
        + `<button type="button" class="dx-mctl-pill" data-msctl="mainOp"></button>`
        + `<button type="button" class="dx-mctl-pill" data-msctl="benchCode"></button>`
        + `<button type="button" class="dx-mctl-pill" data-msctl="subOp"></button>`
        + `<button type="button" class="dx-mctl-pill is-inflect${pref.showInflect ? ' on' : ''}" data-msctl="inflect" title="投射低位MACD金叉/破BOLL下轨收回时的无前视可用日追光束">✦ 拐点映射</button>`
      + `</div>`
    + `</div>`
    + `<div class="dx-mchart-stage" data-mchart-stage="1">`
      + `<div class="dx-mchart-lock" data-mchart-lock="1" hidden></div>`
      + `<canvas aria-label="${escAttr(ind.name)} 单值技术图谱"></canvas>`
      + `<div class="dx-tip dx-mchart-tip" data-mchart-tip="1"></div>`
    + `</div>`
    + `<div class="dx-mstudio-foot">`
      + `<span><b>指标口径：</b>${esc(ind.desc || '通达信 7727 市场 38 权威宏观序列')}</span>`
      + `${ind.impact ? `<span><b>跨周期传导：</b>${esc(ind.impact)}</span>` : ''}`
      + `${ind.note ? `<span class="dx-muted"><b>注记：</b>${esc(ind.note)}</span>` : ''}`
    + `</div>`
  + `</div>`;

  scrim.querySelector('[data-modal-close="1"]').onclick = () => self._hideScoreModal();
  const readoutEl = scrim.querySelector('[data-mstudio-readout="1"]');
  const stageEl = scrim.querySelector('[data-mchart-stage="1"]');

  const syncPillLabels = () => {
    const findLbl = (arr, k) => (arr.find((x) => x[0] === k) || arr[0])[1];
    scrim.querySelector('[data-msctl="mode"]').textContent = `${findLbl(modeOpts, curMode)} ▾`;
    scrim.querySelector('[data-msctl="mainOp"]').textContent = `${findLbl(MAIN_OPS, pref.mainOp)} ▾`;
    const bBtn = scrim.querySelector('[data-msctl="benchCode"]');
    bBtn.textContent = `${findLbl(BENCH_OPS, pref.benchCode)} ▾`;
    bBtn.classList.toggle('on', pref.benchCode !== 'NONE');
    const sBtn = scrim.querySelector('[data-msctl="subOp"]');
    sBtn.textContent = `${findLbl(subOpts, pref.subOp)} ▾`;
    sBtn.classList.toggle('on', pref.subOp !== 'NONE');
    scrim.querySelector('[data-msctl="inflect"]').classList.toggle('on', pref.showInflect);
  };

  const chart = createMacroSeriesChart(stageEl, {
    onReadout(r) {
      if (!readoutEl) return;
      const u = esc(r.unit || '');
      const diffCls = r.diff == null ? 'dx-flat' : (ind.invert_mom ? (r.diff < 0 ? 'dx-down' : r.diff > 0 ? 'dx-up' : 'dx-flat') : clsNum(r.diff));
      const avShort = r.availDate && r.reportDate && r.availDate.slice(0, 4) === r.reportDate.slice(0, 4) ? r.availDate.slice(5) : (r.availDate || '—');
      const parts = [
        `<span class="dx-muted">${esc(r.reportDate || '—')} (可用 ${esc(avShort)})</span>`,
        `<b>${num(r.value, Math.abs(r.value || 0) >= 1000 ? 1 : 2)}${u}</b>`,
        r.diff != null ? `<span class="${diffCls}">${sgn(r.diff, 2)}${u}</span>` : '',
      ];
      if (pref.mainOp === 'BOLL' && r.boll && r.boll[0] != null) {
        parts.push(`<span class="dx-muted">BOLL ${num(r.boll[0], 2)}/${num(r.boll[1], 2)}/${num(r.boll[2], 2)}</span>`);
      }
      if (pref.subOp.startsWith('MACD') && r.macd && r.macd[0] != null) {
        parts.push(`<span class="dx-muted">DIF ${num(r.macd[0], 2)} DEA ${num(r.macd[1], 2)} 柱 ${sgn(r.macd[2], 2)}</span>`);
      } else if (pref.subOp === 'RSI' && r.rsi != null) {
        parts.push(`<span class="dx-muted">RSI ${num(r.rsi, 1)}</span>`);
      }
      if (pref.benchCode !== 'NONE' && r.benchClose != null) {
        parts.push(`<span class="dx-mread-bench">${esc(r.benchName)} <b>${num(r.benchClose, 0)}</b></span>`);
      }
      readoutEl.innerHTML = parts.filter(Boolean).join('<i class="dx-mread-sep">|</i>');
    },
  });
  self._activeMacroChart = chart;

  const pushUpdate = () => {
    syncPillLabels();
    chart.update({
      seriesEntry: entry, benchmarks: seriesDoc?.benchmarks || {},
      span: pref.span, mode: curMode, mainOp: pref.mainOp,
      benchCode: pref.benchCode, benchScale: pref.benchScale,
      subOp: pref.subOp, showInflect: pref.showInflect,
    });
  };

  const handleCycle = (ctl, step) => {
    if (ctl === 'mode') curMode = cycleItem(modeOpts, curMode, step);
    else if (ctl === 'mainOp') pref.mainOp = cycleItem(MAIN_OPS, pref.mainOp, step);
    else if (ctl === 'benchCode') pref.benchCode = cycleItem(BENCH_OPS, pref.benchCode, step);
    else if (ctl === 'subOp') pref.subOp = cycleItem(subOpts, pref.subOp, step);
    else if (ctl === 'inflect') pref.showInflect = !pref.showInflect;
    pushUpdate();
  };

  const ctlBox = scrim.querySelector('.dx-mstudio-ctls');
  ctlBox.onclick = (ev) => {
    const b = ev.target.closest('[data-msctl]');
    if (b) handleCycle(b.getAttribute('data-msctl'), 1);
  };
  ctlBox.oncontextmenu = (ev) => {
    const b = ev.target.closest('[data-msctl]');
    if (!b) return;
    ev.preventDefault();
    handleCycle(b.getAttribute('data-msctl'), -1);
  };
  scrim.querySelector('[data-mstudio-spans="1"]').onclick = (ev) => {
    const b = ev.target.closest('[data-msspan]');
    if (!b) return;
    pref.span = b.getAttribute('data-msspan');
    scrim.querySelectorAll('[data-msspan]').forEach((x) => x.classList.toggle('on', x === b));
    pushUpdate();
  };

  pushUpdate();

  if (!seriesDoc && self._ctx?.api?.get) {
    const fetched = await self._ctx.api.get('/macro_series').catch(() => null);
    if (fetched && fetched.series) {
      self._macroSeriesDoc = seriesDoc = fetched;
      if (self._activeMacroChart === chart && !scrim.hidden && seriesDoc.series[indKey]) {
        entry = seriesDoc.series[indKey];
        modeOpts = modeOptionsFor(entry);
        subOpts = subOptionsFor(entry.freq);
        pushUpdate();
      }
    }
  }
}
