// factor 工作台 V1 · 左栏 58%（单行顶栏 + 因子矩阵 + 情绪六态左键聚焦/右键熄灭 + 因子包仓 + 宠物待批）
export const TIER_META = [
  { id: 'A_NATIVE_STRUCTURAL', title: 'A层 · 面板原生结构因子（双线骨架 / 0AMV迁移 / 筹码活水线 / B1）' },
  { id: 'B_CLEAN_PV_5M', title: 'B层 · 纯净量价与五分钟微观结构因子' },
  { id: 'C_PIT_FUNDAMENTAL', title: 'C层 · 严格公告日 PIT 基本面因子（ann_date + 1d）' },
];

export const NEUT_OPTS = [
  { id: 'default', label: '按因子默认' },
  { id: 'ind_and_size', label: '行业+市值中性' },
  { id: 'size_only', label: '仅市值中性' },
  { id: 'none', label: '保留原值' },
];

export const COMBINE_OPTS = [
  { id: 'equal', label: '等权Z合成' },
  { id: 'rank_average', label: '横截面秩平均' },
  { id: 'icir_weighted', label: '隔离带ICIR加权' },
];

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
  if (cur.size === 1 && cur.has(targetId)) {
    return { next: [...all], blockedLast: false };
  }
  return { next: [targetId], blockedLast: false };
}

export function renderTopbar(st) {
  const cat = st.catalog || {};
  const us = cat.universe_summary || {};
  const cnts = cat.counts || {};
  const modes = [
    { id: 'fast', label: '本地快验', cnt: st.selectedFactors.length || null, alert: false },
    { id: 'fpacks', label: '因子包仓', cnt: st.fpacks ? st.fpacks.length : (cnts.fpacks ?? 0), alert: false },
    { id: 'pets', label: '宠物待批', cnt: cnts.pending_approval ?? 0, alert: (cnts.pending_approval ?? 0) > 0 },
  ];
  return `<header class="fw-topbar">
    <div class="fw-top-l">
      <h2 class="fw-brand">量化因子工作台</h2>
      <nav class="fw-modes" role="tablist" aria-label="因子工作台视图切换">
        ${modes.map((m) => `<button type="button" role="tab" aria-selected="${st.mode === m.id}" class="fw-mode-btn${st.mode === m.id ? ' is-on' : ''}" data-fw-mode="${m.id}">
          <span>${esc(m.label)}</span>
          ${m.cnt != null ? `<span class="fw-badge-cnt${m.alert ? ' is-alert' : ''}">${m.cnt}</span>` : ''}
        </button>`).join('')}
      </nav>
    </div>
    <div class="fw-top-r">
      ${cat.is_replay ? `<span class="fw-pill-info is-replay" title="时光机防剧透帷幕已启用：自动截断未来截面与未到期因子包">时光机回放态</span>` : ''}
      <span class="fw-pill-info" title="默认 PIT 总市值 ≥ 40 亿元前复权可交易股票池">PIT截止 <b>${esc(cat.asof || '—')}</b> · 活跃池 <b>${us.active_on_asof ?? '—'}</b> 只</span>
      <button type="button" class="fw-btn" data-fw-act="refresh-cube" ${st.loadingCube ? 'disabled' : ''}>${st.loadingCube ? '构建中…' : '刷新张量缓存'}</button>
    </div>
  </header>`;
}

