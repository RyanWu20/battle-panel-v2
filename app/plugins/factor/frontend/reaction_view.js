// factor 工作台 V1.8 · 底盘选股策略选择器与「策略×因子化学反应」双模式结果视图（<= 380 行）
import { DEFAULT_STYLE_POOLS, ROLE_META } from './market_meta.js';

const SOURCE_GROUP_LABELS = [
  ['panel_selection', '① 面板「选股」战法与槽位策略'],
  ['saved_fpack', '② 已存档因子策略包 (.fpack)'],
  ['watchlist_group', '③ 自选 / 同花顺同步选股分组'],
  ['external_paste', '④ 外部选股记录粘贴/导入'],
];

function fmtSigned(v, digits = 2, suffix = '%') {
  const n = Number(v) || 0;
  return `${n >= 0 ? '+' : ''}${n.toFixed(digits)}${suffix}`;
}

function buildLinePts(series, minV, maxV, w, h, px, py) {
  const n = (series || []).length;
  if (n < 2) return '';
  const span = Math.max(1e-6, maxV - minV);
  return series.map((raw, i) => {
    const x = px + ((w - px * 2) * i) / (n - 1);
    const v = isFinite(Number(raw)) ? Number(raw) : 1;
    const y = py + (h - py * 2) * (1 - (v - minV) / span);
    return `${x.toFixed(1)},${y.toFixed(1)}`;
  }).join(' ');
}

function renderReactionSvg(curves, esc) {
  const bNav = curves?.baseline_nav || [], kNav = curves?.kept_nav || [], dNav = curves?.dropped_nav || [];
  if (bNav.length < 2 || kNav.length < 2) return '';
  const all = [...bNav, ...kNav, ...dNav, 1.0].filter((v) => isFinite(Number(v)));
  const minV = Math.min(...all) * 0.992, maxV = Math.max(...all) * 1.008;
  const w = 460, h = 138, px = 14, py = 12;
  const y1 = py + (h - py * 2) * (1 - (1.0 - minV) / Math.max(1e-6, maxV - minV));
  const dates = curves?.dates || [];
  return `<svg class="fw-svg" style="height:8.625rem" viewBox="0 0 ${w} ${h}" role="img" aria-label="1x 20槽逐日盯市提纯对照净值曲线">
    <line x1="${px}" y1="${y1.toFixed(1)}" x2="${w - px}" y2="${y1.toFixed(1)}" stroke="var(--line)" stroke-dasharray="4 3" stroke-width="1"/>
    <polyline fill="none" stroke="var(--down-solid)" stroke-width="1.3" opacity="0.82" points="${buildLinePts(dNav, minV, maxV, w, h, px, py)}"/>
    <polyline fill="none" stroke="var(--chart-ref)" stroke-width="1.55" stroke-dasharray="4 2" points="${buildLinePts(bNav, minV, maxV, w, h, px, py)}"/>
    <polyline fill="none" stroke="var(--up-solid)" stroke-width="2.15" points="${buildLinePts(kNav, minV, maxV, w, h, px, py)}"/>
    <text x="${px}" y="${h - 2}" fill="var(--dim)" font-size="11">${esc(dates[0] || '')}</text>
    <text x="${w - px}" y="${h - 2}" fill="var(--dim)" font-size="11" text-anchor="end">${esc(dates[dates.length - 1] || '')}</text>
  </svg>
  <div class="fw-ctrl-row" style="justify-content:space-between;font-size:0.6875rem">
    <span class="fw-dim">红实线:②提纯保留组 · 灰虚线:①原策略裸跑 · 绿线:③被拦弃选组（1x 20槽逐日盯市）</span>
  </div>`;
}

