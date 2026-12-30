// factor 工作台 V1.10 · 左货架四层估值风微舱（①股票范围 · ②选股起点 · ③开仓总闸门 ‖ ④离场与风控双子舱 · <= 230 行）
import {
  BUILTIN_PLAYBOOK_SHELF, DEFAULT_GATE_STALL, DEFAULT_MARKET_GATES,
  DEFAULT_STYLE_NORMS, resolveBaseStrategyLabel, resolveStylePools,
} from './market_meta.js';
import { renderExitDrawer, renderExitTwinCabin } from './exit_view.js';

export function renderStyleSliceBar(st, esc, showMainlineBtn = true) {
  const cat = st.catalog || {};
  const curSlice = st.styleSlice || 'all';
  const curNorm = st.styleNorm || 'size_neutral';
  const pools = resolveStylePools(cat, curNorm);
  const norms = (Array.isArray(cat.style_norms) && cat.style_norms.length ? cat.style_norms : DEFAULT_STYLE_NORMS)
    .map((n) => (n.id === 'size_neutral' ? { ...n, label: '同市值档' } : n));
  const normMuted = curSlice === 'all';

  return `<div class="fw-pool-row">
    <div class="fw-pool-strip">
      ${pools.map((p) => {
        const on = curSlice === p.pool_id;
        const locked = p.pool_id !== 'all' && (cat.style_ready === false || p.available === false);
        const cntTxt = p.active_on_asof != null && (p.pool_id === 'all' || !locked) ? String(p.active_on_asof) : '';
        return `<button type="button" class="fw-pool-cap${on ? ' is-on' : ''}${locked ? ' is-locked' : ''}" data-fw-style="${esc(p.pool_id)}" title="${esc(p.desc || '')}${p.pool_id !== 'all' ? '（右键切回全池）' : ''}" aria-pressed="${on}">
          <span>${locked ? '🔒 ' : ''}${esc(p.label)}</span>
          ${cntTxt ? `<span class="fw-pool-cnt">${esc(cntTxt)}</span>` : ''}
        </button>`;
      }).join('')}
    </div>
    <div class="fw-pool-strip">
      ${showMainlineBtn ? `<button type="button" class="fw-chip${st.mainlineOnly ? ' is-on' : ''}" data-fw-act="toggle-mainline" title="仅在当日主线前排板块内选股">仅主线板块 <span class="fw-num">${cat.universe_summary?.mainline_on_asof ?? 0}</span></button>` : ''}
      <div class="fw-norm-seg${normMuted ? ' is-muted' : ''}" title="${normMuted ? '选择具体股性池后可切换同市值档或原始重仓划分口径' : '切换机构持仓划分口径'}">
        ${norms.map((n) => `<button type="button" class="fw-norm-btn${curNorm === n.id ? ' is-on' : ''}" data-fw-snorm="${esc(n.id)}" title="${esc(n.desc || '')}">${esc(n.label)}</button>`).join('')}
      </div>
    </div>
  </div>`;
}