function renderFastMaster(st) {
  const cat = st.catalog || {};
  const factors = cat.factors || [];
  const regimes = cat.regimes || [];
  const maxAbsIc = Math.max(0.04, ...factors.map((f) => Math.abs(Number(f.ic_60d) || 0)));
  const conflictId = st.evalResult?.redundancy?.conflict_factor || '';
  const enabledSet = new Set(st.enabledRegimes);

  const controlsHtml = `<div class="fw-ctrl-box">
    <div class="fw-ctrl-row">
      <span class="fw-ctrl-lbl">持仓周期</span>
      ${[5, 10, 20].map((h) => `<button type="button" class="fw-chip${st.horizonDays === h ? ' is-on' : ''}" data-fw-h="${h}">T+1持${h}日</button>`).join('')}
      <button type="button" class="fw-chip${st.mainlineOnly ? ' is-on' : ''}" data-fw-act="toggle-mainline" title="仅在当日 0AMV 主线雷达前 20% 强势板块内选股">仅主线板块子池 (${cat.universe_summary?.mainline_on_asof ?? 0})</button>
    </div>
    <div class="fw-ctrl-row">
      <span class="fw-ctrl-lbl">截面卫生</span>
      ${NEUT_OPTS.map((n) => `<button type="button" class="fw-chip${st.neutralizeMode === n.id ? ' is-on' : ''}" data-fw-neut="${n.id}">${esc(n.label)}</button>`).join('')}
      <span class="fw-ctrl-lbl" style="margin-left:0.375rem">多因子合成</span>
      ${COMBINE_OPTS.map((c) => `<button type="button" class="fw-chip${st.combineMode === c.id ? ' is-on' : ''}" data-fw-comb="${c.id}">${esc(c.label)}</button>`).join('')}
    </div>
    <div class="fw-ctrl-row">
      <span class="fw-ctrl-lbl">情绪六态</span>
      ${regimes.map((r) => {
        const on = enabledSet.has(r.id);
        const curMark = cat.current_regime === r.id ? '● ' : '';
        return `<button type="button" class="fw-chip ${on ? 'is-reg' : 'is-muted'}" data-fw-reg="${esc(r.id)}" title="左键单击聚焦/全开；右键单击熄灭或点亮该情绪状态（至少保留1态）">${curMark}${esc(r.label)} <span class="fw-num">(${r.days})</span></button>`;
      }).join('')}
      <span class="fw-reg-hint">左键聚焦 · 右键熄灭/点亮</span>
    </div>
  </div>`;

  const tiersHtml = TIER_META.map((tm) => {
    const rows = factors.filter((f) => f.tier === tm.id);
    const collapsed = st.collapsedTiers.has(tm.id);
    const selCnt = rows.filter((f) => st.selectedFactors.includes(f.factor_id)).length;
    const availCnt = rows.filter((f) => f.available).length;
    return `<div class="fw-tier">
      <button type="button" class="fw-tier-hd" data-fw-tier="${tm.id}">
        <span>${collapsed ? '▸' : '▾'} ${esc(tm.title)}</span>
        <span class="fw-num fw-dim">已选 ${selCnt} · 可用 ${availCnt}/${rows.length}</span>
      </button>
      ${collapsed ? '' : `<div class="fw-tbl-wrap"><table class="fw-tbl">
        <thead><tr>
          <th style="width:2.1rem">选</th>
          <th style="width:10.5rem">因子名称</th>
          <th style="width:6.2rem">簇 / 默认中性</th>
          <th class="is-r" style="width:6.4rem">近60日RankIC</th>
          <th class="is-r" style="width:4.5rem">年化ICIR</th>
          <th>口径与正交审计</th>
        </tr></thead>
        <tbody>${rows.map((f) => {
          const isSel = st.selectedFactors.includes(f.factor_id);
          const ic = Number(f.ic_60d) || 0;
          const barW = Math.min(100, Math.round((Math.abs(ic) / maxAbsIc) * 100));
          const barCls = ic >= 0 ? 'fw-ic-pos' : 'fw-ic-neg';
          const isConflict = conflictId && conflictId === f.factor_id;
          const neutShort = { none: '原值', size_only: '市值', ind_and_size: '行业+市值' }[f.default_neutralize] || f.default_neutralize;
          return `<tr class="fw-row${isSel ? ' is-sel' : ''}${f.available ? '' : ' is-off'}" data-fw-fid="${esc(f.factor_id)}" title="${esc(f.available ? f.description : (f.unavailable_reason || '暂不可用'))}">
            <td><input type="checkbox" tabindex="-1" ${isSel ? 'checked' : ''} ${f.available ? '' : 'disabled'} aria-label="选择因子 ${esc(f.cn_name)}"/></td>
            <td><b>${esc(f.cn_name)}</b></td>
            <td><span class="fw-tag">${esc(neutShort)}</span></td>
            <td class="is-r fw-num fw-ic-cell ${f.available ? barCls : ''}" style="--fw-bar-w:${f.available ? barW : 0}%">
              <span class="${ic > 0.005 ? 'fw-up' : (ic < -0.005 ? 'fw-down' : 'fw-dim')}">${f.available ? (ic >= 0 ? '+' : '') + ic.toFixed(4) : '—'}</span>
            </td>
            <td class="is-r fw-num">${f.available ? ((f.icir_60d >= 0 ? '+' : '') + Number(f.icir_60d || 0).toFixed(2)) : '—'}</td>
            <td>
              ${!f.available ? `<span class="fw-tag is-miss">${esc(f.unavailable_reason || '待挂载离线源')}</span>` : (isConflict ? `<span class="fw-tag is-warn">共线冲突 ≥0.70</span> ` : '') + `<span class="fw-dim">${esc(f.description)}</span>`}
            </td>
          </tr>`;
        }).join('')}</tbody>
      </table></div>`}
    </div>`;
  }).join('');

  return `<section class="fw-card">${controlsHtml}${tiersHtml}</section>`;
}

