# -*- coding: utf-8 -*-
"""运维计划任务与固定动作桥接层（委托核心白名单 ctx.run_subprocess('ops_runner', ...)）。"""
from __future__ import annotations

import json
import threading
from datetime import datetime, timedelta
from typing import Any, Sequence

from app.core import paths
from app.shared.plugin_kit import CtxBinder

OPS_ACTIONS: dict[str, str] = {
    "amv_refresh": "按需刷新实时活跃市值",
    "sector_backfill": "板块轨迹缺口补齐",
    "ops_snapshot": "重算后台监控快照 ops_status.json",
}
AMV_REFRESH_TIMEOUT_S = 20.0
SENTINEL = "__OPS_RUNNER_JSON__:"

_BINDER = CtxBinder("ops_run_ctx")
_CTX_VAR = _BINDER._var
_ACTION_LOCKS: dict[str, threading.Lock] = {k: threading.Lock() for k in OPS_ACTIONS}
_SCRIPT_LOCKS: dict[str, threading.Lock] = {}
_SCRIPT_GUARD = threading.Lock()


class OpsRunError(RuntimeError):
    """旧仓聚合器或桥接执行器不可用。"""

def bind_ctx(ctx: Any) -> None: _BINDER.bind(ctx)
def _active_ctx(ctx: Any = None) -> Any: return _BINDER.active(ctx)
def reset_cache() -> None: return None

def _parse_envelope(stdout: str, stderr: str) -> dict[str, Any]:
    for line in reversed((stdout or "").splitlines()):
        if line.startswith(SENTINEL) and isinstance(parsed := json.loads(line[len(SENTINEL):]), dict): return parsed
    raise OpsRunError((stderr or stdout or "ops_runner 无结构化返回")[-400:])

def _invoke_runner(args: Sequence[str], timeout_s: float, ctx: Any = None) -> dict[str, Any]:
    if not callable(runner := getattr(_active_ctx(ctx), "run_subprocess", None)):
        raise OpsRunError("ops 插件上下文未就绪（缺少 run_subprocess 通道）")
    res = runner("ops_runner", list(args), timeout_s=timeout_s)
    if res.get("timed_out"): return {"ok": False, "timed_out": True, "stderr": res.get("stderr") or "timeout"}
    env = _parse_envelope(res.get("stdout") or "", res.get("stderr") or "")
    if not env.get("ok"):
        raise (ValueError if env.get("error_type") == "ValueError" else OpsRunError)(str(env.get("detail") or "ops_runner 执行失败"))
    return {"ok": True, "result": env.get("result")}

def _require_ops_run(active_ctx: Any) -> None:
    if active_ctx is not None and hasattr(active_ctx, "manifest") and not active_ctx.manifest.ops_run:
        raise PermissionError(f"插件 {active_ctx.id} 未在 manifest.data.ops_run 声明 true")

def run(name: str, timeout_s: float = 30.0, ctx: Any = None) -> dict[str, Any]:
    if not isinstance(name, str) or not (task := name.strip()): raise ValueError("ops_run 的任务名必须是非空字符串")
    active_ctx = _active_ctx(ctx)
    _require_ops_run(active_ctx)
    env = _invoke_runner(["manual", task, "--timeout", str(timeout_s)], timeout_s=float(timeout_s) + 2.0, ctx=active_ctx)
    if env.get("timed_out"):
        return {"ok": False, "reason": "timeout", "task": task, "message": "手动触发超过 %gs 未返回（底层调用可能仍在进行，稍后看任务状态）" % float(timeout_s)}
    return r if isinstance(r := env.get("result"), dict) else {"ok": False, "reason": "bad_response", "task": task, "message": "ops_runner 返回了 %s（预期 dict）" % type(r).__name__}

def _backfill_status_running() -> bool:
    try:
        with open(paths.STATE_DIR / "sector_track_backfill_status.json", "r", encoding="utf-8") as f: st = json.load(f)
        return isinstance(st, dict) and st.get("status") == "running" and (datetime.now() - datetime.strptime(str(st.get("ts", "")), "%Y-%m-%d %H:%M:%S")).total_seconds() < 1800
    except (OSError, TypeError, ValueError): return False

