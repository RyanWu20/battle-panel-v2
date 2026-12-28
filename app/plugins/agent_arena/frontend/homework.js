// app/plugins/agent_arena/frontend/homework.js · 「💬 盘中捎话与交易互动」：单槽捎句话、选股超额对照与鱼干/木鱼纯主人解压小印章
import { esc, fmtNum, pct, clsSign } from '../../../web/shared/format.js';
import { groupByStock, fmtStockLabel } from './funnel.js?v=0.9.2';
import { renderNoteBar, renderPendingNoteMeta } from './note_bar.js?v=0.9.2';

export const WOODFISH_ICON_SVG = '<svg class="aa-wf-ico" viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="1.85" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M4.5 14.5c0-4.6 3.5-8 8.3-8 4.4 0 7.7 3 7.7 7.1 0 3.4-2.8 5.9-7.4 5.9H9.5c-2.9 0-5-2-5-5z" fill="currentColor" fill-opacity="0.16"/><path d="M13.5 13.8h6.7"/><circle cx="13.0" cy="13.8" r="1.1" fill="currentColor" stroke="none"/><path d="M4.0 4.6l5.2 2.4"/><circle cx="9.6" cy="7.2" r="1.45" fill="currentColor" stroke="none"/></svg>';

const ACTION_LABELS = { BUY: '买入', SELL: '卖出', PASS: '观望' };
const ORDER_STATUS_LABELS = { PENDING: '挂单', NEEDS_CONFIRM: '待确认', REJECTED: '拒单', CANCELLED: '已撤' };
const PLAN_KW_RE = /不买|不开|不追|不做|不碰|空仓|观望|等\d|等待|计划|试多|试错|回踩|突破|止损|低吸|观察|承接|买点|卖点|防守|减仓|加仓|不动|弃|过夜|哨兵|可买|站稳|只看|只读|不出手/;
const META_TAIL_RE = /[。；;\s]*(?:另记|注|备注|附注)[：:].*$/;
const LEAD_TIME_RE = /^(?:\d{1,2}[-/]\d{1,2}\s+)?(?:\d{1,2}:\d{2}\s*)?(?:盘前|晨读|竞价(?:定格)?|早盘|午间|午后|尾盘(?:终审)?|盘后|收盘)\s*[：:]\s*/;

/** 从长段盘中记录里优先提取猫猫的结论与后续计划短句。 */
export function extractPlanSnippet(raw) {
  let s = String(raw || '').trim();
  if (!s) return '';
  const stripped = s.replace(META_TAIL_RE, '').trim();
  if (stripped.length >= 6) s = stripped;
  s = s.replace(LEAD_TIME_RE, '').trim();
  if (s.length <= 42) return s;

  const sents = s.split(/[。！？\n]+/).map((p) => p.trim()).filter(Boolean);
  if (sents.length >= 2) {
    let pick = sents[sents.length - 1];
    const prev = sents[sents.length - 2];
    if (pick.length < 18 && prev && (prev.length + pick.length + 1) <= 58) {
      pick = `${prev}。${pick}`;
    }
    if (pick.length <= 56) return pick;
    const parts = pick.split(/[；;]+/).map((p) => p.trim()).filter(Boolean);
    if (parts.length >= 2) {
      const idx = parts.findIndex((p, i) => i >= Math.floor(parts.length / 2) && PLAN_KW_RE.test(p));
      if (idx >= 0) return parts.slice(idx).join('；');
      return parts[parts.length - 1];
    }
    return pick;
  }

  const semis = s.split(/[；;]+/).map((p) => p.trim()).filter(Boolean);
  if (semis.length >= 2) {
    const startIdx = Math.floor(semis.length / 2);
    const hit = semis.findIndex((p, i) => i >= startIdx && PLAN_KW_RE.test(p));
    if (hit >= 0) return semis.slice(hit).join('；');
    let tail = semis[semis.length - 1];
    const prev = semis[semis.length - 2];
    if (tail.length < 14 && prev && (prev.length + tail.length + 1) <= 52) tail = `${prev}；${tail}`;
    return tail;
  }

  const clauses = s.split(/[，,]+/).map((p) => p.trim()).filter(Boolean);
  if (clauses.length >= 3) {
    const half = Math.floor(clauses.length / 2);
    const hit = clauses.findIndex((p, i) => i >= half && PLAN_KW_RE.test(p));
    if (hit >= 0) return clauses.slice(hit).join('，');
  }
  return s;
}

