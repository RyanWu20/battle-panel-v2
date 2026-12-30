// factor 工作台 V1.10 · 左货架④离场与风控双子微舱、2×3分组抽屉、离场风控体检条与配伍扫描榜（<= 220 行）
import { DEFAULT_EXIT_GROUPS, DEFAULT_EXIT_RULES, normalizeExitSelection } from './market_meta.js';

function fmtSigned(v, digits = 2, suffix = '%') {
  const n = Number(v) || 0;
  return `${n >= 0 ? '+' : ''}${n.toFixed(digits)}${suffix}`;
}

export function resolveExitCatalog(catalog) {
  const ec = catalog?.exit_catalog;
  const groups = Array.isArray(ec?.groups) && ec.groups.length ? ec.groups : DEFAULT_EXIT_GROUPS;
  const rules = Array.isArray(ec?.rules) && ec.rules.length ? ec.rules : DEFAULT_EXIT_RULES;
  return { groups, rules, ruleMap: new Map(rules.map((r) => [r.exit_id, r])) };
}

export function renderExitTwinCabin(st, esc) {
  const hasBase = Boolean(st.baseStrategyId && st.baseStrategyId !== 'universe_default');
  const { rules, ruleMap } = resolveExitCatalog(st.catalog);
  const rawSaved = normalizeExitSelection(st.selectedExits || [], rules);
  const activeExits = hasBase ? rawSaved : [];
  const drawerOpen = Boolean(hasBase && st.exitDrawerOpen);
  const curH = Number(st.horizonDays) || (hasBase ? 10 : 5);

  let sumHtml = '';
  if (!hasBase) {
    const savedHint = rawSaved.length ? `（已暂存 ${rawSaved.length} 项，选战法后自动恢复）` : '';
    sumHtml = `<span class="fw-bento-sub">选定上方②底盘战法后启用${esc(savedHint)}</span>`;
  } else if (activeExits.length) {
    sumHtml = activeExits.map((eid) => {
      const sp = ruleMap.get(eid);
      const isShield = sp?.group === 'shield';
      return `<span class="fw-tag ${isShield ? 'is-fresh' : 'is-hot'}">${isShield ? '🛡️' : '⚡'} ${esc(sp?.short_name || sp?.name || eid)}</span>`;
    }).join('');
  } else {
    sumHtml = `<span class="fw-bento-sub">当前：固定拿满 ${curH} 日到期平仓（可配1止损+1止盈）</span>`;
  }

  return `<div class="fw-bento-cabin is-sub-cabin${hasBase ? '' : ' is-disabled'}${activeExits.length ? ' has-exits' : ''}" data-fw-shelf="exit-rule">
    <div class="fw-bento-hd">
      <div class="fw-gate-sum">
        <div class="fw-bento-title"><span class="fw-bento-step">4</span><span>离场与风控规则</span></div>
        ${sumHtml}
      </div>
      <button type="button" class="fw-chip${drawerOpen ? ' is-on' : ''}" data-fw-act="toggle-exit-drawer" aria-expanded="${drawerOpen}" title="${hasBase ? '展开 6 项日线无后视镜止损止盈规则（与开仓闸门互斥展开）' : '全市场自由合成按固定周期分层评估，选定底盘战法后即可配置离场规则'}">
        ${!hasBase ? '仅战法可用' : (drawerOpen ? '收起离场' : `展开 ${rules.length} 项离场`)}
      </button>
    </div>
  </div>`;
}

export function renderExitDrawer(st, esc) {
  const hasBase = Boolean(st.baseStrategyId && st.baseStrategyId !== 'universe_default');
  if (!hasBase || !st.exitDrawerOpen) return '';
  const { groups, rules } = resolveExitCatalog(st.catalog);
  const activeExits = normalizeExitSelection(st.selectedExits || [], rules);
  const curH = Number(st.horizonDays) || 10;

  return `<div class="fw-exit-drawer" data-fw-panel="exit-drawer">
    <div class="fw-ctrl-row" style="justify-content:space-between">
      <span class="fw-dim" style="font-size:0.6875rem">执行纪律：日线收盘触发 · T+1 次日开盘成交（一字跌停自动顺延） · 未触发按最长 <b>${curH} 日</b>到期兜底平仓 · 右键可单选</span>
      ${activeExits.length ? '<button type="button" class="fw-chip" data-fw-act="clear-exits">恢复固定持有</button>' : ''}
    </div>
    <div class="fw-exit-groups">
      ${groups.map((grp) => {
        const gRules = rules.filter((r) => r.group === grp.id);
        const isShield = grp.id === 'shield';
        return `<div class="fw-exit-grp">
          <div class="fw-ctrl-row" style="justify-content:space-between">
            <b style="font-size:0.75rem;color:var(--fg-strong)">${isShield ? '🛡️' : '⚡'} ${esc(grp.title)} <span class="fw-tag">${esc(grp.cap_hint || '3选1')}</span></b>
            <span class="fw-dim" style="font-size:0.6875rem">${esc(grp.desc || '')}</span>
          </div>
          <div class="fw-exit-grid3">
            ${gRules.map((r) => {
              const isSel = activeExits.includes(r.exit_id);
              return `<button type="button" class="fw-ing is-exit${isSel ? ' is-sel' : ''}" data-fw-exit="${esc(r.exit_id)}" title="${esc(r.note)}（同组点另一项自动切换 · 右键单选）" aria-pressed="${isSel}">
                <div class="fw-ing-top">
                  <span class="fw-ing-name">${isSel ? '✓ ' : ''}${esc(r.name)}</span>
                  <span class="fw-tag ${isSel ? (isShield ? 'is-fresh' : 'is-hot') : ''}">${isShield ? '护盾' : '止盈'}</span>
                </div>
                <div class="fw-ing-note">${esc(r.note)}</div>
              </button>`;
            }).join('')}
          </div>
        </div>`;
      }).join('')}
    </div>
  </div>`;
}