export function renderLeftTopShelves(st, esc) {
  const cat = st.catalog || {};
  const curBase = st.baseStrategyId || 'universe_default';
  const userStrats = Array.isArray(st.userStrategies) && st.userStrategies.length
    ? st.userStrategies
    : (Array.isArray(cat.user_strategies) ? cat.user_strategies : []);
  const savedPacks = userStrats.filter((s) => s.source_kind === 'saved_fpack');
  const activeBaseSpec = BUILTIN_PLAYBOOK_SHELF.find((p) => p.strategy_id === curBase)
    || userStrats.find((s) => s.strategy_id === curBase)
    || BUILTIN_PLAYBOOK_SHELF[0];
  const isSavedActive = curBase.startsWith('fpack:');
  const isPasteActive = curBase === 'ext:custom_paste';

  // 第 1 层：股票范围（股性池）微舱
  const shelf1Html = `<div class="fw-bento-cabin" data-fw-shelf="style-pool">
    <div class="fw-bento-hd">
      <div class="fw-bento-title"><span class="fw-bento-step">1</span><span>股票范围（股性池）</span></div>
      <span class="fw-bento-sub">限定在哪个风格池里选票与对标基准（默认全市场合格池，右键分池可回全池）</span>
    </div>
    ${renderStyleSliceBar(st, esc, true)}
  </div>`;

  // 第 2 层：选股起点（底盘战法）微舱
  const fpackMenuHtml = st.fpackMenuOpen ? `<div class="fw-pop-menu" role="menu" aria-label="选择已存档配方作为底盘">
    ${savedPacks.length ? savedPacks.map((sp) => {
      const on = curBase === sp.strategy_id;
      return `<button type="button" role="menuitem" class="fw-pop-item${on ? ' is-on' : ''}" data-fw-base-pick="${esc(sp.strategy_id)}">
        <span style="overflow:hidden;text-overflow:ellipsis;white-space:nowrap">${on ? '✓ ' : ''}${esc(sp.label.replace(/^已存(策略包|配方)\s*·\s*/, ''))}</span>
        <span class="fw-pb-htag">${sp.default_horizon || 10}日</span>
      </button>`;
    }).join('') : '<div class="fw-dim" style="padding:0.5rem;font-size:0.6875rem">暂无已存配方。合成过关后点「存入私房配方」即可在此二次叠加提纯。</div>'}
  </div>` : '';

  const shelf2Html = `<div class="fw-bento-cabin" data-fw-shelf="base-playbook">
    <div class="fw-bento-hd">
      <div style="display:flex;align-items:center;gap:0.5rem;min-width:0;overflow:hidden">
        <div class="fw-bento-title"><span class="fw-bento-step">2</span><span>选股起点（底盘战法）</span></div>
        <span class="fw-bento-sub" title="${esc(activeBaseSpec?.desc || '')}">${esc(activeBaseSpec?.desc || '选择自由合成或挂载一项因果选股战法做因子提纯')}</span>
      </div>
      <div class="fw-ctrl-row" style="flex-shrink:0">
        <div class="fw-pop-wrap">
          <button type="button" class="fw-chip${isSavedActive ? ' is-on' : ''}" data-fw-act="toggle-fpack-menu" aria-expanded="${Boolean(st.fpackMenuOpen)}">
            ${isSavedActive ? `✓ ${esc(resolveBaseStrategyLabel(curBase, userStrats))}` : `已存配方 (${savedPacks.length})`} ▾
          </button>
          ${fpackMenuHtml}
        </div>
        <button type="button" class="fw-chip${isPasteActive ? ' is-on' : ''}" data-fw-base-pick="ext:custom_paste" title="粘贴多日历史选股记录做无前视提纯，或粘贴单日名单做截面碰撞">
          ${isPasteActive ? '✓ 导入历史信号' : '导入历史信号'}
        </button>
      </div>
    </div>
    <div class="fw-pb-grid">
      ${BUILTIN_PLAYBOOK_SHELF.map((pb) => {
        const on = curBase === pb.strategy_id;
        return `<button type="button" class="fw-pb-cap${on ? ' is-on' : ''}" data-fw-base-pick="${esc(pb.strategy_id)}" title="${esc(pb.desc)}${pb.strategy_id !== 'universe_default' ? '（右键恢复全市场自由合成）' : ''}" aria-pressed="${on}">
          <span class="fw-pb-name">${on ? '✓ ' : ''}${esc(pb.label)}</span>
          <span class="fw-pb-htag">${esc(pb.htag)}</span>
        </button>`;
      }).join('')}
    </div>
    ${isPasteActive ? `<div style="display:flex;flex-direction:column;gap:0.25rem;padding-top:0.125rem">
      <textarea class="fw-ta" data-fw-react-txt placeholder="每行一条选股记录（例：2026-11-12 北方华创；输入交易日期 + 股票名称或代码，满 5 个历史交易日走提纯回测，单日名单走截面碰撞诊断）">${esc(st.reactCustomText || '')}</textarea>
    </div>` : ''}
  </div>`;

  // 第 3 层：大盘开仓总闸门（默认单行摘要条，展开为 5列×2行紧凑卡）
  const gateStall = cat.gate_stall || DEFAULT_GATE_STALL;
  const gates = Array.isArray(cat.market_gates) && cat.market_gates.length ? cat.market_gates : DEFAULT_MARKET_GATES;
  const gmap = new Map(gates.map((g) => [g.gate_id, g]));
  const selGates = st.selectedGates || [];
  const gateCollapsed = st.collapsedTiers.has(gateStall.id);

  const activeGateSummary = selGates.length
    ? selGates.map((gid) => {
      const g = gmap.get(gid);
      const liveOk = g?.active_on_asof;
      const stTxt = liveOk === true ? '今日放行' : (liveOk === false ? '今日锁仓' : '');
      return `<span class="fw-tag ${liveOk === false ? 'is-warn' : 'is-hot'}">🚦 ${esc(g?.name || gid)}${stTxt ? ` · ${stTxt}` : ''}</span>`;
    }).join('')
    : '<span class="fw-bento-sub">当前：全天候测试（不限开仓日）</span>';

  const gatesDrawerHtml = gateCollapsed ? '' : `<div class="fw-gate-drawer" data-fw-panel="gate-drawer">
    <div class="fw-gate-grid5">
      ${gates.map((g) => {
        const isSel = selGates.includes(g.gate_id);
        const daySpan = g.trigger_days != null ? `历史放行 ${g.trigger_days}/${g.total_days} 天` : '大盘择时总闸门';
        const liveTag = g.active_on_asof === true
          ? '<span class="fw-tag is-hot">今日放行</span>'
          : (g.active_on_asof === false ? '<span class="fw-tag">今日锁仓</span>' : '');
        return `<button type="button" class="fw-ing is-gate${isSel ? ' is-sel' : ''}" data-fw-gate="${esc(g.gate_id)}" title="${esc(g.note)}（${esc(daySpan)} · 右键单选）" aria-pressed="${isSel}">
          <div class="fw-ing-top">
            <span class="fw-ing-name">${isSel ? '✓ ' : ''}${esc(g.name)}</span>
            ${liveTag}
          </div>
          <div class="fw-ing-note">${esc(daySpan)} · ${esc(g.note)}</div>
        </button>`;
      }).join('')}
    </div>
  </div>`;

  const shelf3TwinHtml = `<div class="fw-bento-cabin is-sub-cabin" data-fw-shelf="market-gate">
    <div class="fw-bento-hd">
      <div class="fw-gate-sum">
        <div class="fw-bento-title"><span class="fw-bento-step">3</span><span>${esc(gateStall.title || '大盘开仓总闸门')}</span></div>
        ${activeGateSummary}
      </div>
      <button type="button" class="fw-chip${!gateCollapsed ? ' is-on' : ''}" data-fw-tier="${esc(gateStall.id)}" aria-expanded="${!gateCollapsed}">
        ${gateCollapsed ? `展开 ${gates.length} 道闸门` : '收起闸门'}
      </button>
    </div>
  </div>`;

  const twinRowHtml = `<div class="fw-twin-row">${shelf3TwinHtml}${renderExitTwinCabin(st, esc)}</div>`;
  return `<div class="fw-shelves-stack">${shelf1Html}${shelf2Html}${twinRowHtml}${gatesDrawerHtml}${renderExitDrawer(st, esc)}</div>`;
}
