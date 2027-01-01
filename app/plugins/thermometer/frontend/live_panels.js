// 情绪温度计 · v2.0 盘中实时态、因子1进度、昨涨停溢价与晋级明细渲染组件（零裸色，import 期零 DOM 副作用）
import { num, pctRank, burstRate, isPanicRightTurn, fmt, fmtPct, fmtDateDash, fmtSignedPct, normDate8, el, sec } from './helpers.js';

const fmtCompactNum = (v) => { const n = num(v); return n === null ? '缺' : (Math.abs(n - Math.round(n)) < 1e-6 ? String(Math.round(n)) : n.toFixed(1)); };
const pill = (cls, text, title) => { const node = el('span', cls, text); if (title) node.title = title; return node; };
const signedTone = (v) => (v === null ? 'thm-miss' : (v > 0 ? 'thm-up' : (v < 0 ? 'thm-down' : '')));

export function extractZtLiveProgress(today) {
  const f = today && Array.isArray(today.factors) ? today.factors.find((x) => x && x.key === 'zt_total') : null;
  const progress = f ? num(f.progress) : null;
  if (progress === null || progress <= 0 || progress >= 1) return null;
  const raw = num(f.raw) ?? num(today.zt_total), threshold = num(f.threshold), rawThreshold = num(f.raw_threshold), progressPct = Math.round(progress * 100);
  return { raw, threshold, rawThreshold, progress, progressPct, text: `实时 ${raw === null ? '缺' : Math.round(raw)} 家 / 同时段预期 ${fmtCompactNum(threshold)} 家（进度 ${progressPct}%）` };
}

export function renderStampContent(stamp, { asof, caliber, caliberNote, stage, live }) {
  stamp.textContent = '';
  const dateLabel = fmtDateDash(asof), lv = live || { isLive: false, livePhase: 'CLOSE', liveTime: null, liveProgress: null, liveEarly: false };
  if (lv.isLive) {
    const bNode = el('b', 'thm-live-stamp');
    bNode.append(el('i', 'thm-live-dot'), document.createTextNode(`${dateLabel === '—' ? '' : dateLabel + ' '}${lv.livePhase === 'POST_CLOSE_LIVE' ? '盘后实时' : '盘中实时'}${lv.liveTime ? ' ' + lv.liveTime : ''}`));
    stamp.append(bNode);
    if (lv.liveProgress !== null && lv.liveProgress < 1) stamp.append(pill('thm-pill is-accent thm-live-prog', `进度 ${Math.round(lv.liveProgress * 100)}%`, `盘中涨停到达率进度曲线 p(t) = ${(lv.liveProgress * 100).toFixed(1)}%`));
    if (lv.liveEarly) stamp.append(pill('thm-pill is-warn thm-live-early', '早盘初期·波动大', '09:30–09:45 早盘初期样本波动较大，冰点硬警报暂豁免，待 09:45 后确认'));
  } else {
    stamp.append(el('b', null, dateLabel === '—' ? '—' : dateLabel + ' 收盘'));
    if (lv.livePhase === 'PREOPEN') stamp.append(pill('thm-pill is-warn thm-live-preopen', '竞价观察', '集合竞价观察（09:25–09:30），情绪主分沿用前日收盘' + (lv.liveTime ? ' · ' + lv.liveTime : '')));
  }
  stamp.append(pill('thm-pill is-accent', caliber, caliberNote), el('span', 'thm-pill', '规则 stage ' + (stage || '缺')));
}

export function renderZtProgressBanner(today) {
  const info = extractZtLiveProgress(today);
  if (!info) return null;
  const bar = el('div', 'thm-zt-progress');
  bar.setAttribute('data-factor-key', 'zt_total');
  bar.append(el('span', 'thm-pill is-accent', '涨停实时进度'), el('span', 'thm-zt-progress-txt', info.text),
    ...(info.rawThreshold !== null ? [el('span', 'thm-zt-progress-raw', `全天q50 ${fmtCompactNum(info.rawThreshold)} 家`)] : []));
  bar.title = info.rawThreshold !== null
    ? `因子 1（涨停家数）盘中按经验到达率缩放：${info.text}；全天 60 日 q50 中枢 ${fmtCompactNum(info.rawThreshold)} 家`
    : '因子 1（涨停家数）盘中实时缩放：' + info.text;
  return bar;
}

const makePremCell = (key, label, valueText, valCls) => {
  const cell = el('div', 'thm-prem-item'); cell.setAttribute('data-prem-key', key);
  cell.append(el('span', 'thm-prem-lbl', label), el('b', 'thm-prem-val' + (valCls ? ' ' + valCls : ''), valueText));
  return cell;
};

