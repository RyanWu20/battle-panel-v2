// factor 工作台 V1.10 · 左栏 58%（四层估值风双子微舱 + 34项选股条件紧凑锁高货架 + 私房配方架 + 宠物试训台 · <= 600 行）
import {
  CHEF_PRESETS, DEFAULT_EXIT_RULES, DEFAULT_MARKET_GATES, DEFAULT_STALLS, DEFAULT_STYLE_POOLS,
  defaultFactorRole, nextFactorRole, normalizeExitSelection, resolveIngredient,
  resolvePlaybookDefaultHorizon, resolveStylePools, toggleExitSelection,
} from './market_meta.js';
import { renderArenaMaster } from './arena_view.js';
import { renderLeftTopShelves, renderStyleSliceBar } from './shelf_view.js';

export { renderStyleSliceBar };
export const esc = (s) => String(s ?? '').replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');

export function toggleRegimeCapsule(enabledList, allRegimes, targetId, action = 'left') {
  const all = Array.isArray(allRegimes) && allRegimes.length ? allRegimes : [];
  const cur = new Set((enabledList || []).filter((x) => all.includes(x)));
  if (!all.includes(targetId)) return { next: [...cur], blockedLast: false };
  if (action === 'right') {
    if (cur.has(targetId)) {
      if (cur.size <= 1) return { next: [...cur], blockedLast: true };
      cur.delete(targetId);
    } else cur.add(targetId);
    return { next: all.filter((r) => cur.has(r)), blockedLast: false };
  }
  if (cur.size === 1 && cur.has(targetId)) return { next: [...all], blockedLast: false };
  return { next: [targetId], blockedLast: false };
}

export function toggleGateSelection(selectedGates, allGateIds, targetId, action = 'left') {
  const valid = new Set(allGateIds || []);
  const cur = (selectedGates || []).filter((g) => valid.has(g));
  if (!valid.has(targetId)) return { next: cur, overCap: false };
  if (action === 'right') {
    if (cur.length === 1 && cur[0] === targetId) return { next: [], overCap: false };
    return { next: [targetId], overCap: false };
  }
  if (cur.includes(targetId)) return { next: cur.filter((g) => g !== targetId), overCap: false };
  if (cur.length >= 3) return { next: cur, overCap: true };
  return { next: [...cur, targetId], overCap: false };
}

export function renderTopbar(st) {
  const cat = st.catalog || {};
  const us = cat.universe_summary || {}, cnts = cat.counts || {}, cm = cat.current_market || {};
  const hasBase = Boolean(st.baseStrategyId && st.baseStrategyId !== 'universe_default');
  const exitCnt = hasBase ? normalizeExitSelection(st.selectedExits || []).length : 0;
  const pickCnt = (st.selectedFactors?.length || 0) + (st.selectedGates?.length || 0) + (hasBase ? 1 + exitCnt : 0);
  const modes = [
    { id: 'fast', label: '🧺 挑条件合成', cnt: pickCnt || null, alert: false },
    { id: 'arena', label: '🧭 策略环境擂台', cnt: null, alert: false },
    { id: 'fpacks', label: '📖 私房配方架', cnt: st.fpacks ? st.fpacks.length : (cnts.fpacks ?? 0), alert: false },
    { id: 'pets', label: '🐾 宠物试训台', cnt: cnts.pending_approval ?? 0, alert: (cnts.pending_approval ?? 0) > 0 },
  ];
  const mktTxt = cm.amv_state ? ` · AMV<b>${esc(cm.amv_state)}</b> · 温度<b>${cm.thermo_score ?? '—'}°</b>` : '';
  return `<header class="fw-topbar">
    <div class="fw-top-l">
      <h2 class="fw-brand">因子合成台</h2>
      <nav class="fw-modes" role="tablist" aria-label="因子合成台视图切换">
        ${modes.map((m) => `<button type="button" role="tab" aria-selected="${st.mode === m.id}" class="fw-mode-btn${st.mode === m.id ? ' is-on' : ''}" data-fw-mode="${m.id}">
          <span>${esc(m.label)}</span>
          ${m.cnt != null ? `<span class="fw-badge-cnt${m.alert ? ' is-alert' : ''}">${m.cnt}</span>` : ''}
        </button>`).join('')}
      </nav>
    </div>
    <div class="fw-top-r">
      ${cat.is_replay ? `<span class="fw-pill-info is-replay" title="时光机防穿越已启用：自动隐藏未来数据与晚于当前时刻的配方">回放防穿越</span>` : ''}
      <span class="fw-pill-info" title="合格可交易股票池（总市值 ≥ 40 亿元非 ST 前复权口径）">截止 <b>${esc(cat.asof || '—')}</b> · 合格池 <b>${us.active_on_asof ?? '—'}</b>只${mktTxt}</span>
      <button type="button" class="fw-btn" data-fw-act="refresh-cube" ${st.loadingCube ? 'disabled' : ''}>${st.loadingCube ? '同步中…' : '同步数据'}</button>
    </div>
  </header>`;
}

