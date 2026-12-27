// factor 工作台 V1.5 · 左栏 58%（因子菜市场四大摊位 + 看天开火胶囊 + 私房菜谱架 + 宠物试吃台 · <= 380 行）
import { CHEF_PRESETS, DEFAULT_STALLS, resolveIngredient } from './market_meta.js';

export const esc = (s) => String(s ?? '').replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');

export function toggleRegimeCapsule(enabledList, allRegimes, targetId, action = 'left') {
  const all = Array.isArray(allRegimes) && allRegimes.length ? allRegimes : [];
  const cur = new Set((enabledList || []).filter((x) => all.includes(x)));
  if (!all.includes(targetId)) return { next: [...cur], blockedLast: false };
  if (action === 'right') {
    if (cur.has(targetId)) {
      if (cur.size <= 1) return { next: [...cur], blockedLast: true };
      cur.delete(targetId);
    } else {
      cur.add(targetId);
    }
    return { next: all.filter((r) => cur.has(r)), blockedLast: false };
  }
  if (cur.size === 1 && cur.has(targetId)) return { next: [...all], blockedLast: false };
  return { next: [targetId], blockedLast: false };
}

export function renderTopbar(st) {
  const cat = st.catalog || {};
  const us = cat.universe_summary || {};
  const cnts = cat.counts || {};
  const modes = [
    { id: 'fast', label: '🧺 挑条件合成', cnt: st.selectedFactors.length || null, alert: false },
    { id: 'fpacks', label: '📖 私房配方架', cnt: st.fpacks ? st.fpacks.length : (cnts.fpacks ?? 0), alert: false },
    { id: 'pets', label: '🐾 宠物试训台', cnt: cnts.pending_approval ?? 0, alert: (cnts.pending_approval ?? 0) > 0 },
  ];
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
      <span class="fw-pill-info" title="默认 PIT 总市值 ≥ 40 亿元前复权可交易股票池">数据截止 <b>${esc(cat.asof || '—')}</b> · 股票池 <b>${us.active_on_asof ?? '—'}</b> 只</span>
      <button type="button" class="fw-btn" data-fw-act="refresh-cube" ${st.loadingCube ? 'disabled' : ''}>${st.loadingCube ? '同步中…' : '同步数据'}</button>
    </div>
  </header>`;
}

function renderMarketMaster(st) {
  const cat = st.catalog || {};
  const stalls = Array.isArray(cat.stalls) && cat.stalls.length ? cat.stalls : DEFAULT_STALLS;
  const factors = (cat.factors || []).map(resolveIngredient);
  const unavailCnt = factors.filter((f) => !f.available).length;
  const regimes = cat.regimes || [];
  const enabledSet = new Set(st.enabledRegimes);

  const fireHtml = `<div class="fw-ctrl-box">
    <div class="fw-ctrl-row">
      <span class="fw-ctrl-lbl">适用行情</span>
      ${regimes.map((r) => {
        const on = enabledSet.has(r.id);
        const curMark = cat.current_regime === r.id ? '● ' : '';
        return `<button type="button" class="fw-chip ${on ? 'is-reg' : 'is-muted'}" data-fw-reg="${esc(r.id)}" title="左键单看该行情/恢复全选；右键关闭或开启（至少留1种行情）">${curMark}${esc(r.label)} <span class="fw-num">(${r.days}天)</span></button>`;
      }).join('')}
      <button type="button" class="fw-chip${st.mainlineOnly ? ' is-on' : ''}" data-fw-act="toggle-mainline" title="只在当天热门主线前排板块里测试选股条件">仅主线板块 (${cat.universe_summary?.mainline_on_asof ?? 0})</button>
      ${unavailCnt > 0 ? `<button type="button" class="fw-chip${st.showUnavailable ? ' is-on' : ''}" data-fw-act="toggle-unavail" title="显示或隐藏尚未挂载离线数据包的条件项">${st.showUnavailable ? '隐藏' : '显示'}未挂载 (${unavailCnt})</button>` : ''}
    </div>
    <div class="fw-ctrl-row" style="justify-content:space-between;font-size:0.6875rem;color:var(--dim)">
      <span>像挑东西进篮子一样点选 1～3 项条件，右侧自动检查是否打架，并一次合成「短线 / 波段 / 挑天」3 套方案</span>
      <span>行情标签：左键单看 · 右键开关</span>
    </div>
  </div>`;

  const stallsHtml = stalls.map((sl) => {
    const allItems = factors.filter((f) => f.stall_id === sl.id);
    const items = st.showUnavailable ? allItems : allItems.filter((f) => f.available);
    if (!items.length) return '';
    const collapsed = st.collapsedTiers.has(sl.id);
    const selCnt = allItems.filter((f) => st.selectedFactors.includes(f.factor_id)).length;
    const availCnt = allItems.filter((f) => f.available).length;
    const iconPrefix = sl.icon ? `${esc(sl.icon)} ` : '';
    return `<div class="fw-stall">
      <button type="button" class="fw-stall-hd" data-fw-tier="${esc(sl.id)}">
        <span>${collapsed ? '▸' : '▾'} ${iconPrefix}${esc(sl.title)} <span class="fw-dim" style="font-weight:400">· ${esc(sl.hint)}</span></span>
        <span class="fw-num fw-dim">${selCnt ? `已选 ${selCnt} · ` : ''}${availCnt} 项可用</span>
      </button>
      ${collapsed ? '' : `<div class="fw-stall-grid">${items.map((f) => {
        const isSel = st.selectedFactors.includes(f.factor_id);
        const icTxt = f.available ? `底层因子：${f.cn_name}（近60日IC ${Number(f.ic_60d || 0) >= 0 ? '+' : ''}${Number(f.ic_60d || 0).toFixed(3)}）` : (f.unavailable_reason || '暂未挂载');
        const badgeHtml = !f.available
          ? `<span class="fw-tag is-miss">${esc(f.freshness_label)}</span>`
          : (f.freshness_id === 'hot'
            ? `<span class="fw-tag is-hot">${esc(f.freshness_label)}</span>`
            : `<span class="fw-fresh-txt${f.freshness_id === 'fresh' ? ' is-fresh' : ''}">${esc(f.freshness_label)}</span>`);
        return `<button type="button" class="fw-ing${isSel ? ' is-sel' : ''}${f.available ? '' : ' is-off'}" data-fw-fid="${esc(f.factor_id)}" title="${esc(icTxt)}" aria-pressed="${isSel}">
          <div class="fw-ing-top">
            <span class="fw-ing-name">${isSel ? '✓ ' : ''}${esc(f.ingredient_name)}</span>
            ${badgeHtml}
          </div>
          <div class="fw-ing-note">${esc(f.available ? f.flavor_note : '待挂载离线数据包（悬停查看详情）')}</div>
        </button>`;
      }).join('')}</div>`}
    </div>`;
  }).join('');

  return `<section class="fw-card">${fireHtml}${stallsHtml}</section>`;
}

function renderFpacksMaster(st) {
  const items = st.fpacks || [];
  const fmap = new Map(((st.catalog?.factors) || []).map((f) => {
    const it = resolveIngredient(f);
    return [it.factor_id, it.ingredient_name];
  }));
  if (!items.length) {
    return `<section class="fw-card"><div class="fw-dim" style="padding:1.5rem;text-align:center">配方架还是空的。在「挑条件合成」筛出过关好配方后点「存入私房配方」就能归档到这里。</div></section>`;
  }
  return `<section class="fw-card">
    <div class="fw-ctrl-row"><b style="color:var(--fg-strong)">📖 私房配方架（.fpack 标准因子包 · 自动按当前时间防穿越过滤）</b></div>
    <div class="fw-list-grid">${items.map((p) => {
      const m = p.metrics || {};
      const sel = st.activePackId === p.pack_id;
      const ingNames = Object.keys(p.weights || {}).map((k) => fmap.get(k) || k).join(' + ');
      const exPct = (Number(m.ann_excess_return || 0) * 100).toFixed(1);
      const nDays = m.valid_days ?? '—';
      const confPct = Math.round(Number(p.dsr || 0) * 100);
      const passOk = p.status_gate === 'PASS' && Number(m.valid_days ?? 0) >= 60 && Number(p.dsr || 0) >= 0.90;
      return `<article class="fw-pack-item${sel ? ' is-sel' : ''}" data-fw-pack="${esc(p.pack_id)}">
        <div class="fw-ctrl-row" style="justify-content:space-between">
          <b class="fw-num">${esc(p.pack_id)}</b>
          <span class="fw-tag ${passOk ? 'is-hot' : 'is-warn'}">${passOk ? '🏆 招牌过关' : '🙂 试验存档'}</span>
        </div>
        <div style="font-size:0.75rem;color:var(--fg-strong)"><b>条件：</b>${esc(ingNames || '自定义组合')}</div>
        <div class="fw-num" style="font-size:0.75rem">拿 ${p.horizon_days} 天 · 扣费年化 <b class="${Number(m.ann_excess_return || 0) >= 0 ? 'fw-up' : 'fw-down'}">${Number(m.ann_excess_return || 0) >= 0 ? '+' : ''}${exPct}%</b></div>
        <div class="fw-dim fw-num" style="font-size:0.6875rem">截止 ${esc(p.cutoff_date)} · 有效样本 N=${nDays}天 · 防过拟合置信 ${confPct}%</div>
      </article>`;
    }).join('')}</div>
  </section>`;
}

function renderPetsMaster(st) {
  const pets = st.catalog?.pets || [];
  const cards = st.petCards || [];
  const inReplay = !!st.catalog?.is_replay;
  const fmap = new Map(((st.catalog?.factors) || []).map((f) => {
    const it = resolveIngredient(f);
    return [it.factor_id, it.ingredient_name];
  }));
  return `<section class="fw-card">
    <div class="fw-ctrl-box">
      <div class="fw-ctrl-row"><b style="color:var(--fg-strong)">🐾 八席伴侣宠物试训台（每周限试 3 次 · 顺风/震荡/逆风 3 场盲测全胜后由主人拍板挂载）</b></div>
      <div class="fw-ctrl-row">${pets.map((p) => `<span class="fw-pill-info" title="${esc(p.style_title)}"><b>${esc(p.pet_name)}</b> 已挂载 ${p.active_equipped_count}/${p.max_equipped_cards} · 累计试训 ${p.cumulative_trials} 次</span>`).join('')}</div>
    </div>
    ${!cards.length ? `<div class="fw-dim" style="padding:1.25rem;text-align:center">还没有宠物试训记录。在「挑条件合成」筛出 ≤3 项条件的招牌好配方，即可点「送给宠物盲测」进考场验证。</div>` : `<div class="fw-list-grid">${cards.map((c) => {
      const pending = c.status === 'AWAITING_HUMAN_APPROVAL';
      const live = c.status === 'EQUIPPED_LIVE' || c.status === 'WATCH';
      const statusCn = {
        AWAITING_HUMAN_APPROVAL: '✓ 道场过关·等主人拍板',
        EQUIPPED_LIVE: '🏆 已挂载实盘',
        WATCH: '👀 效度回落·半仓观察',
        REJECTED_FAST: '💥 初筛未过门禁',
        DOJO_FAILED: '🥀 道场盲测落败',
        SUSPENDED: '🧊 已暂停卸载',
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
  if (st.mode === 'fpacks') return renderFpacksMaster(st);
  if (st.mode === 'pets') return renderPetsMaster(st);
  return renderMarketMaster(st);
}

export function bindWorkbenchEvents(card, toast, buildDefaultHypothesis) {
  card.host.addEventListener('contextmenu', (ev) => {
    const regBtn = ev.target?.closest?.('[data-fw-reg]');
    if (!regBtn || !card.catalog) return;
    ev.preventDefault();
    const all = (card.catalog.regimes || []).map((r) => r.id);
    const out = toggleRegimeCapsule(card.enabledRegimes, all, regBtn.dataset.fwReg, 'right');
    if (out.blockedLast) { toast('至少要保留 1 种适用行情'); return; }
    card.enabledRegimes = out.next;
    toast(`已调整适用行情（当前开启 ${out.next.length}/6 种行情）`);
    card._scheduleEval();
  });

  card.host.addEventListener('input', (ev) => {
    if (ev.target?.matches?.('[data-fw-hypo]')) { card.hypothesis = ev.target.value; card.hypothesisDirty = true; }
  });

  card.host.addEventListener('change', (ev) => {
    if (ev.target?.matches?.('[data-fw-pet-sel]')) {
      card.ownerPet = ev.target.value;
      const p = (card.catalog?.pets || []).find((x) => x.pet_name === card.ownerPet);
      if (p?.preferred_slot) card.equipSlot = p.preferred_slot;
      card._paint();
    } else if (ev.target?.matches?.('[data-fw-slot-sel]')) {
      card.equipSlot = ev.target.value;
      card._paint();
    }
  });

  card.host.addEventListener('click', async (ev) => {
    const t = ev.target;
    const modeBtn = t?.closest?.('[data-fw-mode]');
    if (modeBtn) { card.mode = modeBtn.dataset.fwMode; card._paint(); return; }
    const dishEl = t?.closest?.('[data-fw-dish]');
    if (dishEl) {
      card.activeDishId = dishEl.dataset.fwDish;
      if (!card.hypothesisDirty) card.hypothesis = buildDefaultHypothesis(card);
      card._paint(); return;
    }
    const rmBtn = t?.closest?.('[data-fw-rm]');
    if (rmBtn) {
      card.selectedFactors = card.selectedFactors.filter((x) => x !== rmBtn.dataset.fwRm);
      card._scheduleEval(); return;
    }
    const vBtn = t?.closest?.('[data-fw-viz]');
    if (vBtn) { card.vizTab = vBtn.dataset.fwViz; card._paint(); return; }
    const tierBtn = t?.closest?.('[data-fw-tier]');
    if (tierBtn) {
      const tid = tierBtn.dataset.fwTier;
      card.collapsedTiers.has(tid) ? card.collapsedTiers.delete(tid) : card.collapsedTiers.add(tid);
      card._paint(); return;
    }
    const regBtn = t?.closest?.('[data-fw-reg]');
    if (regBtn && card.catalog) {
      const all = (card.catalog.regimes || []).map((r) => r.id);
      card.enabledRegimes = toggleRegimeCapsule(card.enabledRegimes, all, regBtn.dataset.fwReg, 'left').next;
      card._scheduleEval(); return;
    }
    const ingEl = t?.closest?.('[data-fw-fid]');
    if (ingEl && card.catalog) {
      const fid = ingEl.dataset.fwFid;
      const spec = (card.catalog.factors || []).find((f) => f.factor_id === fid);
      if (!spec?.available) { toast(spec?.unavailable_reason || '该条件尚未挂载离线数据包'); return; }
      if (card.selectedFactors.includes(fid)) card.selectedFactors = card.selectedFactors.filter((x) => x !== fid);
      else if (card.selectedFactors.length >= 5) { toast('篮子最多放 5 项条件，凑太多容易过拟合'); return; }
      else card.selectedFactors = [...card.selectedFactors, fid];
      card._scheduleEval(); return;
    }
    const packEl = t?.closest?.('[data-fw-pack]');
    if (packEl) {
      const pk = (card.fpacks || []).find((x) => x.pack_id === packEl.dataset.fwPack);
      if (pk) {
        if (card._cancelEval) card._cancelEval();
        card.activePackId = pk.pack_id;
        card.showNutrition = true;
        const pFactors = Object.keys(pk.weights || {});
        const nDays = Number(pk.metrics?.valid_days ?? 0);
        const dsrVal = Number(pk.dsr ?? pk.metrics?.dsr ?? 0);
        const passOk = pk.status_gate === 'PASS' && nDays >= 60 && dsrVal >= 0.90;
        card.cookResult = {
          asof: pk.cutoff_date, basket_factors: pFactors, basket_notes: [], matched_pets: [],
          recommended_dish_id: 'saved_pack',
          dishes: [{
            dish_id: 'saved_pack', title: `📖 已存配方 · ${pk.pack_id}`, subtitle: `T+1 拿 ${pk.horizon_days} 天`,
            pack_id: pk.pack_id, dish_factors: pFactors, horizon_days: pk.horizon_days,
            enabled_regimes: pk.enabled_regimes || [], enabled_regime_labels: pk.enabled_regimes || [],
            sample_days: nDays,
            grade: passOk ? 'SIGNATURE' : 'HOMESTYLE', status_gate: passOk ? 'PASS' : 'FAIL',
            badge_text: passOk ? '🏆 已存招牌配方' : '🙂 已存试验配方',
            guard_badge: `${passOk ? '✓' : '⚠️'} 有效样本 N=${nDays || '—'}天 · 防过拟合置信 ${Math.round(dsrVal * 100)}%`,
            guard_passed: passOk, story: '来自私房配方架的历史存档记录。',
            metrics: { ...(pk.metrics || {}), dsr: dsrVal }, pet_card_md: pk.pet_card_md || '', curves: null,
          }],
        };
        card.activeDishId = 'saved_pack';
        card._paint();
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
    if (act === 'toggle-mainline') { card.mainlineOnly = !card.mainlineOnly; card._scheduleEval(); }
    else if (act === 'toggle-unavail') { card.showUnavailable = !card.showUnavailable; card._paint(); }
    else if (act === 'toggle-nutrition') { card.showNutrition = !card.showNutrition; card._paint(); }
    else if (act === 'clear-basket') { card.selectedFactors = []; card._scheduleEval(); }
    else if (act === 'cook-now') { await card._runEval(); }
    else if (act === 'preset-basket') {
      const availSet = new Set(((card.catalog?.factors) || []).filter((f) => f.available).map((f) => f.factor_id));
      const validPresets = CHEF_PRESETS.map((p) => ({ ...p, factors: p.factors.filter((id) => availSet.has(id)) })).filter((p) => p.factors.length > 0);
      if (!validPresets.length) return;
      card._presetIdx = ((card._presetIdx || 0) + 1) % validPresets.length;
      const pick = validPresets[card._presetIdx];
      card.selectedFactors = pick.factors;
      card.hypothesisDirty = false;
      toast(`已装入推荐组合：${pick.label}`);
      card._scheduleEval();
    } else if (act === 'refresh-cube') {
      toast('正在同步最新 PIT 选股数据…');
      await card._loadAll(true);
      toast('✓ 选股条件数据已更新');
    } else if (act === 'pack-fpack') {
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
      } catch (err) { toast('送去试吃失败：' + (err?.message || err)); }
      finally { card.sendingDojo = false; card._paint(); }
    }
  });
}