export function renderPremiumStrip({ emotion, today, live }) {
  const lv = live || { isLive: false, livePhase: 'CLOSE' }, isPreopen = lv.livePhase === 'PREOPEN';
  const prem = isPreopen ? ((emotion && emotion.preopen_premium) || (today && today.preopen_premium)) : ((today && today.premium) || (emotion && emotion.premium));
  const rawObj = prem && typeof prem === 'object' ? prem : null;
  const meanVal = rawObj ? (num(rawObj.mean) ?? (isPreopen ? num(rawObj.open_mean) : null)) : null;
  const medianVal = rawObj ? num(rawObj.median) : null, winRateVal = rawObj ? num(rawObj.win_rate) : null;
  const baseVal = rawObj ? num(rawObj.base) : null, openMeanVal = rawObj ? num(rawObj.open_mean) : null;
  const strip = el('div', 'thm-premium-bar card pv-card'), head = el('div', 'thm-prem-head'), metrics = el('div', 'thm-prem-metrics');
  strip.setAttribute('data-premium-mode', isPreopen ? 'preopen' : (lv.isLive ? 'live' : 'close'));
  strip.title = isPreopen ? '昨日涨停非 ST 股今日集合竞价开盘溢价（竞价观察，不计入情绪总分）' : '昨日涨停非 ST 股今日涨跌幅表现（收盘-开盘日内承接度已纳入 v2.1 因子）';
  head.append(el('b', null, '昨涨停溢价'), el('span', isPreopen ? 'thm-pill is-warn' : (lv.isLive ? 'thm-pill is-accent' : 'thm-pill'), isPreopen ? '开盘溢价' : (lv.isLive ? (lv.livePhase === 'POST_CLOSE_LIVE' ? '盘后实时' : '盘中实时') : '收盘')));
  metrics.append(
    makePremCell('mean', '均涨', fmtSignedPct(meanVal, 2), signedTone(meanVal)),
    makePremCell('median', '中位涨', fmtSignedPct(medianVal, 2), signedTone(medianVal)),
    makePremCell('win_rate', '红盘胜率', winRateVal === null ? '缺' : fmtPct(winRateVal, 1), winRateVal === null ? 'thm-miss' : (winRateVal >= 0.5 ? 'thm-up' : 'thm-down')),
    ...(!isPreopen && openMeanVal !== null ? [makePremCell('open_mean', '开盘均涨', fmtSignedPct(openMeanVal, 2), signedTone(openMeanVal))] : []),
    makePremCell('base', '样本', baseVal === null ? '缺' : Math.round(baseVal) + ' 只', baseVal === null ? 'thm-miss' : '')
  );
  strip.append(head, metrics);
  return strip;
}

