// sector 工作台 v2.0 · 0-100 同层分位 45° 对角散点图 SVG 渲染与防碰撞抽稀标注（<= 380 行，纯 Token 零裸色）
import { el, esc } from './board.js';

const W = 680, H = 456, ML = 48, MR = 22, MT = 22, MB = 38;
const PW = W - ML - MR, PH = H - MT - MB;

export const STATE_META = {
  new_main: { cn: '新晋主线', fill: 'var(--up-solid)', prio: 5 },
  latent: { cn: '0AMV潜伏', fill: 'var(--up-solid)', prio: 4 },
  exit_main: { cn: '退出主线', fill: 'var(--down-solid)', prio: 4 },
  keep_strong: { cn: '持续强势', fill: 'var(--accent-solid)', prio: 3 },
  normal: { cn: '常规轮动', fill: 'color-mix(in srgb,var(--dim) 68%,var(--card3))', prio: 1 },
  uncomparable: { cn: '不可比', fill: 'var(--dim)', prio: 0 },
};

const clamp01 = (v) => Math.max(0, Math.min(100, Number(v) || 0));
const xOf = (p) => ML + (clamp01(p) / 100) * PW;
const yOf = (p) => MT + (1 - clamp01(p) / 100) * PH;
const f1 = (v) => Number(v).toFixed(1);
const fmtSigned = (v, d = 1, u = '') => (v == null || !isFinite(Number(v)) ? '—' : `${Number(v) > 0 ? '+' : ''}${Number(v).toFixed(d)}${u}`);

export function modeFields(row, engine) {
  const isFl = engine === 'flow';
  const cur = isFl ? row.flow_cur_pct : row.cur_pct;
  const prev = isFl ? row.flow_prev_pct : row.prev_pct;
  const delta = isFl ? row.flow_delta_pct : row.delta_pct;
  const tag = (isFl ? row.flow_state_tag : row.state_tag) || 'normal';
  const trail = (isFl ? row.flow_trail_5d : row.trail_5d) || [];
  const pb = isFl ? row.flow_prev_bucket : row.prev_bucket;
  const cb = isFl ? row.flow_cur_bucket : row.cur_bucket;
  const latent = isFl ? (tag === 'latent') : !!(row.is_latent || tag === 'latent');
  const scaleRaw = isFl ? Math.abs(Number(row.flow_main_yi || 0)) : Math.max(0, Number(row.amv_yi || 0));
  return { cur, prev, delta, tag, trail, pb, cb, latent, scaleRaw };
}

function buildTipHtml(r, mf, engine) {
  const st = STATE_META[mf.tag] || STATE_META.normal;
  const engCn = engine === 'flow' ? '主力资金分位' : '0AMV 迁移分位';
  return `<b>${esc(r.name)}</b> <span style="color:var(--dim)">${esc(r.level)} · ${esc(r.code)}</span><br>`
    + `${engCn}：<b>${mf.prev != null ? mf.prev.toFixed(1) : '—'} → ${mf.cur != null ? mf.cur.toFixed(1) : '—'}</b>（<b>${fmtSigned(mf.delta, 1)}</b>） · <b>${esc(st.cn)}</b><br>`
    + `活跃涨跌：<b>${fmtSigned(r.amv_pct, 2, '%')}</b>　指数涨跌：<b>${fmtSigned(r.real_pct, 2, '%')}</b><br>`
    + `主力净额：<b>${fmtSigned(r.flow_main_yi, 2, '亿')}</b>（3日 <b>${fmtSigned(r.flow_main_3d_yi, 2, '亿')}</b>）`;
}

