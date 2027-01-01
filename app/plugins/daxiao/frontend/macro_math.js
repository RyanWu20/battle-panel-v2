// 宏观单值技术图谱纯数学引擎（零 DOM、零网络，Node 与浏览器双端同构）
export const BLOCKED_OPERATORS = Object.freeze(['VOL', 'OBV', 'VWAP', 'CYQ', 'KDJ', 'ATR', 'DMI']);
const RAW_LOCKED_OPS = new Set(['RSI', 'BOLL', 'PERCENTILE', 'PCT10Y', 'CCI']);
const ALLOWED_OPS = new Set(['NONE', 'LINE', 'BOLL', 'PERCENTILE', 'PCT10Y', 'EMA', 'MACD', 'MACD_AGILE', 'MACD_CLASSIC', 'RSI', 'ROC', 'CCI']);

const isFin = (v) => v != null && Number.isFinite(Number(v));
const toEpochDay = (iso) => {
  const s = String(iso || '').slice(0, 10);
  if (!/^\d{4}-\d{2}-\d{2}$/.test(s)) return NaN;
  return Math.floor(Date.UTC(Number(s.slice(0, 4)), Number(s.slice(5, 7)) - 1, Number(s.slice(8, 10))) / 86400000);
};

export function detectMonotonicRaw(values) {
  const clean = (values || []).filter(isFin).map(Number);
  if (clean.length < 16) return false;
  const diffs = [];
  for (let i = 1; i < clean.length; i++) diffs.push(clean[i] - clean[i - 1]);
  const posR = diffs.filter((d) => d >= 0).length / diffs.length;
  const negR = diffs.filter((d) => d <= 0).length / diffs.length;
  if (Math.max(posR, negR) < 0.84) return false;
  const absSteps = diffs.map((d) => Math.abs(d)).filter((d) => d > 1e-12).sort((a, b) => a - b);
  if (!absSteps.length) return false;
  const medStep = absSteps[Math.floor(absSteps.length / 2)];
  return Math.abs(clean[clean.length - 1] - clean[0]) > Math.max(1e-9, medStep * clean.length * 0.35);
}

export function isOperatorAllowed(op, { mode = 'DEFAULT', isMonotonicRaw = false } = {}) {
  const key = String(op || '').trim().toUpperCase();
  if (!key || BLOCKED_OPERATORS.includes(key) || !ALLOWED_OPS.has(key)) return false;
  if (String(mode || '').toUpperCase() === 'RAW' && isMonotonicRaw && RAW_LOCKED_OPS.has(key)) return false;
  return true;
}

export function computeCalendarYoY(dates, rawValues, freq = 'MONTHLY', opts = {}) {
  const breakYms = Array.isArray(opts?.breakYms) ? opts.breakYms : [];
  const compBase = opts?.comparableBase && typeof opts.comparableBase === 'object' ? opts.comparableBase : null;
  const n = Math.min((dates || []).length, (rawValues || []).length);
  const clean = [];
  for (let i = 0; i < n; i++) {
    if (dates[i] && isFin(rawValues[i])) clean.push([String(dates[i]).slice(0, 10), Number(rawValues[i])]);
  }
  clean.sort((a, b) => (a[0] < b[0] ? -1 : a[0] > b[0] ? 1 : 0));
  const outDates = [], outVals = [], outRaw = [];
  if (freq === 'MONTHLY' || freq === 'QUARTERLY') {
    const byYm = new Map();
    for (const [d, v] of clean) byYm.set(d.slice(0, 7), v);
    for (const [d, v] of clean) {
      const yr = Number(d.slice(0, 4)), mm = d.slice(5, 7);
      if (!Number.isFinite(yr) || !mm) continue;
      const ym = d.slice(0, 7), prevYm = `${String(yr - 1).padStart(4, '0')}-${mm}`;
      const crossed = breakYms.some((b) => prevYm < b && b <= ym);
      const pv = crossed ? (compBase ? compBase[prevYm] : null) : byYm.get(prevYm);
      if (pv != null && pv > 0) {
        outDates.push(d); outVals.push((v / pv - 1.0) * 100.0); outRaw.push(v);
      }
    }
    return { dates: outDates, values: outVals, rawValues: outRaw };
  }
  const days = clean.map(([d]) => toEpochDay(d));
  for (let i = 0; i < clean.length; i++) {
    const target = days[i] - 365;
    let lo = 0, hi = i;
    while (lo < hi) {
      const mid = (lo + hi) >> 1;
      if (days[mid] <= target) lo = mid + 1; else hi = mid;
    }
    const pos = lo - 1;
    if (pos >= 0 && (target - days[pos]) <= 20 && clean[pos][1] > 0) {
      outDates.push(clean[i][0]);
      outVals.push((clean[i][1] / clean[pos][1] - 1.0) * 100.0);
      outRaw.push(clean[i][1]);
    }
  }
  return { dates: outDates, values: outVals, rawValues: outRaw };
}

