# -*- coding: utf-8 -*-
"""ops 任务中心持久化账本（data/panel_v2/ops/task_ledger.json）与崩溃安全单飞锁。"""
from __future__ import annotations

import ctypes
import json
import os
import sys
import threading
import time
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Dict, Iterator, List, Optional, Tuple

from app.core import paths
from app.core.contract import FileLockTimeout, atomic_write_json_file, exclusive_lock
from app.shared.plugin_kit import load_sibling_module

_reg = load_sibling_module(__file__, __package__ or "", "ops", "task_registry")
_MEM_LOCK = threading.Lock()


@contextmanager
def _exclusive_lock(target: Path, timeout_s: float = 5.0) -> Iterator[None]:
    """轻量跨线程 + 跨进程互斥锁（复用核心契约 exclusive_lock）。"""
    t = max(0.1, float(timeout_s))
    deadline = time.monotonic() + t
    if not _MEM_LOCK.acquire(timeout=t):
        raise TimeoutError(f"ledger thread lock timeout: {target}")
    try:
        remaining = max(0.0, deadline - time.monotonic())
        with exclusive_lock(target, timeout_s=remaining, poll_s=0.02):
            yield
    except FileLockTimeout as exc:
        raise TimeoutError(str(exc)) from exc
    finally:
        _MEM_LOCK.release()


def _atomic_write_json(path: Path, doc: Dict[str, Any]) -> None:
    atomic_write_json_file(path, doc, indent=2)

LEDGER_SCHEMA = 1
DEFAULT_STALE_S = 3600.0
VALID_STATUSES = ("pending", "waiting_gate", "running", "done", "incomplete", "failed", "skipped_non_trading")


def default_ledger_path() -> Path:
    return paths.OUT_DIR / "ops" / "task_ledger.json"


CST = timezone(timedelta(hours=8))


def _now_iso(now_ts: Optional[float] = None) -> str:
    return datetime.fromtimestamp(time.time() if now_ts is None else now_ts, tz=CST).strftime("%Y-%m-%d %H:%M:%S")


def _today_ymd() -> str:
    return datetime.now(CST).strftime("%Y%m%d")


def _pid_alive(pid: Any) -> bool:
    try:
        pid_int = int(pid)
    except (TypeError, ValueError):
        return False
    if pid_int <= 0:
        return False
    if pid_int == os.getpid():
        return True
    if sys.platform == "win32":
        PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
        STILL_ACTIVE = 259
        handle = ctypes.windll.kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid_int)
        if not handle:
            return False
        try:
            code = ctypes.c_ulong(0)
            if not ctypes.windll.kernel32.GetExitCodeProcess(handle, ctypes.byref(code)):
                return False
            return code.value == STILL_ACTIVE
        finally:
            ctypes.windll.kernel32.CloseHandle(handle)
    try:
        os.kill(pid_int, 0)
        return True
    except OSError:
        return False


def _empty_ledger() -> Dict[str, Any]:
    return {
        "schema": LEDGER_SCHEMA,
        "auto_schedule": False,  # 影子模式默认关闭自动调度，防双写
        "paused_jobs": {},
        "job_schedules": {},
        "runs": {},  # "<job_id>::<YYYYMMDD>" -> dict
        "updated_at": _now_iso(),
    }


def _read_ledger_unlocked(path: Path) -> Dict[str, Any]:
    if not path.is_file():
        return _empty_ledger()
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(doc, dict):
            return _empty_ledger()
        doc.setdefault("schema", LEDGER_SCHEMA)
        doc.setdefault("auto_schedule", False)
        if not isinstance(doc.get("paused_jobs"), dict):
            doc["paused_jobs"] = {}
        if not isinstance(doc.get("job_schedules"), dict):
            doc["job_schedules"] = {}
        if not isinstance(doc.get("runs"), dict):
            doc["runs"] = {}
        return doc
    except (OSError, ValueError):
        return _empty_ledger()


def _write_ledger_unlocked(path: Path, doc: Dict[str, Any], *, now_ts: Optional[float] = None) -> None:
    doc["updated_at"] = _now_iso(now_ts)
    _atomic_write_json(path, doc)


def _run_key(job_id: str, target_date: str) -> str:
    return f"{job_id}::{target_date}"


