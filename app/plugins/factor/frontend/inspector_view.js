// factor 工作台 V1 · 右栏 42%（准入灯带 + 6核心指标 + 纯SVG三视图切换 + <=1.5KB零裸码pet_card预览与打包道场投喂台）
import { esc } from './workbench_view.js';

const SLOT_LABELS = [
  { id: 'pool_filter', label: '初筛池过滤 (pool_filter)' },
  { id: 'wake_trigger', label: '唤醒门控触发 (wake_trigger)' },
  { id: 'size_multiplier', label: '仓位乘数缩放 (size_multiplier)' },
  { id: 'risk_veto', label: '高危风控否决 (risk_veto)' },
];

const GATE_TEXT = {
  PASS: 'PASS · 五重防过拟合门禁通过（可送入盲测道场）',
  WARN_OVERFIT: 'WARN_OVERFIT · 有效但累计试错 DSR 缩水告警',
  FAIL: 'FAIL · 未达截面 IC / 扣费超额 / 共线正交门槛',
};

function buildPolyline(series, minV, maxV, w, h, padX, padY) {
  const n = series.length;
  if (n < 2) return '';
  const span = Math.max(1e-6, maxV - minV);
  const pts = [];
  for (let i = 0; i < n; i += 1) {
    const x = padX + ((w - padX * 2) * i) / (n - 1);
    const v = Number(series[i]);
    const y = padY + (h - padY * 2) * (1 - ((isFinite(v) ? v : 1) - minV) / span);
    pts.push(`${x.toFixed(1)},${y.toFixed(1)}`);
  }
  return pts.join(' ');
}

function renderNavSvg(curves, qTerm) {
  const qNavs = curves?.q_navs || [];
  const exNav = curves?.excess_nav || [];
  if (!qNavs.length || !exNav.length) {
    return `<div class="fw-dim" style="padding:1.25rem;text-align:center">勾选左侧可用因子后自动绘制 5 分层扣费净值与 Top 组超额曲线</div>`;
  }
  const q1 = qNavs[0] || [];
  const q3 = qNavs[2] || [];
  const q5 = qNavs[qNavs.length - 1] || [];
  const allVals = [...q1, ...q3, ...q5, ...exNav, 1.0].filter((v) => isFinite(v));
  const minV = Math.min(...allVals) * 0.992;
  const maxV = Math.max(...allVals) * 1.008;
  const w = 460;
  const h = 176;
  const px = 14;
  const py = 14;
  const yBase = py + (h - py * 2) * (1 - (1.0 - minV) / Math.max(1e-6, maxV - minV));
  const dates = curves?.dates || [];
  const dStart = dates[0] || '';
  const dEnd = dates[dates.length - 1] || '';

  return `<svg class="fw-svg" viewBox="0 0 ${w} ${h}" role="img" aria-label="五分层扣费净值与Top组超额曲线">
    <line x1="${px}" y1="${yBase.toFixed(1)}" x2="${w - px}" y2="${yBase.toFixed(1)}" stroke="var(--line)" stroke-dasharray="4 3" stroke-width="1"/>
    <polyline fill="none" stroke="var(--down-solid)" stroke-width="1.35" opacity="0.82" points="${buildPolyline(q1, minV, maxV, w, h, px, py)}"/>
    <polyline fill="none" stroke="var(--chart-ref)" stroke-width="1.2" opacity="0.7" points="${buildPolyline(q3, minV, maxV, w, h, px, py)}"/>
    <polyline fill="none" stroke="var(--up-solid)" stroke-width="2.1" points="${buildPolyline(q5, minV, maxV, w, h, px, py)}"/>
    <polyline fill="none" stroke="var(--chart-1)" stroke-width="1.9" stroke-dasharray="5 2" points="${buildPolyline(exNav, minV, maxV, w, h, px, py)}"/>
    <text x="${px}" y="${h - 2}" fill="var(--dim)" font-size="11">${esc(dStart)}</text>
    <text x="${w - px}" y="${h - 2}" fill="var(--dim)" font-size="11" text-anchor="end">${esc(dEnd)}</text>
  </svg>
  <div class="fw-ctrl-row" style="justify-content:space-between;font-size:0.6875rem">
    <span class="fw-dim">实线红:Q5多头 · 虚线蓝:敞口超额 · 绿:Q1空头（均已扣 18bps 双边摩擦）</span>
    <span class="fw-num">Q1→Q5累计: ${(qTerm || []).map((v, i) => `Q${i + 1}:${(Number(v) * 100).toFixed(1)}%`).join(' ')}</span>
  </div>`;
}