export function buildModeView(seriesEntry, mode = 'DEFAULT') {
  const dates = seriesEntry?.dates || [], avail = seriesEntry?.avail_dates || dates;
  const vals = seriesEntry?.values || [], raws = seriesEntry?.raw_values || null;
  const freq = seriesEntry?.freq || 'MONTHLY';
  const availMap = new Map(dates.map((d, i) => [d, avail[i] || d]));
  const m = String(mode || 'DEFAULT').toUpperCase();

  if (m === 'RAW' && Array.isArray(raws) && raws.length === dates.length) {
    const isMono = Boolean(seriesEntry.lock_raw_osc || detectMonotonicRaw(raws));
    return {
      mode: 'RAW', label: '原值总量', unit: seriesEntry.raw_unit || seriesEntry.unit || '',
      dates: [...dates], availDates: dates.map((d) => availMap.get(d) || d),
      values: raws.map(Number), threshold: null, isMonotonicRaw: isMono,
    };
  }
  if (m === 'YOY' && Array.isArray(raws) && raws.length === dates.length) {
    const yoy = computeCalendarYoY(dates, raws, freq);
    if (yoy.dates.length >= 4) {
      return {
        mode: 'YOY', label: '同比%', unit: '%',
        dates: yoy.dates, availDates: yoy.dates.map((d) => availMap.get(d) || d),
        values: yoy.values, threshold: 0, isMonotonicRaw: false,
      };
    }
  }
  if (m === 'MOM') {
    const step = freq === 'DAILY' ? 20 : (freq === 'WEEKLY' ? 4 : 1);
    const md = [], ma = [], mv = [];
    for (let i = step; i < vals.length; i++) {
      if (isFin(vals[i]) && isFin(vals[i - step])) {
        md.push(dates[i]); ma.push(avail[i] || dates[i]); mv.push(Number(vals[i]) - Number(vals[i - step]));
      }
    }
    return {
      mode: 'MOM', label: freq === 'DAILY' ? '20D变化' : (freq === 'WEEKLY' ? '4W变化' : '环比差'),
      unit: seriesEntry?.unit || '', dates: md, availDates: ma, values: mv, threshold: 0, isMonotonicRaw: false,
    };
  }
  return {
    mode: 'DEFAULT', label: '标准平稳口径', unit: seriesEntry?.unit || '',
    dates: [...dates], availDates: [...avail], values: vals.map(Number),
    threshold: seriesEntry?.threshold ?? null, isMonotonicRaw: false,
  };
}

export function calcEMA(values, period) {
  const out = new Array(values.length).fill(null);
  const alpha = 2.0 / (period + 1.0);
  let prev = null;
  for (let i = 0; i < values.length; i++) {
    if (!isFin(values[i])) continue;
    const fv = Number(values[i]);
    prev = prev === null ? fv : (fv * alpha + prev * (1.0 - alpha));
    out[i] = prev;
  }
  return out;
}

export function classifyMacdState(hist, prevHist) {
  if (!isFin(hist)) return 'flat';
  const h = Number(hist), p = isFin(prevHist) ? Number(prevHist) : null;
  if (h >= 0) return (p === null || h >= p) ? 'up_exp' : 'up_con';
  return (p === null || h <= p) ? 'dn_exp' : 'dn_con';
}