def reconcile_stale_unlocked(
    doc: Dict[str, Any],
    *,
    now_ts: Optional[float] = None,
    pid_checker: Callable[[Any], bool] = _pid_alive,
    stale_override_s: Optional[float] = None,
) -> List[str]:
    """将死进程或心跳超时的 running 记录显式收敛为 incomplete（严禁静默留锁或判 done）。"""
    ts = time.time() if now_ts is None else float(now_ts)
    changed: List[str] = []
    runs = doc.get("runs") or {}
    for rkey, rec in list(runs.items()):
        if not isinstance(rec, dict) or rec.get("status") != "running":
            continue
        job_id = str(rec.get("job_id") or rkey.split("::", 1)[0])
        spec = _reg.get_task_spec(job_id)
        max_age = float(stale_override_s if stale_override_s is not None else (spec.timeout_s if spec else DEFAULT_STALE_S))
        lock = rec.get("lock") if isinstance(rec.get("lock"), dict) else {}
        pid = lock.get("pid")
        hb_ts = lock.get("heartbeat_ts") or lock.get("started_ts") or 0.0
        try:
            age_s = ts - float(hb_ts)
        except (TypeError, ValueError):
            age_s = max_age + 1.0
        dead = (pid is not None) and (not pid_checker(pid))
        # 活进程不因未刷新心跳而被 timeout_s 误杀放锁（仅在死进程、无 PID 且超龄、或超过 4 倍/4h 硬上限时释放）
        hard_max = max(max_age * 4.0, 14400.0) if pid is not None else max_age
        stale = age_s > hard_max
        if dead or stale:
            reason = f"lock_dead_pid({pid})" if dead else f"lock_heartbeat_stale({int(age_s)}s>{int(hard_max)}s)"
            rec["status"] = "incomplete"
            rec["finished_at"] = _now_iso(ts)
            rec["error_summary"] = f"进程异常退出或锁超时，已显式释放锁：{reason}"
            rec["lock"] = None
            changed.append(rkey)
    return changed


def acquire_job_lock(
    job_id: str,
    target_date: str,
    *,
    path: Optional[Path] = None,
    pid: Optional[int] = None,
    now_ts: Optional[float] = None,
    pid_checker: Callable[[Any], bool] = _pid_alive,
    stale_override_s: Optional[float] = None,
) -> Tuple[bool, Dict[str, Any]]:
    """原子获取 (job_id, target_date) 单飞锁；失败返回 (False, 现有记录)。"""
    p = path or default_ledger_path()
    ts = time.time() if now_ts is None else float(now_ts)
    owner_pid = os.getpid() if pid is None else int(pid)
    key = _run_key(job_id, target_date)
    with _exclusive_lock(p, timeout_s=5.0):
        doc = _read_ledger_unlocked(p)
        reconcile_stale_unlocked(doc, now_ts=ts, pid_checker=pid_checker, stale_override_s=stale_override_s)
        existing = doc["runs"].get(key)
        if isinstance(existing, dict) and existing.get("status") == "running":
            return False, dict(existing)
        attempt = int((existing or {}).get("attempt") or 0) + 1
        rec: Dict[str, Any] = {
            "job_id": job_id,
            "target_date": target_date,
            "status": "running",
            "attempt": attempt,
            "started_at": _now_iso(ts),
            "finished_at": "",
            "duration_s": None,
            "exit_code": None,
            "error_summary": "",
            "message": "",
            "lock": {
                "pid": owner_pid,
                "started_at": _now_iso(ts),
                "heartbeat_at": _now_iso(ts),
                "started_ts": ts,
                "heartbeat_ts": ts,
            },
        }
        doc["runs"][key] = rec
        _write_ledger_unlocked(p, doc, now_ts=ts)
        return True, dict(rec)


