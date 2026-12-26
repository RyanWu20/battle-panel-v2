// sector 工作台 v2.0 · 右侧常驻赛道/板块解剖舱（Master-Detail 免弹窗，<= 420 行，零裸色、零 6 位代码裸露）
import { el, esc } from './board.js';
import { openConceptJump } from './board_ui.js';
import {
  LV_TAG, SCALE_A, ensureScore, attachScore, ensurePerfectChart, attachPerfectChart,
  getPerfectChartState, conceptMatchesFor, pcStampHtml,
} from './detail_render.js';

const LC_CN = {
  EMERGING: ['lc-emerging', '起势萌芽'],
  MAIN_UP: ['lc-main_up', '主升发酵'],
  BENIGN_PULLBACK: ['lc-benign_pullback', '良性回调'],
  CROWDED_WARN: ['lc-crowded_warn', '高位拥挤预警'],
  TRUE_BROKEN: ['lc-true_broken', '精准避坑C'],
};
const BUY_SIG_SET = new Set(['B1_W', 'B1_Y', 'TOP_RES', 'B2', 'LP_EMO', 'LP_TREND', 'DB_TECH', 'WEEK_B1', '周']);
const SIG_SHORT = { B1_W: 'B1', B1_Y: 'B1阳', TOP_RES: '砖首', B2: 'B2', LP_EMO: '龙回踩', LP_TREND: '强回踩', DB_TECH: '双底', WEEK_B1: '周B1', '周': '周B1' };

const fmtPct = (v, u = '%') => (v == null || !isFinite(Number(v)) ? '—' : `${Number(v) > 0 ? '+' : ''}${Number(v).toFixed(2)}${u}`);
const clsNum = (v) => (v == null || !isFinite(Number(v)) ? 'flat' : (Number(v) > 0 ? 'up' : (Number(v) < 0 ? 'dn' : 'flat')));
const code6Of = (s) => String(s || '').split('.')[0].replace(/^(?:sh|sz|bj)/i, '');
const cleanStockName = (nm, fallbackCode) => {
  const raw = String(nm || '').trim();
  if (!raw || /^\d{6}(?:\.[A-Z]{2})?$/i.test(raw)) return '成分标的';
  return raw.replace(/\s*\(?\d{6}(?:\.[A-Z]{2})?\)?\s*$/i, '').trim() || raw || String(fallbackCode || '');
};

function candidateSubSectors(sel) {
  if (!sel) return [];
  if (sel.kind === 'theme') {
    const th = sel.data || {};
    const out = [];
    for (const [lv, arr] of [['L2', th.l2_sectors], ['L3', th.l3_sectors], ['CONCEPT', th.core_concepts]]) {
      for (const s of (arr || [])) if (s?.code) out.push({ code: s.code, name: s.name || s.code, level: lv, score: s.score, grade: s.grade, pct: s.pct });
    }
    return out;
  }
  const s = sel.data || {};
  return s.code ? [{ code: s.code, name: s.name || s.code, level: s.level || 'L2', score: s.mainline_score, grade: s.grade, pct: s.pct }] : [];
}

function resolveActiveSub(c, sel) {
  const subs = candidateSubSectors(sel);
  if (!subs.length) return null;
  if (c._ispSubCode) {
    const hit = subs.find((x) => x.code === c._ispSubCode);
    if (hit) return hit;
  }
  return subs[0];
}