export function defaultMacdParams(freq) {
  if (freq === 'QUARTERLY') return { agile: [4, 8, 3], classic: [6, 12, 4] };
  if (freq === 'DAILY' || freq === 'WEEKLY') return { agile: [12, 26, 9], classic: [6, 12, 4] };
  return { agile: [6, 12, 4], classic: [12, 26, 9] };
}

export function calcMACD(values, fast = 6, slow = 12, sig = 4) {
  const ef = calcEMA(values, fast), es = calcEMA(values, slow);
  const dif = values.map((_, i) => (ef[i] != null && es[i] != null ? ef[i] - es[i] : null));
  const dea = calcEMA(dif, sig);
  const hist = dif.map((d, i) => (d != null && dea[i] != null ? 2.0 * (d - dea[i]) : null));
  const states = hist.map((h, i) => classifyMacdState(h, i > 0 ? hist[i - 1] : null));
  return { dif, dea, hist, states, params: [fast, slow, sig] };
}

export function calcBOLL(values, period = 20, mult = 2.0) {
  const n = values.length, mid = new Array(n).fill(null), upper = new Array(n).fill(null), lower = new Array(n).fill(null);
  const buf = [];
  for (let i = 0; i < n; i++) {
    if (!isFin(values[i])) continue;
    buf.push(Number(values[i]));
    if (buf.length >= period) {
      const win = buf.slice(buf.length - period);
      const m = win.reduce((s, x) => s + x, 0) / period;
      const sd = Math.sqrt(win.reduce((s, x) => s + (x - m) * (x - m), 0) / period);
      mid[i] = m; upper[i] = m + mult * sd; lower[i] = m - mult * sd;
    }
  }
  return { mid, upper, lower, period, mult };
}

export function calcRSI(values, period = 14) {
  const out = new Array(values.length).fill(null);
  const ci = [];
  for (let i = 0; i < values.length; i++) if (isFin(values[i])) ci.push([i, Number(values[i])]);
  if (ci.length <= period) return out;
  const diffs = [];
  for (let k = 1; k < ci.length; k++) diffs.push(ci[k][1] - ci[k - 1][1]);
  let ag = 0, al = 0;
  for (let k = 0; k < period; k++) { ag += Math.max(0, diffs[k]); al += Math.max(0, -diffs[k]); }
  ag /= period; al /= period;
  out[ci[period][0]] = al === 0 ? 100.0 : (100.0 - 100.0 / (1.0 + ag / al));
  for (let k = period; k < diffs.length; k++) {
    ag = (ag * (period - 1) + Math.max(0, diffs[k])) / period;
    al = (al * (period - 1) + Math.max(0, -diffs[k])) / period;
    out[ci[k + 1][0]] = al === 0 ? 100.0 : (100.0 - 100.0 / (1.0 + ag / al));
  }
  return out;
}

export function calcROC(values, period = 6) {
  return values.map((v, i) => (i >= period && isFin(v) && isFin(values[i - period]) ? Number(v) - Number(values[i - period]) : null));
}

export function calcMeanDevCCI(values, period = 14) {
  const out = new Array(values.length).fill(null), buf = [];
  for (let i = 0; i < values.length; i++) {
    if (!isFin(values[i])) continue;
    buf.push(Number(values[i]));
    if (buf.length >= period) {
      const win = buf.slice(buf.length - period);
      const sma = win.reduce((s, x) => s + x, 0) / period;
      const mad = win.reduce((s, x) => s + Math.abs(x - sma), 0) / period;
      out[i] = mad > 1e-12 ? (win[win.length - 1] - sma) / (0.015 * mad) : 0;
    }
  }
  return out;
}

