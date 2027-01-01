// factor 工作台 V1.9 · 🧭 策略分环境 × 同行战法公平擂台 PK 视图 + 五大股性池横评账单（<= 270 行）
import {
  DEFAULT_MARKET_GATES, DEFAULT_PEERS, ROLE_META,
  resolveBaseStrategyLabel, resolveIngredient,
} from './market_meta.js';
import { renderStyleSliceBar } from './shelf_view.js';

const fmtPct = (v, digits = 2, signed = true) => {
  const n = Number(v) || 0;
  return `${signed && n >= 0 ? '+' : ''}${n.toFixed(digits)}%`;
};

export function renderStyleContrastBox(contrast, activeSlice, esc) {
  const rows = contrast?.rows || [];
  if (!rows.length) return '';
  const normTxt = contrast.style_norm === 'raw_share' ? '原始重仓口径' : '同市值档公平口径';
  const bestId = contrast.best_pool_id || '';
  return `<div class="fw-basket">
    <div class="fw-dish-hd">
      <b style="color:var(--fg-strong)">🧬 同一策略 · 五大股性池横评账单（持有${contrast.horizon_days || 5}日 · ${normTxt}）</b>
      <span class="fw-dim" style="font-size:0.6875rem">点任意行可切到该池</span>
    </div>
    ${contrast.verdict ? `<div class="fw-note ${bestId ? 'is-ok' : ''}">${esc(contrast.verdict)}</div>` : ''}
    <table class="fw-arena-tbl">
      <thead><tr><th>股性池(今日)</th><th>出手笔数(天)</th><th>同池胜率</th><th>单笔超额</th><th>1x最大回撤</th></tr></thead>
      <tbody>${rows.map((r) => {
        const cur = (activeSlice || 'all') === r.pool_id;
        const isBest = bestId && bestId === r.pool_id;
        const ex = Number(r.mean_excess_pct) || 0;
        return `<tr class="${cur ? 'is-cur-row' : ''}" data-fw-style="${esc(r.pool_id)}" style="cursor:pointer" title="点击切换到【${esc(r.label)}】深入回测">
          <td><b>${cur ? '▸ ' : ''}${esc(r.label)}${isBest ? ' 🏆' : ''}</b> <span class="fw-dim fw-num">(${r.stock_count_asof ?? 0})</span></td>
          <td>${r.available === false ? '未同步' : `${r.hit_count ?? 0}笔(${r.active_days ?? 0}天)`}</td>
          <td>${r.available === false ? '—' : fmtPct(r.win_rate_pct, 1, false)}</td>
          <td class="${ex > 0 ? 'fw-up' : (ex < 0 ? 'fw-down' : '')}"><b>${r.available === false ? '—' : fmtPct(ex)}</b></td>
          <td class="fw-down">${r.available === false ? '—' : fmtPct(r.max_dd_1x_mtm_pct, 1, false)}</td>
        </tr>`;
      }).join('')}</tbody>
    </table>
  </div>`;
}