def finish_job_run(
    job_id: str,
    target_date: str,
    *,
    status: str,
    exit_code: Optional[int] = None,
    error_summary: str = "",
    message: str = "",
    expected_attempt: Optional[int] = None,
    path: Optional[Path] = None,
    now_ts: Optional[float] = None,
) -> Dict[str, Any]:
    """结束单次运行并释放单飞锁；若 expected_attempt 不匹配（旧超时任务晚归），绝不误清当前新运行锁。"""
    p = path or default_ledger_path()
    ts = time.time() if now_ts is None else float(now_ts)
    norm_status = status if status in VALID_STATUSES and status != "running" else "incomplete"
    key = _run_key(job_id, target_date)
    with _exclusive_lock(p, timeout_s=5.0):
        doc = _read_ledger_unlocked(p)
        rec = doc["runs"].get(key) or {"job_id": job_id, "target_date": target_date, "attempt": expected_attempt or 1}
        if expected_attempt is not None and isinstance(doc["runs"].get(key), dict) and int(rec.get("attempt") or 0) != int(expected_attempt):
            return dict(rec)
        lock = rec.get("lock") if isinstance(rec.get("lock"), dict) else {}
        started_ts = lock.get("started_ts")
        duration_s: Optional[float] = None
        if isinstance(started_ts, (int, float)):
            duration_s = round(max(0.0, ts - float(started_ts)), 2)
        rec["status"] = norm_status
        rec["finished_at"] = _now_iso(ts)
        rec["duration_s"] = duration_s
        rec["exit_code"] = exit_code
        rec["error_summary"] = str(error_summary or "")[:400]
        rec["message"] = str(message or "")[:400]
        rec["lock"] = None
        doc["runs"][key] = rec
        _write_ledger_unlocked(p, doc, now_ts=ts)
        return dict(rec)


_WEEKDAY_CN = ("周一", "周二", "周三", "周四", "周五", "周六", "周日")


def format_weekly_label(weekdays: List[int], start_hhmm: List[int], enabled: bool = True) -> str:
    days_txt = "、".join(_WEEKDAY_CN[d] for d in weekdays if 0 <= d <= 6) or "周五"
    hm_txt = f"{int(start_hhmm[0]):02d}:{int(start_hhmm[1]):02d}"
    return f"每{days_txt} {hm_txt}" + ("" if enabled else "（已暂停）")


def get_job_schedule(job_id: str, *, path: Optional[Path] = None) -> Dict[str, Any]:
    p = path or default_ledger_path()
    with _exclusive_lock(p, timeout_s=5.0):
        doc = _read_ledger_unlocked(p)
        raw = (doc.get("job_schedules") or {}).get(job_id)
        paused = bool((doc.get("paused_jobs") or {}).get(job_id, False))
    if isinstance(raw, dict):
        wds = [int(x) for x in (raw.get("weekdays") or [4]) if isinstance(x, int) and 0 <= int(x) <= 6] or [4]
        hhmm = raw.get("start_hhmm") if isinstance(raw.get("start_hhmm"), list) and len(raw["start_hhmm"]) == 2 else [20, 30]
        en = bool(raw.get("enabled", True)) and not paused
        return {
            "job_id": job_id, "enabled": en, "weekday": wds[0], "weekdays": wds,
            "start_hhmm": [int(hhmm[0]), int(hhmm[1])], "time_hm": f"{int(hhmm[0]):02d}:{int(hhmm[1]):02d}",
            "requested_host": str(raw.get("requested_host") or ""), "updated_at": str(raw.get("updated_at") or ""),
        }
    return {
        "job_id": job_id, "enabled": not paused, "weekday": 4, "weekdays": [4],
        "start_hhmm": [20, 30], "time_hm": "20:30", "requested_host": "", "updated_at": "",
    }


def set_job_schedule(
    job_id: str,
    *,
    enabled: bool = True,
    weekdays: List[int],
    start_hhmm: Tuple[int, int],
    requested_host: str = "",
    path: Optional[Path] = None,
) -> Dict[str, Any]:
    p = path or default_ledger_path()
    clean_days = sorted({int(d) for d in weekdays if 0 <= int(d) <= 6})
    if not clean_days:
        raise ValueError("weekdays 至少需包含 1 个有效星期（0=周一 .. 6=周日）")
    hh, mm = int(start_hhmm[0]), int(start_hhmm[1])
    if not (0 <= hh <= 23 and 0 <= mm <= 59):
        raise ValueError(f"时间超出合法范围：{hh:02d}:{mm:02d}")
    host_s = str(requested_host or "").strip().lower()
    if host_s == "alma::alma":
        raise ValueError("总管家 @alma 不可作为概念追踪绑定专家，请选择领域专家 Bot（如夏天）")
    now_s = _now_iso()
    entry = {
        "job_id": job_id,
        "enabled": bool(enabled),
        "weekday": clean_days[0],
        "weekdays": clean_days,
        "start_hhmm": [hh, mm],
        "time_hm": f"{hh:02d}:{mm:02d}",
        "requested_host": host_s,
        "label": format_weekly_label(clean_days, [hh, mm], bool(enabled)),
        "updated_at": now_s,
    }
    with _exclusive_lock(p, timeout_s=5.0):
        doc = _read_ledger_unlocked(p)
        doc.setdefault("job_schedules", {})[job_id] = entry
        doc.setdefault("paused_jobs", {})[job_id] = not bool(enabled)
        _write_ledger_unlocked(p, doc)
    return entry


