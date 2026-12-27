// sector 工作台 v2.1 · 全量宽表工作台（58% 左宽表 + 42% 右常驻解剖舱 Master-Detail，9 列微数据条，50 行瞬切分页，PIT 历史日期透传）
import {
  el, esc, SORT_TITLE_CN, SCORE_TIP, passRkFilter, barDecor,
  boardScoreTip, bindHoverTip, mvHtml, fmtPct, fmtPp, fmtPctNum, clsNum,
} from './board.js';
import { LEVEL_NAME, BADGE_SORT_KEYS } from './compute.js';
import { mlBadgeEl } from './mainline_view.js';
import { renderInspectorPane } from './inspector_pane.js';
import { ensureRankingCss } from './ranking_css.js';
import {
  ensureSectorV3Css, resolveV3Info, exTop1BadgesEl, renderDualAnchorCellEl, renderExTop1CellEl,
} from './sector_v3_cells.js';

const PAGE_SIZE = 50;

function isMainlineAligned(c, benchDate) {
  const ml = c.mainline;
  if (!ml?.available) return false;
  return !benchDate ? !ml.asof : (!!ml.asof && ml.asof === benchDate);
}

function buildInspectorSelection(c, row, benchDate, winN, mlAligned) {
  if (!row) return null;
  const fm = c.flowMap?.[row.code] || {};
  const mlSec = mlAligned
    ? ((c.mainline?.sectors || []).find((s) => s.code === row.code) || c.mainline?.by_code?.[row.code] || null)
    : null;
  const v3 = resolveV3Info(fm.v3, mlSec);
  const data = {
    ...(mlSec || {}),
    ...v3,
    code: row.code,
    name: row.name || row.code,
    level: c.level,
    l1: row.l1 || '',
    rank: row.rank,
    score: row.score,
    bull: fm.bull,
    pct: fm.real_pct ?? mlSec?.pct ?? null,
    amv_pct: fm.amv_pct ?? null,
    bench_date: benchDate,
  };
  if (!mlSec) {
    const bits = [
      row.l1 ? `一级大类：${row.l1}` : `${LEVEL_NAME[c.level] || c.level}`,
      `基准日 ${benchDate || '—'}`,
      `${winN}日权重Δ ${fmtPp(row.d)}pp`,
      fm.amv_pct != null ? `活跃 ${fmtPctNum(fm.amv_pct)}` : '',
      fm.real_pct != null ? `真实 ${fmtPctNum(fm.real_pct)}` : '',
      fm.main != null ? `主力 ${fm.main > 0 ? '+' : ''}${(fm.main / 10000).toFixed(2)}亿` : '',
    ].filter(Boolean);
    data.reason = bits.join(' · ');
  }
  return {
    kind: 'sector',
    key: 'rk:' + row.code,
    dateOverride: benchDate,
    period: winN,
    data,
  };
}

function sortRowsWithDir(rows, C, sortKey, sortDir) {
  const dir = sortDir > 0 ? 1 : -1;
  return rows.slice().sort((a, b) => {
    if (a.code === 'ALL' && b.code !== 'ALL') return -1;
    if (b.code === 'ALL' && a.code !== 'ALL') return 1;
    const va = C.sortValOf(a, sortKey), vb = C.sortValOf(b, sortKey);
    const na = va == null || !isFinite(Number(va)), nb = vb == null || !isFinite(Number(vb));
    if (na && nb) return (a.j || 0) - (b.j || 0);
    if (na) return 1;
    if (nb) return -1;
    if (vb === va) return (a.j || 0) - (b.j || 0);
    return dir < 0 ? (vb - va) : (va - vb);
  });
}

function buildBoardStreakEl(C, r, dayB, winN, drillL1, sk) {
  if (!BADGE_SORT_KEYS.has(sk) || r.code === 'ALL') return null;
  const sets = C.boardSets(dayB, winN, drillL1);
  if (!sets || !sets.inSet.has(r.j)) return null;
  const st = C.boardStatus(dayB, winN, drillL1, r.j, 'in');
  if (st.streak >= 2) return el('span', { class: 'rk-tag is-streak' + (st.streak >= 3 ? ' hot' : ''), title: `连续 ${st.streak} 个交易日位居同侧前 10%` }, `连${st.streak}`);
  if (st.isReentry) return el('span', { class: 'rk-tag is-re', title: '近 3 日内再次重返前 10%' }, '重入');
  if (st.isNew) return el('span', { class: 'rk-tag is-new', title: '新晋跻身前 10%' }, 'NEW');
  return null;
}

