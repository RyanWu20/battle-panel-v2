// factor 工作台 V1.10 · 右栏 42%（顶部吸顶「当前配方检查单」+ 🔬深度验真 + 三方案/战法提纯自然滚动结果 · <= 600 行）
import {
  DEFAULT_MARKET_GATES, DEFAULT_STYLE_POOLS, PET_QUIPS, ROLE_META,
  SLOT_LABELS, THEATER_STEPS, TIGHTNESS_META, analyzeBasketClient,
  normalizeExitSelection, resolveBaseStrategyLabel, resolveIngredient,
} from './market_meta.js';
import { renderArenaInspector, renderStyleContrastBox } from './arena_view.js';
import { renderDeepVerifyBox } from './deep_verify_view.js';
import { resolveExitCatalog } from './exit_view.js';
import { renderPurifyCurveSvg, renderReactionResultPane } from './reaction_view.js';
import { esc } from './workbench_view.js';

function buildPolyline(series, minV, maxV, w, h, padX, padY) {
  const n = series.length;
  if (n < 2) return '';
  const span = Math.max(1e-6, maxV - minV);
  const pts = [];
  for (let i = 0; i < n; i += 1) {
    const x = padX + ((w - padX * 2) * i) / (n - 1);
    const v = Number(series[i]);
    const y = padY + (h - padY * 2) * (1 - ((isFinite(v) ? v : 1) - minV) / span);
    pts.push(`${x.toFixed(1)},${y.toFixed(1)}`);
  }
  return pts.join(' ');
}

function renderNavSvg(curves, qTerm, horizonDays = 20) {
  if (curves?.curve_kind === 'purify3col' || (Array.isArray(curves?.kept_nav) && curves.kept_nav.length >= 2)) {
    return renderPurifyCurveSvg(curves, horizonDays, esc);
  }
  const qNavs = curves?.q_navs || [], exNav = curves?.excess_nav || [];
  if (!qNavs.length || !exNav.length) return `<div class="fw-dim" style="padding:1rem;text-align:center">点击已存配方即可加载逐日净值曲线</div>`;
  const q1 = qNavs[0] || [], q3 = qNavs[2] || [], q5 = qNavs[qNavs.length - 1] || [];
  const allVals = [...q1, ...q3, ...q5, ...exNav, 1.0].filter((v) => isFinite(v));
  const minV = Math.min(...allVals) * 0.992, maxV = Math.max(...allVals) * 1.008;
  const w = 460, h = 160, px = 14, py = 14;
  const yBase = py + (h - py * 2) * (1 - (1.0 - minV) / Math.max(1e-6, maxV - minV));
  const dates = curves?.dates || [];
  return `<svg class="fw-svg" viewBox="0 0 ${w} ${h}" role="img" aria-label="五分层扣费净值与头牌超额曲线">
    <line x1="${px}" y1="${yBase.toFixed(1)}" x2="${w - px}" y2="${yBase.toFixed(1)}" stroke="var(--line)" stroke-dasharray="4 3" stroke-width="1"/>
    <polyline fill="none" stroke="var(--down-solid)" stroke-width="1.35" opacity="0.82" points="${buildPolyline(q1, minV, maxV, w, h, px, py)}"/>
    <polyline fill="none" stroke="var(--chart-ref)" stroke-width="1.2" opacity="0.76" points="${buildPolyline(q3, minV, maxV, w, h, px, py)}"/>
    <polyline fill="none" stroke="var(--up-solid)" stroke-width="2.1" points="${buildPolyline(q5, minV, maxV, w, h, px, py)}"/>
    <polyline fill="none" stroke="var(--chart-1)" stroke-width="1.9" stroke-dasharray="5 2" points="${buildPolyline(exNav, minV, maxV, w, h, px, py)}"/>
    <text x="${px}" y="${h - 2}" fill="var(--dim)" font-size="11">${esc(dates[0] || '')}</text>
    <text x="${w - px}" y="${h - 2}" fill="var(--dim)" font-size="11" text-anchor="end">${esc(dates[dates.length - 1] || '')}</text>
  </svg>
  <div class="fw-ctrl-row" style="justify-content:space-between;font-size:0.6875rem">
    <span class="fw-dim">红实线:头组Q5 · 蓝虚线:扣费净超额 · 绿线:垫底组Q1</span>
    <span class="fw-num">${(qTerm || []).map((v, i) => `Q${i + 1}:${(Number(v) * 100).toFixed(1)}%`).join(' ')}</span>
  </div>`;
}

