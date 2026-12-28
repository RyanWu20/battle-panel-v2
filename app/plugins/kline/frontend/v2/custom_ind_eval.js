/** K线 v2 自定义指标安全公式解析与向量化求值器（手写词法/递归下降，零 eval/Function/DOM）。 */

export const EVAL_LIMITS = Object.freeze({
  maxExprLen: 1024,
  maxAstNodes: 128,
  maxWindow: 500,
  maxOps: 2_000_000,
  maxMs: 120,
});

export const BANNED_FUTURE_FUNCS = Object.freeze(['ZIG', 'PEAK', 'TROUGH', 'BACKSET', 'REFX', 'XMA', 'FFT']);
const BANNED_SET = new Set(BANNED_FUTURE_FUNCS);
const SAFE_FUNCS = new Set(['MA', 'EMA', 'SMA', 'REF', 'HHV', 'LLV', 'SUM', 'STD', 'ABS', 'MAX', 'MIN', 'IF', 'CROSS', 'EVERY', 'EXIST']);
const SERIES_ALIASES = { C: 'close', CLOSE: 'close', O: 'open', OPEN: 'open', H: 'high', HIGH: 'high', L: 'low', LOW: 'low', V: 'volume', VOL: 'volume', AMT: 'amount', AMOUNT: 'amount' };

const PREC = { '||': 1, '&&': 2, '==': 3, '!=': 3, '>': 4, '<': 4, '>=': 4, '<=': 4, '+': 5, '-': 5, '*': 6, '/': 6 };
const TWO_CHAR_OPS = new Set(['||', '&&', '==', '!=', '>=', '<=']);
const ONE_CHAR_OPS = new Set(['+', '-', '*', '/', '>', '<', '!', '?', ':', '(', ')', ',']);

function tokenize(expr) {
  const s = String(expr ?? '').trim();
  if (!s) throw new Error('表达式为空');
  if (s.length > EVAL_LIMITS.maxExprLen) throw new Error(`表达式过长（上限 ${EVAL_LIMITS.maxExprLen} 字符）`);
  const tokens = [];
  let i = 0;
  while (i < s.length) {
    const ch = s[i];
    if (ch <= ' ') { i += 1; continue; }
    const two = s.slice(i, i + 2);
    if (TWO_CHAR_OPS.has(two)) { tokens.push({ t: 'op', v: two }); i += 2; continue; }
    if (ONE_CHAR_OPS.has(ch)) { tokens.push({ t: 'op', v: ch }); i += 1; continue; }
    if ((ch >= '0' && ch <= '9') || ch === '.') {
      let j = i;
      let dots = 0;
      while (j < s.length && ((s[j] >= '0' && s[j] <= '9') || s[j] === '.')) {
        if (s[j] === '.') dots += 1;
        j += 1;
      }
      if (dots > 1) throw new Error(`非法数字：${s.slice(i, j)}`);
      const val = Number(s.slice(i, j));
      if (!Number.isFinite(val)) throw new Error(`非法数字：${s.slice(i, j)}`);
      tokens.push({ t: 'num', v: val });
      i = j;
      continue;
    }
    if ((ch >= 'A' && ch <= 'Z') || (ch >= 'a' && ch <= 'z') || ch === '_') {
      let j = i;
      while (j < s.length && ((s[j] >= 'A' && s[j] <= 'Z') || (s[j] >= 'a' && s[j] <= 'z') || (s[j] >= '0' && s[j] <= '9') || s[j] === '_')) j += 1;
      tokens.push({ t: 'id', v: s.slice(i, j) });
      i = j;
      continue;
    }
    throw new Error(`非法字符：${ch}`);
  }
  return tokens;
}

