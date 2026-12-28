// app/plugins/agent_arena/frontend/dungeon_duel_cards.js · 同票交锋决胜台与 30px 斜倾立体双层 SVG 大金冠 / 铁血避险银盾（T1-T8 零裸色零抖动）
import { esc, fmtNum, pct, clsSign } from '../../../web/shared/format.js';
import { renderPetAvatarImg, resolveChibiSkinId } from './companion_sprites.js?v=0.9.3';

export const CF_FILTERS = [
  ['all', '全部交锋'],
  ['co_hold', '🤝 同票交锋'],
  ['head_on', '⚔️ 反手对狙'],
  ['reject_slap', '🎯 弃子打脸'],
];

export function filterCrossfireItems(items, filterKey = 'all') {
  const base = (Array.isArray(items) ? items : []).filter((it) => it && it.category !== 'sentinel_clash');
  return (!filterKey || filterKey === 'all') ? base : base.filter((it) => it.category === filterKey);
}

export function renderTrophyBadgeSvg(badgeKind) {
  if (badgeKind === 'gold_crown') {
    return `
      <svg class="aa-trophy-svg is-gold-crown" width="30" height="30" viewBox="0 0 32 32" aria-hidden="true" focusable="false">
        <path class="cr-back" d="M4 23 L2.5 10.5 L10.5 16 L16 6.5 L21.5 16 L29.5 10.5 L28 23 Z" />
        <path class="cr-front" d="M5.2 22.5 L4.2 12.2 L11 16.8 L16 8.2 L21 16.8 L27.8 12.2 L26.8 22.5 Z" />
        <rect class="cr-band" x="5" y="22.5" width="22" height="4.2" rx="1.6" />
        <circle class="cr-gem" cx="16" cy="7.2" r="2.1" />
        <circle class="cr-gem" cx="4" cy="10.4" r="1.6" />
        <circle class="cr-gem" cx="28" cy="10.4" r="1.6" />
        <circle class="cr-spark" cx="16" cy="17.2" r="1.5" />
      </svg>
    `;
  }
  if (badgeKind === 'silver_shield') {
    return `
      <svg class="aa-trophy-svg is-silver-shield" width="30" height="30" viewBox="0 0 32 32" aria-hidden="true" focusable="false">
        <path class="sh-outer" d="M16 3.2 L26.8 7.4 V15.6 C26.8 22.2 22.1 27.1 16 29.2 C9.9 27.1 5.2 22.2 5.2 15.6 V7.4 Z" />
        <path class="sh-inner" d="M16 6.0 L24.2 9.2 V15.4 C24.2 20.6 20.6 24.5 16 26.3 C11.4 24.5 7.8 20.6 7.8 15.4 V9.2 Z" />
        <path class="sh-crest" d="M12.2 16.1 L14.9 18.8 L20.2 13.3" />
      </svg>
    `;
  }
  return '';
}

function renderSideMetrics(side) {
  if (side.account_contribution_pct == null && side.stock_return_pct == null && side.peak_position_pct == null) {
    return '';
  }
  const cCls = clsSign(side.account_contribution_pct, 'aa-up', 'aa-down');
  const rCls = clsSign(side.stock_return_pct, 'aa-up', 'aa-down');
  return `
    <div class="aa-cf-metrics aa-num">
      <span class="aa-cf-met">
        <small>净值贡献</small>
        <strong class="${cCls}">${side.account_contribution_pct != null ? pct(side.account_contribution_pct) : '—'}</strong>
      </span>
      <span class="aa-cf-met">
        <small>该票收益</small>
        <strong class="${rCls}">${side.stock_return_pct != null ? pct(side.stock_return_pct) : '—'}</strong>
      </span>
      <span class="aa-cf-met">
        <small>峰值仓位</small>
        <strong>${side.peak_position_pct != null ? `${fmtNum(side.peak_position_pct, 1)}%` : '—'}</strong>
      </span>
    </div>
  `;
}

