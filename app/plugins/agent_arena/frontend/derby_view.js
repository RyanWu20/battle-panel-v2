// app/plugins/agent_arena/frontend/derby_view.js · 模拟副本与战绩总控台（一键随机开考 + Tier A 超额Alpha进化 + Tier B 单场赛马与大金冠决胜）
import { esc, fmtNum, pct, clsSign } from '../../../web/shared/format.js';
import { drawDerbyChart, formatDerbyHoverSummary, hitTestDerbyX, seatSwatchClass } from './derby_chart.js?v=0.9.3';
import { labelOfThemeColor, themeColorClass } from './pixel_avatar.js?v=0.9.3';
import { renderPetAvatarImg, resolveChibiSkinId } from './companion_sprites.js?v=0.9.3';
import { renderCampaignDetailWorkspace } from './campaign_detail_view.js?v=0.9.3';
import { renderInlineActiveCampaignsCard } from './campaign_view.js?v=0.9.3';
import { renderDungeonLauncher } from './dungeon_launcher.js?v=0.9.3';
import { drawAlphaChart, formatAlphaHoverSummary, hitTestAlphaChartX, resolveClickedAlphaWindow, renderTierAProgressionCard } from './dungeon_alpha_chart.js?v=0.9.3';
import { filterCrossfireItems, renderDungeonDuelSection } from './dungeon_duel_cards.js?v=0.9.3';

export { filterCrossfireItems };

const STATUS_CN = {
  ONLINE: { text: '🟢 在线', cls: 'is-online' },
  PENDING_CHECKIN: { text: '⏳ 待报到', cls: 'is-pending' },
  SLEEPING: { text: '💤 休眠', cls: 'is-sleeping' },
  PAUSED: { text: '⏸ 休战省流', cls: 'is-paused' },
};

export const WIN_FILTERS = [
  ['all', '全部'],
  ['multi_pk', '多宠同台PK'],
  ['random', '随机副本'],
  ['classic', '经典剧本'],
  ['crossfire', '仅看同票交锋'],
];

export function filterTierBWindows(windows, filterKey = 'all') {
  const list = Array.isArray(windows) ? windows : [];
  if (!filterKey || filterKey === 'all') return list;
  if (filterKey === 'multi_pk') return list.filter((w) => w?.is_multi_pk || Number(w?.seat_count || 0) >= 2);
  if (filterKey === 'random') return list.filter((w) => Boolean(w?.is_random));
  if (filterKey === 'classic') return list.filter((w) => !w?.is_random);
  if (filterKey === 'crossfire') return list.filter((w) => Boolean(w?.has_crossfire));
  return list;
}

export function resolveTierBSelection(windows, selectedWindow = '', filterKey = 'all') {
  const filtered = filterTierBWindows(windows, filterKey);
  if (!filtered.length) {
    return { filtered: [], index: -1, current: null, prevKey: '', nextKey: '', fallbackTriggered: Boolean(selectedWindow) };
  }
  const hitIdx = selectedWindow ? filtered.findIndex((w) => w.window_key === selectedWindow) : -1;
  const index = hitIdx >= 0 ? hitIdx : 0;
  const current = filtered[index] || null;
  // filtered 按最新在前排列：◀ 上一场 指向更早一场 (index + 1)，下一场 ▶ 指向更新一场 (index - 1)
  const prevKey = index + 1 < filtered.length ? filtered[index + 1].window_key : '';
  const nextKey = index - 1 >= 0 ? filtered[index - 1].window_key : '';
  return {
    filtered,
    index,
    current,
    prevKey,
    nextKey,
    chronNumber: filtered.length - index,
    totalFiltered: filtered.length,
    fallbackTriggered: Boolean(selectedWindow && hitIdx < 0),
  };
}

function renderRankMedal(rank) {
  return rank === 1 ? '🥇 第 1 名' : (rank === 2 ? '🥈 第 2 名' : (rank === 3 ? '🥉 第 3 名' : `第 ${rank} 名`));
}