function renderMarketMaster(st) {
  const cat = st.catalog || {};
  const stalls = Array.isArray(cat.stalls) && cat.stalls.length ? cat.stalls : DEFAULT_STALLS;
  const factors = (cat.factors || []).map(resolveIngredient);

  const stallsHtml = stalls.map((sl) => {
    const allItems = factors.filter((f) => f.stall_id === sl.id);
    if (!allItems.length) return '';
    const collapsed = st.collapsedTiers.has(sl.id);
    const selCnt = allItems.filter((f) => (st.selectedFactors || []).includes(f.factor_id)).length;
    const availCnt = allItems.filter((f) => f.available).length;
    const lockCnt = allItems.length - availCnt;
    const openLocked = allItems.find((f) => !f.available && st.unlockFid === f.factor_id);
    const iconPrefix = sl.icon ? `${esc(sl.icon)} ` : '';
    return `<div class="fw-stall">
      <button type="button" class="fw-stall-hd" data-fw-tier="${esc(sl.id)}" aria-expanded="${!collapsed}">
        <span>${collapsed ? '+ ' : '− '}${iconPrefix}${esc(sl.title)} <span class="fw-dim" style="font-weight:400">· ${esc(sl.hint)}</span></span>
        <span class="fw-num fw-dim">${selCnt ? `已选 ${selCnt} · ` : ''}${availCnt} 项就绪${lockCnt ? ` / ${lockCnt} 项待点亮` : ''}</span>
      </button>
      ${collapsed ? '' : `<div class="fw-stall-grid">${allItems.map((f) => {
        const isSel = (st.selectedFactors || []).includes(f.factor_id);
        const isOpen = !f.available && st.unlockFid === f.factor_id;
        const icTxt = f.available
          ? `${f.flavor_note}（底层：${f.cn_name} · 近60日效度 ${Number(f.ic_60d || 0) >= 0 ? '+' : ''}${Number(f.ic_60d || 0).toFixed(3)}）`
          : `${f.flavor_note}（点击查看点亮方法）`;
        const badgeHtml = !f.available
          ? `<span class="fw-tag is-miss">${esc(f.unlock_guide?.badge || '🔒 待点亮')}</span>`
          : (f.freshness_id === 'hot'
            ? `<span class="fw-tag is-hot">${esc(f.freshness_label)}</span>`
            : `<span class="fw-fresh-txt${f.freshness_id === 'fresh' ? ' is-fresh' : ''}">${esc(f.freshness_label)}</span>`);
        return `<button type="button" class="fw-ing${isSel ? ' is-sel' : ''}${f.available ? '' : ` is-locked${isOpen ? ' is-open' : ''}`}" data-fw-fid="${esc(f.factor_id)}" title="${esc(icTxt)}" aria-pressed="${isSel}">
          <div class="fw-ing-top">
            <span class="fw-ing-name">${isSel ? '✓ ' : ''}${esc(f.ingredient_name)}</span>
            ${badgeHtml}
          </div>
          <div class="fw-ing-note">${esc(f.flavor_note)}${f.available ? '' : ' · 点此查看点亮说明'}</div>
        </button>`;
      }).join('')}</div>
      ${openLocked ? `<div class="fw-unlock-box">
        <div class="fw-dish-hd">
          <b style="color:var(--fg-strong)">🔓 【${esc(openLocked.ingredient_name)}】点亮说明（${esc(openLocked.cn_name)}）</b>
          <button type="button" class="fw-chip" data-fw-act="close-unlock">收起</button>
        </div>
        <div>所需数据：<span class="fw-unlock-code">${esc(openLocked.unlock_guide?.artifact || '离线特征预制数据')}</span></div>
        <div class="fw-dim">${esc(openLocked.unlock_guide?.summary || '')}</div>
        <div style="color:var(--fg-strong)"><b>点亮步骤：</b>${esc(openLocked.unlock_guide?.steps || '')}</div>
      </div>` : ''}`}
    </div>`;
  }).join('');

  return `<section class="fw-card">${renderLeftTopShelves(st, esc)}${stallsHtml}</section>`;
}