export function renderBaseStrategyBar(st, esc) {
  const list = Array.isArray(st.userStrategies) && st.userStrategies.length
    ? st.userStrategies
    : (Array.isArray(st.catalog?.user_strategies) ? st.catalog.user_strategies : []);
  const curId = st.baseStrategyId || 'universe_default';
  const isMounted = Boolean(curId && curId !== 'universe_default');
  const curSpec = list.find((x) => x.strategy_id === curId) || null;

  const optGroupsHtml = SOURCE_GROUP_LABELS.map(([sk, gTitle]) => {
    const sub = list.filter((x) => x.source_kind === sk);
    if (!sub.length) return '';
    return `<optgroup label="${esc(gTitle)}">${sub.map((x) => `<option value="${esc(x.strategy_id)}" ${x.strategy_id === curId ? 'selected' : ''}>${esc(x.label)}</option>`).join('')}</optgroup>`;
  }).join('');

  return `<div class="fw-blayer fw-base-bar${isMounted ? ' is-mounted' : ''}">
    <div class="fw-ctrl-row" style="justify-content:space-between">
      <span class="fw-base-lbl">🎯 底盘策略</span>
      ${isMounted ? `<button type="button" class="fw-chip" data-fw-act="reset-base-strat" title="卸下底盘策略，恢复全市场自由选股合成模式">恢复全市场默认 ×</button>` : '<span class="fw-dim" style="font-size:0.6875rem">挂载您的选股策略测试因子提纯反应</span>'}
    </div>
    <div class="fw-form-row">
      <select class="fw-sel" style="flex:1 1 16rem;min-width:0" data-fw-base-sel aria-label="选择底盘选股策略">
        <option value="universe_default" ${!isMounted ? 'selected' : ''}>全市场自由选股 (默认 · 合成3套方案)</option>
        ${optGroupsHtml}
      </select>
    </div>
    ${curSpec?.desc ? `<div class="fw-dim" style="font-size:0.6875rem">${esc(curSpec.desc)}</div>` : ''}
    ${curId === 'ext:custom_paste' ? `<div style="display:flex;flex-direction:column;gap:0.3125rem">
      <textarea class="fw-ta" data-fw-react-txt placeholder="支持多日选股单（如：2026-11-12 002371.SZ 或 2026-11-12 北方华创，≥5个交易日走PIT历史提纯回测）或今日静态股池名单（自动走零后视镜截面碰撞）">${esc(st.reactCustomText || '')}</textarea>
    </div>` : ''}
  </div>`;
}

function renderSnapshotReaction(rx, esc) {
  const dist = rx.style_distribution || [];
  const hits = rx.hit_capsules || [], missed = rx.missed_capsules || [], warns = rx.warning_capsules || [];
  const gates = rx.gate_status || [];
  return `<div class="fw-dish-list">
    <div class="fw-ctrl-row" style="justify-content:space-between">
      <b style="color:var(--fg-strong)">🔬 单日静态池 · 零后视镜体质×因子碰撞透视（耗时 ${rx.elapsed_ms ?? '—'}ms）</b>
      <span class="fw-tag is-fresh">截止 ${esc(rx.asof || '')} · 共 ${rx.total_stocks || 0} 只</span>
    </div>
    <div class="fw-note is-warn">🛡️ ${esc(rx.anti_hindsight_note || '')}</div>
    ${gates.length ? `<div class="fw-ctrl-row">${gates.map((g) => `<span class="fw-tag ${g.active_on_asof ? 'is-hot' : 'is-warn'}">🚦 ${esc(g.name)}：${g.active_on_asof ? '今日放行' : '今日锁仓'}</span>`).join('')}</div>` : ''}
    <div class="fw-viz-box">
      <b style="font-size:0.75rem;color:var(--fg-strong)">📊 四大股性生态池分布</b>
      <div class="fw-ctrl-row">${dist.map((d) => `<span class="fw-pill-info"><b>${esc(d.label)}</b> ${d.count}只 (${Number(d.share_pct || 0).toFixed(0)}%)</span>`).join('')}</div>
    </div>
    ${warns.length ? `<div class="fw-viz-box fw-warn-box">
      <b class="fw-down" style="font-size:0.75rem">⚠️ 触发空间破轨 / 高毒性排雷重点警示票（${warns.length} 只）</b>
      <div class="fw-cap-list">${warns.map((w) => `<div class="fw-cap-row is-bad">
        <span class="fw-cap-pill is-bad">${esc(w.capsule)}</span>
        <span class="fw-tag">${esc(w.style_label)}</span>
        <span class="fw-down" style="font-size:0.6875rem">${esc(w.warning_text)}</span>
      </div>`).join('')}</div>
    </div>` : ''}
    <div class="fw-viz-box">
      <b class="fw-up" style="font-size:0.75rem">✓ 命中当前因子保留清单（${hits.length} / ${rx.total_stocks} 只）</b>
      ${hits.length ? `<div class="fw-cap-list">${hits.map((h) => `<div class="fw-cap-row">
        <span class="fw-cap-pill is-ok">${esc(h.capsule)}</span>
        <span class="fw-tag is-fresh">${esc(h.style_label)} · ${esc(h.spatial_group)}</span>
        <span class="fw-dim fw-num" style="font-size:0.6875rem">${esc(h.factor_summary)}</span>
      </div>`).join('')}</div>` : '<div class="fw-dim" style="font-size:0.75rem">当前因子门槛下暂无保留标的。</div>'}
    </div>
    ${missed.length ? `<div class="fw-viz-box">
      <b style="font-size:0.75rem;color:var(--dim)">✕ 被当前因子拦下清单（${missed.length} 只）</b>
      <div class="fw-cap-list">${missed.map((m) => `<div class="fw-cap-row">
        <span class="fw-cap-pill">${esc(m.capsule)}</span>
        <span class="fw-warn" style="font-size:0.6875rem">${esc(m.miss_reason)}</span>
      </div>`).join('')}</div>
    </div>` : ''}
  </div>`;
}

