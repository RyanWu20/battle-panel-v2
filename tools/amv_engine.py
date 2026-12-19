# -*- coding: utf-8 -*-
"""AMV 活跃市值统一引擎 CLI（工作台入口）。

默认引擎：`amvstk-20260921`（明文套件，已与 One-AMV 对照）。
可选：`--engine v9` 走死筹源有界递推。

一键串行产出：
  1. `{data_dir}/amv_board.db`
  2. `{panel_dir}/sector_temp_latest.json`
  3. `{panel_dir}/amv_regime_latest.json`
  4. `{panel_dir}/amv_breadth_latest.json`
  5. `{panel_dir}/position_cap_latest.json`
  6. `{panel_dir}/all_a_latest.json`（可 `--no-all-a` 跳过）
"""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path
from typing import Any, Sequence

if str(Path(__file__).resolve().parents[1]) not in sys.path:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tools._common import default_data_dir, fmt_d10, resolve_path, utf8_stdout  # noqa: E402
from tools.amv.exports import export_all_a_880008, export_amv_breadth, export_amv_regime, export_position_cap  # noqa: E402
from tools.amv.store import build_amv_db  # noqa: E402
from tools.amv.store_amvstk import build_amvstk_db  # noqa: E402

DEFAULT_ENGINE = "amvstk"
DATA_DIR_DEFAULT = default_data_dir()


def run_amv_pipeline(
    data_dir: Path, panel_dir: Path | None = None, *,
    engine: str = DEFAULT_ENGINE, asof: str | None = None, full: bool = False, force_full: bool = False,
    with_all_a: bool = True, total_asset: float = 0.0, dry_run: bool = False, log=print,
) -> dict[str, Any]:
    """执行 AMV 全链路（建库 + 三件套 + 可选 880008）。默认 amvstk。"""
    t0, p_dir, amv_db = time.time(), panel_dir or (data_dir / "panel"), data_dir / "amv_board.db"
    eng = (engine or DEFAULT_ENGINE).strip().lower()
    if eng in ("amvstk", "amvstk-20260921", "stk"):
        eng = "amvstk"
    elif eng in ("v9", "dead", "deadchip"):
        eng = "v9"
    else:
        raise ValueError(f"未知 --engine={engine!r}（支持 amvstk / v9）")

    summary: dict[str, Any] = {"ok": True, "dry_run": dry_run, "engine": eng, "steps": {}}
    log(f"[amv_engine] engine={eng}")

    if eng == "amvstk":
        # AMVSTK 递推依赖完整历史 AA，工作台侧目前恒全量重算
        store_res = build_amvstk_db(
            data_dir, p_dir, full=True, force_full=force_full or full, asof=asof, dry_run=dry_run, log=log,
        )
    else:
        store_res = build_amv_db(data_dir, p_dir, full=full, force_full=force_full, asof=asof, dry_run=dry_run, log=log)
    summary["steps"]["store"] = store_res
    if dry_run:
        summary["elapsed_sec"] = round(time.time() - t0, 2)
        return summary

    reg = export_amv_regime(amv_db, p_dir, asof=asof, dry_run=dry_run)
    summary["steps"]["regime"] = {k: reg.get(k) for k in ("date", "state", "amv", "ma10")}
    log(f"[amv_engine] regime: date={reg.get('date')} state={reg.get('state')} amv={reg.get('amv')}亿 ma10={reg.get('ma10')}亿")

    brd = export_amv_breadth(amv_db, p_dir, asof=asof, dry_run=dry_run)
    mk = brd.get("market") or {}
    summary["steps"]["breadth"] = {"date": brd.get("date"), "ratio": mk.get("ratio"), "multi": mk.get("multi"), "valid": mk.get("valid")}
    log(f"[amv_engine] breadth: date={brd.get('date')} ratio={mk.get('ratio')} ({mk.get('multi')}/{mk.get('valid')})")

    cap = export_position_cap(p_dir, total_asset=total_asset, asof=asof or reg.get("date"), dry_run=dry_run)
    summary["steps"]["position_cap"] = {k: cap.get(k) for k in ("trade_date", "final_pct", "base_pct", "degraded")}
    log(f"[amv_engine] position_cap: date={cap.get('trade_date')} final_pct={cap.get('final_pct')}% (base={cap.get('base_pct')}%)")

    if with_all_a:
        try:
            a8 = export_all_a_880008(p_dir, data_dir=data_dir, asof=asof, dry_run=dry_run)
            summary["steps"]["all_a"] = {"ok": True, **{k: a8.get(k) for k in ("date", "close", "state", "source")}}
            log(f"[amv_engine] all_a(880008): date={a8.get('date')} close={a8.get('close')} state={a8.get('state')}")
        except Exception as exc:  # noqa: BLE001
            summary["steps"]["all_a"] = {"ok": False, "degraded": True, "reason": f"{type(exc).__name__}: {exc}"}
            log(f"[amv_engine] [warn] all_a(880008) 跳过（降级）：{type(exc).__name__}: {exc}")

    summary["elapsed_sec"] = round(time.time() - t0, 2)
    return summary


def main(argv: Sequence[str] | None = None) -> int:
    utf8_stdout()
    ap = argparse.ArgumentParser(description="AMV 活跃市值统一引擎（默认 amvstk-20260921）")
    for opts, kw in (
        (("--data-dir",), {"default": str(DATA_DIR_DEFAULT)}), (("--panel-dir", "--out-dir"), {"dest": "panel_dir", "default": None}),
        (("--engine",), {"default": DEFAULT_ENGINE, "help": "算法引擎：amvstk（默认）或 v9"}),
        (("--date",), {"default": None}), (("--full",), {"action": "store_true"}), (("--force-full",), {"action": "store_true"}),
        (("--no-all-a",), {"action": "store_true"}), (("--total-asset",), {"type": float, "default": 0.0}), (("--dry-run",), {"action": "store_true"}),
    ):
        ap.add_argument(*opts, **kw)
    args = ap.parse_args(argv)
    asof = fmt_d10(args.date) if args.date else None
    if args.date and not asof:
        print(f"[amv_engine] 日期格式不合法：{args.date!r}（需要 YYYY-MM-DD 或 YYYYMMDD）", file=sys.stderr)
        return 2
    data_dir = resolve_path(args.data_dir, DATA_DIR_DEFAULT)
    panel_dir = resolve_path(args.panel_dir, data_dir / "panel")
    try:
        res = run_amv_pipeline(
            data_dir, panel_dir, engine=args.engine, asof=asof, full=args.full, force_full=args.force_full,
            with_all_a=not args.no_all_a, total_asset=args.total_asset, dry_run=args.dry_run,
        )
    except Exception as exc:  # noqa: BLE001
        print(f"[amv_engine] 失败：{type(exc).__name__}: {exc}", file=sys.stderr)
        return 1
    print(f"[amv_engine] 完成 engine={res.get('engine')}（{res['elapsed_sec']}s）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
