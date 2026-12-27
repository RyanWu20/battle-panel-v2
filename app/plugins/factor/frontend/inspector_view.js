// factor 工作台 V1.5 · 右栏 42%（我的菜篮子 + 相生相克导购 + 三道菜/黑暗料理出锅台 + 折叠硬核营养表 · <= 380 行）
import { analyzeBasketClient, resolveIngredient } from './market_meta.js';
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
  const qNavs = curves?.q_navs || [];
  const exNav = curves?.excess_nav || [];
  if (!qNavs.length || !exNav.length) {
    return `<div class="fw-dim" style="padding:1rem;text-align:center">该存档配方未附带逐日分层净值曲线</div>`;
  }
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
  const regMap = dish?.metrics?.regime_ic || {};
  const enabledSet = new Set(dish?.enabled_regimes || []);
  const regs = catalog?.regimes || [];
  const maxIc = Math.max(0.05, ...Object.values(regMap).map((v) => Math.abs(Number(v?.ic_mean) || 0)));
  return `<div class="fw-bar-list">${regs.map((r) => {
    const info = regMap[r.id];
    const ic = Number(info?.ic_mean) || 0;
    const wPct = Math.min(100, Math.round((Math.abs(ic) / maxIc) * 100));
    const on = enabledSet.has(r.id);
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
      const v = Number(dec[h]) || 0;
      const wPct = Math.min(100, Math.round((Math.abs(v) / maxD) * 100));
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
    enabled_regimes: ev.enabled_regimes || st.enabledRegimes,
    enabled_regime_labels: ev.enabled_regimes || [], sample_days: nDays,
    grade: isPass ? 'SIGNATURE' : (ev.status_gate === 'WARN_OVERFIT' ? 'OVERFIT_SUSPECT' : 'DARK_CUISINE'),
    status_gate: isPass ? 'PASS' : (ev.status_gate || 'FAIL'),
    badge_text: isPass ? '🏆 招牌好配方' : (ev.status_gate === 'WARN_OVERFIT' ? '⚠️ 疑似凑巧 · 未过校验' : '💥 合成失败'),
    guard_badge: `${isPass ? '✓' : '⚠️'} 有效样本 N=${nDays}天 · 防过拟合置信 ${conf}%`,
    guard_passed: isPass, story: isPass ? '真材实料过关配方。' : '未达招牌配方硬门槛。',
    metrics: m, q_terminal_returns: ev.q_terminal_returns, tradability_audit: ev.tradability_audit,
    ic_decay: ev.ic_decay, curves: ev.curves, pet_card_md: ev.pet_card_md,
  }];
}

export function buildDefaultHypothesis(st) {
  const fmap = new Map(((st.catalog?.factors) || []).map((f) => {
    const it = resolveIngredient(f);
    return [it.factor_id, it];
  }));
  const dishes = normalizeDishes(st);
  const dish = dishes.find((d) => d.dish_id === st.activeDishId) || dishes[0];
  const fIds = dish?.dish_factors?.length ? dish.dish_factors : (st.selectedFactors || []);
  const names = fIds.slice(0, 3).map((id) => fmap.get(id)?.ingredient_name || fmap.get(id)?.cn_name || id);
  if (!names.length) return '';
  const hDays = dish?.horizon_days || st.horizonDays || 5;
  const regs = dish?.enabled_regime_labels?.length
    ? dish.enabled_regime_labels.slice(0, 3)
    : ((st.catalog?.regimes) || []).filter((r) => (st.enabledRegimes || []).includes(r.id)).map((r) => r.label).slice(0, 3);
  return `在${regs.join('/')}行情下，用【${names.join(' + ')}】组合选股，T+1开盘拿${hDays}天扣费后具备稳健正超额。`;
}

export function renderInspectorPane(st) {
  const cat = st.catalog || {};
  const pets = cat.pets || [];
  const inReplay = !!cat.is_replay;
  const fmap = new Map((cat.factors || []).map((f) => {
    const it = resolveIngredient(f);
    return [it.factor_id, it];
  }));
  const basketNotes = (st.cookResult?.basket_notes?.length && !st.evaluating)
    ? st.cookResult.basket_notes
    : analyzeBasketClient(st.selectedFactors, cat.factors);

  const basketHtml = `<div class="fw-basket">
    <div class="fw-ctrl-row" style="justify-content:space-between">
      <b style="color:var(--fg-strong)">🧺 已选条件篮（${(st.selectedFactors || []).length}/5 项 · 推荐 ≤3 项）</b>
      <div class="fw-ctrl-row">
        <button type="button" class="fw-chip" data-fw-act="preset-basket">🎲 换一组推荐</button>
        ${(st.selectedFactors || []).length ? `<button type="button" class="fw-chip" data-fw-act="clear-basket">清空</button>` : ''}
      </div>
    </div>
    ${(st.selectedFactors || []).length ? `<div class="fw-ctrl-row">${st.selectedFactors.map((id) => {
      const it = fmap.get(id);
      return `<button type="button" class="fw-bchip" data-fw-rm="${esc(id)}" title="点击移出篮子">${esc(it?.ingredient_name || id)} <span>×</span></button>`;
    }).join('')}</div>` : ''}
    ${basketNotes.map((n) => `<div class="fw-note ${n.level === 'warn' ? 'is-warn' : (n.level === 'ok' ? 'is-ok' : '')}">${n.level === 'warn' ? '⚠️ ' : (n.level === 'ok' ? '✓ ' : '💡 ')}${esc(n.text)}</div>`).join('')}
  </div>`;

  const dishes = normalizeDishes(st);
  if (!dishes.length) {
    return `<aside class="fw-card fw-dock">${basketHtml}
      <div class="fw-dim" style="padding:1.25rem 0.75rem;text-align:center">
        ${st.evaluating ? '正在同时合成「短线快做 / 波段慢拿 / 挑天特调」3 套方案并做防过拟合检验…' : '从左侧点选条件放进篮子后自动合成，或点上方「🎲 换一组推荐」试试现成组合。'}
      </div>
    </aside>`;
  }

  const activeDish = dishes.find((d) => d.dish_id === st.activeDishId) || dishes.find((d) => d.dish_id === st.cookResult?.recommended_dish_id) || dishes[0];
  const m = activeDish.metrics || {};
  const activeFactors = activeDish?.dish_factors?.length ? activeDish.dish_factors : (st.selectedFactors || []);
  const curPet = pets.find((p) => p.pet_name === st.ownerPet) || pets[0] || null;
  const outsideFams = curPet
    ? activeFactors.map((id) => fmap.get(id)?.family).filter((fam) => fam && !(curPet.allowed_families || []).includes(fam))
    : [];
  const forbiddenHits = curPet
    ? activeFactors.filter((id) => (curPet.forbidden_factors || []).includes(id)).map((id) => fmap.get(id)?.ingredient_name || id)
    : [];
  const overCap3 = activeFactors.length > 3;
  const blockedByDishGuard = !activeDish.guard_passed || activeDish.grade !== 'SIGNATURE';
  const matchedNames = (st.cookResult?.matched_pets || []).map((p) => p.pet_name);

  const dishesHtml = `<div class="fw-dish-list">
    <div class="fw-ctrl-row" style="justify-content:space-between">
      <b style="color:var(--fg-strong)">🧪 合成方案结果${st.evaluating ? '（重新合成中…）' : `（耗时 ${st.cookResult?.elapsed_ms ?? st.evalResult?.elapsed_ms ?? '—'}ms）`}</b>
      <button type="button" class="fw-chip" data-fw-act="cook-now" ${st.evaluating ? 'disabled' : ''}>重新合成</button>
    </div>
    ${dishes.map((d) => {
      const dm = d.metrics || {};
      const ex = Number(dm.ann_excess_return || 0) * 100;
      const dd = Number(dm.excess_max_dd || 0) * 100;
      const sel = d.dish_id === activeDish.dish_id;
      const fireTxt = d.dish_id === 'weather_special' && d.enabled_regime_labels?.length
        ? `仅在 [${d.enabled_regime_labels.join('/')}] 触发`
        : d.subtitle;
      return `<article class="fw-dish${sel ? ' is-sel' : ''}" data-fw-dish="${esc(d.dish_id)}">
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

  const mdText = String(activeDish.pet_card_md || '');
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
    <pre class="fw-md-pre">${esc(mdText)}</pre>` : ''}
  </div>`;

  return `<aside class="fw-card fw-dock">
    ${basketHtml}
    ${dishesHtml}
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
      ${(outsideFams.length || forbiddenHits.length || overCap3 || blockedByDishGuard) ? `<div class="fw-warn" style="font-size:0.6875rem">
        ${blockedByDishGuard ? '当前选中方案未达招牌过关标准（属于合成失败、薄样本或未过防过拟合校验），不可存入私房配方或送去宠物试训；' : ''}${overCap3 ? '宠物单套配方最多只收 3 项条件；' : ''}${outsideFams.length ? `${esc(curPet?.pet_name)} 不适配 [${esc([...new Set(outsideFams)].join(', '))}] 维度；` : ''}${forbiddenHits.length ? `${esc(curPet?.pet_name)} 禁用 [${esc(forbiddenHits.join('、'))}] 条件。` : ''}
      </div>` : ''}
      <div class="fw-form-row" style="justify-content:flex-end">
        <button type="button" class="fw-btn is-pri" data-fw-act="pack-fpack" ${inReplay || st.savingPack || blockedByDishGuard ? 'disabled' : ''}>${st.savingPack ? '保存中…' : '📦 存入私房配方'}</button>
        <button type="button" class="fw-btn is-ok" data-fw-act="send-dojo" ${inReplay || st.sendingDojo || overCap3 || outsideFams.length > 0 || forbiddenHits.length > 0 || blockedByDishGuard ? 'disabled' : ''} title="送入顺风/震荡/逆风 3 场历史盲测考场试训">${st.sendingDojo ? '道场盲测中…' : `🐾 送给${esc(st.ownerPet)}盲测`}</button>
      </div>
    </div>
    ${nutritionHtml}
  </aside>`;
}
