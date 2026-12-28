// factor 工作台 V1.7 · 右栏 42%（双层角色合成篮 + 股性切片标记 + 原位微剧场 + 翻牌三方案 + 五大股性横评 + 体检曲线 · <= 600 行）
import {
  DEFAULT_MARKET_GATES, DEFAULT_STYLE_POOLS, PET_QUIPS, ROLE_META, THEATER_STEPS,
  analyzeBasketClient, resolveIngredient,
} from './market_meta.js';
import { renderArenaInspector, renderStyleContrastBox } from './arena_view.js';
import { renderBaseStrategyBar, renderReactionResultPane } from './reaction_view.js';
import { esc } from './workbench_view.js';

const SLOT_LABELS = [
  { id: 'pool_filter', label: '股票池初筛 (pool_filter)' },
  { id: 'wake_trigger', label: '触发唤醒器 (wake_trigger)' },
  { id: 'size_multiplier', label: '仓位加减器 (size_multiplier)' },
  { id: 'risk_veto', label: '风控一票否决 (risk_veto)' },
];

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

function renderNavSvg(curves, qTerm) {
  const qNavs = curves?.q_navs || [], exNav = curves?.excess_nav || [];
  if (!qNavs.length || !exNav.length) return `<div class="fw-dim" style="padding:1rem;text-align:center">该存档配方未附带逐日分层净值曲线</div>`;
  const q1 = qNavs[0] || [], q3 = qNavs[2] || [], q5 = qNavs[qNavs.length - 1] || [];
  const allVals = [...q1, ...q3, ...q5, ...exNav, 1.0].filter((v) => isFinite(v));
  const minV = Math.min(...allVals) * 0.992, maxV = Math.max(...allVals) * 1.008;
  const w = 460, h = 164, px = 14, py = 14;
  const yBase = py + (h - py * 2) * (1 - (1.0 - minV) / Math.max(1e-6, maxV - minV));
  const dates = curves?.dates || [];
  return `<svg class="fw-svg" viewBox="0 0 ${w} ${h}" role="img" aria-label="五分层扣费净值与头牌超额曲线">
    <line x1="${px}" y1="${yBase.toFixed(1)}" x2="${w - px}" y2="${yBase.toFixed(1)}" stroke="var(--line)" stroke-dasharray="4 3" stroke-width="1"/>
    <polyline fill="none" stroke="var(--down-solid)" stroke-width="1.35" opacity="0.82" points="${buildPolyline(q1, minV, maxV, w, h, px, py)}"/>
    <polyline fill="none" stroke="var(--chart-ref)" stroke-width="1.2" opacity="0.7" points="${buildPolyline(q3, minV, maxV, w, h, px, py)}"/>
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
    return `<div class="fw-bar-row" style="${on ? '' : 'opacity:0.48'}">
      <span>${on ? '●' : '○'} ${esc(r.label)}</span>
      <div class="fw-bar-track"><i class="fw-bar-fill ${ic >= 0 ? 'is-up' : 'is-down'}" style="width:${info ? wPct : 0}%"></i></div>
      <span class="fw-num" style="text-align:right">${info ? `${ic >= 0 ? '+' : ''}${ic.toFixed(4)}` : '样本<5'}</span>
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
        <span>拿 ${h} 天效度</span>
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
  const hasBase = Boolean(st.baseStrategyId && st.baseStrategyId !== 'universe_default');
  if (hasBase) {
    const stratList = st.userStrategies?.length ? st.userStrategies : (st.catalog?.user_strategies || []);
    const bLbl = st.reactionResult?.base_strategy?.label || stratList.find((x) => x.strategy_id === st.baseStrategyId)?.label || st.baseStrategyId;
    const names = (st.selectedFactors || []).slice(0, 3).map((id) => fmap.get(id)?.ingredient_name || fmap.get(id)?.cn_name || id);
    if (!names.length) return `以【${bLbl}】为底盘策略，扫描并检验因子提纯边际增厚。`;
    return `以【${bLbl}】为底盘策略，叠加【${names.join(' + ')}】做无前视提纯排雷，T+1开盘20日净超额增厚且压降回撤。`;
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
  return `${stylePrefix}${gatePrefix}用【${names.join(' + ')}】组合选股，T+1开盘拿${hDays}天扣费后具备稳健正超额。`;
}

function renderSynthesisTheater(st, fmap, gmap) {
  const gatePills = (st.selectedGates || []).map((gid) => `<span class="fw-tag is-warn">🚦 ${esc(gmap.get(gid) || gid)}</span>`).join('');
  const facPills = (st.selectedFactors || []).map((fid) => {
    const rk = st.factorRoles?.[fid] || 'score';
    return `<span class="fw-tag is-fresh">${ROLE_META[rk]?.icon || '🎯'} ${esc(fmap.get(fid)?.ingredient_name || fid)}</span>`;
  }).join('');
  const stepIdx = Math.min(THEATER_STEPS.length - 1, Number(st.theaterStep) || 0);
  const quip = PET_QUIPS[st.ownerPet] || PET_QUIPS['鲸鱼娘'];
  return `<div class="fw-theater" role="status" aria-live="polite">
    <div class="fw-th-core">⚗️ 合成炉运转中 · 正在把 ${(st.selectedFactors || []).length} 项选股基因与 ${(st.selectedGates || []).length} 道大盘锁熔成 3 套方案…</div>
    <div class="fw-ctrl-row" style="justify-content:center">${gatePills}${facPills}</div>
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
  const basketNotes = (!hasBase && !st.basketDirty && st.cookResult?.basket_notes?.length && !st.evaluating)
    ? st.cookResult.basket_notes
    : analyzeBasketClient(selFactors, cat.factors, selGates, st.factorRoles, st.baseStrategyId);

  const ctaBtnHtml = hasBase
    ? `<button type="button" class="fw-btn is-cta${st.basketDirty ? ' is-dirty' : ''}" data-fw-act="react-now" ${st.evaluating ? 'disabled' : ''}>
        ${st.evaluating ? '⚗️ 正在推演策略×因子化学反应…' : (st.reactionResult && st.basketDirty ? '⚗️ 条件已改 · 重新测试策略×因子反应' : '⚗️ 测试策略×因子反应')}
      </button>`
    : `<button type="button" class="fw-btn is-cta${st.basketDirty ? ' is-dirty' : ''}" data-fw-act="cook-now" ${st.evaluating || !selFactors.length ? 'disabled' : ''}>
        ${st.evaluating ? '⚗️ 正在开炉合成 3 套方案…' : (st.cookResult && st.basketDirty ? '🧪 篮子已改 · 点击重新合成 3 套方案' : '🧪 开始合成 3 套方案')}
      </button>`;

  const basketHtml = `<div class="fw-basket">
    <div class="fw-ctrl-row" style="justify-content:space-between">
      <b style="color:var(--fg-strong)">🧺 我的双层合成篮（选完手动点合成，零自动跑算力浪费）</b>
      <div class="fw-ctrl-row">
        ${(st.styleSlice && st.styleSlice !== 'all') ? `<span class="fw-tag is-fresh">当前池：${esc(DEFAULT_STYLE_POOLS.find((p) => p.pool_id === st.styleSlice)?.label || st.styleSlice)}</span>` : ''}
        <button type="button" class="fw-chip" data-fw-act="preset-basket">🎲 换一组推荐</button>
        ${(selFactors.length || selGates.length) ? `<button type="button" class="fw-chip" data-fw-act="clear-basket">清空</button>` : ''}
      </div>
    </div>
    ${renderBaseStrategyBar(st, esc)}
    <div class="fw-blayer">
      <span class="fw-dim" style="font-size:0.6875rem">🚦 第1层 · 开仓大盘总闸门（${selGates.length ? `已加 ${selGates.length}/3 道锁` : '未加锁 = 全天候每天测试'}）</span>
      ${selGates.length ? `<div class="fw-ctrl-row">${selGates.map((gid) => `<span class="fw-bitem is-gate-pill"><button type="button" class="fw-bchip" data-fw-rm-gate="${esc(gid)}" title="移除该大盘总闸门">🚦 ${esc(gmap.get(gid) || gid)} <span>×</span></button></span>`).join('')}</div>` : ''}
    </div>
    <div class="fw-blayer">
      <span class="fw-dim" style="font-size:0.6875rem">🎯 第2层 · 选股条件（${selFactors.length}/5 项 · 点左侧角标可切换「🎯打分 / 🚪门槛 / 🛡️排雷」）</span>
      ${selFactors.length ? `<div class="fw-ctrl-row">${selFactors.map((id) => {
        const it = fmap.get(id), rk = st.factorRoles?.[id] || 'score', rm = ROLE_META[rk] || ROLE_META.score;
        return `<span class="fw-bitem">
          <button type="button" class="fw-role-btn" data-fw-role="${esc(id)}" title="${esc(rm.tip)}">${rm.icon}${esc(rm.label)}</button>
          <button type="button" class="fw-bchip" data-fw-rm="${esc(id)}" title="点击移出篮子">${esc(it?.ingredient_name || id)} <span>×</span></button>
        </span>`;
      }).join('')}</div>` : ''}
    </div>
    ${basketNotes.map((n) => `<div class="fw-note ${n.level === 'warn' ? 'is-warn' : (n.level === 'ok' ? 'is-ok' : '')}">${n.level === 'warn' ? '⚠️ ' : (n.level === 'ok' ? '✓ ' : '💡 ')}${esc(n.text)}</div>`).join('')}
    <div class="fw-ctrl-row">
      ${ctaBtnHtml}
      <button type="button" class="fw-btn" data-fw-act="goto-arena" title="把这套策略拉去跟 B2/B1/砖形图做分环境比武">🧭 环境擂台比武</button>
    </div>
  </div>`;

  if (st.evaluating) {
    return `<aside class="fw-card fw-dock">${basketHtml}${renderSynthesisTheater(st, fmap, gmap)}</aside>`;
  }
  if (hasBase) {
    return `<aside class="fw-card fw-dock">${basketHtml}${renderReactionResultPane(st, fmap, pets, inReplay, SLOT_LABELS, buildDefaultHypothesis, esc)}</aside>`;
  }

  const dishes = normalizeDishes(st);
  if (!dishes.length) {
    return `<aside class="fw-card fw-dock">${basketHtml}
      <div class="fw-dim" style="padding:1.25rem 0.75rem;text-align:center">
        篮子已就绪！点上方<b>「🧪 开始合成 3 套方案」</b>才会启动 242 日 PIT 回测与防过拟合校验（随便增删积木不会偷跑浪费性能，也不会虚耗试错次数）。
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

  const dishesHtml = `<div class="fw-dish-list">
    <div class="fw-ctrl-row" style="justify-content:space-between">
      <b style="color:var(--fg-strong)">🧪 合成方案结果（耗时 ${st.cookResult?.elapsed_ms ?? st.evalResult?.elapsed_ms ?? '—'}ms）</b>
      ${staleBasket ? '<span class="fw-tag is-warn">篮子已修改 · 待点上方重新合成</span>' : ''}
    </div>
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
  </div>`;

  const nutritionOpen = !!st.showNutrition || !!st.evalResult;
  const nutritionHtml = `<div class="fw-viz-box">
    <div class="fw-ctrl-row" style="justify-content:space-between">
      <button type="button" class="fw-chip" data-fw-act="toggle-nutrition">${nutritionOpen ? '收起详细体检与净值曲线 ▴' : '查看详细体检与净值曲线 ▾'}</button>
      <span class="fw-num fw-dim" style="font-size:0.6875rem">RankIC ${Number(m.ic_mean || 0) >= 0 ? '+' : ''}${Number(m.ic_mean || 0).toFixed(4)} · DSR ${Number(m.dsr || 0).toFixed(3)} (第${m.n_trials ?? 1}次)</span>
    </div>
    ${nutritionOpen ? `<div class="fw-ctrl-row">
      ${[
        { id: 'nav', label: '5分层扣费净值曲线' },
        { id: 'regime', label: '六种行情效度' },
        { id: 'decay', label: '持仓衰减与涨跌停审计' },
      ].map((t) => `<button type="button" class="fw-chip${st.vizTab === t.id ? ' is-on' : ''}" data-fw-viz="${t.id}">${esc(t.label)}</button>`).join('')}
    </div>
    ${st.vizTab === 'regime' ? renderRegimeIcBars(activeDish, cat) : (st.vizTab === 'decay' ? renderDecayAndAudit(activeDish) : renderNavSvg(activeDish.curves, activeDish.q_terminal_returns))}
    <pre class="fw-md-pre">${esc(String(activeDish.pet_card_md || ''))}</pre>` : ''}
  </div>`;

  return `<aside class="fw-card fw-dock">
    ${basketHtml}
    ${dishesHtml}
    ${renderStyleContrastBox(st.cookResult?.style_contrast, st.cookResult?.style_slice || st.styleSlice, esc)}
    <div class="fw-pet-box">
      <div class="fw-ctrl-row" style="justify-content:space-between">
        <b style="font-size:0.75rem;color:var(--fg-strong)">🐾 配方入库与宠物试训：${esc(activeDish.title)}</b>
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
        <input type="text" class="fw-inp" data-fw-hypo maxlength="280" placeholder="一句话记录这套配方的赚钱逻辑（≤280字）" value="${esc(st.hypothesis || buildDefaultHypothesis(st))}"/>
      </div>
      ${(staleBasket || outsideFams.length || forbiddenHits.length || overCap3 || blockedByDishGuard) ? `<div class="fw-warn" style="font-size:0.6875rem">
        ${staleBasket ? '篮子条件已改动，请先点上方「重新合成 3 套方案」刷新校验结果；' : ''}${blockedByDishGuard ? '当前选中方案未达招牌过关标准（属于合成失败、薄样本或未过防过拟合校验），不可存入私房配方或送去宠物试训；' : ''}${overCap3 ? '宠物单套配方最多只收 3 项条件；' : ''}${outsideFams.length ? `${esc(curPet?.pet_name)} 不适配 [${esc([...new Set(outsideFams)].join(', '))}] 维度；` : ''}${forbiddenHits.length ? `${esc(curPet?.pet_name)} 禁用 [${esc(forbiddenHits.join('、'))}] 条件。` : ''}
      </div>` : ''}
      <div class="fw-form-row" style="justify-content:flex-end">
        <button type="button" class="fw-btn is-pri" data-fw-act="pack-fpack" ${inReplay || st.savingPack || staleBasket || blockedByDishGuard ? 'disabled' : ''}>${st.savingPack ? '保存中…' : '📦 存入私房配方'}</button>
        <button type="button" class="fw-btn is-ok" data-fw-act="send-dojo" ${inReplay || st.sendingDojo || staleBasket || overCap3 || outsideFams.length > 0 || forbiddenHits.length > 0 || blockedByDishGuard ? 'disabled' : ''} title="送入顺风/震荡/逆风 3 场历史盲测考场试训">${st.sendingDojo ? '道场盲测中…' : `🐾 送给${esc(st.ownerPet)}盲测`}</button>
      </div>
    </div>
    ${nutritionHtml}
  </aside>`;
}