function renderFpacksMaster(st) {
  const items = st.fpacks || [];
  if (!items.length) {
    return `<section class="fw-card"><div class="fw-dim" style="padding:1.5rem;text-align:center">当前 PIT 水位下暂无已签发的 <code>.fpack</code> 标准因子包。请在「本地快验」勾选 1–5 个因子并点击右侧「封装 .fpack 包」。</div></section>`;
  }
  return `<section class="fw-card">
    <div class="fw-ctrl-row"><b style="color:var(--fg-strong)">标准因子战术包仓（.fpack · 自动按当前 PIT 截止日防穿越过滤）</b></div>
    <div class="fw-list-grid">${items.map((p) => {
      const m = p.metrics || {};
      const sel = st.activePackId === p.pack_id;
      const fStr = Object.entries(p.weights || {}).map(([k, w]) => `${Number(w) >= 0 ? '+' : ''}${Number(w).toFixed(2)}*${k}`).join(' ');
      return `<article class="fw-pack-item${sel ? ' is-sel' : ''}" data-fw-pack="${esc(p.pack_id)}">
        <div class="fw-ctrl-row" style="justify-content:space-between">
          <b class="fw-num">${esc(p.pack_id)}</b>
          <span class="fw-tag${p.status_gate === 'PASS' ? '' : ' is-warn'}">${esc(p.status_gate)}</span>
        </div>
        <div class="fw-dim" style="font-size:0.6875rem">截止 ${esc(p.cutoff_date)} · T+1持${p.horizon_days}日 · DSR ${Number(p.dsr || 0).toFixed(3)}</div>
        <div class="fw-num" style="font-size:0.75rem">RankIC <b>${Number(m.ic_mean || 0).toFixed(4)}</b> · Top超额 <b class="${Number(m.ann_excess_return || 0) >= 0 ? 'fw-up' : 'fw-down'}">${(Number(m.ann_excess_return || 0) * 100).toFixed(2)}%</b></div>
        <div class="fw-dim" style="font-size:0.6875rem;overflow:hidden;text-overflow:ellipsis;white-space:nowrap">${esc(fStr)}</div>
      </article>`;
    }).join('')}</div>
  </section>`;
}

