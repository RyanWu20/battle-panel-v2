// factor 工作台 V1.6 · 纯语义 Token 样式表（零裸色、零::-webkit-scrollbar、全rem字阶、tabular-nums、动效降级与<1080px折叠）
const FW_STYLE_ID = 'factor-workbench-v1-css';

export const FACTOR_CSS = `
.fw-root{--fw-bar-w:0%;display:flex;flex-direction:column;gap:var(--d-gap);min-width:0;color:var(--fg);font-family:var(--font-ui);font-size:0.8125rem;line-height:1.5;container-type:inline-size;container-name:fw-stage}
.fw-num{font-family:var(--font-mono);font-variant-numeric:tabular-nums}
.fw-up{color:var(--up-ink)} .fw-down{color:var(--down-ink)} .fw-warn{color:var(--warn-ink)} .fw-dim{color:var(--dim)}

.fw-topbar{display:flex;align-items:center;justify-content:space-between;gap:0.625rem;flex-wrap:wrap;padding:0.5rem 0.875rem;border-radius:var(--radius-lg);background:var(--card);border:var(--border-w) var(--border-style) var(--border-color);box-shadow:var(--shadow-card),var(--card-hairline)}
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

.fw-btn,.fw-chip{display:inline-flex;align-items:center;justify-content:center;gap:0.3125rem;border-radius:var(--radius-pill);border:1px solid var(--line);background:var(--card2);color:var(--fg);font-family:var(--font-ui);font-size:0.75rem;padding:0.25rem 0.6875rem;cursor:pointer;white-space:nowrap;transition:background var(--fx-fast) var(--ease-standard),color var(--fx-fast) var(--ease-standard),border-color var(--fx-fast) var(--ease-standard),transform var(--fx-fast) var(--ease-press)}
.fw-chip{font-size:0.6875rem;padding:0.1875rem 0.5625rem}
.fw-btn:hover:not(:disabled),.fw-chip:hover:not(:disabled){border-color:var(--accent);background:var(--card3);color:var(--fg-strong)}
.fw-btn:active:not(:disabled),.fw-chip:active:not(:disabled),.fw-mode-btn:active,.fw-ing:active,.fw-dish:active,.fw-stall-hd:active,.fw-bchip:active,.fw-role-btn:active{transform:scale(0.98)}
.fw-btn:focus-visible,.fw-chip:focus-visible,.fw-mode-btn:focus-visible,.fw-inp:focus-visible,.fw-sel:focus-visible,.fw-ta:focus-visible,.fw-ing:focus-visible,.fw-dish:focus-visible,.fw-stall-hd:focus-visible,.fw-bchip:focus-visible,.fw-role-btn:focus-visible,.fw-pack-item:focus-visible{outline:none;box-shadow:var(--focus-ring);border-color:var(--accent)}
.fw-btn:disabled,.fw-chip:disabled{opacity:0.55;cursor:not-allowed}
.fw-btn.is-pri{background:var(--accent-bg);border-color:color-mix(in srgb,var(--accent) 48%,var(--line));color:var(--accent-ink);font-weight:600}
.fw-btn.is-pri:hover:not(:disabled){background:color-mix(in srgb,var(--accent) 22%,var(--card2))}
.fw-btn.is-ok{background:var(--up-bg);border-color:color-mix(in srgb,var(--up-solid) 48%,var(--line));color:var(--up-ink);font-weight:600}
.fw-btn.is-cta{flex:1 1 auto;padding:0.4375rem 0.875rem;font-size:0.8125rem;font-weight:700;background:var(--accent-solid);border-color:var(--accent-solid);color:var(--accent-on)}
.fw-btn.is-cta:hover:not(:disabled){background:color-mix(in srgb,var(--accent-solid) 86%,var(--fg-strong));color:var(--accent-on)}
.fw-btn.is-cta.is-dirty{box-shadow:0 0 0 2px color-mix(in srgb,var(--accent) 32%,transparent)}
.fw-chip.is-on{background:var(--accent-solid);border-color:var(--accent-solid);color:var(--accent-on);font-weight:600}

.fw-grid{display:grid;grid-template-columns:minmax(0,58fr) minmax(0,42fr);gap:var(--d-gap);align-items:start}
.fw-card{display:flex;flex-direction:column;gap:0.625rem;padding:0.8125rem 0.9375rem;border-radius:var(--radius-lg);background:var(--card);border:var(--border-w) var(--border-style) var(--border-color);box-shadow:var(--shadow-card),var(--card-hairline);min-width:0}
.fw-dock{position:sticky;top:0.5rem;min-width:0}

.fw-ctrl-box{display:flex;flex-direction:column;gap:0.4375rem;padding:0.5625rem 0.6875rem;border-radius:var(--radius-md);background:var(--card2);border:1px solid var(--line-soft)}
.fw-ctrl-row{display:flex;align-items:center;gap:0.375rem;flex-wrap:wrap}
.fw-ctrl-lbl{font-size:0.6875rem;font-weight:600;color:var(--dim);min-width:3.6rem}

.fw-stall{border:1px solid var(--line-soft);border-radius:var(--radius-md);overflow:hidden;background:var(--card)}
.fw-stall.is-gate-stall{border-color:color-mix(in srgb,var(--accent) 36%,var(--line-soft))}
.fw-stall-hd{display:flex;align-items:center;justify-content:space-between;gap:0.5rem;width:100%;padding:0.4375rem 0.6875rem;border:0;background:var(--table-head-bg);color:var(--fg-strong);font-family:var(--font-ui);font-size:0.75rem;font-weight:700;cursor:pointer;text-align:left}
.fw-stall-hd:hover{background:var(--card3)}
.fw-stall-grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(13.2rem,1fr));gap:0.4375rem;padding:0.5rem}
.fw-ing{display:flex;flex-direction:column;gap:0.1875rem;padding:0.4375rem 0.625rem;border-radius:var(--radius-md);background:var(--card2);border:1px solid var(--line-soft);text-align:left;font-family:var(--font-ui);color:var(--fg);cursor:pointer;transition:background var(--fx-fast) var(--ease-standard),border-color var(--fx-fast) var(--ease-standard),transform var(--fx-fast) var(--ease-press)}
.fw-ing:hover{border-color:var(--accent);background:var(--card3)}
.fw-ing.is-sel{background:var(--accent-bg);border-color:var(--accent-solid);box-shadow:inset 0 0 0 1px color-mix(in srgb,var(--accent) 35%,transparent)}
.fw-ing.is-gate.is-sel{background:var(--warn-bg);border-color:color-mix(in srgb,var(--warn-solid) 65%,var(--line));box-shadow:inset 0 0 0 1px color-mix(in srgb,var(--warn-solid) 32%,transparent)}
.fw-ing.is-locked{border-style:dashed;border-color:var(--line);background:color-mix(in srgb,var(--card2) 70%,var(--card));opacity:0.86}
.fw-ing.is-locked.is-open{border-color:var(--accent-solid);opacity:1;background:var(--card2)}
.fw-ing-top{display:flex;align-items:center;justify-content:space-between;gap:0.375rem}
.fw-ing-name{font-size:0.8125rem;font-weight:700;color:var(--fg-strong)}
.fw-ing-note{font-size:0.6875rem;color:var(--dim);line-height:1.38}
.fw-fresh-txt{font-size:0.6875rem;color:var(--dim);white-space:nowrap}
.fw-fresh-txt.is-fresh{color:var(--accent-ink);font-weight:600}

.fw-unlock-box{display:flex;flex-direction:column;gap:0.3125rem;margin:0 0.5rem 0.5rem;padding:0.5625rem 0.75rem;border-radius:var(--radius-md);background:var(--card2);border:1px dashed color-mix(in srgb,var(--accent) 52%,var(--line));font-size:0.75rem}
.fw-unlock-code{font-family:var(--font-mono);font-size:0.6875rem;padding:0.1875rem 0.4375rem;border-radius:var(--radius-sm);background:var(--card);border:1px solid var(--line-soft);color:var(--accent-ink)}

.fw-tag{display:inline-flex;align-items:center;padding:0.0625rem 0.375rem;border-radius:var(--radius-sm);background:var(--card);border:1px solid var(--line);font-size:0.6875rem;color:var(--dim);white-space:nowrap}
.fw-tag.is-hot{background:var(--up-bg);color:var(--up-ink);border-color:color-mix(in srgb,var(--up-solid) 42%,transparent);font-weight:600}
.fw-tag.is-fresh{background:var(--accent-bg);color:var(--accent-ink);border-color:color-mix(in srgb,var(--accent) 40%,transparent)}
.fw-tag.is-warn{background:var(--warn-bg);color:var(--warn-ink);border-color:color-mix(in srgb,var(--warn-solid) 42%,transparent)}
.fw-tag.is-miss{background:var(--card);color:var(--dim);border-style:dashed}

.fw-basket{display:flex;flex-direction:column;gap:0.4375rem;padding:0.625rem 0.75rem;border-radius:var(--radius-md);background:var(--card2);border:1px solid var(--line)}
.fw-blayer{display:flex;flex-direction:column;gap:0.25rem;padding:0.375rem 0.5rem;border-radius:var(--radius-sm);background:var(--card);border:1px solid var(--line-soft)}
.fw-base-bar.is-mounted{border-color:color-mix(in srgb,var(--accent) 52%,var(--line-soft));background:color-mix(in srgb,var(--accent-bg) 32%,var(--card))}
.fw-base-lbl{font-size:0.75rem;font-weight:700;color:var(--fg-strong)}
.fw-warn-box{border-color:color-mix(in srgb,var(--down-solid) 42%,var(--line))}
.fw-cap-list{display:flex;flex-direction:column;gap:0.3125rem}
.fw-cap-row{display:flex;align-items:center;gap:0.375rem;flex-wrap:wrap;padding:0.25rem 0.4375rem;border-radius:var(--radius-sm);background:var(--card);border:1px solid var(--line-soft)}
.fw-cap-row.is-bad{background:color-mix(in srgb,var(--down-bg) 38%,var(--card));border-color:color-mix(in srgb,var(--down-solid) 36%,var(--line-soft))}
.fw-cap-pill{display:inline-flex;align-items:center;padding:0.125rem 0.4375rem;border-radius:var(--radius-pill);background:var(--card2);border:1px solid var(--line);font-family:var(--font-mono);font-size:0.6875rem;font-weight:600;color:var(--fg-strong);font-variant-numeric:tabular-nums}
.fw-cap-pill.is-ok{background:var(--up-bg);color:var(--up-ink);border-color:color-mix(in srgb,var(--up-solid) 42%,transparent)}
.fw-cap-pill.is-bad{background:var(--down-bg);color:var(--down-ink);border-color:color-mix(in srgb,var(--down-solid) 42%,transparent)}
.fw-bitem{display:inline-flex;align-items:center;border-radius:var(--radius-pill);background:var(--accent-bg);border:1px solid color-mix(in srgb,var(--accent) 45%,transparent);overflow:hidden}
.fw-bitem.is-gate-pill{background:var(--warn-bg);border-color:color-mix(in srgb,var(--warn-solid) 48%,transparent)}
.fw-role-btn{border:0;border-right:1px solid color-mix(in srgb,var(--accent) 30%,transparent);background:color-mix(in srgb,var(--accent) 16%,var(--card));color:var(--fg-strong);font-family:var(--font-ui);font-size:0.6875rem;font-weight:700;padding:0.1875rem 0.4375rem;cursor:pointer}
.fw-role-btn:hover{background:var(--accent-solid);color:var(--accent-on)}
.fw-bchip{display:inline-flex;align-items:center;gap:0.25rem;padding:0.1875rem 0.5rem;border:0;background:transparent;color:var(--accent-ink);font-family:var(--font-ui);font-size:0.75rem;font-weight:600;cursor:pointer}
.fw-bitem.is-gate-pill .fw-bchip{color:var(--warn-ink)}
.fw-bchip:hover{background:var(--down-bg);color:var(--down-ink)}
.fw-note{padding:0.375rem 0.5625rem;border-radius:var(--radius-sm);font-size:0.6875rem;line-height:1.45;border:1px solid var(--line-soft);background:var(--card)}
.fw-note.is-warn{background:var(--warn-bg);color:var(--warn-ink);border-color:color-mix(in srgb,var(--warn-solid) 42%,transparent)}
.fw-note.is-ok{background:var(--up-bg);color:var(--up-ink);border-color:color-mix(in srgb,var(--up-solid) 40%,transparent)}

@keyframes fwCorePulse{0%,100%{transform:scale(1);opacity:0.92}50%{transform:scale(1.03);opacity:1}}
@keyframes fwCardFlip{0%{opacity:0;transform:perspective(600px) rotateX(-10deg) translateY(6px)}100%{opacity:1;transform:perspective(600px) rotateX(0) translateY(0)}}
.fw-theater{display:flex;flex-direction:column;gap:0.5625rem;padding:0.875rem 0.75rem;border-radius:var(--radius-md);background:var(--card2);border:1px solid color-mix(in srgb,var(--accent) 45%,var(--line))}
.fw-th-core{display:flex;align-items:center;justify-content:center;gap:0.5rem;padding:0.625rem;border-radius:var(--radius-md);background:var(--accent-bg);border:1px solid color-mix(in srgb,var(--accent) 48%,transparent);color:var(--accent-ink);font-weight:700;animation:fwCorePulse calc(var(--fx-slow) * 3) var(--ease-standard) infinite}
.fw-th-step{display:flex;align-items:center;gap:0.375rem;font-size:0.6875rem;color:var(--dim);padding:0.1875rem 0.375rem;border-radius:var(--radius-sm)}
.fw-th-step.is-act{color:var(--fg-strong);font-weight:600;background:var(--card)}
.fw-th-quip{padding:0.4375rem 0.5625rem;border-radius:var(--radius-sm);background:var(--card);border-left:3px solid var(--accent-solid);font-size:0.6875rem;color:var(--fg)}

.fw-dish-list{display:flex;flex-direction:column;gap:0.5rem}
.fw-dish{display:flex;flex-direction:column;gap:0.375rem;padding:0.625rem 0.75rem;border-radius:var(--radius-md);background:var(--card2);border:1px solid var(--line);cursor:pointer;text-align:left;transition:border-color var(--fx-fast) var(--ease-standard),background var(--fx-fast) var(--ease-standard),transform var(--fx-fast) var(--ease-press)}
.fw-dish.is-flip{animation:fwCardFlip var(--fx-slow) var(--ease-out) both}
.fw-dish.is-flip[data-fw-stagger="1"]{animation-delay:var(--fx-fast)}
.fw-dish.is-flip[data-fw-stagger="2"]{animation-delay:var(--fx-base)}
.fw-dish:hover{border-color:var(--accent);background:var(--card3)}
.fw-dish.is-sel{border-color:var(--accent-solid);box-shadow:inset 0 0 0 1px var(--accent-solid);background:color-mix(in srgb,var(--accent-bg) 42%,var(--card2))}
.fw-dish-hd{display:flex;align-items:center;justify-content:space-between;gap:0.4375rem;flex-wrap:wrap}
.fw-stamp{display:inline-flex;align-items:center;padding:0.125rem 0.5rem;border-radius:var(--radius-pill);font-size:0.6875rem;font-weight:700;border:1px solid var(--line)}
.fw-stamp[data-grade="SIGNATURE"],.fw-stamp[data-tone="good"]{background:var(--up-bg);color:var(--up-ink);border-color:color-mix(in srgb,var(--up-solid) 50%,transparent)}
.fw-stamp[data-grade="HOMESTYLE"],.fw-stamp[data-tone="mild"]{background:var(--accent-bg);color:var(--accent-ink);border-color:color-mix(in srgb,var(--accent) 45%,transparent)}
.fw-stamp[data-grade="THIN_SAMPLE"],.fw-stamp[data-grade="OVERFIT_SUSPECT"],.fw-stamp[data-tone="neutral"]{background:var(--warn-bg);color:var(--warn-ink);border-color:color-mix(in srgb,var(--warn-solid) 48%,transparent)}
.fw-stamp[data-grade="DARK_CUISINE"],.fw-stamp[data-tone="bad"]{background:var(--down-bg);color:var(--down-ink);border-color:color-mix(in srgb,var(--down-solid) 45%,transparent)}
.fw-guard{padding:0.25rem 0.5rem;border-radius:var(--radius-sm);font-size:0.6875rem;font-family:var(--font-mono);font-variant-numeric:tabular-nums;background:var(--card);border:1px solid var(--line-soft);color:var(--fg)}
.fw-guard.is-bad{background:var(--warn-bg);color:var(--warn-ink);border-color:color-mix(in srgb,var(--warn-solid) 42%,transparent)}
.fw-guard.is-pass{background:var(--up-bg);color:var(--up-ink);border-color:color-mix(in srgb,var(--up-solid) 40%,transparent)}

.fw-kpis{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:0.4375rem}
.fw-kpi{display:flex;flex-direction:column;gap:0.125rem;padding:0.375rem 0.5rem;border-radius:var(--radius-md);background:var(--card);border:1px solid var(--line-soft);font-variant-numeric:tabular-nums}
.fw-kpi span{font-size:0.6875rem;color:var(--dim)}
.fw-kpi b{font-family:var(--font-mono);font-size:0.875rem;font-weight:700;color:var(--fg-strong)}

.fw-viz-box,.fw-pet-box{display:flex;flex-direction:column;gap:0.4375rem;padding:0.625rem;border-radius:var(--radius-md);background:var(--card2);border:1px solid var(--line)}
.fw-svg{display:block;width:100%;height:10.5rem}
.fw-bar-list{display:flex;flex-direction:column;gap:0.3125rem}
.fw-bar-row{display:grid;grid-template-columns:5.6rem minmax(0,1fr) 4.2rem;align-items:center;gap:0.4375rem;font-size:0.6875rem;font-variant-numeric:tabular-nums}
.fw-bar-track{height:0.5rem;border-radius:var(--radius-pill);background:var(--card);border:1px solid var(--line-soft);overflow:hidden}
.fw-bar-fill{display:block;height:100%;border-radius:var(--radius-pill);background:var(--accent-solid)}
.fw-bar-fill.is-up{background:var(--up-solid)} .fw-bar-fill.is-down{background:var(--down-solid)}

.fw-md-pre{margin:0;padding:0.5rem 0.625rem;border-radius:var(--radius-sm);background:var(--card);border:1px solid var(--line-soft);font-family:var(--font-mono);font-size:0.6875rem;line-height:1.45;color:var(--fg);white-space:pre-wrap;word-break:break-word;max-height:9.5rem;overflow-y:auto}
.fw-form-row{display:flex;align-items:center;gap:0.4375rem;flex-wrap:wrap}
.fw-sel,.fw-inp,.fw-ta{padding:0.25rem 0.5rem;border-radius:var(--radius-sm);border:1px solid var(--line);background:var(--card);color:var(--fg-strong);font-family:var(--font-ui);font-size:0.75rem}
.fw-inp{flex:1 1 11rem;min-width:0}
.fw-ta{width:100%;min-height:4.5rem;font-family:var(--font-mono);font-size:0.6875rem;resize:vertical}

.fw-list-grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(17.5rem,1fr));gap:0.625rem}
.fw-slice-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:0.5rem}
.fw-pack-item{display:flex;flex-direction:column;gap:0.375rem;padding:0.6875rem 0.75rem;border-radius:var(--radius-md);background:var(--card2);border:1px solid var(--line);cursor:pointer;transition:border-color var(--fx-fast) var(--ease-standard)}
.fw-pack-item:hover,.fw-pack-item.is-sel{border-color:var(--accent)}
.fw-dojo-tbl,.fw-arena-tbl{width:100%;border-collapse:collapse;font-size:0.6875rem;font-family:var(--font-mono);font-variant-numeric:tabular-nums}
.fw-dojo-tbl th,.fw-dojo-tbl td,.fw-arena-tbl th,.fw-arena-tbl td{padding:0.3125rem 0.375rem;border-bottom:1px solid var(--line-soft);text-align:right}
.fw-dojo-tbl th:first-child,.fw-dojo-tbl td:first-child,.fw-arena-tbl th:first-child,.fw-arena-tbl td:first-child{text-align:left;font-family:var(--font-ui)}
.fw-arena-tbl tr.is-cur-row td{background:color-mix(in srgb,var(--accent-bg) 52%,var(--card))}

@container (max-width:1079px){ .fw-grid,.fw-slice-grid{grid-template-columns:minmax(0,1fr)} .fw-dock{position:static} }
@media (max-width:1079px){ .fw-grid,.fw-slice-grid{grid-template-columns:minmax(0,1fr)} .fw-dock{position:static} }
html[data-userfx="off"] .fw-mode-btn,html[data-userfx="off"] .fw-btn,html[data-userfx="off"] .fw-chip,html[data-userfx="off"] .fw-ing,html[data-userfx="off"] .fw-dish,html[data-userfx="off"] .fw-pack-item,html[data-userfx="off"] .fw-th-core{transition:none !important;animation:none !important;transform:none !important}
@media (prefers-reduced-motion:reduce){
  .fw-mode-btn,.fw-btn,.fw-chip,.fw-ing,.fw-dish,.fw-pack-item,.fw-th-core{transition:none !important;animation:none !important;transform:none !important}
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
