# -*- coding: utf-8 -*-
"""阶段 2B-2：stock_score_engine 统一正本 profile / 签名 / 薄壳 / 行数预算契约测试（零真实落盘）。"""
from __future__ import annotations

import importlib.util
import inspect
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[4]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(ROOT / "tools") not in sys.path:
    sys.path.insert(0, str(ROOT / "tools"))

from tools import stock_score_engine as sse  # noqa: E402
from tools.fin_assistant import fin_paths  # noqa: E402
from score.stock import mainline as ml_paths_state  # noqa: E402
from score.stock import paths as state_mod  # noqa: E402

COMMON_DEFS = (
    "_compute_causal_n_structure", "_compute_p01_healthy_waves_last", "_deep_merge", "_load_ywl_fn",
    "_rolling_max_1d", "_rolling_min_1d", "_tdx_sma_1d", "_v5_norm_scalar", "_write_atomic",
    "assign_grade_v3", "classify_mcap_tier", "compose", "compute_cs_ols_neg_resid_pct_rank_by_mcap",
    "compute_dim_calm_v7_by_mcap", "compute_dim_ywl_bull_gated", "compute_mainline_dim",
    "compute_price_amv_dims", "compute_single_stock_v3_features", "compute_sr250_and_flip",
    "compute_v5_row_scores", "fast_cyq_250", "is_20cm_code", "is_hs_a_code6", "is_st_name",
    "latest_amv_date", "load_board_10d_returns", "load_board_daily_pct_20d", "load_config",
    "load_mainline_doc", "load_name_map", "load_universe", "log", "main", "pct_rank", "ts_code_of",
)
ALIASES = (
    "compute_single_stock_v4_features", "compute_single_stock_v5_features",
    "compute_single_stock_v6_features", "compute_v6_row_scores", "assign_grade_v4",
)


def test_canonical_symbols_and_profile_defaults() -> None:
    for name in COMMON_DEFS + ALIASES + ("configure_paths", "ro"):
        assert callable(getattr(sse, name, None)), f"missing callable: {name}"
    assert sse.compute_single_stock_v4_features is sse.compute_single_stock_v3_features
    assert sse.assign_grade_v4 is sse.assign_grade_v3
    assert sse.compute_v6_row_scores is sse.compute_v5_row_scores
    assert state_mod.PROFILE == "production"
    assert list(inspect.signature(sse.compose).parameters) == ["uni", "cfg", "dna_events_out"]
    v3_params = list(inspect.signature(sse.compute_single_stock_v3_features).parameters)
    assert v3_params[:6] == ["o", "h", "l", "c", "v", "ywl_fn"]


def test_configure_paths_idempotent_and_restores_production() -> None:
    try:
        sse.configure_paths()
        snap0 = (state_mod.PROFILE, state_mod.DATA_DIR, state_mod.DB_THS, ml_paths_state.DB_THS)
        assert snap0[0] == "production"
        sse.configure_paths(profile="portable", data_dir=sse.WS / "data")
        p1 = (state_mod.PROFILE, state_mod.DATA_DIR, state_mod.DB_THS, ml_paths_state.DB_THS)
        sse.configure_paths(profile="portable", data_dir=sse.WS / "data")
        p2 = (state_mod.PROFILE, state_mod.DATA_DIR, state_mod.DB_THS, ml_paths_state.DB_THS)
        assert p1[0] == "portable" and p1 == p2 and p1[2] == p1[3]
        sse.configure_paths()
        snap3 = (state_mod.PROFILE, state_mod.DATA_DIR, state_mod.DB_THS, ml_paths_state.DB_THS)
        assert snap3 == snap0
    finally:
        sse.configure_paths()


def test_stock_score_modules_budget_and_zero_private_literals() -> None:
    targets = [ROOT / "tools" / "stock_score_engine.py", *sorted((ROOT / "tools" / "score" / "stock").glob("*.py"))]
    for p in targets:
        txt = p.read_text(encoding="utf-8")
        assert len(txt.splitlines()) <= 600, f"{p.name} exceeds 600 lines"
        for bad in ("65442", fin_paths.legacy_activity_dir().name):
            assert bad not in txt, f"{p.name} contains forbidden token"


def test_legacy_shim_lines_and_forwarding() -> None:
    shim_path = fin_paths.legacy_tools_dir() / "stock_score_engine.py"
    if not shim_path.is_file():
        pytest.skip("legacy workspace tools directory not present (standalone portable checkout)")
    txt = shim_path.read_text(encoding="utf-8")
    assert len(txt.splitlines()) <= 80
    spec = importlib.util.spec_from_file_location("_legacy_sse_shim_test", str(shim_path))
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    assert callable(mod.main) and mod.main.__qualname__ == sse.main.__qualname__
    assert mod.compose is sse.compose
    assert mod.compute_single_stock_v6_features is sse.compute_single_stock_v3_features
    assert mod.assign_grade_v4 is sse.assign_grade_v3
    assert Path(mod.CONFIG_PATH).name == "stock_score_config.json"