export function renderDerbyWorkspace(state, derby, opts = {}) {
  if (opts.campReplay) {
    return renderCampaignDetailWorkspace(opts.campReplay);
  }
  const seats = Array.isArray(state?.seats) ? state.seats : [];
  if (!seats.length) {
    return `
      <section class="aa-card">
        <div class="aa-card-hd">
          <h3 class="aa-card-t">🏰 模拟副本与战绩 · 历史沙箱试炼档案</h3>
          <button type="button" class="aa-btn primary" data-aa-act="open-recruit">+ 招募首只伙伴席位</button>
        </div>
        <div class="aa-empty"><p>当前尚未招募伙伴席位。招募外部 AI 伙伴后，可一键开启分层随机副本或经典剧本试炼，并在此复盘跨副本超额 Alpha 进化与同票交锋战绩。</p></div>
      </section>
    `;
  }

  const benchMode = opts.benchMode || 'both';
  const cfFilter = opts.cfFilter || 'all';
  const winFilter = opts.winFilter || 'all';
  const spectateUid = opts.spectateUid || '';
  const wins = Array.isArray(derby?.campaign_windows) ? derby.campaign_windows : [];
  const selInfo = resolveTierBSelection(wins, derby?.selected_window || '', winFilter);
  const curWin = selInfo.current;
  const effWinKey = curWin?.window_key || derby?.selected_window || '';
  const track = derby?.track || {};
  const board = Array.isArray(derby?.leaderboard) ? derby.leaderboard : [];
  const diversity = derby?.diversity || {};
  const hoverText = formatDerbyHoverSummary(track, opts.hoverIdx ?? -1);

  const winCountByFilter = Object.fromEntries(
    WIN_FILTERS.map(([k]) => [k, filterTierBWindows(wins, k).length]),
  );

  const filterPillsHtml = WIN_FILTERS.map(([k, lbl]) => (
    `<button type="button" class="aa-seg-pill${winFilter === k ? ' is-on' : ''}" data-aa-act="set-win-filter" data-aa-wfilter="${k}">${esc(lbl)} (${winCountByFilter[k] || 0})</button>`
  )).join('');

  const curRegBadge = curWin
    ? `<span class="aa-badge ${curWin.sealed ? 'is-sleeping' : (curWin.is_random ? 'is-pending' : '')}">${curWin.sealed ? '🕶️ 完赛揭晓' : esc(curWin.regime_label || '历史副本')}</span>`
    : '';

  const stepperHtml = curWin
    ? `
      <div class="aa-tierb-nav">
        <button type="button" class="aa-btn mini" data-aa-act="step-derby-win" data-aa-win="${esc(selInfo.prevKey)}"${!selInfo.prevKey ? ' disabled' : ''} title="切至更早一场副本">◀ 上一场</button>
        <div class="aa-tierb-cur">
          <span class="aa-badge aa-num">#${selInfo.chronNumber}/${selInfo.totalFiltered}</span>
          <strong>${esc(curWin.label || curWin.display_title || '当前副本')}</strong>
          ${curRegBadge}
        </div>
        <button type="button" class="aa-btn mini" data-aa-act="step-derby-win" data-aa-win="${esc(selInfo.nextKey)}"${!selInfo.nextKey ? ' disabled' : ''} title="切至更新一场副本">下一场 ▶</button>
      </div>
    `
    : `<span class="aa-sub">${wins.length ? '当前筛选条件下暂无匹配副本，请切换上方筛选胶囊' : '尚无历史副本记录，点击上方「🎲 一键随机开考」开启首场试炼'}</span>`;

  const seatReplayBtns = Array.isArray(curWin?.seat_replays) && curWin.seat_replays.length
    ? curWin.seat_replays.map((sr) => {
        const skin = resolveChibiSkinId(sr.chibi_skin || '', sr, Number(sr.slot_idx || 0));
        const tcCls = themeColorClass(sr.theme_color, Number(sr.slot_idx || 0));
        if (sr.status === 'ACTIVE') {
          const isWatch = Boolean(spectateUid && spectateUid === sr.replay_uid);
          return `<button type="button" class="aa-sib-pill ${tcCls}" data-aa-act="spectate-seat" data-aa-agent="${esc(sr.agent_id)}" data-aa-replay-uid="${esc(sr.replay_uid)}">${renderPetAvatarImg(skin, { size: 16 })}<span>${esc(sr.name)}</span><span>${isWatch ? '🎥 观战中' : '🎥 实况跟看'}</span></button>`;
        }
        const rCls = clsSign(sr.return_pct, 'aa-up', 'aa-down');
        return `<button type="button" class="aa-sib-pill ${tcCls}" data-aa-act="open-campaign-detail" data-aa-agent="${esc(sr.agent_id)}" data-aa-replay-uid="${esc(sr.replay_uid)}" title="打开「${esc(sr.name)}」本场零消耗逐笔回放">${renderPetAvatarImg(skin, { size: 16 })}<span>${esc(sr.name)}</span><span class="aa-num ${rCls}">${sr.return_pct != null ? pct(sr.return_pct) : '—'}</span><span>📼 战报回放</span></button>`;
      }).join('')
    : '';

  const legendItems = (track.series || []).map((s) => {
    const rCls = clsSign(s.latest_return_pct, 'aa-up', 'aa-down');
    const avSvg = renderPetAvatarImg(resolveChibiSkinId('', s, s.slot_idx), { size: 18 });
    return `<span class="aa-leg-item">${avSvg}<i class="aa-leg-swatch ${seatSwatchClass(s.slot_idx, s.theme_color)}"></i><strong>${esc(s.name)}</strong> <span class="aa-num ${rCls}">${s.latest_return_pct != null ? pct(s.latest_return_pct) : '—'}</span></span>`;
  }).join('');

  const boardRows = board.map((r) => {
    const st = STATUS_CN[r.status] || { text: '⚪ 待命', cls: '' };
    const retCls = clsSign(r.return_pct, 'aa-up', 'aa-down');
    const exCls = clsSign(r.excess_vs_sh_pct, 'aa-up', 'aa-down');
    const rc = r.risk_contract || {};
    const actRep = r.active_replay;
    const career = r.career || {};
    const isWatching = Boolean(actRep && spectateUid && spectateUid === actRep.replay_uid);
    const campTag = r.campaign_meta
      ? `<span class="aa-sub">${r.campaign_meta.blind_mode ? '🕶️盲测 · ' : ''}第${esc(r.campaign_meta.day_index)}/${esc(r.campaign_meta.campaign_days)}日</span>`
      : (actRep ? `<span class="aa-badge is-up">副本中 ${esc(actRep.day_index)}/${esc(actRep.campaign_days)}日</span>` : '');
    const dojoSuffix = career.dojo_count ? ` · 道场 ${career.dojo_count} 局` : '';
    const careerCntTxt = (career.finished_count || career.active_count)
      ? `完赛 ${career.finished_count || 0} 场${career.active_count ? ` (+${career.active_count}进行中)` : ''}${dojoSuffix}`
      : (career.dojo_count ? `道场 ${career.dojo_count} 局` : '待首训');
    const careerAvgCls = clsSign(career.avg_return_pct, 'aa-up', 'aa-down');
    const careerAvgTxt = career.avg_return_pct != null
      ? `<span class="${careerAvgCls}">均 ${pct(career.avg_return_pct)}</span> · 佳 ${pct(career.best_return_pct)}`
      : '—';

    return `
      <tr>
        <td><strong>${renderRankMedal(r.rank)}</strong></td>
        <td><div class="aa-form-row">${renderPetAvatarImg(resolveChibiSkinId('', r, r.slot_idx), { size: 24 })}<strong>${esc(r.name)}</strong><span class="aa-tc-pill ${themeColorClass(r.theme_color, r.slot_idx)}"><i class="aa-tc-dot ${themeColorClass(r.theme_color, r.slot_idx)}"></i>${esc(r.theme_color_label || labelOfThemeColor(r.theme_color, r.slot_idx))}</span><span class="aa-badge ${st.cls}">${esc(st.text)}</span>${campTag}</div></td>
        <td class="num">${esc(careerCntTxt)}</td>
        <td class="num">${careerAvgTxt}</td>
        <td class="num">${r.participating && r.equity != null ? fmtNum(r.equity, 0) : '<span class="aa-sub">本场未参训</span>'}</td>
        <td class="num ${retCls}"><strong>${r.return_pct != null ? pct(r.return_pct) : '—'}</strong></td>
        <td class="num ${exCls}">${r.excess_vs_sh_pct != null ? pct(r.excess_vs_sh_pct) : '—'}</td>
        <td class="num">${r.max_drawdown_pct != null ? `-${fmtNum(r.max_drawdown_pct, 2)}%` : '—'}</td>
        <td class="num">${r.win_rate_pct != null ? `${fmtNum(r.win_rate_pct, 1)}%` : '—'} <span class="aa-sub">(${r.trade_count || 0}笔)</span></td>
        <td class="num">${r.discipline_1r_rate_pct != null ? `${fmtNum(r.discipline_1r_rate_pct, 1)}%` : '—'}</td>
        <td>
          <span class="aa-badge ${rc.declared ? 'is-online' : ''}">${esc(rc.source_label || '流派初设')} · ${esc(rc.style_label || '全能均衡')}</span>
          <span class="aa-sub aa-num">单票≤${fmtNum(rc.max_single_pct, 0)}% / 总仓≤${fmtNum(rc.max_total_pct, 0)}% / 止损≤${fmtNum(rc.max_1r_pct, 1)}%</span>
        </td>
        <td>
          <div class="aa-form-row">
            ${actRep
              ? `<button type="button" class="aa-btn ${isWatching ? 'down' : 'up'} mini" data-aa-act="spectate-seat" data-aa-agent="${esc(r.agent_id)}" data-aa-replay-uid="${esc(actRep.replay_uid)}">${isWatching ? '🎥 观战中' : '🎥 观战'}</button>`
              : (r.campaign_meta?.replay_uid
                ? `<button type="button" class="aa-btn primary mini" data-aa-act="open-campaign-detail" data-aa-agent="${esc(r.agent_id)}" data-aa-replay-uid="${esc(r.campaign_meta.replay_uid)}">📼 战报回放</button>`
                : `<button type="button" class="aa-btn mini" data-aa-act="select-seat" data-aa-agent="${esc(r.agent_id)}">查看</button>`)}
            <details class="aa-more">
              <summary class="aa-btn mini" title="更多操作">⋯</summary>
              <div class="aa-menu-pop">
                <button type="button" class="aa-menu-item" data-aa-act="select-seat" data-aa-agent="${esc(r.agent_id)}">👁 切至该伙伴页</button>
                ${r.status === 'PAUSED'
                  ? `<button type="button" class="aa-menu-item" data-aa-act="toggle-pause-seat" data-aa-agent="${esc(r.agent_id)}" data-aa-paused="0">▶ 恢复参战</button>`
                  : `<button type="button" class="aa-menu-item" data-aa-act="toggle-pause-seat" data-aa-agent="${esc(r.agent_id)}" data-aa-paused="1">⏸ 休战省流</button>`}
                <div class="aa-menu-sep"></div>
                <button type="button" class="aa-menu-item is-danger" data-aa-act="open-delete-seat" data-aa-agent="${esc(r.agent_id)}">🗑️ 删除席位…</button>
              </div>
            </details>
          </div>
        </td>
      </tr>
    `;
  }).join('');

  const divCls = diversity.tone === 'warn' ? 'is-warn' : (diversity.tone === 'up' ? 'is-diverse' : '');

  return `
    ${renderDungeonLauncher(state, derby, {
      prefs: opts.dungeonPrefs,
      busy: opts.randomLaunchBusy,
      drawerOpen: opts.classicDrawerOpen,
      presets: opts.classicPresets,
    })}
    ${renderInlineActiveCampaignsCard(derby?.active_campaigns, opts.activeCampaignDetail, spectateUid)}
    ${renderTierAProgressionCard(derby?.progression, {
      metric: opts.alphaMetric,
      zoom: opts.alphaZoom,
      selectedWindow: effWinKey,
      hoverIdx: opts.alphaHoverIdx,
    })}

    <section class="aa-card" aria-label="单场副本赛马PK与同票交锋解剖舱">
      <div class="aa-card-hd">
        <div class="aa-form-row">
          <h3 class="aa-card-t">📈 副本训练净值走势 · 单场赛马与同票交锋复盘</h3>
        </div>
        <div class="aa-seg-grp" role="group" aria-label="副本场次筛选">${filterPillsHtml}</div>
      </div>

      <div class="aa-card-hd">
        ${stepperHtml}
        ${seatReplayBtns ? `<div class="aa-tierb-replays" role="group" aria-label="本场参战伙伴逐笔战报回放">${seatReplayBtns}</div>` : ''}
      </div>

      <div class="aa-chart-wrap">
        <div class="aa-card-hd">
          <div class="aa-legend">
            ${legendItems || '<span class="aa-sub">选定或完赛历史副本后在此绘制 0% 起点多宠同台净值赛马曲线</span>'}
            ${(benchMode === 'both' || benchMode === 'sh') ? `<span class="aa-leg-item"><i class="aa-leg-swatch is-sh"></i>🐇 上证指数 ${track.sh_latest_pct != null ? pct(track.sh_latest_pct) : '—'}</span>` : ''}
            ${(benchMode === 'both' || benchMode === 'alla') ? `<span class="aa-leg-item"><i class="aa-leg-swatch is-alla"></i>🐇 全A等权 ${track.alla_latest_pct != null ? pct(track.alla_latest_pct) : '—'}</span>` : ''}
          </div>
          <div class="aa-form-row">
            <button type="button" class="aa-btn mini${benchMode === 'both' ? ' primary' : ''}" data-aa-act="set-bench" data-aa-bench="both">双基准对比</button>
            <button type="button" class="aa-btn mini${benchMode === 'sh' ? ' primary' : ''}" data-aa-act="set-bench" data-aa-bench="sh">仅上证</button>
            <button type="button" class="aa-btn mini${benchMode === 'alla' ? ' primary' : ''}" data-aa-act="set-bench" data-aa-bench="alla">仅全A</button>
          </div>
        </div>
        <canvas class="aa-perf-canvas aa-derby-canvas" data-aa-derby-chart height="232"></canvas>
        <div class="aa-chart-readout aa-mono" data-aa-derby-hover>${esc(hoverText)}</div>
      </div>

      ${renderDungeonDuelSection(derby?.crossfire, { cfFilter, seatCount: seats.length })}
    </section>

    <section class="aa-card">
      <div class="aa-card-hd">
        <h3 class="aa-card-t">🏆 伙伴副本训练战绩榜与风控契约分野</h3>
        <span class="aa-sub">汇总各伙伴累计副本通关成绩与当前所选副本场次排行</span>
      </div>
      ${diversity.summary ? `<div class="aa-diversity-bar ${divCls}">🧭 ${esc(diversity.summary)}</div>` : ''}
      <div class="aa-tbl-wrap">
        <table class="aa-hw-tbl">
          <thead><tr><th>名次</th><th>参训伙伴</th><th class="num">累计副本</th><th class="num">历次均收益 / 最佳</th><th class="num">本场权益</th><th class="num">本场收益</th><th class="num">跑赢上证</th><th class="num">本场回撤</th><th class="num">平仓胜率</th><th class="num">1R守纪率</th><th>风控契约与风格分野</th><th>观战 / 管控</th></tr></thead>
          <tbody>${boardRows}</tbody>
        </table>
      </div>
    </section>
  `;
}