function renderRegimeIcBars(dish, catalog) {
  const regMap = dish?.metrics?.regime_ic || {}, enabledSet = new Set(dish?.enabled_regimes || []), regs = catalog?.regimes || [];
  const maxIc = Math.max(0.05, ...Object.values(regMap).map((v) => Math.abs(Number(v?.ic_mean) || 0)));
  return `<div class="fw-bar-list">${regs.map((r) => {
    const info = regMap[r.id], ic = Number(info?.ic_mean) || 0;
    const wPct = Math.min(100, Math.round((Math.abs(ic) / maxIc) * 100)), on = enabledSet.has(r.id);
    return `<div class="fw-bar-row" style="${on ? '' : 'opacity:0.55'}">
      <span>${on ? '●' : '○'} ${esc(r.label)}</span>
      <div class="fw-bar-track"><i class="fw-bar-fill ${ic >= 0 ? 'is-up' : 'is-down'}" style="width:${info ? wPct : 0}%"></i></div>
      <span class="fw-num" style="text-align:right">${info ? `${ic >= 0 ? '+' : ''}${ic.toFixed(4)}` : '样本偏少'}</span>
    </div>`;
  }).join('')}</div>`;
}

function renderDecayAndAudit(dish) {
  const dec = dish?.ic_decay || {}, aud = dish?.tradability_audit || {}, m = dish?.metrics || {};
  const maxD = Math.max(0.05, ...Object.values(dec).map((v) => Math.abs(Number(v) || 0)));
  return `<div class="fw-bar-list">
    ${['1', '5', '10', '20'].map((h) => {
      const v = Number(dec[h]) || 0, wPct = Math.min(100, Math.round((Math.abs(v) / maxD) * 100));
      return `<div class="fw-bar-row">
        <span>持有 ${h} 日效度</span>
        <div class="fw-bar-track"><i class="fw-bar-fill ${v >= 0 ? 'is-up' : 'is-down'}" style="width:${wPct}%"></i></div>
        <span class="fw-num" style="text-align:right">${v >= 0 ? '+' : ''}${v.toFixed(4)}</span>
      </div>`;
    }).join('')}
    <div class="fw-ctrl-row fw-num" style="justify-content:space-between;padding-top:0.375rem;border-top:1px dashed var(--line-soft);font-size:0.6875rem;color:var(--dim)">
      <span>涨停禁买率 <b>${(Number(aud.blocked_buy_ratio || 0) * 100).toFixed(2)}%</b></span>
      <span>跌停延期率 <b>${(Number(aud.delayed_sell_ratio || 0) * 100).toFixed(2)}%</b></span>
      <span>平均持仓率 <b>${(Number(aud.avg_invested_share || 0) * 100).toFixed(1)}%</b></span>
      <span>年单边换手 <b>${Number(m.ann_one_way_turnover || 0).toFixed(1)}倍</b></span>
    </div>
  </div>`;
}

function normalizeDishes(st) {
  if (st.cookResult?.dishes?.length) return st.cookResult.dishes;
  if (!st.evalResult) return [];
  const ev = st.evalResult, m = ev.metrics || {};
  const nDays = Number(m.valid_days ?? 0), conf = Math.round(Number(m.dsr || 0) * 100);
  const isPass = ev.status_gate === 'PASS' && nDays >= 60 && Number(m.dsr || 0) >= 0.90;
  return [{
    dish_id: 'legacy_fast', title: `⚡ 短线合成 · 拿${ev.horizon_days || 5}天`, subtitle: '按当前条件回测',
    pack_id: ev.pack_id, dish_factors: Object.keys(ev.weights || {}), horizon_days: ev.horizon_days || 5,
    enabled_regimes: ev.enabled_regimes || st.enabledRegimes, enabled_regime_labels: ev.enabled_regimes || [],
    sample_days: nDays, grade: isPass ? 'SIGNATURE' : (ev.status_gate === 'WARN_OVERFIT' ? 'OVERFIT_SUSPECT' : 'DARK_CUISINE'),
    status_gate: isPass ? 'PASS' : (ev.status_gate || 'FAIL'),
    badge_text: isPass ? '🏆 招牌好配方' : (ev.status_gate === 'WARN_OVERFIT' ? '⚠️ 疑似凑巧 · 未过校验' : '💥 合成失败'),
    guard_badge: `${isPass ? '✓' : '⚠️'} 有效样本 N=${nDays}天 · 防过拟合置信 ${conf}%`,
    guard_passed: isPass, story: isPass ? '真材实料过关配方。' : '未达招牌配方硬门槛。',
    metrics: m, q_terminal_returns: ev.q_terminal_returns, tradability_audit: ev.tradability_audit,
    ic_decay: ev.ic_decay, curves: ev.curves, pet_card_md: ev.pet_card_md,
  }];
}