export function renderReactionResultPane(st, fmap, pets, inReplay, slotLabels, buildDefaultHypothesis, esc) {
  const rx = st.reactionResult;
  if (!rx) {
    return `<div class="fw-dim" style="padding:1.25rem 0.75rem;text-align:center">
      已挂载底盘选股策略！点上方<b>「⚗️ 测试策略×因子反应」</b>即可运行无前视三列提纯回测与全货架单因子化学反应扫描（切换策略或增删积木 0ms 零自动跑算力）。
    </div>`;
  }
  if (rx.reaction_mode === 'SNAPSHOT_REACTION') return renderSnapshotReaction(rx, esc);

  const scope = st.reactScope === 'oos' ? 'oos' : 'full';
  const led = rx.three_col_ledger?.[scope] || rx.three_col_ledger?.full || {};
  const b = led.baseline || {}, k = led.kept || {}, d = led.dropped || {};
  const dEx20 = Number(led.delta_ex20_pct || 0), dCr5 = Number(led.delta_cr5_pct || 0), dDd = Number(led.delta_dd_pct || 0);
  const ew = rx.eval_window || {}, scan = rx.single_factor_scan || {};
  const partners = scan.best_partners || [], clashes = scan.worst_clashes || [];
  const ortho = rx.orthogonal_slices || {}, orthoOpen = !!st.showReactOrtho;
  const stale = !!st.basketDirty;

  const ledgerCardHtml = `<div class="fw-viz-box">
    <div class="fw-dish-hd">
      <b style="color:var(--fg-strong)">📋 《三列提纯对照账单》 · ${esc(rx.base_strategy?.label || '')}</b>
      <div class="fw-ctrl-row">
        <button type="button" class="fw-chip${scope === 'full' ? ' is-on' : ''}" data-fw-rscope="full">全样本(${ew.total_days || 0}天)</button>
        <button type="button" class="fw-chip${scope === 'oos' ? ' is-on' : ''}" data-fw-rscope="oos">冻结盲测(≥${esc(ew.oos_split_date || '2025-04-01')})</button>
      </div>
    </div>
    <div class="fw-ctrl-row" style="justify-content:space-between">
      <span class="fw-stamp" data-tone="${dEx20 > 0 ? 'good' : (dEx20 < 0 ? 'bad' : 'neutral')}">ΔEx20 净增厚 ${fmtSigned(dEx20)}</span>
      <span class="fw-dim fw-num" style="font-size:0.6875rem">守恒核验: 保留 ${k.n || 0} + 弃选 ${d.n || 0} = 可买基线 ${b.n || 0} · 摩擦 ${ew.cost_rt_bps || 25.2}bps</span>
    </div>
    <table class="fw-arena-tbl">
      <thead>
        <tr><th>对比维度</th><th>① 原策略裸跑</th><th>② +因子保留组</th><th>③ 被拦弃选组</th></tr>
      </thead>
      <tbody>
        <tr><td>样本数 N (保留率)</td><td>${b.n || 0} (100%)</td><td><b>${k.n || 0} (${Number(k.keep_rate_pct || 0).toFixed(1)}%)</b></td><td>${d.n || 0} (${Number(d.keep_rate_pct || 0).toFixed(1)}%)</td></tr>
        <tr><td>20日超额胜率</td><td>${Number(b.win_rate_pct || 0).toFixed(1)}%</td><td class="${Number(k.win_rate_pct || 0) >= Number(b.win_rate_pct || 0) ? 'fw-up' : 'fw-down'}"><b>${Number(k.win_rate_pct || 0).toFixed(1)}%</b></td><td>${Number(d.win_rate_pct || 0).toFixed(1)}%</td></tr>
        <tr><td>Ex10 净超额</td><td class="${Number(b.ex10_pct || 0) >= 0 ? 'fw-up' : 'fw-down'}">${fmtSigned(b.ex10_pct)}</td><td class="${Number(k.ex10_pct || 0) >= 0 ? 'fw-up' : 'fw-down'}"><b>${fmtSigned(k.ex10_pct)}</b></td><td class="${Number(d.ex10_pct || 0) >= 0 ? 'fw-up' : 'fw-down'}">${fmtSigned(d.ex10_pct)}</td></tr>
        <tr class="is-cur-row"><td><b>Ex20 净超额 (ΔEx20)</b></td><td class="${Number(b.ex20_pct || 0) >= 0 ? 'fw-up' : 'fw-down'}">${fmtSigned(b.ex20_pct)}</td><td class="${dEx20 >= 0 ? 'fw-up' : 'fw-down'}"><b>${fmtSigned(k.ex20_pct)} (${fmtSigned(dEx20)})</b></td><td class="${Number(d.ex20_pct || 0) >= 0 ? 'fw-up' : 'fw-down'}">${fmtSigned(d.ex20_pct)}</td></tr>
        <tr><td>CR5 大亏率(≤-5%)</td><td>${Number(b.cr5_pct || 0).toFixed(1)}%</td><td class="${dCr5 <= 0 ? 'fw-up' : 'fw-down'}"><b>${Number(k.cr5_pct || 0).toFixed(1)}% (${fmtSigned(dCr5)})</b></td><td>${Number(d.cr5_pct || 0).toFixed(1)}%</td></tr>
        <tr><td>1x 20槽 MTM MaxDD</td><td class="fw-down">${Number(b.mtm_max_dd_pct || 0).toFixed(2)}%</td><td class="${dDd >= 0 ? 'fw-up' : 'fw-down'}"><b>${Number(k.mtm_max_dd_pct || 0).toFixed(2)}% (${fmtSigned(dDd)})</b></td><td class="fw-down">${Number(d.mtm_max_dd_pct || 0).toFixed(2)}%</td></tr>
      </tbody>
    </table>
    ${renderReactionSvg(rx.curves, esc)}
    <div class="fw-ctrl-row" style="justify-content:space-between">
      <button type="button" class="fw-chip" data-fw-act="toggle-react-ortho">${orthoOpen ? '收起 四大股性池 × 大盘气象 正交子表 ▴' : '展开 四大股性池 × 大盘气象 正交子表 ▾'}</button>
      ${stale ? '<span class="fw-tag is-warn">条件已改 · 点上方重测刷新</span>' : `<span class="fw-dim fw-num" style="font-size:0.6875rem">耗时 ${rx.elapsed_ms ?? '—'}ms</span>`}
    </div>
    ${orthoOpen ? `<div style="display:flex;flex-direction:column;gap:0.4375rem">
      ${(ortho.style_pools || []).length ? `<table class="fw-arena-tbl">
        <thead><tr><th>V1.7 四大股性池</th><th>基线 Ex20 (N)</th><th>保留 Ex20 (N)</th><th>弃选 Ex20</th><th>ΔEx20</th></tr></thead>
        <tbody>${ortho.style_pools.map((sr) => `<tr>
          <td>${esc(sr.label)}</td>
          <td>${fmtSigned(sr.baseline?.ex20_pct)} (${sr.baseline?.n || 0})</td>
          <td class="${Number(sr.kept?.ex20_pct || 0) >= 0 ? 'fw-up' : 'fw-down'}"><b>${fmtSigned(sr.kept?.ex20_pct)} (${sr.kept?.n || 0})</b></td>
          <td>${fmtSigned(sr.dropped?.ex20_pct)}</td>
          <td class="${Number(sr.delta_ex20_pct || 0) >= 0 ? 'fw-up' : 'fw-down'}"><b>${fmtSigned(sr.delta_ex20_pct)}</b></td>
        </tr>`).join('')}</tbody>
      </table>` : ''}
      ${(ortho.amv_weather || []).length ? `<table class="fw-arena-tbl">
        <thead><tr><th>大盘气象切片</th><th>基线 Ex20 (N)</th><th>保留 Ex20 (N)</th><th>ΔEx20</th><th>保留 1xDD</th></tr></thead>
        <tbody>${ortho.amv_weather.map((wr) => `<tr>
          <td>${esc(wr.label)}</td>
          <td>${fmtSigned(wr.baseline?.ex20_pct)} (${wr.baseline?.n || 0})</td>
          <td class="${Number(wr.kept?.ex20_pct || 0) >= 0 ? 'fw-up' : 'fw-down'}"><b>${fmtSigned(wr.kept?.ex20_pct)} (${wr.kept?.n || 0})</b></td>
          <td class="${Number(wr.delta_ex20_pct || 0) >= 0 ? 'fw-up' : 'fw-down'}"><b>${fmtSigned(wr.delta_ex20_pct)}</b></td>
          <td>${Number(wr.kept?.mtm_max_dd_pct || 0).toFixed(2)}%</td>
        </tr>`).join('')}</tbody>
      </table>` : ''}
    </div>` : ''}
  </div>`;

  const scanRowHtml = (it, isPartner) => {
    const rm = ROLE_META[it.recommended_role] || ROLE_META.filter;
    const inB = (st.selectedFactors || []).includes(it.factor_id);
    return `<tr>
      <td><b>${esc(it.ingredient_name)}</b> <span class="fw-tag">${rm.icon}${esc(rm.label)}</span></td>
      <td class="${Number(it.disc_delta_ex20_pct) >= 0 ? 'fw-up' : 'fw-down'}">${fmtSigned(it.disc_delta_ex20_pct)}</td>
      <td class="${Number(it.oos_delta_ex20_pct) >= 0 ? 'fw-up' : 'fw-down'}"><b>${fmtSigned(it.oos_delta_ex20_pct)}</b></td>
      <td class="${Number(it.oos_delta_dd_pct) >= 0 ? 'fw-up' : 'fw-down'}">${fmtSigned(it.oos_delta_dd_pct)}</td>
      <td>${inB ? '<span class="fw-tag is-fresh">✓ 已在篮中</span>' : `<button type="button" class="fw-chip${isPartner ? ' is-on' : ''}" data-fw-add-partner="${esc(it.factor_id)}" data-fw-add-role="${esc(it.recommended_role)}">+ 一键加入合成篮</button>`}</td>
    </tr>`;
  };

  const scanCardHtml = `<div class="fw-viz-box">
    <div class="fw-dish-hd">
      <b style="color:var(--fg-strong)">⚗️ 《单因子化学反应扫描榜》</b>
      <span class="fw-dim fw-num" style="font-size:0.6875rem">前半程(&lt;${esc(scan.split_date || '2025-04-01')})初筛 → 盲测期独立验真(${scan.scanned_count || 0}项)</span>
    </div>
    <b class="fw-up" style="font-size:0.75rem">⚡ 最佳拍档 Top 5（盲测期真增厚超额或稳压回撤）</b>
    ${partners.length ? `<table class="fw-arena-tbl">
      <thead><tr><th>搭档因子(角色)</th><th>发现期ΔEx20</th><th>盲测ΔEx20</th><th>盲测ΔDD</th><th>快捷配伍</th></tr></thead>
      <tbody>${partners.map((it) => scanRowHtml(it, true)).join('')}</tbody>
    </table>` : '<div class="fw-dim" style="font-size:0.75rem">当前切片样本偏少，暂无达标正增益搭档。</div>'}
    <b class="fw-down" style="font-size:0.75rem;margin-top:0.25rem">⚠️ 相克误杀 Top 3（叠上反筛掉原策略牛股导致负增量）</b>
    ${clashes.length ? `<table class="fw-arena-tbl">
      <thead><tr><th>相克因子(勿乱叠)</th><th>发现期ΔEx20</th><th>盲测ΔEx20</th><th>盲测ΔDD</th><th>操作</th></tr></thead>
      <tbody>${clashes.map((it) => scanRowHtml(it, false)).join('')}</tbody>
    </table>` : '<div class="fw-dim" style="font-size:0.75rem">未检出显著负向误杀因子。</div>'}
  </div>`;

  const pv = rx.pack_preview || {};
  const activeFactors = rx.selected_factors || [];
  const curPet = (pets || []).find((p) => p.pet_name === st.ownerPet) || (pets || [])[0] || null;
  const outsideFams = curPet ? activeFactors.map((id) => fmap.get(id)?.family).filter((fam) => fam && !(curPet.allowed_families || []).includes(fam)) : [];
  const overCap3 = activeFactors.length > 3 || activeFactors.length === 0;
  const blockedGuard = !pv.guard_passed;
  const blockedDojo = pv.dojo_ready === undefined ? blockedGuard : !pv.dojo_ready;
  const dsrPct = Math.round(Number(pv.dsr || 0) * 100);
  const gateBadge = pv.status_gate === 'PASS'
    ? `🏆 提纯过关 (N=${pv.sample_days || 0}天 · DSR ${dsrPct}%)`
    : (pv.guard_passed ? `✓ 盲测正增益 (N=${pv.sample_days || 0}天 · DSR ${dsrPct}%)` : `🙂 待继续提纯 (N=${pv.sample_days || 0}天 · DSR ${dsrPct}%)`);

  const packBoxHtml = `<div class="fw-pet-box">
    <div class="fw-ctrl-row" style="justify-content:space-between">
      <b style="font-size:0.75rem;color:var(--fg-strong)">📦 封装策略×因子组合包 (${esc(pv.pack_id || '')})</b>
      <span class="fw-tag ${pv.status_gate === 'PASS' ? 'is-hot' : (pv.guard_passed ? 'is-fresh' : 'is-warn')}">${gateBadge}</span>
    </div>
    <div class="fw-form-row">
      <select class="fw-sel" data-fw-pet-sel aria-label="选择试训伴侣宠物">
        ${(pets || []).map((p) => `<option value="${esc(p.pet_name)}" ${p.pet_name === st.ownerPet ? 'selected' : ''}>${esc(p.pet_name)} · ${esc(p.style_title)}</option>`).join('')}
      </select>
      <select class="fw-sel" data-fw-slot-sel aria-label="选择战术挂载槽位">
        ${slotLabels.map((s) => `<option value="${s.id}" ${s.id === st.equipSlot ? 'selected' : ''}>${esc(s.label)}</option>`).join('')}
      </select>
    </div>
    <div class="fw-form-row">
      <input type="text" class="fw-inp" data-fw-hypo maxlength="280" placeholder="一句话记录这套底盘策略×因子提纯逻辑（≤280字）" value="${esc(st.hypothesis || buildDefaultHypothesis(st))}"/>
    </div>
    ${(stale || blockedGuard || blockedDojo || overCap3 || outsideFams.length) ? `<div class="fw-warn" style="font-size:0.6875rem">
      ${stale ? '条件或底盘策略已修改，请先点上方「测试策略×因子反应」刷新；' : ''}${!activeFactors.length ? '请先加入至少 1 项提纯因子再封装保存；' : ''}${activeFactors.length > 3 ? '送宠物道场最多限 3 项提纯因子；' : ''}${blockedGuard && activeFactors.length ? '需全样本与盲测期正增厚方可封装保存；' : ''}${!blockedGuard && blockedDojo ? `已可保存 .fpack（送道场需实测 DSR ≥ 85%，当前 ${dsrPct}%）；` : ''}${outsideFams.length ? `${esc(curPet?.pet_name)} 不适配 [${esc([...new Set(outsideFams)].join(', '))}] 维度。` : ''}
    </div>` : ''}
    <div class="fw-form-row" style="justify-content:flex-end">
      <button type="button" class="fw-btn is-pri" data-fw-act="pack-fpack" ${inReplay || st.savingPack || stale || blockedGuard || !activeFactors.length ? 'disabled' : ''}>${st.savingPack ? '保存中…' : '📦 封装保存 .fpack'}</button>
      <button type="button" class="fw-btn is-ok" data-fw-act="send-dojo" ${inReplay || st.sendingDojo || stale || blockedDojo || overCap3 || outsideFams.length > 0 ? 'disabled' : ''}>${st.sendingDojo ? '道场盲测中…' : `🐾 送给${esc(st.ownerPet)}盲测`}</button>
    </div>
    ${pv.pet_card_md ? `<pre class="fw-md-pre">${esc(pv.pet_card_md)}</pre>` : ''}
  </div>`;

  return `${ledgerCardHtml}${scanCardHtml}${packBoxHtml}`;
}
