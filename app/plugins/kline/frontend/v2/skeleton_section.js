/** K线 v2 · 体检抽屉内「自适应快慢双轨骨架 v2」诊断卡片（纯因果客户端计算，兼容个股/ETF/指数与 Sim Replay 防未来，零裸色值）。 */
import { isCandlePeriod, isEtfCode, isMarketIndex, isTiIndex } from './store.js?v=0.9.80';
import { calcSkeleton } from './skeleton_calc.js?v=0.9.80';
import { fuseSkeletonStruct } from './struct_calc.js?v=0.9.80';
import { esc, fmt, fmtPct, num } from './theme.js?v=0.9.80';

const STYLE_ID = 'klv2-skel-sec-css', SCOPE_SKEL = 'skel_drawer';

const SKEL_SEC_CSS = `
.klv2-sk-card,.klv2-sk-body,.klv2-sk-list{display:flex;flex-direction:column;}
.klv2-sk-card{gap:8px;padding:10px;border-radius:var(--r-base-md);border:1px solid var(--line-soft);background:var(--card2);}
.klv2-sk-card.is-high{border-color:color-mix(in srgb,var(--accent-solid) 52%,var(--line));box-shadow:inset 3px 0 0 var(--accent-solid);}
.klv2-sk-card.is-med{border-color:color-mix(in srgb,var(--warn-solid) 46%,var(--line));}
.klv2-sk-top,.klv2-sk-badges,.klv2-sk-row{display:flex;align-items:center;}
.klv2-sk-top{justify-content:space-between;gap:6px;flex-wrap:wrap;}
.klv2-sk-badges{gap:5px;flex-wrap:wrap;}
.klv2-sk-pill{display:inline-flex;align-items:center;gap:4px;padding:2px 7px;border-radius:var(--r-base-sm);border:1px solid var(--line);background:var(--card);font-size:0.69rem;}
.klv2-sk-num{font-family:var(--font-num);font-weight:700;color:var(--fg-strong);}
.klv2-sk-verdict{font-size:0.72rem;line-height:1.5;color:var(--fg-strong);}
body .klv2 .klv2-sk-btn{width:100%;display:inline-flex;align-items:center;justify-content:center;gap:5px;min-height:26px;padding:4px 8px;border-radius:var(--r-base-sm);border:1px solid var(--line);background:var(--card);color:var(--fg);font-size:0.7rem;cursor:pointer;transition:border-color var(--fx-fast) var(--ease-standard),background var(--fx-fast) var(--ease-standard),color var(--fx-fast) var(--ease-standard);}
body .klv2 .klv2-sk-btn:hover:not(:disabled){border-color:var(--accent);background:var(--card2);color:var(--fg-strong);}
body .klv2 .klv2-sk-btn:focus-visible{outline:2px solid var(--accent);outline-offset:1px;}
body .klv2 .klv2-sk-btn:active:not(:disabled){transform:translateY(0.5px);}
body .klv2 .klv2-sk-btn.is-on{background:var(--accent-bg);border-color:var(--accent);color:var(--accent-ink);font-weight:600;}
.klv2-sk-sub{font-size:0.66rem;color:var(--dim);font-weight:600;padding-top:4px;border-top:1px solid var(--line-soft);}
.klv2-sk-list{gap:5px;}
.klv2-sk-row{gap:6px;font-size:0.68rem;}
.klv2-sk-lab{flex:0 0 78px;color:var(--dim);white-space:nowrap;overflow:hidden;text-overflow:ellipsis;}
.klv2-sk-row.is-win .klv2-sk-lab{color:var(--fg-strong);font-weight:600;}
.klv2-sk-track{flex:1 1 auto;height:5px;border-radius:var(--r-base-pill);background:var(--card);border:1px solid var(--line-soft);overflow:hidden;}
.klv2-sk-fill{display:block;height:100%;border-radius:var(--r-base-pill);background:var(--dim);}
.klv2-sk-row.is-win .klv2-sk-fill{background:var(--accent);}
.klv2-sk-row.is-win.is-slow .klv2-sk-fill{background:var(--warn);}
.klv2-sk-meta{flex:0 0 68px;text-align:right;font-family:var(--font-num);color:var(--dim);font-size:0.65rem;white-space:nowrap;}
.klv2-sk-row.is-win .klv2-sk-meta{color:var(--fg-strong);font-weight:600;}
.klv2 .klv2-sk-card .klv2-rkv.is-wide{align-items:flex-start;gap:8px;}
.klv2 .klv2-sk-card .klv2-rkv.is-wide .klv2-rv{white-space:normal;overflow:visible;text-overflow:clip;text-align:right;line-height:1.35;}
`;

