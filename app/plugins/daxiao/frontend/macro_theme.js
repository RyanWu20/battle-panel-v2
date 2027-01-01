// 宏观图谱语义主题桥接器（零裸色值、零硬编码主题分支，显式订阅 panel:theme-change / subscribeTheme）
import { subscribeTheme, readThemePalette } from '../../../web/shared/theme.js';

export function readMacroPalette(el) {
  const base = readThemePalette();
  const target = el || (typeof document !== 'undefined' ? document.documentElement : null);
  if (!target || typeof getComputedStyle !== 'function') return base;
  const cs = getComputedStyle(target);
  const pick = (tok, fb = '') => String(cs.getPropertyValue(tok) || fb || '').trim();
  const fg = pick('--fg', base.fg);
  const dim = pick('--dim', base.dim);
  const accent = pick('--accent', base.accent);
  return {
    bg: pick('--bg', base.bg),
    card: pick('--card', base.card),
    card2: pick('--card2', base.card2),
    card3: pick('--card3', base.card2),
    fg,
    fgStrong: pick('--fg-strong', base.fgStrong || fg),
    dim,
    line: pick('--line', base.line),
    lineSoft: pick('--line-soft', base.lineSoft || base.line),
    accent,
    accentInk: pick('--accent-ink', accent),
    up: pick('--up', base.up),
    upInk: pick('--up-ink', base.up),
    down: pick('--down', base.down),
    downInk: pick('--down-ink', base.down),
    warn: pick('--warn', base.warn),
    warnInk: pick('--warn-ink', base.warn),
    chart1: pick('--chart-1', accent),
    chart2: pick('--chart-2', base.warn),
    chart3: pick('--chart-3', accent),
    chartRef: pick('--chart-ref', dim),
    fontUi: pick('--font-ui', 'system-ui, sans-serif'),
    fontNum: pick('--font-num', 'system-ui, sans-serif'),
    fontMono: pick('--font-mono', 'ui-monospace, monospace'),
  };
}

export function bindMacroTheme(onChange) {
  if (typeof onChange !== 'function') return () => {};
  const offShared = subscribeTheme(() => {
    try { onChange(readMacroPalette()); } catch (e) { /* ignore */ }
  });
  return () => { offShared(); };
}
