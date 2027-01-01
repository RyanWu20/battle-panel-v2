# -*- coding: utf-8 -*-
"""ops 任务中心执行器（严格经 ctx.run_subprocess('ops_runner', ...)，影子模式默认不自动调度）。"""
from __future__ import annotations

import json
import re
import threading
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

from app.core import paths as _paths
from app.core.contract import atomic_write_json_file, is_replay
from app.shared.plugin_kit import load_sibling_module

_reg = load_sibling_module(__file__, __package__ or "", "ops", "task_registry")
_store = load_sibling_module(__file__, __package__ or "", "ops", "task_store")
_ops_extra = load_sibling_module(__file__, __package__ or "", "ops", "ops_extra")

SENTINEL = "__OPS_RUNNER_JSON__:"
AUTO_SCHEDULE_DEFAULT = False  # 影子模式：默认绝不自动触发，避免与 Windows 计划任务双写
_DATE_RE = re.compile(r"^\d{8}$")
_TIME_HM_RE = re.compile(r"^(\d{1,2}):(\d{2})$")
_HOST_KEY_RE = re.compile(r"^[a-z0-9\u4e00-\u9fff_:-]{0,64}$")


def _concept_data_dir() -> Path:
    base = _paths.text_dir("concept_tracking") or (_paths.SUMMER_DIR / "概念追踪")
    d = Path(base) / "_data"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _mirror_concept_schedule(entry: Dict[str, Any]) -> None:
    try:
        atomic_write_json_file(_concept_data_dir() / "concept_weekly_schedule.json", {"schema_version": 1, **entry}, indent=2)
    except OSError:
        pass


def _write_concept_status_seed(status: str, *, trigger: str, host_id: str, detail: str = "") -> None:
    p = _concept_data_dir() / "concept_weekly_status.json"
    prev: Dict[str, Any] = {}
    if p.is_file():
        try:
            raw = json.loads(p.read_text(encoding="utf-8-sig"))
            if isinstance(raw, dict):
                prev = raw
        except (OSError, ValueError):
            prev = {}
    now_s = _store._now_iso()
    doc = {
        **prev,
        "schema_version": 1,
        "job_id": "concept_weekly",
        "status": status,
        "trigger": trigger,
        "host_id": host_id or str(prev.get("host_id") or ""),
        "fresh_session": True,
        "detail": detail,
        "updated_at": now_s,
    }
    if status == "running":
        doc.update({"started_at": now_s, "started_ts": time.time(), "finished_at": "", "session_id": "", "run_id": "", "stage": "starting"})
    else:
        doc["finished_at"] = now_s
    try:
        atomic_write_json_file(p, doc, indent=2)
    except OSError:
        pass


def _is_ctx_replay(ctx: Any) -> bool:
    sim = getattr(ctx, "sim", None)
    if sim is not None and callable(fn := getattr(sim, "is_replay", None)):
        return bool(fn())
    return bool(is_replay())


def normalize_date(raw: Optional[str]) -> str:
    clean = str(raw or "").strip().replace("-", "")
    if not clean:
        return _store._today_ymd()
    if not _DATE_RE.fullmatch(clean):
        raise ValueError(f"日期格式必须为 YYYYMMDD：{raw}")
    return clean


def _parse_envelope(stdout: str, stderr: str) -> Dict[str, Any]:
    for line in reversed((stdout or "").splitlines()):
        if line.startswith(SENTINEL):
            parsed = json.loads(line[len(SENTINEL):])
            if isinstance(parsed, dict):
                return parsed
    raise RuntimeError((stderr or stdout or "ops_runner 无结构化返回")[-400:])


def _invoke_ops_runner(ctx: Any, args: list[str], timeout_s: float) -> Dict[str, Any]:
    runner = getattr(ctx, "run_subprocess", None)
    if not callable(runner):
        raise RuntimeError("ops 插件上下文未就绪（缺少 run_subprocess 通道）")
    res = runner("ops_runner", args, timeout_s=timeout_s)
    if res.get("timed_out"):
        return {"ok": False, "timed_out": True, "detail": f"执行超时（>{timeout_s:.0f}s）"}
    env = _parse_envelope(res.get("stdout") or "", res.get("stderr") or "")
    if not env.get("ok"):
        return {"ok": False, "detail": str(env.get("detail") or "ops_runner 执行失败"), "error_type": env.get("error_type")}
    return {"ok": True, "result": env.get("result")}


