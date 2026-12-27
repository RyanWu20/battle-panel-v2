#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""tools/concept/concept_weekly_job.py · 概念追踪每周五 20:30 面板自有调度任务执行入口。

执行链路（替代已退役的 HANA studio_job_51）：
1. 运行确定性只读预处理引擎 `run_concept_prep()`，校验跨源 asof 并刷新 `_data/concept_prep_latest.json`、
   `watchlist_state.json`、`lifecycle_state.json` 与 `<=15KB` 简报。
   `--align-all-a` 时先用本地 880008 序列重写 `all_a_latest.json`，再做跨源日期校验。
2. 若传入 `--prep-only`，或当前 `概念与催化总表.md` 的 `最后更新` 已对齐本有效交易日且未传 `--force-agent`，
   直接退出 0。
3. 否则通过 `app.core.ai_review`（复用 `tools/agent_bridge`）自动选用在线 Tier 1 无头宿主
   （用户首选 Tier 1 -> hana -> codex -> claude_code -> gemini_cli），派发 `concept_master` 工单并轮询
   至四表校验通过并原子落盘（`COMMITTED`）。
"""
from __future__ import annotations

import argparse
import os
import sys
import time
from pathlib import Path
from typing import Sequence

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.core import ai_review  # noqa: E402
from app.plugins.concept import md_parse as _mp  # noqa: E402
from tools.amv.exports import export_all_a_880008  # noqa: E402
from tools.concept.concept_metrics import ConceptDateMismatchError  # noqa: E402
from tools.concept.concept_prep import run_concept_prep  # noqa: E402


def align_all_a_latest(data_dir: Path) -> dict:
    """用本地 880008 日线重写 all_a_latest.json，供概念预处理跨源日期校验。"""
    dd = Path(data_dir).expanduser().resolve()
    panel = dd / "panel"
    panel.mkdir(parents=True, exist_ok=True)
    return export_all_a_880008(panel, data_dir=dd, dry_run=False)


_TIER1_FALLBACK_ORDER = ("hana", "codex", "claude_code", "gemini_cli")


def _pick_available_tier1_host(hosts_snap: dict) -> str:
    by_id = hosts_snap.get("by_id") if isinstance(hosts_snap.get("by_id"), dict) else {}
    pref = str(hosts_snap.get("preferred_host") or "").strip().lower()
    if pref and pref in by_id and bool(by_id[pref].get("available")) and int(by_id[pref].get("tier") or 3) == 1:
        return pref
    for hid in _TIER1_FALLBACK_ORDER:
        h = by_id.get(hid)
        if isinstance(h, dict) and bool(h.get("available")) and int(h.get("tier") or 3) == 1:
            return hid
    return ""


def run_weekly_job(
    *,
    date: str | None = None,
    prep_only: bool = False,
    align_all_a: bool = False,
    force_agent: bool = False,
    requested_host: str = "",
    agent_timeout_s: float = 240.0,
) -> dict:
    ws = Path(os.environ.get("PANEL_V2_WS") or ROOT.parents[1]).expanduser().resolve()
    dd = Path(os.environ.get("PANEL_V2_DATA_DIR") or (ws / "data")).expanduser().resolve()
    cdir = ws / "knowledge" / "概念追踪"

    if align_all_a:
        align_all_a_latest(dd)
    prep = run_concept_prep(ws_dir=ws, data_dir=dd, concept_dir=cdir, date=date, allow_date_mismatch=False, dry_run=False)
    eff_dash = prep["effective_trade_date_dash"]
    master_md_path = cdir / "概念与催化总表.md"
    cur_updated = _mp._extract_updated(master_md_path.read_text(encoding="utf-8-sig")) if master_md_path.is_file() else ""

    if prep_only:
        return {"ok": True, "mode": "prep_only", "effective_trade_date": prep["effective_trade_date"], "master_updated": cur_updated}

    if cur_updated >= eff_dash and not force_agent:
        return {
            "ok": True,
            "mode": "already_up_to_date",
            "effective_trade_date": prep["effective_trade_date"],
            "master_updated": cur_updated,
        }

    snap = ai_review.get_hosts_snapshot()
    host_id = requested_host.strip().lower() or _pick_available_tier1_host(snap)
    if not host_id:
        return {
            "ok": False,
            "mode": "host_unavailable",
            "effective_trade_date": prep["effective_trade_date"],
            "detail": f"确定性预处理简报已生成（{eff_dash}），但当前无在线 Tier 1 本地宿主（HANA/CLI），等待窗口内自动重试或前端工坊触发",
        }

    run = ai_review.dispatch_bridge_run({
        "task_type": "concept_master",
        "requested_host": host_id,
        "date": eff_dash,
    })
    if not run.get("ok"):
        return {"ok": False, "mode": "dispatch_failed", "host_id": host_id, "detail": str(run.get("error") or run)}

    run_id = str(run["run_id"])
    deadline = time.monotonic() + max(15.0, float(agent_timeout_s))
    last_st = run
    while time.monotonic() < deadline:
        st = str(last_st.get("status") or "").upper()
        if st == "COMMITTED":
            return {
                "ok": True,
                "mode": "agent_committed",
                "host_id": host_id,
                "run_id": run_id,
                "effective_trade_date": prep["effective_trade_date"],
                "committed_path": last_st.get("committed_path"),
            }
        if st in ("FAILED", "CANCELLED", "CONFLICT", "EXPIRED"):
            return {
                "ok": False,
                "mode": f"agent_{st.lower()}",
                "host_id": host_id,
                "run_id": run_id,
                "detail": str(last_st.get("error") or st),
            }
        time.sleep(2.0)
        last_st = ai_review.poll_bridge_run(run_id)

    return {
        "ok": False,
        "mode": "agent_timeout",
        "host_id": host_id,
        "run_id": run_id,
        "detail": f"宿主 {host_id} 工单 {run_id} 超过 {agent_timeout_s:.0f}s 尚未提交",
    }


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="概念追踪每周五 20:30 面板自动调度执行入口")
    ap.add_argument("--date", default="", help="目标日期 YYYYMMDD（缺省=最新交易日）")
    ap.add_argument("--prep-only", action="store_true", help="仅运行确定性 concept_prep.py，不唤起 Agent")
    ap.add_argument("--align-all-a", action="store_true", help="预处理前用本地 880008 序列重写 all_a_latest.json")
    ap.add_argument("--force-agent", action="store_true", help="即使总表日期已匹配仍强制派发 Agent 更新")
    ap.add_argument("--host", default="", help="显式指定 Tier 1 宿主 ID")
    ap.add_argument("--timeout", type=float, default=240.0, help="Agent 轮询超时秒数")
    args = ap.parse_args(list(argv) if argv is not None else None)

    try:
        res = run_weekly_job(
            date=args.date or None,
            prep_only=args.prep_only,
            align_all_a=args.align_all_a,
            force_agent=args.force_agent,
            requested_host=args.host,
            agent_timeout_s=args.timeout,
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
        f"host={res.get('host_id', '-')} run_id={res.get('run_id', '-')}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
