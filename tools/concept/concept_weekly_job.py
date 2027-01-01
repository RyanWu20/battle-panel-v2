#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""tools/concept/concept_weekly_job.py · 概念追踪双触发（每周定时 + 页面手动立即运行）新会话执行器。

执行链路：
1. 运行确定性只读预处理引擎 `run_concept_prep()`，刷新 `_data/concept_prep_latest.json`、`watchlist_state.json`、`lifecycle_state.json` 与 `<=15KB` 简报。
2. 全程将实时运行态（`running / done / failed`、绑定专家、新开独立会话 ID、快照 ID、事件闸门摘要）原子落盘至 `_data/concept_weekly_status.json` 供概念页直读。
3. 选用绑定 Tier 1 专家（优先用户绑定专家 / `alma::summer` 夏天 -> `hana` -> `codex` -> `claude_code` -> `gemini_cli`，严禁选用总管家 `@alma`），每次强制新开独立无头会话执行并过闸原子落盘；超时主动调用 `cancel_bridge_run` 中止防孤儿会话。
"""
from __future__ import annotations

import argparse
import contextlib
import json
import os
import sys
import time
from pathlib import Path
from typing import Any, Sequence

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.core import ai_review  # noqa: E402
from app.plugins.concept import md_parse as _mp  # noqa: E402
from tools.amv.exports import export_all_a_880008  # noqa: E402
from tools.concept.concept_io import atomic_write_json_safe, now_cst_iso  # noqa: E402
from tools.concept.concept_metrics import ConceptDateMismatchError  # noqa: E402
from tools.concept.concept_prep import run_concept_prep  # noqa: E402


def align_all_a_latest(data_dir: Path) -> dict:
    """用本地 880008 日线重写 all_a_latest.json，供概念预处理跨源日期校验。"""
    dd = Path(data_dir).expanduser().resolve()
    panel = dd / "panel"
    panel.mkdir(parents=True, exist_ok=True)
    return export_all_a_880008(panel, data_dir=dd, dry_run=False)

_TIER1_FALLBACK_ORDER = ("alma::summer", "hana::hanako", "hana", "codex", "claude_code", "gemini_cli")
SCHEDULE_FILENAME = "concept_weekly_schedule.json"
STATUS_FILENAME = "concept_weekly_status.json"


def _read_persisted_schedule_host(cdir: Path) -> str:
    p = cdir / "_data" / SCHEDULE_FILENAME
    if not p.is_file():
        return ""
    with contextlib.suppress(OSError, ValueError):
        doc = json.loads(p.read_text(encoding="utf-8-sig"))
        if isinstance(doc, dict):
            h = str(doc.get("requested_host") or "").strip().lower()
            return "" if h in ("alma", "alma::alma") else h
    return ""


def _write_weekly_status(cdir: Path, payload: dict[str, Any]) -> dict[str, Any]:
    p = cdir / "_data" / STATUS_FILENAME
    prev: dict[str, Any] = {}
    if p.is_file():
        with contextlib.suppress(OSError, ValueError):
            raw = json.loads(p.read_text(encoding="utf-8-sig"))
            if isinstance(raw, dict):
                prev = raw
    merged = {**prev, "schema_version": 1, "job_id": "concept_weekly", **payload, "updated_at": now_cst_iso()}
    with contextlib.suppress(OSError):
        atomic_write_json_safe(p, merged)
    return merged


def _pick_available_tier1_host(hosts_snap: dict[str, Any], schedule_host: str = "") -> str:
    by_id = hosts_snap.get("by_id") if isinstance(hosts_snap.get("by_id"), dict) else {}
    pref = str(hosts_snap.get("preferred_host") or "").strip().lower()
    for cand in (schedule_host, pref, *_TIER1_FALLBACK_ORDER):
        cid = str(cand or "").strip().lower()
        if not cid or cid in ("alma", "alma::alma"):
            continue
        h = by_id.get(cid)
        if isinstance(h, dict) and bool(h.get("available")) and int(h.get("tier") or 3) == 1:
            return cid
    for h in (hosts_snap.get("ui_hosts") or ()):
        if isinstance(h, dict) and bool(h.get("available")) and int(h.get("tier") or 3) == 1:
            cid = str(h.get("id") or "").strip().lower()
            if cid and cid not in ("alma", "alma::alma"):
                return cid
    return ""


def run_weekly_job(
    *,
    date: str | None = None,
    prep_only: bool = False,
    align_all_a: bool = False,
    force_agent: bool = False,
    requested_host: str = "",
    trigger: str = "scheduled",
    agent_timeout_s: float = 210.0,
) -> dict[str, Any]:
    ws = Path(os.environ.get("PANEL_V2_WS") or ROOT.parents[1]).expanduser().resolve()
    dd = Path(os.environ.get("PANEL_V2_DATA_DIR") or (ws / "data")).expanduser().resolve()
    cdir = ws / "knowledge" / "概念追踪"
    if align_all_a:
        align_all_a_latest(dd)
    trig = "manual" if str(trigger or "").strip().lower() == "manual" else "scheduled"
    req_clean = str(requested_host or "").strip().lower()
    if req_clean in ("alma", "alma::alma"):
        res = {"ok": False, "mode": "invalid_host", "detail": "总管家 @alma 不可作为概念追踪执行专家，请选择领域专家 Bot（如夏天）"}
        _write_weekly_status(cdir, {"status": "failed", "trigger": trig, "finished_at": now_cst_iso(), **res})
        return res

    sched_host = _read_persisted_schedule_host(cdir)
    started_iso = now_cst_iso()
    _write_weekly_status(cdir, {
        "status": "running", "stage": "prep", "trigger": trig,
        "host_id": req_clean or sched_host, "pid": os.getpid(),
        "started_at": started_iso, "started_ts": time.time(), "finished_at": "",
        "run_id": "", "session_id": "", "fresh_session": True, "detail": "正在执行确定性量化预处理…",
    })

    try:
        prep = run_concept_prep(
            ws_dir=ws, data_dir=dd, concept_dir=cdir, date=date,
            allow_date_mismatch=(trig == "manual"), dry_run=False,
        )
    except Exception as exc:
        _write_weekly_status(cdir, {
            "status": "failed", "stage": "prep_failed", "trigger": trig,
            "finished_at": now_cst_iso(), "mode": "prep_failed", "detail": f"{type(exc).__name__}: {exc}",
        })
        raise

    eff_date8 = str(prep["effective_trade_date"])
    eff_dash = str(prep["effective_trade_date_dash"])
    master_md_path = cdir / "概念与催化总表.md"
    cur_updated = _mp._extract_updated(master_md_path.read_text(encoding="utf-8-sig")) if master_md_path.is_file() else ""

    if prep_only:
        out = {"ok": True, "mode": "prep_only", "trigger": trig, "effective_trade_date": eff_date8, "master_updated": cur_updated, "detail": f"确定性预处理已刷新（{eff_dash}）"}
        _write_weekly_status(cdir, {"status": "done", "stage": "done", "finished_at": now_cst_iso(), **out})
        return out

    if cur_updated >= eff_dash and not force_agent:
        out = {"ok": True, "mode": "already_up_to_date", "trigger": trig, "effective_trade_date": eff_date8, "master_updated": cur_updated, "detail": f"总表已对齐 {cur_updated}，无需重复生成"}
        _write_weekly_status(cdir, {"status": "done", "stage": "done", "finished_at": now_cst_iso(), **out})
        return out

    snap = ai_review.get_hosts_snapshot()
    host_id = req_clean or _pick_available_tier1_host(snap, schedule_host=sched_host)
    if not host_id:
        out = {
            "ok": False, "mode": "host_unavailable", "trigger": trig, "effective_trade_date": eff_date8,
            "detail": f"预处理简报已就绪（{eff_dash}），但当前无在线绑定专家（Alma/HANA/CLI）",
        }
        _write_weekly_status(cdir, {"status": "failed", "stage": "host_unavailable", "finished_at": now_cst_iso(), **out})
        return out

    host_label = str(((snap.get("by_id") or {}).get(host_id) or {}).get("label") or host_id)
    run = ai_review.dispatch_bridge_run({"task_type": "concept_master", "requested_host": host_id, "date": eff_dash})
    if not run.get("ok"):
        is_slot_busy = str(run.get("error_code") or "").upper() == "SLOT_BUSY"
        mode_k = "busy" if is_slot_busy else "dispatch_failed"
        out = {"ok": False, "status": mode_k, "mode": mode_k, "trigger": trig, "host_id": host_id, "host_label": host_label, "detail": str(run.get("error") or run.get("reason") or run)}
        _write_weekly_status(cdir, {"status": "failed", "stage": mode_k, "finished_at": now_cst_iso(), **out})
        return out

    run_id = str(run["run_id"])
    session_id = str(run.get("session_id") or "")
    _write_weekly_status(cdir, {
        "status": "running", "stage": "agent_running", "trigger": trig,
        "host_id": host_id, "host_label": host_label, "run_id": run_id,
        "session_id": session_id, "fresh_session": bool(run.get("fresh_session", True)),
        "effective_trade_date": eff_date8, "detail": f"{host_label} 已新开独立会话执行中…",
    })

    terminal_reached = False
    try:
        deadline = time.monotonic() + max(15.0, float(agent_timeout_s))
        last_st = run
        while time.monotonic() < deadline:
            st = str(last_st.get("status") or "").upper()
            cur_sid = str(last_st.get("session_id") or session_id)
            if cur_sid and cur_sid != session_id:
                session_id = cur_sid
                _write_weekly_status(cdir, {"session_id": session_id})
            if st == "COMMITTED":
                terminal_reached = True
                out = {
                    "ok": True, "mode": "agent_committed", "trigger": trig,
                    "host_id": host_id, "host_label": host_label, "run_id": run_id,
                    "session_id": session_id, "fresh_session": True,
                    "effective_trade_date": eff_date8, "master_updated": eff_dash,
                    "committed_path": last_st.get("committed_path"),
                    "snapshot_id": str(last_st.get("snapshot_id") or ""),
                    "event_gate_summary": last_st.get("event_gate_summary") or {},
                    "detail": f"已由 {host_label} 在独立新会话完成更新并过闸落盘",
                }
                _write_weekly_status(cdir, {"status": "done", "stage": "done", "finished_at": now_cst_iso(), **out})
                return out
            if st in ("FAILED", "CANCELLED", "CONFLICT", "EXPIRED"):
                terminal_reached = True
                out = {
                    "ok": False, "mode": f"agent_{st.lower()}", "trigger": trig,
                    "host_id": host_id, "host_label": host_label, "run_id": run_id,
                    "session_id": session_id, "detail": str(last_st.get("error") or st),
                }
                _write_weekly_status(cdir, {"status": "failed", "stage": st.lower(), "finished_at": now_cst_iso(), **out})
                return out
            time.sleep(2.0)
            last_st = ai_review.poll_bridge_run(run_id)
    finally:
        if not terminal_reached:
            with contextlib.suppress(Exception):
                ai_review.cancel_bridge_run(run_id)

    out = {
        "ok": False, "status": "timeout", "mode": "agent_timeout", "trigger": trig,
        "host_id": host_id, "host_label": host_label, "run_id": run_id, "session_id": session_id,
        "detail": f"{host_label} 独立会话工单 {run_id} 超过 {agent_timeout_s:.0f}s 未完成，已主动中止回收",
    }
    _write_weekly_status(cdir, {"status": "failed", "stage": "timeout", "finished_at": now_cst_iso(), **out})
    return out


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="概念追踪双触发（每周定时 + 手动立即运行）新会话执行器")
    ap.add_argument("--date", default="", help="目标日期 YYYYMMDD（缺省=最新交易日）")
    ap.add_argument("--prep-only", action="store_true", help="仅运行确定性 concept_prep.py，不唤起专家会话")
    ap.add_argument("--align-all-a", action="store_true", help="预处理前用本地 880008 序列重写 all_a_latest.json")
    ap.add_argument("--force-agent", action="store_true", help="强制新开独立专家会话执行更新")
    ap.add_argument("--host", default="", help="显式指定绑定 Tier 1 专家 ID（如 alma::summer）")
    ap.add_argument("--trigger", default="scheduled", choices=("scheduled", "manual"), help="触发来源")
    ap.add_argument("--timeout", type=float, default=210.0, help="独立会话轮询超时秒数")
    args = ap.parse_args(list(argv) if argv is not None else None)

    try:
        res = run_weekly_job(
            date=args.date or None, prep_only=args.prep_only, align_all_a=args.align_all_a, force_agent=args.force_agent,
            requested_host=args.host, trigger=args.trigger, agent_timeout_s=args.timeout,
        )
    except ConceptDateMismatchError as exc:
        print(f"[concept_weekly] ❌ 跨源日期未齐，稍后重试：{exc}", file=sys.stderr)
        return 2
    except Exception as exc:  # noqa: BLE001
        print(f"[concept_weekly] ❌ 异常：{type(exc).__name__}: {exc}", file=sys.stderr)
        return 1

    if not res.get("ok"):
        print(f"[concept_weekly] ⚠ 未完成 ({res.get('mode')}): {res.get('detail')}", file=sys.stderr)
        return 3
    print(
        f"[concept_weekly] OK mode={res.get('mode')} date={res.get('effective_trade_date')} "
        f"host={res.get('host_id', '-')} session={res.get('session_id', '-')} run_id={res.get('run_id', '-')}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
