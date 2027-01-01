// Bombadil 0.9.0 Browser Specification 兼容运行时与有限迹 LTL 求值器（Windows 原生无依赖垫片 · <= 600 行）
//
// 设计目的：
// 1. @antithesishq/bombadil@0.9.0 官方 npm 包仅内置 linux-x64 / linux-arm64 / darwin-arm64 二进制，
//    在 win32-x64 上运行 bin/bombadil.js 会直接报错 unsupported platform win32-x64 并退出 1。
// 2. 本模块 1:1 对齐 @antithesishq/bombadil/browser 与 defaults 的核心导出接口：
//    extract / always / eventually / now / next / implies / and / or / not / actions / weighted / getFingerprint
//    以及 noUncaughtExceptions / noUnhandledPromiseRejections。
// 3. 在 Windows 本机由 ui_bombadil_watch.playwright.mjs 驱动 Playwright 真浏览器执行；
//    在 Linux CI / 容器沙箱环境只需将 spec 导入路径切回 "@antithesishq/bombadil/browser" 即可原生运行。

const REGISTERED_EXTRACTORS = [];
let ACTIVE_TRACE = [];
let ACTIVE_STEP_INDEX = 0;

export class Cell {
  constructor(extractorFn, id) {
    this._fn = extractorFn;
    this._id = id;
  }

  get current() {
    const snap = ACTIVE_TRACE[ACTIVE_STEP_INDEX];
    if (!snap || !snap.cells) return undefined;
    return snap.cells[this._id];
  }

  at(offset = 0) {
    const idx = ACTIVE_STEP_INDEX + offset;
    if (idx < 0 || idx >= ACTIVE_TRACE.length) return undefined;
    return ACTIVE_TRACE[idx]?.cells?.[this._id];
  }
}

export function extract(fn) {
  const id = `cell_${REGISTERED_EXTRACTORS.length}`;
  const cell = new Cell(fn, id);
  REGISTERED_EXTRACTORS.push({ id, fn, cell });
  return cell;
}

export function listExtractors() {
  return REGISTERED_EXTRACTORS.slice();
}

export function captureCellsFromState(state) {
  const cells = Object.create(null);
  for (const item of REGISTERED_EXTRACTORS) {
    cells[item.id] = item.fn(state);
  }
  return cells;
}

export function withStepContext(trace, stepIndex, fn) {
  const prevTrace = ACTIVE_TRACE;
  const prevIdx = ACTIVE_STEP_INDEX;
  ACTIVE_TRACE = trace;
  ACTIVE_STEP_INDEX = stepIndex;
  try {
    return fn();
  } finally {
    ACTIVE_TRACE = prevTrace;
    ACTIVE_STEP_INDEX = prevIdx;
  }
}

export const now = (fnOrBool) => ({ kind: 'now', body: fnOrBool });
export const always = (fnOrFormula) => ({ kind: 'always', body: fnOrFormula });
export const eventually = (fnOrFormula) => ({ kind: 'eventually', body: fnOrFormula });
export const next = (fnOrFormula) => ({ kind: 'next', body: fnOrFormula });
export const not = (fnOrFormula) => ({ kind: 'not', body: fnOrFormula });
export const and = (...items) => ({ kind: 'and', items });
export const or = (...items) => ({ kind: 'or', items });
export const implies = (antecedent, consequent) => ({ kind: 'implies', antecedent, consequent });