export function renderArenaMaster(st, esc) {
  const cat = st.catalog || {};
  const peers = Array.isArray(cat.peers_catalog) && cat.peers_catalog.length ? cat.peers_catalog : DEFAULT_PEERS;
  const fmap = new Map((cat.factors || []).map((f) => { const it = resolveIngredient(f); return [it.factor_id, it]; }));
  const gmap = new Map(((cat.market_gates) || DEFAULT_MARKET_GATES).map((g) => [g.gate_id, g.name]));
  const stratList = st.userStrategies?.length ? st.userStrategies : (cat.user_strategies || []);
  const hasBase = Boolean(st.baseStrategyId && st.baseStrategyId !== 'universe_default');
  const baseLbl = resolveBaseStrategyLabel(st.baseStrategyId, stratList);
  const gateDesc = (st.selectedGates || []).length ? (st.selectedGates || []).map((g) => gmap.get(g) || g).join(' + ') : '全天候';
  const basketDesc = (st.selectedFactors || []).map((id) => {
    const rk = st.factorRoles?.[id] || 'score';
    return `${ROLE_META[rk]?.icon || '🎯'}${fmap.get(id)?.ingredient_name || id}`;
  }).join(' + ');

  const ctrlHtml = `<div class="fw-ctrl-box">
    ${renderStyleSliceBar(st, esc, true)}
    <div class="fw-ctrl-row">
      <span class="fw-ctrl-lbl">参赛战法</span>
      ${[
        { id: 'basket', label: `📋 当前配方 (${hasBase ? `${baseLbl}+` : ''}${(st.selectedFactors || []).length}项条件)` },
        { id: 'builtin_peer', label: '⚔️ 面板内置战法体检' },
        { id: 'custom_signals', label: '📥 粘贴历史选股单 / 今日股池' },
      ].map((s) => `<button type="button" class="fw-chip${st.arenaSource === s.id ? ' is-on' : ''}" data-fw-arena-src="${s.id}">${esc(s.label)}</button>`).join('')}
    </div>
    ${st.arenaSource === 'basket' ? `<div class="fw-ctrl-row" style="font-size:0.75rem;color:var(--fg)">
      <span>当前参战配方：<b>${esc(baseLbl)}</b> · 闸门：<b>${esc(gateDesc)}</b> · 条件：<b>${esc(basketDesc || (hasBase ? '裸战法直接参战' : '尚未挑选条件'))}</b></span>
    </div>` : ''}
    ${st.arenaSource === 'builtin_peer' ? `<div class="fw-ctrl-row">
      <span class="fw-ctrl-lbl">选择战法</span>
      <select class="fw-sel" data-fw-arena-builtin aria-label="选择要体检的面板内置战法">
        ${peers.map((p) => `<option value="${esc(p.id)}" ${p.id === st.arenaBuiltinId ? 'selected' : ''}>${esc(p.name)} · ${esc(p.desc)}</option>`).join('')}
      </select>
    </div>` : ''}
    ${st.arenaSource === 'custom_signals' ? `<div style="display:flex;flex-direction:column;gap:0.25rem">
      <textarea class="fw-ta" data-fw-arena-txt placeholder="支持两种粘贴：① 历史选股单（每行「YYYY-MM-DD 股票代码」，满 5 个交易日即可与同行做历史环境比武）；② 仅粘今日股票代码（不带日期），自动切换为截面体质与当前大盘适配诊断。">${esc(st.arenaCustomText || '')}</textarea>
    </div>` : ''}
    <div class="fw-ctrl-row" style="justify-content:space-between">
      <div class="fw-ctrl-row">
        <span class="fw-ctrl-lbl">对标同行</span>
        <select class="fw-sel" data-fw-arena-peer aria-label="选择同场PK同行标杆">
          ${peers.map((p) => `<option value="${esc(p.id)}" ${p.id === st.arenaPeerId ? 'selected' : ''}>PK ${esc(p.name)}（${esc(p.home_zone)}头标杆）</option>`).join('')}
        </select>
        ${[5, 10, 20].map((h) => `<button type="button" class="fw-chip${st.arenaHorizon === h ? ' is-on' : ''}" data-fw-arena-h="${h}">持有${h}日</button>`).join('')}
      </div>
      <button type="button" class="fw-btn is-pri" data-fw-act="run-arena" ${st.arenaLoading ? 'disabled' : ''}>${st.arenaLoading ? '⚔️ 同池公平对账中…' : '⚔️ 开始同场比武'}</button>
    </div>
  </div>`;

  if (st.arenaLoading) {
    return `<section class="fw-card">${ctrlHtml}
      <div class="fw-theater">
        <div class="fw-th-core">⚔️ 正在同一合格股票池、T+1 涨跌停与万 18 摩擦口径下切分环境比武…</div>
        <div class="fw-dim" style="font-size:0.75rem;text-align:center">严守同池公平铁律：基准未过滤次日涨停票、跌停封死自动顺延卖出日、环境锁推荐仅用前半程样本发现。</div>
      </div>
    </section>`;
  }

  const res = st.arenaResult;
  if (!res) {
    return `<section class="fw-card">${ctrlHtml}
      <div class="fw-basket" style="padding:1rem">
        <b style="color:var(--fg-strong)">🧭 为什么要分大盘环境跟同行战法比武？</b>
        <div class="fw-dim" style="font-size:0.75rem">每个战法都有自己的主场：<b>AMV 多头区</b>增量资金进场时，<b>B2 放量突破</b>如鱼得水；一旦跌进 <b>AMV 空头区</b>还硬做突破，往往吃大面。点上方<b>「⚔️ 开始同场比武」</b>，直接看你的配方在多/震/空三态与情绪四切片下能不能跑赢同行标杆。</div>
      </div>
    </section>`;
  }

  if (res.arena_kind === 'SNAPSHOT_DIAGNOSIS') {
    const prof = res.profile_percentiles || {};
    return `<section class="fw-card">${ctrlHtml}
      <div class="fw-basket">
        <div class="fw-dish-hd">
          <b style="color:var(--fg-strong)">${esc(res.verdict_title)}</b>
          <span class="fw-tag is-warn">防后视镜 · 今日截面体质诊断（匹配 ${res.matched_stocks ?? 0} 只）</span>
        </div>
        <div style="font-size:0.75rem;color:var(--fg)">${esc(res.advice)}</div>
        <div class="fw-bar-list" style="margin-top:0.25rem">
          ${Object.entries(prof).map(([k, v]) => `<div class="fw-bar-row">
            <span>${esc(k)}</span>
            <div class="fw-bar-track"><i class="fw-bar-fill ${Number(v) >= 55 ? 'is-up' : ''}" style="width:${Math.min(100, Math.max(4, Number(v) || 0))}%"></i></div>
            <span class="fw-num" style="text-align:right">${Number(v || 0).toFixed(1)}%分位</span>
          </div>`).join('')}
        </div>
      </div>
    </section>`;
  }

  const zonesHtml = (res.amv_zones || []).map((z) => {
    const my = z.my || {}, rp = z.role_peer || {}, fp = z.focus_peer || {};
    const samePeer = rp.peer_id === fp.peer_id;
    return `<div class="fw-basket">
      <div class="fw-dish-hd">
        <b>${esc(z.zone_title)} <span class="fw-dim fw-num" style="font-weight:400;font-size:0.6875rem">· 环境共 ${my.env_days ?? 0} 天</span></b>
        <span class="fw-stamp" data-tone="${esc(z.tone)}">${esc(z.stamp)}</span>
      </div>
      <table class="fw-arena-tbl">
        <thead><tr><th>同场选手（同池T+1持有${res.horizon_days}日）</th><th>出手天数/笔数</th><th>单笔扣费超额</th><th>跑赢基准胜率</th><th>大跌暴雷(≤-7%)</th></tr></thead>
        <tbody>
          <tr>
            <td><b>🎯 ${esc(res.strategy_label)}</b></td>
            <td>${my.active_days ?? 0}天 / ${my.hit_count ?? 0}笔</td>
            <td class="${Number(my.mean_excess_pct) > 0 ? 'fw-up' : 'fw-down'}"><b>${fmtPct(my.mean_excess_pct)}</b></td>
            <td>${fmtPct(my.win_rate_pct, 1, false)}</td>
            <td class="${Number(my.crash_rate_pct) >= 12 ? 'fw-down' : ''}">${fmtPct(my.crash_rate_pct, 1, false)}</td>
          </tr>
          <tr>
            <td>🛡️ 该区标杆 · ${esc(rp.peer_name)}</td>
            <td>${rp.active_days ?? 0}天 / ${rp.hit_count ?? 0}笔</td>
            <td class="${Number(rp.mean_excess_pct) > 0 ? 'fw-up' : 'fw-down'}">${fmtPct(rp.mean_excess_pct)}</td>
            <td>${fmtPct(rp.win_rate_pct, 1, false)}</td>
            <td>${fmtPct(rp.crash_rate_pct, 1, false)}</td>
          </tr>
          ${samePeer ? '' : `<tr>
            <td>⚔️ 指定对标 · ${esc(fp.peer_name)}</td>
            <td>${fp.active_days ?? 0}天 / ${fp.hit_count ?? 0}笔</td>
            <td class="${Number(fp.mean_excess_pct) > 0 ? 'fw-up' : 'fw-down'}">${fmtPct(fp.mean_excess_pct)}</td>
            <td>${fmtPct(fp.win_rate_pct, 1, false)}</td>
            <td>${fmtPct(fp.crash_rate_pct, 1, false)}</td>
          </tr>`}
        </tbody>
      </table>
    </div>`;
  }).join('');

  const slicesHtml = `<div class="fw-slice-grid">${(res.sentiment_slices || []).map((s) => {
    const me = s.my || {};
    const beat = Number(me.mean_excess_pct) >= Number(s.peer_mean_excess_pct);
    return `<div class="fw-blayer" style="padding:0.5rem 0.625rem">
      <div class="fw-dish-hd">
        <b style="font-size:0.75rem;color:var(--fg-strong)">${esc(s.title)}</b>
        <span class="fw-num fw-dim" style="font-size:0.6875rem">出手 ${me.active_days ?? 0}/${me.env_days ?? 0} 天</span>
      </div>
      <div class="fw-ctrl-row fw-num" style="justify-content:space-between;font-size:0.75rem">
        <span>我的超额 <b class="${Number(me.mean_excess_pct) > 0 ? 'fw-up' : 'fw-down'}">${fmtPct(me.mean_excess_pct)}</b></span>
        <span class="fw-dim">vs ${esc(s.peer_name)} ${fmtPct(s.peer_mean_excess_pct)} ${Number(me.mean_excess_pct) > 0 && beat && me.active_days >= 10 ? '🏆' : ''}</span>
      </div>
    </div>`;
  }).join('')}</div>`;

  return `<section class="fw-card">
    ${ctrlHtml}
    <div class="fw-ctrl-row" style="justify-content:space-between">
      <b style="color:var(--fg-strong)">🏟️ AMV 多/震/空三态 × 同行战法公平对账（耗时 ${res.elapsed_ms ?? '—'}ms）</b>
      <span class="fw-dim" style="font-size:0.6875rem">统一扣万 18 摩擦 · 次日一字涨停禁买 · 跌停顺延卖出</span>
    </div>
    ${zonesHtml}
    <b style="color:var(--fg-strong);font-size:0.75rem">🌡️ 情绪综合温度与恐慌广度四格战术切片</b>
    ${slicesHtml}
  </section>`;
}