function renderFpacksMaster(st) {
  const items = st.fpacks || [];
  const fmap = new Map(((st.catalog?.factors) || []).map((f) => { const it = resolveIngredient(f); return [it.factor_id, it.ingredient_name]; }));
  if (!items.length) {
    return `<section class="fw-card"><div class="fw-dim" style="padding:1.5rem;text-align:center">私房配方架还是空的。在「挑条件合成」筛出过关配方后点「存入私房配方」即可归档到这里。</div></section>`;
  }
  return `<section class="fw-card">
    <div class="fw-ctrl-row" style="justify-content:space-between">
      <b style="color:var(--fg-strong)">📖 私房配方架（按当前时间自动防穿越过滤）</b>
      <span class="fw-dim" style="font-size:0.6875rem">点击卡片在右侧查看净值曲线，或点「载入左货架编辑」完整还原配方</span>
    </div>
    <div class="fw-list-grid">${items.map((p) => {
      const m = p.metrics || {}, sel = st.activePackId === p.pack_id;
      const ingNames = Object.keys(p.weights || {}).map((k) => fmap.get(k) || k).join(' + ');
      const exPct = (Number(m.ann_excess_return || 0) * 100).toFixed(1), nDays = m.valid_days ?? '—';
      const confPct = Math.round(Number(p.dsr || 0) * 100);
      const isPurify = Boolean(p.base_strategy) || p.curve_kind === 'purify3col';
      const passOk = p.status_gate === 'PASS' && (isPurify ? Number(m.valid_days ?? 0) >= 30 : (Number(m.valid_days ?? 0) >= 60 && Number(p.dsr || 0) >= 0.90));
      const pStyle = p.style_slice && p.style_slice !== 'all' ? (DEFAULT_STYLE_POOLS.find((s) => s.pool_id === p.style_slice)?.label || p.style_slice) : '';
      const pBase = p.base_strategy?.label || '';
      const exMap = new Map(DEFAULT_EXIT_RULES.map((r) => [r.exit_id, r.short_name || r.name]));
      const exNames = (p.selected_exits || []).map((e) => exMap.get(e) || e);
      return `<article class="fw-pack-item${sel ? ' is-sel' : ''}" data-fw-pack="${esc(p.pack_id)}">
        <div class="fw-ctrl-row" style="justify-content:space-between">
          <b class="fw-num">${esc(p.pack_id)}</b>
          <div class="fw-ctrl-row">
            ${pBase ? `<span class="fw-tag is-fresh">🎯 ${esc(pBase)}</span>` : ''}
            ${exNames.length ? `<span class="fw-tag is-warn">🛡️ ${esc(exNames.join('+'))}</span>` : ''}
            ${pStyle ? `<span class="fw-tag is-fresh">${esc(pStyle)}</span>` : ''}
            <span class="fw-tag ${passOk ? 'is-hot' : 'is-warn'}">${passOk ? '🏆 过关配方' : '🙂 试验存档'}</span>
          </div>
        </div>
        <div style="font-size:0.75rem;color:var(--fg-strong)"><b>条件：</b>${esc(ingNames || (exNames.length ? '底盘战法 + 离场风控' : '自定义组合'))}</div>
        <div class="fw-num" style="font-size:0.75rem">持有 ${p.horizon_days} 日 · 扣费年化 <b class="${Number(m.ann_excess_return || 0) >= 0 ? 'fw-up' : 'fw-down'}">${Number(m.ann_excess_return || 0) >= 0 ? '+' : ''}${exPct}%</b></div>
        <div class="fw-ctrl-row" style="justify-content:space-between">
          <span class="fw-dim fw-num" style="font-size:0.6875rem">截止 ${esc(p.cutoff_date)} · N=${nDays}天 · 置信 ${confPct}%</span>
          <button type="button" class="fw-chip" data-fw-load-pack="${esc(p.pack_id)}">载入左货架编辑</button>
        </div>
      </article>`;
    }).join('')}</div>
  </section>`;
}

