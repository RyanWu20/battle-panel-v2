// app/plugins/agent_arena/frontend/dungeon_alpha_chart.js · Tier A 跨副本超额 Alpha 双色零轴柱 + 近10场 Rolling MA 进化总览 Canvas（T1-T8 零豁免）
import { esc, fmtNum, pct, clsSign } from '../../../web/shared/format.js';
import { readThemePalette, subscribeTheme } from '../../../web/shared/theme.js';
import { cssVarOfThemeColor } from './pixel_avatar.js?v=0.9.3';
import { seatSwatchClass } from './derby_chart.js?v=0.9.3';

const SEAT_COLOR_VARS = ['--accent', '--up', '--down', '--purple-300', '--cyan-300', '--mf-orange', '--signal-main', '--temp-mid'];
const MAX_DIRECT_BARS = 60;
const TARGET_BUCKETS = 45;

export const ALPHA_METRICS = [
  { key: 'alpha', label: '超额 Alpha', field: 'excess_alpha_pct', maField: 'rolling_alpha_10', petField: 'alpha_ma' },
  { key: 'ret', label: '绝对收益', field: 'return_pct', maField: 'rolling_return_10', petField: 'return_ma' },
  { key: 'daily_alpha', label: '日均超额', field: 'daily_excess_pct', maField: 'rolling_daily_10', petField: 'daily_ma' },
];

export const ALPHA_ZOOMS = [
  { key: '20', label: '最近 20 场', limit: 20 },
  { key: '50', label: '最近 50 场', limit: 50 },
  { key: 'all', label: '全部', limit: 0 },
];

export function bindAlphaChartTheme(onThemeChange) {
  return subscribeTheme((theme, palette) => {
    if (typeof onThemeChange === 'function') onThemeChange(theme, palette);
  });
}

function readCssVar(varName, fallback) {
  const root = typeof document !== 'undefined' ? document.documentElement : null;
  const cs = root && typeof getComputedStyle === 'function' ? getComputedStyle(root) : null;
  const v = cs && varName ? String(cs.getPropertyValue(varName) || '').trim() : '';
  return v || fallback;
}

function metricMetaOf(key) {
  return ALPHA_METRICS.find((m) => m.key === key) || ALPHA_METRICS[0];
}