function renderPetsMaster(st) {
  const pets = st.catalog?.pets || [];
  const cards = st.petCards || [];
  const inReplay = !!st.catalog?.is_replay;
  return `<section class="fw-card">
    <div class="fw-ctrl-box">
      <div class="fw-ctrl-row"><b style="color:var(--fg-strong)">八席伴侣宠物战术进化台账（每周限额 3 次 · 3 场盲测道场胜出后由主人一键批准上实盘）</b></div>
      <div class="fw-ctrl-row">${pets.map((p) => `<span class="fw-pill-info" title="${esc(p.style_title)}"><b>${esc(p.pet_name)}</b> 实盘 ${p.active_equipped_count}/${p.max_equipped_cards} · 试错 N=${p.cumulative_trials}</span>`).join('')}</div>
    </div>
    ${!cards.length ? `<div class="fw-dim" style="padding:1.25rem;text-align:center">暂无宠物战术基因卡提案。在「本地快验」选定 ≤3 个亲和因子后可点击「送入盲测道场」发起毕业考。</div>` : `<div class="fw-list-grid">${cards.map((c) => {
      const pending = c.status === 'AWAITING_HUMAN_APPROVAL';
      const live = c.status === 'EQUIPPED_LIVE' || c.status === 'WATCH';
      return `<article class="fw-pack-item" data-fw-card="${esc(c.card_id)}">
        <div class="fw-ctrl-row" style="justify-content:space-between">
          <b>${esc(c.owner_pet)} · <span class="fw-num">${esc(c.card_id)}</span></b>
          <span class="fw-tag${pending || live ? '' : ' is-warn'}">${esc(c.status)}${c.status === 'WATCH' ? ' (0.5x)' : ''}</span>
        </div>
        <div style="font-size:0.75rem;color:var(--fg-strong)">${esc(c.hypothesis)}</div>
        <div class="fw-dim fw-num" style="font-size:0.6875rem">槽位 ${esc(c.slot)} · 因子 [${esc((c.factors || []).join(', '))}] · IC=${Number(c.val_ic_mean || 0).toFixed(4)} · DSR=${Number(c.val_dsr || 0).toFixed(3)}</div>
        ${(c.dojo_records && c.dojo_records.length) ? `<table class="fw-dojo-tbl">
          <thead><tr><th>盲测战役</th><th>装备净期望</th><th>基线净期望</th><th>装备回撤</th><th>基线回撤</th></tr></thead>
          <tbody>${c.dojo_records.map((r) => `<tr>
            <td>${esc(r.campaign_id)}</td>
            <td class="${r.equipped_net_exp_bps >= r.baseline_net_exp_bps ? 'fw-up' : 'fw-down'}">${Number(r.equipped_net_exp_bps).toFixed(1)}bp</td>
            <td>${Number(r.baseline_net_exp_bps).toFixed(1)}bp</td>
            <td>${(Number(r.equipped_max_dd) * 100).toFixed(1)}%</td>
            <td>${(Number(r.baseline_max_dd) * 100).toFixed(1)}%</td>
          </tr>`).join('')}</tbody>
        </table>` : ''}
        ${c.reject_reason ? `<div class="fw-warn" style="font-size:0.6875rem">原因：${esc(c.reject_reason)}</div>` : ''}
        ${pending ? `<div class="fw-ctrl-row" style="margin-top:0.25rem">
          <button type="button" class="fw-btn is-ok" data-fw-approve="${esc(c.card_id)}" data-fw-pass="1" ${inReplay ? 'disabled' : ''}>批准挂载实盘</button>
          <button type="button" class="fw-btn" data-fw-approve="${esc(c.card_id)}" data-fw-pass="0" ${inReplay ? 'disabled' : ''}>驳回</button>
        </div>` : ''}
      </article>`;
    }).join('')}</div>`}
  </section>`;
}

export function renderMasterPane(st) {
  if (st.mode === 'fpacks') return renderFpacksMaster(st);
  if (st.mode === 'pets') return renderPetsMaster(st);
  return renderFastMaster(st);
}

