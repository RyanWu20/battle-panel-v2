/** K线 v2 自适应骨架与结构锚点共享纯数学算子（NECK 因果孤立长影线降权、分型极值、均线与涨跌停口径，纯 ESM，零 DOM，零裸色值）。 */

export const clamp = (v, lo, hi) => Math.max(lo, Math.min(hi, v));
export const fin = (v) => (v != null && v !== '' && Number.isFinite(Number(v)) ? Number(v) : null);
export const roundN = (v, d) => {
  const x = Number(v), p = 10 ** d;
  const r = (Math.floor(Math.abs(x) * p + 0.5 + 1e-12) / p) * (x < 0 ? -1 : 1);
  return r === 0 ? 0 : r;
};
export const fmtPx = (v, d) => roundN(v, d).toFixed(d);
export const numSort = (a, b) => a - b;

export function limitPctOf(code) {
  const d = String(code || '').replace(/\D/g, '');
  return /^(30|68)/.test(d) ? 0.20 : (/^(4|8|92)/.test(d) ? 0.30 : 0.10);
}

export function luThrOf(code) {
  const d = String(code || '').replace(/\D/g, '');
  return /^(30|68)/.test(d) ? 0.193 : (/^(4|8|92)/.test(d) ? 0.293 : 0.095);
}

export function isEtfLike(code) {
  const m = /^(\d{6})\.(SH|SZ)$/i.exec(String(code || '').trim());
  return !!m && (m[2].toUpperCase() === 'SH' ? /^5/.test(m[1]) : /^(15|16|18)/.test(m[1]));
}

export function quantileSorted(sv, q) {
  const m = sv.length;
  if (m <= 1) return m === 1 ? sv[0] : 0;
  const pos = clamp(q * (m - 1), 0, m - 1), lo = Math.floor(pos), hi = Math.min(m - 1, lo + 1), f = pos - lo;
  return sv[lo] * (1 - f) + sv[hi] * f;
}

export function calcMaArr(cs, period) {
  const n = cs.length, p = Math.max(1, Math.floor(period)), out = new Array(n).fill(null);
  let s = 0;
  for (let i = 0; i < n; i += 1) { s += cs[i]; if (i >= p) s -= cs[i - p]; if (i >= p - 1) out[i] = s / p; }
  return out;
}

export function calcValidBarsMa(bars, period) {
  const n = bars.length, p = Math.max(1, Math.floor(period)), out = new Array(n).fill(null), ring = [];
  let sum = 0;
  for (let i = 0; i < n; i += 1) {
    const b = bars[i];
    if (!b || b.ok === false || !(b.c > 0)) continue;
    ring.push(b.c); sum += b.c;
    if (ring.length > p) sum -= ring.shift();
    if (ring.length === p) out[i] = sum / p;
  }
  return out;
}

export function dedupColinear(rows, pairs) {
  if (rows.length < 2) return;
  for (const [fk, mk, margin] of pairs) {
    const iFk = rows.findIndex((r) => r.key === fk), iMk = rows.findIndex((r) => r.key === mk);
    if (iFk >= 0 && iFk < iMk && (rows[iFk].rawScore - rows[iMk].rawScore) < margin) {
      rows.splice(iMk, 0, rows.splice(iFk, 1)[0]);
    }
  }
}

export function selectBalancedRailWins(eWins, cap = 5) {
  if (eWins.length <= cap) return eWins.slice();
  let tail = eWins.slice(-cap);
  const hasSup = tail.some((e) => e[2] === 'sup'), hasRes = tail.some((e) => e[2] === 'res');
  if (!hasSup || !hasRes) {
    const want = !hasSup ? 'sup' : 'res', head = eWins.slice(0, -cap);
    for (let k = head.length - 1; k >= 0; k -= 1) {
      if (head[k][2] === want) { tail = [head[k], ...tail.slice(1)].sort((a, b) => a[0] - b[0]); break; }
    }
  }
  return tail;
}

export function distinctPivots(vals, top, gap = 5) {
  const m = vals.length, cands = [];
  for (let j = 1; j < m - 1; j += 1) {
    const loJ = Math.max(0, j - 2), hiJ = Math.min(m - 1, j + 2), v = vals[j];
    let allOk = true, anyStrict = false;
    for (let q = loJ; q <= hiJ; q += 1) {
      if (top ? (v < vals[q]) : (v > vals[q])) { allOk = false; break; }
      if (top ? (v > vals[q]) : (v < vals[q])) anyStrict = true;
    }
    if (allOk && anyStrict) cands.push([j, v]);
  }
  cands.sort((a, b) => (a[1] !== b[1] ? (top ? b[1] - a[1] : a[1] - b[1]) : (a[0] - b[0])));
  const picked = [];
  for (const [j, v] of cands) if (picked.every(([pj]) => Math.abs(j - pj) >= gap)) picked.push([j, v]);
  return picked;
}

export function calcNecklineAnchors(os, hs, ls, cs, atr, oks = null) {
  const n = cs.length, hNeck = hs.slice(), lNeck = ls.slice();
  if (n < 3) return { hNeck, lNeck };
  let t = n - 1;
  if (oks) { while (t >= 0 && !oks[t]) t -= 1; }
  if (t < 2) return { hNeck, lNeck };
  const bHi = new Array(n), bLo = new Array(n);
  for (let i = 0; i < n; i += 1) { bHi[i] = Math.max(os[i], cs[i]); bLo[i] = Math.min(os[i], cs[i]); }
  for (let k = 0; k <= t - 2; k += 1) {
    if (oks && !oks[k]) continue;
    const bhiK = bHi[k], bloK = bLo[k], bodyK = bhiK - bloK;
    const upW = hs[k] - bhiK, dnW = bloK - ls[k], ak = atr[k], thrW = Math.max(1.0 * bodyK, 0.45 * ak);
    const j0 = Math.max(0, k - 2), j1 = Math.min(t, k + 2);
    if (upW > thrW) {
      let isoUp = true, nb = 0;
      for (let j = j0; j <= j1; j += 1) {
        if (j === k || (oks && !oks[j])) continue;
        nb += 1;
        if (!(bHi[j] < bhiK + 0.35 * upW && hs[j] < hs[k] - 0.18 * ak)) { isoUp = false; break; }
      }
      if (isoUp && nb > 0) hNeck[k] = bhiK + 0.20 * upW;
    }
    if (dnW > thrW) {
      let isoDn = true, nb = 0;
      for (let j = j0; j <= j1; j += 1) {
        if (j === k || (oks && !oks[j])) continue;
        nb += 1;
        if (!(bLo[j] > bloK - 0.35 * dnW && ls[j] > ls[k] + 0.18 * ak)) { isoDn = false; break; }
      }
      if (isoDn && nb > 0) lNeck[k] = bloK - 0.20 * dnW;
    }
  }
  return { hNeck, lNeck };
}

export function calcBarsNeckline(bars, atr) {
  const n = bars.length, os = new Array(n), hs = new Array(n), ls = new Array(n), cs = new Array(n), oks = new Array(n);
  for (let i = 0; i < n; i += 1) {
    const b = bars[i] || {};
    os[i] = b.o || 0; hs[i] = b.h || 0; ls[i] = b.l || 0; cs[i] = b.c || 0; oks[i] = b.ok !== false;
  }
  return calcNecklineAnchors(os, hs, ls, cs, atr, oks);
}