export function computeAlphaChartModel(progression, opts = {}) {
  const allRuns = Array.isArray(progression?.runs) ? progression.runs : [];
  const metricMeta = metricMetaOf(opts.metric || 'alpha');
  const zoomKey = String(opts.zoom || '20');
  const zoomObj = ALPHA_ZOOMS.find((z) => z.key === zoomKey) || ALPHA_ZOOMS[0];
  const selectedWindow = String(opts.selectedWindow || '');
  const width = Math.max(260, Number(opts.width || 720));
  const height = Math.max(168, Number(opts.height || 208));
  const pad = { top: 16, right: 20, bottom: 26, left: 52 };
  const plot = { x: pad.left, y: pad.top, w: Math.max(40, width - pad.left - pad.right), h: Math.max(40, height - pad.top - pad.bottom) };

  if (!allRuns.length) {
    return { width, height, plot, metricMeta, zoomKey: zoomObj.key, bucketed: false, bars: [], maLines: [], yTicks: [], zeroY: plot.y + plot.h / 2 };
  }

  const startOffset = zoomObj.limit > 0 ? Math.max(0, allRuns.length - zoomObj.limit) : 0;
  const sliced = allRuns.slice(startOffset);
  const bucketed = sliced.length > MAX_DIRECT_BARS;
  const bars = [];

  if (!bucketed) {
    sliced.forEach((r, idx) => {
      const val = Number(r[metricMeta.field] ?? 0);
      const ma = Number(r[metricMeta.maField] ?? val);
      bars.push({
        slotIdx: idx,
        rawStartIdx: startOffset + idx,
        rawEndIdx: startOffset + idx,
        isBucket: false,
        count: 1,
        meanVal: val,
        minVal: val,
        maxVal: val,
        maVal: ma,
        label: `#${r.run_index}`,
        dateLabel: r.start_date || `#${r.run_index}`,
        title: r.title || '历史副本',
        regimeLabel: r.regime_label || '',
        windowKeys: [r.window_key],
        primaryWindowKey: r.window_key,
        isSelected: Boolean(selectedWindow && r.window_key === selectedWindow),
      });
    });
  } else {
    const bucketSize = Math.ceil(sliced.length / TARGET_BUCKETS);
    for (let i = 0; i < sliced.length; i += bucketSize) {
      const grp = sliced.slice(i, i + bucketSize);
      const vals = grp.map((r) => Number(r[metricMeta.field] ?? 0));
      const meanVal = Number((vals.reduce((a, b) => a + b, 0) / vals.length).toFixed(2));
      const minVal = Math.min(...vals);
      const maxVal = Math.max(...vals);
      const lastR = grp[grp.length - 1];
      const firstR = grp[0];
      const wkeys = grp.map((r) => r.window_key);
      bars.push({
        slotIdx: bars.length,
        rawStartIdx: startOffset + i,
        rawEndIdx: startOffset + i + grp.length - 1,
        isBucket: true,
        count: grp.length,
        meanVal,
        minVal,
        maxVal,
        maVal: Number(lastR[metricMeta.maField] ?? meanVal),
        label: `#${firstR.run_index}~${lastR.run_index}`,
        dateLabel: `${firstR.start_date || ''} ~ ${lastR.start_date || ''}`,
        title: `区间聚合（${grp.length} 场）`,
        regimeLabel: `${grp.length}场分桶`,
        windowKeys: wkeys,
        primaryWindowKey: lastR.window_key,
        isSelected: Boolean(selectedWindow && wkeys.includes(selectedWindow)),
      });
    }
  }

  const n = bars.length;
  const stepW = plot.w / Math.max(1, n);
  const barW = Math.max(4, Math.min(26, stepW * 0.62));
  bars.forEach((b, i) => {
    b.cx = plot.x + (i + 0.5) * stepW;
    b.barW = barW;
  });

  const petLinesRaw = Array.isArray(progression?.pet_ma_lines) ? progression.pet_ma_lines : [];
  const showMultiPetMa = String(progression?.agent_filter || 'all') === 'all' && petLinesRaw.length >= 2;
  const maLines = [];

  if (showMultiPetMa) {
    for (const pl of petLinesRaw) {
      const ptsByRaw = new Map((pl.points || []).map((p) => [Number(p.x_idx), Number(p[metricMeta.petField] ?? 0)]));
      const linePts = [];
      let carry = null;
      for (const b of bars) {
        for (let rIdx = b.rawStartIdx; rIdx <= b.rawEndIdx; rIdx += 1) {
          if (ptsByRaw.has(rIdx)) carry = ptsByRaw.get(rIdx);
        }
        if (carry != null && Number.isFinite(carry)) {
          linePts.push({ slotIdx: b.slotIdx, cx: b.cx, val: carry });
        }
      }
      if (linePts.length) {
        const sIdx = Number(pl.slot_idx || 0);
        maLines.push({
          agentId: pl.agent_id,
          name: pl.name || pl.agent_id,
          slotIdx: sIdx,
          themeColor: pl.theme_color || '',
          cssVar: pl.theme_color_var || cssVarOfThemeColor(pl.theme_color, sIdx),
          isPrimarySingle: false,
          pts: linePts,
        });
      }
    }
  } else {
    maLines.push({
      agentId: 'rolling10',
      name: '近10场均值',
      slotIdx: 0,
      themeColor: '',
      cssVar: '--chart-2',
      isPrimarySingle: true,
      pts: bars.map((b) => ({ slotIdx: b.slotIdx, cx: b.cx, val: b.maVal })),
    });
  }

  const vals = [0];
  for (const b of bars) vals.push(b.meanVal, b.minVal, b.maxVal, b.maVal);
  for (const l of maLines) for (const p of l.pts) vals.push(p.val);

  let lo = Math.min(...vals);
  let hi = Math.max(...vals);
  const span = Math.max(1.6, hi - lo);
  lo -= span * 0.14;
  hi += span * 0.14;
  const rg = hi - lo || 1;
  const toY = (v) => plot.y + (1 - (Number(v) - lo) / rg) * plot.h;
  const zeroY = toY(0);

  bars.forEach((b) => {
    b.yMean = toY(b.meanVal);
    b.yMin = toY(b.minVal);
    b.yMax = toY(b.maxVal);
  });
  for (const l of maLines) {
    l.pts.forEach((p) => { p.y = toY(p.val); });
  }

  const yTicks = [hi, 0, lo]
    .filter((v, i, arr) => i === 0 || Math.abs(v - arr[i - 1]) > 0.25)
    .map((v) => ({ value: Number(v.toFixed(2)), y: toY(v), label: `${v > 0 ? '+' : ''}${v.toFixed(1)}%` }));

  return { width, height, plot, metricMeta, zoomKey: zoomObj.key, bucketed, bars, maLines, yTicks, zeroY };
}