function placeSmartLabels(pts, selCode) {
  const occupied = [];
  const placed = [];
  const overlaps = (box) => occupied.some((o) => !(box.x1 < o.x0 || box.x0 > o.x1 || box.y1 < o.y0 || box.y0 > o.y1));

  const tryPlace = (p, isSelected) => {
    const txt = String(p.r.name || p.r.code || '').slice(0, 8);
    const w = Math.max(44, txt.length * 11.5 + (isSelected ? 16 : 8));
    const h = isSelected ? 20 : 16;
    const pad = p.rad + 5;
    const candidates = [
      { lx: p.cx + pad, ly: p.cy - h / 2, anchor: 'start', tx: p.cx + pad + (isSelected ? 7 : 3) },
      { lx: p.cx - pad - w, ly: p.cy - h / 2, anchor: 'start', tx: p.cx - pad - w + (isSelected ? 7 : 3) },
      { lx: p.cx - w / 2, ly: p.cy - pad - h, anchor: 'start', tx: p.cx - w / 2 + (isSelected ? 7 : 3) },
      { lx: p.cx - w / 2, ly: p.cy + pad + 1, anchor: 'start', tx: p.cx - w / 2 + (isSelected ? 7 : 3) },
    ];
    for (const c of candidates) {
      const x0 = Math.max(ML + 2, Math.min(ML + PW - w - 2, c.lx));
      const y0 = Math.max(MT + 2, Math.min(MT + PH - h - 2, c.ly));
      const box = { x0: x0 - 2, y0: y0 - 1, x1: x0 + w + 2, y1: y0 + h + 1 };
      if (isSelected || !overlaps(box)) {
        occupied.push(box);
        placed.push({ p, txt, x: x0, y: y0, w, h, isSelected });
        return true;
      }
    }
    return false;
  };

  const selPt = pts.find((p) => p.r.code === selCode);
  if (selPt) {
    occupied.push({ x0: selPt.cx - selPt.rad - 3, y0: selPt.cy - selPt.rad - 3, x1: selPt.cx + selPt.rad + 3, y1: selPt.cy + selPt.rad + 3 });
    tryPlace(selPt, true);
  }

  const ranked = pts
    .filter((p) => p.r.code !== selCode && (p.mf.tag !== 'normal' || Math.abs(p.mf.delta || 0) >= 22))
    .sort((a, b) => {
      const pa = (STATE_META[a.mf.tag]?.prio || 0) * 30 + Math.abs(a.mf.delta || 0) + (a.mf.cur || 0) * 0.25;
      const pb = (STATE_META[b.mf.tag]?.prio || 0) * 30 + Math.abs(b.mf.delta || 0) + (b.mf.cur || 0) * 0.25;
      return pb - pa;
    });

  let count = 0;
  for (const p of ranked) {
    if (count >= 14) break;
    if (tryPlace(p, false)) count++;
  }
  return placed;
}