/** 折叠态标题优先级：淘汰短理由 > 猫猫自带 thought > 提炼后的计划/结论句。 */
export function pickDecisionHeadline(it, selfRej) {
  const rejReason = String(selfRej?.reason || '').trim();
  if (rejReason) return rejReason;
  const thought = String(it?.thought || '').trim();
  if (thought) return thought;
  return extractPlanSnippet(it?.thesis) || '—';
}

/** 作业主题票：实买股优先；空仓观望时取首个被淘汰的票（即「看了没买」的那只）。 */
function subjectOf(it) {
  if (it.chosen_ts_code) return { code: it.chosen_ts_code, name: it.chosen_name || it.chosen_ts_code };
  const r0 = (Array.isArray(it.rejected) ? it.rejected : []).find((r) => r && r.ts_code);
  return r0 ? { code: r0.ts_code, name: r0.name || r0.ts_code } : { code: '', name: '空仓观望' };
}

function foldKey(it, idx) {
  return `hw:${it.ts || `${it.trade_date || ''}#${idx}`}`;
}

function mmdd(it) {
  const d = String(it.trade_date || '').replace(/-/g, '');
  const hm = String(it.ts || '').slice(11, 16);
  return `${d.length === 8 ? `${d.slice(4, 6)}-${d.slice(6, 8)}` : d}${hm ? ` ${hm}` : ''}`;
}

function renderRejTable(rows) {
  if (!rows.length) return '';
  const body = rows.map((r) => `
    <tr>
      <td><button type="button" class="aa-code-btn" data-aa-kline="${esc(r.ts_code)}" data-aa-kname="${esc(r.name)}" data-open-kline="${esc(r.ts_code)}" data-open-name="${esc(r.name)}">${esc(fmtStockLabel(r.name, r.ts_code))}</button></td>
      <td>${esc(r.reason)}</td>
      <td class="num ${clsSign(r.ret_pct, 'aa-up', 'aa-down')}">${pct(r.ret_pct)}</td>
      <td class="num ${clsSign(r.pick_alpha_pct, 'aa-up', 'aa-down')}"><strong>${pct(r.pick_alpha_pct)}</strong></td>
    </tr>
  `).join('');
  return `
    <div class="aa-tbl-wrap">
      <table class="aa-hw-tbl">
        <thead><tr><th>淘汰备选股</th><th>当时淘汰理由</th><th class="num">后续涨跌</th><th class="num">选股超额</th></tr></thead>
        <tbody>${body}</tbody>
      </table>
    </div>
  `;
}

export function renderRowStampBadges(fishCnt, wfCnt) {
  const f = Math.max(0, Number(fishCnt || 0));
  const w = Math.max(0, Number(wfCnt || 0));
  return [
    f > 0 ? `<span class="aa-cnt-badge is-gem" data-aa-row-fish title="主人小鱼干印章">🐟 ${f}</span>` : '',
    w > 0 ? `<span class="aa-cnt-badge is-mistake" data-aa-row-wf title="主人敲木鱼印章">🪵 ${w}</span>` : '',
  ].join('');
}

function resolveRowStampCounts(refTs, tallies, rowDeltas) {
  if (!refTs) return { fish: 0, woodfish: 0 };
  const base = (tallies && typeof tallies[refTs] === 'object') ? tallies[refTs] : {};
  const delta = rowDeltas instanceof Map ? (rowDeltas.get(refTs) || {}) : ((rowDeltas && typeof rowDeltas[refTs] === 'object') ? rowDeltas[refTs] : {});
  return {
    fish: Math.max(0, Number(base.fish || 0) + Number(delta.fish || 0)),
    woodfish: Math.max(0, Number(base.woodfish || 0) + Number(delta.woodfish || 0)),
  };
}

