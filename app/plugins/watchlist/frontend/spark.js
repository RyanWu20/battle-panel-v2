// 自选池火花图绘制、列表 20 日迷你趋势线与首屏优先分批拉取（复用 /web/shared/svg.js）
import { sparkPath, extentOf, intradayPath } from '/web/shared/svg.js';
import { EOD_TTL, EMPTY_RETRY_TTL, FAIL_RETRY_TTL, LIVE_TTL, SECTOR_TTL, MOD, silentGet, signCls } from './css.js';

export const fresh = (rec, ttl) => !!rec && (Date.now() - rec.at) < ttl;
export const freshEod = (rec) => {
  if (!rec) return false;
  if (rec.failed) return fresh(rec, FAIL_RETRY_TTL);
  if (rec.empty) return fresh(rec, EMPTY_RETRY_TTL);
  return fresh(rec, EOD_TTL);
};
const MAIN_H = 64, SUB_H = 22, LIST_W = 88, LIST_H = 24, FIRST_BATCH = 16, NEXT_BATCH = 22;
const fmtVal = (v, u) => (v == null || !isFinite(Number(v)) ? '—' : ((Number(v) > 0 ? '+' : '') + Number(v).toFixed(2) + u));
const svgRect = (x, y, w, h, cls) => '<rect x="' + x.toFixed(2) + '" y="' + y.toFixed(2) + '" width="' + w.toFixed(2) + '" height="' + h.toFixed(2) + '" class="' + cls + '"/>';
const emptySvg = (y, txt = '—') => '<text x="50" y="' + y + '" text-anchor="middle" class="wl-empty">' + txt + '</text>';
const alignedLinePath = (arr, lo, hi, h, n, w = 100) => {
  const rg = (hi - lo) || 1, step = n > 0 ? w / n : w;
  let d = '', first = true;
  for (let i = 0; i < n; i += 1) {
    const v = arr && arr[i];
    if (v == null || !Number.isFinite(Number(v))) continue;
    d += (first ? 'M' : ' L') + ((i + 0.5) * step).toFixed(2) + ' ' + ((1 - (Number(v) - lo) / rg) * h).toFixed(2);
    first = false;
  }
  return d;
};