export function hitTestAlphaChartX(model, mouseX) {
  const bars = model?.bars || [];
  if (!bars.length) return -1;
  let best = 0;
  let bestDist = Infinity;
  for (let i = 0; i < bars.length; i += 1) {
    const d = Math.abs(bars[i].cx - mouseX);
    if (d < bestDist) { bestDist = d; best = i; }
  }
  return best;
}

export function resolveClickedAlphaWindow(model, barIdx, currentSelected = '') {
  const b = model?.bars?.[barIdx];
  if (!b || !Array.isArray(b.windowKeys) || !b.windowKeys.length) return '';
  if (!b.isBucket || b.windowKeys.length === 1) return b.primaryWindowKey;
  const curPos = b.windowKeys.indexOf(currentSelected);
  if (curPos < 0) return b.primaryWindowKey;
  return b.windowKeys[(curPos - 1 + b.windowKeys.length) % b.windowKeys.length];
}

export function formatAlphaHoverSummary(model, hoverIdx) {
  const bars = model?.bars || [];
  if (!bars.length) return '完赛归档后在此绘制单场超额 Alpha 柱与近 10 场滚动进化曲线（点击任意柱子联动下方战报）';
  const eff = (Number.isInteger(hoverIdx) && hoverIdx >= 0 && hoverIdx < bars.length)
    ? hoverIdx
    : Math.max(0, bars.findIndex((b) => b.isSelected) >= 0 ? bars.findIndex((b) => b.isSelected) : bars.length - 1);
  const b = bars[eff];
  const mLabel = model.metricMeta?.label || '超额 Alpha';
  if (b.isBucket) {
    return `${b.label}（${b.count}场分桶 · ${b.dateLabel}） ｜ 区间均${mLabel} ${pct(b.meanVal)} ｜ 极值 [${pct(b.minVal)}, ${pct(b.maxVal)}] ｜ 近10场均值 ${pct(b.maVal)}（点击定位单场）`;
  }
  return `${b.label} ${b.dateLabel} · ${b.title}${b.regimeLabel ? ` [${b.regimeLabel}]` : ''} ｜ 单场${mLabel} ${pct(b.meanVal)} ｜ 近10场均值 ${pct(b.maVal)}（点击联动下方解剖舱）`;
}