export function parseFormula(expr) {
  const tokens = tokenize(expr);
  let pos = 0;
  let nodes = 0;
  const peek = () => tokens[pos] || null;
  const next = () => tokens[pos++] || null;
  const bump = () => {
    nodes += 1;
    if (nodes > EVAL_LIMITS.maxAstNodes) throw new Error(`AST 节点数超过上限（${EVAL_LIMITS.maxAstNodes}）`);
  };
  const eatOp = (op) => {
    const t = peek();
    if (t && t.t === 'op' && t.v === op) { pos += 1; return true; }
    return false;
  };

  function parseTernary() {
    const cond = parseBin(1);
    if (eatOp('?')) {
      const a = parseTernary();
      if (!eatOp(':')) throw new Error('三元表达式缺少 :');
      const b = parseTernary();
      bump();
      return { k: 'tern', c: cond, a, b };
    }
    return cond;
  }

  function parseBin(minP) {
    let left = parseUnary();
    while (true) {
      const t = peek();
      if (!t || t.t !== 'op' || PREC[t.v] == null || PREC[t.v] < minP) break;
      const op = next().v;
      const right = parseBin(PREC[op] + 1);
      bump();
      left = { k: 'bin', op, l: left, r: right };
    }
    return left;
  }

  function parseUnary() {
    if (eatOp('-')) { bump(); return { k: 'un', op: '-', x: parseUnary() }; }
    if (eatOp('+')) return parseUnary();
    if (eatOp('!')) { bump(); return { k: 'un', op: '!', x: parseUnary() }; }
    return parsePrimary();
  }

  function parsePrimary() {
    const t = next();
    if (!t) throw new Error('表达式意外结束');
    if (t.t === 'num') { bump(); return { k: 'num', v: t.v }; }
    if (t.t === 'op' && t.v === '(') {
      const inner = parseTernary();
      if (!eatOp(')')) throw new Error('括号未闭合');
      return inner;
    }
    if (t.t === 'id') {
      if (eatOp('(')) {
        const fn = t.v.toUpperCase();
        if (BANNED_SET.has(fn)) throw new Error(`禁止使用未来/重绘函数：${fn}`);
        if (!SAFE_FUNCS.has(fn)) throw new Error(`不支持的函数：${t.v}`);
        const args = [];
        if (!eatOp(')')) {
          do { args.push(parseTernary()); } while (eatOp(','));
          if (!eatOp(')')) throw new Error(`函数 ${fn} 缺少右括号`);
        }
        if (fn === 'REF' && args.length >= 2) {
          const nArg = args[1];
          if (nArg.k === 'un' && nArg.op === '-' && nArg.x.k === 'num' && nArg.x.v > 0) {
            throw new Error('REF(x, n) 禁止负数偏移（未来函数）');
          }
          if (nArg.k === 'num' && nArg.v < 0) {
            throw new Error('REF(x, n) 禁止负数偏移（未来函数）');
          }
        }
        bump();
        return { k: 'call', fn, args };
      }
      bump();
      return { k: 'id', name: t.v };
    }
    throw new Error(`意外符号：${t.v}`);
  }

  const ast = parseTernary();
  if (pos < tokens.length) throw new Error(`表达式存在多余内容：${tokens[pos].v}`);
  return ast;
}

const cleanNum = (v) => (typeof v === 'number' && Number.isFinite(v) ? v : null);
const makeArr = (n, fill = null) => new Array(n).fill(fill);

function constArg(node, params, label, allowZero = false) {
  let v = NaN;
  if (node?.k === 'num') v = node.v;
  else if (node?.k === 'un' && node.op === '-' && node.x?.k === 'num') v = -node.x.v;
  else if (node?.k === 'id' && params && Object.prototype.hasOwnProperty.call(params, node.name)) v = Number(params[node.name]);
  if (!Number.isFinite(v)) throw new Error(`${label} 需要常量或参数`);
  const n = Math.trunc(v);
  if (allowZero ? n < 0 : n < 1) throw new Error(`${label} 参数必须 ${allowZero ? '>= 0' : '>= 1'}`);
  if (n > EVAL_LIMITS.maxWindow) throw new Error(`${label} 窗口超过上限（${EVAL_LIMITS.maxWindow}）`);
  return n;
}