export function renderRankingWorkbench(c, C, rawAllRows) {
  const doc = typeof document !== 'undefined' ? document : null;
  ensureRankingCss(doc); ensureSectorV3Css(doc);
  const lvName = LEVEL_NAME[c.level] || c.level;
  const winN = c._effectiveWin();
  const sk = c.sortKey || 'd';
  const sDir = c.sortDir || -1;
  const benchDate = c.rankRecent?.dates?.[c.dayB] || '';
  const mlAligned = isMainlineAligned(c, benchDate);
  const mlMap = mlAligned ? (c.mainline?.by_code || {}) : {};
  const flowMap = c.flowMap || {}, flowMeta = c.flowMeta || null;

  const filtered = (rawAllRows || []).filter((r) => passRkFilter(r, c.mlTableFilter, mlMap, flowMap, c.rkQuery));
  const sorted = sortRowsWithDir(filtered, C, sk, sDir);
  const total = sorted.length;

  const showAll = !!c.rkShowAll;
  const totalPages = showAll ? 1 : Math.max(1, Math.ceil(total / PAGE_SIZE));
  if (!Number.isInteger(c.rkPage) || c.rkPage < 0) c.rkPage = 0;
  if (c.rkPage >= totalPages) c.rkPage = totalPages - 1;
  const start = showAll ? 0 : (c.rkPage * PAGE_SIZE);
  const pageRows = showAll ? sorted : sorted.slice(start, start + PAGE_SIZE);

  const activeRow = sorted.find((r) => r.code === c._rkSelCode) || pageRows[0] || sorted[0] || null;
  if (activeRow) c._rkSelCode = activeRow.code;

  const wb = el('div', { class: 'rk-workbench', 'data-rk-workbench': '1' });
  const master = el('div', { class: 'rk-master' });
  const dock = el('div', { class: 'rk-detail-dock' });
  wb.append(master, dock);

  const hd = el('div', { class: 'rk-hd' });
  const titleWrap = el('div', { class: 'rk-title' });
  const sortLabel = SORT_TITLE_CN[sk] || '权重变化';
  titleWrap.append(
    el('span', { 'data-rk-title': '1' }, `${lvName} · ${winN}日${sortLabel} 全量宽表（${total}${total !== (rawAllRows?.length || 0) ? ` / ${rawAllRows?.length || 0}` : ''}）`),
  );
  if (c.drillL1) titleWrap.append(el('span', { class: 'sec-cp-pill' }, `大类：${c.drillL1}`));
  if (flowMeta?.live) {
    const isClose = flowMeta.phase === 'post_close_transition';
    titleWrap.append(el('span', {
      class: 'sec-live-badge' + (isClose ? ' is-close' : ''),
      title: `真实涨跌已叠加当日${isClose ? '收盘定格' : '盘中实时'}行情（${flowMeta.date || ''}）；活跃涨跌仍为 0AMV 口径`,
    }, isClose ? '涨跌收盘实时' : '涨跌实时'));
  }
  hd.append(
    titleWrap,
    el('span', { class: 'rk-sub' }, `基准日 ${benchDate || '—'} · 单击行免弹窗刷右舱 · 双击或点「深潜 ↗」开全屏卡`),
  );
  master.append(hd);

  if (!total) {
    const emptyReason = (rawAllRows?.length || 0) > 0
      ? '当前快筛或搜索条件下无匹配板块，可点工具栏「× 重置」或清空关键词'
      : `该基准日历史不足 ${winN} 天或暂无排行数据`;
    master.append(el('div', { class: 'rb-empty' }, emptyReason));
    dock.append(renderInspectorPane(c, null));
    return wb;
  }

  const maxOf = (fn) => sorted.reduce((mx, r) => {
    const v = fn(r);
    return (v != null && isFinite(Number(v))) ? Math.max(mx, Math.abs(Number(v))) : mx;
  }, 0);
  const maxD = maxOf((r) => r.d);
  const maxMain = maxOf((r) => flowMap[r.code]?.main);
  const maxAp = maxOf((r) => flowMap[r.code]?.amv_pct);
  const maxRp = maxOf((r) => flowMap[r.code]?.real_pct);
  const maxWt = maxOf((r) => r.weight);

  const realLbl = (flowMeta?.live && winN === 1) ? '当日真实' : `${winN}日真实`;
  const colDefs = [
    ['rank', '排名', 'col-rk', true, '当前排序名次及较前一交易日同口径名次升降（点此按名次跃升排序）'],
    [null, '板块 / 信号徽标', 'col-nm', false, '双轨多空确认 + 板块名称 + 0AMV主线阶段签 + 题材图谱直达 + 前10%连榜勋章'],
    ['score', '迁移', 'col-sc', true, SCORE_TIP],
    ['weight', '权重%', 'col-wt', true, '板块活跃市值占全A活跃市值比重（%）'],
    ['d', `${winN}日Δpp`, 'col-dl', true, `${winN}日活跃市值权重变化（百分点 pp，衬底双向微数据条）`],
    ['amv_pct', `${winN}日活跃`, 'col-ap', true, `${winN}日 0AMV 活跃市值环比涨跌幅（%）`],
    ['real_pct', realLbl, 'col-rl', true, '同花顺板块指数涨跌幅（%）'],
    ['s_dual', '双锚水位', 'col-cw', true, '双锚纵向水位 S_dual = 0.65×长P750 + 0.35×短P120 + 四态风控胶囊（不掺入 0AMV 总分）'],
    ['ex_top1', '去首净额/广度', 'col-ex', true, '剔除榜首单股后的 1d 主力净额（副标含 3d 累计）+ 净流入广度%，识别单股独舞与主升黄金区'],
    ['main', `${winN}日主力`, 'col-mn', true, `${winN}日主力资金净流入（亿元，衬底双向微数据条）`],
    [null, '深潜', 'col-act', false, '打开 60 日黄白线与全成分股大表全屏弹窗'],
  ];

  const tblWrap = el('div', { class: 'rk-tbl-wrap' });
  const tbl = el('table', { class: 'rk-tbl', 'aria-label': `${lvName}全量排行宽表` });
  const colg = el('colgroup');
  const theadRow = el('tr');
  for (const [k, label, cls, sortable, tip] of colDefs) {
    colg.append(el('col', { class: cls }));
    const isOn = sortable && sk === k;
    const arrow = isOn ? (sDir > 0 ? ' ▴' : ' ▾') : '';
    const th = el('th', {
      class: `${cls}${sortable ? ' is-sort' : ''}${isOn ? ' is-on' : ''}`,
      'data-rk-sort': k || null,
      title: tip,
      onclick: sortable ? () => { c.rkPage = 0; c._onSort(k); } : null,
    }, label + arrow);
    theadRow.append(th);
  }
  const thead = el('thead');
  thead.append(theadRow);
  const tbody = el('tbody');

  const rowMap = new Map(sorted.map((r) => [r.code, r]));
  const syncSelection = (targetRow) => {
    const rowObj = targetRow || activeRow;
    c._rkSelCode = rowObj ? rowObj.code : '';
    c._ispSubCode = null;
    const sel = buildInspectorSelection(c, rowObj, benchDate, winN, mlAligned);
    for (const tr of tbody.querySelectorAll('tr.rk-row')) {
      const on = tr.dataset.code === c._rkSelCode;
      tr.classList.toggle('is-sel', on);
      tr.setAttribute('aria-selected', String(on));
    }
    for (const inl of tbody.querySelectorAll('tr.rk-inline-row')) {
      const on = inl.dataset.forCode === c._rkSelCode;
      inl.classList.toggle('is-open', on);
      const slot = inl.querySelector('.rk-inline-isp');
      if (slot) {
        slot.textContent = '';
        if (on && sel) slot.append(renderInspectorPane(c, sel));
      }
    }
    dock.classList.toggle('has-inline-host', !!sel);
    dock.textContent = '';
    dock.append(renderInspectorPane(c, sel));
  };

  pageRows.forEach((r, idx) => {
    const rankNo = start + idx + 1;
    const fm = flowMap[r.code] || {};
    const ap = fm.amv_pct ?? null, rp = fm.real_pct ?? null, mn = fm.main;
    const isSel = r.code === c._rkSelCode;

    const tr = el('tr', {
      class: 'rk-row' + (isSel ? ' is-sel' : ''),
      tabindex: '0',
      'aria-selected': String(isSel),
      'data-ctx': 'sector',
      'data-code': r.code,
      'data-name': r.name || r.code,
      onclick: (ev) => {
        if (ev.target?.closest?.('[data-rk-dive],[data-sec-concept],button,a')) return;
        syncSelection(rowMap.get(r.code) || r);
      },
      ondblclick: (ev) => {
        if (ev.target?.closest?.('[data-rk-dive],[data-sec-concept],button,a')) return;
        c._openDetail(r.code, r.name, c.level);
      },
      onkeydown: (ev) => {
        if (ev.key === 'Enter' || ev.key === ' ') {
          if (ev.target?.closest?.('button,a,[data-sec-concept]')) return;
          ev.preventDefault();
          syncSelection(rowMap.get(r.code) || r);
        }
      },
    });

    const tdRk = el('td', { class: 'col-rk' + (sk === 'rank' ? ' is-sort-col' : '') });
    tdRk.append(el('span', { class: 'rk-rk-cell', html: `<span class="rk-rk-no">#${rankNo}</span>${mvHtml(r.rank, r.rankPrev)}` }));

    const tdNm = el('td', { class: 'col-nm' });
    const nmWrap = el('div', { class: 'rk-nm-cell nm' });
    if (fm.bull != null) {
      nmWrap.append(el('span', {
        class: 'dk ' + (fm.bull ? 'bull' : 'bear'),
        title: fm.bull ? '双轨确认多头（AMV 站上 MA10）' : '双轨确认空头（AMV 跌破 MA10）',
      }, fm.bull ? '多' : '空'));
    }
    nmWrap.append(el('span', {
      class: 'rk-nm-t nm-t',
      title: `${r.name || r.code} (${r.code})${r.l1 ? ' · 一级大类：' + r.l1 : ''} · 单击刷右舱，双击开全屏详情`,
    }, r.name || r.code));
    const v3 = resolveV3Info(fm.v3, mlMap[r.code]);
    const mlEl = mlBadgeEl(mlMap[r.code]);
    if (mlEl) nmWrap.append(mlEl);
    const v3Badges = exTop1BadgesEl(v3, { showProxy: false });
    if (v3Badges) nmWrap.append(v3Badges);
    const streakEl = buildBoardStreakEl(C, r, c.dayB, winN, c.drillL1, sk);
    if (streakEl) nmWrap.append(streakEl);
    if (r.l1 && !c.drillL1 && c.level !== 'CONCEPT') {
      nmWrap.append(el('span', { class: 'rk-l1-sub', title: `所属一级大类：${r.l1}` }, r.l1));
    }
    tdNm.append(nmWrap);

    const scBar = sk === 'score' ? barDecor(r.score, 100, false, true) : { cls: '', style: null };
    const tdSc = el('td', { class: 'col-sc' + scBar.cls, style: scBar.style });
    const scSpan = el('span', {
      class: 'rk-sc-val' + (r.score == null ? ' flat' : (r.score >= 70 ? ' hot' : (r.score <= 30 ? ' cold' : ''))),
      title: SCORE_TIP,
    }, r.score == null ? '—' : String(r.score));
    bindHoverTip(scSpan, () => boardScoreTip(C, r.j, c.dayB, c.drillL1), c._tipShow?.bind(c), c._tipHide?.bind(c));
    tdSc.append(scSpan);

    const wtBar = sk === 'weight' ? barDecor(r.weight, maxWt, false, true) : { cls: '', style: null };
    const tdWt = el('td', { class: 'col-wt' + wtBar.cls, style: wtBar.style }, fmtPct(r.weight));

    const dlBar = barDecor(r.d, maxD, true, sk === 'd');
    const tdDl = el('td', { class: `col-dl ${clsNum(r.d)}${dlBar.cls}`, style: dlBar.style }, fmtPp(r.d));

    const apBar = sk === 'amv_pct' ? barDecor(ap, maxAp, true, true) : { cls: '', style: null };
    const tdAp = el('td', { class: `col-ap ${clsNum(ap)}${apBar.cls}`, style: apBar.style }, fmtPctNum(ap));

    const rpBar = sk === 'real_pct' ? barDecor(rp, maxRp, true, true) : { cls: '', style: null };
    const tdRl = el('td', { class: `col-rl ${clsNum(rp)}${rpBar.cls}`, style: rpBar.style }, fmtPctNum(rp));

    const tdCw = el('td', { class: 'col-cw' + (sk === 's_dual' ? ' is-sort-col' : '') });
    tdCw.append(renderDualAnchorCellEl(v3));

    const tdEx = el('td', { class: 'col-ex' + (sk === 'ex_top1' ? ' is-sort-col' : '') });
    tdEx.append(renderExTop1CellEl(v3));

    const mnBar = barDecor(mn, maxMain, true, sk === 'main');
    const tdMn = el('td', {
      class: `col-mn ${clsNum(mn)}${mnBar.cls}`,
      style: mnBar.style,
      title: `主力动向（L2_AMO复刻，${winN}日累加，${fm.main_days || 0}日有效，亿元）`,
    }, mn == null ? '—' : `${mn > 0 ? '+' : ''}${(mn / 10000).toFixed(2)}亿`);

    const tdAct = el('td', { class: 'col-act' });
    tdAct.append(el('button', {
      type: 'button',
      class: 'ml-dive-btn rk-dive-btn',
      'data-rk-dive': r.code,
      title: `打开「${r.name || r.code}」全屏深度弹窗（60日黄白线 + 全成分表）`,
      onclick: (ev) => { ev.stopPropagation(); c._openDetail(r.code, r.name, c.level); },
    }, '深潜 ↗'));

    tr.append(tdRk, tdNm, tdSc, tdWt, tdDl, tdAp, tdRl, tdCw, tdEx, tdMn, tdAct);
    const inlTr = el('tr', { class: 'rk-inline-row' + (isSel ? ' is-open' : ''), 'data-for-code': r.code });
    const inlTd = el('td', { colspan: '11' });
    inlTd.append(el('div', { class: 'rk-inline-isp' }));
    inlTr.append(inlTd);
    tbody.append(tr, inlTr);
  });

  tbl.append(colg, thead, tbody);
  tblWrap.append(tbl);
  master.append(tblWrap);

  const pager = el('div', { class: 'rk-pager', 'data-rk-pager': '1' });
  const rangeTxt = showAll || total <= PAGE_SIZE
    ? `显示全部 ${total} 个板块`
    : `第 ${c.rkPage + 1} / ${totalPages} 页（#${start + 1}–#${Math.min(total, start + PAGE_SIZE)} / 共 ${total} 个）`;
  pager.append(el('span', { class: 'rk-pg-info' }, rangeTxt));
  const acts = el('div', { class: 'rk-pg-acts' });
  if (!showAll && total > PAGE_SIZE) {
    acts.append(
      el('button', {
        type: 'button', class: 'step', disabled: c.rkPage <= 0 ? '' : null,
        onclick: () => { if (c.rkPage > 0) { c.rkPage--; c._render(); } },
      }, '上一页'),
      el('button', {
        type: 'button', class: 'step', disabled: c.rkPage >= totalPages - 1 ? '' : null,
        onclick: () => { if (c.rkPage < totalPages - 1) { c.rkPage++; c._render(); } },
      }, '下一页'),
    );
  }
  if (total > PAGE_SIZE) {
    acts.append(el('button', {
      type: 'button',
      class: 'sec-qbtn' + (showAll ? ' on' : ''),
      'data-rk-show-all': '1',
      onclick: () => { c.rkShowAll = !showAll; c.rkPage = 0; c._render(); },
    }, showAll ? `收起分页 (${PAGE_SIZE}/页)` : `展开全表 (${total})`));
  }
  pager.append(acts);
  master.append(pager);

  syncSelection(activeRow);
  return wb;
}