function renderRegimeIcBars(ev, catalog) {
  const regMap = ev?.metrics?.regime_ic || {};
  const enabledSet = new Set(ev?.enabled_regimes || []);
  const regs = catalog?.regimes || [];
  const maxIc = Math.max(0.05, ...Object.values(regMap).map((v) => Math.abs(Number(v?.ic_mean) || 0)));
  return `<div class="fw-bar-list">${regs.map((r) => {
    const info = regMap[r.id];
    const ic = Number(info?.ic_mean) || 0;
    const wPct = Math.min(100, Math.round((Math.abs(ic) / maxIc) * 100));
    const on = enabledSet.has(r.id);
    return `<div class="fw-bar-row" style="${on ? '' : 'opacity:0.48'}">
      <span>${on ? '●' : '○'} ${esc(r.label)}</span>
      <div class="fw-bar-track"><i class="fw-bar-fill ${ic >= 0 ? 'is-up' : 'is-down'}" style="width:${info ? wPct : 0}%"></i></div>
      <span class="fw-num" style="text-align:right">${info ? `${ic >= 0 ? '+' : ''}${ic.toFixed(4)}` : '样本<5'}</span>
    </div>`;
  }).join('')}</div>`;
}

function renderDecayAndAudit(ev) {
  const dec = ev?.ic_decay || {};
  const aud = ev?.tradability_audit || {};
  const m = ev?.metrics || {};
  const maxD = Math.max(0.05, ...Object.values(dec).map((v) => Math.abs(Number(v) || 0)));
  return `<div class="fw-bar-list">
    ${['1', '5', '10', '20'].map((h) => {
      const v = Number(dec[h]) || 0;
      const wPct = Math.min(100, Math.round((Math.abs(v) / maxD) * 100));
      return `<div class="fw-bar-row">
        <span>T+1持 ${h} 日 IC</span>
        <div class="fw-bar-track"><i class="fw-bar-fill ${v >= 0 ? 'is-up' : 'is-down'}" style="width:${wPct}%"></i></div>
        <span class="fw-num" style="text-align:right">${v >= 0 ? '+' : ''}${v.toFixed(4)}</span>
      </div>`;
    }).join('')}
    <div class="fw-ctrl-row fw-num" style="justify-content:space-between;padding-top:0.375rem;border-top:1px dashed var(--line-soft);font-size:0.6875rem;color:var(--dim)">
      <span>涨停禁买率 <b>${(Number(aud.blocked_buy_ratio || 0) * 100).toFixed(2)}%</b></span>
      <span>跌停延期率 <b>${(Number(aud.delayed_sell_ratio || 0) * 100).toFixed(2)}%</b></span>
      <span>平均在仓率 <b>${(Number(aud.avg_invested_share || 0) * 100).toFixed(1)}%</b></span>
      <span>年单边换手 <b>${Number(m.ann_one_way_turnover || 0).toFixed(1)}x</b></span>
    </div>
  </div>`;
}

export function buildDefaultHypothesis(st) {
  const fmap = new Map((st.catalog?.factors || []).map((f) => [f.factor_id, f]));
  const names = st.selectedFactors.slice(0, 3).map((id) => fmap.get(id)?.cn_name || id);
  const regLabels = (st.catalog?.regimes || [])
    .filter((r) => st.enabledRegimes.includes(r.id))
    .map((r) => r.label)
    .slice(0, 3);
  if (!names.length) return '';
  return `在${regLabels.join('/')}环境下，共振组合【${names.join(' + ')}】在PIT≥40亿活跃池T+1开盘持有${st.horizonDays}日具备显著扣费正超额。`;
}