export function drawDerbyViewCharts(card) {
  const aCanvas = card._view?.querySelector?.('[data-aa-alpha-chart]');
  if (aCanvas) {
    card._alphaChartModel = drawAlphaChart(aCanvas, card._derby?.progression, {
      metric: card._alphaMetric, zoom: card._alphaZoom, selectedWindow: card._derbyWindow, hoverIdx: card._alphaHoverIdx,
    });
  }
  const dCanvas = card._view?.querySelector?.('[data-aa-derby-chart]');
  if (dCanvas) {
    card._derbyChartModel = drawDerbyChart(dCanvas, card._derby?.track, { benchMode: card._benchMode, hoverIdx: card._hoverIdx });
  }
}

export function handleDerbyCanvasHover(card, ev) {
  const aCanvas = ev.target?.closest?.('[data-aa-alpha-chart]');
  if (aCanvas && card._alphaChartModel) {
    const idx = hitTestAlphaChartX(card._alphaChartModel, ev.clientX - aCanvas.getBoundingClientRect().left);
    if (idx !== card._alphaHoverIdx) {
      card._alphaHoverIdx = idx;
      drawDerbyViewCharts(card);
      const el = card._view?.querySelector?.('[data-aa-alpha-hover]');
      if (el) el.textContent = formatAlphaHoverSummary(card._alphaChartModel, idx);
    }
    return true;
  }
  const dCanvas = ev.target?.closest?.('[data-aa-derby-chart]');
  if (dCanvas && card._derbyChartModel) {
    const idx = hitTestDerbyX(card._derbyChartModel, ev.clientX - dCanvas.getBoundingClientRect().left);
    if (idx !== card._hoverIdx) {
      card._hoverIdx = idx;
      drawDerbyViewCharts(card);
      const el = card._view?.querySelector?.('[data-aa-derby-hover]');
      if (el) el.textContent = formatDerbyHoverSummary(card._derby?.track, idx);
    }
    return true;
  }
  return false;
}