export function renderDimsHeadBadges(dl, dr, { today, hist, dims, live }) {
  const lv = live || { isLive: false };
  dl.append(el('b', null, '维度拆解 · 250日分位标尺'), el('span', 'thm-pill', '各维独立 0–100 · 越高越热 · 缺项不补 0'));
  const baseDate8 = normDate8(dims && (dims.baseline_asof || dims.trade_date || dims.asof)), dimsAsof8 = normDate8(dims && (dims.trade_date || dims.asof)), todayDate8 = normDate8(today && today.date);
  if (lv.isLive && baseDate8 && todayDate8 && baseDate8 < todayDate8) {
    const liveSynced = Boolean(dims && (dims.is_live_overlay || dimsAsof8 === todayDate8));
    dl.append(pill('thm-pill is-warn thm-dims-crossday', '历史分位基线 T-1 收盘', liveSynced
      ? `广度/接力/量能已接入今日实时读数（${fmtDateDash(todayDate8)}），250 日分位基线与 T-1 项截至 ${fmtDateDash(baseDate8)}`
      : `今日情绪为盘中实时（${fmtDateDash(todayDate8)}），四维历史分位仍基于最近收盘日 ${fmtDateDash(baseDate8)}（T-1 收盘）`));
  }
  const resealPct = pctRank((hist || []).map((r) => r.reseal_rate), today && today.reseal_rate);
  dr.append(el('span', 'thm-pill', `封板率 ${fmt(today && today.reseal_rate, 1)}%${resealPct === null ? '' : ` (${(resealPct * 100).toFixed(0)}%)`}`));

  const detail = today && today.promotions_detail && typeof today.promotions_detail === 'object' ? today.promotions_detail : null;
  const allZt = detail && detail.all_zt && typeof detail.all_zt === 'object' ? detail.all_zt : null;
  const mainBase = (allZt && num(allZt.base) !== null) ? num(allZt.base) : num(today && today.promotion_base);
  const mainHit = allZt ? num(allZt.hit) : null, mainRate = (allZt && num(allZt.rate) !== null) ? num(allZt.rate) : num(today && today.promotion_2b);
  const basePrefix = allZt ? '昨日全涨停分母 ' : ((today && today.promotion_label) ? `${today.promotion_label}分母 ` : '昨日2板分母 ');
  const baseTitle = mainBase === null ? '' : `${(today && today.promotion_label) || (allZt ? '涨停连板率' : '2板晋级率')}${mainRate !== null ? ' ' + fmtPct(mainRate, 1) : ''}${mainHit !== null ? `（${Math.round(mainHit)}/${Math.round(mainBase)}）` : `（分母 ${Math.round(mainBase)} 只）`}`;
  dr.append(pill('thm-pill thm-promo-base', basePrefix + (mainBase === null ? '缺' : Math.round(mainBase) + ' 只'), baseTitle));
  if (detail) {
    [['b1_to_2', '1进2', '昨日首板→今日2板'], ['b2plus', '≥2板', '昨日≥2板→今日连板']].forEach(([tierKey, shortLabel, desc]) => {
      const item = detail[tierKey];
      if (!item || typeof item !== 'object') return;
      const r = num(item.rate), h = num(item.hit), b = num(item.base);
      const p = pill('thm-pill thm-promo-sub', `${shortLabel} ${r === null ? '缺' : fmtPct(r, 1)}`, b === null ? '' : `${desc}：${h === null ? '缺' : Math.round(h)}/${Math.round(b)}${r === null ? '' : `（${fmtPct(r, 1)}）`}`);
      p.setAttribute('data-promo-tier', tierKey);
      dr.append(p);
    });
  }
}

export function formatUpCountCheck(emotion, today, panicItems, panicFresh) {
  const emoUp = num(today && today.up_cnt), panUp = panicItems && panicItems.up_ratio ? num(panicItems.up_ratio.count) : null;
  const isV2 = /^v?2(?:\.|$)/i.test(String((emotion && emotion.caliber_version) || ''));
  let suffix = '';
  if (emoUp !== null && panUp !== null) {
    suffix = emoUp === panUp ? '（一致）' : (!panicFresh ? '' : ((isV2 && panUp > 0 && emoUp <= panUp && emoUp / panUp >= 0.7) ? '（沪深非ST vs 全A 口径差异正常）' : (isV2 ? '（口径差异偏大，需查源）' : '（不一致，需查源）')));
  }
  const emoTxt = emoUp === null ? '缺' : String(Math.round(emoUp)), panTxt = panUp === null ? '缺' : String(Math.round(panUp));
  return isV2 ? `上涨家数两处：emotion(沪深非ST) ${emoTxt} / panic(全A) ${panTxt}${suffix}` : `上涨家数两处：emotion ${emoTxt} / panic ${panTxt}${suffix}`;
}

export function resolveBurstState(today, live) {
  const t = today || {}, lv = live || {}, f = (Array.isArray(t.factors) ? t.factors : []).find((x) => x && x.key === 'burst') || null;
  const rate = burstRate(t) ?? (f ? num(f.raw) : null), ever = num(t.zt_ever), threshold = (f && num(f.threshold) !== null) ? num(f.threshold) : 0.2;
  const participated = (f && typeof f.participated === 'boolean') ? f.participated : ((lv.isLive && ever !== null && ever < 10) ? false : rate !== null);
  const points = !participated ? null : (f && num(f.points) !== null ? num(f.points) : (rate !== null ? Math.max(-20, Math.min(20, 20 - rate * 100)) : null));
  return { rate, participated, points, threshold };
}