export function renderInspectorPane(st) {
  const ev = st.evalResult;
  const cat = st.catalog || {};
  const pets = cat.pets || [];
  const inReplay = !!cat.is_replay;

  if (!ev) {
    return `<aside class="fw-card fw-dock">
      <div class="fw-dim" style="padding:1.5rem 0.75rem;text-align:center">
        ${st.evaluating ? '正在执行纯 NumPy 横截面去极值、行业市值中性化与 T+1 分批队列回测…' : '请在左侧勾选 1–5 个可用因子，秒级生成准入红绿灯、扣费分层曲线与宠物战术基因卡。'}
      </div>
    </aside>`;
  }

  const m = ev.metrics || {};
  const gate = ev.status_gate || 'FAIL';
  const mdText = String(ev.pet_card_md || '');
  const mdBytes = typeof TextEncoder !== 'undefined' ? new TextEncoder().encode(mdText).length : mdText.length;
  const curPet = pets.find((p) => p.pet_name === st.ownerPet) || pets[0] || null;
  const fmap = new Map((cat.factors || []).map((f) => [f.factor_id, f]));
  const outsideFams = curPet
    ? st.selectedFactors
        .map((id) => fmap.get(id)?.family)
        .filter((fam) => fam && !(curPet.allowed_families || []).includes(fam))
    : [];
  const overCap3 = st.selectedFactors.length > 3;

  return `<aside class="fw-card fw-dock">
    <div class="fw-gate-strip" data-gate="${esc(gate)}">
      <b>${esc(GATE_TEXT[gate] || gate)}</b>
      <span class="fw-num" style="font-size:0.6875rem">${esc(ev.pack_id)} · ${ev.elapsed_ms ?? '—'}ms</span>
    </div>

    <div class="fw-kpis">
      <div class="fw-kpi"><span>截面 RankIC (胜率)</span><b class="${Number(m.ic_mean) >= 0.03 ? 'fw-up' : ''}">${Number(m.ic_mean) >= 0 ? '+' : ''}${Number(m.ic_mean || 0).toFixed(4)} (${(Number(m.ic_pos_rate || 0) * 100).toFixed(0)}%)</b></div>
      <div class="fw-kpi"><span>年化 ICIR</span><b>${Number(m.icir_ann) >= 0 ? '+' : ''}${Number(m.icir_ann || 0).toFixed(2)}</b></div>
      <div class="fw-kpi"><span>Newey-West t</span><b>${Number(m.nw_t_stat) >= 0 ? '+' : ''}${Number(m.nw_t_stat || 0).toFixed(2)}</b></div>
      <div class="fw-kpi"><span>Top组扣费年化超额</span><b class="${Number(m.ann_excess_return) > 0 ? 'fw-up' : 'fw-down'}">${Number(m.ann_excess_return) >= 0 ? '+' : ''}${(Number(m.ann_excess_return || 0) * 100).toFixed(2)}%</b></div>
      <div class="fw-kpi"><span>超额最大回撤</span><b class="fw-down">${(Number(m.excess_max_dd || 0) * 100).toFixed(2)}%</b></div>
      <div class="fw-kpi"><span>缩水夏普 DSR (N=${m.n_trials ?? 1})</span><b class="${Number(m.dsr) >= 0.9 ? 'fw-up' : 'fw-warn'}">${Number(m.dsr || 0).toFixed(3)}</b></div>
    </div>

    <div class="fw-viz-box">
      <div class="fw-ctrl-row">
        ${[
          { id: 'nav', label: '5分层扣费净值 & 超额' },
          { id: 'regime', label: '情绪六态条件IC' },
          { id: 'decay', label: '1-20日衰减与成交审计' },
        ].map((t) => `<button type="button" class="fw-chip${st.vizTab === t.id ? ' is-on' : ''}" data-fw-viz="${t.id}">${esc(t.label)}</button>`).join('')}
      </div>
      ${st.vizTab === 'regime' ? renderRegimeIcBars(ev, cat) : (st.vizTab === 'decay' ? renderDecayAndAudit(ev) : renderNavSvg(ev.curves, ev.q_terminal_returns))}
    </div>

    <div class="fw-pet-box">
      <div class="fw-ctrl-row" style="justify-content:space-between">
        <b style="font-size:0.75rem;color:var(--fg-strong)">标准战术基因卡预览（pet_card.md）</b>
        <span class="fw-num fw-dim" style="font-size:0.6875rem">${mdBytes} / 1536 B · 零裸码校验 ✓</span>
      </div>
      <pre class="fw-md-pre">${esc(mdText)}</pre>
      <div class="fw-form-row">
        <select class="fw-sel" data-fw-pet-sel aria-label="选择目标伴侣宠物">
          ${pets.map((p) => `<option value="${esc(p.pet_name)}" ${p.pet_name === st.ownerPet ? 'selected' : ''}>${esc(p.pet_name)} · ${esc(p.style_title)}</option>`).join('')}
        </select>
        <select class="fw-sel" data-fw-slot-sel aria-label="选择战术挂载槽位">
          ${SLOT_LABELS.map((s) => `<option value="${s.id}" ${s.id === st.equipSlot ? 'selected' : ''}>${esc(s.label)}</option>`).join('')}
        </select>
      </div>
      <div class="fw-form-row">
        <input type="text" class="fw-inp" data-fw-hypo maxlength="280" placeholder="输入可证伪战术假设（≤280字）" value="${esc(st.hypothesis || buildDefaultHypothesis(st))}"/>
      </div>
      ${(outsideFams.length || overCap3) ? `<div class="fw-warn" style="font-size:0.6875rem">
        ${overCap3 ? '宠物单卡防过拟合上限为 3 个因子；' : ''}${outsideFams.length ? `${esc(curPet?.pet_name)} 人设亲和子空间不含 [${esc([...new Set(outsideFams)].join(', '))}]，送道场前请换亲和宠物或调整因子。` : ''}
      </div>` : ''}
      <div class="fw-form-row" style="justify-content:flex-end">
        <button type="button" class="fw-btn is-pri" data-fw-act="pack-fpack" ${inReplay || st.savingPack ? 'disabled' : ''}>${st.savingPack ? '封装中…' : '封装 .fpack 包'}</button>
        <button type="button" class="fw-btn is-ok" data-fw-act="send-dojo" ${inReplay || st.sendingDojo || overCap3 || outsideFams.length > 0 ? 'disabled' : ''} title="晚间/模拟结算提交假设并自动跑满 3 场历史盲测道场毕业考">${st.sendingDojo ? '道场考核中…' : '送入盲测道场'}</button>
      </div>
    </div>
  </aside>`;
}