export function handleDerbyCanvasLeave(card, ev) {
  if (ev.target?.matches?.('[data-aa-alpha-chart]')) {
    if (card._alphaHoverIdx !== -1) {
      card._alphaHoverIdx = -1;
      drawDerbyViewCharts(card);
      const el = card._view?.querySelector?.('[data-aa-alpha-hover]');
      if (el) el.textContent = formatAlphaHoverSummary(card._alphaChartModel, -1);
    }
    return true;
  }
  if (ev.target?.matches?.('[data-aa-derby-chart]')) {
    if (card._hoverIdx !== -1) {
      card._hoverIdx = -1;
      drawDerbyViewCharts(card);
      const el = card._view?.querySelector?.('[data-aa-derby-hover]');
      if (el) el.textContent = formatDerbyHoverSummary(card._derby?.track, -1);
    }
    return true;
  }
  return false;
}

export async function handleAlphaCanvasClick(card, ev) {
  const aCanvas = ev.target?.closest?.('[data-aa-alpha-chart]');
  if (!aCanvas || !card._alphaChartModel) return false;
  const idx = hitTestAlphaChartX(card._alphaChartModel, ev.clientX - aCanvas.getBoundingClientRect().left);
  const nextWin = resolveClickedAlphaWindow(card._alphaChartModel, idx, card._derbyWindow);
  if (nextWin) {
    if (resolveTierBSelection(card._derby?.campaign_windows || [], nextWin, card._winFilter).fallbackTriggered) card._winFilter = 'all';
    card._derbyWindow = nextWin;
    card._hoverIdx = -1;
    await card._loadDerby();
    card._render();
  }
  return true;
}