function renderPulseBars(sr) {
  const box = el('div', { class: 'isp-sec' });
  const dates = Array.isArray(sr?.dates) ? sr.dates : [];
  const amv = Array.isArray(sr?.amv) ? sr.amv : [];
  const hd = el('div', { class: 'isp-sec-hd' });
  hd.append(el('span', null, '近 8 日活跃市值量价脉冲'), el('span', { class: 'isp-sec-sub' }, dates.length ? `${String(dates[Math.max(0, dates.length - 8)] || '').slice(5)} → ${String(dates[dates.length - 1] || '').slice(5)}` : '日频环比'));
  box.append(hd);

  const pts = [];
  for (let i = Math.max(1, amv.length - 8); i < amv.length; i++) {
    const a1 = amv[i], a0 = amv[i - 1];
    if (a1 == null || a0 == null || a0 <= 0) continue;
    pts.push({ date: dates[i] || '', pct: ((a1 / a0) - 1) * 100, amvYi: a1 / SCALE_A });
  }
  if (!pts.length) {
    box.append(el('div', { class: 'rb-empty' }, '暂无近 8 日脉冲序列（待接口返回或交易日不足）'));
    return box;
  }
  const maxAbs = Math.max(1.5, ...pts.map((p) => Math.abs(p.pct)));
  const grid = el('div', { class: 'isp-pulse-bars', role: 'img', 'aria-label': '近8日活跃市值脉冲柱状图' });
  pts.forEach((p, idx) => {
    const hPct = Math.max(12, Math.round((Math.abs(p.pct) / maxAbs) * 100));
    const dir = p.pct > 0.05 ? 'is-up' : (p.pct < -0.05 ? 'is-dn' : 'is-flat');
    const col = el('div', { class: 'isp-pcol', title: `${p.date} · 活跃市值 ${p.amvYi.toFixed(1)}亿（环比 ${fmtPct(p.pct)}）` });
    col.append(
      el('span', { class: `isp-pval ${clsNum(p.pct)}` }, `${p.pct > 0 ? '+' : ''}${p.pct.toFixed(1)}%`),
      el('div', { class: 'isp-ptrack', html: `<i class="isp-pbar ${dir}" style="height:${hPct}%"></i>` }),
      el('span', { class: 'isp-pdt' }, idx === pts.length - 1 ? String(p.date).slice(5) : `T-${pts.length - 1 - idx}`),
    );
    grid.append(col);
  });
  box.append(grid);
  return box;
}

function renderDiffusionAudit(sel, sr, ct) {
  const d = sel?.data || {};
  const isTheme = sel?.kind === 'theme';
  const amvPct = sr?.amv_pct ?? ct?.amv_pct ?? null;
  const realPct = sr?.real_pct ?? ct?.px_pct ?? (isTheme ? d.theme_pct : d.pct) ?? null;
  const exBreadth = d.ex_topK_breadth != null ? `${(Number(d.ex_topK_breadth) * 100).toFixed(0)}%` : (ct?.struct?.breadth != null ? `${Number(ct.struct.breadth).toFixed(0)}%（全成分）` : '—');
  const effN = ct?.struct?.eff_n != null ? `${Number(ct.struct.eff_n).toFixed(1)} 只` : '—';
  const nCalc = ct?.struct?.n_calc != null ? `${ct.struct.n_calc} 只` : (sr?.n_members != null ? `${sr.n_members} 只` : '—');
  const crowdTxt = d.crowd_score != null ? `${Number(d.crowd_score).toFixed(0)}${d.crowd_warn ? ' (预警)' : ''}` : '—';
  const top1Txt = ct?.struct?.top1 != null ? `${Number(ct.struct.top1).toFixed(1)}%` : '—';

  const sec = el('div', { class: 'isp-sec' });
  sec.append(el('div', { class: 'isp-sec-hd', html: '<span>去头真扩散 vs 伪繁荣对账格</span><span class="isp-sec-sub">防独苗虚胖 · 验梯队厚度</span>' }));
  const g = el('div', { class: 'isp-audit-grid' });
  const addKv = (k, vHtml, tip) => g.append(el('div', { class: 'isp-kv', title: tip, html: `<span class="isp-k">${esc(k)}</span><div class="isp-v">${vHtml}</div>` }));
  addKv('活跃涨跌 / 指数涨跌', `<span class="${clsNum(amvPct)}">${esc(fmtPct(amvPct))}</span> <span style="color:var(--dim)">/</span> <span class="${clsNum(realPct)}">${esc(fmtPct(realPct))}</span>`, '左为0AMV活跃市值涨跌，右为板块真实指数涨跌；活跃>指数代表资金暗中扩容');
  addKv('去头广度（剔除前3龙头）', `<span>${esc(exBreadth)}</span>`, '剔除前3大贡献股后的后排成分上涨占比；>=55%代表真扩散而非独苗绑架');
  addKv('有效出力股 (1/HHI) / 参与数', `<span>${esc(effN)}</span> <span style="color:var(--dim)">/</span> <span>${esc(nCalc)}</span>`, '1/HHI 衡量实际发力股票等效只数；数值越接近参与成分数，合力越扎实');
  addKv('4因子拥挤分 / Top1单股占比', `<span class="${d.crowd_warn ? 'up' : ''}">${esc(crowdTxt)}</span> <span style="color:var(--dim)">/</span> <span>${esc(top1Txt)}</span>`, '4因子拥挤灯亮或 Top1 单股贡献 >45% 时警惕冲高派发与独苗补跌');
  sec.append(g);
  return sec;
}

