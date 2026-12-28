/** K线 v2 自定义指标前端状态仓库（远端 JSON CRUD + 本地 enabled 开关 + 单指标错误隔离）。 */
import { fetchJson, lsGet, lsSet } from './theme.js?v=0.9.80';

const LS_ENABLED_KEY = 'v2.kline.customIndEnabled';
const API_BASE = '/api/p/kline/custom_indicators';
const RELOAD_ERROR_TTL_MS = 30_000;

function readEnabledMap() {
  try {
    const raw = lsGet(LS_ENABLED_KEY);
    const parsed = raw ? JSON.parse(raw) : null;
    return (parsed && typeof parsed === 'object' && !Array.isArray(parsed)) ? parsed : {};
  } catch {
    return {};
  }
}

function writeEnabledMap(map) {
  try {
    lsSet(LS_ENABLED_KEY, JSON.stringify(map || {}));
  } catch {}
}

export function createCustomIndStore(opts) {
  const fetchFn = opts?.fetchJson || fetchJson;
  let items = [];
  let config = { hidden_ids: [], count: 0, example: null };
  let loaded = false;
  let loading = false;
  let loadError = '';
  let lastAttemptAt = 0;
  const enabledMap = readEnabledMap();
  const runtimeErrors = Object.create(null);
  const listeners = new Set();

  const emit = () => {
    const snap = getState();
    [...listeners].forEach((fn) => {
      try { fn(snap); } catch {}
    });
  };

  const getState = () => ({
    items: items.slice(),
    config: { ...config },
    loaded,
    loading,
    loadError,
    enabledMap: { ...enabledMap },
    runtimeErrors: { ...runtimeErrors },
  });

  const isEnabled = (id) => enabledMap[String(id || '')] === true;

  function setEnabled(id, on) {
    const key = String(id || '').trim().toLowerCase();
    if (!key) return;
    enabledMap[key] = !!on;
    writeEnabledMap(enabledMap);
    if (!on) delete runtimeErrors[key];
    emit();
  }

  function setRuntimeError(id, msg) {
    const key = String(id || '').trim().toLowerCase();
    if (!key) return;
    const next = String(msg || '').trim();
    if ((runtimeErrors[key] || '') === next) return;
    if (next) runtimeErrors[key] = next;
    else delete runtimeErrors[key];
    emit();
  }

  const getRuntimeError = (id) => runtimeErrors[String(id || '').trim().toLowerCase()] || '';

  async function load(loadOpts) {
    const force = !!loadOpts?.force;
    if (loading) return getState();
    if (!force && (loaded || (loadError && Date.now() - lastAttemptAt < RELOAD_ERROR_TTL_MS))) {
      return getState();
    }
    loading = true;
    lastAttemptAt = Date.now();
    loadError = '';
    try {
      const res = await fetchFn(API_BASE);
      items = Array.isArray(res?.items) ? res.items : [];
      config = (res?.config && typeof res.config === 'object') ? res.config : { hidden_ids: [], count: items.length, example: null };
      loaded = true;
    } catch (err) {
      loadError = err?.detail || err?.message || '加载自定义指标失败';
    } finally {
      loading = false;
      emit();
    }
    return getState();
  }

  async function save(rawSpec) {
    const res = await fetchFn(API_BASE, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(rawSpec),
    });
    if (Array.isArray(res?.items)) items = res.items;
    if (res?.config && typeof res.config === 'object') config = res.config;
    loaded = true;
    const savedId = res?.item?.id || rawSpec?.id;
    if (savedId) delete runtimeErrors[String(savedId).toLowerCase()];
    emit();
    return res;
  }

  async function remove(id) {
    const key = String(id || '').trim().toLowerCase();
    const res = await fetchFn(`${API_BASE}/delete`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ id: key }),
    });
    if (Array.isArray(res?.items)) items = res.items;
    if (res?.config && typeof res.config === 'object') config = res.config;
    delete enabledMap[key];
    delete runtimeErrors[key];
    writeEnabledMap(enabledMap);
    emit();
    return res;
  }

  const subscribe = (fn) => {
    if (typeof fn !== 'function') return () => {};
    listeners.add(fn);
    return () => listeners.delete(fn);
  };

  return {
    getState,
    isEnabled,
    setEnabled,
    setRuntimeError,
    getRuntimeError,
    load,
    save,
    remove,
    subscribe,
  };
}

let _sharedStore = null;
export function getSharedCustomIndStore() {
  if (!_sharedStore) _sharedStore = createCustomIndStore();
  return _sharedStore;
}
