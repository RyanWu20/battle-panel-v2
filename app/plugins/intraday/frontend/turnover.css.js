// intraday 卡 · 两市量能 · 市场广度一体卡样式（100% themes.css 语义 token，零裸色、零硬编码时长、零布局过渡）
import { injectCss } from './css.js';

export const TURNOVER_CSS = `
.it-card .it-sector-split{display:grid;grid-template-columns:minmax(275px,315px) minmax(0,1fr);gap:12px;align-items:start}
.it-card .it-turnover-host{display:flex;flex-direction:column;gap:4px;min-width:0}
.it-card .to-cards{display:flex;flex-direction:column;gap:7px;flex:1 1 auto;min-width:0}
.it-card .it-to-card{background:color-mix(in srgb,var(--card2) 86%,var(--card));border:1px solid var(--line-soft);border-radius:var(--radius-md);padding:8px 10px;min-width:0;display:flex;flex-direction:column;justify-content:space-between;gap:5px}
.it-card .it-to-card .it-to-h{display:flex;align-items:center;justify-content:space-between;gap:4px;color:var(--dim);font-size:0.71rem;font-weight:600;white-space:nowrap}
.it-card .to-hd-sub{font-size:0.64rem;font-weight:500;color:var(--dim);font-family:var(--font-num);font-variant-numeric:tabular-nums;white-space:nowrap}
.it-card .to-delta-pill{display:inline-flex;align-items:center;padding:1px 7px;border-radius:var(--radius-pill);font-size:0.67rem;font-weight:600;font-family:var(--font-num);font-variant-numeric:tabular-nums;background:var(--card);color:var(--dim);border:1px solid var(--line-soft);white-space:nowrap}
.it-card .to-delta-pill.is-up{background:var(--up-bg);color:var(--up-ink,var(--up));border-color:color-mix(in srgb,var(--up) 36%,transparent)}
.it-card .to-delta-pill.is-dn{background:var(--down-bg);color:var(--down-ink,var(--down));border-color:color-mix(in srgb,var(--down) 36%,transparent)}
.it-card .it-to-card .src,.it-card .to-foot{font-size:0.64rem;line-height:1.3;color:var(--dim)}
.it-card .to-foot{text-align:right}
.it-card .it-to-card .it-tbl-b{width:100%;min-width:0;max-width:none;font-size:0.73rem}
.it-card .it-to-card .it-tbl-b th,.it-card .it-to-card .it-tbl-b td{padding:3px 4px}

.it-card .to-c-breadth{gap:6px;padding:8px 10px 9px}
.it-card .to-mtn{display:grid;grid-template-columns:repeat(11,minmax(0,1fr));gap:3px;align-items:end;padding-top:2px}
.it-card .to-hm-col{display:flex;flex-direction:column;align-items:center;gap:3px;min-width:0}
.it-card .to-hm-n{font-size:0.68rem;font-weight:700;font-family:var(--font-num);font-variant-numeric:tabular-nums;line-height:1.1;white-space:nowrap;color:var(--dim)}
.it-card .to-hm-col:is(.is-up-lim,.is-up,.is-up-main) .to-hm-n{color:var(--up-ink,var(--up))}
.it-card .to-hm-col:is(.is-dn-lim,.is-dn,.is-dn-main) .to-hm-n{color:var(--down-ink,var(--down))}
.it-card .to-hm-col.is-na .to-hm-n{color:var(--dim);opacity:0.55;font-weight:500}
.it-card .to-hm-stage{width:100%;max-width:18px;height:52px;display:flex;align-items:flex-end;justify-content:center}
.it-card .to-hm-bar{display:block;width:100%;border-radius:3.5px 3.5px 1.5px 1.5px;background:color-mix(in srgb,var(--dim) 55%,var(--card3))}
.it-card .to-hm-col.is-up-main .to-hm-bar{background:var(--up)}
.it-card .to-hm-col.is-up .to-hm-bar{background:color-mix(in srgb,var(--up) 82%,var(--card))}
.it-card .to-hm-col.is-up-lim .to-hm-bar{background:color-mix(in srgb,var(--up-solid,var(--up)) 92%,var(--fg-strong))}
.it-card .to-hm-col.is-dn-main .to-hm-bar{background:var(--down)}
.it-card .to-hm-col.is-dn .to-hm-bar{background:color-mix(in srgb,var(--down) 82%,var(--card))}
.it-card .to-hm-col.is-dn-lim .to-hm-bar{background:color-mix(in srgb,var(--down-solid,var(--down)) 92%,var(--fg-strong))}
.it-card .to-hm-col.is-na .to-hm-bar{background:transparent;border:1px dashed var(--line)}
.it-card .to-hm-lbl{font-size:0.65rem;color:var(--dim);font-family:var(--font-num);line-height:1.1;white-space:nowrap}
.it-card .to-hm-col.is-up-lim .to-hm-lbl{color:var(--up-ink,var(--up));font-weight:600}
.it-card .to-hm-col.is-dn-lim .to-hm-lbl{color:var(--down-ink,var(--down));font-weight:600}

.it-card .to-tug{display:flex;align-items:center;gap:8px;margin-top:1px}
.it-card .to-tug-n{font-size:0.86rem;font-weight:700;font-family:var(--font-num);font-variant-numeric:tabular-nums;line-height:1;white-space:nowrap}
.it-card .to-tug-n.is-up{color:var(--up-ink,var(--up))}
.it-card .to-tug-n.is-dn{color:var(--down-ink,var(--down))}
.it-card .to-tug-track{flex:1 1 auto;height:7px;border-radius:var(--radius-pill);overflow:hidden;background:var(--card)}
.it-card .to-tug-svg{display:block;width:100%;height:100%}
.it-card .to-tug-up{fill:var(--up)}
.it-card .to-tug-flat{fill:color-mix(in srgb,var(--dim) 56%,var(--card3))}
.it-card .to-tug-dn{fill:var(--down)}
.it-card .to-mtn-note{font-size:0.64rem;color:var(--dim);text-align:center;line-height:1.35}

.it-card .to-bento-trio{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:7px;flex:1 1 auto;align-items:stretch}
.it-card .to-bento-trio > .it-to-card{padding:7px 9px;gap:5px}
.it-card .to-tile-top{display:flex;flex-direction:column;gap:2px;min-width:0}
.it-card .to-tile-v{font-size:0.84rem;font-weight:700;color:var(--fg-strong);font-family:var(--font-num);font-variant-numeric:tabular-nums;line-height:1.22;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.it-card .to-tile-v.is-up{color:var(--up-ink,var(--up))}
.it-card .to-tile-v.is-dn{color:var(--down-ink,var(--down))}
.it-card .to-tile-v em{font-style:normal}
.it-card .to-tile-v em.up{color:var(--up-ink,var(--up))}
.it-card .to-tile-v em.down{color:var(--down-ink,var(--down))}
.it-card .to-tile-v small{font-size:0.68rem;font-weight:600;opacity:0.9;margin-left:2px}

.it-card .to-chart{display:block;width:100%;height:42px;background:var(--card);border-radius:var(--radius-sm);border:1px solid var(--line-soft)}
.it-card .to-chart .to-today,.it-card .to-chart .to-prev,.it-card .to-chart .to-mid{vector-effect:non-scaling-stroke}
.it-card .to-chart .to-prev-area{fill:color-mix(in srgb,var(--chart-ref,var(--dim)) 14%,transparent)}
.it-card .to-chart .to-prev{fill:none;stroke:color-mix(in srgb,var(--chart-ref,var(--dim)) 68%,var(--card));stroke-width:1.35;stroke-linecap:round;stroke-linejoin:round}
.it-card .to-chart .to-today{fill:none;stroke:var(--chart-2,var(--warn));stroke-width:2.05;stroke-linecap:round;stroke-linejoin:round}
.it-card .to-chart .to-today-dot{fill:var(--chart-2,var(--warn));stroke:var(--card);stroke-width:1.1}
.it-card .to-chart .to-mid{stroke:var(--line);stroke-width:1;stroke-dasharray:2 3}

.it-card .to-kv-list,.it-card .to-mini-rows{display:flex;flex-direction:column;gap:1.5px}
.it-card .to-kv,.it-card .to-mini-r{display:flex;align-items:baseline;justify-content:space-between;gap:4px;font-size:0.65rem;line-height:1.32}
.it-card .to-kv .to-lab,.it-card .to-mini-r > span{color:var(--dim);white-space:nowrap}
.it-card .to-kv .to-val,.it-card .to-mini-r > b{font-weight:600;font-size:0.68rem;text-align:right;font-family:var(--font-mono);font-variant-numeric:tabular-nums;color:var(--fg-strong);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.it-card .to-mini-r em{font-style:normal}
.it-card .to-mini-r em.up,.it-card .to-kv .up{color:var(--up-ink,var(--up))}
.it-card .to-mini-r em.down,.it-card .to-kv .down{color:var(--down-ink,var(--down))}
.it-card .to-mini-r i.src{font-style:normal}

.it-card .to-style-svg{display:block;width:100%;height:50px;background:var(--card);border-radius:var(--radius-sm);border:1px solid var(--line-soft)}
.it-card .to-sb-zero{stroke:var(--line);stroke-width:1;vector-effect:non-scaling-stroke}
.it-card .to-sb-up{fill:var(--up)}
.it-card .to-sb-dn{fill:var(--down)}
.it-card .to-sb-lbl{fill:var(--dim);font-size:10.5px;font-family:var(--font-ui)}
.it-card .to-style-pcts{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));text-align:center;font-size:0.64rem;font-weight:600;font-family:var(--font-mono);font-variant-numeric:tabular-nums;color:var(--dim)}
.it-card .to-style-pcts .up{color:var(--up-ink,var(--up))}
.it-card .to-style-pcts .down{color:var(--down-ink,var(--down))}

.it-card .to-seal-viz{display:flex;align-items:center;padding:8px 8px;background:var(--card);border-radius:var(--radius-sm);border:1px solid var(--line-soft);min-height:42px}
.it-card .to-seal-bar{display:flex;width:100%;height:9px;border-radius:var(--radius-pill);overflow:hidden;gap:2px;background:var(--card2)}
.it-card .to-sl-seg{display:block;height:100%;min-width:2px}
.it-card .to-sl-seg.is-up{background:var(--up)}
.it-card .to-sl-seg.is-dn{background:var(--down)}
.it-card .to-sl-seg.is-flat{background:var(--line)}
.it-card .to-mini-empty{display:flex;align-items:center;justify-content:center;min-height:42px;padding:4px 6px;border-radius:var(--radius-sm);background:var(--card);border:1px solid var(--line-soft);color:var(--dim);font-size:0.64rem;text-align:center;line-height:1.35}
.it-card .to-mini-empty.is-dashed{border-style:dashed}

.it-card .it-macro-top .it-turnover-host{flex:1 1 auto;justify-content:space-between}
@media (max-width:1024px){.it-card .it-sector-split{grid-template-columns:minmax(0,1fr)}}
@container (max-width:1040px){.it-card .it-sector-split{grid-template-columns:minmax(0,1fr)}}
@container (max-width:640px){.it-card .to-bento-trio{grid-template-columns:minmax(0,1fr)}}
`;

export const injectTurnoverCss = (doc) => injectCss('intraday-turnover-css', TURNOVER_CSS, doc);