export function bindWorkbenchEvents(card, toast, buildDefaultHypothesis) {
  card.host.addEventListener('contextmenu', (ev) => {
    const regBtn = ev.target?.closest?.('[data-fw-reg]');
    if (!regBtn || !card.catalog) return;
    ev.preventDefault();
    const all = (card.catalog.regimes || []).map((r) => r.id);
    const out = toggleRegimeCapsule(card.enabledRegimes, all, regBtn.dataset.fwReg, 'right');
    if (out.blockedLast) { toast('至少需要保留 1 个点亮的情绪状态'); return; }
    card.enabledRegimes = out.next;
    toast(`已更新情绪闸门（当前点亮 ${out.next.length}/6 态）`);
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
      card._scheduleEval();
    } else if (ev.target?.matches?.('[data-fw-slot-sel]')) {
      card.equipSlot = ev.target.value;
      card._scheduleEval();
    }
  });

  card.host.addEventListener('click', async (ev) => {
    const t = ev.target;
    const modeBtn = t?.closest?.('[data-fw-mode]');
    if (modeBtn) { card.mode = modeBtn.dataset.fwMode; card._paint(); return; }
    const hBtn = t?.closest?.('[data-fw-h]');
    if (hBtn) { card.horizonDays = Number(hBtn.dataset.fwH); card._scheduleEval(); return; }
    const nBtn = t?.closest?.('[data-fw-neut]');
    if (nBtn) { card.neutralizeMode = nBtn.dataset.fwNeut; card._scheduleEval(); return; }
    const cBtn = t?.closest?.('[data-fw-comb]');
    if (cBtn) { card.combineMode = cBtn.dataset.fwComb; card._scheduleEval(); return; }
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
    const row = t?.closest?.('[data-fw-fid]');
    if (row && card.catalog) {
      const fid = row.dataset.fwFid;
      const spec = (card.catalog.factors || []).find((f) => f.factor_id === fid);
      if (!spec?.available) { toast(spec?.unavailable_reason || '该因子暂缺离线数据源'); return; }
      if (card.selectedFactors.includes(fid)) card.selectedFactors = card.selectedFactors.filter((x) => x !== fid);
      else if (card.selectedFactors.length >= 5) { toast('单次合成最多勾选 5 个因子'); return; }
      else card.selectedFactors = [...card.selectedFactors, fid];
      card._scheduleEval(); return;
    }
    const packEl = t?.closest?.('[data-fw-pack]');
    if (packEl) {
      const pk = (card.fpacks || []).find((x) => x.pack_id === packEl.dataset.fwPack);
      if (pk) {
        if (card._cancelEval) card._cancelEval();
        card.activePackId = pk.pack_id;
        card.evalResult = { pack_id: pk.pack_id, asof: pk.cutoff_date, status_gate: pk.status_gate, metrics: pk.metrics, pet_card_md: pk.pet_card_md, enabled_regimes: pk.enabled_regimes };
        card._paint();
      }
      return;
    }
    const appBtn = t?.closest?.('[data-fw-approve]');
    if (appBtn) {
      const cid = appBtn.dataset.fwApprove, pass = appBtn.dataset.fwPass === '1';
      try {
        await card.ctx.api.post(`/pet_cards/${encodeURIComponent(cid)}/approve`, { approved: pass });
        toast(pass ? `✓ 已批准 ${cid} 挂载实盘` : `已驳回 ${cid} 实盘挂载`);
        await card._loadAll(false);
      } catch (err) { toast('审批失败：' + (err?.message || err)); }
      return;
    }
    const act = t?.closest?.('[data-fw-act]')?.dataset?.fwAct;
    if (!act) return;
    if (act === 'toggle-mainline') { card.mainlineOnly = !card.mainlineOnly; card._scheduleEval(); }
    else if (act === 'refresh-cube') { toast('正在重建 PIT 因子张量缓存…'); await card._loadAll(true); toast('✓ 因子张量缓存已更新'); }
    else if (act === 'pack-fpack') {
      card.savingPack = true; card._paint();
      try {
        const out = await card.ctx.api.post('/fpacks', card._buildReqPayload());
        toast(`✓ 已签发标准因子包 ${out.pack_id}`);
        await card._loadAll(false);
      } catch (err) { toast('签发失败：' + (err?.message || err)); }
      finally { card.savingPack = false; card._paint(); }
    } else if (act === 'send-dojo') {
      card.sendingDojo = true; card._paint();
      try {
        const out = await card.ctx.api.post('/pet_cards/propose', {
          ...card._buildReqPayload(), owner_pet: card.ownerPet,
          hypothesis: (card.hypothesis || buildDefaultHypothesis(card)).trim(), trigger_source: 'post_dojo',
        });
        const stCard = out?.card?.status || '';
        toast(stCard === 'AWAITING_HUMAN_APPROVAL' ? `✓ ${card.ownerPet} 3场盲测毕业过关，等待主人批准上实盘！` : `盲测考核结果：${stCard}（${out?.card?.reject_reason || '见台账'}）`);
        card.mode = 'pets';
        await card._loadAll(false);
      } catch (err) { toast('道场提交失败：' + (err?.message || err)); }
      finally { card.sendingDojo = false; card._paint(); }
    }
  });
}