function computeAlignedSignalStats(fullHist, pdates) {
  const rows = [], pmap = pdates || {};
  for (const r of (Array.isArray(fullHist) ? fullHist : [])) {
    if (!r || !r.date) continue;
    const pr = pmap[r.date] || pmap[normDate8(r.date)];
    const s = num(r.score), pv = pr ? num(pr.value) : null;
    if (s === null || pv === null) continue;
    rows.push({ s, pv, amr: num(pr.amount_ratio), br: burstRate(r), dt: num(r.dt_total), zt: num(r.zt_total) });
  }
  const n = rows.length, counts = [0, 0, 0, 0, 0];
  if (n < 60) return { alignedN: n, counts: null };
  rows.forEach((x, idx) => {
    const prevPv = idx > 0 ? rows[idx - 1].pv : null, rt = isPanicRightTurn(x.pv, prevPv);
    const volOut = x.pv < 10 && x.amr !== null && x.amr >= 1.0;
    if (x.s < 25 && x.pv < 25 && !volOut && !rt) counts[0] += 1;
    if (volOut || rt) counts[1] += 1;
    if ((x.br !== null && x.br > 0.35) || (x.dt !== null && x.zt !== null && x.dt > x.zt)) counts[2] += 1;
    if (x.pv >= 70 && x.pv < 90 && x.s >= 45) counts[3] += 1;
    if (x.pv >= 90) counts[4] += 1;
  });
  return { alignedN: n, counts };
}

export function renderSignalActionCard({ histN, fullHist, pdates, live, score, panicVal, prevPanic, amtRatio, amvState, posScore, dtv, ztv, burst }) {
  const lv = live || {}, amv = String(amvState || ''), amr = num(amtRatio), prevP = num(prevPanic), pos = num(posScore);
  const stats = computeAlignedSignalStats(fullHist, pdates), alignedN = stats.alignedN || histN || 0;
  const hasStats = Boolean(stats.counts && alignedN >= 60);
  const subHint = hasStats ? `近 ${alignedN} 日对齐样本实算触发天数` : `历史统计：样本不足（${alignedN} 日）`;
  const sigBox = sec('信号 → 动作', subHint, 'thm-sig-card');
  const sig = el('table', 'thm-sig'), sHead = el('thead'), sHtr = el('tr'), sBody = el('tbody');
  ['触发条件', '今日', '该做什么'].forEach((t) => sHtr.append(el('th', null, t))); sHead.append(sHtr);
  const rtNow = isPanicRightTurn(panicVal, prevP), volOutNow = panicVal !== null && panicVal < 10 && amr !== null && amr >= 1.0;
  const posLowNow = pos !== null && pos < 15 && score !== null && score < 25 && panicVal !== null && panicVal >= 10 && panicVal < 70;
  const burst35 = Boolean(burst && burst.participated && burst.rate !== null && burst.rate > 0.35);
  const conds = [
    ['情绪 <25 且 恐慌 <25（未放量）', !lv.liveEarly && score !== null && panicVal !== null && score < 25 && panicVal < 25 && !volOutNow && !rtNow && !posLowNow, lv.liveEarly ? '早盘观察（09:45后确认）' : '等止跌信号（禁接飞刀）', ''],
    ['恐慌 <10 放量 / 极冰右拐 Δ≥12（或位置 <15 脱冰）', volOutNow || rtNow || posLowNow, '观察核心回流试错', '（极冰放量或右拐基数，不含历史位置分）'],
    ['炸板率 >35% 或 跌停 > 涨停', burst35 || (dtv !== null && ztv !== null && dtv > ztv), '禁追高打板，控仓防守', ''],
    ['AMV=多 且 恐慌 70–90 且 情绪 ≥45', amv === '多' && panicVal !== null && panicVal >= 70 && panicVal < 90 && score !== null && score >= 45, '顺风持股（禁次晨高开追涨）', '（广度70–90且情绪≥45基数，不含历史AMV）'],
    ['恐慌 ≥90 或（AMV=空 且 恐慌 ≥70）', (panicVal !== null && panicVal >= 90) || (amv === '空' && panicVal !== null && panicVal >= 70), '亢奋/逆风脉冲，锁盈不追高', '（恐慌≥90基数，不含历史AMV）'],
  ];
  conds.forEach(([c, hit, a, statNote], idx) => {
    const tr = el('tr', hit ? 'is-hit' : ''), cntTxt = hasStats ? `${c}（${stats.counts[idx]}日）` : c;
    const hitLbl = !hit ? '未触发' : (idx === 1 ? (volOutNow ? '触发·放量' : (rtNow ? '触发·右拐' : '触发·低位')) : '触发');
    tr.append(el('td', null, cntTxt), el('td', hit ? 'thm-trig' : 'thm-notrig', hitLbl), el('td', null, a));
    tr.title = hasStats ? `${c} · 近 ${alignedN} 日对齐样本实算触发 ${stats.counts[idx]} 日${statNote}` : `${c} · 历史触发统计：样本不足（${alignedN} 日），不编数字`;
    sBody.append(tr);
  });
  sig.append(sHead, sBody); sigBox.append(sig);
  return sigBox;
}
