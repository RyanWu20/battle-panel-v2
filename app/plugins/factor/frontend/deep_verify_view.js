// factor 工作台 V1.9 · 🔬 深度验真（3x3 粗档高原矩阵 + 36bps双倍摩擦/去妖股抗压 + 逐年稳定性成绩单 · <= 210 行）
function fmtSignedPct(v, digits = 2) {
  const n = Number(v) || 0;
  return `${n >= 0 ? '+' : ''}${n.toFixed(digits)}%`;
}

export function renderDeepVerifyBox(st, esc) {
  if (st.deepVerifyLoading) {
    return `<div class="fw-plat-box" role="status" aria-live="polite">
      <div class="fw-th-core">🔬 正在扫描 3×3 粗档高原、双倍滑点冲击与剔除暴利妖股抗压…</div>
      <div class="fw-dim" style="font-size:0.75rem;text-align:center">拒绝连续微调参数凑曲线：先在前半程发现期锁定推荐粗档，再在冻结盲测期检验相邻档位是否连成稳健高原。</div>
    </div>`;
  }
  const dv = st.deepVerifyResult;
  if (!dv || !dv.ok) return '';

  const pl = dv.plateau || {};
  const sa = dv.stress_audit || {};
  const yb = dv.yearly_breakdown || {};
  const horizons = pl.horizons || [5, 10, 20];
  const gears = pl.tightness_gears || [
    { id: 'loose', label: '宽松排雷' },
    { id: 'standard', label: '标准提纯' },
    { id: 'strict', label: '严选掐尖' },
  ];
  const cellMap = new Map((pl.cells || []).map((c) => [`${c.horizon_days}:${c.tightness}`, c]));
  const recDiff = (Number(pl.recommended_horizon_days) !== Number(st.horizonDays))
    || (pl.recommended_tightness && pl.recommended_tightness !== (st.reactTightness || 'standard'));

  const s18 = sa.standard_18bps || {};
  const s36 = sa.double_friction_36bps || {};
  const out3 = sa.ex_top3_outliers || {};
  const dly1 = sa.delayed_exit_plus1d || null;
  const isPurify = dv.verify_mode === 'STRATEGY_PURIFICATION';

  const matrixRowsHtml = horizons.map((h) => {
    const rowCells = gears.map((g) => {
      const c = cellMap.get(`${h}:${g.id}`) || {};
      const val = Number(c.oos_metric_pct || 0);
      const pos = Boolean(c.oos_positive);
      const isCur = Number(st.horizonDays) === Number(h) && (st.reactTightness || 'standard') === g.id;
      const isRec = Boolean(c.is_recommended);
      const tagTxt = isCur && isRec ? '当前·推荐' : (isCur ? '当前档' : (isRec ? '发现期推荐' : `盲测N=${c.oos_n ?? 0}`));
      return `<button type="button" class="fw-plat-cell${pos ? ' is-pos' : ' is-neg'}${isCur ? ' is-cur' : ''}" data-fw-apply-gear="${h}:${esc(g.id)}" title="盲测期(${esc(dv.oos_split_date)}起) 样本 N=${c.oos_n ?? 0} · 胜率 ${Number(c.oos_win_rate_pct || 0).toFixed(1)}% · 点击切换到 ${h}日·${esc(g.label)}">
        <span class="fw-plat-num ${val > 0 ? 'fw-up' : (val < 0 ? 'fw-down' : '')}">${fmtSignedPct(val)}</span>
        <span class="fw-plat-sub">${esc(tagTxt)}</span>
      </button>`;
    }).join('');
    return `<div class="fw-plat-rowlbl">持有 ${h} 日</div>${rowCells}`;
  }).join('');

  const yearlyRows = yb.rows || [];
  return `<div class="fw-plat-box" data-fw-panel="deep-verify">
    <div class="fw-dish-hd">
      <b style="color:var(--fg-strong)">🔬 深度验真 · 粗档高原与极限抗压（耗时 ${dv.elapsed_ms ?? '—'}ms）</b>
      <div class="fw-ctrl-row">
        <span class="fw-stamp" data-tone="${esc(pl.verdict_tone || 'neutral')}">${esc(pl.verdict_label || '高原核验')}</span>
        <button type="button" class="fw-chip" data-fw-act="close-deep-verify">收起</button>
      </div>
    </div>
    <div class="fw-note ${pl.verdict_tone === 'good' ? 'is-ok' : (pl.verdict_tone === 'bad' ? 'is-warn' : '')}">${esc(pl.verdict_summary || '')}</div>

    <div class="fw-ctrl-row" style="justify-content:space-between">
      <span class="fw-dim" style="font-size:0.6875rem">① 3×3 粗档盲测高原（${esc(dv.oos_split_date || '2025-04-01')} 至 ${esc(dv.oos_end_date || dv.asof || '')} 冻结盲测 ${esc(dv.metric_label || '净超额')} · 点任意格切换）</span>
      ${recDiff && pl.recommended_horizon_days ? `<button type="button" class="fw-chip is-on" data-fw-apply-gear="${pl.recommended_horizon_days}:${esc(pl.recommended_tightness || 'standard')}">套用发现期推荐档：${pl.recommended_horizon_days}日·${esc(pl.recommended_tightness_label || '标准提纯')}</button>` : ''}
    </div>
    <div class="fw-plat-grid">
      <div class="fw-plat-hdr">周期 \\ 档位</div>
      ${gears.map((g) => `<div class="fw-plat-hdr" title="${esc(g.desc || '')}">${esc(g.label)}</div>`).join('')}
      ${matrixRowsHtml}
    </div>

    <span class="fw-dim" style="font-size:0.6875rem">② 极限抗压体检（当前 ${dv.horizon_days}日 · ${esc((gears.find((g) => g.id === dv.tightness) || gears[1]).label)} · 单笔扣费净超额 Ex）</span>
    <div class="fw-kpis">
      <div class="fw-kpi">
        <span>标准摩擦 (18bps)</span>
        <b class="${Number(s18.ex_pct) >= 0 ? 'fw-up' : 'fw-down'}">${fmtSignedPct(s18.ex_pct)}</b>
        <span>样本 N=${s18.n ?? 0}${isPurify ? ` · 增厚 ${fmtSignedPct(s18.delta_ex_pct)}` : ` · 胜率 ${Number(s18.win_rate_pct || 0).toFixed(1)}%`}</span>
      </div>
      <div class="fw-kpi">
        <span>双倍滑点冲击 (36bps)</span>
        <b class="${s36.passed ? 'fw-up' : 'fw-down'}">${fmtSignedPct(s36.ex_pct)}</b>
        <span>${s36.passed ? '✓ 翻倍扣费仍赚超额' : '⚠️ 高滑点下净超额为负'}${isPurify ? ` (Δ${fmtSignedPct(s36.delta_ex_pct)})` : ''}</span>
      </div>
      ${dly1 ? `<div class="fw-kpi">
        <span>晚卖1日冲击 (+1d)</span>
        <b class="${dly1.passed ? 'fw-up' : 'fw-down'}">${fmtSignedPct(dly1.ex_pct)}</b>
        <span>${dly1.passed ? '✓ 反应慢1天仍稳健' : '⚠️ 卖点时效敏感'} · 均持 ${Number(dly1.avg_hold_days || dv.horizon_days).toFixed(1)}天</span>
      </div>` : `<div class="fw-kpi">
        <span>剔除前${out3.removed_count || 3}大暴利票</span>
        <b class="${out3.passed ? 'fw-up' : 'fw-down'}">${fmtSignedPct(out3.ex_pct)}</b>
        <span>${out3.passed ? '✓ 不靠个别妖股撑场面' : '⚠️ 剔除极值后净超额为负'}</span>
      </div>`}
    </div>
    ${dly1 ? `<div class="fw-dim fw-num" style="font-size:0.6875rem">另：剔除前${out3.removed_count || 3}大暴利票后净超额 <b class="${out3.passed ? 'fw-up' : 'fw-down'}">${fmtSignedPct(out3.ex_pct)}</b>（${out3.passed ? '✓ 不靠个别妖股撑场面' : '⚠️ 剔除极值后偏弱'}）</div>` : ''}

    ${yearlyRows.length ? `<div style="display:flex;flex-direction:column;gap:0.25rem">
      <div class="fw-ctrl-row" style="justify-content:space-between">
        <span class="fw-dim" style="font-size:0.6875rem">③ 逐年分段成绩单（${yb.positive_years ?? 0}/${yb.total_years ?? yearlyRows.length} 年保持正收益）</span>
      </div>
      <table class="fw-arena-tbl">
        <thead><tr><th>年份</th><th>出手天数(笔数)</th><th>超额胜率</th><th>${isPurify ? '保留组净超额(Δ增厚)' : '单笔扣费净超额'}</th><th>1x盯市回撤</th></tr></thead>
        <tbody>${yearlyRows.map((r) => `<tr>
          <td><b>${esc(r.year)}年</b></td>
          <td>${r.active_days ?? 0}天 (${r.n ?? 0}笔)</td>
          <td>${Number(r.win_rate_pct || 0).toFixed(1)}%</td>
          <td class="${r.is_positive ? 'fw-up' : 'fw-down'}"><b>${fmtSignedPct(r.ex_pct)}${isPurify ? ` (${fmtSignedPct(r.delta_ex_pct)})` : ''}</b></td>
          <td class="fw-down">${Number(r.mtm_max_dd_pct || 0).toFixed(2)}%</td>
        </tr>`).join('')}</tbody>
      </table>
    </div>` : ''}
  </div>`;
}
