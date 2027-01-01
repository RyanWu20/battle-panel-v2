// 自选池样式表、常量、模块级缓存（MOD）与格式化/存储工具（严守 DESIGN.md：零裸色、字阶 >= 0.6875rem、单主强调色）
import { esc, fmtNum, pct, clsSign, code6, errText } from '/web/shared/format.js';
import { requestJson } from '/web/shared/http.js';

export { esc, code6, errText, pct };
export const ALL_STOCK_GID = '__all__';
export const silentGet = (api, path) => (api && api.base
  ? requestJson(path.startsWith('http') || path.startsWith('/api/') ? path : api.base + path, { headers: { Accept: 'application/json' } })
  : api.get(path));
export const num = (v, d) => fmtNum(v, d == null ? 2 : d, '—'), signCls = (v) => clsSign(v);
export const LS_MODE = 'wl_mode_v1', LS_VIEW = 'wl_view_v1', LS_FONT = 'wl_font_v1', STYLE_ID = 'watchlist-card-css';
export const EOD_TTL = 300000, EMPTY_RETRY_TTL = 20000, FAIL_RETRY_TTL = 10000, LIVE_TTL = 15000, SECTOR_TTL = 300000, PAYLOAD_CACHE_MS = 15000, LEVELS_CACHE_MS = 60000, HINTS_CACHE_MS = 300000, LONGPRESS_MS = 600;
export const MOD = { payload: { at: 0, data: null }, levels: { at: 0, data: null }, hints: { at: 0, disabled: false, map: {}, cards: {}, cleanCaps: {}, fetched: new Set(), asof: null }, eod: new Map(), eodInflight: new Map(), live: new Map(), secEod: new Map(), secLive: new Map() };
export const DOT_CLS = { '多': 'dot-up', '偏多': 'dot-lean', '偏空': 'dot-cool', '空': 'dot-down' };
export const LV_CN = { YELLOW: '黄线', WHITE: '白线', EK_OPEN: '动能K下沿', EK_CLOSE: '动能K上沿', N_LOW: 'N型低点', HWM: '保本高水位' };

export const fmtAmtYi = (v) => {
  const n = Number(v);
  if (v == null || !Number.isFinite(n) || n <= 0) return '—';
  if (n >= 1e8) return (n / 1e8 >= 100 ? (n / 1e8).toFixed(1) : (n / 1e8).toFixed(2)) + '亿';
  return n >= 1e4 ? Math.round(n / 1e4) + '万' : Math.round(n) + '';
};

export const relTime = (s) => {
  const m = /^(\d{4})-(\d{2})-(\d{2})(?:[ T](\d{2}):(\d{2})(?::(\d{2}))?)?/.exec(String(s || ''));
  if (!m) return s || '—';
  const y = +m[1], mo = +m[2] - 1, da = +m[3], now = new Date();
  if (m[4] == null) { const dd = Math.floor((new Date(now.getFullYear(), now.getMonth(), now.getDate()) - new Date(y, mo, da)) / 86400000); return dd <= 0 ? '今天' : dd === 1 ? '昨天' : dd < 30 ? dd + '天前' : s.slice(0, 10); }
  const d = Date.now() - new Date(y, mo, da, +m[4], +m[5], +(m[6] || 0)).getTime();
  if (!isFinite(d) || d < 0) return s;
  const min = Math.floor(d / 60000), hr = Math.floor(min / 60), day = Math.floor(hr / 24);
  return min < 1 ? '刚刚' : min < 60 ? min + '分钟前' : hr < 24 ? hr + '小时前' : day < 30 ? day + '天前' : s.slice(0, 10);
};

export const parseQuoteAsof = (s) => {
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(String(s || ''));
  if (!m) return { shortDate: '', daysAgo: 0 };
  const now = new Date(), today0 = new Date(now.getFullYear(), now.getMonth(), now.getDate());
  const d0 = new Date(+m[1], +m[2] - 1, +m[3]);
  const dd = Math.max(0, Math.floor((today0 - d0) / 86400000));
  return { shortDate: `${m[2]}-${m[3]}`, fullDate: `${m[1]}-${m[2]}-${m[3]}`, daysAgo: dd };
};

const lsGet = (k) => { try { return localStorage.getItem(k); } catch (e) { return null; } }, lsSet = (k) => (v) => { try { localStorage.setItem(k, v); } catch (e) {} };
export const readMode = () => (lsGet(LS_MODE) === 'live' ? 'live' : 'eod'), writeMode = (m) => lsSet(LS_MODE)(m);
export const readView = () => (lsGet(LS_VIEW) === 'card' ? 'card' : 'list'), writeView = (v) => lsSet(LS_VIEW)(v);
export const readFont = () => { const v = lsGet(LS_FONT); return (v === 'sm' || v === 'lg') ? v : 'md'; }, writeFont = (f) => lsSet(LS_FONT)((f === 'sm' || f === 'lg') ? f : 'md');