export async function handleDerbyViewAction(card, act, actBtn) {
  if (act === 'set-derby-agent') {
    card._derbyAgentFilter = actBtn.getAttribute('data-aa-agent') || 'all';
    card._alphaHoverIdx = -1; card._hoverIdx = -1;
    await card._loadDerby(); card._render();
    return true;
  }
  if (act === 'set-alpha-metric') { card._alphaMetric = actBtn.getAttribute('data-aa-metric') || 'alpha'; card._alphaHoverIdx = -1; card._render(); return true; }
  if (act === 'set-alpha-zoom') { card._alphaZoom = actBtn.getAttribute('data-aa-zoom') || '20'; card._alphaHoverIdx = -1; card._render(); return true; }
  if (act === 'set-win-filter') {
    card._winFilter = actBtn.getAttribute('data-aa-wfilter') || 'all';
    const sel = resolveTierBSelection(card._derby?.campaign_windows || [], card._derbyWindow, card._winFilter);
    if (sel.current?.window_key && sel.current.window_key !== card._derbyWindow) {
      card._derbyWindow = sel.current.window_key; card._hoverIdx = -1; await card._loadDerby();
    }
    card._render();
    return true;
  }
  if (act === 'step-derby-win') {
    const wk = actBtn.getAttribute('data-aa-win') || '';
    if (wk && wk !== card._derbyWindow) { card._derbyWindow = wk; card._hoverIdx = -1; await card._loadDerby(); card._render(); }
    return true;
  }
  if (act === 'set-cf-filter') { card._cfFilter = actBtn.getAttribute('data-aa-cf') || 'all'; card._render(); return true; }
  return false;
}
