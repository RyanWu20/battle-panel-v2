// factor 工作台 V1.10 · 战法×因子×离场动态五步瀑布、三列守恒账单与拍档/离场双页签扫描视图（<= 320 行）
import { ROLE_META, TIGHTNESS_META } from './market_meta.js';
import { renderDeepVerifyBox } from './deep_verify_view.js';
import { renderExitCompatibilityScan, renderExitHealthStrip } from './exit_view.js';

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

export function renderPurifyCurveSvg(curves, horizonDays, esc) {
  const bNav = curves?.baseline_nav || [], kNav = curves?.kept_nav || [], dNav = curves?.dropped_nav || [];
  if (bNav.length < 2 || kNav.length < 2) return '';
  const all = [...bNav, ...kNav, ...dNav, 1.0].filter((v) => isFinite(Number(v)));
  const minV = Math.min(...all) * 0.992, maxV = Math.max(...all) * 1.008;
  const w = 460, h = 138, px = 14, py = 12;
  const y1 = py + (h - py * 2) * (1 - (1.0 - minV) / Math.max(1e-6, maxV - minV));
  const dates = curves?.dates || [];
  const slots = Number(horizonDays) || 20;
  return `<svg class="fw-svg" style="height:8.625rem" viewBox="0 0 ${w} ${h}" role="img" aria-label="1x ${slots}槽逐日盯市提纯对照净值曲线">
    <line x1="${px}" y1="${y1.toFixed(1)}" x2="${w - px}" y2="${y1.toFixed(1)}" stroke="var(--line)" stroke-dasharray="4 3" stroke-width="1"/>
    <polyline fill="none" stroke="var(--down-solid)" stroke-width="1.35" opacity="0.82" points="${buildLinePts(dNav, minV, maxV, w, h, px, py)}"/>
    <polyline fill="none" stroke="var(--chart-ref)" stroke-width="1.55" stroke-dasharray="4 2" points="${buildLinePts(bNav, minV, maxV, w, h, px, py)}"/>
    <polyline fill="none" stroke="var(--up-solid)" stroke-width="2.15" points="${buildLinePts(kNav, minV, maxV, w, h, px, py)}"/>
    <text x="${px}" y="${h - 2}" fill="var(--dim)" font-size="11">${esc(dates[0] || '')}</text>
    <text x="${w - px}" y="${h - 2}" fill="var(--dim)" font-size="11" text-anchor="end">${esc(dates[dates.length - 1] || '')}</text>
  </svg>
  <div class="fw-ctrl-row" style="justify-content:space-between;font-size:0.6875rem">
    <span class="fw-dim">红实线:②提纯保留组 · 灰虚线:①裸战法基线 · 绿线:③被拦弃选组（1x ${slots}槽逐日盯市）</span>
  </div>`;
}