export function renderMigrationPlot(opts) {
  const { rows, engine = 'amv', selCode, bucketFilter, onSelect, tipShow, tipHide } = opts;
  const wrap = el('div', { class: 'mig-svg-wrap' });
  const valid = [];
  let maxScale = 1;
  for (const r of (rows || [])) {
    const mf = modeFields(r, engine);
    if (mf.cur == null || mf.prev == null) continue;
    if (mf.scaleRaw > maxScale) maxScale = mf.scaleRaw;
    valid.push({ r, mf });
  }
  if (!valid.length) {
    wrap.append(el('div', { class: 'rb-empty' }, '当前筛选条件下无可绘制分位散点'));
    return wrap;
  }

  const kRad = 9.5 / Math.sqrt(maxScale || 1);
  const pts = valid.map(({ r, mf }) => {
    const rad = Math.max(3.6, Math.min(12.5, 3.4 + kRad * Math.sqrt(Math.max(0, mf.scaleRaw))));
    return { r, mf, cx: xOf(mf.prev), cy: yOf(mf.cur), rad };
  });

  // 绘制顺序：普通点在下，异动点在中，选中点置顶
  const drawPts = pts.slice().sort((a, b) => {
    if (a.r.code === selCode) return 1;
    if (b.r.code === selCode) return -1;
    return (STATE_META[a.mf.tag]?.prio || 0) - (STATE_META[b.mf.tag]?.prio || 0);
  });

  const svgParts = [
    `<svg class="mig-svg" viewBox="0 0 ${W} ${H}" role="img" aria-label="0到100同层分位跃迁散点图，共 ${pts.length} 个板块">`,
    `<rect x="${ML}" y="${MT}" width="${PW}" height="${PH}" fill="var(--card2)" rx="6"/>`,
    // 左上 [0..75, 75..100] 微暖红新晋突围区
    `<rect x="${f1(xOf(0))}" y="${f1(yOf(100))}" width="${f1(xOf(75) - xOf(0))}" height="${f1(yOf(75) - yOf(100))}" style="fill:color-mix(in srgb,var(--up-solid) 7%,transparent)"/>`,
    // 右上 [75..100, 75..100] 持续主升微光区
    `<rect x="${f1(xOf(75))}" y="${f1(yOf(100))}" width="${f1(xOf(100) - xOf(75))}" height="${f1(yOf(75) - yOf(100))}" style="fill:color-mix(in srgb,var(--accent-solid) 7%,transparent)"/>`,
    // 右下 [75..100, 0..50] 微青绿高位退潮区
    `<rect x="${f1(xOf(75))}" y="${f1(yOf(50))}" width="${f1(xOf(100) - xOf(75))}" height="${f1(yOf(0) - yOf(50))}" style="fill:color-mix(in srgb,var(--down-solid) 7%,transparent)"/>`,
  ];

  if (bucketFilter) {
    const [rb, cb] = bucketFilter;
    const bx0 = xOf(rb * 25), bx1 = xOf((rb + 1) * 25), by0 = yOf((cb + 1) * 25), by1 = yOf(cb * 25);
    svgParts.push(`<rect x="${f1(bx0)}" y="${f1(by0)}" width="${f1(bx1 - bx0)}" height="${f1(by1 - by0)}" fill="none" stroke="var(--accent-solid)" stroke-width="1.6" stroke-dasharray="4 3"/>`);
  }

  for (const tick of [0, 25, 50, 75, 100]) {
    const gx = f1(xOf(tick)), gy = f1(yOf(tick));
    const isStrong = tick === 75 || tick === 50;
    svgParts.push(`<line x1="${gx}" y1="${MT}" x2="${gx}" y2="${MT + PH}" stroke="${isStrong ? 'var(--line)' : 'var(--line-soft)'}" stroke-width="1"/>`);
    svgParts.push(`<line x1="${ML}" y1="${gy}" x2="${ML + PW}" y2="${gy}" stroke="${isStrong ? 'var(--line)' : 'var(--line-soft)'}" stroke-width="1"/>`);
    svgParts.push(`<text class="mig-num-tx" x="${gx}" y="${MT + PH + 16}" text-anchor="middle">${tick}</text>`);
    svgParts.push(`<text class="mig-num-tx" x="${ML - 7}" y="${Number(gy) + 4}" text-anchor="end">${tick}</text>`);
  }

  // 45° 对角基准虚线
  svgParts.push(`<line x1="${f1(xOf(0))}" y1="${f1(yOf(0))}" x2="${f1(xOf(100))}" y2="${f1(yOf(100))}" stroke="var(--dim)" stroke-width="1.2" stroke-dasharray="5 4" opacity="0.72"/>`);
  svgParts.push(`<text x="${f1(xOf(6))}" y="${f1(yOf(94))}" fill="var(--up-ink)" font-weight="700">新晋突围区 (前&lt;75 → 今≥75)</text>`);
  svgParts.push(`<text x="${f1(xOf(98))}" y="${f1(yOf(94))}" text-anchor="end" fill="var(--accent-ink)" font-weight="700">持续强势区 (≥75)</text>`);
  svgParts.push(`<text x="${f1(xOf(98))}" y="${f1(yOf(6))}" text-anchor="end" fill="var(--down-ink)" font-weight="700">高位退潮区 (前≥75 → 今&lt;50)</text>`);
  svgParts.push(`<text x="${ML + PW}" y="${H - 5}" text-anchor="end" fill="var(--dim)">横轴：前两日平均同层分位 (0 → 100) →</text>`);
  svgParts.push(`<text x="${ML}" y="${MT - 7}" fill="var(--dim)">↑ 纵轴：所选日同层分位 (0 → 100)</text>`);

  for (const p of drawPts) {
    const isSel = p.r.code === selCode;
    const st = STATE_META[p.mf.tag] || STATE_META.normal;
    const fillOp = isSel ? '0.96' : (p.mf.tag === 'normal' ? '0.52' : '0.84');
    svgParts.push(`<g class="mig-pt${isSel ? ' is-sel' : ''}" tabindex="0" role="button" data-code="${esc(p.r.code)}" data-name="${esc(p.r.name)}" aria-label="${esc(`${p.r.name} 前分位 ${p.mf.prev} 今分位 ${p.mf.cur}`)}">`);
    if (p.mf.latent) {
      svgParts.push(`<circle class="mig-latent-ring" cx="${f1(p.cx)}" cy="${f1(p.cy)}" r="${f1(p.rad + 2.6)}" fill="none" stroke="var(--warn-solid)" stroke-width="2.1"/>`);
    }
    if (isSel) {
      svgParts.push(`<circle class="mig-aim-outer" cx="${f1(p.cx)}" cy="${f1(p.cy)}" r="${f1(p.rad + 7.2)}" fill="none" stroke="var(--accent-solid)" stroke-width="1.5" stroke-dasharray="3 2"/>`);
      svgParts.push(`<circle class="mig-aim-inner" cx="${f1(p.cx)}" cy="${f1(p.cy)}" r="${f1(p.rad + 4.0)}" fill="none" stroke="var(--fg-strong)" stroke-width="1.6"/>`);
    }
    svgParts.push(`<circle cx="${f1(p.cx)}" cy="${f1(p.cy)}" r="${f1(p.rad)}" style="fill:${st.fill};stroke:${isSel ? 'var(--fg-strong)' : st.fill}" fill-opacity="${fillOp}" stroke-width="${isSel ? '1.8' : '1.1'}"/>`);
    svgParts.push('</g>');
  }

  const labels = placeSmartLabels(pts, selCode);
  for (const lb of labels) {
    if (lb.isSelected) {
      svgParts.push(`<g class="mig-sel-pill" pointer-events="none"><rect x="${f1(lb.x)}" y="${f1(lb.y)}" width="${f1(lb.w)}" height="${f1(lb.h)}" rx="9" fill="var(--card)" stroke="var(--accent-solid)" stroke-width="1.4"/><text x="${f1(lb.x + lb.w / 2)}" y="${f1(lb.y + 13.8)}" text-anchor="middle" fill="var(--fg-strong)" font-weight="700">${esc(lb.txt)}</text></g>`);
    } else {
      svgParts.push(`<text class="mig-auto-lbl" x="${f1(lb.x + 3)}" y="${f1(lb.y + 12)}" fill="var(--fg)" font-weight="600" pointer-events="none" style="paint-order:stroke;stroke:var(--card);stroke-width:3px;stroke-linejoin:round">${esc(lb.txt)}</text>`);
    }
  }

  svgParts.push('</svg>');
  wrap.innerHTML = svgParts.join('');

  const byCode = new Map(pts.map((p) => [p.r.code, p]));
  wrap.querySelectorAll('.mig-pt[data-code]').forEach((node) => {
    const item = byCode.get(node.dataset.code);
    if (!item) return;
    node.addEventListener('mouseenter', (ev) => tipShow?.(buildTipHtml(item.r, item.mf, engine), ev));
    node.addEventListener('mousemove', (ev) => tipShow?.(null, ev, true));
    node.addEventListener('mouseleave', () => tipHide?.());
    node.addEventListener('click', (ev) => { ev.stopPropagation(); tipHide?.(); onSelect?.(item.r.code); });
    node.addEventListener('keydown', (ev) => {
      if (ev.key === 'Enter' || ev.key === ' ') { ev.preventDefault(); tipHide?.(); onSelect?.(item.r.code); }
    });
  });
  return wrap;
}