function renderDecisionRow(it, idx, subject, folds, tallies, rowDeltas) {
  const key = foldKey(it, idx);
  const open = folds.has(key);
  const rej = Array.isArray(it.rejected) ? it.rejected.filter(Boolean) : [];
  const selfRej = !it.chosen_ts_code ? rej.find((r) => r.ts_code === subject.code) : null;
  const others = rej.filter((r) => r !== selfRej);
  const thesis = String(it.thesis || '').trim();
  const headline = pickDecisionHeadline(it, selfRej);
  const statusLbl = ORDER_STATUS_LABELS[String(it.order_status || '').toUpperCase()] || '';
  const statusBadge = statusLbl ? `<span class="aa-badge is-pending">${esc(statusLbl)}</span>` : '';

  let retHtml = '';
  if (selfRej) {
    const rTip = `观望后该股涨跌（决策时 ${fmtNum(selfRej.base_price)} → 现价 ${fmtNum(selfRej.last_price)}，选股超额 ${pct(selfRej.pick_alpha_pct)}）`;
    retHtml = `<span class="aa-num aa-hwr-ret ${clsSign(selfRej.ret_pct, 'aa-up', 'aa-down')}" title="${esc(rTip)}"><strong>${pct(selfRej.ret_pct)}</strong></span>`;
  } else if (it.action === 'PASS' && it.chosen_ts_code) {
    const wRet = it.watch_ret_pct;
    const wTip = `观望后该股涨跌（决策时 ${fmtNum(it.chosen_entry_price)} → 现价 ${fmtNum(it.chosen_last_price)}）`;
    retHtml = wRet != null
      ? `<span class="aa-num aa-hwr-ret ${clsSign(wRet, 'aa-up', 'aa-down')}" title="${esc(wTip)}"><strong>${pct(wRet)}</strong></span>`
      : `<span class="aa-num aa-hwr-ret is-muted" title="${esc(wTip)}">—</span>`;
  } else if (it.action === 'PASS') {
    retHtml = '<span class="aa-num aa-hwr-ret is-muted" title="空仓观望，未指向具体标的">—</span>';
  } else {
    const isSell = it.action === 'SELL';
    const srcTip = it.base_price_source === 'fill'
      ? `${isSell ? '卖出' : '成交'}价 ${fmtNum(it.chosen_entry_price)} → 现价 ${fmtNum(it.chosen_last_price)}`
      : (statusLbl
        ? `未成交(${statusLbl}) · 决策时市价 ${fmtNum(it.chosen_entry_price)} → 现价 ${fmtNum(it.chosen_last_price)}`
        : `${isSell ? '卖出后该股涨跌' : '成交后涨跌'}（基准 ${fmtNum(it.chosen_entry_price)} → 现价 ${fmtNum(it.chosen_last_price)}）`);
    const retVal = it.chosen_ret_pct;
    retHtml = retVal != null
      ? `<span class="aa-num aa-hwr-ret ${clsSign(retVal, 'aa-up', 'aa-down')}" title="${esc(srcTip)}"><strong>${pct(retVal)}</strong></span>`
      : `<span class="aa-num aa-hwr-ret is-muted" title="${esc(srcTip)}">—</span>`;
  }

  const actLabel = ACTION_LABELS[it.action] || it.action || '—';
  const stockTag = it.chosen_name || subject.name;
  const defaultGem = `${it.action === 'BUY' ? '买入' : (it.action === 'SELL' ? '卖出' : '观望')} ${stockTag}：${thesis.slice(0, 36)}`;
  const defaultMis = `复盘 ${stockTag}：${thesis.slice(0, 36)}`;
  const refTs = String(it.ts || '');
  const rowCnt = resolveRowStampCounts(refTs, tallies, rowDeltas);
  const moreHtml = [
    thesis && thesis !== headline ? `<div class="aa-hwr-thesis">逻辑：${esc(thesis)}</div>` : '',
    renderRejTable(others),
  ].join('');
  return `
    <div class="aa-hwr${open ? ' is-open' : ''}" data-aa-fold-box>
      <div class="aa-hwr-line">
        <span class="aa-badge ${it.action === 'BUY' ? 'is-up' : (it.action === 'SELL' ? 'is-down' : '')}">${esc(actLabel)}</span>
        <span class="aa-sub aa-mono aa-hwr-date">${esc(mmdd(it))}</span>
        <button type="button" class="aa-hwr-txt" data-aa-act="toggle-fold" data-aa-fold="${esc(key)}" aria-expanded="${open ? 'true' : 'false'}" title="${moreHtml ? '点击展开 / 收起完整逻辑' : '点击展开 / 收起'}">${moreHtml ? '<span class="aa-hwr-chev" aria-hidden="true">▸</span>' : ''}${statusBadge ? `${statusBadge} ` : ''}${it.hallucinated ? '<span class="aa-badge is-paused">⚠ 论据幻觉</span> ' : ''}${esc(headline)}</button>
        ${retHtml}
        <span class="aa-hwr-ops">
          <span class="aa-hwr-stamps" data-aa-row-stamps="${esc(refTs)}">${renderRowStampBadges(rowCnt.fish, rowCnt.woodfish)}</span>
          <button type="button" class="aa-btn up mini icon" data-aa-stamp="gem" data-aa-code="${esc(it.chosen_ts_code || '')}" data-aa-ref="${esc(refTs)}" data-aa-text="${esc(defaultGem)}" title="投喂小鱼干（纯主人印章，支持连点）" aria-label="投喂小鱼干">🐟</button>
          <button type="button" class="aa-btn warn mini icon" data-aa-stamp="mistake" data-aa-code="${esc(it.chosen_ts_code || '')}" data-aa-ref="${esc(refTs)}" data-aa-text="${esc(defaultMis)}" title="敲木鱼定心（纯主人印章，支持连点）" aria-label="敲木鱼">${WOODFISH_ICON_SVG}</button>
        </span>
      </div>
      ${moreHtml ? `<div class="aa-hwr-more">${moreHtml}</div>` : ''}
    </div>
  `;
}