export function buildDefaultHypothesis(st) {
  const fmap = new Map(((st.catalog?.factors) || []).map((f) => { const it = resolveIngredient(f); return [it.factor_id, it]; }));
  const gmap = new Map(((st.catalog?.market_gates) || DEFAULT_MARKET_GATES).map((g) => [g.gate_id, g.name]));
  const { rules: exRules, ruleMap: exMap } = resolveExitCatalog(st.catalog);
  const hasBase = Boolean(st.baseStrategyId && st.baseStrategyId !== 'universe_default');
  if (hasBase) {
    const stratList = st.userStrategies?.length ? st.userStrategies : (st.catalog?.user_strategies || []);
    const bLbl = st.reactionResult?.base_strategy?.label || resolveBaseStrategyLabel(st.baseStrategyId, stratList);
    const names = (st.selectedFactors || []).slice(0, 3).map((id) => fmap.get(id)?.ingredient_name || fmap.get(id)?.cn_name || id);
    const exNames = normalizeExitSelection(st.selectedExits || [], exRules).map((id) => exMap.get(id)?.name || id);
    const hDays = st.horizonDays || 10;
    const exTail = exNames.length ? `，配【${exNames.join(' + ')}】次日开盘离场（最长${hDays}日兜底）` : `，T+1开盘持有${hDays}日`;
    if (!names.length && !exNames.length) return `以【${bLbl}】为底盘战法，扫描并检验因子与离场风控边际增厚。`;
    if (!names.length) return `以【${bLbl}】为底盘战法${exTail}，截断深跌回撤并提升资金周转效率。`;
    return `以【${bLbl}】为底盘战法，叠加【${names.join(' + ')}】做无前视提纯排雷${exTail}，增厚超额并压降回撤。`;
  }
  const dishes = normalizeDishes(st);
  const dish = dishes.find((d) => d.dish_id === st.activeDishId) || dishes[0];
  const fIds = (!st.basketDirty && dish?.dish_factors?.length) ? dish.dish_factors : (st.selectedFactors || []);
  const names = fIds.slice(0, 3).map((id) => fmap.get(id)?.ingredient_name || fmap.get(id)?.cn_name || id);
  if (!names.length) return '';
  const hDays = (!st.basketDirty && dish?.horizon_days) ? dish.horizon_days : (st.horizonDays || 5);
  const gIds = (!st.basketDirty && dish?.selected_gates) ? dish.selected_gates : (st.selectedGates || []);
  const sId = (!st.basketDirty && dish?.style_slice) ? dish.style_slice : (st.styleSlice || 'all');
  const sLbl = sId !== 'all' ? (DEFAULT_STYLE_POOLS.find((p) => p.pool_id === sId)?.label || sId) : '';
  const stylePrefix = sLbl ? `聚焦【${sLbl}】股性池，` : '';
  const gatePrefix = gIds.length ? `在【${gIds.map((g) => gmap.get(g) || g).join('+')}】大盘总闸门下，` : '在全市场多空轮动行情下，';
  return `${stylePrefix}${gatePrefix}用【${names.join(' + ')}】组合选股，T+1开盘持有${hDays}日扣费后具备稳健正超额。`;
}