export function renderExitHealthStrip(exitAblation, scope, horizonDays, esc) {
  const ab = exitAblation?.[scope] || exitAblation?.full;
  if (!ab || !Number(ab.n)) return '';
  const h = Number(horizonDays) || 20;
  const ddCut = Number(ab.dd_cut_pct || 0);
  const lift = Number(ab.net_exit_lift_pct || 0);
  const reg5 = Number(ab.regret5_pct || 0);
  const sav3 = Number(ab.save3_pct || 0);

  return `<div class="fw-exit-health" data-fw-panel="exit-health">
    <div class="fw-ctrl-row" style="justify-content:space-between">
      <b style="font-size:0.75rem;color:var(--fg-strong)">🛡️ 离场风控体检（同批保留 N=${ab.n} 笔 · 对照死拿 ${h} 日）</b>
      <span class="fw-tag ${lift > 0 ? 'is-hot' : (ddCut >= 2.0 ? 'is-fresh' : 'is-warn')}">离场边际 ${fmtSigned(lift)} · 日效 ${fmtSigned(ab.exit_bps_per_day, 1, 'bp/天')}</span>
    </div>
    <div class="fw-kpis">
      <div class="fw-kpi">
        <span>平均占仓与盈亏比</span>
        <b class="fw-num">${Number(ab.fixed_hold_days || h).toFixed(1)}天 → ${Number(ab.avg_hold_days || h).toFixed(1)}天</b>
        <span>提前离场 ${Number(ab.early_exit_rate_pct || 0).toFixed(1)}% · 盈亏比 ${Number(ab.fixed_payoff || 0).toFixed(2)}→<b>${Number(ab.exit_payoff || 0).toFixed(2)}</b></span>
      </div>
      <div class="fw-kpi">
        <span>1x 盯市回撤与仓位</span>
        <b class="${ddCut >= 0 ? 'fw-up' : 'fw-down'}">${Number(ab.fixed_mtm_dd_pct || 0).toFixed(1)}% → ${Number(ab.exit_mtm_dd_pct || 0).toFixed(1)}%</b>
        <span>压降 ${fmtSigned(ddCut, 1)} · 均仓 ${Number(ab.avg_invested_pct || 0).toFixed(0)}% · 收益回撤比 ${Number(ab.fixed_calmar_1x || 0).toFixed(2)}→<b>${Number(ab.exit_calmar_1x || 0).toFixed(2)}</b></span>
      </div>
      <div class="fw-kpi">
        <span>避险挽回 vs 卖飞主升</span>
        <b class="${sav3 >= reg5 && reg5 <= 22 ? 'fw-up' : (reg5 > 22 ? 'fw-down' : '')}">避险 ${sav3.toFixed(1)}% / 卖飞 ${reg5.toFixed(1)}%</b>
        <span>躲过续跌 ${ab.save_count ?? 0} 笔 · 错失主升 ${ab.regret_count ?? 0} 笔${reg5 > 22 ? '（⚠️卖飞偏高）' : ''}</span>
      </div>
    </div>
    ${ab.cash_dilution_warn ? `<div class="fw-note is-warn">⚠️ 空仓摊薄提示：当前离场规则把平均持仓率压低至 ${Number(ab.avg_invested_pct || 0).toFixed(0)}% 且未提升收益回撤比，回撤缩小主要来自长时间空仓，过关门禁将自动拦截伪护盾。</div>` : ''}
  </div>`;
}

export function renderExitCompatibilityScan(exitScan, selectedExits, hDays, esc) {
  const items = exitScan?.items || [];
  if (!items.length) return '<div class="fw-dim" style="font-size:0.75rem">当前切片样本偏少，暂无离场配伍扫描数据。</div>';
  const activeSet = new Set(selectedExits || []);
  return `<table class="fw-arena-tbl">
    <thead><tr><th>离场规则(分组)</th><th>盲测均持</th><th>盲测离场边际</th><th>盲测压回撤</th><th>避险/卖飞</th><th>配伍操作</th></tr></thead>
    <tbody>${items.map((it) => {
      const inB = activeSet.has(it.exit_id);
      const lift = Number(it.oos_lift_pct || 0), ddCut = Number(it.oos_dd_cut_pct || 0);
      const good = it.fit_track === 'alpha' || it.fit_track === 'shield';
      return `<tr>
        <td><b>${esc(it.name)}</b> <span class="fw-tag ${good ? 'is-hot' : (it.fit_track === 'clash' ? 'is-warn' : '')}">${esc(it.fit_label)}</span></td>
        <td>${Number(it.oos_avg_hold_days || hDays).toFixed(1)}天 (${Number(it.oos_early_exit_rate_pct || 0).toFixed(0)}%)</td>
        <td class="${lift >= 0 ? 'fw-up' : 'fw-down'}"><b>${fmtSigned(lift)}</b></td>
        <td class="${ddCut >= 0 ? 'fw-up' : 'fw-down'}">${fmtSigned(ddCut)}</td>
        <td>${Number(it.oos_save3_pct || 0).toFixed(0)}% / <span class="${Number(it.oos_regret5_pct || 0) > 22 ? 'fw-down' : ''}">${Number(it.oos_regret5_pct || 0).toFixed(0)}%</span></td>
        <td>${inB ? '<span class="fw-tag is-fresh">✓ 已挂载</span>' : `<button type="button" class="fw-chip${good ? ' is-on' : ''}" data-fw-add-exit="${esc(it.exit_id)}">+ 一键挂载</button>`}</td>
      </tr>`;
    }).join('')}</tbody>
  </table>`;
}