function mergeRoleBuckets(sel, memRows) {
  const d = sel?.data || {};
  const pcBadges = getPerfectChartState()?.badges || {};
  const byC6 = new Map();
  for (const r of (memRows || [])) {
    const c6 = code6Of(r.stock_code);
    if (c6) byC6.set(c6, r);
  }
  const mkEntry = (c6, baseName, mem, extra = {}) => {
    const m = mem || byC6.get(c6) || {};
    const fullCode = m.stock_code || extra.code || c6;
    const nm = cleanStockName(m.stock_name || baseName, c6);
    const v6 = m._ds ?? extra.v6 ?? null;
    const pct = m.real_pct ?? extra.pct ?? null;
    const amtYi = m.amt_avg != null ? (m.amt_avg / SCALE_A) : (m.amt != null ? (m.amt / SCALE_A) : null);
    const flowYi = m.main_flow != null ? (m.main_flow / 10000) : null;
    const sigs = Array.isArray(m.sigs) ? m.sigs : [];
    const pc = m._pc || pcBadges[c6] || null;
    const isMicro = !!(extra.isMicro || m.role?.is_micro_cap);
    return { c6, fullCode, name: nm, v6, grade: m._dg || '', pinch: m._dpinch || '', pct, amtYi, flowYi, sigs, pc, _pc: pc, _pc_res: m._pc_res, isMicro, note: extra.note || '' };
  };

  const mids = [], leaders = [], resonance = [], latent = [];
  const pushUniq = (arr, item, maxN = 4) => {
    if (item?.c6 && arr.length < maxN && !arr.some((x) => x.c6 === item.c6)) arr.push(item);
  };

  const rawMids = sel?.kind === 'theme' ? (d.core_mids || []) : (d.core_mids || []);
  for (const x of rawMids) pushUniq(mids, mkEntry(code6Of(x.code6 || x.code), x.name, null, { pct: x.pct, note: '容量趋势中军' }));
  for (const r of (memRows || [])) {
    if (r.role?.key === 'core' || (r._dpinch === 'core' && (r._ds || 0) >= 68)) pushUniq(mids, mkEntry(code6Of(r.stock_code), r.stock_name, r));
  }
  if (!mids.length) {
    const topTurn = (memRows || []).slice().filter((r) => (r._ds == null || r._ds >= 58)).sort((a, b) => ((b.amt_avg || 0) - (a.amt_avg || 0)));
    for (const r of topTurn.slice(0, 3)) pushUniq(mids, mkEntry(code6Of(r.stock_code), r.stock_name, r));
  }

  const rawU40 = sel?.kind === 'theme' ? [...(d.u40_leaders || []), ...(d.micro_cap_leaders || []).map((x) => ({ ...x, is_micro_cap: true }))] : (d.leaders || []);
  for (const x of rawU40) pushUniq(leaders, mkEntry(code6Of(x.code6 || x.code), x.name, null, { pct: x.pct, isMicro: !!x.is_micro_cap }), 5);
  for (const r of (memRows || [])) {
    if (r.role?.key === 'leader') pushUniq(leaders, mkEntry(code6Of(r.stock_code), r.stock_name, r, { isMicro: !!r.role?.is_micro_cap }), 5);
  }

  const allC6 = new Set([...byC6.keys(), ...mids.map((x) => x.c6), ...leaders.map((x) => x.c6)]);
  for (const c6 of allC6) {
    const r = byC6.get(c6);
    const base = mids.find((x) => x.c6 === c6) || leaders.find((x) => x.c6 === c6);
    const e = mkEntry(c6, base?.name, r, { pct: base?.pct, isMicro: base?.isMicro });
    const hitBuy = e.sigs.some((s) => BUY_SIG_SET.has(s));
    const hitPc = Array.isArray(e.pc) && Number(e.pc[1]) >= 75;
    if (hitBuy || hitPc) pushUniq(resonance, e, 5);
  }

  const lagCands = (memRows || [])
    .filter((r) => (r._ds || 0) >= 65 && r.real_pct != null && r.real_pct <= 2.5 && r.real_pct >= -3.5)
    .sort((a, b) => (b._ds || 0) - (a._ds || 0));
  for (const r of lagCands) pushUniq(latent, mkEntry(code6Of(r.stock_code), r.stock_name, r), 4);

  return [
    ['容量中军', '大成交 + v6 掐头去尾高分核心趋势', mids, 'core'],
    ['领涨主龙', 'U40 辨识度先锋（微盘股虚线黄标警示）', leaders, 'leader'],
    ['买点共振', '命中 B1/B2/龙头回踩 或 完美图 ≥75%', resonance, 'buy'],
    ['滞涨潜伏', '同赛道 v6 ≥ 65 且当日未大涨补涨候选', latent, 'latent'],
  ];
}