export function renderArenaInspector(st, esc) {
  const cur = st.arenaResult?.current_market || st.catalog?.current_market || {};
  const res = st.arenaResult;
  const dl = res?.discipline_ledger;
  const meterHtml = `<div class="fw-basket">
    <b style="color:var(--fg-strong)">📡 当前截面大盘与情绪仪表（截止 ${esc(st.catalog?.asof || '—')}）</b>
    <div class="fw-kpis">
      <div class="fw-kpi"><span>全A·AMV状态</span><b class="${cur.amv_state === '多' ? 'fw-up' : (cur.amv_state === '空' ? 'fw-down' : 'fw-warn')}">AMV ${esc(cur.amv_state || '震')}头区</b></div>
      <div class="fw-kpi" title="由涨跌停接力分与市场广度分合成的情绪综合温度"><span>情绪综合温度</span><b>${cur.thermo_score ?? '—'}°</b></div>
      <div class="fw-kpi"><span>二级行业多头广度</span><b>${cur.l2_breadth_pct ?? '—'}%</b></div>
    </div>
    <div class="fw-ctrl-row fw-num" style="justify-content:space-between;font-size:0.6875rem;color:var(--dim)">
      <span>恐慌广度分 <b>${cur.panic_score ?? '—'}</b></span>
      <span>上涨家数 <b>${cur.up_count ?? '—'}</b></span>
      <span>大盘20日线 <b>${cur.above_ma20 ? '线上' : '线下'}</b></span>
      <span>MACD <b>${cur.macd_above_water ? '水上' : '水下'}</b></span>
    </div>
  </div>`;

  if (!dl) {
    return `<aside class="fw-card fw-dock">${meterHtml}
      <div class="fw-dim" style="padding:1.25rem 0.75rem;text-align:center">
        在左侧完成历史环境比武后，这里会自动生成<b>「管住手增益账单」</b>（对比全天候硬做 vs 焊上环境锁后的超额与暴雷率，并校验后半程未见盲测期），支持一键把推荐环境锁焊回配方。
      </div>
    </aside>`;
  }

  const unc = dl.unconditional || {}, gat = dl.gated || {};
  const oosUnc = dl.oos_unconditional || { active_days: '—', mean_excess_pct: dl.oos_unconditional_excess_pct, crash_rate_pct: 0, max_dd_pct: 0 };
  const oosGat = dl.oos_gated || { active_days: dl.oos_active_days ?? 0, mean_excess_pct: dl.oos_gated_excess_pct, crash_rate_pct: 0, max_dd_pct: 0 };
  const staleArena = Boolean(st.arenaDirty);
  return `<aside class="fw-card fw-dock">
    ${meterHtml}
    <div class="fw-basket">
      <div class="fw-dish-hd">
        <b style="color:var(--fg-strong)">🧾 管住手增益账单（前半程发现环境锁 → 后半程纯盲测验真）</b>
        ${staleArena ? '<span class="fw-tag is-warn">参数已变 · 待重跑比武</span>' : ''}
      </div>
      <div class="fw-kpis" style="grid-template-columns:repeat(2,minmax(0,1fr))">
        <div class="fw-kpi">
          <span>后半程盲测 · 全天候 (N=${oosUnc.active_days ?? '—'}天)</span>
          <b class="${Number(oosUnc.mean_excess_pct) > 0 ? 'fw-up' : 'fw-down'}">单笔 ${fmtPct(oosUnc.mean_excess_pct)}</b>
          <span>暴雷率 ${fmtPct(oosUnc.crash_rate_pct, 1, false)} · 全段N=${unc.active_days ?? 0}天(${fmtPct(unc.mean_excess_pct)})</span>
        </div>
        <div class="fw-kpi">
          <span>后半程盲测 · 焊上环境锁 (N=${oosGat.active_days ?? 0}天)</span>
          <b class="${Number(oosGat.mean_excess_pct) > 0 ? 'fw-up' : 'fw-down'}">单笔 ${fmtPct(oosGat.mean_excess_pct)}</b>
          <span>暴雷率 ${fmtPct(oosGat.crash_rate_pct, 1, false)} · 全段N=${gat.active_days ?? 0}天(${fmtPct(gat.mean_excess_pct)})</span>
        </div>
      </div>
      <div class="fw-guard ${dl.oos_verified ? 'is-pass' : 'is-bad'}">
        ${dl.oos_verified ? '✓ 后半程盲测正超额且优于无锁' : '⚠️ 后半程盲测未转正或样本偏薄'} (N=${dl.oos_active_days ?? 0}天)：单笔超额 ${fmtPct(dl.oos_unconditional_excess_pct)} → ${fmtPct(dl.oos_gated_excess_pct)}
      </div>
      <div style="font-size:0.75rem;color:var(--fg)">${esc(dl.summary_text)}</div>
      <div class="fw-ctrl-row">
        <span class="fw-dim" style="font-size:0.6875rem">推荐环境总闸门：</span>
        ${(dl.recommended_gate_names || []).map((nm) => `<span class="fw-tag is-warn">🚦 ${esc(nm)}</span>`).join('')}
      </div>
      <button type="button" class="fw-btn is-cta" data-fw-act="apply-arena-lock" ${staleArena ? 'disabled' : ''}>${staleArena ? '⚠️ 参数已变 · 请先重新点击左侧开始比武' : '🔒 焊上这套环境锁回配方检查单'}</button>
    </div>
    ${renderStyleContrastBox(res?.style_contrast, res?.style_slice || st.styleSlice, esc)}
  </aside>`;
}
