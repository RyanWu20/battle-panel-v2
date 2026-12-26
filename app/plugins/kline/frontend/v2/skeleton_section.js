/** K线 v2 · 体检抽屉内「自适应操盘骨架与动态均线诊断」卡片（纯因果客户端计算，兼容个股/ETF/指数与回放防未来，零裸色值）。 */
import { isCandlePeriod, isEtfCode } from './store.js?v=0.9.73';
import { calcSkeleton } from './skeleton_calc.js?v=0.9.73';
import { esc, fmt, fmtPct, num } from './theme.js?v=0.9.73';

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
body .klv2 .klv2-sk-btn.is-on{background:var(--accent-bg);border-color:var(--accent);color:var(--accent-ink);font-weight:600;}
.klv2-sk-sub{font-size:0.66rem;color:var(--dim);font-weight:600;padding-top:4px;border-top:1px solid var(--line-soft);}
.klv2-sk-list{gap:5px;}
.klv2-sk-row{gap:6px;font-size:0.68rem;}
.klv2-sk-lab{flex:0 0 78px;color:var(--dim);white-space:nowrap;overflow:hidden;text-overflow:ellipsis;}
.klv2-sk-row.is-win .klv2-sk-lab{color:var(--fg-strong);font-weight:600;}
.klv2-sk-track{flex:1 1 auto;height:5px;border-radius:var(--r-base-pill);background:var(--card);border:1px solid var(--line-soft);overflow:hidden;}
.klv2-sk-fill{display:block;height:100%;border-radius:var(--r-base-pill);background:var(--dim);}
.klv2-sk-row.is-win .klv2-sk-fill{background:var(--accent);}
.klv2-sk-meta{flex:0 0 64px;text-align:right;font-family:var(--font-num);color:var(--dim);font-size:0.65rem;white-space:nowrap;}
.klv2-sk-row.is-win .klv2-sk-meta{color:var(--fg-strong);font-weight:600;}
`;

const PERIOD_CN = Object.freeze({ d: '日线', w: '周线', m60: '60分', m30: '30分', m15: '15分', m5: '5分', m1: '1分' });
const TONE_BY_CONF = Object.freeze({ high: 'core', medium: 'good', low: 'warn', none: 'mut' });

export function buildSkeletonCardModel(bars, opts) {
  const o = opts || {}, code = String(o.code || '').trim().toUpperCase(), period = String(o.period || 'd');
  const isEtf = isEtfCode(code), dec = isEtf ? 3 : 2;
  const sk = calcSkeleton(bars, { code, period, isEtf, mode: o.mode || 'auto', lookback: o.lookback || 60 });
  const lv = sk.levels || {}, kvs = [];
  if (sk.available && sk.regime !== 'NOISY') {
    if (lv.primaryPrice != null) kvs.push(['主操盘线', `${fmt(lv.primaryPrice, dec)} (${fmtPct(lv.distPct, 1)})`]);
    if (lv.defensePrice != null) kvs.push([lv.defenseLabel || '破位防守', fmt(lv.defensePrice, dec)]);
    if (sk.tactical) kvs.push([`护航·${sk.tactical.label}`, fmt(sk.tactical.price, dec)]);
    else if (sk.envelope) kvs.push([`${lv.upperLabel || '上轨'} / ${lv.lowerLabel || '下轨'}`, `${fmt(lv.upperPrice, dec)} / ${fmt(lv.lowerPrice, dec)}`]);
    kvs.push(['实证应验 / 换锚', `${sk.stats?.winCount ?? sk.anchors.length}次 / 60根${sk.stats.switchCount60}换`]);
  } else if (sk.available) {
    kvs.push(['效率比 ER30', sk.stats.er30.toFixed(2)]);
    kvs.push(['日均波幅 ATR', `${sk.stats.atrPct.toFixed(2)}%`]);
  }
  return {
    ...sk, dec, periodCn: PERIOD_CN[period] || period,
    toneCls: TONE_BY_CONF[sk.confidence] || 'mut',
    cardCls: sk.confidence === 'high' ? 'is-high' : (sk.confidence === 'medium' ? 'is-med' : ''),
    kvs,
  };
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
    slot.main.skeleton = Object.assign({ enabled: false, mode: 'auto', lookback: 60, showAnchors: true, showRails: true, showDefense: true, showTactical: true }, slot.main.skeleton || {});
    slot.main.skeleton.enabled = !slot.main.skeleton.enabled;
    store?.applySettings?.({ tpl: { active: idx, saved } });
  }

  function paint() {
    if (unmounted || !lastCode || !Array.isArray(lastBars)) return null;
    const cfg = skCfgOf(), m = buildSkeletonCardModel(lastBars, { code: lastCode, period: lastPeriod, mode: cfg.mode, lookback: cfg.lookback });
    const on = isOverlayOn();
    const badges = [
      `<span class="klv2-tag ${esc(m.toneCls)}">${esc(m.regime === 'NOISY' || !m.available ? m.regimeCn : `${m.familyCn} · ${m.winnerLabel}`)}</span>`,
      m.available ? `<span class="klv2-sk-pill"><span class="klv2-rk">骨性契合</span><span class="klv2-sk-num">${Math.round(m.score)}/100</span></span>` : '',
      m.stats?.overextended ? '<span class="klv2-tag warn">乖离偏热·盯护航线</span>' : '',
    ].filter(Boolean).join('');
    const kvsHtml = m.kvs.length ? `<div class="klv2-rkvs">${m.kvs.map(([k, v]) => `<div class="klv2-rkv"><span class="klv2-rk">${esc(k)}</span><span class="klv2-rv">${esc(v)}</span></div>`).join('')}</div>` : '';
    const candsHtml = m.candidates.length ? `<div class="klv2-sk-sub">多流派操盘线因果竞速榜（近${num(cfg.lookback) || 60}根）</div><div class="klv2-sk-list">${m.candidates.slice(0, 4).map((c) => {
      const isWin = m.regime !== 'NOISY' && c.key === m.winnerKey;
      const metaTxt = `${Math.round(c.score)}分 · ${c.wins}/${c.tests}验`;
      return `<div class="klv2-sk-row${isWin ? ' is-win' : ''}" title="${esc(`${c.familyCn} · ${c.label} ｜ 现值 ${fmt(c.price, m.dec)} ｜ 应验 ${c.wins}/${c.tests} 次 ｜ 穿轴率 ${c.whipRatePct}%`)}"><span class="klv2-sk-lab">${esc((isWin ? '★ ' : '') + c.label)}</span><div class="klv2-sk-track"><i class="klv2-sk-fill" style="width:${Math.max(4, Math.min(100, Math.round(c.score)))}%"></i></div><span class="klv2-sk-meta">${esc(metaTxt)}</span></div>`;
    }).join('')}</div>` : '';

    containerEl.hidden = false;
    containerEl.innerHTML = `<div class="klv2-rsec"><div class="klv2-rsec-hd"><span>自适应操盘骨架</span><span class="klv2-rk">${esc(m.periodCn)} · 因果识别</span></div>`
      + `<div class="klv2-sk-card ${m.cardCls}"><div class="klv2-sk-top"><div class="klv2-sk-badges">${badges}</div></div>`
      + `<div class="klv2-sk-verdict">${esc(m.verdict)}</div>${kvsHtml}`
      + `<button type="button" class="klv2-sk-btn${on ? ' is-on' : ''}" data-sk-toggle="1">${on ? '✓ 主图已叠加自适应操盘骨架（点击关闭）' : '在主图叠加自适应操盘骨架'}</button>`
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
    const my = ++seq, before = stNow()?.minuteBefore || undefined;
    return dataCache.getCandle(c, p, { limit: 240, includeMf: false, scope: SCOPE_SKEL, force, ...(before ? { before } : {}) })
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