function renderPetsMaster(st) {
  const pets = st.catalog?.pets || [], cards = st.petCards || [], inReplay = !!st.catalog?.is_replay;
  const fmap = new Map(((st.catalog?.factors) || []).map((f) => { const it = resolveIngredient(f); return [it.factor_id, it.ingredient_name]; }));
  return `<section class="fw-card">
    <div class="fw-ctrl-box">
      <div class="fw-ctrl-row"><b style="color:var(--fg-strong)">🐾 八席伴侣宠物试训台（每周限试 3 次 · 顺风/震荡/逆风 3 场盲测全胜后由主人拍板挂载）</b></div>
      <div class="fw-ctrl-row">${pets.map((p) => `<span class="fw-pill-info" title="${esc(p.style_title)}"><b>${esc(p.pet_name)}</b> 已挂载 ${p.active_equipped_count}/${p.max_equipped_cards} · 累计试训 ${p.cumulative_trials} 次</span>`).join('')}</div>
    </div>
    ${!cards.length ? `<div class="fw-dim" style="padding:1.25rem;text-align:center">还没有宠物试训记录。在「挑条件合成」筛出 ≤3 项条件的过关好配方，即可点「送给宠物盲测」进考场验证。</div>` : `<div class="fw-list-grid">${cards.map((c) => {
      const pending = c.status === 'AWAITING_HUMAN_APPROVAL', live = c.status === 'EQUIPPED_LIVE' || c.status === 'WATCH';
      const statusCn = {
        AWAITING_HUMAN_APPROVAL: '✓ 道场过关·等主人拍板', EQUIPPED_LIVE: '🏆 已挂载实盘', WATCH: '👀 效度回落·半仓观察',
        REJECTED_FAST: '💥 初筛未过门禁', DOJO_FAILED: '🥀 道场盲测落败', SUSPENDED: '🧊 已暂停卸载',
      }[c.status] || c.status;
      const ingText = (c.factors || []).map((k) => fmap.get(k) || k).join(' + ');
      return `<article class="fw-pack-item" data-fw-card="${esc(c.card_id)}">
        <div class="fw-ctrl-row" style="justify-content:space-between">
          <b>${esc(c.owner_pet)} · <span class="fw-num">${esc(c.card_id)}</span></b>
          <span class="fw-tag ${pending || live ? 'is-hot' : 'is-warn'}">${esc(statusCn)}</span>
        </div>
        <div style="font-size:0.75rem;color:var(--fg-strong)">${esc(c.hypothesis)}</div>
        <div class="fw-dim fw-num" style="font-size:0.6875rem">条件 [${esc(ingText)}] · 防过拟合置信 ${Math.round(Number(c.val_dsr || 0) * 100)}%</div>
        ${(c.dojo_records && c.dojo_records.length) ? `<table class="fw-dojo-tbl">
          <thead><tr><th>盲测考场</th><th>试训净收益</th><th>基准基线</th><th>试训回撤</th><th>基线回撤</th></tr></thead>
          <tbody>${c.dojo_records.map((r) => `<tr>
            <td>${esc({ blind_headwind_c1: '逆风考场', blind_choppy_c2: '震荡考场', blind_tailwind_c3: '顺风考场' }[r.campaign_id] || r.campaign_id)}</td>
            <td class="${r.equipped_net_exp_bps >= r.baseline_net_exp_bps ? 'fw-up' : 'fw-down'}">${Number(r.equipped_net_exp_bps).toFixed(1)}bp</td>
            <td>${Number(r.baseline_net_exp_bps).toFixed(1)}bp</td>
            <td>${(Number(r.equipped_max_dd) * 100).toFixed(1)}%</td>
            <td>${(Number(r.baseline_max_dd) * 100).toFixed(1)}%</td>
          </tr>`).join('')}</tbody>
        </table>` : ''}
        ${c.reject_reason ? `<div class="fw-warn" style="font-size:0.6875rem">落选原因：${esc(c.reject_reason)}</div>` : ''}
        ${pending ? `<div class="fw-ctrl-row" style="margin-top:0.25rem">
          <button type="button" class="fw-btn is-ok" data-fw-approve="${esc(c.card_id)}" data-fw-pass="1" ${inReplay ? 'disabled' : ''}>批准挂载实盘</button>
          <button type="button" class="fw-btn" data-fw-approve="${esc(c.card_id)}" data-fw-pass="0" ${inReplay ? 'disabled' : ''}>撤回重做</button>
        </div>` : ''}
      </article>`;
    }).join('')}</div>`}
  </section>`;
}

export function renderMasterPane(st) {
  if (st.mode === 'arena') return renderArenaMaster(st, esc);
  if (st.mode === 'fpacks') return renderFpacksMaster(st);
  if (st.mode === 'pets') return renderPetsMaster(st);
  return renderMarketMaster(st);
}

function canSelectStylePool(card, pid, toast) {
  if (pid === 'all') return true;
  const pools = resolveStylePools(card.catalog, card.styleNorm);
  const spec = pools.find((p) => p.pool_id === pid);
  if (card.catalog?.style_ready === false || spec?.available === false) {
    toast(card.catalog?.style_unlock_guide?.steps || '请先同步机构与分红股性数据后再切换该分池');
    return false;
  }
  return true;
}

