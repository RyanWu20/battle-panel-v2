// sector 工作台 v2.0 纯 Token 样式层（零裸色、零 px 字号、零硬编码时长/圆角、容器查询仅消费 .sec-stage）
const V2_STYLE_ID = 'sector-v2-css';

export const SECTOR_V2_CSS = `
.sector-card .sec-val-btn{display:inline-flex;align-items:center;gap:0.35rem;padding:0.1875rem 0.625rem;border-radius:var(--radius-pill);border:1px solid color-mix(in srgb,var(--accent-solid) 42%,var(--line));background:var(--card2);color:var(--fg);font-family:var(--font-ui);font-size:0.75rem;font-weight:600;cursor:pointer;white-space:nowrap;transition:border-color var(--fx-fast) var(--ease-out),background var(--fx-fast) var(--ease-out),color var(--fx-fast) var(--ease-out),transform var(--fx-fast) var(--ease-press)}
.sector-card .sec-val-btn:hover,.sector-card .sec-val-btn.on{border-color:var(--accent);background:var(--accent-bg);color:var(--accent-ink)}
.sector-card .sec-val-btn:active,.sector-card .ml-dive-btn:active,.sector-card .mig-mat-cell:active,.sector-card .sec-bento-card:active{transform:scale(0.985)}
.sector-card .sec-val-btn:focus-visible,.sector-card .ml-dive-btn:focus-visible,.sector-card .mig-mat-cell:focus-visible,.sector-card .sec-bento-card:focus-visible,.sector-card .isp-stk-link:focus-visible,.sector-card .mig-row:focus-visible{outline:none;box-shadow:var(--focus-ring)}
.sector-card .sec-val-dot{width:0.4375rem;height:0.4375rem;border-radius:var(--radius-pill);background:var(--accent-solid)}

.sector-card .sec-val-drawer{margin:0 0 var(--d-gap);padding:0.75rem 0.875rem;border-radius:var(--radius-md);border:1px solid var(--border-active);background:var(--surface-glass);backdrop-filter:var(--pop-blur);-webkit-backdrop-filter:var(--pop-blur);box-shadow:var(--shadow-pop);z-index:35;position:relative;animation:secV2Slide var(--fx-base) var(--ease-out)}
.sector-card .sec-val-drawer[hidden]{display:none}
@keyframes secV2Slide{from{opacity:0;transform:translateY(-0.25rem)}to{opacity:1;transform:none}}
.sector-card .svd-hd{display:flex;align-items:center;justify-content:space-between;gap:0.625rem;flex-wrap:wrap;padding-bottom:0.5rem;margin-bottom:0.5rem;border-bottom:1px solid var(--line-soft)}
.sector-card .svd-title{display:flex;align-items:center;gap:0.5rem;flex-wrap:wrap;font-family:var(--font-ui);font-size:0.875rem;font-weight:700;color:var(--fg-strong)}
.sector-card .svd-meta{font-family:var(--font-mono);font-size:0.6875rem;font-weight:500;color:var(--dim);font-variant-numeric:tabular-nums}
.sector-card .svd-acts{display:flex;align-items:center;gap:0.5rem;flex-wrap:wrap}
.sector-card .svd-close{padding:0.125rem 0.5rem;border-radius:var(--radius-sm);border:1px solid var(--line);background:var(--card2);color:var(--dim);font-size:0.75rem;cursor:pointer;transition:border-color var(--fx-fast) var(--ease-out),color var(--fx-fast) var(--ease-out)}
.sector-card .svd-close:hover{border-color:var(--accent);color:var(--fg-strong)}
.sector-card .svd-tbl-wrap{overflow-x:auto}
.sector-card .svd-tbl{width:100%;border-collapse:collapse;font-family:var(--font-ui);font-size:0.75rem;font-variant-numeric:tabular-nums}
.sector-card .svd-tbl th{padding:0.375rem 0.5rem;text-align:right;font-size:0.6875rem;font-weight:600;color:var(--dim);background:var(--card2);border-bottom:1px solid var(--line);white-space:nowrap}
.sector-card .svd-tbl th:first-child,.sector-card .svd-tbl td:first-child{text-align:left}
.sector-card .svd-tbl td{padding:0.4375rem 0.5rem;text-align:right;border-bottom:1px solid var(--line-soft);font-family:var(--font-mono);color:var(--fg);white-space:nowrap}
.sector-card .svd-tbl td:first-child{font-family:var(--font-ui);white-space:normal;min-width:11.5rem}
.sector-card .svd-tbl tr:hover{background:color-mix(in srgb,var(--accent-solid) 6%,transparent)}
.sector-card .svd-rname{font-weight:600;color:var(--fg-strong)}
.sector-card .svd-rdesc{display:block;font-size:0.6875rem;color:var(--dim);margin-top:0.1rem}
.sector-card .svd-inv-tag{display:inline-flex;align-items:center;margin-left:0.375rem;padding:0 0.375rem;border-radius:var(--radius-pill);font-size:0.6875rem;font-weight:600;background:var(--warn-bg);color:var(--warn-ink);border:1px solid color-mix(in srgb,var(--warn-solid) 45%,transparent)}
.sector-card .svd-foot{margin-top:0.5rem;padding-top:0.4375rem;border-top:1px dashed var(--line-soft);font-family:var(--font-ui);font-size:0.6875rem;line-height:1.5;color:var(--dim)}

.sector-card .sec-bento-strip{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:0.625rem}
.sector-card .sec-bento-card{display:flex;flex-direction:column;gap:0.35rem;padding:0.5625rem 0.75rem;border-radius:var(--radius-md);border:1px solid var(--line);background:var(--card);box-shadow:var(--shadow-card),var(--card-hairline);text-align:left;cursor:pointer;min-width:0;transition:border-color var(--fx-fast) var(--ease-out),background var(--fx-fast) var(--ease-out),transform var(--fx-fast) var(--ease-press)}
.sector-card .sec-bento-card:hover{border-color:var(--accent);background:var(--card2)}
.sector-card .sec-bento-card.is-on{border-color:var(--accent);background:color-mix(in srgb,var(--accent-solid) 10%,var(--card));box-shadow:inset 0 0 0 1px var(--accent)}
.sector-card .sec-bento-card.tone-emerge{border-left:3px solid var(--accent-solid)}
.sector-card .sec-bento-card.tone-up{border-left:3px solid var(--up-solid)}
.sector-card .sec-bento-card.tone-warn{border-left:3px solid var(--warn-solid)}
.sector-card .sec-bento-card.tone-down{border-left:3px solid var(--down-solid)}
.sector-card .sb-hd{display:flex;align-items:baseline;justify-content:space-between;gap:0.5rem;width:100%}
.sector-card .sb-lbl{font-family:var(--font-ui);font-size:0.75rem;font-weight:700;color:var(--fg-strong)}
.sector-card .sb-cnt{font-family:var(--font-mono);font-size:1.0625rem;font-weight:700;font-variant-numeric:tabular-nums;color:var(--fg-strong)}
.sector-card .sec-bento-card.tone-up .sb-cnt{color:var(--up)}
.sector-card .sec-bento-card.tone-emerge .sb-cnt{color:var(--accent)}
.sector-card .sec-bento-card.tone-warn .sb-cnt{color:var(--warn-ink)}
.sector-card .sec-bento-card.tone-down .sb-cnt{color:var(--down)}
.sector-card .sb-chips{display:flex;align-items:center;gap:0.3rem;flex-wrap:wrap;min-height:1.25rem}
.sector-card .sb-chip{display:inline-flex;align-items:center;gap:0.2rem;padding:0.0625rem 0.4375rem;border-radius:var(--radius-sm);background:var(--card2);border:1px solid var(--line-soft);font-family:var(--font-ui);font-size:0.6875rem;color:var(--fg);max-width:100%;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;font-variant-numeric:tabular-nums}
.sector-card .sb-empty{font-family:var(--font-ui);font-size:0.6875rem;color:var(--dim)}

.sector-card .ml-workbench{display:grid;grid-template-columns:minmax(0,55fr) minmax(0,45fr);gap:var(--d-gap);align-items:start}
.sector-card .ml-master{display:flex;flex-direction:column;gap:0.625rem;min-width:0}
.sector-card .ml-master .ml-th-grid,.sector-card .ml-master .ml-list{grid-template-columns:minmax(0,1fr)}
.sector-card .ml-detail-dock{position:sticky;top:0.5rem;min-width:0}
.sector-card .ml-th-card,.sector-card .ml-item{cursor:pointer;position:relative}
.sector-card .ml-th-card.is-selected,.sector-card .ml-item.is-selected{border-color:var(--accent);background:color-mix(in srgb,var(--accent-solid) 7%,var(--card));box-shadow:inset 0 0 0 1px var(--accent)}
.sector-card .ml-dive-btn{display:inline-flex;align-items:center;gap:0.2rem;padding:0.125rem 0.5rem;border-radius:var(--radius-pill);border:1px solid var(--line);background:var(--card2);color:var(--dim);font-family:var(--font-ui);font-size:0.6875rem;font-weight:600;cursor:pointer;white-space:nowrap;transition:border-color var(--fx-fast) var(--ease-out),background var(--fx-fast) var(--ease-out),color var(--fx-fast) var(--ease-out),transform var(--fx-fast) var(--ease-press)}
.sector-card .ml-dive-btn:hover{border-color:var(--accent);background:var(--accent-bg);color:var(--accent-ink)}
.sector-card .ml-inline-isp{display:none;margin-top:0.375rem}

.sector-card .sec-isp{display:flex;flex-direction:column;gap:0.6875rem;padding:0.8125rem 0.875rem;border-radius:var(--radius-md);border:1px solid var(--line);background:var(--card);box-shadow:var(--shadow-card),var(--card-hairline);min-width:0}
.sector-card .isp-hd{display:flex;flex-direction:column;gap:0.375rem;padding-bottom:0.5625rem;border-bottom:1px solid var(--line-soft)}
.sector-card .isp-title-row{display:flex;align-items:center;gap:0.4375rem;flex-wrap:wrap}
.sector-card .isp-nm{font-family:var(--font-ui);font-size:0.9375rem;font-weight:700;color:var(--fg-strong)}
.sector-card .isp-days{font-family:var(--font-mono);font-size:0.6875rem;color:var(--dim);font-variant-numeric:tabular-nums}
.sector-card .isp-hd-acts{margin-left:auto;display:inline-flex;align-items:center;gap:0.375rem;flex-wrap:wrap}
.sector-card .isp-reason{font-family:var(--font-ui);font-size:0.75rem;line-height:1.45;color:var(--dim)}
.sector-card .isp-sub-tabs{display:flex;align-items:center;gap:0.3125rem;flex-wrap:wrap}
.sector-card .isp-sub-btn{padding:0.1rem 0.5rem;border-radius:var(--radius-pill);border:1px solid var(--line);background:var(--card2);color:var(--dim);font-family:var(--font-ui);font-size:0.6875rem;cursor:pointer;font-variant-numeric:tabular-nums;transition:border-color var(--fx-fast) var(--ease-out),background var(--fx-fast) var(--ease-out),color var(--fx-fast) var(--ease-out)}
.sector-card .isp-sub-btn.on,.sector-card .isp-sub-btn:hover{border-color:var(--accent);background:var(--accent-bg);color:var(--accent-ink);font-weight:600}

.sector-card .isp-sec{display:flex;flex-direction:column;gap:0.375rem}
.sector-card .isp-sec-hd{display:flex;align-items:center;justify-content:space-between;gap:0.5rem;font-family:var(--font-ui);font-size:0.75rem;font-weight:700;color:var(--fg-strong)}
.sector-card .isp-sec-sub{font-family:var(--font-mono);font-size:0.6875rem;font-weight:400;color:var(--dim);font-variant-numeric:tabular-nums}
.sector-card .isp-pulse-bars{display:grid;grid-template-columns:repeat(auto-fit,minmax(2.4rem,1fr));gap:0.3125rem;padding:0.5rem 0.5625rem;border-radius:var(--radius-sm);background:var(--card2);border:1px solid var(--line-soft);min-height:5.1rem;align-items:end}
.sector-card .isp-pcol{display:flex;flex-direction:column;align-items:center;gap:0.1875rem;min-width:0}
.sector-card .isp-pval{font-family:var(--font-mono);font-size:0.6875rem;font-weight:600;font-variant-numeric:tabular-nums;white-space:nowrap}
.sector-card .isp-ptrack{width:100%;max-width:1.65rem;height:2.5rem;display:flex;align-items:flex-end;justify-content:center;border-bottom:1px dashed var(--line)}
.sector-card .isp-pbar{width:100%;border-radius:var(--radius-sm) var(--radius-sm) 0 0;min-height:0.25rem}
.sector-card .isp-pbar.is-up{background:var(--up-solid)}
.sector-card .isp-pbar.is-dn{background:var(--down-solid)}
.sector-card .isp-pbar.is-flat{background:var(--dim)}
.sector-card .isp-pdt{font-family:var(--font-mono);font-size:0.6875rem;color:var(--dim);font-variant-numeric:tabular-nums;white-space:nowrap}

.sector-card .isp-audit-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:0.4375rem}
.sector-card .isp-kv{display:flex;flex-direction:column;gap:0.125rem;padding:0.4375rem 0.5625rem;border-radius:var(--radius-sm);background:var(--card2);border:1px solid var(--line-soft);min-width:0}
.sector-card .isp-k{font-family:var(--font-ui);font-size:0.6875rem;color:var(--dim)}
.sector-card .isp-v{font-family:var(--font-mono);font-size:0.8125rem;font-weight:700;color:var(--fg-strong);font-variant-numeric:tabular-nums}

.sector-card .isp-roles{display:flex;flex-direction:column;gap:0.5rem}
.sector-card .isp-rblk{display:flex;flex-direction:column;gap:0.2rem;padding:0.4375rem 0.5625rem;border-radius:var(--radius-sm);background:var(--card2);border:1px solid var(--line-soft)}
.sector-card .isp-rhd{display:flex;align-items:baseline;gap:0.4375rem;flex-wrap:wrap;font-family:var(--font-ui);font-size:0.75rem;font-weight:700;color:var(--fg-strong)}
.sector-card .isp-rhint{font-size:0.6875rem;font-weight:400;color:var(--dim)}
.sector-card .isp-col-hd,.sector-card .isp-stk-row{display:grid;grid-template-columns:minmax(6.2rem,1fr) 3.5rem 4.5rem 4.1rem;align-items:center;gap:0.375rem;padding:0.2rem 0.375rem;font-variant-numeric:tabular-nums}
.sector-card .isp-col-hd{font-family:var(--font-ui);font-size:0.6875rem;font-weight:500;color:var(--dim);border-bottom:1px solid var(--line-soft);padding-top:0.125rem;padding-bottom:0.1875rem}
.sector-card .isp-col-hd span:not(:first-child){text-align:right;white-space:nowrap}
.sector-card .isp-stk-list{display:flex;flex-direction:column;gap:0.1875rem}
.sector-card .isp-stk-row{padding:0.25rem 0.375rem;border-radius:var(--radius-sm);border:1px solid transparent;background:var(--card);cursor:default;transition:background var(--fx-fast) var(--ease-out)}
.sector-card .isp-stk-row:hover{background:var(--card3)}
.sector-card .isp-stk-nm{display:inline-flex;align-items:center;gap:0.25rem;font-family:var(--font-ui);font-size:0.75rem;font-weight:600;color:var(--fg-strong);overflow:hidden;min-width:0}
.sector-card .isp-stk-link{cursor:pointer;color:var(--fg-strong);overflow:hidden;text-overflow:ellipsis;white-space:nowrap;border-radius:var(--radius-sm);transition:color var(--fx-fast) var(--ease-out)}
.sector-card .isp-stk-link:hover{color:var(--accent-ink);text-decoration:underline;text-underline-offset:0.125rem}
.sector-card .isp-stk-num{font-family:var(--font-mono);font-size:0.75rem;text-align:right;white-space:nowrap;color:var(--fg)}

.sector-card .mig-wb{display:flex;flex-direction:column;gap:var(--d-gap)}
.sector-card .mig-filter-bar{display:flex;align-items:center;justify-content:space-between;gap:0.5rem;flex-wrap:wrap;padding:0.5rem 0.75rem;border-radius:var(--radius-md);background:var(--card);border:1px solid var(--line-soft)}
.sector-card .mig-fb-l,.sector-card .mig-fb-r{display:flex;align-items:center;gap:0.4375rem;flex-wrap:wrap}
.sector-card .mig-stage-grid{display:grid;grid-template-columns:minmax(0,62fr) minmax(0,38fr);gap:var(--d-gap);align-items:start}
.sector-card .mig-plot-card,.sector-card .mig-mini-card,.sector-card .mig-mat-card,.sector-card .mig-tbl-card{background:var(--card);border:1px solid var(--line);border-radius:var(--radius-md);box-shadow:var(--shadow-card),var(--card-hairline);padding:0.75rem 0.875rem;min-width:0}
.sector-card .mig-side-col{display:flex;flex-direction:column;gap:var(--d-gap);min-width:0}
.sector-card .mig-plot-hd{display:flex;align-items:center;justify-content:space-between;gap:0.5rem;flex-wrap:wrap;margin-bottom:0.5rem}
.sector-card .mig-plot-title{font-family:var(--font-ui);font-size:0.875rem;font-weight:700;color:var(--fg-strong)}
.sector-card .mig-focus-bar{display:flex;align-items:center;gap:0.35rem;flex-wrap:wrap;margin-bottom:0.4375rem}
.sector-card .mig-svg{width:100%;height:auto;display:block;user-select:none}
.sector-card .mig-svg text{font-family:var(--font-ui);font-size:0.6875rem;font-variant-numeric:tabular-nums}
.sector-card .mig-svg .mig-num-tx{font-family:var(--font-mono);font-size:0.6875rem;fill:var(--dim)}
.sector-card .mig-pt{cursor:pointer}
.sector-card .mig-pt:focus{outline:none}
.sector-card .mig-leg-row{display:flex;align-items:center;gap:0.75rem;flex-wrap:wrap;margin-top:0.4375rem;font-family:var(--font-ui);font-size:0.6875rem;color:var(--dim)}
.sector-card .mig-leg-dot{display:inline-block;width:0.55rem;height:0.55rem;border-radius:var(--radius-pill);margin-right:0.25rem;vertical-align:middle}
.sector-card .mig-leg-ring{display:inline-block;width:0.625rem;height:0.625rem;border-radius:var(--radius-pill);border:2px solid var(--warn-solid);margin-right:0.25rem;vertical-align:middle}

.sector-card .mig-st-pill{display:inline-flex;align-items:center;padding:0.0625rem 0.4375rem;border-radius:var(--radius-pill);font-family:var(--font-ui);font-size:0.6875rem;font-weight:600;border:1px solid transparent;white-space:nowrap}
.sector-card .mig-st-pill.st-new_main{background:var(--up-bg);color:var(--up-ink);border-color:color-mix(in srgb,var(--up-solid) 48%,transparent)}
.sector-card .mig-st-pill.st-keep_strong{background:var(--accent-bg);color:var(--accent-ink);border-color:color-mix(in srgb,var(--accent-solid) 48%,transparent)}
.sector-card .mig-st-pill.st-latent{background:var(--warn-bg);color:var(--warn-ink);border-color:color-mix(in srgb,var(--warn-solid) 55%,transparent)}
.sector-card .mig-st-pill.st-exit_main{background:var(--down-bg);color:var(--down-ink);border-color:color-mix(in srgb,var(--down-solid) 48%,transparent)}
.sector-card .mig-st-pill.st-normal,.sector-card .mig-st-pill.st-uncomparable{background:var(--card2);color:var(--dim);border-color:var(--line-soft)}

.sector-card .mig-mini-hd{display:flex;align-items:center;gap:0.375rem;flex-wrap:wrap;margin-bottom:0.4375rem}
.sector-card .mig-mini-nm{font-family:var(--font-ui);font-size:0.9375rem;font-weight:700;color:var(--fg-strong)}
.sector-card .mig-hero-jump{display:flex;align-items:baseline;gap:0.5rem;flex-wrap:wrap;padding:0.4375rem 0.625rem;border-radius:var(--radius-sm);background:var(--card2);border:1px solid var(--line-soft);font-family:var(--font-mono);font-variant-numeric:tabular-nums}
.sector-card .mig-hj-main{font-size:1.25rem;font-weight:700;color:var(--fg-strong)}
.sector-card .mig-hj-delta{font-size:0.9375rem;font-weight:700}
.sector-card .mig-mini-kpis{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:0.375rem;margin-top:0.4375rem}
.sector-card .mig-stair-wrap{margin-top:0.5rem;padding-top:0.4375rem;border-top:1px dashed var(--line-soft)}
.sector-card .mig-stair-5d{display:grid;grid-template-columns:repeat(5,minmax(0,1fr));gap:0.35rem;margin-top:0.3rem;align-items:end}
.sector-card .mig-scol{display:flex;flex-direction:column;align-items:center;gap:0.15rem}
.sector-card .mig-strack{width:100%;height:2.1rem;display:flex;align-items:flex-end;background:var(--card2);border-radius:var(--radius-sm);padding:0.125rem}
.sector-card .mig-sbar{width:100%;border-radius:var(--radius-sm);background:var(--accent-solid)}
.sector-card .mig-sbar.hi{background:var(--up-solid)}
.sector-card .mig-sbar.lo{background:var(--down-solid)}

.sector-card .mig-mat-hd{display:flex;align-items:center;justify-content:space-between;gap:0.5rem;margin-bottom:0.4375rem;font-family:var(--font-ui);font-size:0.8125rem;font-weight:700;color:var(--fg-strong)}
.sector-card .mig-mat-grid{display:grid;grid-template-columns:3.8rem repeat(4,minmax(0,1fr));gap:0.25rem;align-items:stretch}
.sector-card .mig-mat-lbl{display:flex;align-items:center;justify-content:center;font-family:var(--font-mono);font-size:0.6875rem;color:var(--dim);font-variant-numeric:tabular-nums;padding:0.2rem}
.sector-card .mig-mat-cell{display:flex;flex-direction:column;align-items:center;justify-content:center;padding:0.375rem 0.2rem;border-radius:var(--radius-sm);border:1px solid var(--line-soft);background:var(--card2);color:var(--fg);cursor:pointer;font-family:var(--font-mono);font-variant-numeric:tabular-nums;transition:border-color var(--fx-fast) var(--ease-out),transform var(--fx-fast) var(--ease-press)}
.sector-card .mig-mat-cell b{font-size:0.875rem;font-weight:700;color:var(--fg-strong)}
.sector-card .mig-mat-cell small{font-family:var(--font-ui);font-size:0.6875rem;color:var(--dim)}
.sector-card .mig-mat-cell.up-1{background:color-mix(in srgb,var(--up-solid) 8%,var(--card))}
.sector-card .mig-mat-cell.up-2{background:color-mix(in srgb,var(--up-solid) 14%,var(--card))}
.sector-card .mig-mat-cell.up-3{background:color-mix(in srgb,var(--up-solid) 21%,var(--card))}
.sector-card .mig-mat-cell.dn-1{background:color-mix(in srgb,var(--down-solid) 8%,var(--card))}
.sector-card .mig-mat-cell.dn-2{background:color-mix(in srgb,var(--down-solid) 14%,var(--card))}
.sector-card .mig-mat-cell.dn-3{background:color-mix(in srgb,var(--down-solid) 21%,var(--card))}
.sector-card .mig-mat-cell.diag{background:color-mix(in srgb,var(--accent-solid) 9%,var(--card))}
.sector-card .mig-mat-cell:hover,.sector-card .mig-mat-cell.is-on{border-color:var(--accent);box-shadow:inset 0 0 0 1px var(--accent)}

.sector-card .mig-tbl-hd{display:flex;align-items:center;justify-content:space-between;gap:0.5rem;flex-wrap:wrap;margin-bottom:0.5rem}
.sector-card .mig-tbl-wrap{overflow-x:auto}
.sector-card .mig-tbl{width:100%;border-collapse:collapse;font-family:var(--font-ui);font-size:0.8125rem;font-variant-numeric:tabular-nums}
.sector-card .mig-tbl th{padding:0.4375rem 0.5rem;text-align:right;font-size:0.6875rem;font-weight:600;color:var(--dim);background:var(--card2);border-bottom:1px solid var(--line);white-space:nowrap;user-select:none}
.sector-card .mig-tbl th:first-child,.sector-card .mig-tbl td:first-child{text-align:left}
.sector-card .mig-tbl th.is-sort{cursor:pointer}
.sector-card .mig-tbl th.is-sort:hover,.sector-card .mig-tbl th.is-on{color:var(--accent)}
.sector-card .mig-tbl td{padding:0.4375rem 0.5rem;text-align:right;border-bottom:1px solid var(--line-soft);font-family:var(--font-mono);white-space:nowrap}
.sector-card .mig-tbl td:first-child{font-family:var(--font-ui)}
.sector-card .mig-row{cursor:pointer;transition:background var(--fx-fast) var(--ease-out)}
.sector-card .mig-row:hover{background:color-mix(in srgb,var(--accent-solid) 7%,transparent)}
.sector-card .mig-row.is-sel{background:var(--accent-bg)}
.sector-card .mig-nm-cell{display:flex;align-items:center;gap:0.35rem;flex-wrap:wrap}
.sector-card .mig-pager{display:flex;align-items:center;justify-content:space-between;gap:0.5rem;flex-wrap:wrap;margin-top:0.5625rem;font-family:var(--font-ui);font-size:0.75rem;color:var(--dim);font-variant-numeric:tabular-nums}
.sector-card .mig-pg-btns{display:inline-flex;align-items:center;gap:0.35rem}

.sector-card .panels.is-full-single{grid-template-columns:minmax(0,1fr)}
.sector-card .panels.is-full-single .col-hd,.sector-card .panels.is-full-single .row-hd{grid-template-columns:2.1rem 1.8rem minmax(9rem,1.4fr) 3.6rem 3.8rem 4rem 4rem 4rem 5rem 3.4rem 0.9rem;gap:0.5rem}

@container (max-width:1079px){
  .sector-card .ml-workbench{grid-template-columns:minmax(0,1fr)}
  .sector-card .ml-detail-dock.has-inline-host{display:none}
  .sector-card .ml-inline-isp.is-open{display:block}
  .sector-card .mig-stage-grid{grid-template-columns:minmax(0,1fr)}
  .sector-card .sec-bento-strip{grid-template-columns:minmax(0,1fr)}
}
@container (max-width:680px){
  .sector-card .isp-audit-grid{grid-template-columns:minmax(0,1fr)}
  .sector-card .isp-col-hd,.sector-card .isp-stk-row{grid-template-columns:minmax(4.8rem,1fr) 3.4rem 3.9rem}
  .sector-card .isp-stk-amt{display:none}
}
html[data-userfx="off"] .sector-card .sec-val-drawer{animation:none}
html[data-userfx="off"] .sector-card .sec-val-btn,html[data-userfx="off"] .sector-card .svd-close,html[data-userfx="off"] .sector-card .sec-bento-card,html[data-userfx="off"] .sector-card .ml-dive-btn,html[data-userfx="off"] .sector-card .isp-sub-btn,html[data-userfx="off"] .sector-card .isp-stk-row,html[data-userfx="off"] .sector-card .isp-stk-link,html[data-userfx="off"] .sector-card .mig-mat-cell,html[data-userfx="off"] .sector-card .mig-row{transition:none}
@media (prefers-reduced-motion:reduce){
  .sector-card .sec-val-drawer{animation:none}
  .sector-card .sec-val-btn,.sector-card .svd-close,.sector-card .sec-bento-card,.sector-card .ml-dive-btn,.sector-card .isp-sub-btn,.sector-card .isp-stk-row,.sector-card .isp-stk-link,.sector-card .mig-mat-cell,.sector-card .mig-row{transition:none}
}
`;

export function ensureSectorV2Css(doc) {
  const d = doc || (typeof document !== 'undefined' ? document : null);
  if (!d) return;
  const old = d.getElementById(V2_STYLE_ID);
  if (old) {
    if (old.textContent !== SECTOR_V2_CSS) old.textContent = SECTOR_V2_CSS;
    return;
  }
  d.head.appendChild(Object.assign(d.createElement('style'), { id: V2_STYLE_ID, textContent: SECTOR_V2_CSS }));
}
