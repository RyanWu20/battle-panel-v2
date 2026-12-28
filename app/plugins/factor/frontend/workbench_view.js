// factor 工作台 V1.6 · 左栏 58%（🚦大盘总闸门第5栏 + 32项选股条件全展示解锁抽屉 + 环境擂台 + 配方架 + 宠物台 · <= 600 行）
import {
  CHEF_PRESETS, DEFAULT_GATE_STALL, DEFAULT_MARKET_GATES, DEFAULT_STALLS,
  DEFAULT_STYLE_NORMS, DEFAULT_STYLE_POOLS, defaultFactorRole, nextFactorRole, resolveIngredient, resolveStylePools,
} from './market_meta.js';
import { renderArenaMaster } from './arena_view.js';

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
  const pickCnt = (st.selectedFactors?.length || 0) + (st.selectedGates?.length || 0);
  const modes = [
    { id: 'fast', label: '🧺 挑条件合成', cnt: pickCnt || null, alert: false },
    { id: 'arena', label: '🧭 策略环境擂台', cnt: null, alert: false },
    { id: 'fpacks', label: '📖 私房配方架', cnt: st.fpacks ? st.fpacks.length : (cnts.fpacks ?? 0), alert: false },
    { id: 'pets', label: '🐾 宠物试训台', cnt: cnts.pending_approval ?? 0, alert: (cnts.pending_approval ?? 0) > 0 },
  ];
  const mktTxt = cm.amv_state ? ` · AMV<b>${esc(cm.amv_state)}</b> · 综合温度<b>${cm.thermo_score ?? '—'}°</b>${cm.sentiment_degraded ? '(降级)' : ''}` : '';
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
      <span class="fw-pill-info" title="默认 PIT 总市值 ≥ 40 亿元前复权可交易股票池">截止 <b>${esc(cat.asof || '—')}</b> · 池 <b>${us.active_on_asof ?? '—'}</b>只${mktTxt}</span>
      <button type="button" class="fw-btn" data-fw-act="refresh-cube" ${st.loadingCube ? 'disabled' : ''}>${st.loadingCube ? '同步中…' : '同步数据'}</button>
    </div>
  </header>`;
}

export function renderStyleSliceBar(st, showMainlineBtn = true) {
  const cat = st.catalog || {};
  const curSlice = st.styleSlice || 'all';
  const curNorm = st.styleNorm || 'size_neutral';
  const pools = resolveStylePools(cat, curNorm);
  const norms = Array.isArray(cat.style_norms) && cat.style_norms.length ? cat.style_norms : DEFAULT_STYLE_NORMS;
  return `<div class="fw-ctrl-row" style="justify-content:space-between">
    <div class="fw-ctrl-row">
      <span class="fw-ctrl-lbl">股性池切片</span>
      ${pools.map((p) => {
        const on = curSlice === p.pool_id;
        const locked = p.pool_id !== 'all' && p.available === false;
        const cntTxt = p.active_on_asof != null && (p.pool_id === 'all' || !locked) ? ` (${p.active_on_asof})` : '';
        return `<button type="button" class="fw-chip${on ? ' is-on' : ''}" data-fw-style="${esc(p.pool_id)}" title="${esc(p.desc || '')}${p.pool_id !== 'all' ? '（右键熄灭回全池）' : ''}" aria-pressed="${on}">${locked ? '🔒 ' : ''}${esc(p.label)}<span class="fw-num">${cntTxt}</span></button>`;
      }).join('')}
    </div>
    <div class="fw-ctrl-row">
      ${norms.map((n) => `<button type="button" class="fw-chip${curNorm === n.id ? ' is-on' : ''}" data-fw-snorm="${esc(n.id)}" title="${esc(n.desc || '')}">${esc(n.label)}</button>`).join('')}
      ${showMainlineBtn ? `<button type="button" class="fw-chip${st.mainlineOnly ? ' is-on' : ''}" data-fw-act="toggle-mainline" title="只在当天热门主线前排板块里测试选股条件">仅主线板块 (${cat.universe_summary?.mainline_on_asof ?? 0})</button>` : ''}
    </div>
  </div>`;
}

function renderMarketMaster(st) {
  const cat = st.catalog || {};
  const gateStall = cat.gate_stall || DEFAULT_GATE_STALL;
  const gates = Array.isArray(cat.market_gates) && cat.market_gates.length ? cat.market_gates : DEFAULT_MARKET_GATES;
  const stalls = Array.isArray(cat.stalls) && cat.stalls.length ? cat.stalls : DEFAULT_STALLS;
  const factors = (cat.factors || []).map(resolveIngredient);
  const selGates = st.selectedGates || [];
  const gateCollapsed = st.collapsedTiers.has(gateStall.id);

  const guideBar = `<div class="fw-ctrl-box">
    ${renderStyleSliceBar(st, true)}
    <div class="fw-ctrl-row">
      <span class="fw-dim" style="font-size:0.75rem">先选股性池（默认全池）、挑大盘总闸门与 1～3 项选股条件进篮子，点右侧<b style="color:var(--fg-strong)">「🧪 开始合成 3 套方案」</b>才开跑（同时输出五大股性池横评账单）。</span>
    </div>
  </div>`;

  const gateStallHtml = `<div class="fw-stall is-gate-stall">
    <button type="button" class="fw-stall-hd" data-fw-tier="${esc(gateStall.id)}">
      <span>${gateCollapsed ? '▸' : '▾'} ${esc(gateStall.icon || '🚦')} ${esc(gateStall.title)} <span class="fw-dim" style="font-weight:400">· ${esc(gateStall.hint)}</span></span>
      <span class="fw-num fw-dim">${selGates.length ? `已加 ${selGates.length} 道锁 · ` : '默认全天候 · '}左键勾选 / 右键单选</span>
    </button>
    ${gateCollapsed ? '' : `<div class="fw-stall-grid">${gates.map((g) => {
      const isSel = selGates.includes(g.gate_id);
      const daySpan = g.trigger_days != null ? `历史放行 ${g.trigger_days}/${g.total_days} 天` : '大盘择时总闸门';
      const liveTag = g.active_on_asof === true
        ? '<span class="fw-tag is-hot">今日放行</span>'
        : (g.active_on_asof === false ? '<span class="fw-tag">今日锁仓</span>' : '<span class="fw-tag">环境锁</span>');
      return `<button type="button" class="fw-ing is-gate${isSel ? ' is-sel' : ''}" data-fw-gate="${esc(g.gate_id)}" title="${esc(daySpan)}（右键单选该闸门/再右键清空）" aria-pressed="${isSel}">
        <div class="fw-ing-top">
          <span class="fw-ing-name">${isSel ? '🚦 ' : ''}${esc(g.name)}</span>
          ${liveTag}
        </div>
        <div class="fw-ing-note">${esc(g.note)} <span class="fw-num">(${esc(daySpan)})</span></div>
      </button>`;
    }).join('')}</div>`}
  </div>`;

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
      <button type="button" class="fw-stall-hd" data-fw-tier="${esc(sl.id)}">
        <span>${collapsed ? '▸' : '▾'} ${iconPrefix}${esc(sl.title)} <span class="fw-dim" style="font-weight:400">· ${esc(sl.hint)}</span></span>
        <span class="fw-num fw-dim">${selCnt ? `已选 ${selCnt} · ` : ''}${availCnt} 项已就绪${lockCnt ? ` / ${lockCnt} 项待点亮` : ''}</span>
      </button>
      ${collapsed ? '' : `<div class="fw-stall-grid">${allItems.map((f) => {
        const isSel = (st.selectedFactors || []).includes(f.factor_id);
        const isOpen = !f.available && st.unlockFid === f.factor_id;
        const icTxt = f.available
          ? `底层因子：${f.cn_name}（近60日IC ${Number(f.ic_60d || 0) >= 0 ? '+' : ''}${Number(f.ic_60d || 0).toFixed(3)}）`
          : `点击查看【${f.ingredient_name}】点亮解锁步骤`;
        const badgeHtml = !f.available
          ? `<span class="fw-tag is-miss">${esc(f.unlock_guide?.badge || '🔒 待挂载')}</span>`
          : (f.freshness_id === 'hot'
            ? `<span class="fw-tag is-hot">${esc(f.freshness_label)}</span>`
            : `<span class="fw-fresh-txt${f.freshness_id === 'fresh' ? ' is-fresh' : ''}">${esc(f.freshness_label)}</span>`);
        return `<button type="button" class="fw-ing${isSel ? ' is-sel' : ''}${f.available ? '' : ` is-locked${isOpen ? ' is-open' : ''}`}" data-fw-fid="${esc(f.factor_id)}" title="${esc(icTxt)}" aria-pressed="${isSel}">
          <div class="fw-ing-top">
            <span class="fw-ing-name">${isSel ? '✓ ' : ''}${esc(f.ingredient_name)}</span>
            ${badgeHtml}
          </div>
          <div class="fw-ing-note">${esc(f.flavor_note)}${f.available ? '' : ` · 点此看解锁方法 ${isOpen ? '▴' : '▾'}`}</div>
        </button>`;
      }).join('')}</div>
      ${openLocked ? `<div class="fw-unlock-box">
        <div class="fw-dish-hd">
          <b style="color:var(--fg-strong)">🔓 【${esc(openLocked.ingredient_name)}】点亮解锁指引（底层：${esc(openLocked.cn_name)}）</b>
          <button type="button" class="fw-chip" data-fw-act="close-unlock">收起 ▴</button>
        </div>
        <div>缺失数据包 / 字段：<span class="fw-unlock-code">${esc(openLocked.unlock_guide?.artifact || openLocked.unavailable_reason || '')}</span></div>
        <div class="fw-dim">${esc(openLocked.unlock_guide?.summary || '')}</div>
        <div style="color:var(--fg-strong)"><b>解锁步骤：</b>${esc(openLocked.unlock_guide?.steps || '')}</div>
      </div>` : ''}`}
    </div>`;
  }).join('');

  return `<section class="fw-card">${guideBar}${gateStallHtml}${stallsHtml}</section>`;
}