const PERIOD_CN = Object.freeze({ d: '日线', w: '周线', m60: '60分', m30: '30分', m15: '15分', m5: '5分', m1: '1分' });
const TONE_BY_STATE = Object.freeze({ BULL_RESONANCE: 'core', BULL_PULLBACK: 'good', BEAR_REBOUND: 'warn', BEAR_SUPPRESS: 'bad', NOISY_WAIT: 'mut', INSUFFICIENT: 'mut' });
const TONE_BY_CONF = Object.freeze({ high: 'core', medium: 'good', low: 'warn', none: 'mut' });

export function buildSkeletonCardModel(bars, opts) {
  const o = opts || {}, code = String(o.code || '').trim().toUpperCase(), period = String(o.period || 'd');
  const isEtf = isEtfCode(code), dec = isEtf ? 3 : 2;
  const sk = calcSkeleton(bars, { code, period, isEtf, mode: o.mode || 'auto', lookback: o.lookback || 60 });
  const fused = sk.available ? fuseSkeletonStruct(bars, sk, { isEtf, showFast: o.showFast !== false, showRails: o.showRails !== false, showGaps: o.showGaps !== false, showStruct: o.showStruct !== false, showLines: o.showLines !== false, showLevels: o.showLevels !== false }) : null;
  const lv = sk.levels || {}, fl = sk.fastLine, sl = sk.slowLine, kvs = [];
  if (sk.available && sk.regime === 'TREND_MA' && fl && sl) {
    kvs.push(['快线（节奏）', `${fl.label} ${fmt(fl.price, dec)} (${fmtPct(fl.distPct, 1)} · ${fl.wins}/${fl.tests}稳)`, true]);
    kvs.push(['慢线（多空底）', `${sl.label} ${fmt(sl.price, dec)} (${fmtPct(sl.distPct, 1)} · ${sl.wins}/${sl.tests}稳)`, true]);
    kvs.push([`1R ${lv.defenseLabel || '破底防守'}`, fmt(sl.defensePrice ?? lv.defensePrice, dec)]);
    kvs.push(['应验 / 跨度', `${sk.stats.winCount}次 / ${sk.stats.periodRatio.toFixed(1)}×`]);
  } else if (sk.available && sk.envelope) {
    const uw = sk.envelope.upperWickPrice, lw = sk.envelope.lowerWickPrice;
    kvs.push([`${lv.upperLabel || '上轨'} / ${lv.lowerLabel || '下轨'}`, `${fmt(lv.upperPrice, dec)} / ${fmt(lv.lowerPrice, dec)}`, true]);
    if (uw != null && lw != null) kvs.push(['影线试盘缓冲带', `顶针 ${fmt(uw, dec)} / 底针 ${fmt(lw, dec)}`, true]);
    else if (uw != null) kvs.push(['上影试盘缓冲带', `${fmt(lv.upperPrice, dec)}~${fmt(uw, dec)} (防冲高诱多)`, true]);
    else if (lw != null) kvs.push(['下影试盘缓冲带', `${fmt(lw, dec)}~${fmt(lv.lowerPrice, dec)} (前低探针区)`, true]);
    kvs.push(['中轴（偏离）', `${fmt(lv.primaryPrice, dec)} (${fmtPct(lv.distPct, 1)})`, true]);
    if (lv.defensePrice != null) kvs.push([`1R ${lv.defenseLabel || '破轨防守'}`, fmt(lv.defensePrice, dec)]);
    kvs.push(['应验 / 带宽', `${sk.stats.winCount}次 / ${sk.envelope.widthPct.toFixed(1)}%`]);
  } else if (sk.available) {
    kvs.push(['效率比 ER30', sk.stats.er30.toFixed(2)]);
    kvs.push(['日均波幅 ATR', `${sk.stats.atrPct.toFixed(2)}%`]);
  }
  if (fused?.targets?.length) {
    const tg = fused.targets[0];
    kvs.push([tg.drawerKey, `${fmt(tg.price, dec)} (${tg.note})`, true]);
  }
  if (fused?.resonances?.length) {
    kvs.push(['★ 跨维共振', fused.resonances.map((r) => `${r.railLabel}×${r.structLabel} ${fmt(r.price, dec)}`).join(' · '), true]);
  } else if (fused) {
    const sp = [...(fused.lines || []).map((l) => `${l.label} ${fmt(l.projPrice, dec)}`), ...(fused.levels || []).filter((l) => l.kind === 'climaxFloor').map((l) => `守低 ${fmt(l.price, dec)}`), fused.gaps?.length ? `缺口 ${fused.gaps.length}处` : ''].filter(Boolean);
    if (sp.length) kvs.push(['融合结构', sp.slice(0, 2).join(' · '), true]);
  }
  const stateLabel = !sk.available || sk.regime === 'NOISY' ? sk.regimeCn : (sk.regime === 'TREND_MA' ? sk.pairStateCn : `${sk.regimeCn} · ${sk.winnerLabel}`);
  const toneCls = sk.regime === 'TREND_MA' ? (TONE_BY_STATE[sk.pairState] || 'core') : (TONE_BY_STATE[sk.pairState] || TONE_BY_CONF[sk.confidence] || 'mut');
  return {
    ...sk, resonances: fused?.resonances || [], targets: fused?.targets || [], dec, periodCn: PERIOD_CN[period] || period, stateLabel, toneCls,
    cardCls: sk.confidence === 'high' ? 'is-high' : (sk.confidence === 'medium' ? 'is-med' : ''),
    kvs,
  };
}