export function sanitizeSeries(arr) {
  const out = new Array(arr.length);
  for (let i = 0; i < arr.length; i += 1) {
    const v = arr[i];
    out[i] = (typeof v === 'number' && Number.isFinite(v)) ? v : null;
  }
  return out;
}

export function evalFormula(expr, bars, params = {}) {
  const list = Array.isArray(bars) ? bars : [];
  const len = list.length;
  if (!len) return { ok: true, values: [] };
  let ast;
  try {
    ast = parseFormula(expr);
  } catch (err) {
    return { ok: false, error: err?.message || String(err), values: [] };
  }

  const seriesMap = {
    close: list.map((b) => cleanNum(Number(b?.close ?? b?.c))),
    open: list.map((b) => cleanNum(Number(b?.open ?? b?.o))),
    high: list.map((b) => cleanNum(Number(b?.high ?? b?.h))),
    low: list.map((b) => cleanNum(Number(b?.low ?? b?.l))),
    volume: list.map((b) => cleanNum(Number(b?.volume ?? b?.v))),
    amount: list.map((b) => cleanNum(Number(b?.amount ?? b?.amt))),
  };

  let ops = 0;
  const startedAt = Date.now();
  const tick = (delta = 1) => {
    ops += delta;
    if (ops > EVAL_LIMITS.maxOps) throw new Error('公式计算步数超限');
    if ((ops & 4095) === 0 && Date.now() - startedAt > EVAL_LIMITS.maxMs) throw new Error('公式计算超时');
  };

  function run(node) {
    if (node.k === 'num') { tick(len); return makeArr(len, cleanNum(node.v)); }
    if (node.k === 'id') {
      const up = node.name.toUpperCase();
      if (SERIES_ALIASES[up]) { tick(len); return seriesMap[SERIES_ALIASES[up]].slice(); }
      if (params && Object.prototype.hasOwnProperty.call(params, node.name)) {
        const pv = cleanNum(Number(params[node.name]));
        if (pv == null) throw new Error(`参数 ${node.name} 非有限数值`);
        tick(len);
        return makeArr(len, pv);
      }
      throw new Error(`未知变量或参数：${node.name}`);
    }
    if (node.k === 'un') {
      const x = run(node.x), out = makeArr(len, null);
      tick(len);
      for (let i = 0; i < len; i += 1) {
        if (x[i] == null) continue;
        out[i] = node.op === '-' ? cleanNum(-x[i]) : (x[i] ? 0 : 1);
      }
      return out;
    }
    if (node.k === 'bin') {
      const a = run(node.l), b = run(node.r), out = makeArr(len, null), op = node.op;
      tick(len);
      for (let i = 0; i < len; i += 1) {
        const x = a[i], y = b[i];
        if (x == null || y == null) continue;
        let r = null;
        if (op === '+') r = x + y;
        else if (op === '-') r = x - y;
        else if (op === '*') r = x * y;
        else if (op === '/') r = y === 0 ? null : x / y;
        else if (op === '>') r = x > y ? 1 : 0;
        else if (op === '<') r = x < y ? 1 : 0;
        else if (op === '>=') r = x >= y ? 1 : 0;
        else if (op === '<=') r = x <= y ? 1 : 0;
        else if (op === '==') r = x === y ? 1 : 0;
        else if (op === '!=') r = x !== y ? 1 : 0;
        else if (op === '&&') r = (x !== 0 && y !== 0) ? 1 : 0;
        else if (op === '||') r = (x !== 0 || y !== 0) ? 1 : 0;
        out[i] = cleanNum(r);
      }
      return out;
    }
    if (node.k === 'tern') {
      const c = run(node.c), a = run(node.a), b = run(node.b), out = makeArr(len, null);
      tick(len);
      for (let i = 0; i < len; i += 1) out[i] = c[i] == null ? null : (c[i] !== 0 ? a[i] : b[i]);
      return out;
    }
    return runCall(node.fn, node.args);
  }

  function runCall(fn, args) {
    if (fn === 'REF') {
      if (args.length !== 2) throw new Error('REF 需要 2 个参数');
      const x = run(args[0]), n = constArg(args[1], params, 'REF', true), out = makeArr(len, null);
      tick(len);
      for (let i = n; i < len; i += 1) out[i] = x[i - n];
      return out;
    }
    if (fn === 'MA') {
      if (args.length !== 2) throw new Error('MA 需要 2 个参数');
      const x = run(args[0]), n = constArg(args[1], params, 'MA'), out = makeArr(len, null);
      let sum = 0, valid = 0;
      tick(len);
      for (let i = 0; i < len; i += 1) {
        if (x[i] != null) { sum += x[i]; valid += 1; }
        if (i >= n && x[i - n] != null) { sum -= x[i - n]; valid -= 1; }
        if (i >= n - 1 && valid === n) out[i] = cleanNum(sum / n);
      }
      return out;
    }
    if (fn === 'SUM') {
      if (args.length !== 2) throw new Error('SUM 需要 2 个参数');
      const x = run(args[0]), n = constArg(args[1], params, 'SUM'), out = makeArr(len, null);
      let sum = 0, valid = 0;
      tick(len);
      for (let i = 0; i < len; i += 1) {
        if (x[i] != null) { sum += x[i]; valid += 1; }
        if (i >= n && x[i - n] != null) { sum -= x[i - n]; valid -= 1; }
        if (i >= n - 1 && valid === n) out[i] = cleanNum(sum);
      }
      return out;
    }
    if (fn === 'EMA') {
      if (args.length !== 2) throw new Error('EMA 需要 2 个参数');
      const x = run(args[0]), n = constArg(args[1], params, 'EMA'), k = 2 / (n + 1), out = makeArr(len, null);
      let prev = null;
      tick(len);
      for (let i = 0; i < len; i += 1) {
        if (x[i] == null) continue;
        prev = prev == null ? x[i] : x[i] * k + prev * (1 - k);
        out[i] = cleanNum(prev);
      }
      return out;
    }
    if (fn === 'SMA') {
      if (args.length !== 3) throw new Error('SMA 需要 3 个参数 SMA(x, n, m)');
      const x = run(args[0]), n = constArg(args[1], params, 'SMA'), m = constArg(args[2], params, 'SMA m', true), out = makeArr(len, null);
      if (m > n) throw new Error('SMA 要求 m <= n');
      let prev = null;
      tick(len);
      for (let i = 0; i < len; i += 1) {
        if (x[i] == null) continue;
        prev = prev == null ? x[i] : (m * x[i] + (n - m) * prev) / n;
        out[i] = cleanNum(prev);
      }
      return out;
    }
    if (fn === 'HHV' || fn === 'LLV') {
      if (args.length !== 2) throw new Error(`${fn} 需要 2 个参数`);
      const x = run(args[0]), n = constArg(args[1], params, fn), out = makeArr(len, null), isHi = fn === 'HHV';
      tick(len * Math.min(n, 32));
      for (let i = 0; i < len; i += 1) {
        let best = null, ok = true;
        const start = Math.max(0, i - n + 1);
        for (let j = start; j <= i; j += 1) {
          if (x[j] == null) { ok = false; break; }
          if (best == null || (isHi ? x[j] > best : x[j] < best)) best = x[j];
        }
        if (ok && i >= n - 1) out[i] = cleanNum(best);
      }
      return out;
    }
    if (fn === 'STD') {
      if (args.length !== 2) throw new Error('STD 需要 2 个参数');
      const x = run(args[0]), n = constArg(args[1], params, 'STD'), out = makeArr(len, null);
      tick(len * Math.min(n, 32));
      for (let i = n - 1; i < len; i += 1) {
        let s = 0, ok = true;
        for (let j = i - n + 1; j <= i; j += 1) { if (x[j] == null) { ok = false; break; } s += x[j]; }
        if (!ok) continue;
        const mean = s / n;
        let v = 0;
        for (let j = i - n + 1; j <= i; j += 1) { const d = x[j] - mean; v += d * d; }
        out[i] = cleanNum(Math.sqrt(v / n));
      }
      return out;
    }
    if (fn === 'ABS') {
      if (args.length !== 1) throw new Error('ABS 需要 1 个参数');
      const x = run(args[0]), out = makeArr(len, null);
      tick(len);
      for (let i = 0; i < len; i += 1) out[i] = x[i] == null ? null : cleanNum(Math.abs(x[i]));
      return out;
    }
    if (fn === 'MAX' || fn === 'MIN') {
      if (args.length !== 2) throw new Error(`${fn} 需要 2 个参数`);
      const a = run(args[0]), b = run(args[1]), out = makeArr(len, null), isMax = fn === 'MAX';
      tick(len);
      for (let i = 0; i < len; i += 1) {
        if (a[i] == null || b[i] == null) continue;
        out[i] = cleanNum(isMax ? Math.max(a[i], b[i]) : Math.min(a[i], b[i]));
      }
      return out;
    }
    if (fn === 'IF') {
      if (args.length !== 3) throw new Error('IF 需要 3 个参数');
      const c = run(args[0]), a = run(args[1]), b = run(args[2]), out = makeArr(len, null);
      tick(len);
      for (let i = 0; i < len; i += 1) out[i] = c[i] == null ? null : (c[i] !== 0 ? a[i] : b[i]);
      return out;
    }
    if (fn === 'CROSS') {
      if (args.length !== 2) throw new Error('CROSS 需要 2 个参数');
      const a = run(args[0]), b = run(args[1]), out = makeArr(len, null);
      tick(len);
      for (let i = 1; i < len; i += 1) {
        if (a[i] == null || b[i] == null || a[i - 1] == null || b[i - 1] == null) continue;
        out[i] = (a[i - 1] <= b[i - 1] && a[i] > b[i]) ? 1 : 0;
      }
      return out;
    }
    if (fn === 'EVERY' || fn === 'EXIST') {
      if (args.length !== 2) throw new Error(`${fn} 需要 2 个参数`);
      const x = run(args[0]), n = constArg(args[1], params, fn), out = makeArr(len, null), isAll = fn === 'EVERY';
      tick(len * Math.min(n, 32));
      for (let i = n - 1; i < len; i += 1) {
        let ok = true, hit = isAll;
        for (let j = i - n + 1; j <= i; j += 1) {
          if (x[j] == null) { ok = false; break; }
          if (isAll ? x[j] === 0 : x[j] !== 0) { hit = !isAll; break; }
        }
        if (ok) out[i] = hit ? 1 : 0;
      }
      return out;
    }
    throw new Error(`不支持的函数：${fn}`);
  }

  try {
    return { ok: true, values: sanitizeSeries(run(ast)) };
  } catch (err) {
    return { ok: false, error: err?.message || String(err), values: [] };
  }
}

export function evalIndicatorSpec(spec, bars) {
  if (!spec || typeof spec !== 'object' || !Array.isArray(spec.outputs)) {
    return { ok: false, error: '无效的指标定义', series: [] };
  }
  const params = (spec.params && typeof spec.params === 'object') ? spec.params : {};
  const series = [];
  for (const out of spec.outputs) {
    const res = evalFormula(out.expr, bars, params);
    if (!res.ok) {
      return { ok: false, error: `${out.key || 'output'}: ${res.error}`, series: [] };
    }
    series.push({
      key: out.key,
      label: out.label || out.key,
      type: out.type === 'hist' ? 'hist' : 'line',
      colorToken: out.colorToken || 'accent',
      values: res.values,
    });
  }
  return { ok: true, error: '', series };
}