function renderStockGroup(g, folds, tallies, rowDeltas) {
  const subject = g.subject;
  const tally = { BUY: 0, SELL: 0, PASS: 0 };
  for (const { it } of g.items) { const act = String(it.action || '').trim(); if (act) tally[act] = (tally[act] || 0) + 1; }
  const alphas = g.items.flatMap(({ it }) => (it.rejected || []).map((r) => Number(r?.pick_alpha_pct))).filter(Number.isFinite);
  const avgAlpha = alphas.length ? alphas.reduce((a, b) => a + b, 0) / alphas.length : null;
  const dates = g.items.map(({ it }) => mmdd(it).slice(0, 5)).filter(Boolean).sort();
  const span = dates.length ? (dates[0] === dates[dates.length - 1] ? dates[0] : `${dates[0]} → ${dates[dates.length - 1]}`) : '';
  const tallyHtml = Object.entries(tally).filter(([, n]) => n > 0).map(([a, n]) =>
    `<span class="aa-badge ${a === 'BUY' ? 'is-up' : (a === 'SELL' ? 'is-down' : '')}">${esc(ACTION_LABELS[a] || a)} ${n}</span>`).join('');
  const title = subject.code
    ? `<button type="button" class="aa-code-btn" data-aa-kline="${esc(subject.code)}" data-aa-kname="${esc(subject.name)}" data-open-kline="${esc(subject.code)}" data-open-name="${esc(subject.name)}">${esc(fmtStockLabel(subject.name, subject.code))}</button>`
    : '<strong class="aa-hwg-flat">空仓观望（未指向具体标的）</strong>';
  return `
    <div class="aa-hwg">
      <div class="aa-hwg-hd">
        <div class="aa-form-row">${title}${tallyHtml}<span class="aa-sub aa-mono">${esc(span)}</span></div>
        ${avgAlpha != null ? `<span class="aa-sub" title="该票相关决策的平均选股超额">超额 <strong class="aa-num ${clsSign(avgAlpha, 'aa-up', 'aa-down')}">${pct(avgAlpha)}</strong></span>` : ''}
      </div>
      <div class="aa-hwg-rows">${g.items.map(({ it, idx }) => renderDecisionRow(it, idx, subject, folds, tallies, rowDeltas)).join('')}</div>
    </div>
  `;
}