function renderSnapshotReaction(rx, st, esc) {
  const dist = rx.style_distribution || [];
  const hits = rx.hit_capsules || [], missed = rx.missed_capsules || [], warns = rx.warning_capsules || [];
  const gates = rx.gate_status || [];
  return `<div class="fw-dish-list">
    ${renderDeepVerifyBox(st, esc)}
    <div class="fw-viz-box">
      <div class="fw-ctrl-row" style="justify-content:space-between">
        <b style="color:var(--fg-strong)">🔬 单期静态名单 · 零后视镜体质×因子碰撞透视（耗时 ${rx.elapsed_ms ?? '—'}ms）</b>
        <span class="fw-tag is-fresh">截止 ${esc(rx.asof || '')} · 共 ${rx.total_stocks || 0} 只</span>
      </div>
      <div class="fw-note is-warn">🛡️ ${esc(rx.anti_hindsight_note || '')}</div>
      ${gates.length ? `<div class="fw-ctrl-row">${gates.map((g) => `<span class="fw-tag ${g.active_on_asof ? 'is-hot' : 'is-warn'}">🚦 ${esc(g.name)}：${g.active_on_asof ? '今日放行' : '今日锁仓'}</span>`).join('')}</div>` : ''}
      <div class="fw-ctrl-row">${dist.map((d) => `<span class="fw-pill-info"><b>${esc(d.label)}</b> ${d.count}只 (${Number(d.share_pct || 0).toFixed(0)}%)</span>`).join('')}</div>
    </div>
    ${warns.length ? `<div class="fw-viz-box fw-warn-box">
      <b class="fw-down" style="font-size:0.75rem">⚠️ 触发空间破轨 / 高波动排雷重点警示票（${warns.length} 只）</b>
      <div class="fw-cap-list">${warns.map((w) => `<div class="fw-cap-row is-bad">
        <span class="fw-cap-pill is-bad">${esc(w.capsule)}</span>
        <span class="fw-tag">${esc(w.style_label)}</span>
        <span class="fw-down" style="font-size:0.6875rem">${esc(w.warning_text)}</span>
      </div>`).join('')}</div>
    </div>` : ''}
    <div class="fw-viz-box">
      <b class="fw-up" style="font-size:0.75rem">✓ 命中当前条件保留清单（${hits.length} / ${rx.total_stocks} 只 · 含截止日实盘离场参考锚）</b>
      ${hits.length ? `<div class="fw-cap-list">${hits.map((h) => `<div class="fw-cap-row">
        <span class="fw-cap-pill is-ok">${esc(h.capsule)}</span>
        <span class="fw-tag is-fresh">${esc(h.style_label)} · ${esc(h.spatial_group)}</span>
        <span class="fw-dim fw-num" style="font-size:0.6875rem">${esc(h.factor_summary)}</span>
        ${(h.exit_anchors || []).map((a) => `<span class="fw-tag is-warn">🛡️ ${esc(a)}</span>`).join('')}
      </div>`).join('')}</div>` : '<div class="fw-dim" style="font-size:0.75rem">当前条件门槛下暂无保留标的。</div>'}
    </div>
    ${missed.length ? `<div class="fw-viz-box">
      <b style="font-size:0.75rem;color:var(--dim)">✕ 被当前条件拦下清单（${missed.length} 只）</b>
      <div class="fw-cap-list">${missed.map((m) => `<div class="fw-cap-row">
        <span class="fw-cap-pill">${esc(m.capsule)}</span>
        <span class="fw-warn" style="font-size:0.6875rem">${esc(m.miss_reason)}</span>
      </div>`).join('')}</div>
    </div>` : ''}
  </div>`;
}

function renderWaterfallSteps(steps, hDays, esc) {
  if (!Array.isArray(steps) || steps.length < 4) return '';
  const isFive = steps.length >= 5;
  return `<div class="fw-wf-grid${isFive ? ' is-five' : ''}" aria-label="${isFive ? '五步提纯与离场归因拆解' : '四步提纯归因拆解'}">
    ${steps.map((s, idx) => {
      const hasN = Number(s.n || 0) > 0 && s.ex_h_pct !== null && s.ex_h_pct !== undefined;
      const exV = hasN ? Number(s.ex_h_pct) : 0;
      const hasStepD = s.step_delta_ex_pct !== null && s.step_delta_ex_pct !== undefined;
      const subTxt = idx === 0
        ? `N=${s.n || 0} (100%)`
        : (hasN ? `N=${s.n || 0} · 本步 ${hasStepD ? fmtSigned(Number(s.step_delta_ex_pct)) : '—'}` : 'N=0 · 样本归零');
      return `<div class="fw-wf-step${idx === steps.length - 1 ? ' is-final' : ''}">
        <span class="fw-wf-lbl" title="${esc(s.label)}（保留率 ${Number(s.keep_rate_pct || 0).toFixed(1)}%）">${esc(s.label)}</span>
        <span class="fw-wf-val ${hasN ? (exV > 0 ? 'fw-up' : (exV < 0 ? 'fw-down' : '')) : 'fw-dim'}">${hasN ? fmtSigned(exV) : '—'}</span>
        <span class="fw-dim fw-num" style="font-size:0.6875rem">${esc(subTxt)}</span>
      </div>`;
    }).join('')}
  </div>`;
}