function renderRoleTable(sel, memRows) {
  const sec = el('div', { class: 'isp-sec' });
  sec.append(el('div', { class: 'isp-sec-hd', html: '<span>实战四角色个股观察台</span><span class="isp-sec-sub">悬停看代码 · 点击直开 K 线</span>' }));
  const wrap = el('div', { class: 'isp-roles' });
  for (const [title, hint, items, roleKind] of mergeRoleBuckets(sel, memRows)) {
    const blk = el('div', { class: 'isp-rblk', 'data-isp-role': roleKind });
    blk.append(el('div', { class: 'isp-rhd', html: `<span>${esc(title)} (${items.length})</span><span class="isp-rhint">${esc(hint)}</span>` }));
    if (!items.length) {
      blk.append(el('div', { class: 'sb-empty' }, '当前口径暂无命中标的'));
      wrap.append(blk);
      continue;
    }
    const list = el('div', { class: 'isp-stk-list' });
    for (const it of items) {
      const roleTag = it.isMicro
        ? '<span class="role-badge role-leader role-micro" title="流通市值小于40亿微盘警示龙，流动性偏弱">微</span>'
        : (roleKind === 'core' ? '<span class="role-badge role-core">军</span>' : (roleKind === 'leader' ? '<span class="role-badge role-leader">龙</span>' : ''));
      const sigHtml = it.sigs.filter((s) => SIG_SHORT[s]).slice(0, 2).map((s) => `<span class="ml-ech-chip">${esc(SIG_SHORT[s])}</span>`).join('');
      const pcHtml = pcStampHtml(it);
      const amtTxt = it.amtYi != null ? `${it.amtYi.toFixed(1)}亿` : (it.flowYi != null ? `${it.flowYi > 0 ? '+' : ''}${it.flowYi.toFixed(2)}亿` : '—');
      const tip = `${it.name}（${it.fullCode}）${it.v6 != null ? ` · v6核心分 ${Number(it.v6).toFixed(1)}` : ''}${it.pct != null ? ` · 当日 ${fmtPct(it.pct)}` : ''} · 点击打开 K 线`;
      const row = el('div', {
        class: 'isp-stk-row',
        tabindex: '0',
        role: 'button',
        'data-ctx': 'stock',
        'data-code': it.c6,
        'data-name': it.name,
        'data-open-kline': it.fullCode,
        'data-open-name': it.name,
        title: tip,
        html: `<span class="isp-stk-nm"><span>${esc(it.name)}</span>${roleTag}</span>`
          + `<span class="isp-stk-num" title="v6 掐头去尾核心分">${it.v6 != null ? Number(it.v6).toFixed(1) : '—'}</span>`
          + `<span class="isp-stk-num isp-stk-amt" title="区间活跃市值均值">${esc(amtTxt)}</span>`
          + `<span class="isp-stk-num ${clsNum(it.pct)}">${esc(fmtPct(it.pct))}</span>`
          + `<span class="isp-stk-tags">${sigHtml}${pcHtml}</span>`,
      });
      list.append(row);
    }
    blk.append(list);
    wrap.append(blk);
  }
  sec.append(wrap);
  return sec;
}