function evalFormulaAt(node, trace, idx) {
  if (typeof node === 'boolean') return { ok: node, failedStep: node ? -1 : idx };
  if (typeof node === 'function') {
    const res = withStepContext(trace, idx, () => node());
    return evalFormulaAt(res, trace, idx);
  }
  if (!node || typeof node !== 'object') {
    return { ok: Boolean(node), failedStep: node ? -1 : idx };
  }
  switch (node.kind) {
    case 'now':
      return evalFormulaAt(node.body, trace, idx);
    case 'not': {
      const sub = evalFormulaAt(node.body, trace, idx);
      return { ok: !sub.ok, failedStep: !sub.ok ? -1 : idx };
    }
    case 'and': {
      for (const item of node.items) {
        const sub = evalFormulaAt(item, trace, idx);
        if (!sub.ok) return sub;
      }
      return { ok: true, failedStep: -1 };
    }
    case 'or': {
      let firstFail = idx;
      for (const item of node.items) {
        const sub = evalFormulaAt(item, trace, idx);
        if (sub.ok) return { ok: true, failedStep: -1 };
        if (sub.failedStep >= 0) firstFail = sub.failedStep;
      }
      return { ok: false, failedStep: firstFail };
    }
    case 'implies': {
      const ant = evalFormulaAt(node.antecedent, trace, idx);
      if (!ant.ok) return { ok: true, failedStep: -1 };
      return evalFormulaAt(node.consequent, trace, idx);
    }
    case 'next': {
      // 有限迹弱下一态（weak next）：未抵达下一采样步前不在末尾步误判，一旦进入 idx+1 严格求值
      if (idx + 1 >= trace.length) return { ok: true, failedStep: -1 };
      return evalFormulaAt(node.body, trace, idx + 1);
    }
    case 'always': {
      for (let i = idx; i < trace.length; i += 1) {
        const sub = evalFormulaAt(node.body, trace, i);
        if (!sub.ok) return { ok: false, failedStep: sub.failedStep >= 0 ? sub.failedStep : i };
      }
      return { ok: true, failedStep: -1 };
    }
    case 'eventually': {
      for (let i = idx; i < trace.length; i += 1) {
        const sub = evalFormulaAt(node.body, trace, i);
        if (sub.ok) return { ok: true, failedStep: -1 };
      }
      return { ok: false, failedStep: idx };
    }
    default:
      throw new Error(`未知 LTL 公式节点类型: ${node.kind}`);
  }
}

export function evaluateProperties(propertiesMap, trace) {
  if (!Array.isArray(trace) || trace.length === 0) {
    return {
      ok: false,
      violations: [{ property: '__non_empty_trace__', failedStep: 0, actionBeforeFailure: null, snapshot: null }],
    };
  }
  const violations = [];
  for (const [name, formula] of Object.entries(propertiesMap)) {
    const res = evalFormulaAt(formula, trace, 0);
    if (!res.ok) {
      const stepIdx = res.failedStep >= 0 ? res.failedStep : 0;
      violations.push({
        property: name,
        failedStep: stepIdx,
        actionBeforeFailure: trace[stepIdx]?.action || null,
        snapshot: trace[stepIdx]?.cells || null,
      });
    }
  }
  return { ok: violations.length === 0, violations };
}

export function actions(generatorFn) {
  return { kind: 'actions', generate: generatorFn };
}

export function weighted(entries) {
  return { kind: 'weighted', entries };
}

export function getFingerprint(el) {
  if (!el) return '';
  const tag = String(el.tagName || '').toLowerCase();
  const id = el.id ? `#${el.id}` : '';
  const code = el.getAttribute?.('data-code') || el.getAttribute?.('data-wb-tab') || el.getAttribute?.('data-watch-sort') || '';
  return `${tag}${id}${code ? `[${code}]` : ''}`;
}

export function mulberry32(seed) {
  let a = (Number(seed) >>> 0) || 1;
  return function rand() {
    a |= 0;
    a = (a + 0x6d2b79f5) | 0;
    let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

export function sampleAction(generatorNode, trace, stepIndex, rng) {
  const expand = (node) => {
    if (!node) return [];
    if (node.kind === 'actions') {
      const list = withStepContext(trace, stepIndex, () => node.generate());
      return Array.isArray(list) ? list.map((act) => ({ weight: 1, action: act })) : [];
    }
    if (node.kind === 'weighted') {
      const buckets = [];
      for (const [w, sub] of node.entries) {
        if (!(w > 0)) continue;
        const candidates = expand(sub);
        if (!candidates.length) continue;
        const perItemWeight = w / candidates.length;
        for (const c of candidates) buckets.push({ weight: perItemWeight, action: c.action });
      }
      return buckets;
    }
    return [];
  };

  const pool = expand(generatorNode);
  if (!pool.length) return { type: 'Wait' };
  const totalW = pool.reduce((acc, it) => acc + it.weight, 0);
  let pick = rng() * totalW;
  for (const it of pool) {
    pick -= it.weight;
    if (pick <= 0) return it.action;
  }
  return pool[pool.length - 1].action;
}

const runtimeErrorsCell = extract((state) => ({
  uncaughtCount: Array.isArray(state?.uncaughtExceptions) ? state.uncaughtExceptions.length : 0,
  unhandledRejectionCount: Array.isArray(state?.unhandledRejections) ? state.unhandledRejections.length : 0,
}));

export const noUncaughtExceptions = always(() => (runtimeErrorsCell.current?.uncaughtCount || 0) === 0);
export const noUnhandledPromiseRejections = always(() => (runtimeErrorsCell.current?.unhandledRejectionCount || 0) === 0);
