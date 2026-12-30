// 盘中第 4 Tab「个股盯盘」(watch) 样式表（统一估值页面微舱风格：100% 语义 token、可拖拽分隔条、向下抽屉、零裸色、锁高零跳变读数带）
import { injectCss } from './css.js';

export const WATCH_STYLE_ID = 'intraday-watch-css';

const T_BG = 'background var(--fx-fast) var(--ease-standard)';
const T_BC = 'border-color var(--fx-fast) var(--ease-standard)';
const T_CO = 'color var(--fx-fast) var(--ease-standard)';
const T_TR = 'transform var(--fx-fast) var(--ease-press)';
const T_OP = 'opacity var(--fx-fast) var(--ease-standard)';

export const WATCH_CSS = `
.it-card .it-sec.it-sec-watch{padding:0;border:0;background:transparent;box-shadow:none;backdrop-filter:none;-webkit-backdrop-filter:none}
.it-card .itw-root{position:relative;display:flex;flex-direction:column;gap:8px;min-width:0;min-height:0;color:var(--fg);font-family:var(--font-ui);font-size:0.76rem}

/* 顶部紧凑指数条（52–64px 微舱英雄带） */
.it-card .itw-top-strip{display:flex;align-items:center;justify-content:space-between;gap:8px;min-height:56px;max-height:64px;padding:6px 10px;box-sizing:border-box;border-radius:var(--radius-lg);background:var(--card);border:var(--border-w) var(--border-style) var(--border-color);box-shadow:var(--shadow-card),var(--card-hairline);overflow:hidden}
.it-card .itw-anchors{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:6px;flex:1 1 auto;min-width:0}
.it-card .itw-anchor{display:flex;align-items:center;justify-content:space-between;gap:6px;height:42px;padding:4px 9px;box-sizing:border-box;border-radius:var(--radius-md);border:1px solid color-mix(in srgb,var(--accent) 26%,var(--line));background:linear-gradient(180deg,color-mix(in srgb,var(--accent) 8%,var(--card)) 0%,var(--card) 58%);cursor:pointer;min-width:0;transition:${T_BC},${T_BG},${T_TR}}
.it-card .itw-anchor:hover{border-color:var(--accent)}
.it-card .itw-anchor:active{transform:scale(.985)}
.it-card .itw-anc-meta{display:flex;flex-direction:column;justify-content:center;gap:1px;min-width:0}
.it-card .itw-anc-nm{font-size:0.6875rem;font-weight:700;color:var(--dim);white-space:nowrap;overflow:hidden;text-overflow:ellipsis;line-height:1.15}
.it-card .itw-anc-nums{display:flex;align-items:baseline;gap:5px;font-family:var(--font-num);font-variant-numeric:tabular-nums;white-space:nowrap;line-height:1.15}
.it-card .itw-anc-px{font-size:0.8125rem;font-weight:700;color:var(--fg-strong)}
.it-card .itw-anc-pct{font-size:0.6875rem;font-weight:600;padding:0 4px;border-radius:var(--radius-sm);background:var(--card2);color:var(--dim)}
.it-card .itw-anc-pct.is-up{background:var(--up-bg);color:var(--up-ink)}
.it-card .itw-anc-pct.is-dn{background:var(--down-bg);color:var(--down-ink)}
.it-card .itw-anc-svg{width:64px;height:24px;flex:0 0 64px;display:block}
.it-card .itw-anc-zero{stroke:var(--line);stroke-width:1;stroke-dasharray:2 2}
.it-card .itw-anc-line{fill:none;stroke:var(--chart-1);stroke-width:1.45;vector-effect:non-scaling-stroke}
.it-card .itw-anc-line.is-up{stroke:var(--up)}
.it-card .itw-anc-line.is-dn{stroke:var(--down)}

.it-card .itw-mkt-cluster{display:flex;align-items:center;gap:6px;flex:0 0 auto}
.it-card .itw-mkt-pill{display:inline-flex;flex-direction:column;justify-content:center;gap:2px;height:42px;padding:3px 10px;box-sizing:border-box;border-radius:var(--radius-md);background:var(--card2);border:1px solid var(--line-soft);font-variant-numeric:tabular-nums;white-space:nowrap}
.it-card .itw-mkt-top{display:flex;align-items:baseline;gap:5px;font-size:0.6875rem;color:var(--dim);line-height:1.15}
.it-card .itw-mkt-top b{font-family:var(--font-num);font-size:0.78rem;font-weight:700;color:var(--fg-strong)}
.it-card .itw-mkt-top em{font-style:normal;font-family:var(--font-num);font-weight:700}
.it-card .itw-mkt-top em.is-up{color:var(--up)}
.it-card .itw-mkt-top em.is-dn{color:var(--down)}
.it-card .itw-tug{display:flex;width:100%;min-width:76px;height:4px;border-radius:var(--radius-pill);overflow:hidden;background:var(--card3)}
.it-card .itw-tug-u{background:var(--up);height:100%}
.it-card .itw-tug-f{background:var(--dim);opacity:.45;height:100%}
.it-card .itw-tug-d{background:var(--down);height:100%}
.it-card .itw-mkt-sub{font-size:0.675rem;color:var(--dim);font-family:var(--font-num);line-height:1.1}

.it-card .itw-clock-pill{display:inline-flex;align-items:center;gap:6px;height:32px;padding:0 10px;border-radius:var(--radius-pill);border:1px solid var(--line);background:var(--card2);color:var(--dim);font-size:0.6875rem;font-variant-numeric:tabular-nums;white-space:nowrap}
.it-card .itw-clock-dot{width:7px;height:7px;border-radius:50%;background:var(--dim);flex:0 0 auto}
.it-card .itw-clock-st{font-weight:700;color:var(--fg-strong)}
.it-card .itw-clock-ts{font-family:var(--font-mono);font-size:0.675rem;color:var(--dim)}
.it-card .itw-clock-pill[data-phase="trading"]{background:var(--down-bg);border-color:color-mix(in srgb,var(--down) 38%,var(--line));color:var(--down-ink)}
.it-card .itw-clock-pill[data-phase="trading"] .itw-clock-dot{background:var(--down-solid)}
.it-card .itw-clock-pill[data-phase="trading"] .itw-clock-st,.it-card .itw-clock-pill[data-phase="trading"] .itw-clock-ts{color:var(--down-ink)}
.it-card .itw-clock-pill[data-phase="lunch"]{background:var(--warn-bg);border-color:color-mix(in srgb,var(--warn) 42%,var(--line));color:var(--warn-ink)}
.it-card .itw-clock-pill[data-phase="lunch"] .itw-clock-dot{background:var(--warn-solid)}
.it-card .itw-clock-pill[data-phase="lunch"] .itw-clock-st{color:var(--warn-ink)}
.it-card .itw-clock-pill[data-phase="replay"]{background:var(--accent-bg);border-color:color-mix(in srgb,var(--accent) 42%,var(--line));color:var(--accent-ink)}
.it-card .itw-clock-pill[data-phase="replay"] .itw-clock-dot{background:var(--accent-solid)}
.it-card .itw-clock-pill[data-phase="replay"] .itw-clock-st{color:var(--accent-ink)}

/* 左右双栏主舞台 + 中间可拖拽分隔条 */
.it-card .itw-stage{--itw-def-left:48%;display:grid;grid-template-columns:minmax(196px,var(--itw-left-w,var(--itw-def-left))) 12px minmax(300px,1fr);gap:0;height:clamp(510px,calc(100vh - 196px),840px);min-height:0;min-width:0}
@media (min-width:1760px){.it-card .itw-stage{--itw-def-left:43%}}
@container (min-width:1640px){.it-card .itw-stage{--itw-def-left:43%}}
.it-card .itw-stage.is-resizing{user-select:none;cursor:col-resize}

.it-card .itw-splitter{display:flex;align-items:center;justify-content:center;width:12px;height:100%;cursor:col-resize;touch-action:none;user-select:none}
.it-card .itw-splitter-grip{width:4px;height:44px;border-radius:var(--radius-pill);background:color-mix(in srgb,var(--dim) 34%,var(--line-soft));transition:${T_BG},transform var(--fx-fast) var(--ease-standard)}
.it-card .itw-splitter:hover .itw-splitter-grip,.it-card .itw-stage.is-resizing .itw-splitter-grip{background:var(--accent);transform:scaleY(1.25)}

.it-card .itw-left,.it-card .itw-right{display:flex;flex-direction:column;min-width:0;min-height:0;border-radius:var(--radius-lg);background:var(--card);border:var(--border-w) var(--border-style) var(--border-color);box-shadow:var(--shadow-card),var(--card-hairline)}
.it-card .itw-left{padding:8px 9px;container-type:inline-size}
.it-card .itw-right{padding:8px 11px;gap:8px}

/* 左栏紧凑单行工具条（窄至一格宽度仍可优雅收进向下抽屉） */
.it-card .itw-toolbar{display:flex;align-items:center;justify-content:space-between;gap:5px;flex-wrap:nowrap;min-height:28px;padding-bottom:6px;border-bottom:1px solid var(--line-soft);flex:0 0 auto;min-width:0}
.it-card .itw-grp-bar{display:flex;align-items:center;gap:4px;flex:1 1 0;min-width:0;overflow:hidden;flex-wrap:nowrap}
.it-card .itw-grp-pins{display:flex;align-items:center;gap:4px;min-width:0;overflow:hidden;flex-wrap:nowrap}
.it-card .itw-tb-r{display:flex;align-items:center;gap:4px;flex:0 0 auto;flex-wrap:nowrap}

.it-card .itw-seg{display:inline-flex;align-items:center;gap:2px;padding:2px;border-radius:var(--radius-pill);background:var(--card2);border:1px solid var(--line-soft)}
.it-card .itw-seg-btn{height:24px;padding:0 10px;border:0;border-radius:var(--radius-pill);background:transparent;color:var(--dim);font-family:inherit;font-size:0.71rem;font-weight:600;cursor:pointer;white-space:nowrap;transition:${T_BG},${T_CO},${T_TR}}
.it-card .itw-seg-btn:hover:not([aria-pressed="true"]){color:var(--fg-strong);background:color-mix(in srgb,var(--accent) 10%,transparent)}
.it-card .itw-seg-btn[aria-pressed="true"]{background:var(--accent-bg);color:var(--accent-ink);box-shadow:inset 0 0 0 1px color-mix(in srgb,var(--accent) 44%,transparent)}

.it-card .itw-drop-pill,.it-card .itw-pin-pill,.it-card .itw-pill-btn{display:inline-flex;align-items:center;gap:4px;height:25px;padding:0 8px;border-radius:var(--radius-pill);border:1px solid var(--line-soft);background:var(--card2);color:var(--fg);font-family:inherit;font-size:0.7rem;font-weight:500;cursor:pointer;white-space:nowrap;flex:0 0 auto;transition:${T_BG},${T_BC},${T_CO},${T_TR}}
.it-card .itw-grp-trigger{max-width:176px;min-width:0;flex:0 1 auto;font-weight:600}
.it-card .itw-pin-pill.is-dyn{border-color:color-mix(in srgb,var(--accent) 32%,var(--line-soft))}
.it-card .itw-grp-trigger .itw-drop-lbl{overflow:hidden;text-overflow:ellipsis;white-space:nowrap;min-width:0}
.it-card .itw-drop-pill:hover,.it-card .itw-pin-pill:hover,.it-card .itw-pill-btn:hover,.it-card .itw-drop-pill[aria-expanded="true"]{border-color:color-mix(in srgb,var(--accent) 50%,var(--line));color:var(--fg-strong);background:var(--card3)}
.it-card .itw-pill-btn[aria-pressed="true"],.it-card .itw-pin-pill[aria-pressed="true"],.it-card .itw-drop-pill.is-filtered{background:var(--accent-bg);border-color:color-mix(in srgb,var(--accent) 46%,var(--line));color:var(--accent-ink);font-weight:600}
.it-card .itw-pin-pill[hidden]{display:none !important}
.it-card .itw-drop-caret{font-style:normal;font-size:0.675rem;line-height:1;opacity:.8;flex:0 0 auto;transition:transform var(--fx-fast) var(--ease-standard)}
.it-card .itw-drop-pill[aria-expanded="true"] .itw-drop-caret{transform:rotate(180deg);opacity:1}

.it-card .itw-search{height:25px;width:96px;padding:0 8px;border-radius:var(--radius-pill);border:1px solid var(--line-soft);background:var(--card2);color:var(--fg);font-family:inherit;font-size:0.7rem;transition:${T_BC}}
.it-card .itw-search::placeholder{color:var(--dim)}

/* 向下展开抽屉（分组选择/置顶/排序 + 指标列排序/显隐，极窄单格宽度下依然顺畅操作） */
.it-card .itw-drawer{display:flex;flex-direction:column;gap:6px;margin-top:6px;padding:7px 8px;border-radius:var(--radius-md);background:color-mix(in srgb,var(--card2) 72%,var(--card));border:1px solid color-mix(in srgb,var(--accent) 34%,var(--line));box-shadow:var(--shadow-card);flex:0 0 auto;max-height:286px;min-width:0}
.it-card .itw-drawer[hidden]{display:none !important}
.it-card .itw-drw-hd{display:flex;align-items:center;justify-content:space-between;gap:6px;flex-wrap:wrap;padding-bottom:5px;border-bottom:1px solid var(--line-soft)}
.it-card .itw-drw-tabs{display:inline-flex;align-items:center;gap:3px}
.it-card .itw-drw-tab{height:22px;padding:0 8px;border-radius:var(--radius-pill);border:1px solid transparent;background:transparent;color:var(--dim);font-family:inherit;font-size:0.6875rem;font-weight:600;cursor:pointer;white-space:nowrap;transition:${T_BG},${T_CO}}
.it-card .itw-drw-tab[aria-selected="true"]{background:var(--accent-bg);color:var(--accent-ink);border-color:color-mix(in srgb,var(--accent) 40%,transparent)}
.it-card .itw-drw-acts{display:inline-flex;align-items:center;gap:4px}
.it-card .itw-drw-act{height:22px;padding:0 7px;border-radius:var(--radius-sm);border:1px solid var(--line-soft);background:var(--card);color:var(--dim);font-family:inherit;font-size:0.675rem;cursor:pointer;white-space:nowrap;transition:${T_BC},${T_CO}}
.it-card .itw-drw-act:hover{border-color:var(--accent);color:var(--fg-strong)}
.it-card .itw-drw-filter{display:none;width:100%}
.it-card .itw-drw-filter input{width:100%;box-sizing:border-box}
.it-card .itw-drw-list{display:flex;flex-direction:column;gap:3px;overflow-y:auto;min-height:0;padding-right:2px}
.it-card .itw-drw-row{display:flex;align-items:center;gap:5px;min-height:27px;padding:2px 6px;border-radius:var(--radius-sm);background:var(--card);border:1px solid var(--line-soft);min-width:0;transition:${T_BC},${T_BG}}
.it-card .itw-drw-row.is-active{border-color:color-mix(in srgb,var(--accent) 48%,var(--line));background:color-mix(in srgb,var(--accent) 9%,var(--card))}
.it-card .itw-drw-row.is-drag-over{border-color:var(--accent);box-shadow:inset 0 2px 0 var(--accent)}
.it-card .itw-drw-grip{color:var(--dim);font-size:0.72rem;cursor:grab;user-select:none;flex:0 0 auto;padding:0 2px}
.it-card .itw-drw-main{display:flex;align-items:center;justify-content:space-between;gap:5px;flex:1 1 0;min-width:0;border:0;background:transparent;color:var(--fg);font-family:inherit;font-size:0.71rem;font-weight:500;cursor:pointer;padding:2px 3px;text-align:left}
.it-card .itw-drw-row.is-active .itw-drw-main{color:var(--accent-ink);font-weight:700}
.it-card .itw-drw-nm{overflow:hidden;text-overflow:ellipsis;white-space:nowrap;min-width:0}
.it-card .itw-drw-cnt{font-family:var(--font-num);font-size:0.675rem;color:var(--dim);flex:0 0 auto}
.it-card .itw-drw-pin,.it-card .itw-drw-mv{height:20px;padding:0 5px;border-radius:var(--radius-sm);border:1px solid var(--line-soft);background:var(--card2);color:var(--dim);font-family:inherit;font-size:0.675rem;cursor:pointer;flex:0 0 auto;white-space:nowrap;transition:${T_BG},${T_BC},${T_CO}}
.it-card .itw-drw-pin.is-on{background:var(--accent-bg);border-color:color-mix(in srgb,var(--accent) 44%,transparent);color:var(--accent-ink);font-weight:600}
.it-card .itw-drw-pin:hover,.it-card .itw-drw-mv:hover:not(:disabled){border-color:var(--accent);color:var(--fg-strong)}
.it-card .itw-drw-mv:disabled{opacity:.35;cursor:default}

@container (max-width:340px){.it-card .itw-compact-btn{display:none}.it-card .itw-search{width:70px}}
@container (max-width:268px){.it-card .itw-tb-r .itw-search{display:none}.it-card .itw-drw-filter{display:block}}

.it-card :is(.itw-seg-btn,.itw-drop-pill,.itw-pin-pill,.itw-pill-btn,.itw-kbtn,.itw-note-tag,.itw-note-add,.itw-pv-note,.itw-np-btn):active{transform:scale(.97)}
.it-card :is(.itw-seg-btn,.itw-drop-pill,.itw-pin-pill,.itw-pill-btn,.itw-search,.itw-kbtn,.itw-anchor,.itw-drw-tab,.itw-drw-act,.itw-drw-main,.itw-drw-pin,.itw-drw-mv,.itw-note-tag,.itw-note-add,.itw-pv-note,.itw-np-btn):focus-visible{outline:2px solid var(--accent);outline-offset:1px;box-shadow:var(--focus-ring)}

/* 左列表（首列仅色点+简称并粘性固定、动态可排序指标列、行高 34px / 紧致 29px、克制微闪） */
.it-card .itw-tbl-wrap{flex:1 1 0;min-height:0;overflow:auto;margin-top:5px;border-radius:var(--radius-md);border:1px solid var(--line-soft);background:var(--card)}
.it-card .itw-tbl{width:100%;border-collapse:separate;border-spacing:0;font-size:0.74rem;font-variant-numeric:tabular-nums}
.it-card .itw-tbl thead th{position:sticky;top:0;z-index:4;height:28px;padding:0 6px;background:color-mix(in srgb,var(--table-head-bg) 95%,var(--card));color:var(--dim);font-size:0.6875rem;font-weight:600;border-bottom:1px solid var(--line);text-align:right;white-space:nowrap;user-select:none;transition:${T_BG},${T_CO}}
.it-card .itw-tbl thead th.l{text-align:left}
.it-card .itw-tbl thead th.is-sticky{left:0;z-index:6}
.it-card .itw-tbl thead th[data-watch-col]{cursor:grab}
.it-card .itw-tbl thead th[data-watch-sort]{cursor:pointer}
.it-card .itw-tbl thead th[data-watch-col]:hover{color:var(--fg-strong)}
.it-card .itw-tbl thead th.is-col-over{background:var(--accent-bg);color:var(--accent-ink);box-shadow:inset 2px 0 0 var(--accent)}
.it-card .itw-sort-ind{font-style:normal;font-size:0.675rem;margin-left:2px;color:var(--accent-ink)}

.it-card .itw-tbl tbody tr.itw-tr{height:34px;cursor:pointer;transition:${T_BG}}
.it-card .itw-root.is-compact .it-tbl-row,.it-card .itw-root.is-compact .itw-tbl tbody tr.itw-tr{height:29px}
.it-card .itw-tbl tbody tr.itw-tr td{padding:0 6px;border-bottom:1px solid var(--line-soft);vertical-align:middle;text-align:right;white-space:nowrap}
.it-card .itw-tbl tbody tr.itw-tr td.l{text-align:left}
.it-card .itw-tbl tbody tr.itw-tr td.is-sticky{position:sticky;left:0;z-index:2;background:var(--card);transition:${T_BG}}
.it-card .itw-tbl tbody tr.itw-tr:hover,.it-card .itw-tbl tbody tr.itw-tr:hover td.is-sticky{background:var(--row-hover)}
.it-card .itw-tbl tbody tr.itw-tr.is-sel,.it-card .itw-tbl tbody tr.itw-tr.is-sel td.is-sticky{background:var(--row-active)}
.it-card .itw-tbl tbody tr.itw-tr.is-sel td.is-sticky{box-shadow:inset 3px 0 0 var(--accent)}
.it-card .itw-tbl tbody tr.itw-tr.is-row-dragging{opacity:.52}
.it-card .itw-tbl tbody tr.itw-tr.is-row-drop-before td{box-shadow:inset 0 2px 0 var(--accent)}
.it-card .itw-tbl tbody tr.itw-tr.is-row-drop-after td{box-shadow:inset 0 -2px 0 var(--accent)}
.it-card .itw-tbl tbody tr.itw-tr.is-sel.is-row-drop-before td.is-sticky{box-shadow:inset 3px 0 0 var(--accent),inset 0 2px 0 var(--accent)}
.it-card .itw-tbl tbody tr.itw-tr.is-sel.is-row-drop-after td.is-sticky{box-shadow:inset 3px 0 0 var(--accent),inset 0 -2px 0 var(--accent)}
@keyframes itwTickUp{0%{background:color-mix(in srgb,var(--up) 11%,transparent)}100%{background:transparent}}
@keyframes itwTickDn{0%{background:color-mix(in srgb,var(--down) 11%,transparent)}100%{background:transparent}}
.it-card .itw-tbl tbody tr.itw-tr.is-tick-up td{animation:itwTickUp var(--fx-slow) var(--ease-out)}
.it-card .itw-tbl tbody tr.itw-tr.is-tick-dn td{animation:itwTickDn var(--fx-slow) var(--ease-out)}

.it-card .itw-stk-cell{position:relative;display:flex;align-items:center;gap:4px;height:22px;min-width:0;max-width:152px}
.it-card .itw-row-grip{width:9px;flex:0 0 9px;color:var(--dim);font-size:0.68rem;line-height:1;letter-spacing:-1px;text-align:center;cursor:grab;user-select:none;opacity:.22;transition:${T_OP},${T_CO}}
.it-card .itw-tbl tbody tr.itw-tr:hover .itw-row-grip,.it-card .itw-tbl tbody tr.itw-tr.is-sel .itw-row-grip{opacity:.75;color:var(--accent-ink)}
.it-card .itw-row-grip:active{cursor:grabbing}
.it-card .itw-gdot{width:6px;height:6px;border-radius:50%;background:var(--dim);flex:0 0 auto;opacity:.72}
.it-card .itw-gdot.is-hold{background:var(--accent-solid);opacity:1}
.it-card .itw-nm{font-weight:600;color:var(--fg-strong);overflow:hidden;text-overflow:ellipsis;white-space:nowrap;min-width:2.8em;flex:0 1 auto}

/* 个股备注：有备注淡色紧凑胶囊、无备注悬停显编辑入口（绝对定位 0.0px 抖动）、浮层输入框与全文气泡 */
.it-card .itw-note-ico{width:11px;height:11px;flex:0 0 11px;display:block}
.it-card .itw-note-tag{display:inline-flex;align-items:center;gap:2px;height:17px;max-width:58px;min-width:17px;padding:0 4px;box-sizing:border-box;border-radius:var(--radius-sm);border:1px solid color-mix(in srgb,var(--accent) 26%,var(--line-soft));background:color-mix(in srgb,var(--accent) 9%,var(--card2));color:var(--accent-ink);font-family:inherit;font-size:0.675rem;font-weight:500;line-height:1;cursor:pointer;flex:0 1 auto;overflow:hidden;transition:${T_BG},${T_BC},${T_CO},${T_TR}}
.it-card .itw-note-tag:hover{border-color:color-mix(in srgb,var(--accent) 52%,var(--line));background:color-mix(in srgb,var(--accent) 17%,var(--card2));color:var(--fg-strong)}
.it-card .itw-note-tag-txt{display:block;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;min-width:0}
.it-card .itw-note-add{position:absolute;right:0;top:2px;display:inline-flex;align-items:center;justify-content:center;width:18px;height:18px;padding:0;box-sizing:border-box;border-radius:var(--radius-sm);border:1px solid color-mix(in srgb,var(--accent) 34%,var(--line));background:color-mix(in srgb,var(--card2) 92%,var(--card));color:var(--dim);cursor:pointer;opacity:0;pointer-events:none;transition:${T_OP},${T_BG},${T_BC},${T_CO},${T_TR}}
.it-card .itw-tbl tbody tr.itw-tr:hover .itw-note-add,.it-card .itw-note-add:focus-visible{opacity:1;pointer-events:auto}
.it-card .itw-note-add:hover{border-color:var(--accent);color:var(--accent-ink);background:var(--card3)}
@container (max-width:292px){.it-card .itw-note-tag{max-width:20px;padding:0 3px}.it-card .itw-note-tag-txt{display:none}}

.it-card .itw-pv-note{display:inline-flex;align-items:center;gap:4px;height:20px;max-width:208px;padding:0 7px;box-sizing:border-box;border-radius:var(--radius-pill);border:1px solid color-mix(in srgb,var(--accent) 30%,var(--line-soft));background:color-mix(in srgb,var(--accent) 9%,var(--card2));color:var(--accent-ink);font-family:inherit;font-size:0.6875rem;font-weight:500;cursor:pointer;min-width:0;align-self:center;transition:${T_BG},${T_BC},${T_CO},${T_TR}}
.it-card .itw-pv-note:hover{border-color:var(--accent);background:color-mix(in srgb,var(--accent) 17%,var(--card2));color:var(--fg-strong)}
.it-card .itw-pv-note-txt{display:block;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;min-width:0}

.it-card .itw-note-pop{position:absolute;z-index:70;width:min(284px,calc(100% - 16px));display:flex;flex-direction:column;gap:6px;padding:8px 9px;box-sizing:border-box;border-radius:var(--radius-md);background:var(--card);border:1px solid color-mix(in srgb,var(--accent) 42%,var(--line));box-shadow:var(--shadow-pop),var(--card-hairline)}
.it-card .itw-note-pop[hidden],.it-card .itw-note-tip[hidden],.it-card .itw-pv-note[hidden],.it-card .itw-np-btn[hidden]{display:none !important}
.it-card .itw-np-hd{display:flex;align-items:center;justify-content:space-between;gap:6px;min-width:0}
.it-card .itw-np-title{font-size:0.72rem;font-weight:700;color:var(--fg-strong);overflow:hidden;text-overflow:ellipsis;white-space:nowrap;min-width:0}
.it-card .itw-np-cnt{font-family:var(--font-num);font-variant-numeric:tabular-nums;font-size:0.675rem;color:var(--dim);flex:0 0 auto}
.it-card .itw-np-inp{width:100%;height:28px;padding:0 8px;box-sizing:border-box;border-radius:var(--radius-sm);border:1px solid var(--line);background:var(--card2);color:var(--fg-strong);font-family:inherit;font-size:0.73rem;transition:${T_BC},${T_BG}}
.it-card .itw-np-inp::placeholder{color:var(--dim)}
.it-card .itw-np-inp:focus{outline:none;border-color:var(--accent);box-shadow:var(--focus-ring)}
.it-card .itw-np-ft{display:flex;align-items:center;justify-content:space-between;gap:6px;min-width:0}
.it-card .itw-np-hint{font-size:0.675rem;color:var(--dim);overflow:hidden;text-overflow:ellipsis;white-space:nowrap;min-width:0}
.it-card .itw-np-hint.is-err{color:var(--danger-ink);font-weight:600}
.it-card .itw-np-acts{display:inline-flex;align-items:center;gap:4px;flex:0 0 auto}
.it-card .itw-np-btn{height:22px;padding:0 8px;border-radius:var(--radius-sm);border:1px solid var(--line-soft);background:var(--card2);color:var(--fg);font-family:inherit;font-size:0.675rem;font-weight:600;cursor:pointer;white-space:nowrap;transition:${T_BG},${T_BC},${T_CO},${T_TR}}
.it-card .itw-np-btn:hover:not(:disabled){border-color:var(--accent);color:var(--fg-strong);background:var(--card3)}
.it-card .itw-np-btn.is-pri{background:var(--accent-bg);border-color:color-mix(in srgb,var(--accent) 46%,var(--line));color:var(--accent-ink)}
.it-card .itw-np-btn.is-pri:hover:not(:disabled){background:color-mix(in srgb,var(--accent) 22%,var(--card2));border-color:var(--accent)}
.it-card .itw-np-btn.is-del{color:var(--danger-ink);border-color:color-mix(in srgb,var(--danger) 32%,var(--line-soft));background:var(--danger-bg)}
.it-card .itw-np-btn:disabled{opacity:.45;cursor:default}
.it-card .itw-note-tip{position:absolute;z-index:85;max-width:260px;padding:5px 8px;box-sizing:border-box;border-radius:var(--radius-sm);background:var(--card);border:1px solid color-mix(in srgb,var(--accent) 36%,var(--line));box-shadow:var(--shadow-pop),var(--card-hairline);color:var(--fg-strong);font-size:0.6875rem;line-height:1.4;word-break:break-word;pointer-events:none}

.it-card .itw-px-wrap{display:inline-flex;align-items:center;justify-content:flex-end;gap:4px;font-family:var(--font-num);min-width:0}
.it-card .itw-px{font-weight:700;color:var(--fg-strong)}
.it-card .itw-chg{display:inline-flex;align-items:center;padding:0 5px;height:18px;border-radius:var(--radius-sm);background:var(--card2);color:var(--dim);font-size:0.6875rem;font-weight:600}
.it-card .itw-chg.is-up{background:var(--up-bg);color:var(--up-ink)}
.it-card .itw-chg.is-dn{background:var(--down-bg);color:var(--down-ink)}
.it-card .itw-chg.is-xdxr{background:var(--warn-bg);color:var(--warn-ink);border:1px solid color-mix(in srgb,var(--warn) 36%,transparent)}

.it-card .itw-num{font-family:var(--font-num);color:var(--fg)}
.it-card .itw-num.is-up{color:var(--up);font-weight:600}
.it-card .itw-num.is-dn{color:var(--down);font-weight:600}
.it-card .itw-num.is-hot{color:var(--up);font-weight:700}
.it-card .itw-num.is-cold{color:var(--down);font-weight:700}
.it-card .itw-num.is-mut{color:var(--dim)}

.it-card .itw-badges{display:flex;align-items:center;gap:3px;min-width:0;overflow:hidden}
.it-card .itw-bd{display:inline-flex;align-items:center;height:17px;padding:0 5px;border-radius:var(--radius-sm);border:1px solid var(--line-soft);background:var(--card2);color:var(--fg);font-size:0.675rem;font-weight:600;white-space:nowrap;flex:0 0 auto}
.it-card .itw-bd.is-sp-up{background:var(--up-bg);color:var(--up-ink);border-color:color-mix(in srgb,var(--up) 38%,transparent)}
.it-card .itw-bd.is-sp-acc{background:var(--accent-bg);color:var(--accent-ink);border-color:color-mix(in srgb,var(--accent) 38%,transparent)}
.it-card .itw-bd.is-sp-veto{background:var(--warn-bg);color:var(--warn-ink);border-color:color-mix(in srgb,var(--warn) 40%,transparent)}
.it-card .itw-bd.is-sig{background:color-mix(in srgb,var(--accent) 11%,var(--card2));color:var(--accent-ink);border-color:color-mix(in srgb,var(--accent) 32%,transparent)}
.it-card .itw-bd.is-muted{opacity:.52}

.it-card .itw-lv{font-family:var(--font-num);font-size:0.6875rem;color:var(--dim)}
.it-card .itw-lv.is-near{color:var(--warn-ink);font-weight:600}
.it-card .itw-lv.is-broken{color:var(--danger-ink);font-weight:700}

.it-card .itw-empty{padding:26px 14px;text-align:center;color:var(--dim);font-size:0.75rem;line-height:1.6}

/* 右联动预览舱（单行锁高顶栏 + 锁高 28px 读数带 + 对称锚定分时 / 55 根日 K） */
.it-card .itw-pv-hd{display:flex;align-items:center;justify-content:space-between;gap:8px;min-height:36px;padding-bottom:6px;border-bottom:1px solid var(--line-soft);flex:0 0 auto;flex-wrap:wrap}
.it-card .itw-pv-id{display:flex;align-items:baseline;gap:7px;min-width:0;flex-wrap:wrap}
.it-card .itw-pv-nm{font-size:0.94rem;font-weight:700;color:var(--fg-strong);white-space:nowrap}
.it-card .itw-pv-cd{font-family:var(--font-mono);font-size:0.72rem;color:var(--dim)}
.it-card .itw-pv-px{font-family:var(--font-num);font-variant-numeric:tabular-nums;font-size:1.05rem;font-weight:800;color:var(--fg-strong)}
.it-card .itw-pv-tools{display:flex;align-items:center;gap:6px;margin-left:auto}
.it-card .itw-kbtn{display:inline-flex;align-items:center;gap:4px;height:25px;padding:0 10px;border-radius:var(--radius-pill);border:1px solid color-mix(in srgb,var(--accent) 44%,var(--line));background:var(--accent-bg);color:var(--accent-ink);font-family:inherit;font-size:0.71rem;font-weight:600;cursor:pointer;white-space:nowrap;transition:${T_BG},${T_BC},${T_CO},${T_TR}}
.it-card .itw-kbtn:hover{background:color-mix(in srgb,var(--accent) 22%,var(--card2));border-color:var(--accent)}

.it-card .itw-charts{display:flex;flex-direction:column;gap:8px;flex:1 1 0;min-height:0;min-width:0}
.it-card .itw-chart-box{display:flex;flex-direction:column;flex:1 1 0;min-height:0;min-width:0;padding:6px 8px;border-radius:var(--radius-md);background:color-mix(in srgb,var(--card2) 48%,var(--card));border:1px solid var(--line-soft)}
.it-card .itw-chart-box[hidden]{display:none !important}
.it-card .itw-ro-bar{display:flex;align-items:center;justify-content:space-between;gap:8px;flex-wrap:nowrap;height:28px;min-height:28px;max-height:28px;padding:0 8px;margin-bottom:4px;box-sizing:border-box;border-radius:var(--radius-sm);background:color-mix(in srgb,var(--card2) 66%,var(--card));border:1px solid var(--line-soft);overflow:hidden;flex:0 0 28px}
.it-card .itw-ro-tag{font-size:0.6875rem;font-weight:700;color:var(--fg-strong);white-space:nowrap;flex:0 0 auto}
.it-card .itw-ro-txt{flex:1 1 0;min-width:0;height:20px;line-height:20px;display:block;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;font-family:var(--font-mono);font-variant-numeric:tabular-nums;font-size:0.6875rem;color:var(--fg);text-align:right}
.it-card .itw-ro-txt b{color:var(--fg-strong);font-weight:700}
.it-card .itw-ro-sep{color:var(--line);margin:0 5px}
.it-card .itw-swatch{display:inline-block;width:7px;height:7px;border-radius:50%;margin-right:4px;vertical-align:middle}
.it-card .itw-swatch.is-c1{background:var(--chart-1)}
.it-card .itw-swatch.is-c2{background:var(--chart-2)}

.it-card .itw-plot-wrap{position:relative;display:flex;flex:1 1 0;min-height:130px;min-width:0}
.it-card .itw-svg-col{position:relative;display:flex;flex-direction:column;flex:1 1 0;min-width:0;min-height:0;cursor:crosshair}
.it-card .itw-svg-price{width:100%;flex:1 1 0;min-height:90px;display:block;cursor:crosshair}
.it-card .itw-svg-vol{width:100%;height:38px;flex:0 0 38px;display:block;border-top:1px dashed var(--line-soft);cursor:crosshair}
.it-card .itw-yax{display:flex;flex-direction:column;justify-content:space-between;align-items:flex-end;width:96px;flex:0 0 96px;padding:2px 0 40px 6px;font-family:var(--font-num);font-variant-numeric:tabular-nums;font-size:0.675rem;color:var(--dim);white-space:nowrap;user-select:none}
.it-card .itw-yax .is-up{color:var(--up)}
.it-card .itw-yax .is-dn{color:var(--down)}
.it-card .itw-yax .is-mid{color:var(--fg);font-weight:600}
.it-card .itw-xax{display:flex;justify-content:space-between;padding:3px 96px 0 0;font-family:var(--font-mono);font-variant-numeric:tabular-nums;font-size:0.675rem;color:var(--dim);flex:0 0 auto;user-select:none}

.it-card .itw-grid-ln{stroke:var(--line-soft);stroke-width:1;vector-effect:non-scaling-stroke}
.it-card .itw-base-ln{stroke:var(--chart-ref);stroke-width:1.15;stroke-dasharray:4 3;opacity:.72;vector-effect:non-scaling-stroke}
.it-card .itw-area{fill:color-mix(in srgb,var(--chart-1) 11%,transparent)}
.it-card .itw-px-ln{fill:none;stroke:var(--chart-1);stroke-width:1.75;vector-effect:non-scaling-stroke}
.it-card .itw-avg-ln{fill:none;stroke:var(--chart-2);stroke-width:1.35;vector-effect:non-scaling-stroke}
.it-card .itw-vup{stroke:var(--up);stroke-width:1.8;opacity:.78;vector-effect:non-scaling-stroke}
.it-card .itw-vdn{stroke:var(--down);stroke-width:1.8;opacity:.78;vector-effect:non-scaling-stroke}
.it-card .itw-kw-up{stroke:var(--up);stroke-width:1.15;vector-effect:non-scaling-stroke}
.it-card .itw-kw-dn{stroke:var(--down);stroke-width:1.15;vector-effect:non-scaling-stroke}
.it-card .itw-kb-up{fill:var(--up)}
.it-card .itw-kb-dn{fill:var(--down)}
.it-card .itw-k-white{fill:none;stroke:var(--chart-1);stroke-width:1.35;vector-effect:non-scaling-stroke}
.it-card .itw-k-yellow{fill:none;stroke:var(--chart-2);stroke-width:1.45;vector-effect:non-scaling-stroke}
.it-card .itw-cur{position:absolute;top:0;bottom:0;width:0;border-left:1px dashed var(--dim);opacity:.75;pointer-events:none}
.it-card .itw-cur-h{position:absolute;left:0;right:0;height:0;border-top:1px dashed var(--dim);opacity:.75;pointer-events:none}
.it-card .itw-cur[hidden],.it-card .itw-cur-h[hidden]{display:none}
.it-card .itw-plot-empty{position:absolute;inset:0;display:flex;align-items:center;justify-content:center;color:var(--dim);font-size:0.74rem;pointer-events:none}
.it-card .itw-plot-empty[hidden]{display:none}

@container (max-width:920px){.it-card .itw-top-strip{max-height:none;flex-wrap:wrap}.it-card .itw-anchors{grid-template-columns:repeat(2,minmax(0,1fr));width:100%}.it-card .itw-stage{grid-template-columns:minmax(0,1fr);height:auto;gap:8px}.it-card .itw-splitter{display:none}.it-card .itw-left{max-height:420px}.it-card .itw-right{min-height:380px}}
html[data-userfx="off"] .it-card :is(.itw-anchor,.itw-seg-btn,.itw-drop-pill,.itw-pin-pill,.itw-drop-caret,.itw-pill-btn,.itw-search,.itw-splitter-grip,.itw-drw-tab,.itw-drw-act,.itw-drw-row,.itw-drw-pin,.itw-drw-mv,.itw-tbl thead th,.itw-tr,.itw-tr td,.itw-row-grip,.itw-kbtn,.itw-note-tag,.itw-note-add,.itw-pv-note,.itw-np-btn,.itw-np-inp){transition:none !important;animation:none !important;transform:none !important}
@media (prefers-reduced-motion:reduce){.it-card :is(.itw-anchor,.itw-seg-btn,.itw-drop-pill,.itw-pin-pill,.itw-drop-caret,.itw-pill-btn,.itw-search,.itw-splitter-grip,.itw-drw-tab,.itw-drw-act,.itw-drw-row,.itw-drw-pin,.itw-drw-mv,.itw-tbl thead th,.itw-tr,.itw-tr td,.itw-row-grip,.itw-kbtn,.itw-note-tag,.itw-note-add,.itw-pv-note,.itw-np-btn,.itw-np-inp){transition:none !important;animation:none !important;transform:none !important}}
`;

export const injectWatchCss = (doc) => injectCss(WATCH_STYLE_ID, WATCH_CSS, doc);
