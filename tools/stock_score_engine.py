# -*- coding: utf-8 -*-
"""stock_score_engine.py — 个股正交实战打分与 Stock-DNA R3 引擎统一入口（production/portable profile）。

无参默认严格锁定 ``production`` 口径（track_data.get_panel + 主仓黄白线 + 生产配置路径）。
便携离线/自包含库可通过 ``--profile portable``（或显式 ``--data-dir`` 未指定 profile）运行。
核心实现位于 ``tools/score/stock/`` 子包；旧工作区路径保留轻量转发薄壳。
"""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path
from typing import Any, Dict, Optional, Sequence

import numpy as np
import pandas as pd

TOOLS_DIR = Path(__file__).resolve().parent
ROOT = Path(__file__).resolve().parents[1]
for _p in (str(ROOT), str(TOOLS_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from tools._common import utf8_stdout  # noqa: E402
from score import stock_dna_core  # noqa: F401,E402  (re-export compatibility)
from score.stock import paths as _paths  # noqa: E402
from score.stock import primitives as _primitives  # noqa: F401,E402
from score.stock import sr250 as _sr250  # noqa: F401,E402
from score.stock import mainline as _mainline  # noqa: F401,E402
from score.stock import row_scores as _row_scores  # noqa: F401,E402
from score.stock import stock_features as _stock_features  # noqa: F401,E402
from score.stock import price_amv as _price_amv  # noqa: F401,E402
from score.stock import compose as _compose_mod  # noqa: F401,E402

utf8_stdout()

# ---- 35 个共有 def + ro + configure_paths + 5 个别名（显式重导出，签名一致） ----
from score.stock.paths import (  # noqa: E402,F401
    configure_paths, load_config, log, ro, ts_code_of,
    _deep_merge, _load_ywl_fn, _write_atomic,
)
from score.stock.primitives import (  # noqa: E402,F401
    classify_mcap_tier, compute_cs_ols_neg_resid_pct_rank_by_mcap,
    compute_dim_calm_v7_by_mcap, compute_dim_ywl_bull_gated,
    fast_cyq_250, is_20cm_code, is_hs_a_code6, is_st_name, pct_rank,
    _compute_causal_n_structure, _compute_p01_healthy_waves_last,
    _rolling_max_1d, _rolling_min_1d, _tdx_sma_1d,
)
from score.stock.sr250 import compute_sr250_and_flip  # noqa: E402,F401
from score.stock.mainline import (  # noqa: E402,F401
    compute_mainline_dim, latest_amv_date, load_board_10d_returns,
    load_board_daily_pct_20d, load_mainline_doc, load_name_map, load_universe,
)
from score.stock.row_scores import (  # noqa: E402,F401
    assign_grade_v3, assign_grade_v4, compute_v5_row_scores, compute_v6_row_scores,
    _v5_norm_scalar,
)
from score.stock.stock_features import (  # noqa: E402,F401
    compute_single_stock_v3_features, compute_single_stock_v4_features,
    compute_single_stock_v5_features, compute_single_stock_v6_features,
)
from score.stock.price_amv import compute_price_amv_dims  # noqa: E402,F401
from score.stock.compose import compose  # noqa: E402,F401

VALID_PROFILES = _paths.VALID_PROFILES
MIN_XS, MIN_BARS, STALE_BARS, KLINE_LOOKBACK_DAYS = (
    _paths.MIN_XS, _paths.MIN_BARS, _paths.STALE_BARS, _paths.KLINE_LOOKBACK_DAYS,
)
MCAP_TIER_SMALL = _paths.MCAP_TIER_SMALL
MCAP_TIER_MID_SMALL = _paths.MCAP_TIER_MID_SMALL
MCAP_TIER_LARGE_CORE = _paths.MCAP_TIER_LARGE_CORE
V5_WAVE_LABELS = _paths.V5_WAVE_LABELS
V6_BRICK_PATTERN_LABELS = _paths.V6_BRICK_PATTERN_LABELS
DEFAULT_CONFIG = _paths.DEFAULT_CONFIG

_DYNAMIC_STATE_NAMES = frozenset({
    "PROFILE", "WS", "TOOLS", "DATA_DIR", "PANEL_DIR", "DB_AMV", "DB_TRACK", "DB_THS",
    "MAINLINE_V3_JSON", "MAINLINE_JSON", "STOCK_NAMES_JSON", "CONFIG_PATH", "DEFAULT_OUT", "ASOF_OVERRIDE",
})


def __getattr__(name: str):
    if name in _DYNAMIC_STATE_NAMES:
        return getattr(_paths, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="个股正交实战打分引擎（沪深全 A · 统一正本 · production/portable）")
    ap.add_argument("--profile", default=None, choices=VALID_PROFILES, help="口径 profile（默认：无参 production；显式 --data-dir 时 portable）")
    ap.add_argument("--data-dir", default=None, help="数据目录（覆盖 profile 默认 DATA_DIR）")
    ap.add_argument("--panel-dir", default=None, help="主线面板 JSON 目录（默认 <data_dir>/panel）")
    ap.add_argument("--asof", "--date", dest="asof", default=None, help="指定打分日期覆盖（默认取 stock_amv 最新日期）")
    ap.add_argument("--limit", type=int, default=0, help="只算前 N 只（联调用；0=全沪深 A）")
    ap.add_argument("--out", default=None, help="产物目录（默认按 profile 的 score 目录）")
    ap.add_argument("--config", default=None, help="配置 JSON 路径（默认按 profile 选择）")
    ap.add_argument("--calibrate", action="store_true", help="兼容保留参数（沿用动态阈值）")
    ap.add_argument("--refresh-val", action="store_true", help="兼容保留参数（已停用外部估值爬取）")
    ap.add_argument("--no-write", action="store_true", help="只算不落盘（联调）")
    args = ap.parse_args(argv)

    _paths.configure_paths(
        data_dir=Path(args.data_dir).expanduser().resolve() if args.data_dir else None,
        panel_dir=Path(args.panel_dir).expanduser().resolve() if args.panel_dir else None,
        asof=args.asof,
        profile=args.profile,
        config_path=Path(args.config).expanduser().resolve() if args.config else None,
    )
    out_dir = Path(args.out).expanduser().resolve() if args.out else Path(_paths.DEFAULT_OUT)
    cfg = load_config(Path(args.config).expanduser().resolve() if args.config else Path(_paths.CONFIG_PATH))
    t_all = time.time()

    uni = load_universe()
    if args.limit:
        uni = uni.head(args.limit).copy()
    log("股票池 %d 只沪深A（二级行业 %d 个）" % (len(uni), uni["sector_code"].nunique()))

    dna_events_doc: Dict[str, Any] = {}
    payload = compose(uni, cfg, dna_events_out=dna_events_doc)
    meta = payload["meta"]

    print("\n=== 分位数分布（总分 v3）===")
    for k, v in meta["distribution"].items():
        print("  %-5s %s" % (k, v))
    print("\n=== 覆盖率与硬红灯 ===")
    cov = meta["coverage"]
    print("  股票池 %d · 有总分 %d（%.1f%%）· 可行动角标 %d"
          % (cov["universe"], cov["scored"], 100.0 * cov["scored"] / max(1, cov["universe"]), cov["action_tags"]))
    for k, v in cov["dims"].items():
        print("  维度 %-10s %5d（%.1f%%）" % (k, v, 100.0 * v / max(1, cov["universe"])))
    print("  硬红灯触发：%s" % cov["caps"])
    if meta["grades"]:
        print("  评级分布：%s" % meta["grades"])
    if meta["pos_tags"]:
        print("  位置标签：%s" % meta["pos_tags"])
    if meta.get("dna"):
        print("  DNA R3 摘要：%s" % meta["dna"])

    if not args.no_write:
        import json
        txt = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
        _write_atomic(out_dir / "latest.json", txt)
        _write_atomic(out_dir / "runs" / ("score_%s.json" % meta["asof"]), txt)
        if dna_events_doc:
            dna_txt = json.dumps(dna_events_doc, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
            _write_atomic(out_dir / "dna_events_latest.json", dna_txt)
        log("产物：%s" % (out_dir / "latest.json"))
    log("总耗时 %.1fs" % (time.time() - t_all))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