export function renderInspectorPane(c, sel) {
  const pane = el('aside', { class: 'sec-isp', 'data-sec-inspector': '1', 'aria-label': '主线解剖舱' });
  if (!sel?.data) {
    pane.append(el('div', { class: 'rb-empty' }, '点击左侧任一主线赛道或板块卡片，在此同屏透视量价脉冲与四角色核心标的'));
    return pane;
  }
  const d = sel.data, isTheme = sel.kind === 'theme';
  const subs = candidateSubSectors(sel), activeSub = resolveActiveSub(c, sel);
  const title = isTheme ? (d.theme_name || d.theme_id || '主线赛道') : (d.name || d.code || '板块');
  const grade = (isTheme ? d.theme_grade : d.grade) || 'B';
  const lcStage = String(d.lifecycle_stage || '').toUpperCase();
  const [lcCls, lcDefCn] = LC_CN[lcStage] || ['lc-main_up', d.label || '主线观察'];
  const daysTxt = d.badge_key === 'broken'
    ? (d.cooldown_left ? `冷却剩 ${d.cooldown_left} 日` : '走坏退潮')
    : (d.days_in_pool != null ? `在池 ${d.days_in_pool} 日` : (isTheme && d.n_sectors ? `聚合 ${d.n_sectors} 板块` : '在池跟踪'));

  const hd = el('div', { class: 'isp-hd' });
  const tRow = el('div', { class: 'isp-title-row' });
  tRow.append(
    el('span', { class: 'isp-nm' }, title),
    el('span', { class: 'ml-gr' }, `${grade}级`),
    el('span', { class: `ml-lc-pill ${lcCls}` }, d.lifecycle_cn || lcDefCn),
    el('span', { class: 'isp-days' }, daysTxt),
  );

  const acts = el('span', { class: 'isp-hd-acts' });
  const cpHit = (activeSub && conceptMatchesFor(activeSub.code, activeSub.name)[0]) || conceptMatchesFor('', title)[0] || null;
  if (cpHit) {
    acts.append(el('button', {
      type: 'button',
      class: 'sec-cp-pill',
      'data-sec-concept': cpHit.slug,
      title: `直达题材图谱 · 产业链追踪：${cpHit.name}`,
      onclick: (ev) => {
        ev.stopPropagation();
        openConceptJump({ slug: cpHit.slug, name: cpHit.name, sectorCode: activeSub?.code || '', sectorName: activeSub?.name || title, focusChain: true });
      },
    }, '图谱·产业链 ›'));
  }
  if (activeSub?.code) {
    acts.append(el('button', {
      type: 'button',
      class: 'ml-dive-btn',
      'data-full-dive': activeSub.code,
      title: `打开「${activeSub.name}」全屏深度弹窗查看完整成分表与黄白线`,
      onclick: (ev) => { ev.stopPropagation(); c._openDetail?.(activeSub.code, activeSub.name, activeSub.level); },
    }, '全屏深潜 ↗'));
  }
  tRow.append(acts);
  hd.append(tRow);

  const reasonTxt = d.reason || (isTheme
    ? `${d.echelon_label || '母赛道聚合'} · Top3 五日超额 ${fmtPct(d.top3_ex_ret_5d, 'pp')}${d.crowd_score != null ? ` · 4因子拥挤分 ${Number(d.crowd_score).toFixed(0)}` : ''}`
    : '');
  if (reasonTxt) hd.append(el('div', { class: 'isp-reason' }, reasonTxt));

  if (subs.length > 1) {
    const subBar = el('div', { class: 'isp-sub-tabs', role: 'tablist', 'aria-label': '切换赛道内子板块解剖' });
    for (const sb of subs.slice(0, 6)) {
      const on = activeSub?.code === sb.code;
      subBar.append(el('button', {
        type: 'button',
        class: 'isp-sub-btn' + (on ? ' on' : ''),
        onclick: () => { c._ispSubCode = sb.code; hydrateInspectorBody(c, bodySlot, sel, sb); Array.from(subBar.children).forEach((b) => b.classList.toggle('on', b.dataset.code === sb.code)); },
        'data-code': sb.code,
      }, `${sb.name} (${LV_TAG[sb.level] || sb.level})`));
    }
    hd.append(subBar);
  }

  const bodySlot = el('div', { class: 'isp-sec', style: 'gap:0.6875rem' });
  pane.append(hd, bodySlot);
  hydrateInspectorBody(c, bodySlot, sel, activeSub);
  return pane;
}

