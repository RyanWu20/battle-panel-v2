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
  const dropWrap = (key) => `<div class="dx-mctl-wrap" data-mswrap="${key}">`
    + `<button type="button" class="dx-mctl-pill" data-msctl="${key}" aria-haspopup="listbox" aria-expanded="false">`
      + `<span data-mslbl="${key}"></span><i class="dx-mctl-caret" aria-hidden="true">▾</i>`
    + `</button>`
    + `<div class="dx-mctl-menu" role="listbox" data-msmenu="${key}" hidden></div>`
  + `</div>`;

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
      + `<div class="dx-mstudio-ctls" title="左键展开选项菜单 · 右键快捷轮换">`
        + dropWrap('mode')
        + dropWrap('mainOp')
        + dropWrap('benchCode')
        + dropWrap('subOp')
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
  const cardEl = scrim.querySelector('.dx-mstudio-card');
  const readoutEl = scrim.querySelector('[data-mstudio-readout="1"]');
  const stageEl = scrim.querySelector('[data-mchart-stage="1"]');

  const getCtlMeta = (ctl) => {
    if (ctl === 'mode') return { opts: modeOpts, cur: curMode, set: (v) => { curMode = v; } };
    if (ctl === 'mainOp') return { opts: MAIN_OPS, cur: pref.mainOp, set: (v) => { pref.mainOp = v; } };
    if (ctl === 'benchCode') return { opts: BENCH_OPS, cur: pref.benchCode, set: (v) => { pref.benchCode = v; } };
    if (ctl === 'subOp') return { opts: subOpts, cur: pref.subOp, set: (v) => { pref.subOp = v; } };
    return null;
  };

  let openMenuKey = null;
  const closeMenus = () => {
    openMenuKey = null;
    scrim.querySelectorAll('[data-mswrap]').forEach((w) => {
      w.classList.remove('open');
      w.querySelector('[data-msctl]')?.setAttribute('aria-expanded', 'false');
      const m = w.querySelector('[data-msmenu]');
      if (m) m.hidden = true;
    });
  };
  self._closeMacroMenu = () => {
    if (!openMenuKey) return false;
    closeMenus();
    return true;
  };

  const syncPillLabels = () => {
    for (const ctl of ['mode', 'mainOp', 'benchCode', 'subOp']) {
      const meta = getCtlMeta(ctl);
      const curPair = meta.opts.find((x) => x[0] === meta.cur) || meta.opts[0];
      const lblEl = scrim.querySelector(`[data-mslbl="${ctl}"]`);
      if (lblEl) lblEl.textContent = curPair[1];
      const btn = scrim.querySelector(`[data-msctl="${ctl}"]`);
      if (ctl === 'benchCode') btn?.classList.toggle('on', pref.benchCode !== 'NONE');
      if (ctl === 'subOp') btn?.classList.toggle('on', pref.subOp !== 'NONE');
      const menuEl = scrim.querySelector(`[data-msmenu="${ctl}"]`);
      if (menuEl) {
        menuEl.innerHTML = meta.opts.map(([k, lbl]) => {
          const active = k === meta.cur;
          return `<button type="button" role="option" aria-selected="${active}" class="dx-mctl-opt${active ? ' on' : ''}" data-msopt="${escAttr(ctl)}" data-msval="${escAttr(k)}"><span>${esc(lbl)}</span><i class="dx-mctl-chk" aria-hidden="true">${active ? '✓' : ''}</i></button>`;
        }).join('');
      }
    }
    scrim.querySelector('[data-msctl="inflect"]')?.classList.toggle('on', pref.showInflect);
  };

  const fmtCompact = (v) => (v == null ? '—' : num(v, Math.abs(v) >= 100 ? 1 : 2));
  const chart = createMacroSeriesChart(stageEl, {
    onReadout(r) {
      if (!readoutEl) return;
      const u = esc(r.unit || '');
      const diffCls = r.diff == null ? 'dx-flat' : (ind.invert_mom ? (r.diff < 0 ? 'dx-down' : r.diff > 0 ? 'dx-up' : 'dx-flat') : clsNum(r.diff));
      const avMmDd = r.availDate && r.availDate.length >= 10 ? r.availDate.slice(5, 10) : (r.availDate || '—');
      const parts = [
        `<span class="dx-muted">${esc(r.reportDate || '—')} (${esc(avMmDd)})</span>`,
        `<b>${num(r.value, Math.abs(r.value || 0) >= 1000 ? 1 : 2)}${u}</b>`,
        `<span class="${diffCls}">${r.diff != null ? `${sgn(r.diff, Math.abs(r.diff) >= 100 ? 1 : 2)}${u}` : '—'}</span>`,
      ];
      if (pref.mainOp === 'BOLL') {
        const bTxt = r.boll && r.boll[0] != null ? `${fmtCompact(r.boll[0])}/${fmtCompact(r.boll[1])}/${fmtCompact(r.boll[2])}` : '—';
        parts.push(`<span class="dx-muted">BOLL ${bTxt}</span>`);
      }
      if (pref.subOp.startsWith('MACD')) {
        const mTxt = r.macd && r.macd[0] != null
          ? `DIF ${fmtCompact(r.macd[0])} DEA ${fmtCompact(r.macd[1])} 柱 ${sgn(r.macd[2], Math.abs(r.macd[2] || 0) >= 100 ? 1 : 2)}`
          : 'MACD —';
        parts.push(`<span class="dx-muted">${mTxt}</span>`);
      } else if (pref.subOp === 'RSI') {
        parts.push(`<span class="dx-muted">RSI ${r.rsi != null ? num(r.rsi, 1) : '—'}</span>`);
      } else if (pref.subOp === 'ROC') {
        parts.push(`<span class="dx-muted">ROC ${r.roc != null ? sgn(r.roc, 2) : '—'}</span>`);
      } else if (pref.subOp === 'CCI') {
        parts.push(`<span class="dx-muted">CCI ${r.cci != null ? num(r.cci, 1) : '—'}</span>`);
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
    const meta = getCtlMeta(ctl);
    if (meta) meta.set(cycleItem(meta.opts, meta.cur, step));
    else if (ctl === 'inflect') pref.showInflect = !pref.showInflect;
    pushUpdate();
  };

  const ctlBox = scrim.querySelector('.dx-mstudio-ctls');
  ctlBox.onclick = (ev) => {
    const optBtn = ev.target.closest('[data-msopt]');
    if (optBtn) {
      ev.stopPropagation();
      const ctl = optBtn.getAttribute('data-msopt'), val = optBtn.getAttribute('data-msval');
      const meta = getCtlMeta(ctl);
      if (meta && meta.opts.some(([k]) => k === val)) meta.set(val);
      closeMenus();
      pushUpdate();
      return;
    }
    const b = ev.target.closest('[data-msctl]');
    if (!b) return;
    ev.stopPropagation();
    const ctl = b.getAttribute('data-msctl');
    if (ctl === 'inflect') {
      closeMenus();
      pref.showInflect = !pref.showInflect;
      pushUpdate();
      return;
    }
    const willOpen = openMenuKey !== ctl;
    closeMenus();
    if (willOpen) {
      openMenuKey = ctl;
      const wrap = scrim.querySelector(`[data-mswrap="${ctl}"]`);
      wrap?.classList.add('open');
      b.setAttribute('aria-expanded', 'true');
      const menu = wrap?.querySelector('[data-msmenu]');
      if (menu) menu.hidden = false;
    }
  };
  ctlBox.oncontextmenu = (ev) => {
    const b = ev.target.closest('[data-msctl]');
    if (!b) return;
    ev.preventDefault();
    closeMenus();
    handleCycle(b.getAttribute('data-msctl'), -1);
  };
  cardEl.addEventListener('click', (ev) => {
    if (openMenuKey && !ev.target.closest('[data-mswrap]')) closeMenus();
  });
  scrim.querySelector('[data-mstudio-spans="1"]').onclick = (ev) => {
    const b = ev.target.closest('[data-msspan]');
    if (!b) return;
    closeMenus();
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