def run_action(name: str, ctx: Any = None) -> dict[str, Any]:
    if not isinstance(name, str) or not (key := name.strip()): raise ValueError("ops 动作名必须是非空字符串")
    if key not in OPS_ACTIONS: raise ValueError("未登记的 ops 动作：%s（可选 %s）" % (key, "/".join(sorted(OPS_ACTIONS))))
    active_ctx = _active_ctx(ctx)
    _require_ops_run(active_ctx)
    if key == "sector_backfill" and _backfill_status_running(): return {"ok": True, "status": "busy", "detail": "上一次补齐仍在进行"}
    lock = _ACTION_LOCKS[key]
    if not lock.acquire(blocking=False):
        return {"ok": False, "status": "busy", "detail": "检查进行中，请稍后"} if key == "sector_backfill" else {"ok": False, "status": "busy", "http": 429, "detail": "上一次仍在执行，请稍候"}
    try:
        timeout_s = AMV_REFRESH_TIMEOUT_S if key == "amv_refresh" else 60.0
        try: env = _invoke_runner(["action", key], timeout_s=timeout_s, ctx=active_ctx)
        except OpsRunError as exc: return {"ok": False, "status": "error" if key == "sector_backfill" else "unavailable", "http": 503, "detail": str(exc)}
        if env.get("timed_out"): return {"ok": False, "status": "timeout", "http": 504, "detail": "动作执行超时（>%.0fs），后台仍在跑" % timeout_s}
        return r if isinstance(r := env.get("result"), dict) else {"ok": False, "status": "error", "http": 500, "detail": "动作返回格式错误"}
    finally: lock.release()

def script_busy(name: str) -> bool:
    with _SCRIPT_GUARD: return bool((lk := _SCRIPT_LOCKS.get(name)) and lk.locked())

def run_script(name: str, ctx: Any = None) -> dict[str, Any]:
    if not isinstance(name, str) or not (key := name.strip()): raise ValueError("脚本名必须是非空字符串")
    active_ctx = _active_ctx(ctx)
    _invoke_runner(["script-check", key], timeout_s=15.0, ctx=active_ctx)
    with _SCRIPT_GUARD: lock = _SCRIPT_LOCKS.setdefault(key, threading.Lock())
    if not lock.acquire(blocking=False): return {"ok": False, "name": key, "reason": "busy", "detail": "上一次还没跑完"}
    def _worker() -> None:
        try: _invoke_runner(["script", key], timeout_s=305.0, ctx=active_ctx)
        except Exception: pass
        finally: lock.release()
    threading.Thread(target=_worker, daemon=True).start()
    return {"ok": True, "name": key, "started": True}

DATA_SYNC_LOCK_KEY, DATA_SYNC_TIMEOUT_S = "data_sync", 1805.0
_SYNC_STATE: dict[str, Any] = {"queue": [], "current": None, "done": [], "failed": []}

def data_sync_progress() -> dict[str, Any]:
    with _SCRIPT_GUARD: return {k: (list(v) if isinstance(v, list) else v) for k, v in _SYNC_STATE.items()}

# 补数 / 「全部刷新」之后的重算链：先算页面直接读的派生结果，打分放在选股之前，后台监控快照后跑概念预处理，大霄最慢放最后。
def _selection_session_open() -> bool:
    """最近交易日且未到 15:00，选股走盘中现算；其余时间写盘后定稿。"""
    now = datetime.now()
    return now.strftime("%Y%m%d") == _latest_trade_date() and (now.hour, now.minute) < (15, 0)

def refresh_chain() -> tuple[tuple[str, str, str, float], ...]:
    selection = "selection_live_refresh" if _selection_session_open() else "selection_refresh"
    return (
        ("thermometer", "script", "thermometer_refresh", 150.0),
        ("valuation", "script", "valuation_refresh", 330.0),
        ("perfect_chart", "script", "perfect_chart_refresh", 210.0),
        ("score", "script", "score_refresh", 630.0),
        ("selection", "script", selection, 270.0),
        ("etf", "script", "etf_snapshot_refresh", 330.0),
        ("ops_snapshot", "action", "ops_snapshot", 200.0),
        ("concept", "script", "concept_prep_refresh", 150.0),
        ("daxiao", "script", "daxiao_refresh", 1805.0),
    )
_REFRESH_STATE: dict[str, Any] = {"active": False, "phase": "", "step": "", "done": [], "failed": []}
_GENERATION: dict[str, Any] = {"seq": 0, "at": "", "reason": ""}

def _bump_generation(reason: str) -> None:
    with _SCRIPT_GUARD:
        _GENERATION.update(seq=_GENERATION["seq"] + 1, at=datetime.now().strftime("%Y-%m-%d %H:%M:%S"), reason=reason)

def data_generation() -> dict[str, Any]:
    with _SCRIPT_GUARD:
        return {**_GENERATION, "busy": bool(_SYNC_STATE["current"] or _SYNC_STATE["queue"] or _REFRESH_STATE["active"]),
                "refresh": {k: (list(v) if isinstance(v, list) else v) for k, v in _REFRESH_STATE.items()}}

def _latest_trade_date() -> str:
    """最近一个交易日。周末和日历页同一张休市表都往前推，避免工作日休市被当成最新日。"""
    from app.plugins.ops.data_calendar import CN_MARKET_HOLIDAYS
    day = datetime.now().date()
    while day.weekday() >= 5 or day.strftime("%Y%m%d") in CN_MARKET_HOLIDAYS:
        day -= timedelta(days=1)
    return day.strftime("%Y%m%d")