function renderCandRows(rows, winKey, dec, isSlow) {
  return rows.map((c) => {
    const isWin = !!winKey && c.key === winKey, metaTxt = `${Math.round(c.score)}分 · ${c.wins}/${c.tests}稳`;
    const cls = `klv2-sk-row${isWin ? ' is-win' : ''}${isSlow ? ' is-slow' : ''}`;
    const tip = `${c.familyCn} · ${c.label} ｜ 现值 ${fmt(c.price, dec)} ｜ 应验 ${c.wins}/${c.tests} 次 ｜ 穿轴率 ${c.whipRatePct}%`;
    return `<div class="${cls}" title="${esc(tip)}"><span class="klv2-sk-lab">${esc((isWin ? '★ ' : '') + c.label)}</span><div class="klv2-sk-track"><i class="klv2-sk-fill" style="width:${Math.max(4, Math.min(100, Math.round(c.score)))}%"></i></div><span class="klv2-sk-meta">${esc(metaTxt)}</span></div>`;
  }).join('');
}

export function mountSkeletonSection(containerEl, store, dataCache) {
  const doc = containerEl?.ownerDocument || (typeof document !== 'undefined' ? document : null);
  if (!doc || !containerEl) return { load: () => Promise.resolve(null), clear: () => {}, unmount: () => {} };
  if (doc.head && !doc.getElementById(STYLE_ID)) doc.head.appendChild(Object.assign(doc.createElement('style'), { id: STYLE_ID, textContent: SKEL_SEC_CSS }));

  let seq = 0, simEpoch = 0, lastSig = '', lastBars = null, lastCode = '', lastPeriod = 'd', unmounted = false;
  const win = doc.defaultView || (typeof window !== 'undefined' ? window : null);
  const stNow = () => store?.get?.() || null;
  const skCfgOf = () => stNow()?.settings?.main?.skeleton || { enabled: false, mode: 'auto', lookback: 60 };
  const isOverlayOn = () => !!skCfgOf().enabled;
  const candlePeriodOf = () => { const p = stNow()?.period || 'd'; return isCandlePeriod(p) ? p : (stNow()?.lastCandlePeriod || 'd'); };
  const simWatermarkOf = () => {
    const s = stNow(), sc = win?.__simClock || win?.__panelSimClock || null;
    return [simEpoch, s?.minuteBefore || '', s?.intradayDate || '', sc?.as_of_date || sc?.asOfDate || '', sc?.as_of_time || sc?.asOfTime || '', sc?.revealed ? 1 : 0].join(':');
  };

  function toggleMainOverlay() {
    const st = stNow()?.settings; if (!st?.tpl?.saved) return;
    const idx = Number.isInteger(Number(stNow()?.activeTpl)) ? Number(stNow().activeTpl) : 0;
    const saved = JSON.parse(JSON.stringify(st.tpl.saved)), slot = saved[idx] || saved[0];
    if (!slot?.main) return;
    slot.main.skeleton = Object.assign({ enabled: false, mode: 'auto', lookback: 60, showFast: true, showAnchors: true, showRails: true, showDefense: true, showGaps: true, showStruct: true }, slot.main.skeleton || {});
    slot.main.skeleton.enabled = !slot.main.skeleton.enabled;
    store?.applySettings?.({ tpl: { active: idx, saved } });
  }

  function paint() {
    if (unmounted || !lastCode || !Array.isArray(lastBars)) return null;
    const cfg = skCfgOf(), lb = num(cfg.lookback) || 60, m = buildSkeletonCardModel(lastBars, { code: lastCode, period: lastPeriod, mode: cfg.mode, lookback: lb, showFast: (cfg.showFast ?? cfg.showTactical) !== false, showRails: cfg.showRails !== false, showGaps: cfg.showGaps !== false, showStruct: cfg.showStruct !== false, showLines: cfg.showLines !== false, showLevels: cfg.showLevels !== false });
    const on = isOverlayOn();
    const badges = [
      `<span class="klv2-tag ${esc(m.toneCls)}">${esc(m.stateLabel)}</span>`,
      m.available ? `<span class="klv2-sk-pill"><span class="klv2-rk">综合契合</span><span class="klv2-sk-num">${Math.round(m.score)}/100</span></span>` : '',
      m.regime === 'TREND_MA' ? `<span class="klv2-sk-pill"><span class="klv2-rk">${esc(m.winnerLabel)}</span></span>` : '',
      m.resonances?.length ? `<span class="klv2-tag warn">${esc(m.resonances[0].tag)}</span>` : '',
    ].filter(Boolean).join('');
    const kvsHtml = m.kvs.length ? `<div class="klv2-rkvs">${m.kvs.map(([k, v, w]) => `<div class="klv2-rkv${w ? ' is-wide' : ''}"><span class="klv2-rk">${esc(k)}</span><span class="klv2-rv" title="${esc(v)}">${esc(v)}</span></div>`).join('')}</div>` : '';
    let candsHtml = '';
    if (m.envelope && m.candidates.length) {
      candsHtml = `<div class="klv2-sk-sub">包络与均线Top对比（近${lb}根）</div><div class="klv2-sk-list">${renderCandRows(m.candidates.slice(0, 4), m.winnerKey, m.dec, false)}</div>`;
    } else if (m.fastCandidates.length || m.slowCandidates.length) {
      const fWin = m.regime === 'TREND_MA' ? m.fastLine?.key : '', sWin = m.regime === 'TREND_MA' ? m.slowLine?.key : '';
      candsHtml = (m.fastCandidates.length ? `<div class="klv2-sk-sub">快线池 Top-3（卡节奏 · 近${Math.min(35, lb)}根）</div><div class="klv2-sk-list">${renderCandRows(m.fastCandidates, fWin, m.dec, false)}</div>` : '')
        + (m.slowCandidates.length ? `<div class="klv2-sk-sub">慢线池 Top-3（定多空 · 近${lb}根）</div><div class="klv2-sk-list">${renderCandRows(m.slowCandidates, sWin, m.dec, true)}</div>` : '');
    }

    containerEl.hidden = false;
    containerEl.innerHTML = `<div class="klv2-rsec"><div class="klv2-rsec-hd"><span>自适应快慢双轨骨架</span><span class="klv2-rk">${esc(m.periodCn)} · 因果识别</span></div>`
      + `<div class="klv2-sk-card ${m.cardCls}"><div class="klv2-sk-top"><div class="klv2-sk-badges">${badges}</div></div>`
      + `<div class="klv2-sk-verdict">${esc(m.verdict)}</div>${kvsHtml}`
      + `<button type="button" class="klv2-sk-btn${on ? ' is-on' : ''}" data-sk-toggle="1">${on ? '✓ 主图已叠加双轨骨架（点击恢复默认黄白线）' : '在主图叠加自适应双轨骨架'}</button>`
      + `${candsHtml}</div></div>`;
    const btn = containerEl.querySelector?.('[data-sk-toggle="1"]');
    if (btn) btn.onclick = (ev) => { ev?.stopPropagation?.(); toggleMainOverlay(); };
    return m;
  }

  function clear() { seq += 1; lastSig = ''; lastBars = null; lastCode = ''; containerEl.hidden = true; containerEl.textContent = ''; dataCache?.abortScope?.(SCOPE_SKEL); }

  function load(code, opts) {
    if (unmounted) return Promise.resolve(null);
    const c = String(code || stNow()?.code || '').trim().toUpperCase(), p = candlePeriodOf(), force = !!opts?.force;
    if (!c || typeof dataCache?.getCandle !== 'function') { clear(); return Promise.resolve(null); }
    const cfg = skCfgOf(), sig = `${c}|${p}|${cfg.mode}|${cfg.lookback}|${simWatermarkOf()}`;
    if (!force && sig === lastSig && lastBars) return Promise.resolve(paint());
    const my = ++seq, s = stNow(), isTi = s?.code === c ? !!s?.isTi : isTiIndex(c), isMkt = s?.code === c ? !!s?.isMarketIndex : isMarketIndex(c);
    const chipsOn = !!s?.settings?.tools?.chips && !isTi && !isMkt;
    return dataCache.getCandle(c, p, { limit: (p === 'd' && chipsOn) ? 480 : 320, includeMf: false, includeChipsMeta: chipsOn, scope: SCOPE_SKEL, force })
      .then((res) => {
        if (unmounted || my !== seq) return null;
        const bars = Array.isArray(res?.bars) ? res.bars : [];
        if (!bars.length) { clear(); return null; }
        lastCode = c; lastPeriod = p; lastBars = bars; lastSig = sig;
        return paint();
      })
      .catch(() => { if (!unmounted && my === seq) clear(); return null; });
  }

  const isDrawerActive = () => { const s = stNow(); return !!(s?.open && (s.rightDrawerOpen || s.viewMode === 'split') && s.rightDrawerTab === 'score'); };
  const onSimClock = () => {
    if (unmounted) return;
    seq += 1; simEpoch += 1; lastSig = ''; lastBars = null; dataCache?.abortScope?.(SCOPE_SKEL);
    const c = String(stNow()?.code || lastCode || '').trim().toUpperCase();
    if (c && isDrawerActive()) void load(c, { force: true });
  };
  win?.addEventListener?.('panel:sim-clock-change', onSimClock);

  const unsub = store?.on ? store.on(['settings', 'activeTpl', 'period:change'], () => {
    if (!lastCode || containerEl.hidden) return;
    const p = candlePeriodOf(), wm = simWatermarkOf(), cfg = skCfgOf(), nextSig = `${lastCode}|${p}|${cfg.mode}|${cfg.lookback}|${wm}`;
    if (p !== lastPeriod || nextSig !== lastSig) load(lastCode, { force: false }); else paint();
  }) : () => {};

  return { load, clear, unmount() { if (unmounted) return; unmounted = true; win?.removeEventListener?.('panel:sim-clock-change', onSimClock); unsub(); clear(); } };
}