function renderSynthesisTheater(st, fmap, gmap, exMap, activeExits, hasBase) {
  const gatePills = (st.selectedGates || []).map((gid) => `<span class="fw-tag is-warn">🚦 ${esc(gmap.get(gid) || gid)}</span>`).join('');
  const facPills = (st.selectedFactors || []).map((fid) => {
    const rk = st.factorRoles?.[fid] || 'score';
    return `<span class="fw-tag is-fresh">${ROLE_META[rk]?.icon || '🎯'} ${esc(fmap.get(fid)?.ingredient_name || fid)}</span>`;
  }).join('');
  const exitPills = (activeExits || []).map((eid) => `<span class="fw-tag is-hot">🛡️ ${esc(exMap.get(eid)?.short_name || exMap.get(eid)?.name || eid)}</span>`).join('');
  const stepIdx = Math.min(THEATER_STEPS.length - 1, Number(st.theaterStep) || 0);
  const quip = PET_QUIPS[st.ownerPet] || PET_QUIPS['鲸鱼娘'];
  const stepWord = activeExits?.length ? '五步提纯与离场账单' : '四步账单';
  return `<div class="fw-theater" role="status" aria-live="polite">
    <div class="fw-th-core">⚗️ 合成炉运转中 · ${hasBase ? `正在核算底盘战法×${(st.selectedFactors || []).length}项条件${activeExits?.length ? `+${activeExits.length}项离场` : ''}${stepWord}…` : `正在把 ${(st.selectedFactors || []).length} 项选股条件熔成 3 套方案…`}</div>
    <div class="fw-ctrl-row" style="justify-content:center">${gatePills}${facPills}${exitPills}</div>
    <div style="display:flex;flex-direction:column;gap:0.25rem">
      ${THEATER_STEPS.map((txt, idx) => `<div class="fw-th-step${idx === stepIdx ? ' is-act' : ''}">
        <span>${idx < stepIdx ? '✓' : (idx === stepIdx ? '⏳' : '○')}</span><span>${esc(txt)}</span>
      </div>`).join('')}
    </div>
    <div class="fw-th-quip"><b>🐾 ${esc(st.ownerPet || '鲸鱼娘')}：</b>${esc(quip)}</div>
  </div>`;
}