export function renderReactionResultPane(st, fmap, pets, inReplay, slotLabels, buildDefaultHypothesis, esc) {
  const rx = st.reactionResult;
  const deepHtml = renderDeepVerifyBox(st, esc);
  if (!rx) {
    return `${deepHtml}<div class="fw-viz-box">
      <div class="fw-dim" style="padding:1rem 0.5rem;text-align:center">
        已在左货架选定底盘战法。点上方<b style="color:var(--fg-strong)">「⚗️ 测试战法提纯反应」</b>查看四步提纯瀑布、三列守恒账单与最佳搭档扫描，或点<b style="color:var(--fg-strong)">「🔬 深度验真」</b>检验 3×3 粗档高原。
      </div>
    </div>`;
  }
  if (rx.reaction_mode === 'SNAPSHOT_REACTION') return renderSnapshotReaction(rx, st, esc);

  const scope = st.reactScope === 'oos' ? 'oos' : 'full';
  const led = rx.three_col_ledger?.[scope] || rx.three_col_ledger?.full || {};
  const h = Number(rx.horizon_days || led.horizon_days || st.horizonDays || 20);
  const tightLbl = TIGHTNESS_META[rx.tightness || st.reactTightness || 'standard']?.label || '标准提纯';
  const b = led.baseline || {}, k = led.kept || {}, d = led.dropped || {};
  const bExH = b.ex_h_pct ?? b.ex20_pct ?? 0;
  const kExH = k.ex_h_pct ?? k.ex20_pct ?? 0;
  const dExCol = d.ex_h_pct ?? d.ex20_pct ?? 0;
  const dExH = Number(led.delta_ex_h_pct ?? led.delta_ex20_pct ?? 0);
  const dCr5 = Number(led.delta_cr5_pct || 0), dDd = Number(led.delta_dd_pct || 0);
  const refH = h === 10 ? 20 : 10;
  const refKey = refH === 20 ? 'ex20_pct' : 'ex10_pct';

  const ew = rx.eval_window || {}, scan = rx.single_factor_scan || {};
  const wfSteps = rx.purification_waterfall?.[scope] || rx.purification_waterfall?.full || [];
  const partners = scan.best_partners || [], clashes = scan.worst_clashes || [];
  const ortho = rx.orthogonal_slices || {}, orthoOpen = !!st.showReactOrtho;
  const stale = !!st.basketDirty;

  const activeExits = rx.selected_exits || [];
  const holdTitle = activeExits.length ? `最长${h}日兜底` : `持有${h}日`;
  const ledgerCardHtml = `<div class="fw-viz-box">
    <div class="fw-dish-hd">
      <b style="color:var(--fg-strong)">📋 《三列提纯对照账单》 · ${esc(rx.base_strategy?.label || '')}（${holdTitle}·${esc(tightLbl)}）</b>
      <div class="fw-ctrl-row">
        <button type="button" class="fw-chip${scope === 'full' ? ' is-on' : ''}" data-fw-rscope="full">全样本(${ew.total_days || 0}天)</button>
        <button type="button" class="fw-chip${scope === 'oos' ? ' is-on' : ''}" data-fw-rscope="oos">冻结盲测(≥${esc(ew.oos_split_date || '2025-04-01')})</button>
      </div>
    </div>
    ${renderWaterfallSteps(wfSteps, h, esc)}
    <div class="fw-ctrl-row" style="justify-content:space-between">
      <span class="fw-stamp" data-tone="${dExH > 0 ? 'good' : (dExH < 0 ? 'bad' : 'neutral')}">ΔEx${h} 净增厚 ${fmtSigned(dExH)}</span>
      <span class="fw-dim fw-num" style="font-size:0.6875rem">守恒核验: 保留 ${k.n || 0} + 弃选 ${d.n || 0} = 裸基线 ${b.n || 0} · 摩擦 ${Number(ew.cost_rt_bps || 18.0).toFixed(1)}bps</span>
    </div>
    <table class="fw-arena-tbl">
      <thead>
        <tr><th>对比维度</th><th>① 裸战法基线</th><th>② 提纯保留组</th><th>③ 被拦弃选组</th></tr>
      </thead>
      <tbody>
        <tr><td>样本数 N (保留率)</td><td>${b.n || 0} (100%)</td><td><b>${k.n || 0} (${Number(k.keep_rate_pct || 0).toFixed(1)}%)</b></td><td>${d.n || 0} (${Number(d.keep_rate_pct || 0).toFixed(1)}%)</td></tr>
        <tr><td>${h}日超额胜率</td><td>${Number(b.win_rate_pct || 0).toFixed(1)}%</td><td class="${Number(k.win_rate_pct || 0) >= Number(b.win_rate_pct || 0) ? 'fw-up' : 'fw-down'}"><b>${Number(k.win_rate_pct || 0).toFixed(1)}%</b></td><td>${Number(d.win_rate_pct || 0).toFixed(1)}%</td></tr>
        <tr class="is-cur-row"><td><b>Ex${h} 净超额 (ΔEx${h})</b></td><td class="${Number(bExH) >= 0 ? 'fw-up' : 'fw-down'}">${fmtSigned(bExH)}</td><td class="${dExH >= 0 ? 'fw-up' : 'fw-down'}"><b>${fmtSigned(kExH)} (${fmtSigned(dExH)})</b></td><td class="${Number(dExCol) >= 0 ? 'fw-up' : 'fw-down'}">${fmtSigned(dExCol)}</td></tr>
        <tr><td>Ex${refH} 参考净超额</td><td class="${Number(b[refKey] || 0) >= 0 ? 'fw-up' : 'fw-down'}">${fmtSigned(b[refKey])}</td><td class="${Number(k[refKey] || 0) >= 0 ? 'fw-up' : 'fw-down'}"><b>${fmtSigned(k[refKey])}</b></td><td class="${Number(d[refKey] || 0) >= 0 ? 'fw-up' : 'fw-down'}">${fmtSigned(d[refKey])}</td></tr>
        <tr><td>5日大亏率(≤-5%)</td><td>${Number(b.cr5_pct || 0).toFixed(1)}%</td><td class="${dCr5 <= 0 ? 'fw-up' : 'fw-down'}"><b>${Number(k.cr5_pct || 0).toFixed(1)}% (${fmtSigned(dCr5)})</b></td><td>${Number(d.cr5_pct || 0).toFixed(1)}%</td></tr>
        <tr><td>1x ${h}槽盯市回撤</td><td class="fw-down">${Number(b.mtm_max_dd_pct || 0).toFixed(2)}%</td><td class="${dDd >= 0 ? 'fw-up' : 'fw-down'}"><b>${Number(k.mtm_max_dd_pct || 0).toFixed(2)}% (${fmtSigned(dDd)})</b></td><td class="fw-down">${Number(d.mtm_max_dd_pct || 0).toFixed(2)}%</td></tr>
      </tbody>
    </table>
    ${renderExitHealthStrip(rx.exit_ablation, scope, h, esc)}
    ${renderPurifyCurveSvg(rx.curves, h, esc)}
    <div class="fw-ctrl-row" style="justify-content:space-between">
      <button type="button" class="fw-chip" data-fw-act="toggle-react-ortho">${orthoOpen ? '收起 四大股性池 × 大盘气象 正交子表' : '展开 四大股性池 × 大盘气象 正交子表'}</button>
      ${stale ? '<span class="fw-tag is-warn">配方已改动 · 点上方重测刷新</span>' : `<span class="fw-dim fw-num" style="font-size:0.6875rem">耗时 ${rx.elapsed_ms ?? '—'}ms</span>`}
    </div>
    ${orthoOpen ? `<div style="display:flex;flex-direction:column;gap:0.4375rem">
      ${(ortho.style_pools || []).length ? `<table class="fw-arena-tbl">
        <thead><tr><th>四大股性生态池</th><th>基线 Ex${h} (N)</th><th>保留 Ex${h} (N)</th><th>弃选 Ex${h}</th><th>ΔEx${h}</th></tr></thead>
        <tbody>${ortho.style_pools.map((sr) => {
          const sBaseEx = sr.baseline?.ex_h_pct ?? sr.baseline?.ex20_pct;
          const sKeptEx = sr.kept?.ex_h_pct ?? sr.kept?.ex20_pct;
          const sDropEx = sr.dropped?.ex_h_pct ?? sr.dropped?.ex20_pct;
          const sDelta = sr.delta_ex_h_pct ?? sr.delta_ex20_pct;
          return `<tr>
            <td>${esc(sr.label)}</td>
            <td>${fmtSigned(sBaseEx)} (${sr.baseline?.n || 0})</td>
            <td class="${Number(sKeptEx || 0) >= 0 ? 'fw-up' : 'fw-down'}"><b>${fmtSigned(sKeptEx)} (${sr.kept?.n || 0})</b></td>
            <td>${fmtSigned(sDropEx)}</td>
            <td class="${Number(sDelta || 0) >= 0 ? 'fw-up' : 'fw-down'}"><b>${fmtSigned(sDelta)}</b></td>
          </tr>`;
        }).join('')}</tbody>
      </table>` : ''}
      ${(ortho.amv_weather || []).length ? `<table class="fw-arena-tbl">
        <thead><tr><th>大盘气象切片</th><th>基线 Ex${h} (N)</th><th>保留 Ex${h} (N)</th><th>ΔEx${h}</th><th>保留 1x回撤</th></tr></thead>
        <tbody>${ortho.amv_weather.map((wr) => {
          const wBaseEx = wr.baseline?.ex_h_pct ?? wr.baseline?.ex20_pct;
          const wKeptEx = wr.kept?.ex_h_pct ?? wr.kept?.ex20_pct;
          const wDelta = wr.delta_ex_h_pct ?? wr.delta_ex20_pct;
          return `<tr>
            <td>${esc(wr.label)}</td>
            <td>${fmtSigned(wBaseEx)} (${wr.baseline?.n || 0})</td>
            <td class="${Number(wKeptEx || 0) >= 0 ? 'fw-up' : 'fw-down'}"><b>${fmtSigned(wKeptEx)} (${wr.kept?.n || 0})</b></td>
            <td class="${Number(wDelta || 0) >= 0 ? 'fw-up' : 'fw-down'}"><b>${fmtSigned(wDelta)}</b></td>
            <td>${Number(wr.kept?.mtm_max_dd_pct || 0).toFixed(2)}%</td>
          </tr>`;
        }).join('')}</tbody>
      </table>` : ''}
    </div>` : ''}
  </div>`;

  const scanRowHtml = (it, isPartner) => {
    const rm = ROLE_META[it.recommended_role] || ROLE_META.filter;
    const inB = (st.selectedFactors || []).includes(it.factor_id);
    const dDisc = it.disc_delta_ex_h_pct ?? it.disc_delta_ex20_pct;
    const dOos = it.oos_delta_ex_h_pct ?? it.oos_delta_ex20_pct;
    return `<tr>
      <td><b>${esc(it.ingredient_name)}</b> <span class="fw-tag">${rm.icon}${esc(rm.label)}</span></td>
      <td class="${Number(dDisc) >= 0 ? 'fw-up' : 'fw-down'}">${fmtSigned(dDisc)}</td>
      <td class="${Number(dOos) >= 0 ? 'fw-up' : 'fw-down'}"><b>${fmtSigned(dOos)}</b></td>
      <td class="${Number(it.oos_delta_dd_pct) >= 0 ? 'fw-up' : 'fw-down'}">${fmtSigned(it.oos_delta_dd_pct)}</td>
      <td>${inB ? '<span class="fw-tag is-fresh">✓ 已在配方</span>' : `<button type="button" class="fw-chip${isPartner ? ' is-on' : ''}" data-fw-add-partner="${esc(it.factor_id)}" data-fw-add-role="${esc(it.recommended_role)}">+ 一键加入合成篮</button>`}</td>
    </tr>`;
  };

  const scanTab = st.reactScanTab === 'exit' ? 'exit' : 'factor';
  const exitScan = rx.exit_rule_scan || {};
  const exitGoodCnt = (exitScan.items || []).filter((x) => x.fit_track === 'alpha' || x.fit_track === 'shield').length;
  const scanCardHtml = `<div class="fw-viz-box">
    <div class="fw-dish-hd">
      <b style="color:var(--fg-strong)">⚗️ 《${scanTab === 'exit' ? '离场风控盲测配伍榜' : '单因子化学反应扫描榜'}》</b>
      <div class="fw-ctrl-row">
        <button type="button" class="fw-chip${scanTab === 'factor' ? ' is-on' : ''}" data-fw-scan-tab="factor">选股因子搭档 (${scan.scanned_count || 0})</button>
        <button type="button" class="fw-chip${scanTab === 'exit' ? ' is-on' : ''}" data-fw-scan-tab="exit">⚡ 离场风控配伍 (${exitGoodCnt}/6)</button>
      </div>
    </div>
    ${scanTab === 'exit' ? `
      <span class="fw-dim" style="font-size:0.6875rem">基于前半程(&lt;${esc(exitScan.split_date || scan.split_date || '2025-04-01')})初筛 → 冻结盲测期独立检验 6 项日线离场规则对当前保留票的真实增厚与压回撤能力</span>
      ${renderExitCompatibilityScan(exitScan, activeExits, h, esc)}
    ` : `
      <b class="fw-up" style="font-size:0.75rem">⚡ 最佳拍档 Top 5（盲测期真增厚超额或稳压回撤）</b>
      ${partners.length ? `<table class="fw-arena-tbl">
        <thead><tr><th>搭档因子(角色)</th><th>发现期ΔEx${h}</th><th>盲测ΔEx${h}</th><th>盲测ΔDD</th><th>快捷配伍</th></tr></thead>
        <tbody>${partners.map((it) => scanRowHtml(it, true)).join('')}</tbody>
      </table>` : '<div class="fw-dim" style="font-size:0.75rem">当前切片样本偏少，暂无达标正增益搭档。</div>'}
      <b class="fw-down" style="font-size:0.75rem;margin-top:0.25rem">⚠️ 相克误杀 Top 3（叠上反筛掉原战法牛股导致负增量）</b>
      ${clashes.length ? `<table class="fw-arena-tbl">
        <thead><tr><th>相克因子(勿乱叠)</th><th>发现期ΔEx${h}</th><th>盲测ΔEx${h}</th><th>盲测ΔDD</th><th>操作</th></tr></thead>
        <tbody>${clashes.map((it) => scanRowHtml(it, false)).join('')}</tbody>
      </table>` : '<div class="fw-dim" style="font-size:0.75rem">未检出显著负向误杀因子。</div>'}
    `}
  </div>`;

  const pv = rx.pack_preview || {};
  const activeFactors = rx.selected_factors || [];
  const canArchive = activeFactors.length > 0 || activeExits.length > 0;
  const curPet = (pets || []).find((p) => p.pet_name === st.ownerPet) || (pets || [])[0] || null;
  const outsideFams = curPet ? activeFactors.map((id) => fmap.get(id)?.family).filter((fam) => fam && !(curPet.allowed_families || []).includes(fam)) : [];
  const overCap3 = activeFactors.length > 3 || activeFactors.length === 0;
  const blockedGuard = !pv.guard_passed;
  const blockedDojo = pv.dojo_ready === undefined ? blockedGuard : !pv.dojo_ready;
  const dsrPct = Math.round(Number(pv.dsr || 0) * 100);
  const gateBadge = pv.status_gate === 'PASS'
    ? `🏆 提纯过关 (N=${pv.sample_days || 0}天 · 置信 ${dsrPct}%)`
    : (pv.guard_passed ? `✓ 双轨校验通过 (N=${pv.sample_days || 0}天 · 置信 ${dsrPct}%)` : `🙂 待继续提纯 (N=${pv.sample_days || 0}天 · 置信 ${dsrPct}%)`);

  const packBoxHtml = `<div class="fw-pet-box">
    <div class="fw-ctrl-row" style="justify-content:space-between">
      <b style="font-size:0.75rem;color:var(--fg-strong)">📦 归档战法提纯配方 (${esc(pv.pack_id || '')})</b>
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
      <input type="text" class="fw-inp" data-fw-hypo maxlength="280" placeholder="一句话记录这套战法×因子×离场逻辑（≤280字）" value="${esc(st.hypothesis || buildDefaultHypothesis(st))}"/>
    </div>
    ${(stale || blockedGuard || blockedDojo || overCap3 || outsideFams.length) ? `<div class="fw-warn" style="font-size:0.6875rem">
      ${stale ? '配方条件已修改，请先点上方「测试战法提纯反应」刷新；' : ''}${!canArchive ? '请先加入至少 1 项提纯条件或离场规则再归档；' : ''}${canArchive && !activeFactors.length ? '送宠物道场需另配 1～3 项选股因子条件；' : ''}${activeFactors.length > 3 ? '送宠物道场最多限 3 项提纯条件；' : ''}${blockedGuard && canArchive ? '需满 30 个开仓日且通过增厚轨（盲测正超额）或护盾轨（显著压回撤且不靠空仓摊薄）方可归档；' : ''}${!blockedGuard && blockedDojo && activeFactors.length ? `已可存入私房配方（送宠物盲测需置信度 ≥ 85%，当前 ${dsrPct}%）；` : ''}${outsideFams.length ? `${esc(curPet?.pet_name)} 不适配所选条件风格。` : ''}
    </div>` : ''}
    <div class="fw-form-row" style="justify-content:flex-end">
      <button type="button" class="fw-btn is-pri" data-fw-act="pack-fpack" ${inReplay || st.savingPack || stale || blockedGuard || !canArchive ? 'disabled' : ''}>${st.savingPack ? '保存中…' : '📦 存入私房配方'}</button>
      <button type="button" class="fw-btn is-ok" data-fw-act="send-dojo" ${inReplay || st.sendingDojo || stale || blockedDojo || overCap3 || outsideFams.length > 0 ? 'disabled' : ''}>${st.sendingDojo ? '道场盲测中…' : `🐾 送给${esc(st.ownerPet)}盲测`}</button>
    </div>
  </div>`;

  return `${deepHtml}${ledgerCardHtml}${scanCardHtml}${packBoxHtml}`;
}