export function renderDungeonDuelSection(crossfire, opts = {}) {
  const cfFilter = opts.cfFilter || 'all';
  const seatCount = Number(opts.seatCount || 0);
  const allDungeonCf = filterCrossfireItems(crossfire?.items, 'all');
  const cfItems = filterCrossfireItems(allDungeonCf, cfFilter);
  const cfCountByKey = {
    all: allDungeonCf.length,
    co_hold: allDungeonCf.filter((x) => x.category === 'co_hold').length,
    head_on: allDungeonCf.filter((x) => x.category === 'head_on').length,
    reject_slap: allDungeonCf.filter((x) => x.category === 'reject_slap').length,
  };

  const cardsHtml = cfItems.length
    ? cfItems.map((it) => {
        const cState = String(it.crown_state || '');
        const headBadgeCls = cState === 'gold_crown'
          ? 'is-pending'
          : (cState === 'silver_shield'
            ? 'is-sleeping'
            : (it.tone === 'up' ? 'is-up' : (it.tone === 'down' ? 'is-down' : 'is-pending')));
        const stkBtn = it.ts_code
          ? (String(it.ts_code).startsWith('STK-')
            ? `<strong class="aa-mono">${esc(it.ts_code)}</strong>`
            : `<button type="button" class="aa-code-btn" data-aa-kline="${esc(it.ts_code)}" data-aa-kname="${esc(it.stock_name)}" data-open-kline="${esc(it.ts_code)}" data-open-name="${esc(it.stock_name)}">${esc(it.stock_name)} ${esc(it.ts_code)}</button>`)
          : `<strong>${esc(it.stock_name || '')}</strong>`;

        const sidesHtml = (it.sides || []).map((s, idx) => {
          const isWin = Boolean(s.is_winner);
          const bKind = String(s.badge_kind || (isWin ? (cState === 'silver_shield' ? 'silver_shield' : 'gold_crown') : ''));
          const isShield = isWin && bKind === 'silver_shield';
          const isLose = Boolean(s.is_loser) || (!isWin && (cState === 'gold_crown' || cState === 'silver_shield'));
          const sideCls = `aa-cf-side${isWin ? ' is-winner' : ''}${isShield ? ' is-shield' : ''}${isLose ? ' is-loser' : ''}`;
          const rBadge = s.role_tone === 'up' ? 'is-up' : (s.role_tone === 'down' ? 'is-down' : (s.role_tone === 'warn' ? 'is-pending' : 'is-sleeping'));
          const skinId = resolveChibiSkinId(s.chibi_skin || '', s, Number(s.slot_idx ?? idx));
          const trophyHtml = (isWin && bKind)
            ? `<span class="aa-cf-trophy" title="${esc(s.badge_label || '同票胜出')}" aria-label="${esc(s.badge_label || '同票胜出')}">${renderTrophyBadgeSvg(bKind)}</span>`
            : '';
          const winPill = (isWin && s.badge_label)
            ? `<span class="aa-badge ${isShield ? 'is-sleeping' : 'is-pending'}">${isShield ? '🛡️' : '👑'} ${esc(s.badge_label)}</span>`
            : '';

          return `
            <div class="${sideCls}">
              ${trophyHtml}
              <div class="aa-form-row">
                ${renderPetAvatarImg(skinId, { size: 20 })}
                <strong>${esc(s.agent_name)}</strong>
                <span class="aa-badge ${rBadge}">${esc(s.role)}</span>
                ${s.price != null ? `<span class="aa-sub aa-mono">@ ${fmtNum(s.price, 2)}</span>` : ''}
                ${winPill}
              </div>
              ${renderSideMetrics(s)}
              <div class="aa-sub">${esc(s.reason || '—')}</div>
            </div>
          `;
        }).join('');

        return `
          <article class="aa-cf-card">
            <div class="aa-card-hd">
              <div class="aa-form-row">
                <span class="aa-badge ${headBadgeCls}">${esc(it.icon)} ${esc(it.category_label)}</span>
                ${stkBtn}
                <span class="aa-sub aa-mono">${esc(it.trade_date || '')}</span>
              </div>
              <span class="aa-badge ${headBadgeCls}">${esc(it.verdict_badge || '⚔️ 交锋进行中')}</span>
            </div>
            <div class="aa-cf-sides">${sidesHtml}</div>
            <div class="aa-bubble">⚖️ 副本裁判：${esc(it.verdict || '')}</div>
          </article>
        `;
      }).join('')
    : `<div class="aa-empty">${seatCount < 2 ? '招募 2 只及以上伙伴同场进入同一副本时，将在此按真实成交股数与账户净值贡献决出同票大金冠或避险银盾。' : '本场副本暂未触发真实成交同票交锋（未成交撤单与拒单已自动剔除）。'}</div>`;

  return `
    <div class="aa-duel-stage">
      <div class="aa-card-hd">
        <div class="aa-form-row">
          <h4 class="aa-card-t">⚔️ 同票交锋决胜台（真实成交过滤 · 账户净值贡献裁决）</h4>
        </div>
        <div class="aa-form-row">
          ${CF_FILTERS.map(([k, lbl]) => `<button type="button" class="aa-btn mini${cfFilter === k ? ' primary' : ''}" data-aa-act="set-cf-filter" data-aa-cf="${k}">${lbl} (${cfCountByKey[k] || 0})</button>`).join('')}
        </div>
      </div>
      <div class="aa-list">${cardsHtml}</div>
    </div>
  `;
}