def run_task(
    ctx: Any,
    job_id: str,
    *,
    target_date: Optional[str] = None,
    force: bool = False,
    downstream: bool = False,
    async_run: bool = False,
    requested_host: str = "",
    prep_only: bool = False,
    ledger_path: Optional[Any] = None,
) -> Dict[str, Any]:
    """手动重试 / 立即运行入口；支持 concept_weekly 异步新会话触发。"""
    if _is_ctx_replay(ctx):
        return {"ok": False, "http": 409, "status": "replay_blocked", "job_id": str(job_id or ""), "detail": "时光机回放模式下禁止触发运行"}
    jid = str(job_id or "").strip()
    if _reg.is_redline_job(jid):
        return {"ok": False, "http": 403, "status": "forbidden", "job_id": jid, "detail": f"红线安全拦截：禁止手动触发 {jid}"}
    spec = _reg.get_task_spec(jid)
    if spec is None:
        return {"ok": False, "http": 404, "status": "not_found", "job_id": jid, "detail": f"未登记的任务：{jid}"}
    req_host = str(requested_host or "").strip().lower()
    if req_host in ("alma", "alma::alma"):
        return {"ok": False, "http": 422, "status": "invalid_host", "job_id": jid, "detail": "总管家 @alma 不可作为概念追踪执行专家，请选择领域专家 Bot（如夏天）"}
    if req_host and not _HOST_KEY_RE.fullmatch(req_host):
        return {"ok": False, "http": 422, "status": "invalid_host", "job_id": jid, "detail": f"非法专家宿主标识：{req_host}"}
    day = normalize_date(target_date)
    if not spec.ops_runner_mode or not spec.ops_runner_key:
        cur_rec = _store.get_job_run(jid, day, path=ledger_path) if hasattr(_store, "get_job_run") else None
        if isinstance(cur_rec, dict) and cur_rec.get("status") == "running":
            return {"ok": False, "http": 409, "status": "busy", "job_id": jid, "target_date": day, "detail": f"{spec.title} 正在运行中", "record": cur_rec}
        rec = _store.finish_job_run(
            jid, day, status="incomplete", exit_code=None,
            error_summary="shadow_mode_no_cutover",
            message=f"{spec.title} 当前处于影子只读模式（由 Windows {spec.windows_task or '外部'} 实跑，防双写）",
            expected_attempt=int(cur_rec.get("attempt") or 0) if isinstance(cur_rec, dict) else None,
            path=ledger_path,
        )
        return {
            "ok": False,
            "http": 409,
            "status": "incomplete",
            "job_id": jid,
            "target_date": day,
            "detail": rec["message"],
            "record": rec,
        }
    acquired, existing = _store.acquire_job_lock(jid, day, path=ledger_path)
    if not acquired:
        return {
            "ok": False,
            "http": 409,
            "status": "busy",
            "job_id": jid,
            "target_date": day,
            "detail": f"{spec.title}（{day}）正在运行（attempt={existing.get('attempt')}），已拦截重复触发",
            "record": existing,
        }
    attempt_no = int((existing or {}).get("attempt") or 1)
    mode = spec.ops_runner_mode
    key = spec.ops_runner_key
    args = ["action", key] if mode == "action" else (["script", key] if mode == "script" else ["manual", key, "--timeout", "30"])
    eff_host = req_host
    if jid == "concept_weekly" and mode == "script":
        if not eff_host:
            eff_host = str(_store.get_job_schedule(jid, path=ledger_path).get("requested_host") or "").strip().lower()
        args = ["script", key, "--trigger", "manual", *(["--prep-only"] if prep_only else ["--force-agent"])]
        if eff_host:
            args.extend(["--host", eff_host])
        if target_date:
            args.extend(["--date", day])
    cap = 1800 if key == "postclose_downstream_refresh" else 310
    timeout_s = float(min(max(spec.timeout_s, 30), cap)) if mode != "manual" else 35.0

    def _execute_and_finalize(write_fail_seed: bool = False) -> Dict[str, Any]:
        try:
            env = _invoke_ops_runner(ctx, args, timeout_s=timeout_s)
        except Exception as exc:  # noqa: BLE001
            err_s = f"{type(exc).__name__}: {exc}"
            if write_fail_seed:
                _write_concept_status_seed("failed", trigger="manual", host_id=eff_host, detail=err_s)
            rec = _store.finish_job_run(jid, day, status="failed", exit_code=1, error_summary=err_s, message=f"触发异常：{err_s}", expected_attempt=attempt_no, path=ledger_path)
            return {"ok": False, "http": 503, "status": "failed", "job_id": jid, "target_date": day, "detail": rec["error_summary"], "record": rec}
        if env.get("timed_out"):
            det = str(env.get("detail") or "timeout")
            if write_fail_seed:
                _write_concept_status_seed("failed", trigger="manual", host_id=eff_host, detail=det)
            rec = _store.finish_job_run(jid, day, status="incomplete", exit_code=None, error_summary=det, message=f"{spec.title} 超时未返回，已标记为 incomplete 并释放锁", expected_attempt=attempt_no, path=ledger_path)
            return {"ok": False, "http": 504, "status": "incomplete", "job_id": jid, "target_date": day, "detail": rec["message"], "record": rec}
        if not env.get("ok"):
            det = str(env.get("detail") or "ops_runner failed")
            if write_fail_seed:
                _write_concept_status_seed("failed", trigger="manual", host_id=eff_host, detail=det)
            rec = _store.finish_job_run(jid, day, status="failed", exit_code=1, error_summary=det, message=det, expected_attempt=attempt_no, path=ledger_path)
            return {"ok": False, "http": 500, "status": "failed", "job_id": jid, "target_date": day, "detail": rec["error_summary"], "record": rec}
        res = env.get("result")
        ok = bool(isinstance(res, dict) and res.get("ok") is True)
        msg = str((res or {}).get("message") or (res or {}).get("detail") or ("已触发完成" if ok else "执行未成功")) if isinstance(res, dict) else "执行完成"
        is_busy = isinstance(res, dict) and (res.get("status") == "busy" or res.get("reason") == "busy")
        status = "done" if ok else ("incomplete" if (isinstance(res, dict) and (is_busy or res.get("status") in ("timeout", "incomplete"))) else "failed")
        if write_fail_seed and not ok:
            _write_concept_status_seed("failed", trigger="manual", host_id=eff_host, detail=msg)
        rc = 0 if ok else (None if status == "incomplete" else 1)
        rec = _store.finish_job_run(jid, day, status=status, exit_code=rc, error_summary="" if ok else msg, message=msg, expected_attempt=attempt_no, path=ledger_path)
        http_code = 200 if ok else (409 if is_busy else 500)
        return {"ok": ok, "http": http_code, "status": status, "job_id": jid, "target_date": day, "downstream": bool(downstream), "force": bool(force), "message": msg, "record": rec}

    if async_run and jid == "concept_weekly":
        _write_concept_status_seed("running", trigger="manual", host_id=eff_host, detail="已新开独立会话后台执行…")
        threading.Thread(target=_execute_and_finalize, kwargs={"write_fail_seed": True}, name="bp-concept-weekly-manual", daemon=True).start()
        return {
            "ok": True, "http": 202, "status": "running", "async_run": True,
            "job_id": jid, "target_date": day, "requested_host": eff_host,
            "message": "已启动独立新会话执行概念追踪", "record": existing,
        }
    return _execute_and_finalize(write_fail_seed=(jid == "concept_weekly"))