def set_job_paused(
    job_id: str,
    paused: bool,
    *,
    path: Optional[Path] = None,
) -> Dict[str, Any]:
    p = path or default_ledger_path()
    with _exclusive_lock(p, timeout_s=5.0):
        doc = _read_ledger_unlocked(p)
        doc["paused_jobs"][job_id] = bool(paused)
        if isinstance(sched := (doc.get("job_schedules") or {}).get(job_id), dict):
            sched["enabled"] = not bool(paused)
            sched["updated_at"] = _now_iso()
        _write_ledger_unlocked(p, doc)
        return {"job_id": job_id, "paused": bool(paused), "auto_schedule": bool(doc.get("auto_schedule", False))}


def get_tasks_snapshot(
    target_date: Optional[str] = None,
    *,
    path: Optional[Path] = None,
    now_ts: Optional[float] = None,
    pid_checker: Callable[[Any], bool] = _pid_alive,
    scheduler_status: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    p = path or default_ledger_path()
    day = str(target_date or "").strip() or _today_ymd()
    with _exclusive_lock(p, timeout_s=5.0):
        doc = _read_ledger_unlocked(p)
        if reconcile_stale_unlocked(doc, now_ts=now_ts, pid_checker=pid_checker):
            _write_ledger_unlocked(p, doc, now_ts=now_ts)
    paused_map = doc.get("paused_jobs") or {}
    sched_map = doc.get("job_schedules") or {}
    runs = doc.get("runs") or {}
    items: List[Dict[str, Any]] = []
    counts = {"done": 0, "running": 0, "failed": 0, "incomplete": 0, "pending": 0, "paused": 0, "external": 0}
    for spec in _reg.list_registry():
        rec = runs.get(_run_key(spec.id, day)) if isinstance(runs, dict) else None
        paused = bool(paused_map.get(spec.id, False))
        status = (rec or {}).get("status") or ("external" if spec.tier == "external" else "pending")
        if spec.tier == "external" and rec is None:
            counts["external"] += 1
        elif status in counts:
            counts[status] += 1
        else:
            counts["pending"] += 1
        if paused:
            counts["paused"] += 1
        spec_dict = spec.to_dict()
        if isinstance(ov := sched_map.get(spec.id), dict):
            wds = [int(x) for x in (ov.get("weekdays") or [4]) if isinstance(x, int) and 0 <= int(x) <= 6] or [4]
            hm = ov.get("start_hhmm") if isinstance(ov.get("start_hhmm"), list) and len(ov["start_hhmm"]) == 2 else [20, 30]
            spec_dict["schedule"] = format_weekly_label(wds, hm, bool(ov.get("enabled", True)) and not paused)
            spec_dict["schedule_config"] = ov
        items.append({
            **spec_dict,
            "target_date": day,
            "status": status,
            "paused": paused,
            "auto_schedule": bool(spec.auto_schedule_default),
            "last_run": (rec or {}).get("finished_at") or (rec or {}).get("started_at") or "",
            "duration_s": (rec or {}).get("duration_s"),
            "attempt": int((rec or {}).get("attempt") or 0),
            "exit_code": (rec or {}).get("exit_code"),
            "error_summary": (rec or {}).get("error_summary") or "",
            "message": (rec or {}).get("message") or "",
            "lock": (rec or {}).get("lock"),
            "can_retry": (not spec.redline) and bool(spec.ops_runner_mode),
        })
    auto_jobs_count = sum(1 for t in items if t.get("auto_schedule"))
    return {
        "ok": True,
        "date": day,
        "shadow_mode": not bool(doc.get("auto_schedule", False)),
        "auto_schedule": bool(doc.get("auto_schedule", False)),
        "auto_jobs_count": auto_jobs_count,
        "summary": counts,
        "tasks": items,
        "scheduler": scheduler_status if isinstance(scheduler_status, dict) else {"thread_alive": False, "active_jobs": []},
        "updated_at": doc.get("updated_at") or _now_iso(now_ts),
    }
