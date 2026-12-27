// sector 工作台 v2.1 · 全量排行纯 Token 样式层（零裸色、零 px 字号、唯一消费 .sec-stage 容器查询、双通道动效归零）
const RK_STYLE_ID = 'sector-ranking-v21-css';

export const RANKING_CSS = `
.sector-card .sec-subbar{display:flex;flex-direction:column;align-items:stretch;gap:0.4375rem;margin:0 0 var(--d-gap);padding:0.5rem 0.75rem;border-radius:var(--radius-md);background:var(--card);border:1px solid var(--line-soft);box-shadow:var(--card-hairline)}
.sector-card .sec-subbar[hidden],.sector-card .l1box[hidden],.sector-card .rk-filter-clr[hidden]{display:none}
.sector-card .rk-toolbar{display:flex;align-items:center;justify-content:space-between;gap:0.5rem;flex-wrap:wrap;width:100%}
.sector-card .rk-tb-l,.sector-card .rk-tb-r{display:flex;align-items:center;gap:0.375rem;flex-wrap:wrap}
.sector-card .rk-tb-r{margin-left:auto}
.sector-card .sec-qbtn.on-bull{border-color:color-mix(in srgb,var(--up-solid) 52%,transparent);background:var(--up-bg);color:var(--up-ink);font-weight:600}
.sector-card .sec-qbtn.on-div{border-color:color-mix(in srgb,var(--p-cyan-300) 55%,transparent);background:color-mix(in srgb,var(--p-cyan-300) 14%,transparent);color:var(--fg-strong);font-weight:600}

.sector-card .rk-filter-wrap{position:relative;display:inline-flex;align-items:center}
.sector-card .rk-filter-inp{width:12.25rem;max-width:100%;padding:0.1875rem 1.5rem 0.1875rem 0.625rem;border-radius:var(--radius-pill);border:1px solid var(--line);background:var(--card2);color:var(--fg);font-family:var(--font-ui);font-size:0.75rem;line-height:1.4;transition:border-color var(--fx-fast) var(--ease-out),background var(--fx-fast) var(--ease-out)}
.sector-card .rk-filter-inp:focus{outline:none;border-color:var(--accent);background:var(--card);box-shadow:var(--focus-ring)}
.sector-card .rk-filter-clr{position:absolute;right:0.35rem;border:0;background:transparent;color:var(--dim);font-family:var(--font-ui);font-size:0.75rem;cursor:pointer;padding:0 0.2rem;line-height:1;border-radius:var(--radius-pill)}
.sector-card .rk-filter-clr:hover{color:var(--fg-strong)}

.sector-card .rk-l1-fold,.sector-card .sec-subbar .l1box{margin:0;padding-top:0.375rem;border-top:1px dashed var(--line-soft)}
.sector-card .sec-subbar .l1box .l1-body{padding:0}
.sector-card .sec-subbar .l1box .dir{margin:0;gap:0.35rem}
.sector-card .chip{display:inline-flex;align-items:center;gap:0.25rem;font-family:var(--font-ui);font-size:0.6875rem;padding:0.125rem 0.5625rem;border:1px solid var(--line);border-radius:var(--radius-pill);background:var(--card2);color:var(--fg);cursor:pointer;line-height:1.5;transition:border-color var(--fx-fast) var(--ease-out),background var(--fx-fast) var(--ease-out),color var(--fx-fast) var(--ease-out)}
.sector-card .chip:hover{border-color:var(--accent);background:var(--accent-bg);color:var(--accent-ink)}
.sector-card .chip.on{background:var(--accent-solid);border-color:var(--accent-solid);color:var(--accent-on);font-weight:600}
.sector-card .chip .qn{font-family:var(--font-mono);font-size:0.6875rem;opacity:0.8;font-variant-numeric:tabular-nums}

.sector-card .panels:not(.idx){gap:var(--d-gap)}
.sector-card .panels:not(.idx) .panel{background:var(--card);border:1px solid var(--line);border-radius:var(--radius-md);padding:0.75rem 0.8125rem 0.5625rem;box-shadow:var(--shadow-card),var(--card-hairline)}
.sector-card .panels:not(.idx) .panel.side-in{border-top:2px solid var(--up-solid)}
.sector-card .panels:not(.idx) .panel.side-out{border-top:2px solid var(--down-solid)}
.sector-card .panels:not(.idx) .panel-hd{color:var(--fg-strong);font-family:var(--font-ui);font-size:0.875rem;font-weight:700;padding:0 0 0.5rem;gap:0.4375rem;flex-wrap:wrap}
.sector-card .panels:not(.idx) .sw{border-radius:var(--radius-sm)}
.sector-card .panels:not(.idx) .sw-in{background:var(--up-solid)}
.sector-card .panels:not(.idx) .sw-out{background:var(--down-solid)}
.sector-card .panels:not(.idx) .col-hd,.sector-card .panels:not(.idx) .row-hd{grid-template-columns:1.55rem 1.25rem minmax(6.8rem,1.65fr) 2.35rem 2.75rem 3.15rem 3.15rem 3.15rem 3.95rem 2.35rem 0.6rem;gap:0.25rem;font-variant-numeric:tabular-nums}
.sector-card .panels:not(.idx) .col-hd{padding:0.35rem 0.3125rem;font-size:0.6875rem;font-weight:600;color:var(--dim);background:var(--table-head-bg);border-radius:var(--radius-sm);border-bottom:1px solid var(--line)}
.sector-card .panels:not(.idx) .col-hd button.th.on{color:var(--accent-ink);background:var(--accent-bg);border-radius:var(--radius-sm);padding:0.0625rem 0.1875rem}
.sector-card .col-hd .th.on.is-asc .arr::before{content:'▴'}
.sector-card .panels:not(.idx) .row{border-bottom:1px solid var(--line-soft)}
.sector-card .panels:not(.idx) .row-hd{padding:0.375rem 0.3125rem;border-radius:var(--radius-sm);color:var(--fg);transition:background var(--fx-fast) var(--ease-out)}
.sector-card .panels:not(.idx) .row-hd:hover{background:var(--row-hover)}
.sector-card .panels:not(.idx) .row-hd .nm{flex-wrap:nowrap;gap:0.25rem;overflow:hidden;white-space:nowrap}
.sector-card .panels:not(.idx) .row-hd .nm-t{flex:0 1 auto;min-width:2.5rem;font-weight:600;color:var(--fg-strong);overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.sector-card .panels:not(.idx) .nm .dk,.sector-card .rk-tbl .dk{display:inline-flex;align-items:center;justify-content:center;min-width:1.0625rem;height:1.0625rem;padding:0 0.1875rem;border-radius:var(--radius-sm);font-family:var(--font-ui);font-size:0.6875rem;font-weight:600;line-height:1;flex:none}
.sector-card .panels:not(.idx) .nm .dk.bull,.sector-card .rk-tbl .dk.bull{background:var(--up-bg);color:var(--up-ink)}
.sector-card .panels:not(.idx) .nm .dk.bear,.sector-card .rk-tbl .dk.bear{background:var(--down-bg);color:var(--down-ink)}
.sector-card .panels:not(.idx) .streak,.sector-card .panels:not(.idx) .badge,.sector-card .rk-tag{border-radius:var(--radius-sm);font-family:var(--font-mono);font-size:0.6875rem;padding:0 0.25rem;line-height:1.4;flex:none;font-variant-numeric:tabular-nums}
.sector-card .panels:not(.idx) .badge.is-new,.sector-card .rk-tag.is-new{display:inline-block;background:var(--warn-bg);color:var(--warn-ink);border:1px solid color-mix(in srgb,var(--warn-solid) 45%,transparent);font-weight:600}
.sector-card .panels:not(.idx) .badge.is-re,.sector-card .rk-tag.is-re{display:inline-block;background:var(--accent-bg);color:var(--accent-ink);border:1px solid color-mix(in srgb,var(--accent-solid) 42%,transparent)}
.sector-card .rk-tag.is-streak{display:inline-block;background:var(--card2);color:var(--accent-ink);border:1px solid var(--line)}
.sector-card .rk-tag.is-streak.hot{background:var(--up-bg);color:var(--up-ink);border-color:color-mix(in srgb,var(--up-solid) 45%,transparent);font-weight:600}

.sector-card .is-sort-col{background-color:color-mix(in srgb,var(--accent-solid) 5%,transparent);border-radius:var(--radius-sm)}
.sector-card .rk-bar-bg{border-radius:var(--radius-sm)}
.sector-card .rk-bar-pos{background-image:linear-gradient(90deg,color-mix(in srgb,var(--up-solid) 20%,transparent) var(--rk-bar-w,0%),transparent var(--rk-bar-w,0%));border-radius:var(--radius-sm)}
.sector-card .rk-bar-neg{background-image:linear-gradient(270deg,color-mix(in srgb,var(--down-solid) 20%,transparent) var(--rk-bar-w,0%),transparent var(--rk-bar-w,0%));border-radius:var(--radius-sm)}
.sector-card .rk-bar-neu{background-image:linear-gradient(90deg,color-mix(in srgb,var(--accent-solid) 16%,transparent) var(--rk-bar-w,0%),transparent var(--rk-bar-w,0%));border-radius:var(--radius-sm)}

.sector-card .rk-workbench{display:grid;grid-template-columns:minmax(0,58fr) minmax(0,42fr);gap:var(--d-gap);align-items:start}
.sector-card .rk-master{display:flex;flex-direction:column;gap:0.5rem;padding:0.75rem 0.875rem;border-radius:var(--radius-md);border:1px solid var(--line);background:var(--card);box-shadow:var(--shadow-card),var(--card-hairline);min-width:0}
.sector-card .rk-detail-dock{position:sticky;top:0.5rem;min-width:0}
.sector-card .rk-hd{display:flex;align-items:center;justify-content:space-between;gap:0.5rem;flex-wrap:wrap}
.sector-card .rk-title{display:flex;align-items:center;gap:0.4375rem;flex-wrap:wrap;font-family:var(--font-ui);font-size:0.875rem;font-weight:700;color:var(--fg-strong)}
.sector-card .rk-sub{font-family:var(--font-mono);font-size:0.6875rem;color:var(--dim);font-variant-numeric:tabular-nums}

.sector-card .rk-tbl-wrap{overflow:visible;min-width:0}
.sector-card .rk-tbl{width:100%;border-collapse:collapse;table-layout:fixed;font-family:var(--font-ui);font-size:0.8125rem;font-variant-numeric:tabular-nums}
.sector-card .rk-tbl col.col-rk{width:2.9rem}
.sector-card .rk-tbl col.col-nm{width:auto}
.sector-card .rk-tbl col.col-sc{width:2.55rem}
.sector-card .rk-tbl col.col-wt{width:3.25rem}
.sector-card .rk-tbl col.col-dl{width:3.75rem}
.sector-card .rk-tbl col.col-ap{width:3.9rem}
.sector-card .rk-tbl col.col-rl{width:3.8rem}
.sector-card .rk-tbl col.col-cw{width:6.15rem}
.sector-card .rk-tbl col.col-ex{width:7.45rem}
.sector-card .rk-tbl col.col-mn{width:4.85rem}
.sector-card .rk-tbl col.col-act{width:3.0rem}
.sector-card .rk-tbl th{position:sticky;top:0;z-index:2;padding:0.4rem 0.25rem;text-align:right;font-family:var(--font-ui);font-size:0.6875rem;font-weight:600;color:var(--dim);background:var(--table-head-bg);border-bottom:1px solid var(--line);white-space:nowrap;user-select:none;overflow:hidden;text-overflow:ellipsis}
.sector-card .rk-tbl th.col-rk,.sector-card .rk-tbl th.col-nm,.sector-card .rk-tbl td.col-rk,.sector-card .rk-tbl td.col-nm{text-align:left}
.sector-card .rk-tbl th.col-act,.sector-card .rk-tbl td.col-act{text-align:center}
.sector-card .rk-tbl th.is-sort{cursor:pointer;transition:color var(--fx-fast) var(--ease-out),background var(--fx-fast) var(--ease-out)}
.sector-card .rk-tbl th.is-sort:hover{color:var(--accent)}
.sector-card .rk-tbl th.is-on{color:var(--accent-ink);background:color-mix(in srgb,var(--accent-solid) 11%,var(--table-head-bg))}
.sector-card .rk-tbl td{padding:0.375rem 0.3125rem;text-align:right;border-bottom:1px solid var(--line-soft);font-family:var(--font-mono);font-size:0.75rem;color:var(--fg);white-space:nowrap;overflow:hidden;text-overflow:ellipsis;font-variant-numeric:tabular-nums}
.sector-card .rk-tbl td.col-nm{font-family:var(--font-ui);font-size:0.8125rem}
.sector-card .rk-row{cursor:pointer;transition:background var(--fx-fast) var(--ease-out)}
.sector-card .rk-row:hover{background:var(--row-hover)}
.sector-card .rk-row.is-sel{background:var(--row-active);box-shadow:inset 2px 0 0 var(--accent-solid)}
.sector-card .rk-row:focus-visible,.sector-card .rk-dive-btn:focus-visible{outline:none;box-shadow:var(--focus-ring)}
.sector-card .rk-rk-cell{display:inline-flex;align-items:baseline;gap:0.2rem;font-variant-numeric:tabular-nums}
.sector-card .rk-rk-no{font-weight:600;color:var(--dim)}
.sector-card .rk-row.is-sel .rk-rk-no,.sector-card .rk-row.is-sel .rk-nm-t{color:var(--accent-ink)}
.sector-card .rk-nm-cell{display:flex;align-items:center;gap:0.25rem;min-width:0;overflow:hidden}
.sector-card .rk-nm-t{font-weight:600;color:var(--fg-strong);overflow:hidden;text-overflow:ellipsis;white-space:nowrap;min-width:2.5rem;flex:0 1 auto}
.sector-card .rk-l1-sub{font-size:0.6875rem;color:var(--dim);overflow:hidden;text-overflow:ellipsis;white-space:nowrap;flex:0 2 auto}
.sector-card .rk-sc-val{cursor:help;font-weight:600}
.sector-card .rk-sc-val.hot{color:var(--up-ink)}
.sector-card .rk-sc-val.cold{color:var(--down-ink)}
.sector-card .rk-dive-btn{padding:0.0625rem 0.4375rem;font-size:0.6875rem}
.sector-card .rk-inline-row{display:none}
.sector-card .rk-inline-row > td{padding:0.375rem 0 0.625rem;border-bottom:1px solid var(--line);white-space:normal}

.sector-card .rk-pager{display:flex;align-items:center;justify-content:space-between;gap:0.5rem;flex-wrap:wrap;padding-top:0.375rem;font-family:var(--font-ui);font-size:0.75rem;color:var(--dim);font-variant-numeric:tabular-nums}
.sector-card .rk-pg-acts{display:inline-flex;align-items:center;gap:0.35rem;flex-wrap:wrap}

@container (max-width:1180px){
  .sector-card .panels:not(.idx){grid-template-columns:minmax(0,1fr)}
}
@container (max-width:1079px){
  .sector-card .rk-workbench{grid-template-columns:minmax(0,1fr)}
  .sector-card .rk-tbl-wrap{overflow-x:auto}
  .sector-card .rk-detail-dock.has-inline-host{display:none}
  .sector-card .rk-inline-row.is-open{display:table-row}
}
@container (max-width:760px){
  .sector-card .rk-tbl col.col-wt,.sector-card .rk-tbl th.col-wt,.sector-card .rk-tbl td.col-wt,.sector-card .rk-tbl col.col-sc,.sector-card .rk-tbl th.col-sc,.sector-card .rk-tbl td.col-sc{display:none}
  .sector-card .rk-filter-inp{width:100%}
}
html[data-userfx="off"] .sector-card .rk-filter-inp,html[data-userfx="off"] .sector-card .chip,html[data-userfx="off"] .sector-card .panels:not(.idx) .row-hd,html[data-userfx="off"] .sector-card .rk-tbl th.is-sort,html[data-userfx="off"] .sector-card .rk-row{transition:none}
@media (prefers-reduced-motion:reduce){
  .sector-card .rk-filter-inp,.sector-card .chip,.sector-card .panels:not(.idx) .row-hd,.sector-card .rk-tbl th.is-sort,.sector-card .rk-row{transition:none}
}
`;

export function ensureRankingCss(doc) {
  const d = doc || (typeof document !== 'undefined' ? document : null);
  if (!d) return;
  const old = d.getElementById(RK_STYLE_ID);
  if (old) {
    if (old.textContent !== RANKING_CSS) old.textContent = RANKING_CSS;
    return;
  }
  d.head.appendChild(Object.assign(d.createElement('style'), { id: RK_STYLE_ID, textContent: RANKING_CSS }));
}