export function renderInspectorPane(st) {
  if (st.mode === 'arena') return renderArenaInspector(st, esc);
  const cat = st.catalog || {}, pets = cat.pets || [], inReplay = !!cat.is_replay;
  const fmap = new Map((cat.factors || []).map((f) => { const it = resolveIngredient(f); return [it.factor_id, it]; }));
  const gmap = new Map(((cat.market_gates) || DEFAULT_MARKET_GATES).map((g) => [g.gate_id, g.name]));
  const selFactors = st.selectedFactors || [], selGates = st.selectedGates || [];
  const hasBase = Boolean(st.baseStrategyId && st.baseStrategyId !== 'universe_default');
  const { rules: exRules, ruleMap: exMap } = resolveExitCatalog(cat);
  const activeExits = hasBase ? normalizeExitSelection(st.selectedExits || [], exRules) : [];
  const stratList = st.userStrategies?.length ? st.userStrategies : (cat.user_strategies || []);
  const styleLbl = DEFAULT_STYLE_POOLS.find((p) => p.pool_id === (st.styleSlice || 'all'))?.label || '全池';
  const baseLbl = resolveBaseStrategyLabel(st.baseStrategyId, stratList);
  const hasNonDefaultScope = hasBase || (st.styleSlice && st.styleSlice !== 'all') || Boolean(st.mainlineOnly) || Boolean((st.selectedExits || []).length);

  const basketNotes = (!hasBase && !st.basketDirty && st.cookResult?.basket_notes?.length && !st.evaluating)
    ? st.cookResult.basket_notes
    : analyzeBasketClient(selFactors, cat.factors, selGates, st.factorRoles, st.baseStrategyId, activeExits, st.styleSlice || 'all');

  const ctaBtnHtml = hasBase
    ? `<button type="button" class="fw-btn is-cta${st.basketDirty ? ' is-dirty' : ''}" data-fw-act="react-now" ${st.evaluating ? 'disabled' : ''}>
        ${st.evaluating ? '⚗️ 正在核算战法提纯反应…' : (st.reactionResult && st.basketDirty ? '⚗️ 配方已改 · 重新测试提纯反应' : '⚗️ 测试战法提纯反应')}
      </button>`
    : `<button type="button" class="fw-btn is-cta${st.basketDirty ? ' is-dirty' : ''}" data-fw-act="cook-now" ${st.evaluating || !selFactors.length ? 'disabled' : ''}>
        ${st.evaluating ? '⚗️ 正在合成 3 套方案…' : (st.cookResult && st.basketDirty ? '🧪 配方已改 · 重新合成 3 套方案' : '🧪 开始合成 3 套方案')}
      </button>`;

  const curH = Number(st.horizonDays) || (hasBase ? 10 : 5);
  const curTight = st.reactTightness || 'standard';
  const showGearRow = hasBase || Boolean(st.deepVerifyResult);

  const receiptCardHtml = `<div class="fw-basket is-receipt fw-receipt-sticky" data-fw-panel="receipt">
    <div class="fw-ctrl-row" style="justify-content:space-between">
      <b style="color:var(--fg-strong)">📋 当前配方检查单</b>
      <div class="fw-ctrl-row">
        <button type="button" class="fw-chip" data-fw-act="preset-basket">🎲 换一组推荐</button>
        ${(selFactors.length || selGates.length || activeExits.length) ? `<button type="button" class="fw-chip" data-fw-act="clear-basket" title="清空已选条件、开仓闸门与离场规则，保留左侧股票池与底盘战法">清空条件</button>` : ''}
        ${hasNonDefaultScope ? `<button type="button" class="fw-chip" data-fw-act="reset-all" title="恢复全池、全市场自由合成并清空全部条件">全部重置</button>` : ''}
      </div>
    </div>
    <div class="fw-rcp-grid">
      <div class="fw-rcp-slot" title="在左侧第 1 层微舱切换股性池与主线板块">
        <span class="fw-dim" style="font-size:0.6875rem;flex-shrink:0">范围</span>
        <span class="fw-rcp-val">${esc(styleLbl)}${st.mainlineOnly ? ' · 主线' : ''}</span>
      </div>
      <div class="fw-rcp-slot" title="在左侧第 2 层微舱切换底盘选股战法">
        <span class="fw-dim" style="font-size:0.6875rem;flex-shrink:0">起点</span>
        <span class="fw-rcp-val">${esc(baseLbl)}</span>
        ${hasBase ? `<button type="button" class="fw-chip" style="padding:0.0625rem 0.375rem" data-fw-act="reset-base-strat" title="卸下底盘战法，切回全市场自由合成">×</button>` : ''}
      </div>
    </div>
    ${showGearRow ? `<div class="fw-ctrl-row" style="justify-content:space-between">
      <div class="fw-ctrl-row" title="${hasBase ? '触发离场规则次日开盘提前平仓，未触发则最长持有至该周期到期兜底平仓' : 'T+1 开盘买入后固定持有周期'}">
        <span class="fw-dim" style="font-size:0.6875rem">${hasBase ? '最长周期' : '持有周期'}</span>
        ${[5, 10, 20].map((h) => `<button type="button" class="fw-chip${curH === h ? ' is-on' : ''}" data-fw-horizon="${h}">${h}日</button>`).join('')}
      </div>
      <div class="fw-ctrl-row">
        <span class="fw-dim" style="font-size:0.6875rem">松紧档</span>
        ${Object.values(TIGHTNESS_META).map((tm) => `<button type="button" class="fw-chip${curTight === tm.id ? ' is-on' : ''}" data-fw-tightness="${tm.id}" title="${esc(tm.tip)}">${esc(tm.label.slice(0, 2))}</button>`).join('')}
      </div>
    </div>` : ''}
    <div class="fw-blayer">
      <div class="fw-ctrl-row" style="justify-content:space-between">
        <span class="fw-dim" style="font-size:0.6875rem">闸门：${selGates.length ? `${selGates.length}/3 道` : '全天候'}${hasBase ? ` · 离场：${activeExits.length ? `${activeExits.length}/2 项` : `固定${curH}日`}` : ''}</span>
        <span class="fw-dim" style="font-size:0.6875rem">因子：${selFactors.length}/5 项（点角标切角色）</span>
      </div>
      ${(selGates.length || activeExits.length) ? `<div class="fw-ctrl-row">
        ${selGates.map((gid) => `<span class="fw-bitem is-gate-pill"><button type="button" class="fw-bchip" data-fw-rm-gate="${esc(gid)}" title="移除该大盘总闸门">🚦 ${esc(gmap.get(gid) || gid)} <span>×</span></button></span>`).join('')}
        ${activeExits.map((eid) => {
          const sp = exMap.get(eid);
          const icon = sp?.group === 'shield' ? '🛡️' : '⚡';
          return `<span class="fw-bitem is-exit-pill"><button type="button" class="fw-bchip" data-fw-rm-exit="${esc(eid)}" title="移除该离场与风控规则">${icon} ${esc(sp?.short_name || sp?.name || eid)} <span>×</span></button></span>`;
        }).join('')}
      </div>` : ''}
      ${selFactors.length ? `<div class="fw-ctrl-row">${selFactors.map((id) => {
        const it = fmap.get(id), rk = st.factorRoles?.[id] || 'score', rm = ROLE_META[rk] || ROLE_META.score;
        return `<span class="fw-bitem">
          <button type="button" class="fw-role-btn" data-fw-role="${esc(id)}" title="${esc(rm.tip)}">${rm.icon}${esc(rm.label)}</button>
          <button type="button" class="fw-bchip" data-fw-rm="${esc(id)}" title="移出当前配方">${esc(it?.ingredient_name || id)} <span>×</span></button>
        </span>`;
      }).join('')}</div>` : ''}
    </div>
    ${basketNotes.slice(0, 2).map((n) => `<div class="fw-note ${n.level === 'warn' ? 'is-warn' : (n.level === 'ok' ? 'is-ok' : '')}">${n.level === 'warn' ? '⚠️ ' : (n.level === 'ok' ? '✓ ' : '💡 ')}${esc(n.text)}</div>`).join('')}
    <div class="fw-ctrl-row">
      ${ctaBtnHtml}
      <button type="button" class="fw-btn is-pri" data-fw-act="deep-verify-now" ${st.evaluating || st.deepVerifyLoading || (!selFactors.length && !activeExits.length) ? 'disabled' : ''} title="检验 3×3 粗档盲测高原、双倍滑点冲击与晚卖1日/剔除妖股抗压">
        ${st.deepVerifyLoading ? '🔬 验真中…' : '🔬 深度验真'}
      </button>
      <button type="button" class="fw-btn" data-fw-act="goto-arena" title="携带当前底盘、闸门、离场与因子去和同行标杆战法分环境比武">🧭 环境擂台</button>
    </div>
  </div>`;

  if (st.evaluating) {
    return `<aside class="fw-right-col">${receiptCardHtml}${renderSynthesisTheater(st, fmap, gmap, exMap, activeExits, hasBase)}</aside>`;
  }
  if (hasBase) {
    return `<aside class="fw-right-col">${receiptCardHtml}${renderReactionResultPane(st, fmap, pets, inReplay, SLOT_LABELS, buildDefaultHypothesis, esc)}</aside>`;
  }

  const deepHtml = renderDeepVerifyBox(st, esc);
  const dishes = normalizeDishes(st);
  if (!dishes.length) {
    return `<aside class="fw-right-col">${receiptCardHtml}${deepHtml}
      <div class="fw-viz-box">
        <div class="fw-dim" style="padding:1rem 0.5rem;text-align:center">
          在左侧选好股票范围、开仓总闸门与 1～3 项选股条件后，点上方<b style="color:var(--fg-strong)">「🧪 开始合成 3 套方案」</b>输出完整回测与五大股性池横评账单，或点<b style="color:var(--fg-strong)">「🔬 深度验真」</b>排查参数孤峰。
        </div>
      </div>
    </aside>`;
  }

  const activeDish = dishes.find((d) => d.dish_id === st.activeDishId) || dishes.find((d) => d.dish_id === st.cookResult?.recommended_dish_id) || dishes[0];
  const m = activeDish.metrics || {};
  const activeFactors = activeDish?.dish_factors?.length ? activeDish.dish_factors : selFactors;
  const curPet = pets.find((p) => p.pet_name === st.ownerPet) || pets[0] || null;
  const outsideFams = curPet ? activeFactors.map((id) => fmap.get(id)?.family).filter((fam) => fam && !(curPet.allowed_families || []).includes(fam)) : [];
  const forbiddenHits = curPet ? activeFactors.filter((id) => (curPet.forbidden_factors || []).includes(id)).map((id) => fmap.get(id)?.ingredient_name || id) : [];
  const overCap3 = activeFactors.length > 3;
  const staleBasket = Boolean(st.basketDirty && activeDish.dish_id !== 'saved_pack');
  const blockedByDishGuard = !activeDish.guard_passed || activeDish.grade !== 'SIGNATURE';
  const matchedNames = (st.cookResult?.matched_pets || []).map((p) => p.pet_name);

  const dishesHtml = `<div class="fw-card">
    <div class="fw-ctrl-row" style="justify-content:space-between">
      <b style="color:var(--fg-strong)">🧪 合成方案结果（耗时 ${st.cookResult?.elapsed_ms ?? st.evalResult?.elapsed_ms ?? '—'}ms）</b>
      ${staleBasket ? '<span class="fw-tag is-warn">配方已改动 · 待点上方重新合成</span>' : ''}
    </div>
    <div class="fw-dish-list">
      ${dishes.map((d, idx) => {
        const dm = d.metrics || {}, ex = Number(dm.ann_excess_return || 0) * 100, dd = Number(dm.excess_max_dd || 0) * 100;
        const sel = d.dish_id === activeDish.dish_id;
        const fireTxt = d.dish_id === 'weather_special' && d.enabled_regime_labels?.length ? `仅在 [${d.enabled_regime_labels.join('/')}] 触发` : d.subtitle;
        return `<article class="fw-dish${sel ? ' is-sel' : ''}${st.justRevealed ? ' is-flip' : ''}" data-fw-stagger="${idx}" data-fw-dish="${esc(d.dish_id)}">
          <div class="fw-dish-hd">
            <b>${esc(d.title)} <span class="fw-dim" style="font-weight:400;font-size:0.6875rem">· ${esc(fireTxt)}</span></b>
            <span class="fw-stamp" data-grade="${esc(d.grade)}">${esc(d.badge_text)}</span>
          </div>
          <div class="fw-kpis">
            <div class="fw-kpi"><span>扣费年化多赚</span><b class="${ex > 0 ? 'fw-up' : 'fw-down'}">${ex >= 0 ? '+' : ''}${ex.toFixed(1)}%</b></div>
            <div class="fw-kpi"><span>中途最大回吐</span><b class="fw-down">${dd.toFixed(1)}%</b></div>
            <div class="fw-kpi"><span>有效样本天数</span><b>N=${d.sample_days ?? dm.valid_days ?? 0}天</b></div>
          </div>
          <div class="fw-guard ${d.guard_passed ? 'is-pass' : (['THIN_SAMPLE', 'OVERFIT_SUSPECT'].includes(d.grade) ? 'is-bad' : '')}">${esc(d.guard_badge)}</div>
          <div style="font-size:0.75rem;color:var(--fg)">${esc(d.story)}</div>
        </article>`;
      }).join('')}
    </div>
  </div>`;

  const nutritionOpen = !!st.showNutrition || !!st.evalResult;
  const isPurifySaved = activeDish.curves?.curve_kind === 'purify3col';
  const nutritionHtml = `<div class="fw-viz-box">
    <div class="fw-ctrl-row" style="justify-content:space-between">
      <button type="button" class="fw-chip" data-fw-act="toggle-nutrition">${nutritionOpen ? '收起详细体检与净值曲线' : '展开详细体检与净值曲线'}</button>
      <span class="fw-num fw-dim" style="font-size:0.6875rem">效度 ${Number(m.ic_mean || 0) >= 0 ? '+' : ''}${Number(m.ic_mean || 0).toFixed(4)} · 置信 ${Math.round(Number(m.dsr || 0) * 100)}% (第${m.n_trials ?? 1}次)</span>
    </div>
    ${nutritionOpen ? `${isPurifySaved ? '' : `<div class="fw-ctrl-row">
      ${[
        { id: 'nav', label: '5分层扣费净值曲线' },
        { id: 'regime', label: '六种行情效度' },
        { id: 'decay', label: '持仓衰减与涨跌停审计' },
      ].map((t) => `<button type="button" class="fw-chip${st.vizTab === t.id ? ' is-on' : ''}" data-fw-viz="${t.id}">${esc(t.label)}</button>`).join('')}
    </div>`}
    ${(!isPurifySaved && st.vizTab === 'regime') ? renderRegimeIcBars(activeDish, cat) : ((!isPurifySaved && st.vizTab === 'decay') ? renderDecayAndAudit(activeDish) : renderNavSvg(activeDish.curves, activeDish.q_terminal_returns, activeDish.horizon_days))}` : ''}
  </div>`;

  return `<aside class="fw-right-col">
    ${receiptCardHtml}
    ${deepHtml}
    ${dishesHtml}
    ${renderStyleContrastBox(st.cookResult?.style_contrast, st.cookResult?.style_slice || st.styleSlice, esc)}
    <div class="fw-pet-box">
      <div class="fw-ctrl-row" style="justify-content:space-between">
        <b style="font-size:0.75rem;color:var(--fg-strong)">🐾 配方归档与宠物试训：${esc(activeDish.title)}</b>
        ${matchedNames.length ? `<span class="fw-dim" style="font-size:0.6875rem">适配风格：${esc(matchedNames.join(' / '))}</span>` : ''}
      </div>
      <div class="fw-form-row">
        <select class="fw-sel" data-fw-pet-sel aria-label="选择试训伴侣宠物">
          ${pets.map((p) => `<option value="${esc(p.pet_name)}" ${p.pet_name === st.ownerPet ? 'selected' : ''}>${esc(p.pet_name)} · ${esc(p.style_title)}</option>`).join('')}
        </select>
        <select class="fw-sel" data-fw-slot-sel aria-label="选择战术挂载槽位">
          ${SLOT_LABELS.map((s) => `<option value="${s.id}" ${s.id === st.equipSlot ? 'selected' : ''}>${esc(s.label)}</option>`).join('')}
        </select>
      </div>
      <div class="fw-form-row">
        <input type="text" class="fw-inp" data-fw-hypo maxlength="280" placeholder="一句话记录这套配方的选股逻辑（≤280字）" value="${esc(st.hypothesis || buildDefaultHypothesis(st))}"/>
      </div>
      ${(staleBasket || outsideFams.length || forbiddenHits.length || overCap3 || blockedByDishGuard) ? `<div class="fw-warn" style="font-size:0.6875rem">
        ${staleBasket ? '配方条件已改动，请先点上方「重新合成 3 套方案」刷新校验结果；' : ''}${blockedByDishGuard ? '当前选中方案未达招牌过关标准（属于合成失败、薄样本或未过防过拟合校验），不可存入私房配方或送去宠物试训；' : ''}${overCap3 ? '宠物单套配方最多只收 3 项条件；' : ''}${outsideFams.length ? `${esc(curPet?.pet_name)} 不适配所选条件维度；` : ''}${forbiddenHits.length ? `${esc(curPet?.pet_name)} 禁用 [${esc(forbiddenHits.join('、'))}] 条件。` : ''}
      </div>` : ''}
      <div class="fw-form-row" style="justify-content:flex-end">
        <button type="button" class="fw-btn is-pri" data-fw-act="pack-fpack" ${inReplay || st.savingPack || staleBasket || blockedByDishGuard ? 'disabled' : ''}>${st.savingPack ? '保存中…' : '📦 存入私房配方'}</button>
        <button type="button" class="fw-btn is-ok" data-fw-act="send-dojo" ${inReplay || st.sendingDojo || staleBasket || overCap3 || outsideFams.length > 0 || forbiddenHits.length > 0 || blockedByDishGuard ? 'disabled' : ''} title="送入顺风/震荡/逆风 3 场历史盲测考场试训">${st.sendingDojo ? '道场盲测中…' : `🐾 送给${esc(st.ownerPet)}盲测`}</button>
      </div>
    </div>
    ${nutritionHtml}
  </aside>`;
}