export const CSS = `
.wl-root,.wl-root[data-wl-font="md"]{display:flex;flex-direction:column;gap:8px;color:var(--fg);position:relative;container-type:inline-size;container-name:wlroot;--wl-fs-name:0.9rem;--wl-fs-px:0.95rem;--wl-fs-sub:0.72rem;--wl-fs-chip:0.6875rem}
.wl-root[data-wl-font="sm"]{--wl-fs-name:0.82rem;--wl-fs-px:0.88rem;--wl-fs-sub:0.6875rem;--wl-fs-chip:0.6875rem}
.wl-root[data-wl-font="lg"]{--wl-fs-name:1rem;--wl-fs-px:1.08rem;--wl-fs-sub:0.78rem;--wl-fs-chip:0.74rem}
.wl-loading{display:flex;flex-direction:column;align-items:center;justify-content:center;gap:14px;min-height:42vh;color:var(--dim);font-size:0.82rem;letter-spacing:.02em}
.wl-spin{width:24px;height:24px;border-radius:50%;border:2px solid var(--line);border-top-color:var(--accent);animation:wlSpin 760ms linear infinite}
@keyframes wlSpin{to{transform:rotate(360deg)}}
.wl-loading-txt,.wl-meta,.wl-hint-calm,.wl-mode-t,.wl-dsg.g-C,.wl-sr-cd,.wl-cd,.wl-sc-sec,.wl-sec-link,.wl-ord,.wl-grip,.wl-kv2,.wl-empty-hint,.wl-msg,.wl-font-lbl,.wl-sum-asof,.wl-amt-sub{color:var(--dim)}
.wl-meta,.wl-hint-calm,.wl-sr-cd,.wl-ord,.wl-grip,.wl-cd,.wl-font-lbl,.wl-sc-sec,.wl-sum-asof,.wl-amt-sub{font-size:0.72rem}
.wl-sr-cd,.wl-cd,.wl-ord,.wl-px-main,.wl-px-chg,.wl-sa-pct,.wl-sa-dt,.wl-amt-main,.wl-lv-top b,.wl-lv-pct,.wl-price,.wl-chg{font-variant-numeric:tabular-nums}
.wl-sr-cd,.wl-cd,.wl-ord{font-family:var(--font-mono)}
.wl-head{display:flex;align-items:center;gap:10px;flex-wrap:wrap;padding:6px 12px;min-height:40px;box-sizing:border-box;background:var(--card);border:1px solid var(--line-soft);border-radius:var(--radius-md)}
.wl-head-l{display:inline-flex;align-items:center;gap:10px;flex-wrap:wrap;min-width:0}
.wl-meta{display:inline-flex;align-items:center;gap:6px;flex-wrap:wrap;font-variant-numeric:tabular-nums}
.wl-asof-pill{display:inline-flex;align-items:center;gap:4px;padding:1px 8px;border-radius:var(--radius-pill);border:1px solid var(--line-soft);background:var(--card2);color:var(--dim);font-size:0.6875rem;line-height:1.45}
.wl-asof-pill.is-stale{background:var(--warn-bg);border-color:color-mix(in srgb,var(--warn) 45%,transparent);color:var(--warn-ink)}
.wl-asof-pill.is-live{background:var(--accent-bg);border-color:color-mix(in srgb,var(--accent) 42%,transparent);color:var(--accent-ink)}
.wl-gap{flex:1 1 auto}
.wl-search{position:relative;flex:0 0 auto;display:inline-flex;align-items:center}
.wl-search input{width:228px;height:28px;padding:0 26px 0 11px;border-radius:var(--radius-pill);border:1px solid var(--line);background:var(--card2);color:var(--fg);font:inherit;font-size:0.74rem;transition:border-color var(--fx-fast) var(--ease-standard),background var(--fx-fast) var(--ease-standard)}
.wl-search input:focus{outline:none;border-color:var(--accent);background:var(--card)}
.wl-search-x{position:absolute;right:6px;top:50%;transform:translateY(-50%);border:0;background:transparent;color:var(--dim);cursor:pointer;font-size:0.72rem;padding:2px 4px;line-height:1;border-radius:var(--radius-pill)}
.wl-search-x:hover{color:var(--fg-strong);background:var(--card3)}
.wl-search-x[hidden]{display:none}
.wl-drop{position:absolute;left:0;top:calc(100% + 5px);z-index:170;width:336px;max-height:320px;overflow:auto;background:var(--card);border:1px solid var(--line);border-radius:var(--radius-md);box-shadow:var(--shadow-pop);padding:4px}
.wl-drop[hidden]{display:none}
.wl-drop-hd{padding:4px 8px 5px;font-size:0.6875rem;color:var(--dim);border-bottom:1px solid var(--line-soft);margin-bottom:2px}
.wl-sr{display:flex;align-items:center;gap:8px;padding:5px 8px;border-radius:var(--radius-sm);cursor:pointer;font-size:0.76rem;color:var(--fg)}
.wl-sr:hover{background:color-mix(in srgb,var(--accent) 10%,var(--card2))}
.wl-sr-nm,.wl-nm,.wl-kv2{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.wl-sr-nm{flex:1}
.wl-sr-tag{font-size:0.6875rem;padding:0 6px;border-radius:var(--radius-sm);border:1px solid var(--line);color:var(--dim)}
.wl-sr-tag.is-sec{color:var(--accent-ink);border-color:color-mix(in srgb,var(--accent) 45%,transparent);background:var(--accent-bg)}
.wl-sr-tag.is-etf{color:var(--warn-ink);border-color:color-mix(in srgb,var(--warn) 45%,transparent);background:var(--warn-bg)}
.wl-sr-in{font-size:0.6875rem;color:var(--accent-ink);font-weight:600}
.wl-sr-empty{padding:8px;color:var(--dim);font-size:0.74rem;text-align:center}
.wl-bar{display:flex;align-items:center;justify-content:space-between;gap:8px 12px;flex-wrap:wrap;padding:1px 0}
.wl-groups,.wl-summary,.wl-hints{display:flex;align-items:center;gap:6px;flex-wrap:wrap}
.wl-hints{gap:4px}
.wl-mmdd-wrap{display:inline-flex;align-items:center;gap:5px;margin-left:auto;padding:2px 6px;border-radius:var(--radius-pill);background:color-mix(in srgb,var(--card2) 72%,transparent);border:1px solid var(--line-soft);min-width:0;max-width:100%}
.wl-mmdd-wrap[hidden]{display:none}
.wl-mmdd-lbl{font-size:0.6875rem;font-weight:600;padding:1px 6px;border-radius:var(--radius-pill);background:var(--accent-bg);color:var(--accent-ink);flex:0 0 auto}
.wl-mmdd{flex-wrap:nowrap;overflow-x:auto;scrollbar-width:none;max-width:min(480px,46vw);gap:4px}
.wl-mmdd .wl-group{flex:none;padding:2px 9px}
.wl-group{display:inline-flex;align-items:center;gap:5px;padding:3px 10px;border-radius:var(--radius-pill);border:1px solid var(--line);background:var(--card2);color:var(--fg);font-size:0.73rem;line-height:1.45;cursor:pointer;user-select:none;-webkit-user-select:none;transition:background var(--fx-fast) var(--ease-standard),border-color var(--fx-fast) var(--ease-standard),color var(--fx-fast) var(--ease-standard)}
.wl-group:hover{border-color:color-mix(in srgb,var(--accent) 55%,var(--line));color:var(--fg-strong)}
.wl-group.is-empty:not(.is-on){opacity:.58;border-style:dashed;color:var(--dim);background:transparent}
.wl-group.is-empty:hover{opacity:.92;background:var(--card2)}
.wl-group.is-on,.wl-view-btn.is-on,.wl-font-btn.is-on{background:var(--accent-bg);border-color:var(--accent);color:var(--accent-ink);font-weight:600}
.wl-group.is-drop{border-color:var(--accent);box-shadow:inset 0 0 0 2px var(--accent);opacity:1}
.wl-group.is-drag,.wl-list-tbl tr.wl-tr.is-drag,.wl-wc.is-drag{opacity:.45}
.wl-group .wl-gn{font-size:0.6875rem;color:var(--dim);font-variant-numeric:tabular-nums}
.wl-group.is-on .wl-gn{color:var(--accent-ink);opacity:.9}
.wl-gadd{display:inline-flex;align-items:center;justify-content:center;width:24px;height:24px;border-radius:var(--radius-pill);border:1px dashed var(--line);background:transparent;color:var(--dim);font-size:0.86rem;line-height:1;cursor:pointer;font-family:inherit}
.wl-gadd:hover{border-color:var(--accent);color:var(--accent-ink);background:var(--accent-bg)}
.wl-gsep{width:1px;height:15px;background:var(--line);margin:0 2px}
.wl-ginput{border:1px solid var(--accent);background:var(--card);color:var(--fg);font:inherit;font-size:0.73rem;border-radius:var(--radius-pill);padding:1px 8px;outline:none;min-width:74px}
.wl-summary{padding:1px 0}
.wl-summary[hidden]{display:none}
.wl-sum-pill{display:inline-flex;align-items:center;gap:5px;padding:2px 10px;border-radius:var(--radius-pill);border:1px solid var(--line-soft);background:var(--card2);color:var(--fg);font:inherit;font-size:0.72rem;line-height:1.45;cursor:pointer;user-select:none;transition:background var(--fx-fast) var(--ease-standard),border-color var(--fx-fast) var(--ease-standard),color var(--fx-fast) var(--ease-standard)}
.wl-sum-pill b{font-weight:600;color:var(--fg-strong);font-variant-numeric:tabular-nums}
.wl-sum-pill:hover{border-color:var(--accent);color:var(--fg-strong)}
.wl-sum-pill.is-zero{opacity:.48;color:var(--dim)}
.wl-sum-pill.is-on{background:var(--accent-bg);border-color:var(--accent);color:var(--accent-ink);font-weight:600}
.wl-sum-pill.is-bad.is-on{background:var(--danger-bg);border-color:var(--danger);color:var(--danger-ink)}
.wl-sum-pill.is-near.is-on{background:var(--warn-bg);border-color:var(--warn);color:var(--warn-ink)}
.wl-sum-pill.is-on b{color:inherit}
.wl-sdot{width:6px;height:6px;border-radius:50%;display:inline-block;flex:0 0 auto;background:var(--dim)}
.wl-sdot.is-bad{background:var(--danger)}
.wl-sdot.is-buy{background:var(--accent)}
.wl-sdot.is-near{background:var(--warn)}
.wl-sdot.is-core{background:var(--p-purple-500)}
.wl-sum-sep{color:var(--line);font-size:0.72rem;user-select:none}
.wl-sum-asof{margin-left:auto;font-variant-numeric:tabular-nums}
.wl-mode{display:inline-flex;align-items:center;gap:6px}
.wl-view-seg,.wl-font-seg{display:inline-flex;align-items:center;border:1px solid var(--line);border-radius:var(--radius-pill);overflow:hidden;background:var(--card2)}
.wl-view-btn,.wl-font-btn{border:0;background:transparent;color:var(--dim);font:inherit;font-size:0.72rem;padding:3px 11px;cursor:pointer;line-height:1.45;transition:background var(--fx-fast) var(--ease-standard),color var(--fx-fast) var(--ease-standard)}
.wl-font-btn{border-left:1px solid var(--line-soft);padding:2px 9px}
.wl-view-btn + .wl-view-btn{border-left:1px solid var(--line-soft)}
.wl-view-btn:hover,.wl-font-btn:hover,.wl-mode-t.is-on,.wl-sc-val,.wl-card-sc b,.wl-nm{color:var(--fg-strong)}
.wl-font-lbl{padding:0 6px 0 8px;user-select:none;line-height:1.5}
.wl-mode-t{font-size:0.72rem}
.wl-mode-t.is-on,.wl-list-tbl th.is-on{font-weight:600}
.wl-sw{position:relative;width:36px;height:20px;border-radius:var(--radius-pill);border:1px solid var(--line);background:var(--card2);cursor:pointer;padding:0}
.wl-sw.is-live{background:var(--accent-solid);border-color:var(--accent-solid)}
.wl-sw i{position:absolute;top:2px;left:2px;width:14px;height:14px;border-radius:50%;background:var(--dim);transition:transform var(--fx-fast) var(--ease-standard),background var(--fx-fast) var(--ease-standard)}
.wl-sw.is-live i{transform:translateX(16px);background:var(--accent-on)}
.wl-msg{font-size:0.74rem;line-height:1.4}
.wl-msg:empty{display:none}
.wl-msg.is-err,.wl-px-chg.up,.wl-sa-pct.up,.wl-kv2 b.up,.wl-dsg.g-S,.wl-chg.up,.wl-amt-sub.up{color:var(--up)}
.wl-px-chg.down,.wl-sa-pct.down,.wl-kv2 b.down,.wl-dsg.g-D,.wl-chg.down,.wl-amt-sub.down{color:var(--down)}
.wl-list-wrap{background:var(--card);border:1px solid var(--line-soft);border-radius:var(--radius-md);overflow:auto;box-shadow:var(--shadow-card)}
.wl-list-tbl{width:100%;table-layout:fixed;border-collapse:collapse;font-size:0.78rem;font-variant-numeric:tabular-nums}
.wl-list-tbl.is-sec-tbl{table-layout:auto}
.wl-list-tbl col.c-stk{width:14%}
.wl-list-tbl col.c-px{width:8.5%}
.wl-list-tbl col.c-sa{width:8.5%}
.wl-list-tbl col.c-amt{width:9%}
.wl-list-tbl col.c-spk{width:11%}
.wl-list-tbl col.c-sc{width:14%}
.wl-list-tbl col.c-ht{width:21%}
.wl-list-tbl col.c-lv{width:10%}
.wl-list-tbl col.c-act{width:4%}
.wl-list-tbl th{position:sticky;top:0;z-index:2;background:var(--card2);color:var(--dim);font-weight:600;font-size:0.72rem;padding:7px 10px;text-align:left;border-bottom:1px solid var(--line);white-space:nowrap;user-select:none}
.wl-list-tbl th.n,.wl-list-tbl td.n{text-align:right}
.wl-list-tbl th.c,.wl-list-tbl td.c{text-align:center}
.wl-list-tbl th.is-sort,.wl-nm.is-link,.wl-cd.is-link,.wl-sec-link,.wl-gtag{cursor:pointer}
.wl-list-tbl th.is-sort:hover,.wl-list-tbl th.is-on,.wl-dsg.g-A{color:var(--accent-ink)}
.wl-list-tbl td{padding:6px 10px;border-bottom:1px solid var(--line-soft);vertical-align:middle;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.wl-list-tbl tbody tr:last-child td{border-bottom:none}
.wl-list-tbl tbody tr:hover{background:color-mix(in srgb,var(--accent) 6%,transparent)}
.wl-list-tbl tr.wl-tr.is-broken td:first-child{box-shadow:inset 3px 0 0 var(--danger)}
.wl-list-tbl tr.wl-tr.is-risk:not(.is-broken) td:first-child{box-shadow:inset 2px 0 0 color-mix(in srgb,var(--warn) 72%,transparent)}
.wl-stk-cell,.wl-sc-cell{display:flex;flex-direction:column;gap:2px;min-width:0}
.wl-stk-top{display:flex;align-items:center;gap:5px;min-width:0}
.wl-stk-top .wl-nm{font-size:0.86rem;font-weight:600;color:var(--fg-strong);flex:0 1 auto}
.wl-stk-sub{display:flex;align-items:center;gap:4px;flex-wrap:nowrap;min-width:0;overflow:hidden}
.wl-gtag{display:inline-flex;align-items:center;padding:0 5px;border-radius:var(--radius-sm);border:1px solid var(--line-soft);background:var(--card2);color:var(--dim);font-size:0.6875rem;line-height:1.38;flex:0 0 auto;max-width:6.2em;overflow:hidden;text-overflow:ellipsis}
.wl-gtag:hover{border-color:var(--accent);color:var(--accent-ink)}
.wl-gtag.is-hold{background:var(--accent-bg);border-color:color-mix(in srgb,var(--accent) 42%,transparent);color:var(--accent-ink);font-weight:600}
.wl-px-cell,.wl-sa-cell,.wl-amt-cell,.wl-lv-cell{display:flex;flex-direction:column;align-items:flex-end;gap:1px;line-height:1.28}
.wl-px-main{font-size:0.86rem;font-weight:600;color:var(--fg-strong)}
.wl-px-chg,.wl-sa-pct{font-size:0.72rem;font-weight:600}
.wl-sa-pct{font-size:0.8rem}
.wl-sa-pct.is-empty{color:var(--dim);font-weight:400}
.wl-sa-dt{font-size:0.6875rem;color:var(--dim)}
.wl-amt-main{font-size:0.8rem;font-weight:600;color:var(--fg)}
.wl-list-spark{width:100%;max-width:138px;min-width:76px;height:24px;display:block;margin:0 auto;overflow:hidden}
.wl-list-spark path,.wl-list-spark line{fill:none;vector-effect:non-scaling-stroke}
.wl-list-spark .wl-lsp-wait{stroke:var(--line);stroke-width:1;stroke-dasharray:3 3}
.wl-list-spark .wl-lsp-err{fill:var(--warn-ink);font-size:0.6875rem;cursor:pointer}
.wl-list-spark .wl-lsp-yl{stroke:var(--warn);stroke-width:1;opacity:.5;stroke-dasharray:2 1.5}
.wl-list-spark .wl-lsp-c{stroke:var(--dim);stroke-width:1.5}
.wl-list-spark .wl-lsp-c.up{stroke:var(--up)}
.wl-list-spark .wl-lsp-c.down{stroke:var(--down)}
.wl-sc-top{display:inline-flex;align-items:baseline;gap:5px}
.wl-sc-val{font-size:0.84rem;font-weight:700}
.wl-dsg{font-style:normal;font-size:0.6875rem;font-weight:700}
.wl-dsg.g-B{color:var(--fg)}
.wl-sc-sec{display:inline-flex;align-items:center;gap:4px;min-width:0}
.wl-sec-link{overflow:hidden;text-overflow:ellipsis;max-width:10.5em}
.wl-sec-link:hover,.wl-nm.is-link:hover,.wl-cd.is-link:hover{color:var(--accent-ink);text-decoration:underline dotted;text-underline-offset:2px}
.wl-sec-rk{font-size:0.6875rem;color:var(--accent-ink);background:var(--accent-bg);padding:0 5px;border-radius:var(--radius-sm);font-weight:600;flex:0 0 auto}
.wl-list-tbl td.wl-col-hints .wl-hints{flex-wrap:nowrap;overflow:hidden}
.wl-htag{display:inline-flex;align-items:center;flex:0 0 auto;padding:1px 6px;border-radius:var(--radius-sm);border:1px solid var(--line-soft);background:var(--card2);color:var(--fg);font-size:0.6875rem;line-height:1.38;white-space:nowrap}
.wl-htag.bad{background:var(--danger-bg);color:var(--danger-ink);border-color:color-mix(in srgb,var(--danger) 48%,transparent);font-weight:600}
.wl-htag.warn{background:var(--warn-bg);color:var(--warn-ink);border-color:color-mix(in srgb,var(--warn) 44%,transparent)}
.wl-htag.core{background:color-mix(in srgb,var(--p-purple-500) 15%,transparent);color:var(--p-purple-300);border-color:color-mix(in srgb,var(--p-purple-500) 44%,transparent);font-weight:600}
.wl-htag.good{background:var(--accent-bg);color:var(--accent-ink);border-color:color-mix(in srgb,var(--accent) 38%,transparent)}
.wl-htag.more{color:var(--dim);background:transparent}
.wl-lv-top{font-size:0.73rem;color:var(--dim)}
.wl-lv-top b{color:var(--fg);font-weight:600}
.wl-lv-pct{font-size:0.6875rem;color:var(--dim);padding:0 5px;border-radius:var(--radius-sm)}
.wl-lv-cell.is-broken .wl-lv-pct,.wl-card-lv.is-broken{background:var(--danger-bg);border:1px solid color-mix(in srgb,var(--danger) 46%,transparent);color:var(--danger-ink);font-weight:700}
.wl-lv-cell.is-near .wl-lv-pct,.wl-card-lv.is-near{background:var(--warn-bg);border:1px solid color-mix(in srgb,var(--warn) 45%,transparent);color:var(--warn-ink);font-weight:600}
.wl-list-lv{font-size:0.72rem;color:var(--dim)}
.wl-list-act{text-align:right}
.wl-act-box{display:inline-flex;align-items:center;justify-content:flex-end;gap:5px}
.wl-ord{cursor:grab;min-width:16px;text-align:center}
.wl-grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(284px,1fr));gap:10px}
.wl-grid.is-sec{grid-template-columns:repeat(auto-fill,minmax(296px,1fr))}
.wl-wc{background:var(--card);border:1px solid var(--line-soft);border-radius:var(--radius-md);padding:9px 10px;min-height:210px;display:flex;flex-direction:column;gap:6px;cursor:grab;overflow:hidden;box-shadow:var(--shadow-card);transition:border-color var(--fx-fast) var(--ease-standard),box-shadow var(--fx-fast) var(--ease-standard)}
.wl-wc:hover{border-color:color-mix(in srgb,var(--accent) 45%,var(--line))}
.wl-wc.is-broken{border-color:color-mix(in srgb,var(--danger) 58%,transparent)}
.wl-wc.is-risk:not(.is-broken){border-color:color-mix(in srgb,var(--warn) 54%,transparent)}
.wl-wc.is-core:not(.is-broken):not(.is-risk){border-color:color-mix(in srgb,var(--accent) 46%,transparent)}
.wl-wc.is-sec{padding:11px 12px;min-height:232px;gap:8px}
.wl-wc-hd,.wl-wc-top{display:flex;align-items:flex-start;justify-content:space-between;gap:6px;min-width:0}
.wl-wc-id{display:flex;flex-direction:column;gap:2px;min-width:0;flex:1 1 auto}
.wl-wc-id-row{display:flex;align-items:center;gap:5px;min-width:0}
.wl-wc-id-row .wl-nm{font-size:var(--wl-fs-name);font-weight:700;color:var(--fg-strong);flex:0 1 auto}
.wl-wc-sub{display:flex;align-items:center;gap:4px;min-width:0;overflow:hidden}
.wl-wc-sub .wl-cd{font-size:var(--wl-fs-sub)}
.wl-wc-px{display:flex;flex-direction:column;align-items:flex-end;gap:2px;flex:0 0 auto}
.wl-wc-px-row{display:inline-flex;align-items:center;gap:5px}
.wl-price{font-size:var(--wl-fs-px);font-weight:700;color:var(--fg-strong);line-height:1.15}
.wl-chg{font-size:var(--wl-fs-sub);font-weight:600;padding:0 6px;border-radius:var(--radius-sm);line-height:1.4}
.wl-chg.up{background:var(--up-bg);color:var(--up)}
.wl-chg.down{background:var(--down-bg);color:var(--down)}
.wl-wc-ops{display:inline-flex;align-items:center;gap:3px;opacity:.45;transition:opacity var(--fx-fast) var(--ease-standard)}
.wl-wc:hover .wl-wc-ops,.wl-wc:focus-within .wl-wc-ops{opacity:1}
.wl-card-sc{display:inline-flex;align-items:baseline;gap:3px;padding:1px 7px;border-radius:var(--radius-sm);background:var(--card2);border:1px solid var(--line-soft);font-size:var(--wl-fs-chip);font-variant-numeric:tabular-nums;flex:0 0 auto}
.wl-card-sc b{font-weight:700}
.wl-bd{font-size:0.6875rem;padding:0 6px;border-radius:var(--radius-sm);background:var(--accent-solid);color:var(--accent-on);font-weight:700;line-height:1.45;flex:0 0 auto}
.wl-bd.is-muted{background:var(--card2);color:var(--dim);border:1px dashed var(--line);font-weight:500;text-decoration:line-through}
.wl-bd.is-sp{background:var(--accent-bg);color:var(--accent-ink);border:1px solid color-mix(in srgb,var(--accent) 38%,transparent);font-weight:600}
.wl-bd.is-sp-up{background:var(--up-bg);color:var(--up-ink);border-color:color-mix(in srgb,var(--up) 40%,transparent)}
.wl-bd.is-sp-veto{background:var(--warn-bg);color:var(--warn-ink);border-color:color-mix(in srgb,var(--warn) 44%,transparent)}
.wl-bd.is-sp.is-muted{background:var(--card2);color:var(--dim);border:1px dashed var(--line);font-weight:500;text-decoration:line-through}
.wl-wc .wl-htag,.wl-wc .wl-hint-calm,.wl-wc .wl-chip,.wl-wc .wl-kv2,.wl-wc .wl-gtag,.wl-card-lv{font-size:var(--wl-fs-chip)}
.wl-x{border:0;background:transparent;color:var(--dim);cursor:pointer;font-size:0.74rem;padding:0 3px;font-family:inherit;flex:0 0 auto;border-radius:var(--radius-sm)}
.wl-x:hover,.wl-x.is-armed{color:var(--danger-ink);background:var(--danger-bg)}
.wl-x.is-armed{border:1px solid color-mix(in srgb,var(--danger) 48%,transparent);padding:0 5px;font-size:0.6875rem;font-weight:600}
.wl-wc.is-sec .wl-x{margin-left:auto}
.wl-chart-box{background:color-mix(in srgb,var(--card2) 65%,var(--card));border:1px solid var(--line-soft);border-radius:var(--radius-sm);padding:5px 6px}
.wl-chart-box.is-stock{position:relative;padding:4px 5px;overflow:hidden}
.wl-chart-box.is-pending::after{content:"加载走势…";position:absolute;inset:0;display:flex;align-items:center;justify-content:center;font-size:0.6875rem;color:var(--dim);background:linear-gradient(90deg,transparent,color-mix(in srgb,var(--card3) 35%,transparent),transparent);pointer-events:none}
.wl-grip{line-height:1;cursor:grab;user-select:none;letter-spacing:-1px}
.wl-main{width:100%;height:96px;display:block;overflow:hidden}
.wl-main:empty{background:repeating-linear-gradient(0deg,transparent 0 23px,color-mix(in srgb,var(--line-soft) 55%,transparent) 23px 24px)}
.wl-sub{width:100%;height:24px;display:block;margin-top:3px;border-top:1px solid color-mix(in srgb,var(--line-soft) 65%,transparent);padding-top:2px}
.wl-sub:empty{background:color-mix(in srgb,var(--line-soft) 35%,transparent);border-radius:2px}
.wl-wc.is-sec .wl-main{flex:2 1 48px;min-height:48px;height:auto}
.wl-wc.is-sec .wl-sub{flex:1 1 24px;min-height:24px;height:auto;border-top:0;padding-top:0;margin-top:4px}
.wl-main path,.wl-main line,.wl-wc.is-sec .wl-sub path{vector-effect:non-scaling-stroke;fill:none}
.wl-main .wl-close{stroke:var(--accent);stroke-width:1.4}
.wl-main .wl-wick.is-up{stroke:var(--up);stroke-width:1}
.wl-main .wl-wick.is-dn{stroke:var(--down);stroke-width:1}
.wl-main .wl-body.is-up,.wl-sub .wl-vol.is-up,.wl-sub .wl-live-vol.is-up{fill:var(--up)}
.wl-main .wl-body.is-dn,.wl-sub .wl-vol.is-dn,.wl-sub .wl-live-vol.is-dn{fill:var(--down)}
.wl-main .wl-yl{stroke:var(--warn);stroke-width:1.15}
.wl-main .wl-wh{stroke:var(--fg-strong);stroke-width:0.95;opacity:0.78}
.wl-sub .wl-vol{opacity:0.55}
.wl-sub .wl-amv2{stroke:var(--accent);stroke-width:1.2}
.wl-sub .wl-ma10{stroke:var(--dim);stroke-width:0.8;stroke-dasharray:2 1;opacity:0.5}
.wl-main .wl-live-px{stroke:var(--accent);stroke-width:1.5}
.wl-main .wl-live-avg{stroke:var(--warn);stroke-width:1.1}
.wl-sub .wl-live-vol{fill:var(--dim);opacity:.48}
.wl-wc .wl-empty{fill:var(--dim);font-size:0.6875rem}
.wl-wc-ft{display:flex;flex-direction:column;gap:4px;margin-top:auto}
.wl-wc-meta{display:flex;align-items:center;gap:5px;min-width:0}
.wl-card-lv{display:inline-flex;align-items:center;gap:3px;padding:1px 6px;border-radius:var(--radius-sm);border:1px solid var(--line-soft);background:var(--card2);color:var(--dim);font-variant-numeric:tabular-nums;white-space:nowrap;flex:0 1 auto;min-width:0;overflow:hidden;text-overflow:ellipsis}
.wl-card-lv b{color:var(--fg);font-weight:600}
.wl-card-lv.is-broken b,.wl-card-lv.is-near b{color:inherit}
.wl-wc-sec{margin-left:auto;display:inline-flex;align-items:center;gap:4px;flex:0 1 auto;min-width:3.8em;overflow:hidden}
.wl-wc-sec .wl-sec-link{font-size:var(--wl-fs-chip);max-width:7.5em}
.wl-wc-hints{display:flex;align-items:center;gap:4px;flex-wrap:wrap;min-height:20px}
.wl-chip{font-size:0.6875rem;padding:0 7px;border-radius:var(--radius-pill);border:1px solid var(--line);color:var(--dim);white-space:nowrap;display:inline-flex;align-items:center;gap:3px;flex:0 0 auto;height:20px;line-height:20px;font-variant-numeric:tabular-nums}
.wl-chip.is-bull{color:var(--up);background:var(--up-bg);border-color:color-mix(in srgb,var(--up) 45%,transparent)}
.wl-chip.is-bear{color:var(--down);background:var(--down-bg);border-color:color-mix(in srgb,var(--down) 45%,transparent)}
i.wl-dot{width:5px;height:5px;border-radius:50%;display:inline-block;flex:0 0 auto;background:var(--dim)}
i.wl-dot.dot-up{background:var(--up)}
i.wl-dot.dot-down{background:var(--down)}
i.wl-dot.dot-lean{background:var(--warn)}
i.wl-dot.dot-cool{background:var(--temp-cool)}
.wl-kv2{font-size:0.6875rem;margin:2px 0}
.wl-kv2 b{font-weight:600;font-variant-numeric:tabular-nums;color:var(--fg)}
.wl-kv2 .wl-sep{margin:0 6px;opacity:.45}
.wl-empty-hint{font-size:0.78rem;line-height:1.7;padding:18px 12px;background:var(--card);border:1px dashed var(--line);border-radius:var(--radius-md);text-align:center}
.wl-filter-empty{display:flex;align-items:center;justify-content:center;gap:10px;padding:24px 12px;color:var(--dim);font-size:0.8rem;background:var(--card);border:1px solid var(--line-soft);border-radius:var(--radius-md)}
.wl-reset-btn{border:1px solid var(--accent);background:var(--accent-bg);color:var(--accent-ink);border-radius:var(--radius-pill);padding:3px 12px;font:inherit;font-size:0.72rem;font-weight:600;cursor:pointer}
.wl-reset-btn:hover{background:var(--accent-solid);color:var(--accent-on)}
html[data-userfx="off"] :is(.wl-spin,.wl-group,.wl-sum-pill,.wl-view-btn,.wl-font-btn,.wl-sw i,.wl-wc,.wl-wc-ops,.wl-search input){animation:none;transition:none}
@media (prefers-reduced-motion:reduce){.wl-spin{animation:none;border-top-color:var(--accent);opacity:.6}.wl-group,.wl-sum-pill,.wl-view-btn,.wl-font-btn,.wl-sw i,.wl-wc,.wl-wc-ops,.wl-search input{transition:none}}
@media (hover:none){.wl-wc-ops{opacity:1}}
@container wlroot (max-width:860px){.wl-grid,.wl-grid.is-sec{grid-template-columns:repeat(2,minmax(0,1fr))}.wl-search input{width:170px}}
@container wlroot (max-width:560px){.wl-grid,.wl-grid.is-sec{grid-template-columns:minmax(0,1fr)}}
@media(max-width:820px){.wl-grid,.wl-grid.is-sec{grid-template-columns:repeat(2,minmax(0,1fr))}.wl-search input{width:170px}}
`;

export function ensureStyle() { if (typeof document !== 'undefined' && !document.getElementById(STYLE_ID)) { const s = document.createElement('style'); s.id = STYLE_ID; s.textContent = CSS; document.head.appendChild(s); } }