export function drawAlphaChart(canvas, progression, opts = {}) {
  if (!canvas || typeof canvas.getContext !== 'function') return null;
  const pal = readThemePalette();
  const rectW = canvas.clientWidth || Number(canvas.getAttribute?.('width') || 720) || 720;
  const rectH = canvas.clientHeight || Number(canvas.getAttribute?.('height') || 208) || 208;
  const dpr = typeof window !== 'undefined' && window.devicePixelRatio ? Math.min(2, window.devicePixelRatio) : 1;
  canvas.width = Math.round(rectW * dpr);
  canvas.height = Math.round(rectH * dpr);

  const ctx = canvas.getContext('2d');
  if (!ctx) return null;
  ctx.save();
  ctx.scale(dpr, dpr);
  ctx.clearRect(0, 0, rectW, rectH);

  const model = computeAlphaChartModel(progression, { ...opts, width: rectW, height: rectH });
  const cGrid = pal.lineSoft || pal.line || 'currentColor';
  const cDim = pal.dim || pal.fg || 'currentColor';
  const cFg = pal.fgStrong || pal.fg || 'currentColor';
  const cUp = pal.up || 'currentColor';
  const cDown = pal.down || 'currentColor';
  const cAccent = pal.accent || cFg;
  const seatColors = SEAT_COLOR_VARS.map((v) => readCssVar(v, cAccent));

  if (!model.bars.length) {
    ctx.fillStyle = cDim;
    ctx.font = '12px sans-serif';
    ctx.textAlign = 'center';
    ctx.textBaseline = 'middle';
    ctx.fillText('尚无已完赛副本记录，点击上方「🎲 一键随机开考」开启首场试炼后自动生成超额 Alpha 进化图谱', rectW / 2, rectH / 2);
    ctx.restore();
    return model;
  }

  ctx.lineWidth = 1;
  ctx.font = '11px monospace';
  ctx.textAlign = 'right';
  ctx.textBaseline = 'middle';
  for (const tk of model.yTicks) {
    const isZero = Math.abs(tk.value) < 0.01;
    ctx.save();
    ctx.strokeStyle = isZero ? cDim : cGrid;
    ctx.setLineDash(isZero ? [5, 3] : [2, 3]);
    ctx.beginPath();
    ctx.moveTo(model.plot.x, tk.y);
    ctx.lineTo(model.plot.x + model.plot.w, tk.y);
    ctx.stroke();
    ctx.restore();
    ctx.fillStyle = isZero ? cFg : cDim;
    ctx.fillText(tk.label, model.plot.x - 6, tk.y);
  }

  const hIdx = Number(opts.hoverIdx);
  model.bars.forEach((b, idx) => {
    const isPos = b.meanVal >= 0;
    const topY = Math.min(model.zeroY, b.yMean);
    const barH = Math.max(2, Math.abs(b.yMean - model.zeroY));
    ctx.save();
    ctx.fillStyle = isPos ? cUp : cDown;
    ctx.globalAlpha = b.isSelected || idx === hIdx ? 0.92 : 0.62;
    ctx.fillRect(b.cx - b.barW / 2, topY, b.barW, barH);
    if (b.isSelected) {
      ctx.globalAlpha = 1;
      ctx.strokeStyle = cFg;
      ctx.lineWidth = 1.4;
      ctx.strokeRect(b.cx - b.barW / 2 - 0.5, topY - 0.5, b.barW + 1, barH + 1);
    }
    if (b.isBucket && Math.abs(b.yMax - b.yMin) > 1.5) {
      ctx.globalAlpha = 0.85;
      ctx.strokeStyle = cDim;
      ctx.lineWidth = 1.2;
      ctx.beginPath();
      ctx.moveTo(b.cx, b.yMax);
      ctx.lineTo(b.cx, b.yMin);
      ctx.moveTo(b.cx - 3, b.yMax);
      ctx.lineTo(b.cx + 3, b.yMax);
      ctx.moveTo(b.cx - 3, b.yMin);
      ctx.lineTo(b.cx + 3, b.yMin);
      ctx.stroke();
    }
    ctx.restore();
  });

  for (const line of model.maLines) {
    if (!line.pts.length) continue;
    const strokeCol = line.isPrimarySingle
      ? readCssVar('--chart-2', pal.warn || cAccent)
      : (line.themeColor ? readCssVar(line.cssVar, seatColors[line.slotIdx % seatColors.length]) : seatColors[line.slotIdx % seatColors.length]);
    ctx.save();
    ctx.strokeStyle = strokeCol;
    ctx.lineWidth = line.isPrimarySingle ? 2.3 : 2.1;
    ctx.lineJoin = 'round';
    ctx.lineCap = 'round';
    ctx.beginPath();
    line.pts.forEach((p, i) => (i === 0 ? ctx.moveTo(p.cx, p.y) : ctx.lineTo(p.cx, p.y)));
    ctx.stroke();
    const lastP = line.pts[line.pts.length - 1];
    ctx.beginPath();
    ctx.arc(lastP.cx, lastP.y, 3.2, 0, Math.PI * 2);
    ctx.fillStyle = strokeCol;
    ctx.fill();
    ctx.restore();
  }

  const n = model.bars.length;
  const xIdxs = n <= 3 ? model.bars.map((_, i) => i) : [0, Math.floor((n - 1) / 2), n - 1];
  ctx.fillStyle = cDim;
  ctx.font = '11px monospace';
  ctx.textBaseline = 'top';
  for (const i of xIdxs) {
    ctx.textAlign = i === 0 ? 'left' : (i === n - 1 ? 'right' : 'center');
    ctx.fillText(model.bars[i].label, model.bars[i].cx, model.plot.y + model.plot.h + 7);
  }

  if (Number.isInteger(hIdx) && hIdx >= 0 && hIdx < n) {
    const hx = model.bars[hIdx].cx;
    ctx.save();
    ctx.strokeStyle = cDim;
    ctx.lineWidth = 1;
    ctx.setLineDash([3, 3]);
    ctx.beginPath();
    ctx.moveTo(hx, model.plot.y);
    ctx.lineTo(hx, model.plot.y + model.plot.h);
    ctx.stroke();
    ctx.restore();
  }

  ctx.restore();
  return model;
}