def _refresh_step(kind: str, name: str, timeout_s: float, ctx: Any) -> bool:
    try:
        res = _invoke_runner(["script" if kind == "script" else "action", name], timeout_s=timeout_s, ctx=ctx)
        result = res.get("result")
        return bool(res.get("ok")) and not (isinstance(result, dict) and result.get("ok") is False)
    except Exception:  # noqa: BLE001  单步失败不阻断后续步骤
        return False

def run_refresh_chain(ctx: Any = None, reason: str = "manual") -> None:
    """同步执行重算链（调用方负责放进后台线程并持有 data_sync 锁）。大霄开始前先递增一次版本号，让其他页面先刷新。"""
    active_ctx = _active_ctx(ctx)
    with _SCRIPT_GUARD: _REFRESH_STATE.update(active=True, phase="refresh", step="", done=[], failed=[])
    try:
        chain = refresh_chain()
        for idx, (label, kind, name, timeout_s) in enumerate(chain):
            if idx == len(chain) - 1:
                _bump_generation(reason)
                with _SCRIPT_GUARD: _REFRESH_STATE.update(phase="daxiao")
            with _SCRIPT_GUARD: _REFRESH_STATE["step"] = label
            ok = _refresh_step(kind, name, timeout_s, active_ctx)
            with _SCRIPT_GUARD: _REFRESH_STATE["done" if ok else "failed"].append(label)
    finally:
        with _SCRIPT_GUARD: _REFRESH_STATE.update(active=False, phase="", step="")
        _bump_generation(reason)

def start_refresh_all(ctx: Any = None) -> dict[str, Any]:
    """「全部刷新」：不补数，只跑重算链并通知页面刷新。与补数共用同一把锁。"""
    active_ctx = _active_ctx(ctx)
    with _SCRIPT_GUARD: lock = _SCRIPT_LOCKS.setdefault(DATA_SYNC_LOCK_KEY, threading.Lock())
    if not lock.acquire(blocking=False): return {"ok": False, "reason": "busy", "detail": "补数或刷新还没跑完"}
    with _SCRIPT_GUARD: _REFRESH_STATE.update(active=True, phase="refresh", step="", done=[], failed=[])
    def _worker() -> None:
        try: run_refresh_chain(active_ctx, "manual")
        finally:
            with _SCRIPT_GUARD: _REFRESH_STATE.update(active=False, phase="", step="")
            lock.release()
    threading.Thread(target=_worker, daemon=True).start()
    return {"ok": True, "started": True}

def run_data_sync(dates: Sequence[str], ctx: Any = None) -> dict[str, Any]:
    """多日补数：先逐日校验命令，再在一个后台线程里按日期顺序逐个跑（同一份库不能并发写）。"""
    if not (queue := list(dict.fromkeys(str(d).strip() for d in dates))): raise ValueError("补数日期不能为空")
    active_ctx = _active_ctx(ctx)
    for d in queue: _invoke_runner(["script-check", f"data_sync:{d}"], timeout_s=15.0, ctx=active_ctx)
    with _SCRIPT_GUARD: lock = _SCRIPT_LOCKS.setdefault(DATA_SYNC_LOCK_KEY, threading.Lock())
    if not lock.acquire(blocking=False): return {"ok": False, "reason": "busy", "detail": "上一次补数还没跑完"}
    with _SCRIPT_GUARD: _SYNC_STATE.update(queue=list(queue), current=None, done=[], failed=[])
    def _worker() -> None:
        try:
            for d in queue:
                with _SCRIPT_GUARD: _SYNC_STATE.update(current=d, queue=[x for x in queue if x not in _SYNC_STATE["done"] and x not in _SYNC_STATE["failed"]])
                try: ok = bool(_invoke_runner(["script", f"data_sync:{d}"], timeout_s=DATA_SYNC_TIMEOUT_S, ctx=active_ctx).get("result", {}).get("ok"))
                except Exception: ok = False
                with _SCRIPT_GUARD: _SYNC_STATE["done" if ok else "failed"].append(d)
            with _SCRIPT_GUARD: done = list(_SYNC_STATE["done"])
            # 情绪 / 选股 / 完美图等只对最近交易日有意义：只补了历史日就不重算，但仍通知页面重读
            if done and _latest_trade_date() in done: run_refresh_chain(active_ctx, "data_sync")
            elif done: _bump_generation("data_sync")
        finally:
            with _SCRIPT_GUARD: _SYNC_STATE.update(current=None, queue=[])
            lock.release()
    threading.Thread(target=_worker, daemon=True).start()
    return {"ok": True, "started": True, "dates": queue}
