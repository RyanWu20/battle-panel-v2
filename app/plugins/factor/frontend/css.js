// factor 工作台 V1.9 · 纯语义 Token 样式表（估值页面微舱风格、零裸色、零::-webkit-scrollbar、全>=0.6875rem字阶、0.0px锁高零抖动 · <= 280 行）
const FW_STYLE_ID = 'factor-workbench-v1-css';

export const FACTOR_CSS = `
.fw-root{--fw-bar-w:0%;display:flex;flex-direction:column;gap:var(--d-gap);min-width:0;color:var(--fg);font-family:var(--font-ui);font-size:0.8125rem;line-height:1.5;container-type:inline-size;container-name:fw-stage}
.fw-num{font-family:var(--font-mono);font-variant-numeric:tabular-nums}
.fw-up{color:var(--up-ink)} .fw-down{color:var(--down-ink)} .fw-warn{color:var(--warn-ink)} .fw-dim{color:var(--dim)}

.fw-topbar{display:flex;align-items:center;justify-content:space-between;gap:0.625rem;flex-wrap:wrap;padding:0.4375rem 0.875rem;border-radius:var(--radius-lg);background:var(--card);border:var(--border-w) var(--border-style) var(--border-color);box-shadow:var(--shadow-card),var(--card-hairline)}
.fw-top-l,.fw-top-r{display:flex;align-items:center;gap:0.5rem;flex-wrap:wrap}
.fw-top-r{margin-left:auto}
.fw-brand{margin:0;font-size:0.9375rem;font-weight:700;color:var(--fg-strong);white-space:nowrap}
.fw-modes{display:inline-flex;align-items:center;gap:0.25rem;padding:0.1875rem;border-radius:var(--radius-pill);background:var(--card2);border:1px solid var(--line-soft);flex-wrap:wrap}
.fw-mode-btn{display:inline-flex;align-items:center;gap:0.3125rem;padding:0.25rem 0.75rem;border:0;border-radius:var(--radius-pill);background:transparent;color:var(--dim);font-family:var(--font-ui);font-size:0.75rem;font-weight:600;cursor:pointer;transition:background var(--fx-fast) var(--ease-standard),color var(--fx-fast) var(--ease-standard),transform var(--fx-fast) var(--ease-press)}
.fw-mode-btn:hover:not(.is-on){color:var(--fg-strong);background:color-mix(in srgb,var(--accent) 10%,transparent)}
.fw-mode-btn.is-on{background:var(--accent-bg);color:var(--accent-ink);box-shadow:inset 0 0 0 1px color-mix(in srgb,var(--accent) 44%,transparent)}
.fw-badge-cnt{display:inline-flex;align-items:center;justify-content:center;min-width:1.125rem;height:1.0625rem;padding:0 0.3125rem;border-radius:var(--radius-pill);background:color-mix(in srgb,var(--fg) 10%,transparent);font-family:var(--font-mono);font-size:0.6875rem;font-variant-numeric:tabular-nums}
.fw-badge-cnt.is-alert{background:var(--up-bg);color:var(--up-ink);border:1px solid color-mix(in srgb,var(--up-solid) 45%,transparent)}

.fw-pill-info{display:inline-flex;align-items:center;gap:0.3125rem;padding:0.1875rem 0.625rem;border-radius:var(--radius-pill);background:var(--card2);border:1px solid var(--line);font-size:0.6875rem;color:var(--dim);font-variant-numeric:tabular-nums;white-space:nowrap}
.fw-pill-info b{color:var(--fg-strong);font-weight:600}
.fw-pill-info.is-replay{background:var(--warn-bg);color:var(--warn-ink);border-color:color-mix(in srgb,var(--warn-solid) 45%,transparent)}

.fw-btn,.fw-chip{display:inline-flex;align-items:center;justify-content:center;gap:0.25rem;border-radius:var(--radius-pill);border:1px solid var(--line);background:var(--card2);color:var(--fg);font-family:var(--font-ui);font-size:0.75rem;padding:0.25rem 0.6875rem;cursor:pointer;white-space:nowrap;transition:background var(--fx-fast) var(--ease-standard),color var(--fx-fast) var(--ease-standard),border-color var(--fx-fast) var(--ease-standard),transform var(--fx-fast) var(--ease-press)}
.fw-chip{font-size:0.6875rem;padding:0.1875rem 0.5625rem}
.fw-btn:hover:not(:disabled),.fw-chip:hover:not(:disabled){border-color:var(--accent);background:var(--card3);color:var(--fg-strong)}
.fw-btn:active:not(:disabled),.fw-chip:active:not(:disabled),.fw-mode-btn:active,.fw-ing:active,.fw-dish:active,.fw-stall-hd:active,.fw-bchip:active,.fw-role-btn:active,.fw-pb-cap:active,.fw-pool-cap:active,.fw-plat-cell:active{transform:scale(0.985)}
.fw-btn:focus-visible,.fw-chip:focus-visible,.fw-mode-btn:focus-visible,.fw-inp:focus-visible,.fw-sel:focus-visible,.fw-ta:focus-visible,.fw-ing:focus-visible,.fw-dish:focus-visible,.fw-stall-hd:focus-visible,.fw-bchip:focus-visible,.fw-role-btn:focus-visible,.fw-pack-item:focus-visible,.fw-pb-cap:focus-visible,.fw-pool-cap:focus-visible,.fw-plat-cell:focus-visible{outline:none;box-shadow:var(--focus-ring);border-color:var(--accent)}
.fw-btn:disabled,.fw-chip:disabled{opacity:0.5;cursor:not-allowed}
.fw-btn.is-pri{background:var(--accent-bg);border-color:color-mix(in srgb,var(--accent) 48%,var(--line));color:var(--accent-ink);font-weight:600}
.fw-btn.is-pri:hover:not(:disabled){background:color-mix(in srgb,var(--accent) 20%,var(--card2))}
.fw-btn.is-ok{background:var(--up-bg);border-color:color-mix(in srgb,var(--up-solid) 48%,var(--line));color:var(--up-ink);font-weight:600}
.fw-btn.is-cta{flex:1 1 auto;padding:0.4375rem 0.875rem;font-size:0.8125rem;font-weight:700;background:var(--accent-solid);border-color:var(--accent-solid);color:var(--accent-on)}
.fw-btn.is-cta:hover:not(:disabled){background:color-mix(in srgb,var(--accent-solid) 86%,var(--fg-strong));color:var(--accent-on)}
.fw-btn.is-cta.is-dirty{box-shadow:0 0 0 2px color-mix(in srgb,var(--accent) 30%,transparent)}
.fw-chip.is-on{background:var(--accent-bg);border-color:color-mix(in srgb,var(--accent) 52%,var(--line));color:var(--accent-ink);font-weight:700}

.fw-grid{display:grid;grid-template-columns:minmax(0,58fr) minmax(0,42fr);gap:var(--d-gap);align-items:start}
.fw-card{display:flex;flex-direction:column;gap:0.5625rem;padding:0.75rem 0.875rem;border-radius:var(--radius-lg);background:var(--card);border:var(--border-w) var(--border-style) var(--border-color);box-shadow:var(--shadow-card),var(--card-hairline);min-width:0}
.fw-right-col{display:flex;flex-direction:column;gap:0.625rem;min-width:0}
.fw-receipt-sticky{position:sticky;top:0.5rem;z-index:4}
.fw-dock{position:sticky;top:0.5rem;min-width:0}

/* 估值页面风格 · 左货架三层微舱 */
.fw-shelves-stack{display:flex;flex-direction:column;gap:0.4375rem}
.fw-bento-cabin{display:flex;flex-direction:column;gap:0.375rem;padding:0.5rem 0.6875rem;border-radius:var(--radius-md);border:1px solid color-mix(in srgb,var(--accent) 26%,var(--line));background:linear-gradient(180deg,color-mix(in srgb,var(--accent) 8%,var(--card)) 0%,var(--card) 58%);min-width:0}
.fw-bento-cabin.is-sub-cabin{border-color:var(--line-soft);background:var(--card2)}
.fw-bento-cabin.is-disabled{opacity:0.72;border-style:dashed}
.fw-bento-cabin.has-exits{border-color:color-mix(in srgb,var(--up-solid) 44%,var(--line));background:color-mix(in srgb,var(--up-bg) 22%,var(--card2))}
.fw-twin-row{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:0.4375rem;align-items:stretch}
.fw-gate-drawer,.fw-exit-drawer{display:flex;flex-direction:column;gap:0.375rem;padding:0.5rem 0.6875rem;border-radius:var(--radius-md);border:1px solid color-mix(in srgb,var(--accent) 32%,var(--line));background:var(--card2)}
.fw-exit-groups{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:0.5rem}
.fw-exit-grp{display:flex;flex-direction:column;gap:0.3125rem;padding:0.4375rem 0.5rem;border-radius:var(--radius-sm);background:var(--card);border:1px solid var(--line-soft);min-width:0}
.fw-exit-grid3{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:0.3125rem}
.fw-bento-hd{display:flex;align-items:center;justify-content:space-between;gap:0.5rem;flex-wrap:nowrap;min-height:1.5rem}
.fw-bento-title{display:inline-flex;align-items:center;gap:0.375rem;font-size:0.75rem;font-weight:700;color:var(--fg-strong);white-space:nowrap}
.fw-bento-step{display:inline-flex;align-items:center;justify-content:center;width:1.125rem;height:1.125rem;border-radius:var(--radius-pill);background:var(--accent-bg);color:var(--accent-ink);font-family:var(--font-mono);font-size:0.6875rem;font-weight:700}
.fw-bento-sub{font-size:0.6875rem;color:var(--dim);overflow:hidden;text-overflow:ellipsis;white-space:nowrap;min-width:0}

.fw-pool-row{display:flex;align-items:center;justify-content:space-between;gap:0.375rem;flex-wrap:wrap}
.fw-pool-strip{display:flex;align-items:center;gap:0.3125rem;flex-wrap:wrap}
.fw-pool-cap{display:inline-flex;align-items:center;gap:0.3125rem;height:1.75rem;padding:0 0.625rem;border-radius:var(--radius-pill);border:1px solid var(--line);background:var(--card);color:var(--fg);font-family:var(--font-ui);font-size:0.75rem;font-weight:600;cursor:pointer;white-space:nowrap;transition:background var(--fx-fast) var(--ease-standard),border-color var(--fx-fast) var(--ease-standard)}
.fw-pool-cap:hover:not(.is-locked){border-color:var(--accent);background:var(--card3)}
.fw-pool-cap.is-on{background:var(--accent-bg);border-color:color-mix(in srgb,var(--accent) 54%,var(--line));color:var(--accent-ink);box-shadow:inset 0 0 0 1px color-mix(in srgb,var(--accent) 26%,transparent)}
.fw-pool-cap.is-locked{border-style:dashed;opacity:0.72}
.fw-pool-cnt{font-family:var(--font-mono);font-size:0.6875rem;font-weight:700;color:var(--fg-strong);font-variant-numeric:tabular-nums}
.fw-pool-cap.is-on .fw-pool-cnt{color:var(--accent-ink)}
.fw-norm-seg{display:inline-flex;align-items:center;gap:0.125rem;padding:0.125rem;border-radius:var(--radius-pill);background:var(--card2);border:1px solid var(--line-soft)}
.fw-norm-seg.is-muted{opacity:0.52}
.fw-norm-btn{border:0;border-radius:var(--radius-pill);background:transparent;color:var(--dim);font-family:var(--font-ui);font-size:0.6875rem;padding:0.125rem 0.5rem;cursor:pointer}
.fw-norm-btn.is-on{background:var(--card);color:var(--fg-strong);font-weight:600;box-shadow:inset 0 0 0 1px var(--line)}

.fw-pb-grid{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:0.3125rem}
.fw-pb-cap{display:flex;align-items:center;justify-content:space-between;gap:0.25rem;height:1.875rem;padding:0 0.5625rem;border-radius:var(--radius-sm);border:1px solid var(--line-soft);background:var(--card);color:var(--fg);font-family:var(--font-ui);font-size:0.75rem;font-weight:600;cursor:pointer;min-width:0;transition:background var(--fx-fast) var(--ease-standard),border-color var(--fx-fast) var(--ease-standard)}
.fw-pb-cap:hover{border-color:var(--accent);background:var(--card3)}
.fw-pb-cap.is-on{background:var(--accent-bg);border-color:color-mix(in srgb,var(--accent) 55%,var(--line));color:var(--accent-ink);box-shadow:inset 0 0 0 1px color-mix(in srgb,var(--accent) 26%,transparent)}
.fw-pb-name{display:block;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;min-width:0}
.fw-pb-htag{font-family:var(--font-mono);font-size:0.6875rem;color:var(--dim);font-variant-numeric:tabular-nums;flex-shrink:0}
.fw-pb-cap.is-on .fw-pb-htag{color:var(--accent-ink)}

/* 毛玻璃直选下拉菜单（仅用于带 ▾ 的菜单按钮） */
.fw-pop-wrap{position:relative;display:inline-flex}
.fw-pop-menu{position:absolute;right:0;top:calc(100% + 0.25rem);z-index:20;min-width:15.5rem;max-width:21rem;max-height:15rem;overflow-y:auto;display:flex;flex-direction:column;gap:0.1875rem;padding:0.375rem;border-radius:var(--radius-md);background:color-mix(in srgb,var(--card) 92%,var(--bg));backdrop-filter:blur(12px);border:1px solid color-mix(in srgb,var(--accent) 36%,var(--line));box-shadow:var(--shadow-card)}
.fw-pop-item{display:flex;align-items:center;justify-content:space-between;gap:0.5rem;width:100%;padding:0.3125rem 0.5rem;border:0;border-radius:var(--radius-sm);background:transparent;color:var(--fg);font-family:var(--font-ui);font-size:0.75rem;text-align:left;cursor:pointer}
.fw-pop-item:hover{background:var(--card3);color:var(--fg-strong)}
.fw-pop-item.is-on{background:var(--accent-bg);color:var(--accent-ink);font-weight:600}

.fw-gate-strip{display:flex;align-items:center;justify-content:space-between;gap:0.5rem;padding:0.375rem 0.6875rem;border-radius:var(--radius-md);border:1px solid var(--line-soft);background:var(--card2);min-height:2.125rem}
.fw-gate-strip.has-gates{border-color:color-mix(in srgb,var(--warn-solid) 42%,var(--line));background:color-mix(in srgb,var(--warn-bg) 26%,var(--card2))}
.fw-gate-sum{display:flex;align-items:center;gap:0.375rem;flex-wrap:nowrap;overflow:hidden;min-width:0}
.fw-gate-grid5{display:grid;grid-template-columns:repeat(5,minmax(0,1fr));gap:0.375rem}

.fw-ctrl-box{display:flex;flex-direction:column;gap:0.4375rem;padding:0.5625rem 0.6875rem;border-radius:var(--radius-md);background:var(--card2);border:1px solid var(--line-soft)}
.fw-ctrl-row{display:flex;align-items:center;gap:0.375rem;flex-wrap:wrap}
.fw-ctrl-lbl{font-size:0.6875rem;font-weight:600;color:var(--dim);min-width:3.6rem}

.fw-stall{border:1px solid var(--line-soft);border-radius:var(--radius-md);overflow:hidden;background:var(--card)}
.fw-stall-hd{display:flex;align-items:center;justify-content:space-between;gap:0.5rem;width:100%;padding:0.375rem 0.6875rem;border:0;background:var(--table-head-bg);color:var(--fg-strong);font-family:var(--font-ui);font-size:0.75rem;font-weight:700;cursor:pointer;text-align:left}
.fw-stall-hd:hover{background:var(--card3)}
.fw-stall-grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(12.6rem,1fr));gap:0.375rem;padding:0.4375rem}
.fw-ing{display:flex;flex-direction:column;gap:0.125rem;padding:0.375rem 0.5625rem;border-radius:var(--radius-md);background:var(--card2);border:1px solid var(--line-soft);text-align:left;font-family:var(--font-ui);color:var(--fg);cursor:pointer;min-width:0;transition:background var(--fx-fast) var(--ease-standard),border-color var(--fx-fast) var(--ease-standard)}
.fw-ing:hover{border-color:var(--accent);background:var(--card3)}
.fw-ing.is-sel{background:var(--accent-bg);border-color:color-mix(in srgb,var(--accent) 56%,var(--line));box-shadow:inset 0 0 0 1px color-mix(in srgb,var(--accent) 28%,transparent)}
.fw-ing.is-gate,.fw-ing.is-exit{padding:0.3125rem 0.5rem}
.fw-ing.is-gate.is-sel{background:var(--warn-bg);border-color:color-mix(in srgb,var(--warn-solid) 60%,var(--line))}
.fw-ing.is-exit.is-sel{background:var(--up-bg);border-color:color-mix(in srgb,var(--up-solid) 56%,var(--line))}
.fw-ing.is-locked{border-style:dashed;border-color:var(--line);background:color-mix(in srgb,var(--card2) 70%,var(--card));opacity:0.86}
.fw-ing.is-locked.is-open{border-color:var(--accent-solid);opacity:1;background:var(--card2)}
.fw-ing-top{display:flex;align-items:center;justify-content:space-between;gap:0.3125rem;min-width:0}
.fw-ing-name{font-size:0.75rem;font-weight:700;color:var(--fg-strong);display:block;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;min-width:0}
.fw-ing-note{font-size:0.6875rem;color:var(--dim);line-height:1.38;display:block;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;min-width:0}
.fw-fresh-txt{font-size:0.6875rem;color:var(--dim);white-space:nowrap;flex-shrink:0}
.fw-fresh-txt.is-fresh{color:var(--accent-ink);font-weight:600}

.fw-unlock-box{display:flex;flex-direction:column;gap:0.3125rem;margin:0 0.5rem 0.5rem;padding:0.5625rem 0.75rem;border-radius:var(--radius-md);background:var(--card2);border:1px dashed color-mix(in srgb,var(--accent) 52%,var(--line));font-size:0.75rem}
.fw-unlock-code{font-family:var(--font-ui);font-size:0.6875rem;padding:0.125rem 0.4375rem;border-radius:var(--radius-sm);background:var(--card);border:1px solid var(--line-soft);color:var(--accent-ink);font-weight:600}

.fw-tag{display:inline-flex;align-items:center;padding:0.0625rem 0.375rem;border-radius:var(--radius-sm);background:var(--card);border:1px solid var(--line);font-size:0.6875rem;color:var(--dim);white-space:nowrap;flex-shrink:0}
.fw-tag.is-hot{background:var(--up-bg);color:var(--up-ink);border-color:color-mix(in srgb,var(--up-solid) 42%,transparent);font-weight:600}
.fw-tag.is-fresh{background:var(--accent-bg);color:var(--accent-ink);border-color:color-mix(in srgb,var(--accent) 40%,transparent)}
.fw-tag.is-warn{background:var(--warn-bg);color:var(--warn-ink);border-color:color-mix(in srgb,var(--warn-solid) 42%,transparent)}
.fw-tag.is-miss{background:var(--card);color:var(--dim);border-style:dashed}

/* 右栏 · 当前配方检查单 */
.fw-basket{display:flex;flex-direction:column;gap:0.375rem;padding:0.5625rem 0.6875rem;border-radius:var(--radius-md);background:var(--card2);border:1px solid var(--line)}
.fw-basket.is-receipt{border-color:color-mix(in srgb,var(--accent) 30%,var(--line));background:linear-gradient(180deg,color-mix(in srgb,var(--accent) 7%,var(--card)) 0%,var(--card) 65%);box-shadow:var(--shadow-card)}
.fw-rcp-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:0.3125rem}
.fw-rcp-slot{display:flex;align-items:center;justify-content:space-between;gap:0.3125rem;padding:0.25rem 0.5rem;border-radius:var(--radius-sm);background:var(--card2);border:1px solid var(--line-soft);min-width:0}
.fw-rcp-val{font-size:0.75rem;font-weight:700;color:var(--fg-strong);display:block;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;min-width:0}
.fw-blayer{display:flex;flex-direction:column;gap:0.25rem;padding:0.3125rem 0.5rem;border-radius:var(--radius-sm);background:var(--card);border:1px solid var(--line-soft)}
.fw-warn-box{border-color:color-mix(in srgb,var(--down-solid) 42%,var(--line))}
.fw-cap-list{display:flex;flex-direction:column;gap:0.3125rem}
.fw-cap-row{display:flex;align-items:center;gap:0.375rem;flex-wrap:wrap;padding:0.25rem 0.4375rem;border-radius:var(--radius-sm);background:var(--card);border:1px solid var(--line-soft)}
.fw-cap-row.is-bad{background:color-mix(in srgb,var(--down-bg) 38%,var(--card));border-color:color-mix(in srgb,var(--down-solid) 36%,var(--line-soft))}
.fw-cap-pill{display:inline-flex;align-items:center;padding:0.125rem 0.4375rem;border-radius:var(--radius-pill);background:var(--card2);border:1px solid var(--line);font-family:var(--font-mono);font-size:0.6875rem;font-weight:600;color:var(--fg-strong);font-variant-numeric:tabular-nums}
.fw-cap-pill.is-ok{background:var(--up-bg);color:var(--up-ink);border-color:color-mix(in srgb,var(--up-solid) 42%,transparent)}
.fw-cap-pill.is-bad{background:var(--down-bg);color:var(--down-ink);border-color:color-mix(in srgb,var(--down-solid) 42%,transparent)}
.fw-bitem{display:inline-flex;align-items:center;border-radius:var(--radius-pill);background:var(--accent-bg);border:1px solid color-mix(in srgb,var(--accent) 45%,transparent);overflow:hidden}
.fw-bitem.is-gate-pill{background:var(--warn-bg);border-color:color-mix(in srgb,var(--warn-solid) 48%,transparent)}
.fw-bitem.is-exit-pill{background:var(--up-bg);border-color:color-mix(in srgb,var(--up-solid) 48%,transparent)}
.fw-role-btn{border:0;border-right:1px solid color-mix(in srgb,var(--accent) 30%,transparent);background:color-mix(in srgb,var(--accent) 14%,var(--card));color:var(--fg-strong);font-family:var(--font-ui);font-size:0.6875rem;font-weight:700;padding:0.125rem 0.375rem;cursor:pointer}
.fw-role-btn:hover{background:var(--accent-solid);color:var(--accent-on)}
.fw-bchip{display:inline-flex;align-items:center;gap:0.25rem;padding:0.125rem 0.4375rem;border:0;background:transparent;color:var(--accent-ink);font-family:var(--font-ui);font-size:0.6875rem;font-weight:600;cursor:pointer}
.fw-bitem.is-gate-pill .fw-bchip{color:var(--warn-ink)}
.fw-bitem.is-exit-pill .fw-bchip{color:var(--up-ink)}
.fw-bchip:hover{background:var(--down-bg);color:var(--down-ink)}
.fw-note{padding:0.3125rem 0.5rem;border-radius:var(--radius-sm);font-size:0.6875rem;line-height:1.42;border:1px solid var(--line-soft);background:var(--card)}
.fw-note.is-warn{background:var(--warn-bg);color:var(--warn-ink);border-color:color-mix(in srgb,var(--warn-solid) 42%,transparent)}
.fw-note.is-ok{background:var(--up-bg);color:var(--up-ink);border-color:color-mix(in srgb,var(--up-solid) 40%,transparent)}

/* 四步/五步提纯瀑布 + 离场风控体检 + 3x3 深度高原矩阵 */
.fw-wf-grid{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:0.3125rem}
.fw-wf-grid.is-five{grid-template-columns:repeat(5,minmax(0,1fr))}
.fw-exit-health{display:flex;flex-direction:column;gap:0.375rem;padding:0.5rem 0.625rem;border-radius:var(--radius-md);background:var(--card2);border:1px solid color-mix(in srgb,var(--up-solid) 34%,var(--line))}
.fw-wf-step{display:flex;flex-direction:column;gap:0.125rem;padding:0.3125rem 0.4375rem;border-radius:var(--radius-sm);background:var(--card);border:1px solid var(--line-soft);font-variant-numeric:tabular-nums;min-width:0}
.fw-wf-step.is-final{border-color:color-mix(in srgb,var(--accent) 48%,var(--line));background:color-mix(in srgb,var(--accent-bg) 32%,var(--card))}
.fw-wf-lbl{font-size:0.6875rem;color:var(--dim);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.fw-wf-val{font-family:var(--font-mono);font-size:0.8125rem;font-weight:700;color:var(--fg-strong)}

.fw-plat-box{display:flex;flex-direction:column;gap:0.4375rem;padding:0.625rem 0.6875rem;border-radius:var(--radius-md);border:1px solid color-mix(in srgb,var(--accent) 34%,var(--line));background:linear-gradient(180deg,color-mix(in srgb,var(--accent) 7%,var(--card)) 0%,var(--card) 62%)}
.fw-plat-grid{display:grid;grid-template-columns:4.5rem repeat(3,minmax(0,1fr));gap:0.3125rem;align-items:stretch}
.fw-plat-hdr{display:flex;align-items:center;justify-content:center;font-size:0.6875rem;font-weight:700;color:var(--dim);text-align:center;padding:0.1875rem}
.fw-plat-rowlbl{display:flex;align-items:center;font-family:var(--font-mono);font-size:0.6875rem;font-weight:700;color:var(--fg-strong);padding:0 0.25rem}
.fw-plat-cell{display:flex;flex-direction:column;align-items:center;justify-content:center;gap:0.0625rem;padding:0.3125rem 0.25rem;border-radius:var(--radius-sm);border:1px solid var(--line-soft);background:var(--card2);cursor:pointer;font-family:var(--font-mono);font-variant-numeric:tabular-nums;transition:border-color var(--fx-fast) var(--ease-standard)}
.fw-plat-cell:hover{border-color:var(--accent)}
.fw-plat-cell.is-pos{background:color-mix(in srgb,var(--up-bg) 52%,var(--card));border-color:color-mix(in srgb,var(--up-solid) 36%,var(--line-soft))}
.fw-plat-cell.is-neg{background:color-mix(in srgb,var(--down-bg) 38%,var(--card));border-color:color-mix(in srgb,var(--down-solid) 30%,var(--line-soft))}
.fw-plat-cell.is-cur{box-shadow:inset 0 0 0 1.5px var(--accent-solid)}
.fw-plat-num{font-size:0.8125rem;font-weight:700;color:var(--fg-strong)}
.fw-plat-sub{font-size:0.6875rem;color:var(--dim)}

@keyframes fwCorePulse{0%,100%{transform:scale(1);opacity:0.92}50%{transform:scale(1.02);opacity:1}}
@keyframes fwCardFlip{0%{opacity:0;transform:perspective(600px) rotateX(-8deg) translateY(5px)}100%{opacity:1;transform:perspective(600px) rotateX(0) translateY(0)}}
.fw-theater{display:flex;flex-direction:column;gap:0.5rem;padding:0.75rem;border-radius:var(--radius-md);background:var(--card);border:1px solid color-mix(in srgb,var(--accent) 42%,var(--line))}
.fw-th-core{display:flex;align-items:center;justify-content:center;gap:0.5rem;padding:0.5625rem;border-radius:var(--radius-md);background:var(--accent-bg);border:1px solid color-mix(in srgb,var(--accent) 48%,transparent);color:var(--accent-ink);font-weight:700;animation:fwCorePulse calc(var(--fx-slow) * 3) var(--ease-standard) infinite}
.fw-th-step{display:flex;align-items:center;gap:0.375rem;font-size:0.6875rem;color:var(--dim);padding:0.1875rem 0.375rem;border-radius:var(--radius-sm)}
.fw-th-step.is-act{color:var(--fg-strong);font-weight:600;background:var(--card2)}
.fw-th-quip{padding:0.375rem 0.5625rem;border-radius:var(--radius-sm);background:var(--card2);border-left:3px solid var(--accent-solid);font-size:0.6875rem;color:var(--fg)}

.fw-dish-list{display:flex;flex-direction:column;gap:0.5rem}
.fw-dish{display:flex;flex-direction:column;gap:0.375rem;padding:0.5625rem 0.6875rem;border-radius:var(--radius-md);background:var(--card2);border:1px solid var(--line);cursor:pointer;text-align:left;transition:border-color var(--fx-fast) var(--ease-standard),background var(--fx-fast) var(--ease-standard)}
.fw-dish.is-flip{animation:fwCardFlip var(--fx-slow) var(--ease-out) both}
.fw-dish.is-flip[data-fw-stagger="1"]{animation-delay:var(--fx-fast)}
.fw-dish.is-flip[data-fw-stagger="2"]{animation-delay:var(--fx-base)}
.fw-dish:hover{border-color:var(--accent);background:var(--card3)}
.fw-dish.is-sel{border-color:var(--accent-solid);box-shadow:inset 0 0 0 1px var(--accent-solid);background:color-mix(in srgb,var(--accent-bg) 38%,var(--card2))}
.fw-dish-hd{display:flex;align-items:center;justify-content:space-between;gap:0.4375rem;flex-wrap:wrap}
.fw-stamp{display:inline-flex;align-items:center;padding:0.125rem 0.5rem;border-radius:var(--radius-pill);font-size:0.6875rem;font-weight:700;border:1px solid var(--line)}
.fw-stamp[data-grade="SIGNATURE"],.fw-stamp[data-tone="good"]{background:var(--up-bg);color:var(--up-ink);border-color:color-mix(in srgb,var(--up-solid) 50%,transparent)}
.fw-stamp[data-grade="HOMESTYLE"],.fw-stamp[data-tone="mild"]{background:var(--accent-bg);color:var(--accent-ink);border-color:color-mix(in srgb,var(--accent) 45%,transparent)}
.fw-stamp[data-grade="THIN_SAMPLE"],.fw-stamp[data-grade="OVERFIT_SUSPECT"],.fw-stamp[data-tone="neutral"]{background:var(--warn-bg);color:var(--warn-ink);border-color:color-mix(in srgb,var(--warn-solid) 48%,transparent)}
.fw-stamp[data-grade="DARK_CUISINE"],.fw-stamp[data-tone="bad"]{background:var(--down-bg);color:var(--down-ink);border-color:color-mix(in srgb,var(--down-solid) 45%,transparent)}
.fw-guard{padding:0.25rem 0.5rem;border-radius:var(--radius-sm);font-size:0.6875rem;font-family:var(--font-mono);font-variant-numeric:tabular-nums;background:var(--card);border:1px solid var(--line-soft);color:var(--fg)}
.fw-guard.is-bad{background:var(--warn-bg);color:var(--warn-ink);border-color:color-mix(in srgb,var(--warn-solid) 42%,transparent)}
.fw-guard.is-pass{background:var(--up-bg);color:var(--up-ink);border-color:color-mix(in srgb,var(--up-solid) 40%,transparent)}

.fw-kpis{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:0.375rem}
.fw-kpi{display:flex;flex-direction:column;gap:0.125rem;padding:0.375rem 0.5rem;border-radius:var(--radius-md);background:var(--card);border:1px solid var(--line-soft);font-variant-numeric:tabular-nums;min-width:0}
.fw-kpi span{font-size:0.6875rem;color:var(--dim)}
.fw-kpi b{font-family:var(--font-mono);font-size:0.875rem;font-weight:700;color:var(--fg-strong)}

.fw-viz-box,.fw-pet-box{display:flex;flex-direction:column;gap:0.4375rem;padding:0.625rem;border-radius:var(--radius-md);background:var(--card);border:1px solid var(--line)}
.fw-svg{display:block;width:100%;height:10rem}
.fw-bar-list{display:flex;flex-direction:column;gap:0.3125rem}
.fw-bar-row{display:grid;grid-template-columns:5.6rem minmax(0,1fr) 4.2rem;align-items:center;gap:0.4375rem;font-size:0.6875rem;font-variant-numeric:tabular-nums}
.fw-bar-track{height:0.4375rem;border-radius:var(--radius-pill);background:var(--card3);border:1px solid var(--line-soft);overflow:hidden}
.fw-bar-fill{display:block;height:100%;border-radius:var(--radius-pill);background:var(--accent-solid)}
.fw-bar-fill.is-up{background:var(--up-solid)} .fw-bar-fill.is-down{background:var(--down-solid)}

.fw-md-pre{margin:0;padding:0.5rem 0.625rem;border-radius:var(--radius-sm);background:var(--card2);border:1px solid var(--line-soft);font-family:var(--font-mono);font-size:0.6875rem;line-height:1.45;color:var(--fg);white-space:pre-wrap;word-break:break-word;max-height:9rem;overflow-y:auto}
.fw-form-row{display:flex;align-items:center;gap:0.4375rem;flex-wrap:wrap}
.fw-sel,.fw-inp,.fw-ta{padding:0.25rem 0.5rem;border-radius:var(--radius-sm);border:1px solid var(--line);background:var(--card);color:var(--fg-strong);font-family:var(--font-ui);font-size:0.75rem}
.fw-inp{flex:1 1 11rem;min-width:0}
.fw-ta{width:100%;min-height:4.25rem;font-family:var(--font-mono);font-size:0.6875rem;resize:vertical}

.fw-list-grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(17.5rem,1fr));gap:0.625rem}
.fw-slice-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:0.5rem}
.fw-pack-item{display:flex;flex-direction:column;gap:0.375rem;padding:0.6875rem 0.75rem;border-radius:var(--radius-md);background:var(--card2);border:1px solid var(--line);cursor:pointer;transition:border-color var(--fx-fast) var(--ease-standard)}
.fw-pack-item:hover,.fw-pack-item.is-sel{border-color:var(--accent)}
.fw-dojo-tbl,.fw-arena-tbl{width:100%;border-collapse:collapse;font-size:0.6875rem;font-family:var(--font-mono);font-variant-numeric:tabular-nums}
.fw-dojo-tbl th,.fw-dojo-tbl td,.fw-arena-tbl th,.fw-arena-tbl td{padding:0.28125rem 0.375rem;border-bottom:1px solid var(--line-soft);text-align:right}
.fw-dojo-tbl th:first-child,.fw-dojo-tbl td:first-child,.fw-arena-tbl th:first-child,.fw-arena-tbl td:first-child{text-align:left;font-family:var(--font-ui)}
.fw-arena-tbl tr.is-cur-row td{background:color-mix(in srgb,var(--accent-bg) 46%,var(--card))}

@container (max-width:1260px){ .fw-pb-grid,.fw-gate-grid5{grid-template-columns:repeat(2,minmax(0,1fr))} .fw-twin-row,.fw-exit-groups,.fw-exit-grid3{grid-template-columns:minmax(0,1fr)} }
@container (max-width:1079px){ .fw-grid,.fw-slice-grid,.fw-wf-grid,.fw-wf-grid.is-five,.fw-twin-row,.fw-exit-groups{grid-template-columns:minmax(0,1fr)} .fw-dock,.fw-receipt-sticky{position:static} }
@media (max-width:1079px){ .fw-grid,.fw-slice-grid,.fw-wf-grid,.fw-wf-grid.is-five,.fw-twin-row,.fw-exit-groups{grid-template-columns:minmax(0,1fr)} .fw-dock,.fw-receipt-sticky{position:static} }
html[data-userfx="off"] .fw-mode-btn,html[data-userfx="off"] .fw-btn,html[data-userfx="off"] .fw-chip,html[data-userfx="off"] .fw-ing,html[data-userfx="off"] .fw-dish,html[data-userfx="off"] .fw-pack-item,html[data-userfx="off"] .fw-th-core,html[data-userfx="off"] .fw-pb-cap,html[data-userfx="off"] .fw-pool-cap,html[data-userfx="off"] .fw-plat-cell{transition:none !important;animation:none !important;transform:none !important}
@media (prefers-reduced-motion:reduce){
  .fw-mode-btn,.fw-btn,.fw-chip,.fw-ing,.fw-dish,.fw-pack-item,.fw-th-core,.fw-pb-cap,.fw-pool-cap,.fw-plat-cell{transition:none !important;animation:none !important;transform:none !important}
}
`;

export function ensureFactorCss(doc) {
  const d = doc || (typeof document !== 'undefined' ? document : null);
  if (!d) return;
  const old = d.getElementById(FW_STYLE_ID);
  if (old) {
    if (old.textContent !== FACTOR_CSS) old.textContent = FACTOR_CSS;
    return;
  }
  d.head.appendChild(Object.assign(d.createElement('style'), { id: FW_STYLE_ID, textContent: FACTOR_CSS }));
}
