// 高 DPI Canvas 2D 宏观单值技术图谱渲染器（BOLL云带 + 四态MACD + available_date阶梯叠图 + 拐点追光束）
import { esc, num, sgn } from './helpers.js';
import {
  buildModeView, isOperatorAllowed, defaultMacdParams, calcMACD, calcBOLL,
  calcRSI, calcROC, calcMeanDevCCI, calcPercentileChannel, alignBenchmarkStepAfter, extractInflectionEvents,
} from './macro_math.js';
import { readMacroPalette, bindMacroTheme } from './macro_theme.js';

const toDay = (iso) => {
  const s = String(iso || '').slice(0, 10);
  return /^\d{4}-\d{2}-\d{2}$/.test(s) ? Math.floor(Date.UTC(+s.slice(0, 4), +s.slice(5, 7) - 1, +s.slice(8, 10)) / 86400000) : NaN;
};

function sliceBySpan(view, spanKey, freq) {
  const n = view.dates.length;
  if (!n || spanKey === 'all') return { start: 0, end: n };
  const yrs = spanKey === '1y' ? 1 : spanKey === '3y' ? 3 : spanKey === '5y' ? 5 : 10;
  const lastD = toDay(view.dates[n - 1]);
  if (Number.isFinite(lastD)) {
    const cut = lastD - Math.round(yrs * 365.25);
    let idx = 0;
    while (idx < n - 4 && toDay(view.dates[idx]) < cut) idx++;
    return { start: idx, end: n };
  }
  const approx = freq === 'QUARTERLY' ? yrs * 4 : (freq === 'WEEKLY' ? yrs * 52 : (freq === 'DAILY' ? yrs * 250 : yrs * 12));
  return { start: Math.max(0, n - approx), end: n };
}

function drawPillTag(ctx, x, y, text, bg, fg, alignRight = false) {
  ctx.save();
  ctx.font = '600 10.5px system-ui, sans-serif';
  const tw = ctx.measureText(text).width;
  const pw = tw + 10, ph = 17, rx = alignRight ? x - pw : x, ry = y - ph / 2;
  ctx.fillStyle = bg;
  ctx.beginPath();
  if (typeof ctx.roundRect === 'function') ctx.roundRect(rx, ry, pw, ph, 4);
  else ctx.rect(rx, ry, pw, ph);
  ctx.fill();
  ctx.fillStyle = fg;
  ctx.textAlign = 'left';
  ctx.textBaseline = 'middle';
  ctx.fillText(text, rx + 5, y + 0.5);
  ctx.restore();
}