export function renderHomeworkParts(state, hw, opts = {}) {
  const seat = state?.seat;
  if (!seat) {
    const emptyHtml = `
      <section class="aa-card">
        <div class="aa-card-hd" data-aa-slot="hw-hd"><h3 class="aa-card-t">💬 盘中捎话与交易互动</h3></div>
        <div class="aa-empty" data-aa-slot="hw-list">招募并接入外部 AI 伙伴后，这里支持顺路捎话、查看「实买股 vs 淘汰备选股」选股超额对照，以及小鱼干 / 敲木鱼解压互动。</div>
      </section>
    `;
    return { hdInnerHtml: '<h3 class="aa-card-t">💬 盘中捎话与交易互动</h3>', noteBarHtml: '', noteMetaHtml: '', itemsHtml: '', fullCardHtml: emptyHtml };
  }

  const items = Array.isArray(hw?.items) ? hw.items : [];
  const summary = hw?.summary || state?.homework_summary || {};
  const fishTotal = Number(hw?.fish_count ?? state?.soul_capsule?.fish_count ?? 0) + Number(opts.fishDelta || 0);
  const woodfishTotal = Number(hw?.woodfish_count ?? state?.soul_capsule?.woodfish_count ?? 0) + Number(opts.woodfishDelta || 0);
  const avgCls = clsSign(summary.avg_pick_alpha_pct, 'aa-up', 'aa-down');
  const folds = opts.folds instanceof Set ? opts.folds : new Set();
  const tallies = hw?.reaction_tallies || state?.soul_capsule?.reaction_tallies || {};
  const rowDeltas = opts.rowStampDeltas || null;

  const groups = groupByStock(items.slice(0, 12).map((it, idx) => ({ it, idx, subject: subjectOf(it) })), (x) => x.subject.code || '__flat')
    .map((g) => ({ ...g, subject: g.items[0].subject }));
  const itemsHtml = groups.length
    ? groups.map((g) => renderStockGroup(g, folds, tallies, rowDeltas)).join('')
    : '<div class="aa-empty">尚无交易或观望记录。伙伴下单或记录空仓观望后，会自动生成「实买股 vs 淘汰股」对照表。</div>';

  const hdInnerHtml = `
    <h3 class="aa-card-t">💬 盘中捎话与交易互动</h3>
    <div class="aa-form-row">
      <span class="aa-cnt-badge is-gem" title="主人累计小鱼干印章">🐟 <span data-aa-fish-total>${fishTotal}</span></span>
      <span class="aa-cnt-badge is-mistake" title="主人累计敲木鱼印章">${WOODFISH_ICON_SVG}<span data-aa-woodfish-total>${woodfishTotal}</span></span>
      <span class="aa-sub" title="实买股相对同期淘汰股的平均超额收益">选股超额：</span>
      <strong class="aa-num ${avgCls}">${summary.avg_pick_alpha_pct != null ? pct(summary.avg_pick_alpha_pct) : '—'}</strong>
      <span class="aa-sub aa-num">（${summary.win_vs_rejected_count || 0}/${summary.compared_pairs || 0}）</span>
    </div>
  `;
  const noteBarHtml = renderNoteBar(state, hw, opts);
  const noteMetaHtml = renderPendingNoteMeta(state, hw);
  const fullCardHtml = `
    <section class="aa-card" data-aa-hw-card="${esc(seat.agent_id || '')}">
      <div class="aa-card-hd" data-aa-slot="hw-hd">${hdInnerHtml}</div>
      ${noteBarHtml}
      <div class="aa-list" data-aa-slot="hw-list">${itemsHtml}</div>
    </section>
  `;
  return { hdInnerHtml, noteBarHtml, noteMetaHtml, itemsHtml, fullCardHtml };
}

export function renderHomeworkCard(state, hw, opts = {}) {
  return renderHomeworkParts(state, hw, opts).fullCardHtml;
}

export function patchHomeworkTailDom(view, homework, state, fishDelta = 0, woodfishDelta = 0, rowStampDeltas = null) {
  if (!view) return;
  const hw = homework || {};
  const cap = state?.soul_capsule || {};
  const fEl = view.querySelector?.('[data-aa-fish-total]');
  if (fEl) fEl.textContent = String(Number(hw.fish_count ?? cap.fish_count ?? 0) + Number(fishDelta || 0));
  const wEl = view.querySelector?.('[data-aa-woodfish-total]');
  if (wEl) wEl.textContent = String(Number(hw.woodfish_count ?? cap.woodfish_count ?? 0) + Number(woodfishDelta || 0));
  const tallies = hw.reaction_tallies || cap.reaction_tallies || {};
  view.querySelectorAll?.('[data-aa-row-stamps]')?.forEach?.((el) => {
    const refTs = el.getAttribute?.('data-aa-row-stamps') || '';
    const cnt = resolveRowStampCounts(refTs, tallies, rowStampDeltas);
    el.innerHTML = renderRowStampBadges(cnt.fish, cnt.woodfish);
  });
}