export function bindWorkbenchEvents(card, toast, buildDefaultHypothesis) {
  card.host.addEventListener('keydown', (ev) => {
    if (ev.key === 'Escape' && card.fpackMenuOpen) {
      ev.stopPropagation();
      card.fpackMenuOpen = false;
      card._paint();
    }
  });

  card.host.addEventListener('contextmenu', (ev) => {
    const styleBtn = ev.target?.closest?.('[data-fw-style]');
    if (styleBtn) {
      ev.preventDefault();
      const pid = styleBtn.dataset.fwStyle || 'all';
      const nextPid = (card.styleSlice === pid && pid !== 'all') ? 'all' : pid;
      if (!canSelectStylePool(card, nextPid, toast)) return;
      card.styleSlice = nextPid;
      if (card.arenaResult) card.arenaDirty = true;
      toast(nextPid === 'all' ? '已恢复全池模式' : '已切换股票范围');
      card._markDirty();
      return;
    }
    const baseBtn = ev.target?.closest?.('[data-fw-base-pick]');
    if (baseBtn) {
      ev.preventDefault();
      if (card.baseStrategyId !== 'universe_default') {
        card.baseStrategyId = 'universe_default';
        card.horizonDays = 5;
        card.exitDrawerOpen = false;
        card.fpackMenuOpen = false;
        toast('已恢复全市场自由合成模式');
        card._markDirty();
      }
      return;
    }
    const exitBtn = ev.target?.closest?.('[data-fw-exit]');
    if (exitBtn) {
      ev.preventDefault();
      const rules = card.catalog?.exit_catalog?.rules || DEFAULT_EXIT_RULES;
      const out = toggleExitSelection(card.selectedExits, exitBtn.dataset.fwExit, 'right', rules);
      card.selectedExits = out.next;
      toast(out.next.length ? '已单选该离场与风控规则' : '已恢复固定周期到期离场');
      card._markDirty();
      return;
    }
    const gateBtn = ev.target?.closest?.('[data-fw-gate]');
    if (gateBtn) {
      ev.preventDefault();
      const allG = ((card.catalog?.market_gates) || DEFAULT_MARKET_GATES).map((g) => g.gate_id);
      const out = toggleGateSelection(card.selectedGates, allG, gateBtn.dataset.fwGate, 'right');
      card.selectedGates = out.next;
      toast(out.next.length ? '已单选该大盘总闸门' : '已恢复全天候无闸门模式');
      card._markDirty();
    }
  });

  card.host.addEventListener('input', (ev) => {
    if (ev.target?.matches?.('[data-fw-hypo]')) { card.hypothesis = ev.target.value; card.hypothesisDirty = true; }
    else if (ev.target?.matches?.('[data-fw-arena-txt]')) { card.arenaCustomText = ev.target.value; card._markArenaDirty?.(false); }
    else if (ev.target?.matches?.('[data-fw-react-txt]')) { card.reactCustomText = ev.target.value; card.basketDirty = true; card.deepVerifyResult = null; }
  });

  card.host.addEventListener('change', (ev) => {
    if (ev.target?.matches?.('[data-fw-pet-sel]')) {
      card.ownerPet = ev.target.value;
      const p = (card.catalog?.pets || []).find((x) => x.pet_name === card.ownerPet);
      if (p?.preferred_slot) card.equipSlot = p.preferred_slot;
      card._paint();
    } else if (ev.target?.matches?.('[data-fw-slot-sel]')) { card.equipSlot = ev.target.value; card._paint(); }
    else if (ev.target?.matches?.('[data-fw-arena-builtin]')) { card.arenaBuiltinId = ev.target.value; card._markArenaDirty ? card._markArenaDirty() : card._paint(); }
    else if (ev.target?.matches?.('[data-fw-arena-peer]')) { card.arenaPeerId = ev.target.value; card._markArenaDirty ? card._markArenaDirty() : card._paint(); }
  });

  card.host.addEventListener('click', async (ev) => {
    const t = ev.target;
    if (card.fpackMenuOpen && !t?.closest?.('.fw-pop-wrap')) {
      card.fpackMenuOpen = false;
    }

    const modeBtn = t?.closest?.('[data-fw-mode]');
    if (modeBtn) { card.mode = modeBtn.dataset.fwMode; card._paint(); return; }

    const basePick = t?.closest?.('[data-fw-base-pick]');
    if (basePick) {
      const sid = basePick.dataset.fwBasePick || 'universe_default';
      card.fpackMenuOpen = false;
      if (card.baseStrategyId !== sid) {
        card.baseStrategyId = sid;
        card.horizonDays = resolvePlaybookDefaultHorizon(sid, card.userStrategies);
        if (sid === 'universe_default') card.exitDrawerOpen = false;
        card.deepVerifyResult = null;
        if (card.arenaResult && card.arenaSource === 'basket') card.arenaDirty = true;
        card._markDirty();
      } else {
        card._paint();
      }
      return;
    }

    const hBtn = t?.closest?.('[data-fw-horizon]');
    if (hBtn) {
      const nh = Number(hBtn.dataset.fwHorizon) || 10;
      if (card.horizonDays !== nh) { card.horizonDays = nh; card._markDirty(); }
      return;
    }

    const tightBtn = t?.closest?.('[data-fw-tightness]');
    if (tightBtn) {
      const nt = tightBtn.dataset.fwTightness || 'standard';
      if (card.reactTightness !== nt) { card.reactTightness = nt; card._markDirty(); }
      return;
    }

    const gearBtn = t?.closest?.('[data-fw-apply-gear]');
    if (gearBtn) {
      const [hRaw, gRaw] = String(gearBtn.dataset.fwApplyGear || '').split(':');
      const nh = Number(hRaw);
      if ([5, 10, 20].includes(nh)) card.horizonDays = nh;
      if (['loose', 'standard', 'strict'].includes(gRaw)) card.reactTightness = gRaw;
      toast(`已切换到 ${card.horizonDays}日 · ${{ loose: '宽松排雷', standard: '标准提纯', strict: '严选掐尖' }[card.reactTightness]}（点主按钮刷新账单）`);
      card.basketDirty = true;
      if (!card.hypothesisDirty) card.hypothesis = buildDefaultHypothesis(card);
      card._paint();
      return;
    }

    const dishEl = t?.closest?.('[data-fw-dish]');
    if (dishEl) {
      card.activeDishId = dishEl.dataset.fwDish; card.justRevealed = false;
      if (!card.hypothesisDirty) card.hypothesis = buildDefaultHypothesis(card);
      card._paint(); return;
    }
    const roleBtn = t?.closest?.('[data-fw-role]');
    if (roleBtn) {
      const fid = roleBtn.dataset.fwRole;
      card.factorRoles = { ...(card.factorRoles || {}), [fid]: nextFactorRole(card.factorRoles?.[fid]) };
      card._markDirty(); return;
    }
    const rmBtn = t?.closest?.('[data-fw-rm]');
    if (rmBtn) {
      const fid = rmBtn.dataset.fwRm;
      card.selectedFactors = (card.selectedFactors || []).filter((x) => x !== fid);
      if (card.factorRoles?.[fid]) { const nr = { ...card.factorRoles }; delete nr[fid]; card.factorRoles = nr; }
      card._markDirty(); return;
    }
    const rmGateBtn = t?.closest?.('[data-fw-rm-gate]');
    if (rmGateBtn) {
      card.selectedGates = (card.selectedGates || []).filter((g) => g !== rmGateBtn.dataset.fwRmGate);
      card._markDirty(); return;
    }
    const rmExitBtn = t?.closest?.('[data-fw-rm-exit]');
    if (rmExitBtn) {
      card.selectedExits = (card.selectedExits || []).filter((e) => e !== rmExitBtn.dataset.fwRmExit);
      card._markDirty(); return;
    }
    const exitEl = t?.closest?.('[data-fw-exit]');
    if (exitEl) {
      const rules = card.catalog?.exit_catalog?.rules || DEFAULT_EXIT_RULES;
      const out = toggleExitSelection(card.selectedExits, exitEl.dataset.fwExit, 'left', rules);
      card.selectedExits = out.next;
      if (out.replacedName) toast(`同组最多选 1 项：已从【${out.replacedName}】切换`);
      card._markDirty(); return;
    }
    const addExitBtn = t?.closest?.('[data-fw-add-exit]');
    if (addExitBtn) {
      const rules = card.catalog?.exit_catalog?.rules || DEFAULT_EXIT_RULES;
      const eid = addExitBtn.dataset.fwAddExit;
      if (!(card.selectedExits || []).includes(eid)) {
        const out = toggleExitSelection(card.selectedExits, eid, 'left', rules);
        card.selectedExits = out.next;
      }
      toast('✓ 已挂载离场风控规则（点「测试战法提纯反应」刷新账单）');
      card._markDirty(); return;
    }
    const scanTabBtn = t?.closest?.('[data-fw-scan-tab]');
    if (scanTabBtn) {
      card.reactScanTab = scanTabBtn.dataset.fwScanTab || 'factor';
      card._paint(); return;
    }
    const gateEl = t?.closest?.('[data-fw-gate]');
    if (gateEl) {
      const allG = ((card.catalog?.market_gates) || DEFAULT_MARKET_GATES).map((g) => g.gate_id);
      const out = toggleGateSelection(card.selectedGates, allG, gateEl.dataset.fwGate, 'left');
      if (out.overCap) { toast('大盘总闸门最多叠加 3 道，叠太多全年开仓日过少'); return; }
      card.selectedGates = out.next;
      card._markDirty(); return;
    }
    const vBtn = t?.closest?.('[data-fw-viz]');
    if (vBtn) { card.vizTab = vBtn.dataset.fwViz; card._paint(); return; }
    const tierBtn = t?.closest?.('[data-fw-tier]');
    if (tierBtn) {
      const tid = tierBtn.dataset.fwTier;
      const willOpen = card.collapsedTiers.has(tid);
      if (willOpen) {
        card.collapsedTiers.delete(tid);
        if (tid === (card.catalog?.gate_stall?.id || 'market_gate')) card.exitDrawerOpen = false;
      } else {
        card.collapsedTiers.add(tid);
      }
      card._paint(); return;
    }
    const styleEl = t?.closest?.('[data-fw-style]');
    if (styleEl) {
      const pid = styleEl.dataset.fwStyle || 'all';
      if (!canSelectStylePool(card, pid, toast)) return;
      if (card.styleSlice !== pid) {
        card.styleSlice = pid;
        if (card.arenaResult) card.arenaDirty = true;
        card._markDirty();
      }
      return;
    }
    const normEl = t?.closest?.('[data-fw-snorm]');
    if (normEl) {
      const nid = normEl.dataset.fwSnorm || 'size_neutral';
      if (card.styleNorm !== nid) {
        card.styleNorm = nid;
        if (card.arenaResult) card.arenaDirty = true;
        card._markDirty();
      }
      return;
    }
    const arenaSrc = t?.closest?.('[data-fw-arena-src]');
    if (arenaSrc) { card.arenaSource = arenaSrc.dataset.fwArenaSrc; card._markArenaDirty ? card._markArenaDirty() : card._paint(); return; }
    const arenaH = t?.closest?.('[data-fw-arena-h]');
    if (arenaH) { card.arenaHorizon = Number(arenaH.dataset.fwArenaH) || 5; card._markArenaDirty ? card._markArenaDirty() : card._paint(); return; }

    const rscopeBtn = t?.closest?.('[data-fw-rscope]');
    if (rscopeBtn) { card.reactScope = rscopeBtn.dataset.fwRscope || 'full'; card._paint(); return; }
    const addPartnerBtn = t?.closest?.('[data-fw-add-partner]');
    if (addPartnerBtn) {
      const fid = addPartnerBtn.dataset.fwAddPartner, role = addPartnerBtn.dataset.fwAddRole || 'filter';
      if (!(card.selectedFactors || []).includes(fid)) {
        if ((card.selectedFactors || []).length >= 5) { toast('最多选 5 项条件，请先移出一项'); return; }
        card.selectedFactors = [...(card.selectedFactors || []), fid];
      }
      card.factorRoles = { ...(card.factorRoles || {}), [fid]: role };
      toast('✓ 已加入配方（点「测试战法提纯反应」刷新账单）');
      card._markDirty(); return;
    }

    const ingEl = t?.closest?.('[data-fw-fid]');
    if (ingEl && card.catalog) {
      const fid = ingEl.dataset.fwFid;
      const spec = (card.catalog.factors || []).find((f) => f.factor_id === fid);
      if (!spec?.available) {
        card.unlockFid = card.unlockFid === fid ? '' : fid;
        card._paint(); return;
      }
      if (card.selectedFactors.includes(fid)) {
        card.selectedFactors = card.selectedFactors.filter((x) => x !== fid);
        if (card.factorRoles?.[fid]) { const nr = { ...card.factorRoles }; delete nr[fid]; card.factorRoles = nr; }
      } else if (card.selectedFactors.length >= 5) {
        toast('最多选 5 项选股条件，叠太多容易过拟合'); return;
      } else {
        card.selectedFactors = [...card.selectedFactors, fid];
        const defR = defaultFactorRole(fid, spec);
        if (defR !== 'score' && !card.factorRoles?.[fid]) card.factorRoles = { ...(card.factorRoles || {}), [fid]: defR };
      }
      card._markDirty(); return;
    }

    const loadPackBtn = t?.closest?.('[data-fw-load-pack]');
    if (loadPackBtn) {
      ev.stopPropagation();
      if (card._openSavedPack) await card._openSavedPack(loadPackBtn.dataset.fwLoadPack, true);
      return;
    }
    const packEl = t?.closest?.('[data-fw-pack]');
    if (packEl) {
      if (card._openSavedPack) await card._openSavedPack(packEl.dataset.fwPack, false);
      return;
    }

    const appBtn = t?.closest?.('[data-fw-approve]');
    if (appBtn) {
      const cid = appBtn.dataset.fwApprove, pass = appBtn.dataset.fwPass === '1';
      if (pass && appBtn.dataset.confirmApprove !== '1') {
        appBtn.dataset.confirmApprove = '1'; appBtn.dataset.origTxt = appBtn.textContent || '批准挂载实盘';
        appBtn.textContent = '再点确认挂载';
        setTimeout(() => { if (appBtn.isConnected && appBtn.dataset.confirmApprove === '1') { delete appBtn.dataset.confirmApprove; appBtn.textContent = appBtn.dataset.origTxt || '批准挂载实盘'; } }, 4000);
        return;
      }
      delete appBtn.dataset.confirmApprove;
      try {
        await card.ctx.api.post(`/pet_cards/${encodeURIComponent(cid)}/approve`, { approved: pass });
        toast(pass ? `✓ 已批准 ${cid} 挂载实盘` : `已撤回 ${cid}`);
        await card._loadAll(false);
      } catch (err) { toast('审批失败：' + (err?.message || err)); }
      return;
    }

    const act = t?.closest?.('[data-fw-act]')?.dataset?.fwAct;
    if (!act) return;
    if (act === 'toggle-fpack-menu') { card.fpackMenuOpen = !card.fpackMenuOpen; card._paint(); }
    else if (act === 'toggle-exit-drawer') {
      const hasBase = Boolean(card.baseStrategyId && card.baseStrategyId !== 'universe_default');
      if (!hasBase) { toast('请先在上方「2 选股起点」选定一项底盘战法，再配置持仓离场与风控规则'); return; }
      card.exitDrawerOpen = !card.exitDrawerOpen;
      if (card.exitDrawerOpen) card.collapsedTiers.add(card.catalog?.gate_stall?.id || 'market_gate');
      card._paint();
    }
    else if (act === 'clear-exits') { card.selectedExits = []; card._markDirty(); }
    else if (act === 'toggle-mainline') { card.mainlineOnly = !card.mainlineOnly; if (card.arenaResult) card.arenaDirty = true; card._markDirty(); }
    else if (act === 'close-unlock') { card.unlockFid = ''; card._paint(); }
    else if (act === 'close-deep-verify') { card.deepVerifyResult = null; card._paint(); }
    else if (act === 'toggle-nutrition') { card.showNutrition = !card.showNutrition; card._paint(); }
    else if (act === 'toggle-react-ortho') { card.showReactOrtho = !card.showReactOrtho; card._paint(); }
    else if (act === 'reset-base-strat') { card.baseStrategyId = 'universe_default'; card.horizonDays = 5; card.exitDrawerOpen = false; card.deepVerifyResult = null; card._markDirty(); }
    else if (act === 'clear-basket') { card.selectedFactors = []; card.selectedGates = []; card.selectedExits = []; card.factorRoles = {}; card.deepVerifyResult = null; card._markDirty(); }
    else if (act === 'reset-all') {
      card.styleSlice = 'all'; card.styleNorm = 'size_neutral'; card.mainlineOnly = false;
      card.baseStrategyId = 'universe_default'; card.horizonDays = 5; card.reactTightness = 'standard';
      card.selectedFactors = []; card.selectedGates = []; card.selectedExits = []; card.factorRoles = {};
      card.exitDrawerOpen = false; card.reactScanTab = 'factor';
      card.reactCustomText = ''; card.deepVerifyResult = null; card.fpackMenuOpen = false;
      toast('已恢复全池与自由合成默认状态');
      card._markDirty();
    } else if (act === 'cook-now') { await card._runEval(); }
    else if (act === 'react-now') { await card._runReaction(); }
    else if (act === 'deep-verify-now') { if (card._runDeepVerify) await card._runDeepVerify(); }
    else if (act === 'goto-arena') {
      const srcDiff = card.arenaSource !== 'basket';
      card.mode = 'arena'; card.arenaSource = 'basket';
      if ([5, 10, 20].includes(Number(card.horizonDays))) card.arenaHorizon = Number(card.horizonDays);
      if (srcDiff && card._markArenaDirty) card._markArenaDirty(); else card._paint();
    } else if (act === 'run-arena') { await card._runArena(); }
    else if (act === 'apply-arena-lock') { card._applyArenaLock(); }
    else if (act === 'preset-basket') {
      const availSet = new Set(((card.catalog?.factors) || []).filter((f) => f.available).map((f) => f.factor_id));
      const validPresets = CHEF_PRESETS.map((p) => ({ ...p, factors: p.factors.filter((id) => availSet.has(id)) })).filter((p) => p.factors.length > 0);
      if (!validPresets.length) return;
      const idx = Number.isInteger(card._presetIdx) ? card._presetIdx : 0;
      const pick = validPresets[idx % validPresets.length];
      card._presetIdx = (idx + 1) % validPresets.length;
      card.selectedFactors = pick.factors; card.selectedGates = [...(pick.gates || [])]; card.factorRoles = {};
      card.hypothesisDirty = false;
      toast(`已装入推荐组合：${pick.label}`);
      card._markDirty();
    } else if (act === 'refresh-cube') {
      toast('正在同步最新选股与大盘环境数据…');
      await card._loadAll(true);
      toast('✓ 数据已同步');
    } else if (act === 'pack-fpack' || act === 'send-dojo') {
      if (card._submitPackOrDojo) await card._submitPackOrDojo(act === 'send-dojo');
    }
  });
}
