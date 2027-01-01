/** K线 v2 自定义声明式指标渲染器（语义色映射 + 主/副图缩放隔离 + 单指标错误跳过）。 */
import { evalIndicatorSpec } from './custom_ind_eval.js?v=0.9.80';
import { resolveColor } from './overlay_lines.js?v=0.9.80';

const TOKEN_ALIASES = Object.freeze({
  muted: 'dim',
  ma5: 'accent',
  ma10: 'signalMain',
  ma20: 'mfOrange',
  ma60: 'down',
  boll: 'cyan',
});

export function resolveCustomTokenColor(token, pal, doc) {
  const raw = String(token || 'accent').trim();
  const mapped = TOKEN_ALIASES[raw] || raw;
  return resolveColor(mapped, pal, doc);
}

const safe = (fn) => { try { return fn(); } catch { return undefined; } };
const toSeriesPoints = (values, kd) => kd.map((b, i) => (
  typeof values?.[i] === 'number' && Number.isFinite(values[i])
    ? { time: b.time, value: values[i] }
    : { time: b.time }
));

export function createCustomIndPool() {
  let seriesList = [];
  let subPaneCount = 0;

  return {
    getSubPaneCount: () => subPaneCount,
    clear(chart) {
      seriesList.forEach((s) => safe(() => chart?.removeSeries?.(s)));
      seriesList = [];
      subPaneCount = 0;
    },
    resetRefs() {
      seriesList = [];
      subPaneCount = 0;
    },
    sync({ chart, LC, kd, pal, doc, store, basePaneCount = 1 }) {
      this.clear(chart);
      if (!chart || !LC || !store || !Array.isArray(kd) || !kd.length) return;
      const st = store.getState();
      const enabledItems = (st.items || []).filter((it) => it && it.status === 'ok' && it.spec && store.isEnabled(it.id));
      let nextPane = Math.max(1, Number(basePaneCount) || 1);

      for (const item of enabledItems) {
        const spec = item.spec;
        const evalRes = evalIndicatorSpec(spec, kd);
        if (!evalRes.ok) {
          store.setRuntimeError(item.id, evalRes.error || '求值失败');
          continue;
        }
        store.setRuntimeError(item.id, '');
        const scale = spec.scale || { mode: spec.pane === 'sub' ? 'separate' : 'price' };
        const scaleMode = scale.mode || (spec.pane === 'sub' ? 'separate' : 'price');
        const isMain = spec.pane === 'main';
        const paneIdx = isMain ? 0 : nextPane;
        if (!isMain) {
          nextPane += 1;
          subPaneCount += 1;
        }

        const fixedProvider = (scaleMode === 'fixed' && (scale.min != null || scale.max != null))
          ? (orig) => {
            const base = typeof orig === 'function' ? orig() : null;
            const lo = scale.min != null ? Number(scale.min) : (base?.priceRange?.minValue ?? 0);
            const hi = scale.max != null ? Number(scale.max) : (base?.priceRange?.maxValue ?? 100);
            return { priceRange: { minValue: lo, maxValue: hi }, margins: { above: 0.08, below: 0.08 } };
          }
          : null;

        for (const ser of evalRes.series) {
          const color = resolveCustomTokenColor(ser.colorToken, pal, doc);
          const priceScaleId = isMain
            ? (scaleMode === 'price' ? 'right' : `custom_${spec.id}`)
            : 'right';
          const baseOpts = {
            priceScaleId,
            priceLineVisible: false,
            lastValueVisible: false,
            crosshairMarkerVisible: false,
          };
          if (fixedProvider) baseOpts.autoscaleInfoProvider = fixedProvider;
          else if (isMain && scaleMode === 'price') baseOpts.autoscaleInfoProvider = () => null;

          const sType = ser.type === 'hist' ? LC.HistogramSeries : LC.LineSeries;
          const sOpts = ser.type === 'hist'
            ? { ...baseOpts, base: 0, color }
            : { ...baseOpts, color, lineWidth: 1 };
          const handle = safe(() => chart.addSeries(sType, sOpts, paneIdx));
          if (!handle) continue;
          const pts = ser.type === 'hist'
            ? toSeriesPoints(ser.values, kd).map((p) => ('value' in p ? { ...p, color } : p))
            : toSeriesPoints(ser.values, kd);
          safe(() => handle.setData(pts));
          seriesList.push(handle);
        }

        if (!isMain) {
          safe(() => chart.priceScale('right', paneIdx).applyOptions({ autoScale: true, scaleMargins: { top: 0.14, bottom: 0.14 } }));
        } else if (scaleMode !== 'price') {
          safe(() => chart.priceScale(`custom_${spec.id}`, 0).applyOptions({ visible: false, autoScale: true, scaleMargins: { top: 0.25, bottom: 0.15 } }));
        }
      }
    },
  };
}