export function renderTierAProgressionCard(progression, opts = {}) {
  const sum = progression?.summary || {};
  const metric = opts.metric || 'alpha';
  const zoom = opts.zoom || '20';
  const modelPreview = computeAlphaChartModel(progression, { metric, zoom, selectedWindow: opts.selectedWindow });
  const hoverTxt = formatAlphaHoverSummary(modelPreview, opts.hoverIdx ?? -1);
  const alphaVal = sum.avg_excess_alpha_pct;
  const alphaPill = alphaVal != null
    ? `<span class="aa-badge ${alphaVal >= 0 ? 'is-up' : 'is-down'}">${alphaVal >= 0 ? '跑赢基准' : '落后基准'}</span>`
    : '';
  const railOf = (v) => {
    const ratio = v == null ? 0 : Math.max(0, Math.min(1, Number(v) / 100));
    return `<div class="aa-hero-rail" aria-hidden="true"><span style="transform:scaleX(${ratio.toFixed(3)})"></span></div>`;
  };

  const petLines = Array.isArray(progression?.pet_ma_lines) ? progression.pet_ma_lines : [];
  const multiMaLegend = (String(progression?.agent_filter || 'all') === 'all' && petLines.length >= 2)
    ? petLines.map((pl) => `<span class="aa-leg-item"><i class="aa-leg-swatch ${seatSwatchClass(pl.slot_idx, pl.theme_color)}"></i><span>${esc(pl.name)} 近10场均值</span></span>`).join('')
    : '<span class="aa-leg-item"><i class="aa-leg-dot is-ma"></i><span>近 10 场滚动均值</span></span>';

  return `
    <section class="aa-card" aria-label="跨副本超额Alpha成长进化总览">
      <div class="aa-card-hd">
        <div class="aa-form-row">
          <h3 class="aa-card-t">📈 跨副本成长进化总览（单场超额 Alpha 与滚动趋势）</h3>
          ${modelPreview.bucketed ? '<span class="aa-badge is-sleeping">等宽分桶聚合 + 极值须线</span>' : ''}
        </div>
        <div class="aa-form-row">
          <div class="aa-seg-grp" role="group" aria-label="进化指标口径">
            ${ALPHA_METRICS.map((m) => `<button type="button" class="aa-seg-pill${metric === m.key ? ' is-on' : ''}" data-aa-act="set-alpha-metric" data-aa-metric="${m.key}">${esc(m.label)}</button>`).join('')}
          </div>
          <div class="aa-seg-grp" role="group" aria-label="场次视窗档位">
            ${ALPHA_ZOOMS.map((z) => `<button type="button" class="aa-seg-pill${zoom === z.key ? ' is-on' : ''}" data-aa-act="set-alpha-zoom" data-aa-zoom="${z.key}">${esc(z.label)}</button>`).join('')}
          </div>
        </div>
      </div>

      <div class="aa-reg-strip">
        <div class="aa-hero-cabin">
          <span class="aa-kpi-l">累计完赛</span>
          <span class="aa-kpi-v">${esc(sum.finished_runs || 0)} 场</span>
          <span class="aa-sub aa-num">有效样本 ${esc(sum.sample_count || 0)} 局</span>
        </div>
        <div class="aa-hero-cabin">
          <div class="aa-form-row" style="justify-content:space-between"><span class="aa-kpi-l">平均超额 Alpha</span>${alphaPill}</div>
          <span class="aa-kpi-v">${alphaVal != null ? pct(alphaVal) : '—'}</span>
        </div>
        <div class="aa-hero-cabin">
          <span class="aa-kpi-l">顺风胜率</span>
          <span class="aa-kpi-v">${sum.tailwind_win_rate_pct != null ? `${fmtNum(sum.tailwind_win_rate_pct, 1)}%` : '—'} <small class="aa-sub">(${sum.tailwind_count || 0}场)</small></span>
          ${railOf(sum.tailwind_win_rate_pct)}
        </div>
        <div class="aa-hero-cabin">
          <span class="aa-kpi-l">震荡胜率</span>
          <span class="aa-kpi-v">${sum.range_win_rate_pct != null ? `${fmtNum(sum.range_win_rate_pct, 1)}%` : '—'} <small class="aa-sub">(${sum.range_count || 0}场)</small></span>
          ${railOf(sum.range_win_rate_pct)}
        </div>
        <div class="aa-hero-cabin">
          <span class="aa-kpi-l">逆风 / 冰点胜率</span>
          <span class="aa-kpi-v">${sum.adversity_win_rate_pct != null ? `${fmtNum(sum.adversity_win_rate_pct, 1)}%` : '—'} <small class="aa-sub">(${sum.adversity_count || 0}场)</small></span>
          ${railOf(sum.adversity_win_rate_pct)}
        </div>
      </div>

      <div class="aa-chart-wrap">
        <div class="aa-legend">
          <span class="aa-leg-item"><i class="aa-leg-bar is-up"></i><span>正超额柱</span></span>
          <span class="aa-leg-item"><i class="aa-leg-bar is-down"></i><span>负超额柱</span></span>
          ${multiMaLegend}
        </div>
        <canvas class="aa-perf-canvas aa-alpha-canvas" data-aa-alpha-chart height="208"></canvas>
        <div class="aa-chart-readout aa-mono" data-aa-alpha-hover>${esc(hoverTxt)}</div>
      </div>
    </section>
  `;
}