function hydrateInspectorBody(c, slot, sel, activeSub) {
  if (!c._ispCache) c._ispCache = new Map();
  if (!c._ispInflight) c._ispInflight = new Map();
  const reqId = (slot._ispReqSeq = (slot._ispReqSeq || 0) + 1);
  const dateKey = c.mainline?.asof || c.rankRecent?.dates?.[c.dayB] || '';
  const ck = `${activeSub?.code || 'none'}|${dateKey}`;
  const cached = activeSub?.code ? c._ispCache.get(ck) : null;

  const paint = (sr, ct, memRows) => {
    slot.textContent = '';
    slot.append(renderPulseBars(sr), renderDiffusionAudit(sel, sr, ct), renderRoleTable(sel, memRows));
  };

  if (cached && (Date.now() - cached.ts) < 90000) {
    paint(cached.sr, cached.ct, cached.memRows);
    return;
  }
  paint(null, null, []);
  if (!activeSub?.code || !c.ctx?.api || typeof c.ctx.api.get !== 'function') return;

  const epoch = c._cacheEpoch || 0;
  let p = c._ispInflight.get(ck);
  if (!p) {
    const api = c.ctx.api, enc = encodeURIComponent(activeSub.code);
    const safeGet = (path) => api.get(path).catch(() => null);
    p = Promise.all([
      safeGet(`/series?code=${enc}&days=15&period=1`),
      safeGet(`/contrib?code=${enc}&period=3${dateKey ? '&date=' + encodeURIComponent(dateKey) : ''}`),
      safeGet(`/members/${enc}?full=1&period=3${dateKey ? '&date=' + encodeURIComponent(dateKey) : ''}`),
      ensureScore(api),
      ensurePerfectChart(api),
    ]).then(([sr, ct, mem]) => {
      const rows = Array.isArray(mem?.rows) ? mem.rows.slice() : [];
      attachScore(rows);
      attachPerfectChart(rows);
      const entry = { sr, ct, memRows: rows, ts: Date.now() };
      if (!c.destroyed && (c._cacheEpoch || 0) === epoch) c._ispCache.set(ck, entry);
      return entry;
    }).finally(() => {
      if ((c._cacheEpoch || 0) === epoch) c._ispInflight?.delete(ck);
    });
    c._ispInflight.set(ck, p);
  }
  p.then((entry) => {
    if (c.destroyed || (c._cacheEpoch || 0) !== epoch || reqId !== slot._ispReqSeq || !slot.isConnected) return;
    paint(entry.sr, entry.ct, entry.memRows);
  });
}