def configure_task_schedule(
    ctx: Any,
    job_id: str,
    *,
    enabled: bool = True,
    weekday: int = 4,
    weekdays: Optional[List[int]] = None,
    time_hm: str = "20:30",
    requested_host: str = "",
    ledger_path: Optional[Any] = None,
) -> Dict[str, Any]:
    if _is_ctx_replay(ctx):
        return {"ok": False, "http": 409, "detail": "时光机回放模式下禁止修改自动调度配置"}
    jid = str(job_id or "").strip()
    if _reg.is_redline_job(jid):
        return {"ok": False, "http": 403, "detail": f"红线任务禁止修改：{jid}"}
    spec = _reg.get_task_spec(jid)
    if spec is None or not spec.auto_schedule_default:
        return {"ok": False, "http": 404, "detail": f"任务不支持自定义定时配置：{jid}"}
    m_hm = _TIME_HM_RE.fullmatch(str(time_hm or "").strip())
    if not m_hm:
        raise ValueError(f"时间格式须为 HH:MM：{time_hm}")
    hh, mm = int(m_hm.group(1)), int(m_hm.group(2))
    eff_days = list(weekdays) if weekdays else [int(weekday)]
    req_host = str(requested_host or "").strip().lower()
    if req_host in ("alma", "alma::alma"):
        raise ValueError("总管家 @alma 不可作为概念追踪执行专家，请选择领域专家 Bot（如夏天）")
    if req_host and not _HOST_KEY_RE.fullmatch(req_host):
        raise ValueError(f"非法专家宿主标识：{req_host}")
    entry = _store.set_job_schedule(
        jid, enabled=bool(enabled), weekdays=eff_days, start_hhmm=(hh, mm), requested_host=req_host, path=ledger_path,
    )
    if jid == "concept_weekly":
        _mirror_concept_schedule(entry)
    return {"ok": True, "schedule": entry}


def pause_task(job_id: str, paused: bool, *, ledger_path: Optional[Any] = None) -> Dict[str, Any]:
    jid = str(job_id or "").strip()
    if _reg.is_redline_job(jid):
        return {"ok": False, "http": 403, "detail": f"红线任务禁止修改：{jid}"}
    if _reg.get_task_spec(jid) is None:
        return {"ok": False, "http": 404, "detail": f"未登记的任务：{jid}"}
    out = _store.set_job_paused(jid, paused, path=ledger_path)
    if jid == "concept_weekly":
        _mirror_concept_schedule(_store.get_job_schedule(jid, path=ledger_path))
    return {"ok": True, **out}


def read_task_log(job_id: str, lines: int = 80) -> Dict[str, Any]:
    jid = str(job_id or "").strip()
    spec = _reg.get_task_spec(jid)
    if spec is None:
        return {"ok": False, "http": 404, "detail": f"未登记的任务：{jid}"}
    if not spec.log_node_id:
        return {"ok": True, "job_id": jid, "lines": [], "message": "该任务暂无可直读日志文件"}
    clamped = max(10, min(int(lines or 80), 400))
    try:
        doc = _ops_extra.read_node_log(spec.log_node_id, lines=clamped)
        return {"ok": True, "job_id": jid, **doc}
    except _ops_extra.LogAccessDenied as exc:
        return {"ok": False, "http": 403, "job_id": jid, "detail": str(exc)}
    except _ops_extra.LogNotFound as exc:
        return {"ok": False, "http": 404, "job_id": jid, "detail": str(exc)}