export function createMacroSeriesChart(stageEl, opts = {}) {
  const canvas = stageEl.querySelector('canvas');
  const tipEl = stageEl.querySelector('[data-mchart-tip="1"]');
  const lockEl = stageEl.querySelector('[data-mchart-lock="1"]');
  let state = { seriesEntry: null, benchmarks: {}, span: '5y', mode: 'DEFAULT', mainOp: 'BOLL', benchCode: '000300', benchScale: 'right', subOp: 'MACD_AGILE', showInflect: true };
  let model = null, hoverIdx = -1, destroyed = false;

  const computeModel = () => {
    if (!state.seriesEntry) { model = null; return; }
    const freq = state.seriesEntry.freq || 'MONTHLY';
    const fullView = buildModeView(state.seriesEntry, state.mode);
    const { start, end } = sliceBySpan(fullView, state.span, freq);
    const allow = (op) => isOperatorAllowed(op, { mode: fullView.mode, isMonotonicRaw: fullView.isMonotonicRaw });
    const bollP = freq === 'QUARTERLY' ? 12 : 20;
    const bollFull = allow('BOLL') ? calcBOLL(fullView.values, bollP, 2.0) : null;
    const pctFull = allow('PCT10Y') ? calcPercentileChannel(fullView.dates, fullView.values) : null;
    const mp = defaultMacdParams(freq);
    const macdParams = state.subOp === 'MACD_CLASSIC' ? mp.classic : mp.agile;
    const macdFull = calcMACD(fullView.values, ...macdParams);
    const rsiFull = allow('RSI') ? calcRSI(fullView.values, 14) : null;
    const rocFull = calcROC(fullView.values, freq === 'QUARTERLY' ? 4 : (freq === 'DAILY' ? 20 : 6));
    const cciFull = allow('CCI') ? calcMeanDevCCI(fullView.values, 14) : null;

    const benchObj = state.benchCode !== 'NONE' ? (state.benchmarks?.[state.benchCode] || null) : null;
    const benchAlignedFull = benchObj ? alignBenchmarkStepAfter(fullView.dates, fullView.availDates, fullView.values, benchObj) : null;
    const inflectFull = state.showInflect && !fullView.isMonotonicRaw
      ? extractInflectionEvents({ dates: fullView.dates, availDates: fullView.availDates, values: fullView.values, boll: bollFull, macd: macdFull, benchAligned: benchAlignedFull, freq })
      : [];

    const sl = (arr) => (arr ? arr.slice(start, end) : null);
    const dates = sl(fullView.dates), availDates = sl(fullView.availDates), values = sl(fullView.values);
    const inflect = inflectFull.filter((e) => e.idx >= start && e.idx < end).map((e) => ({ ...e, localIdx: e.idx - start }));

    let benchCurve = null;
    if (benchObj && availDates.length >= 2) {
      const minD = availDates[0], maxD = availDates[availDates.length - 1] > dates[dates.length - 1] ? availDates[availDates.length - 1] : dates[dates.length - 1];
      const pts = [];
      for (let i = 0; i < benchObj.dates.length; i++) {
        const bd = benchObj.dates[i];
        if (bd >= minD && bd <= maxD) pts.push([toDay(bd), Number(benchObj.closes[i]), bd]);
      }
      if (pts.length >= 2) benchCurve = { name: benchObj.name, code: benchObj.code, pts };
    }

    model = {
      freq, unit: fullView.unit, modeLabel: fullView.label, threshold: fullView.threshold,
      isMonotonicRaw: fullView.isMonotonicRaw && fullView.mode === 'RAW',
      dates, availDates, values,
      boll: bollFull ? { mid: sl(bollFull.mid), upper: sl(bollFull.upper), lower: sl(bollFull.lower) } : null,
      pct: pctFull ? { p10: sl(pctFull.p10), p25: sl(pctFull.p25), p50: sl(pctFull.p50), p75: sl(pctFull.p75), p90: sl(pctFull.p90) } : null,
      macd: { dif: sl(macdFull.dif), dea: sl(macdFull.dea), hist: sl(macdFull.hist), states: sl(macdFull.states), params: macdParams },
      rsi: sl(rsiFull), roc: sl(rocFull), cci: sl(cciFull),
      benchObj, benchCurve,
      benchAtObs: benchAlignedFull ? benchAlignedFull.atObs.slice(start, end) : null,
      inflect,
    };
    if (lockEl) {
      const locked = model.isMonotonicRaw && (state.mainOp === 'BOLL' || state.mainOp === 'PCT10Y' || state.subOp === 'RSI' || state.subOp === 'CCI');
      lockEl.hidden = !model.isMonotonicRaw;
      if (model.isMonotonicRaw) {
        lockEl.textContent = locked
          ? '⚠ 原值总量为单调增长序列，已自动锁定 BOLL / 分位带 / RSI 防失真；切回「同比%」可解锁完整轨道'
          : 'ℹ 当前为原值总量视图（非平稳序列，仅开放折线与动量差分）';
      }
    }
  };

  const emitReadout = (idx) => {
    if (!opts.onReadout || !model || !model.values.length) return;
    const i = idx >= 0 && idx < model.values.length ? idx : model.values.length - 1;
    const v = model.values[i], prev = i > 0 ? model.values[i - 1] : null;
    const bObs = model.benchAtObs?.[i] || null;
    opts.onReadout({
      reportDate: model.dates[i], availDate: model.availDates[i],
      value: v, diff: (v != null && prev != null) ? v - prev : null, unit: model.unit,
      boll: model.boll ? [model.boll.mid[i], model.boll.upper[i], model.boll.lower[i]] : null,
      macd: model.macd ? [model.macd.dif[i], model.macd.dea[i], model.macd.hist[i], model.macd.params] : null,
      rsi: model.rsi ? model.rsi[i] : null,
      roc: model.roc ? model.roc[i] : null,
      cci: model.cci ? model.cci[i] : null,
      benchName: model.benchObj?.name || '', benchClose: bObs?.close ?? null,
    });
  };

  const draw = () => {
    if (destroyed || !canvas) return;
    const ctx = canvas.getContext('2d');
    if (!ctx) return;
    const rect = stageEl.getBoundingClientRect();
    const W = Math.max(360, Math.floor(rect.width || stageEl.clientWidth || 860));
    const hasSub = state.subOp !== 'NONE' && !(model?.isMonotonicRaw && (state.subOp === 'RSI' || state.subOp === 'CCI'));
    const H = 426;
    const dpr = Math.min(3, (typeof window !== 'undefined' && window.devicePixelRatio) || 1);
    if (canvas.width !== Math.round(W * dpr) || canvas.height !== Math.round(H * dpr)) {
      canvas.width = Math.round(W * dpr); canvas.height = Math.round(H * dpr);
      canvas.style.width = `${W}px`; canvas.style.height = `${H}px`;
    }
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, W, H);
    const pal = readMacroPalette(stageEl);

    if (!model || model.values.length < 2) {
      ctx.fillStyle = pal.dim; ctx.font = `12px ${pal.fontUi}`; ctx.textAlign = 'center';
      ctx.fillText('暂无足够历史观测序列', W / 2, H / 2);
      return;
    }

    const L = 52, R = 64, T = 16, B = 24, iw = W - L - R;
    const mainH = hasSub ? Math.round((H - T - B - 18) * 0.68) : (H - T - B);
    const subTop = T + mainH + 18, subH = hasSub ? (H - B - subTop) : 0;
    const n = model.values.length;

    const useStepTime = Boolean(model.benchCurve && model.freq !== 'DAILY');
    const dayArr = model.availDates.map(toDay);
    const minDay = useStepTime ? Math.min(dayArr[0], model.benchCurve.pts[0][0]) : 0;
    const maxDay = useStepTime ? Math.max(dayArr[n - 1], model.benchCurve.pts[model.benchCurve.pts.length - 1][0]) : 1;
    const daySpan = Math.max(1, maxDay - minDay);
    const xOfIdx = (i) => (useStepTime ? L + iw * ((dayArr[i] - minDay) / daySpan) : L + iw * (i / Math.max(1, n - 1)));
    const xOfDay = (d) => L + iw * ((d - minDay) / daySpan);

    // 计算主图 Y 轴范围
    const poolY = [...model.values];
    if (model.threshold != null) poolY.push(model.threshold);
    if (!model.isMonotonicRaw && state.mainOp === 'BOLL' && model.boll) {
      model.boll.upper.forEach((v) => { if (v != null) poolY.push(v); });
      model.boll.lower.forEach((v) => { if (v != null) poolY.push(v); });
    } else if (!model.isMonotonicRaw && state.mainOp === 'PCT10Y' && model.pct) {
      model.pct.p90.forEach((v) => { if (v != null) poolY.push(v); });
      model.pct.p10.forEach((v) => { if (v != null) poolY.push(v); });
    }
    let yLo = Math.min(...poolY), yHi = Math.max(...poolY);
    const yPad = Math.max((yHi - yLo) * 0.11, Math.abs(yHi || 1) * 0.04, 0.2);
    yLo -= yPad; yHi += yPad;
    const yMain = (v) => T + mainH * (1 - (v - yLo) / (yHi - yLo || 1));

    // 1. 网格线与左/右坐标标尺
    ctx.strokeStyle = pal.lineSoft; ctx.lineWidth = 1;
    ctx.font = `10.5px ${pal.fontNum}`;
    for (let g = 0; g <= 4; g++) {
      const gv = yLo + (yHi - yLo) * (g / 4), gy = Math.round(yMain(gv)) + 0.5;
      ctx.beginPath(); ctx.moveTo(L, gy); ctx.lineTo(W - R, gy); ctx.stroke();
      ctx.fillStyle = pal.dim; ctx.textAlign = 'right'; ctx.textBaseline = 'middle';
      ctx.fillText(Math.abs(gv) >= 1000 ? gv.toFixed(0) : gv.toFixed(2), L - 7, gy);
    }
    if (model.threshold != null && model.threshold >= yLo && model.threshold <= yHi) {
      const ty = Math.round(yMain(model.threshold)) + 0.5;
      ctx.save(); ctx.strokeStyle = pal.warn; ctx.globalAlpha = 0.65; ctx.setLineDash([4, 4]);
      ctx.beginPath(); ctx.moveTo(L, ty); ctx.lineTo(W - R, ty); ctx.stroke(); ctx.restore();
    }

    // 2. BOLL 云带或 10Y 分位通道
    if (!model.isMonotonicRaw && state.mainOp === 'BOLL' && model.boll) {
      const pts = [];
      for (let i = 0; i < n; i++) if (model.boll.upper[i] != null && model.boll.lower[i] != null) pts.push(i);
      if (pts.length >= 2) {
        ctx.save(); ctx.fillStyle = pal.chart1; ctx.globalAlpha = 0.11;
        ctx.beginPath();
        pts.forEach((idx, k) => { const px = xOfIdx(idx), py = yMain(model.boll.upper[idx]); k === 0 ? ctx.moveTo(px, py) : ctx.lineTo(px, py); });
        for (let k = pts.length - 1; k >= 0; k--) ctx.lineTo(xOfIdx(pts[k]), yMain(model.boll.lower[pts[k]]));
        ctx.closePath(); ctx.fill(); ctx.restore();
        for (const [arr, dash, al] of [[model.boll.upper, [], 0.42], [model.boll.lower, [], 0.42], [model.boll.mid, [3, 3], 0.58]]) {
          ctx.save(); ctx.strokeStyle = pal.chart1; ctx.globalAlpha = al; ctx.lineWidth = 1.15; ctx.setLineDash(dash);
          ctx.beginPath();
          pts.forEach((idx, k) => { const px = xOfIdx(idx), py = yMain(arr[idx]); k === 0 ? ctx.moveTo(px, py) : ctx.lineTo(px, py); });
          ctx.stroke(); ctx.restore();
        }
      }
    } else if (!model.isMonotonicRaw && state.mainOp === 'PCT10Y' && model.pct) {
      const pts = [];
      for (let i = 0; i < n; i++) if (model.pct.p10[i] != null && model.pct.p90[i] != null) pts.push(i);
      const fillBand = (hiArr, loArr, alpha) => {
        if (pts.length < 2) return;
        ctx.save(); ctx.fillStyle = pal.accent; ctx.globalAlpha = alpha; ctx.beginPath();
        pts.forEach((idx, k) => { const px = xOfIdx(idx), py = yMain(hiArr[idx]); k === 0 ? ctx.moveTo(px, py) : ctx.lineTo(px, py); });
        for (let k = pts.length - 1; k >= 0; k--) ctx.lineTo(xOfIdx(pts[k]), yMain(loArr[pts[k]]));
        ctx.closePath(); ctx.fill(); ctx.restore();
      };
      fillBand(model.pct.p90, model.pct.p10, 0.07);
      fillBand(model.pct.p75, model.pct.p25, 0.13);
      if (pts.length >= 2) {
        ctx.save(); ctx.strokeStyle = pal.accent; ctx.globalAlpha = 0.55; ctx.setLineDash([4, 3]); ctx.beginPath();
        pts.forEach((idx, k) => { const px = xOfIdx(idx), py = yMain(model.pct.p50[idx]); k === 0 ? ctx.moveTo(px, py) : ctx.lineTo(px, py); });
        ctx.stroke(); ctx.restore();
      }
    }

    // 3. ✦ 拐点映射追光束
    if (state.showInflect && model.inflect.length) {
      for (const ev of model.inflect) {
        const ex = Math.round(xOfIdx(ev.localIdx)) + 0.5;
        ctx.save(); ctx.strokeStyle = pal.warn; ctx.globalAlpha = 0.36; ctx.lineWidth = 1.1; ctx.setLineDash([3, 3]);
        ctx.beginPath(); ctx.moveTo(ex, T + 10); ctx.lineTo(ex, T + mainH); ctx.stroke();
        ctx.setLineDash([]); ctx.globalAlpha = 0.92; ctx.fillStyle = pal.warn;
        ctx.font = `700 11px ${pal.fontUi}`; ctx.textAlign = 'center'; ctx.fillText('✦', ex, T + 8);
        ctx.restore();
      }
    }

    // 4. 叠加指数（available_date 无前视对齐：右轴独立或同起点归一化）
    let yBenchFn = null;
    if (model.benchCurve && model.benchCurve.pts.length >= 2) {
      const bVals = model.benchCurve.pts.map((p) => p[1]);
      let bLo = Math.min(...bVals), bHi = Math.max(...bVals);
      const bPad = Math.max((bHi - bLo) * 0.10, 1); bLo -= bPad; bHi += bPad;
      const bBase = bVals[0] || 1;
      yBenchFn = (bv) => {
        if (state.benchScale === 'norm') {
          const normRatio = (bv / bBase - 1);
          const mSpan = Math.max(1e-6, yHi - yLo), mMid = (yLo + yHi) / 2;
          return yMain(mMid + normRatio * mSpan * 0.85);
        }
        return T + mainH * (1 - (bv - bLo) / (bHi - bLo || 1));
      };
      ctx.save(); ctx.strokeStyle = pal.chart2; ctx.globalAlpha = 0.88; ctx.lineWidth = 1.55;
      ctx.beginPath();
      model.benchCurve.pts.forEach((pt, k) => {
        const px = useStepTime ? xOfDay(pt[0]) : L + iw * (k / (model.benchCurve.pts.length - 1));
        const py = yBenchFn(pt[1]);
        k === 0 ? ctx.moveTo(px, py) : ctx.lineTo(px, py);
      });
      ctx.stroke(); ctx.restore();
      if (state.benchScale !== 'norm') {
        for (let g = 0; g <= 2; g++) {
          const bv = bLo + (bHi - bLo) * (g / 2), by = yBenchFn(bv);
          ctx.fillStyle = pal.chart2; ctx.font = `10px ${pal.fontNum}`; ctx.textAlign = 'left'; ctx.textBaseline = 'middle';
          ctx.fillText(bv.toFixed(0), W - R + 6, by);
        }
      }
      const lastB = bVals[bVals.length - 1];
      let lastMacroPillY = Math.max(T + 10, Math.min(T + mainH - 10, yMain(model.values[n - 1])));
      let benchPillY = Math.max(T + 10, Math.min(T + mainH - 10, yBenchFn(lastB)));
      if (Math.abs(benchPillY - lastMacroPillY) < 19) {
        benchPillY = lastMacroPillY > T + mainH * 0.5 ? lastMacroPillY - 19 : lastMacroPillY + 19;
      }
      drawPillTag(ctx, W - R + 3, benchPillY, lastB.toFixed(0), pal.chart2, pal.bg);
    } else if (model.benchAtObs && model.benchObj) {
      const validB = model.benchAtObs.map((x, i) => [i, x?.close]).filter((x) => x[1] != null);
      if (validB.length >= 2) {
        const bVals = validB.map((x) => x[1]);
        let bLo = Math.min(...bVals), bHi = Math.max(...bVals);
        const bPad = Math.max((bHi - bLo) * 0.1, 1); bLo -= bPad; bHi += bPad;
        yBenchFn = (bv) => T + mainH * (1 - (bv - bLo) / (bHi - bLo || 1));
        ctx.save(); ctx.strokeStyle = pal.chart2; ctx.globalAlpha = 0.88; ctx.lineWidth = 1.55; ctx.beginPath();
        validB.forEach(([idx, bv], k) => { const px = xOfIdx(idx), py = yBenchFn(bv); k === 0 ? ctx.moveTo(px, py) : ctx.lineTo(px, py); });
        ctx.stroke(); ctx.restore();
        const lastBv = validB[validB.length - 1][1];
        const mPy = Math.max(T + 10, Math.min(T + mainH - 10, yMain(model.values[n - 1])));
        let bPy = Math.max(T + 10, Math.min(T + mainH - 10, yBenchFn(lastBv)));
        if (Math.abs(bPy - mPy) < 19) bPy = mPy > T + mainH * 0.5 ? mPy - 19 : mPy + 19;
        drawPillTag(ctx, W - R + 3, bPy, lastBv.toFixed(0), pal.chart2, pal.bg);
      }
    }

    // 5. 宏观主序列（叠图时按 available_date step-after 阶梯线无前视绘制，无叠图时绘制丝滑折线+柔和渐变面积）
    const baseY = model.threshold != null && model.threshold >= yLo && model.threshold <= yHi ? yMain(model.threshold) : (T + mainH);
    ctx.save();
    ctx.fillStyle = pal.chart1; ctx.globalAlpha = 0.09;
    ctx.beginPath();
    ctx.moveTo(xOfIdx(0), baseY);
    for (let i = 0; i < n; i++) {
      const px = xOfIdx(i), py = yMain(model.values[i]);
      if (useStepTime && i > 0) ctx.lineTo(px, yMain(model.values[i - 1]));
      ctx.lineTo(px, py);
    }
    const endX = useStepTime ? (W - R) : xOfIdx(n - 1);
    if (useStepTime) ctx.lineTo(endX, yMain(model.values[n - 1]));
    ctx.lineTo(endX, baseY); ctx.closePath(); ctx.fill();
    ctx.restore();

    ctx.save(); ctx.strokeStyle = pal.chart1; ctx.lineWidth = 2.2; ctx.lineJoin = 'round';
    ctx.beginPath();
    for (let i = 0; i < n; i++) {
      const px = xOfIdx(i), py = yMain(model.values[i]);
      if (i === 0) ctx.moveTo(px, py);
      else { if (useStepTime) ctx.lineTo(px, yMain(model.values[i - 1])); ctx.lineTo(px, py); }
    }
    if (useStepTime) ctx.lineTo(W - R, yMain(model.values[n - 1]));
    ctx.stroke(); ctx.restore();

    if (n <= 96) {
      ctx.save(); ctx.fillStyle = pal.chart1;
      for (let i = 0; i < n; i++) {
        ctx.beginPath(); ctx.arc(xOfIdx(i), yMain(model.values[i]), 2.2, 0, Math.PI * 2); ctx.fill();
      }
      ctx.restore();
    }
    const lx = useStepTime ? (W - R) : xOfIdx(n - 1), ly = yMain(model.values[n - 1]);
    ctx.save(); ctx.fillStyle = pal.chart1; ctx.globalAlpha = 0.24; ctx.beginPath(); ctx.arc(lx, ly, 6.5, 0, Math.PI * 2); ctx.fill();
    ctx.globalAlpha = 1; ctx.beginPath(); ctx.arc(lx, ly, 3.2, 0, Math.PI * 2); ctx.fill(); ctx.restore();
    const lastTxt = `${Math.abs(model.values[n - 1]) >= 1000 ? model.values[n - 1].toFixed(0) : model.values[n - 1].toFixed(2)}${model.unit}`;
    drawPillTag(ctx, W - R + 3, Math.max(T + 10, Math.min(T + mainH - 10, ly)), lastTxt, pal.chart1, pal.bg);

    // 6. 副图渲染（四态深浅 MACD / RSI / ROC / 均值偏离 CCI）
    if (hasSub && subH > 30) {
      ctx.strokeStyle = pal.line; ctx.lineWidth = 1;
      ctx.beginPath(); ctx.moveTo(L, subTop - 6.5); ctx.lineTo(W - R, subTop - 6.5); ctx.stroke();

      if (state.subOp.startsWith('MACD')) {
        const { dif, dea, hist, states, params } = model.macd;
        const mPool = [0];
        [dif, dea, hist].forEach((arr) => arr.forEach((v) => { if (v != null) mPool.push(v, -v); }));
        const mMax = Math.max(...mPool.map((v) => Math.abs(v)), 0.05) * 1.12;
        const ySub = (v) => subTop + subH * (0.5 - (v / (2 * mMax)));
        const zy = Math.round(ySub(0)) + 0.5;
        ctx.strokeStyle = pal.lineSoft; ctx.beginPath(); ctx.moveTo(L, zy); ctx.lineTo(W - R, zy); ctx.stroke();
        const barW = Math.max(2, Math.min(11, (iw / n) * 0.62));
        for (let i = 0; i < n; i++) {
          const h = hist[i];
          if (h == null) continue;
          const bx = xOfIdx(i) - barW / 2, hy = ySub(h), topY = Math.min(zy, hy), bh = Math.max(1, Math.abs(hy - zy));
          const st = states[i], isUp = h >= 0, isExp = st === 'up_exp' || st === 'dn_exp';
          ctx.save();
          ctx.fillStyle = isUp ? pal.up : pal.down;
          ctx.strokeStyle = isUp ? pal.up : pal.down;
          ctx.globalAlpha = isExp ? 0.90 : 0.34;
          ctx.fillRect(bx, topY, barW, bh);
          if (!isExp && barW >= 3.5) { ctx.globalAlpha = 0.78; ctx.lineWidth = 0.85; ctx.strokeRect(bx + 0.4, topY + 0.4, barW - 0.8, Math.max(0.5, bh - 0.8)); }
          ctx.restore();
        }
        for (const [arr, col, lw] of [[dif, pal.chart1, 1.5], [dea, pal.chart2, 1.35]]) {
          ctx.save(); ctx.strokeStyle = col; ctx.lineWidth = lw; ctx.beginPath();
          let started = false;
          for (let i = 0; i < n; i++) if (arr[i] != null) { const px = xOfIdx(i), py = ySub(arr[i]); started ? ctx.lineTo(px, py) : (ctx.moveTo(px, py), started = true); }
          ctx.stroke(); ctx.restore();
        }
        ctx.fillStyle = pal.dim; ctx.font = `10px ${pal.fontMono}`; ctx.textAlign = 'left';
        ctx.fillText(`MACD(${params.join(',')}) · 四态能量柱`, L + 4, subTop + 8);
      } else if (state.subOp === 'RSI' && model.rsi) {
        const yRsi = (v) => subTop + subH * (1 - v / 100);
        for (const rv of [30, 50, 70]) {
          const ry = Math.round(yRsi(rv)) + 0.5;
          ctx.save(); ctx.strokeStyle = rv === 50 ? pal.lineSoft : pal.warn; ctx.globalAlpha = rv === 50 ? 1 : 0.45;
          if (rv !== 50) ctx.setLineDash([3, 3]);
          ctx.beginPath(); ctx.moveTo(L, ry); ctx.lineTo(W - R, ry); ctx.stroke(); ctx.restore();
          ctx.fillStyle = pal.dim; ctx.font = `9.5px ${pal.fontNum}`; ctx.textAlign = 'right'; ctx.fillText(String(rv), L - 7, ry);
        }
        ctx.save(); ctx.strokeStyle = pal.chart3; ctx.lineWidth = 1.7; ctx.beginPath();
        let st = false;
        for (let i = 0; i < n; i++) if (model.rsi[i] != null) { const px = xOfIdx(i), py = yRsi(model.rsi[i]); st ? ctx.lineTo(px, py) : (ctx.moveTo(px, py), st = true); }
        ctx.stroke(); ctx.restore();
        ctx.fillStyle = pal.dim; ctx.font = `10px ${pal.fontMono}`; ctx.textAlign = 'left'; ctx.fillText('RSI(14) 强弱区间', L + 4, subTop + 8);
      } else {
        const arr = state.subOp === 'CCI' ? (model.cci || []) : (model.roc || []);
        const valid = arr.filter((v) => v != null);
        const mx = Math.max(...valid.map((v) => Math.abs(v)), state.subOp === 'CCI' ? 120 : 0.5) * 1.1;
        const yOsc = (v) => subTop + subH * (0.5 - v / (2 * mx));
        const zy = Math.round(yOsc(0)) + 0.5;
        ctx.strokeStyle = pal.lineSoft; ctx.beginPath(); ctx.moveTo(L, zy); ctx.lineTo(W - R, zy); ctx.stroke();
        ctx.save(); ctx.strokeStyle = pal.chart1; ctx.lineWidth = 1.65; ctx.beginPath();
        let st = false;
        for (let i = 0; i < n; i++) if (arr[i] != null) { const px = xOfIdx(i), py = yOsc(arr[i]); st ? ctx.lineTo(px, py) : (ctx.moveTo(px, py), st = true); }
        ctx.stroke(); ctx.restore();
        ctx.fillStyle = pal.dim; ctx.font = `10px ${pal.fontMono}`; ctx.textAlign = 'left';
        ctx.fillText(state.subOp === 'CCI' ? '均值偏离 CCI(14)' : 'ROC 周期动量', L + 4, subTop + 8);
      }
    }

    // 7. X 轴时间刻度
    const tickCnt = Math.min(6, n);
    ctx.fillStyle = pal.dim; ctx.font = `10px ${pal.fontMono}`; ctx.textBaseline = 'bottom';
    for (let k = 0; k < tickCnt; k++) {
      const idx = Math.round((k / Math.max(1, tickCnt - 1)) * (n - 1));
      ctx.textAlign = k === 0 ? 'left' : (k === tickCnt - 1 ? 'right' : 'center');
      const lbl = model.freq === 'MONTHLY' ? model.dates[idx].slice(0, 7) : model.dates[idx].slice(0, 10);
      ctx.fillText(lbl, xOfIdx(idx), H - 4);
    }

    // 8. 十字准星高亮
    if (hoverIdx >= 0 && hoverIdx < n) {
      const hx = Math.round(xOfIdx(hoverIdx)) + 0.5, hy = Math.round(yMain(model.values[hoverIdx])) + 0.5;
      ctx.save(); ctx.strokeStyle = pal.fgStrong; ctx.globalAlpha = 0.45; ctx.setLineDash([3, 3]);
      ctx.beginPath(); ctx.moveTo(hx, T); ctx.lineTo(hx, H - B); ctx.moveTo(L, hy); ctx.lineTo(W - R, hy); ctx.stroke();
      ctx.setLineDash([]); ctx.globalAlpha = 1; ctx.fillStyle = pal.card; ctx.strokeStyle = pal.chart1; ctx.lineWidth = 2;
      ctx.beginPath(); ctx.arc(hx, hy, 4.2, 0, Math.PI * 2); ctx.fill(); ctx.stroke();
      ctx.restore();
    }
  };

  const handleMove = (ev) => {
    if (!model || !model.values.length || !canvas) return;
    const r = canvas.getBoundingClientRect();
    const mx = ev.clientX - r.left, my = ev.clientY - r.top;
    const L = 52, R = 64, iw = Math.max(40, r.width - L - R), n = model.values.length;
    const ratio = Math.max(0, Math.min(1, (mx - L) / iw));
    let idx = Math.round(ratio * (n - 1));
    if (model.benchCurve && model.freq !== 'DAILY') {
      const dayArr = model.availDates.map(toDay);
      const minDay = Math.min(dayArr[0], model.benchCurve.pts[0][0]);
      const maxDay = Math.max(dayArr[n - 1], model.benchCurve.pts[model.benchCurve.pts.length - 1][0]);
      const targetDay = minDay + ratio * Math.max(1, maxDay - minDay);
      let best = 0;
      for (let i = 0; i < n; i++) if (dayArr[i] <= targetDay + 8) best = i;
      idx = best;
    }
    if (idx !== hoverIdx) { hoverIdx = idx; draw(); emitReadout(idx); }
    if (tipEl) {
      const v = model.values[idx], prev = idx > 0 ? model.values[idx - 1] : null, u = esc(model.unit);
      const bObs = model.benchAtObs?.[idx] || null;
      const hitEv = state.showInflect ? model.inflect.find((e) => Math.abs(e.localIdx - idx) <= (model.freq === 'DAILY' ? 8 : 1)) : null;
      let html = `<div class="dx-mtip-hd"><b>报告期 ${esc(model.dates[idx])}</b><span>可用日 ${esc(model.availDates[idx])}</span></div>`;
      html += `<div>数值：<b>${num(v, Math.abs(v) >= 1000 ? 1 : 2)}${u}</b>${prev != null ? ` · 较前值 <b>${sgn(v - prev, 2)}${u}</b>` : ''}</div>`;
      if (bObs?.close != null && model.benchObj) {
        html += `<div>叠加${esc(model.benchObj.name)}：<b>${num(bObs.close, 2)}</b>（无前视阶梯对齐）</div>`;
      }
      if (hitEv) {
        const f3 = hitEv.fwd3mPct != null ? `${sgn(hitEv.fwd3mPct, 1)}%` : '待走完';
        const f6 = hitEv.fwd6mPct != null ? `${sgn(hitEv.fwd6mPct, 1)}%` : '待走完';
        html += `<div class="dx-mtip-inf"><b>✦ ${esc(hitEv.kind)}</b>（可用日 ${esc(hitEv.availDate)}）`
          + `${hitEv.benchClose != null ? `<br>当日${esc(hitEv.benchName)} <b>${num(hitEv.benchClose, 1)}</b> ｜ 后3M <b>${f3}</b> ｜ 后6M <b>${f6}</b>` : ''}</div>`;
      }
      tipEl.innerHTML = html;
      tipEl.style.display = 'block';
      const tw = tipEl.offsetWidth || 236, th = tipEl.offsetHeight || 86;
      const left = (mx + 16 + tw > r.width - 8) ? Math.max(8, mx - tw - 14) : (mx + 14);
      const top = (my + 14 + th > r.height - 8) ? Math.max(8, my - th - 12) : Math.max(8, my + 12);
      tipEl.style.left = `${left}px`; tipEl.style.top = `${top}px`;
    }
  };

  const handleLeave = () => {
    hoverIdx = -1;
    if (tipEl) tipEl.style.display = 'none';
    draw();
    emitReadout(-1);
  };

  canvas?.addEventListener('mousemove', handleMove);
  canvas?.addEventListener('mouseleave', handleLeave);
  const offTheme = bindMacroTheme(() => draw());
  const ro = typeof ResizeObserver !== 'undefined' ? new ResizeObserver(() => draw()) : null;
  ro?.observe(stageEl);

  return {
    update(patch) {
      Object.assign(state, patch);
      computeModel();
      hoverIdx = -1;
      draw();
      emitReadout(-1);
    },
    getState() { return { ...state }; },
    destroy() {
      destroyed = true;
      offTheme();
      ro?.disconnect();
      canvas?.removeEventListener('mousemove', handleMove);
      canvas?.removeEventListener('mouseleave', handleLeave);
    },
  };
}