export function createSparkHydrator({ S, api, groupItems }) {
  const sectorCodesOf = (level) => groupItems().filter((x) => x.kind === 'sector' && (x.level || 'L2') === level).map((x) => x.code);
  const svgEls = (code) => {
    const el = S.els.get(code);
    return el ? { el, box: el.querySelector('.wl-chart-box'), main: el.querySelector('.wl-main'), sub: el.querySelector('.wl-sub'), listSpark: el.querySelector('.wl-list-spark') } : null;
  };
  const setSvg = (n, mainHtml, subHtml = '') => {
    if (n.box) n.box.classList.remove('is-pending');
    if (n.main) n.main.innerHTML = mainHtml;
    if (n.sub) n.sub.innerHTML = subHtml;
  };

  const runQueue = (items, isValid, work, skipFn) => {
    let i = 0, running = 0;
    const next = () => {
      if (!isValid() || (i >= items.length && running === 0)) return;
      while (running < 8 && i < items.length) {
        const item = items[i++];
        if (skipFn && skipFn(item)) continue;
        running += 1;
        work(item).finally(() => { running -= 1; next(); });
      }
    };
    next();
  };

  const paintStockEod = (code) => {
    const n = svgEls(code), s = S.eod.get(code);
    if (!n || !s) return;
    if (s.failed) {
      if (n.main) setSvg(n, emptySvg(36, '加载失败'));
      if (n.listSpark) n.listSpark.innerHTML = '<text x="44" y="15" text-anchor="middle" class="wl-lsp-err" data-act="retry-spark">重试</text>';
      return;
    }
    if (n.main) setSvg(n, (s.empty || !s.mainHtml) ? emptySvg(36) : s.mainHtml, (s.empty || !s.mainHtml) ? '' : (s.subHtml || ''));
    if (n.listSpark) n.listSpark.innerHTML = (s.empty || !s.listHtml) ? '<text x="44" y="15" text-anchor="middle" class="wl-empty">—</text>' : s.listHtml;
  };

  const paintStockLive = (code) => {
    const n = svgEls(code), rec = S.live.get(code);
    if (!n) return;
    if (n.listSpark && S.eod.has(code)) paintStockEod(code);
    if (!n.main) return;
    if (!rec || !rec.ok || !(rec.points && rec.points.length)) return setSvg(n, emptySvg(36));
    const pts = rec.points, rawExt = extentOf([pts.map((p) => p.close).filter((v) => v != null), pts.map((p) => p.avg).filter((v) => v != null)], 0.08, 0.01);
    const ext = rawExt ? { lo: rawExt.lo, hi: rawExt.hi + (rawExt.hi - rawExt.lo) * 0.12 } : null;
    const vols = pts.map((p) => Number(p.volume) || 0), vmax = Math.max(1, ...vols), len = pts.length, bw = len > 1 ? 100 / len : 100;
    const bars = vols.map((v, i) => {
      const vh = (v / vmax) * (SUB_H - 2), curC = Number(pts[i].close), prevC = i > 0 ? Number(pts[i - 1].close) : Number(rec.prev_close ?? curC);
      return svgRect((i / len) * 100, SUB_H - vh, Math.max(0.3, bw * 0.7), vh, 'wl-live-vol' + ((Number.isFinite(curC) && Number.isFinite(prevC)) ? (curC >= prevC ? ' is-up' : ' is-dn') : ''));
    }).join('');
    setSvg(n, ext ? '<path class="wl-live-px" d="' + intradayPath(pts, 'close', ext.lo, ext.hi, MAIN_H) + '"/><path class="wl-live-avg" d="' + intradayPath(pts, 'avg', ext.lo, ext.hi, MAIN_H) + '"/>' : emptySvg(36), bars);
  };

  const setKvs = (el, a, b) => { const kvs = el.querySelectorAll('.wl-kv2'); if (kvs[0]) kvs[0].innerHTML = a; if (kvs[1]) kvs[1].innerHTML = b; };
  const paintSectorEod = (code) => {
    const n = svgEls(code);
    if (!n) return;
    const lvl = n.el.dataset.level || 'L2', bucket = S.secEod.get('L:' + lvl + ':' + sectorCodesOf(lvl).slice().sort().join(','));
    const s = bucket && bucket.map && bucket.map[code];
    if (!s) return;
    const cl = s.close || {}, am = s.amv || {};
    setSvg(n, '<path class="wl-close" d="' + (cl.c || '') + '"/><path class="wl-yl" d="' + (cl.yl || '') + '"/><path class="wl-wh" d="' + (cl.wh || '') + '"/>', '<path class="wl-amv2" d="' + (am.a || '') + '"/><path class="wl-ma10" d="' + (am.ma || '') + '"/>');
    setKvs(n.el, '涨幅 <b class="' + signCls(s.real_pct) + '">' + fmtVal(s.real_pct, '%') + '</b><span class="wl-sep">·</span>主力 <b class="' + signCls(s.main_net) + '">' + fmtVal(s.main_net, '亿') + '</b>',
      'AMV <b class="' + signCls(s.amv_pct) + '">' + fmtVal(s.amv_pct, '%') + '</b><span class="wl-sep">·</span>权重 <b class="' + signCls(s.w_delta) + '">' + fmtVal(s.w_delta, 'pp') + '</b>');
  };

  const paintSectorLive = (code) => {
    const n = svgEls(code);
    if (!n) return;
    const rec = S.secLive.get(code);
    if (!rec || !rec.ok || !(rec.points && rec.points.length)) { setSvg(n, emptySvg(24, '—（无当日轨迹）')); setKvs(n.el, '涨幅 <b>—</b>', 'AMV <b>—</b>'); return; }
    const pts = rec.points, avg = [];
    let acc = 0, cnt = 0;
    for (const p of pts) { if (p.amv_pct != null) { acc += Number(p.amv_pct); cnt += 1; } avg.push(cnt ? acc / cnt : null); }
    const ext = extentOf([pts.map((p) => p.amv_pct).filter((v) => v != null), avg.filter((v) => v != null)], 0.08, 0.05);
    setSvg(n, ext ? '<path class="wl-live-px" d="' + intradayPath(pts, 'amv_pct', ext.lo, ext.hi, 40) + '"/><path class="wl-live-avg" d="' + intradayPath(avg.map((v) => ({ amv_pct: v })), 'amv_pct', ext.lo, ext.hi, 40) + '"/>' : emptySvg(24, '—（无当日轨迹）'));
    const last = pts[pts.length - 1] || {};
    setKvs(n.el, '涨幅 <b class="' + signCls(last.change_pct) + '">' + fmtVal(last.change_pct, '%') + '</b>', 'AMV <b class="' + signCls(last.amv_pct) + '">' + fmtVal(last.amv_pct, '%') + '</b>');
  };

  const buildListSparkHtml = (C, YL) => {
    const subC = C.slice(-20).filter((v) => v != null && Number.isFinite(Number(v)));
    if (subC.length < 2) return '';
    const subY = Array.isArray(YL) ? YL.slice(-20) : [];
    const ext = extentOf([C.slice(-20), subY.filter((v) => v != null)], 0.1, 0.01);
    if (!ext) return '';
    const dir = Number(subC[subC.length - 1]) >= Number(subC[0]) ? 'up' : 'down';
    const n20 = C.slice(-20).length;
    const yPath = subY.some((v) => v != null) ? '<path class="wl-lsp-yl" d="' + alignedLinePath(subY, ext.lo, ext.hi, LIST_H, n20, LIST_W) + '"/>' : '';
    return yPath + '<path class="wl-lsp-c ' + dir + '" d="' + alignedLinePath(C.slice(-20), ext.lo, ext.hi, LIST_H, n20, LIST_W) + '"/>';
  };

  const buildEodRec = (s) => {
    const rec = { at: Date.now(), empty: true };
    if (!s || !Array.isArray(s.c) || s.c.length < 2) return rec;
    const C = s.c, n = C.length, O = Array.isArray(s.o) && s.o.length === n ? s.o : null, H = Array.isArray(s.h) && s.h.length === n ? s.h : null, L = Array.isArray(s.l) && s.l.length === n ? s.l : null;
    const V = Array.isArray(s.v) && s.v.length === n ? s.v : [], YL = s.y || s.yl || [], WH = s.w || s.wh || [];
    const priceGroups = O && H && L ? [O, H, L, C] : [C];
    const rawExt = extentOf(priceGroups, 0.06, 0.01);
    if (!rawExt) return rec;
    const lo = rawExt.lo, hi = rawExt.hi + (rawExt.hi - rawExt.lo) * 0.18, rg = (hi - lo) || 1, yOf = (val) => (1 - (Number(val) - lo) / rg) * MAIN_H;
    const step = 100 / n, bw = Math.max(0.6, step * 0.66), dirs = new Array(n).fill(true);
    let mainHtml = '', subHtml = '';
    if (O && H && L) {
      let candles = '';
      for (let i = 0; i < n; i += 1) {
        const c = Number(C[i]);
        if (!Number.isFinite(c)) continue;
        const o = Number.isFinite(Number(O[i])) ? Number(O[i]) : c, h = Number.isFinite(Number(H[i])) ? Number(H[i]) : Math.max(o, c), l = Number.isFinite(Number(L[i])) ? Number(L[i]) : Math.min(o, c);
        const prevC = i > 0 && Number.isFinite(Number(C[i - 1])) ? Number(C[i - 1]) : o;
        dirs[i] = c > o || (c === o && c >= prevC);
        const cls = dirs[i] ? 'is-up' : 'is-dn', cx = (i + 0.5) * step, yO = yOf(o), yC = yOf(c);
        candles += '<line x1="' + cx.toFixed(2) + '" y1="' + yOf(h).toFixed(2) + '" x2="' + cx.toFixed(2) + '" y2="' + yOf(l).toFixed(2) + '" class="wl-wick ' + cls + '"/>' + svgRect(cx - bw / 2, Math.min(yO, yC), bw, Math.max(0.7, Math.abs(yO - yC)), 'wl-body ' + cls);
      }
      mainHtml = candles + '<path class="wl-yl" d="' + alignedLinePath(YL, lo, hi, MAIN_H, n) + '"/><path class="wl-wh" d="' + alignedLinePath(WH, lo, hi, MAIN_H, n) + '"/>';
    } else {
      for (let i = 0; i < n; i += 1) dirs[i] = !Number.isFinite(Number(C[i])) || !Number.isFinite(Number(C[i > 0 ? i - 1 : i])) || Number(C[i]) >= Number(C[i > 0 ? i - 1 : i]);
      mainHtml = '<path class="wl-close" d="' + sparkPath(C, lo, hi, MAIN_H) + '"/><path class="wl-yl" d="' + sparkPath(YL, lo, hi, MAIN_H) + '"/><path class="wl-wh" d="' + sparkPath(WH, lo, hi, MAIN_H) + '"/>';
    }
    const vmax = V.reduce((m, v) => (Number.isFinite(Number(v)) && Number(v) > m ? Number(v) : m), 0);
    if (vmax > 0) for (let i = 0; i < n; i += 1) {
      const vv = Number(V[i]);
      if (Number.isFinite(vv) && vv > 0) { const vh = Math.max(0.5, (vv / vmax) * (SUB_H - 2)); subHtml += svgRect((i + 0.5) * step - bw / 2, SUB_H - vh, bw, vh, 'wl-vol ' + (dirs[i] ? 'is-up' : 'is-dn')); }
    }
    return { at: Date.now(), empty: false, date: s.t, mainHtml, subHtml, listHtml: buildListSparkHtml(C, YL) };
  };

  const safeGet = (url) => silentGet(api, url).catch(() => null);
  const loadStockEod = async (code) => {
    if (MOD.eodInflight.has(code)) return MOD.eodInflight.get(code);
    const p = (async () => {
      const k = await safeGet('/api/kline/' + encodeURIComponent(code) + '?period=d&limit=160');
      if (!k || !Array.isArray(k.bars)) {
        const failRec = { at: Date.now(), failed: true };
        S.eod.set(code, failRec);
        return failRec;
      }
      const bars = k.bars.length >= 2 ? k.bars.slice(-45) : null;
      const rec = bars
        ? buildEodRec({ t: bars[bars.length - 1].t, o: bars.map((b) => b.o), h: bars.map((b) => b.h), l: bars.map((b) => b.l), c: bars.map((b) => b.c), v: bars.map((b) => b.v), y: bars.map((b) => b.yellow), w: bars.map((b) => b.white) })
        : { at: Date.now(), empty: true };
      S.eod.set(code, rec);
      return rec;
    })().finally(() => MOD.eodInflight.delete(code));
    MOD.eodInflight.set(code, p);
    return p;
  };
  const loadStockSparks = async (codes) => {
    const uniq = [...new Set(codes.filter(Boolean))];
    if (!uniq.length) return { recs: new Map(), missing: [] };
    const r = await safeGet('/api/p/kline/sparks?codes=' + encodeURIComponent(uniq.join(',')) + '&tail=45&limit=160&ohlcv=1');
    if (!r || !r.items || typeof r.items !== 'object') return null;
    const recs = new Map(), missing = [];
    for (const c of uniq) {
      if (Object.prototype.hasOwnProperty.call(r.items, c) && r.items[c]) recs.set(c, buildEodRec(r.items[c]));
      else missing.push(c);
    }
    return { recs, missing };
  };
  const loadStockLive = async (code) => {
    const k = await safeGet('/api/intraday/' + encodeURIComponent(code)), at = Date.now();
    const rec = (k && Array.isArray(k.points) && k.points.length) ? { at, ok: true, points: k.points, date: k.date, prev_close: k.prev_close } : { at, ok: false };
    S.live.set(code, rec); return rec;
  };
  const loadSectorEod = async (level, codes) => {
    const map = (await safeGet('/api/p/sector/card?level=' + encodeURIComponent(level) + '&days=60&win=5&codes=' + encodeURIComponent(codes.join(',')))) || {};
    S.secEod.set('L:' + level + ':' + codes.slice().sort().join(','), { at: Date.now(), map });
  };
  const loadSectorLive = async (codes) => {
    const map = ((await safeGet('/api/p/sector/intraday?codes=' + encodeURIComponent(codes.join(',')))) || {}).codes || {}, at = Date.now();
    for (const code of codes) { const v = map[code]; S.secLive.set(code, (v && Array.isArray(v.points) && v.points.length) ? { at, ok: true, points: v.points } : { at, ok: false }); }
    S.secLive.set('S:' + codes.slice().sort().join(','), { at, map });
  };

  const hydrateLiveStocks = (stocks) => {
    const seq = ++S.liveSeq;
    stocks.forEach((it) => { if (fresh(S.live.get(it.code), LIVE_TTL)) paintStockLive(it.code); });
    runQueue(stocks.filter((x) => !fresh(S.live.get(x.code), LIVE_TTL)).map((x) => x.code), () => S.alive && seq === S.liveSeq, (code) => loadStockLive(code).then(() => { if (S.alive && seq === S.liveSeq) paintStockLive(code); }), (code) => fresh(S.live.get(code), LIVE_TTL));
  };
  const hydrateEodOneByOne = (todo, _seq) => runQueue(todo, () => S.alive, (it) => loadStockEod(it.code).then(() => { if (S.alive) paintStockEod(it.code); }), (it) => freshEod(S.eod.get(it.code)));
  const hydrateEodStocks = (stocks) => {
    const seq = ++S.eodSeq;
    stocks.forEach((it) => { if (freshEod(S.eod.get(it.code))) paintStockEod(it.code); });
    const todo = stocks.filter((it) => !freshEod(S.eod.get(it.code)));
    if (!todo.length) return;
    const batches = [todo.slice(0, FIRST_BATCH)];
    for (let i = FIRST_BATCH; i < todo.length; i += NEXT_BATCH) batches.push(todo.slice(i, i + NEXT_BATCH));
    (async () => {
      for (const rawChunk of batches) {
        if (!S.alive) return;
        const chunk = rawChunk.filter((it) => !freshEod(S.eod.get(it.code)));
        if (!chunk.length) {
          rawChunk.forEach((it) => { if (S.alive && S.eod.has(it.code)) paintStockEod(it.code); });
          continue;
        }
        const out = await loadStockSparks(chunk.map((it) => it.code)).catch(() => null);
        if (!out) {
          hydrateEodOneByOne(chunk, seq);
          continue;
        }
        for (const [code, rec] of out.recs.entries()) {
          S.eod.set(code, rec);
          if (S.alive) paintStockEod(code);
        }
        if (out.missing.length) {
          const missSet = new Set(out.missing);
          hydrateEodOneByOne(chunk.filter((it) => missSet.has(it.code)), seq);
        }
      }
    })();
  };

  const hydrate = (visibleOverride) => {
    if (!S.alive) return;
    const items = Array.isArray(visibleOverride) ? visibleOverride : groupItems();
    const live = S.mode === 'live' && S.view === 'card';
    for (const it of items) (it.kind === 'sector' ? (live ? paintSectorLive : paintSectorEod) : (live ? paintStockLive : paintStockEod))(it.code);
    if (!items.length) return;
    const stocks = items.filter((x) => x.kind === 'stock'), sectors = S.view === 'card' ? items.filter((x) => x.kind === 'sector') : [];
    if (live) {
      if (stocks.length) hydrateLiveStocks(stocks);
      const codes = sectors.map((x) => x.code);
      if (codes.length && !fresh(S.secLive.get('S:' + codes.slice().sort().join(',')), LIVE_TTL)) loadSectorLive(codes).then(() => { if (S.alive) codes.forEach(paintSectorLive); });
      return;
    }
    if (stocks.length) hydrateEodStocks(stocks);
    if (!sectors.length) return;
    const byLevel = new Map();
    for (const it of sectors) { const l = it.level || 'L2'; (byLevel.get(l) || byLevel.set(l, []).get(l)).push(it.code); }
    byLevel.forEach((codes, lvl) => { if (!fresh(S.secEod.get('L:' + lvl + ':' + codes.slice().sort().join(',')), SECTOR_TTL)) loadSectorEod(lvl, codes).then(() => { if (S.alive) codes.forEach(paintSectorEod); }); });
  };
  return { hydrate };
}