export function calcPercentileChannel(dates, values) {
  const n = values.length, p10 = new Array(n).fill(null), p25 = new Array(n).fill(null), p50 = new Array(n).fill(null), p75 = new Array(n).fill(null), p90 = new Array(n).fill(null);
  const days = dates.map(toEpochDay);
  const qAt = (sorted, q) => sorted[Math.min(sorted.length - 1, Math.max(0, Math.floor((sorted.length - 1) * q)))];
  for (let i = 0; i < n; i++) {
    if (!isFin(values[i])) continue;
    const cut = Number.isFinite(days[i]) ? days[i] - 3652 : -Infinity;
    const win = [];
    for (let j = i; j >= 0; j--) {
      if (Number.isFinite(days[j]) && days[j] < cut) break;
      if (isFin(values[j])) win.push(Number(values[j]));
    }
    if (win.length < 6) continue;
    win.sort((a, b) => a - b);
    p10[i] = qAt(win, 0.10); p25[i] = qAt(win, 0.25); p50[i] = qAt(win, 0.50); p75[i] = qAt(win, 0.75); p90[i] = qAt(win, 0.90);
  }
  return { p10, p25, p50, p75, p90 };
}

export function alignBenchmarkStepAfter(dates, availDates, values, bench) {
  const bDates = bench?.dates || [], bCloses = bench?.closes || [];
  if (!bDates.length || bDates.length !== bCloses.length) return null;
  const lowerBound = (target) => {
    let lo = 0, hi = bDates.length;
    while (lo < hi) { const mid = (lo + hi) >> 1; if (bDates[mid] < target) lo = mid + 1; else hi = mid; }
    return lo;
  };
  const atObs = availDates.map((ad) => {
    const t = String(ad || '').slice(0, 10);
    let idx = lowerBound(t);
    if (idx >= bDates.length) idx = bDates.length - 1;
    const baseClose = Number(bCloses[idx]);
    const idx3m = idx + 63 < bDates.length ? idx + 63 : null;
    const idx6m = idx + 126 < bDates.length ? idx + 126 : null;
    return {
      benchDate: bDates[idx],
      close: Number.isFinite(baseClose) ? baseClose : null,
      fwd3mPct: idx3m != null && baseClose > 0 ? (Number(bCloses[idx3m]) / baseClose - 1.0) * 100.0 : null,
      fwd6mPct: idx6m != null && baseClose > 0 ? (Number(bCloses[idx6m]) / baseClose - 1.0) * 100.0 : null,
    };
  });
  return { code: bench.code, name: bench.name, atObs };
}

export function extractInflectionEvents({ dates, availDates, values, boll, macd, benchAligned, freq = 'MONTHLY' }) {
  const n = values.length, events = [];
  if (n < 12) return events;
  const cooldown = freq === 'DAILY' ? 45 : (freq === 'WEEKLY' ? 10 : (freq === 'QUARTERLY' ? 2 : 3));
  let lastIdx = -999;
  for (let i = 2; i < n; i++) {
    if (i - lastIdx < cooldown || !isFin(values[i]) || !isFin(values[i - 1])) continue;
    const winStart = Math.max(0, i - (freq === 'DAILY' ? 500 : 48));
    const win = values.slice(winStart, i + 1).filter(isFin).map(Number);
    const rank = win.length >= 6 ? win.filter((x) => x <= values[i]).length / win.length : 0.5;
    const lowGc = macd?.dif?.[i] != null && macd?.dea?.[i] != null && macd?.dif?.[i - 1] != null && macd?.dea?.[i - 1] != null
      && macd.dif[i - 1] <= macd.dea[i - 1] && macd.dif[i] > macd.dea[i] && rank <= 0.45;
    const bollRec = boll?.lower?.[i] != null && boll?.lower?.[i - 1] != null
      && values[i - 1] < boll.lower[i - 1] && values[i] >= boll.lower[i];
    if (!lowGc && !bollRec) continue;
    lastIdx = i;
    const bHit = benchAligned?.atObs?.[i] || null;
    events.push({
      idx: i,
      reportDate: dates[i],
      availDate: availDates[i] || dates[i],
      value: Number(values[i]),
      kind: lowGc && bollRec ? '低位金叉+破轨收回' : (lowGc ? '低位MACD金叉' : '破BOLL下轨收回'),
      benchName: benchAligned?.name || '',
      benchClose: bHit?.close ?? null,
      fwd3mPct: bHit?.fwd3mPct ?? null,
      fwd6mPct: bHit?.fwd6mPct ?? null,
    });
  }
  return events.slice(-14);
}