function renderFpacksMaster(st) {
  const items = st.fpacks || [];
  const fmap = new Map(((st.catalog?.factors) || []).map((f) => { const it = resolveIngredient(f); return [it.factor_id, it.ingredient_name]; }));
  if (!items.length) {
    return `<section class="fw-card"><div class="fw-dim" style="padding:1.5rem;text-align:center">配方架还是空的。在「挑条件合成」筛出过关好配方后点「存入私房配方」就能归档到这里。</div></section>`;
  }
  return `<section class="fw-card">
    <div class="fw-ctrl-row"><b style="color:var(--fg-strong)">📖 私房配方架（.fpack 标准因子包 · 自动按当前时间防穿越过滤）</b></div>
    <div class="fw-list-grid">${items.map((p) => {
      const m = p.metrics || {}, sel = st.activePackId === p.pack_id;
      const ingNames = Object.keys(p.weights || {}).map((k) => fmap.get(k) || k).join(' + ');
      const exPct = (Number(m.ann_excess_return || 0) * 100).toFixed(1), nDays = m.valid_days ?? '—';
      const confPct = Math.round(Number(p.dsr || 0) * 100);
      const passOk = p.status_gate === 'PASS' && Number(m.valid_days ?? 0) >= 60 && Number(p.dsr || 0) >= 0.90;
      const pStyle = p.style_slice && p.style_slice !== 'all' ? (DEFAULT_STYLE_POOLS.find((s) => s.pool_id === p.style_slice)?.label || p.style_slice) : '';
      const pBase = p.base_strategy?.label || '';
      return `<article class="fw-pack-item${sel ? ' is-sel' : ''}" data-fw-pack="${esc(p.pack_id)}">
        <div class="fw-ctrl-row" style="justify-content:space-between">
          <b class="fw-num">${esc(p.pack_id)}</b>
          <div class="fw-ctrl-row">
            ${pBase ? `<span class="fw-tag is-fresh">🎯 ${esc(pBase)}</span>` : ''}
            ${pStyle ? `<span class="fw-tag is-fresh">${esc(pStyle)}</span>` : ''}
            <span class="fw-tag ${passOk ? 'is-hot' : 'is-warn'}">${passOk ? '🏆 招牌过关' : '🙂 试验存档'}</span>
          </div>
        </div>
        <div style="font-size:0.75rem;color:var(--fg-strong)"><b>条件：</b>${esc(ingNames || '自定义组合')}</div>
        <div class="fw-num" style="font-size:0.75rem">拿 ${p.horizon_days} 天 · 扣费年化 <b class="${Number(m.ann_excess_return || 0) >= 0 ? 'fw-up' : 'fw-down'}">${Number(m.ann_excess_return || 0) >= 0 ? '+' : ''}${exPct}%</b></div>
        <div class="fw-dim fw-num" style="font-size:0.6875rem">截止 ${esc(p.cutoff_date)} · 有效样本 N=${nDays}天 · 防过拟合置信 ${confPct}%</div>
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
    ${!cards.length ? `<div class="fw-dim" style="padding:1.25rem;text-align:center">还没有宠物试训记录。在「挑条件合成」筛出 ≤3 项条件的招牌好配方，即可点「送给宠物盲测」进考场验证。</div>` : `<div class="fw-list-grid">${cards.map((c) => {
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
          <thead><tr><th>盲测考场</th><th>试吃净收益</th><th>白水基线</th><th>试吃回撤</th><th>基线回撤</th></tr></thead>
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

export function bindWorkbenchEvents(card, toast, buildDefaultHypothesis) {
  card.host.addEventListener('contextmenu', (ev) => {
    const styleBtn = ev.target?.closest?.('[data-fw-style]');
    if (styleBtn) {
      ev.preventDefault();
      const pid = styleBtn.dataset.fwStyle || 'all';
      card.styleSlice = (card.styleSlice === pid && pid !== 'all') ? 'all' : pid;
      if (card.arenaResult) card.arenaDirty = true;
      toast(card.styleSlice === 'all' ? '已恢复全池模式' : `已切换股性池（点开始合成/比武生效）`);
      card._markDirty();
      return;
    }
    const gateBtn = ev.target?.closest?.('[data-fw-gate]');
    if (gateBtn) {
      ev.preventDefault();
      const allG = ((card.catalog?.market_gates) || DEFAULT_MARKET_GATES).map((g) => g.gate_id);
      const out = toggleGateSelection(card.selectedGates, allG, gateBtn.dataset.fwGate, 'right');
      card.selectedGates = out.next;
      toast(out.next.length ? '已单选该大盘总闸门（点「开始合成」生效）' : '已恢复全天候无闸门模式');
      card._markDirty();
    }
  });

  card.host.addEventListener('input', (ev) => {
    if (ev.target?.matches?.('[data-fw-hypo]')) { card.hypothesis = ev.target.value; card.hypothesisDirty = true; }
    else if (ev.target?.matches?.('[data-fw-arena-txt]')) { card.arenaCustomText = ev.target.value; card._markArenaDirty?.(false); }
    else if (ev.target?.matches?.('[data-fw-react-txt]')) { card.reactCustomText = ev.target.value; card.basketDirty = true; }
  });

  card.host.addEventListener('change', (ev) => {
    if (ev.target?.matches?.('[data-fw-base-sel]')) {
      card.baseStrategyId = ev.target.value || 'universe_default';
      card._markDirty();
    } else if (ev.target?.matches?.('[data-fw-pet-sel]')) {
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
    const modeBtn = t?.closest?.('[data-fw-mode]');
    if (modeBtn) { card.mode = modeBtn.dataset.fwMode; card._paint(); return; }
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
    const gateEl = t?.closest?.('[data-fw-gate]');
    if (gateEl) {
      const allG = ((card.catalog?.market_gates) || DEFAULT_MARKET_GATES).map((g) => g.gate_id);
      const out = toggleGateSelection(card.selectedGates, allG, gateEl.dataset.fwGate, 'left');
      if (out.overCap) { toast('大盘总闸门建议最多叠 3 道，叠太多全年没几天能出手'); return; }
      card.selectedGates = out.next;
      card._markDirty(); return;
    }
    const vBtn = t?.closest?.('[data-fw-viz]');
    if (vBtn) { card.vizTab = vBtn.dataset.fwViz; card._paint(); return; }
    const tierBtn = t?.closest?.('[data-fw-tier]');
    if (tierBtn) {
      const tid = tierBtn.dataset.fwTier;
      card.collapsedTiers.has(tid) ? card.collapsedTiers.delete(tid) : card.collapsedTiers.add(tid);
      card._paint(); return;
    }
    const styleEl = t?.closest?.('[data-fw-style]');
    if (styleEl) {
      const pid = styleEl.dataset.fwStyle || 'all';
      const pools = resolveStylePools(card.catalog, card.styleNorm);
      const spec = pools.find((p) => p.pool_id === pid);
      if (pid !== 'all' && (card.catalog?.style_ready === false || spec?.available === false)) {
        toast(card.catalog?.style_unlock_guide?.steps || '请先同步机构与分红股性库后再切换股性池');
        return;
      }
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
        if ((card.selectedFactors || []).length >= 5) { toast('篮子最多放 5 项选股条件，请先移出一项'); return; }
        card.selectedFactors = [...(card.selectedFactors || []), fid];
      }
      card.factorRoles = { ...(card.factorRoles || {}), [fid]: role };
      toast('✓ 已加入合成篮（点「⚗️ 测试策略×因子反应」刷新三列账单）');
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
        toast('篮子最多放 5 项选股条件，凑太多容易过拟合'); return;
      } else {
        card.selectedFactors = [...card.selectedFactors, fid];
        const defR = defaultFactorRole(fid, spec);
        if (defR !== 'score' && !card.factorRoles?.[fid]) card.factorRoles = { ...(card.factorRoles || {}), [fid]: defR };
      }
      card._markDirty(); return;
    }

    const packEl = t?.closest?.('[data-fw-pack]');
    if (packEl) {
      const pk = (card.fpacks || []).find((x) => x.pack_id === packEl.dataset.fwPack);
      if (pk) {
        if (card._cancelEval) card._cancelEval();
        card.activePackId = pk.pack_id; card.showNutrition = true; card.basketDirty = false;
        const pFactors = Object.keys(pk.weights || {}), nDays = Number(pk.metrics?.valid_days ?? 0);
        const dsrVal = Number(pk.dsr ?? pk.metrics?.dsr ?? 0);
        const passOk = pk.status_gate === 'PASS' && nDays >= 60 && dsrVal >= 0.90;
        card.cookResult = {
          asof: pk.cutoff_date, basket_factors: pFactors, basket_notes: [], matched_pets: [],
          recommended_dish_id: 'saved_pack',
          dishes: [{
            dish_id: 'saved_pack', title: `📖 已存配方 · ${pk.pack_id}`, subtitle: `T+1 拿 ${pk.horizon_days} 天`,
            pack_id: pk.pack_id, dish_factors: pFactors, factor_roles: pk.factor_roles || pk.metrics?.factor_roles || {},
            selected_gates: pk.selected_gates || pk.metrics?.selected_gates || [],
            style_slice: pk.style_slice || pk.metrics?.style_slice || 'all',
            style_norm: pk.style_norm || pk.metrics?.style_norm || 'size_neutral',
            horizon_days: pk.horizon_days,
            enabled_regimes: pk.enabled_regimes || [], enabled_regime_labels: pk.enabled_regimes || [],
            sample_days: nDays, grade: passOk ? 'SIGNATURE' : 'HOMESTYLE', status_gate: passOk ? 'PASS' : 'FAIL',
            badge_text: passOk ? '🏆 已存招牌配方' : '🙂 已存试验配方',
            guard_badge: `${passOk ? '✓' : '⚠️'} 有效样本 N=${nDays || '—'}天 · 防过拟合置信 ${Math.round(dsrVal * 100)}%`,
            guard_passed: passOk, story: '来自私房配方架的历史存档记录。',
            metrics: { ...(pk.metrics || {}), dsr: dsrVal }, pet_card_md: pk.pet_card_md || '', curves: null,
          }],
        };
        card.activeDishId = 'saved_pack'; card._paint();
      }
      return;
    }

    const appBtn = t?.closest?.('[data-fw-approve]');
    if (appBtn) {
      const cid = appBtn.dataset.fwApprove, pass = appBtn.dataset.fwPass === '1';
      try {
        await card.ctx.api.post(`/pet_cards/${encodeURIComponent(cid)}/approve`, { approved: pass });
        toast(pass ? `✓ 已批准 ${cid} 挂载实盘` : `已撤回 ${cid}`);
        await card._loadAll(false);
      } catch (err) { toast('审批失败：' + (err?.message || err)); }
      return;
    }

    const act = t?.closest?.('[data-fw-act]')?.dataset?.fwAct;
    if (!act) return;
    if (act === 'toggle-mainline') { card.mainlineOnly = !card.mainlineOnly; if (card.arenaResult) card.arenaDirty = true; card._markDirty(); }
    else if (act === 'close-unlock') { card.unlockFid = ''; card._paint(); }
    else if (act === 'toggle-nutrition') { card.showNutrition = !card.showNutrition; card._paint(); }
    else if (act === 'toggle-react-ortho') { card.showReactOrtho = !card.showReactOrtho; card._paint(); }
    else if (act === 'reset-base-strat') { card.baseStrategyId = 'universe_default'; card._markDirty(); }
    else if (act === 'clear-basket') { card.selectedFactors = []; card.selectedGates = []; card.factorRoles = {}; card._markDirty(); }
    else if (act === 'cook-now') { await card._runEval(); }
    else if (act === 'react-now') { await card._runReaction(); }
    else if (act === 'goto-arena') { const srcDiff = card.arenaSource !== 'basket'; card.mode = 'arena'; card.arenaSource = 'basket'; if (srcDiff && card._markArenaDirty) card._markArenaDirty(); else card._paint(); }
    else if (act === 'run-arena') { await card._runArena(); }
    else if (act === 'apply-arena-lock') { card._applyArenaLock(); }
    else if (act === 'preset-basket') {
      const availSet = new Set(((card.catalog?.factors) || []).filter((f) => f.available).map((f) => f.factor_id));
      const validPresets = CHEF_PRESETS.map((p) => ({ ...p, factors: p.factors.filter((id) => availSet.has(id)) })).filter((p) => p.factors.length > 0);
      if (!validPresets.length) return;
      card._presetIdx = ((card._presetIdx || 0) + 1) % validPresets.length;
      const pick = validPresets[card._presetIdx];
      card.selectedFactors = pick.factors; card.selectedGates = [...(pick.gates || [])]; card.factorRoles = {};
      card.hypothesisDirty = false;
      toast(`已装入推荐组合：${pick.label}（点「开始合成」开跑）`);
      card._markDirty();
    } else if (act === 'refresh-cube') {
      toast('正在同步最新 PIT 选股与大盘环境数据…');
      await card._loadAll(true);
      toast('✓ 数据已同步');
    } else if (act === 'pack-fpack') {
      const hasBase = Boolean(card.baseStrategyId && card.baseStrategyId !== 'universe_default');
      if (card.basketDirty) { toast(hasBase ? '条件已修改，请先点击「测试策略×因子反应」再存档' : '篮子条件已修改，请先点击「重新合成 3 套方案」再存档'); return; }
      if (hasBase) {
        const pv = card.reactionResult?.pack_preview;
        if (!pv || !pv.guard_passed) { toast('仅通过提纯正增益校验的策略×因子组合可封装保存'); return; }
        card.savingPack = true; card._paint();
        try {
          const out = await card.ctx.api.post('/fpacks', card._buildReactionSavePayload());
          toast(`✓ 已封装存入私房配方架 (${out.pack_id})`);
          await card._loadAll(false);
        } catch (err) { toast('存入配方失败：' + (err?.message || err)); }
        finally { card.savingPack = false; card._paint(); }
        return;
      }
      const dish = card._getActiveDish?.();
      if (!dish || !dish.guard_passed || dish.grade !== 'SIGNATURE') { toast('仅通过样本数与防过拟合校验的招牌配方可收录'); return; }
      card.savingPack = true; card._paint();
      try {
        const out = await card.ctx.api.post('/fpacks', card._buildDishPayload(dish));
        toast(`✓ 已将【${dish.title}】存入私房配方架 (${out.pack_id})`);
        await card._loadAll(false);
      } catch (err) { toast('存入配方失败：' + (err?.message || err)); }
      finally { card.savingPack = false; card._paint(); }
    } else if (act === 'send-dojo') {
      const hasBase = Boolean(card.baseStrategyId && card.baseStrategyId !== 'universe_default');
      if (card.basketDirty) { toast(hasBase ? '条件已修改，请先点击「测试策略×因子反应」再送试训' : '篮子条件已修改，请先点击「重新合成 3 套方案」再送试训'); return; }
      if (hasBase) {
        const pv = card.reactionResult?.pack_preview;
        if (!pv || !pv.guard_passed) { toast('仅通过提纯正增益校验的策略×因子组合可送入道场盲测'); return; }
        card.sendingDojo = true; card._paint();
        try {
          const out = await card.ctx.api.post('/pet_cards/propose', {
            ...card._buildReactionSavePayload(), owner_pet: card.ownerPet,
            hypothesis: (card.hypothesis || buildDefaultHypothesis(card)).trim(), trigger_source: 'post_dojo',
          });
          const stCard = out?.card?.status || '';
          toast(stCard === 'AWAITING_HUMAN_APPROVAL' ? `✓ ${card.ownerPet} 3场盲测全部过关，等主人拍板挂载！` : `盲测结果：${stCard}（${out?.card?.reject_reason || '见试训台'}）`);
          card.mode = 'pets';
          await card._loadAll(false);
        } catch (err) { toast('送去试训失败：' + (err?.message || err)); }
        finally { card.sendingDojo = false; card._paint(); }
        return;
      }
      const dish = card._getActiveDish?.();
      if (!dish || !dish.guard_passed || dish.grade !== 'SIGNATURE') { toast('仅招牌过关配方可送入宠物盲测考场'); return; }
      card.sendingDojo = true; card._paint();
      try {
        const out = await card.ctx.api.post('/pet_cards/propose', {
          ...card._buildDishPayload(dish), owner_pet: card.ownerPet,
          hypothesis: (card.hypothesis || buildDefaultHypothesis(card)).trim(), trigger_source: 'post_dojo',
        });
        const stCard = out?.card?.status || '';
        toast(stCard === 'AWAITING_HUMAN_APPROVAL' ? `✓ ${card.ownerPet} 3场盲测全部过关，等主人拍板挂载！` : `盲测结果：${stCard}（${out?.card?.reject_reason || '见试训台'}）`);
        card.mode = 'pets';
        await card._loadAll(false);
      } catch (err) { toast('送去试训失败：' + (err?.message || err)); }
      finally { card.sendingDojo = false; card._paint(); }
    }
  });
}
