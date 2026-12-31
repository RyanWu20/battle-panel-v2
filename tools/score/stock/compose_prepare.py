# -*- coding: utf-8 -*-
"""compose 准备阶段：维度拉取与底座/正交v7中间量计算"""
from __future__ import annotations

import sys
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np
import pandas as pd

from .mainline import compute_mainline_dim, latest_amv_date, load_mainline_doc, load_name_map
from .price_amv import compute_price_amv_dims

def _compose_prepare(cfg, uni):
    """准备阶段：拉取主线与量价AMV维度并计算底座/正交v7中间量与循环前配置"""

    codes = uni["code6"].tolist()
    asof = latest_amv_date()
    ml_doc = load_mainline_doc()

    ml_df, ml_meta = compute_mainline_dim(uni, ml_doc)
    pf_df, pf_meta = compute_price_amv_dims(uni, ml_df, asof, cfg)

    dim_order = ["mainline", "ywl_trend", "amv_health", "pos_calm"]
    dims_raw = pd.DataFrame(index=pd.Index(codes, name="code6"))
    dims_raw["mainline"] = ml_df["dim_mainline"]
    dims_raw["ywl_trend"] = pf_df["dim_ywl_trend"]
    dims_raw["amv_health"] = pf_df["dim_amv_health"]
    dims_raw["pos_calm"] = pf_df["dim_pos_calm"]

    valid_bars = pf_df["valid_bars"].fillna(False).to_numpy(dtype=bool)
    n_dims_arr = dims_raw[dim_order].notna().sum(axis=1).to_numpy(dtype=int)

    # P0 卫生：缺失维填中性 50.0（严禁单维重加权跳榜）
    d_ml = dims_raw["mainline"].fillna(50.0).to_numpy(dtype=np.float64)
    d_ywl = dims_raw["ywl_trend"].fillna(50.0).to_numpy(dtype=np.float64)
    d_amv = dims_raw["amv_health"].fillna(50.0).to_numpy(dtype=np.float64)
    d_pos = dims_raw["pos_calm"].fillna(50.0).to_numpy(dtype=np.float64)
    delta_bias = pf_df["delta_bias"].fillna(0.0).to_numpy(dtype=np.float64)

    w_cfg = cfg["weights"]
    w_ml = float(w_cfg["mainline"])
    w_ywl = float(w_cfg["ywl_trend"])
    w_amv = float(w_cfg["amv_health"])
    w_pos = float(w_cfg["pos_calm"])

    zg_cfg = cfg.get("zg_v4") or DEFAULT_CONFIG["zg_v4"]
    c_mode = str(zg_cfg.get("centipede_mode", "cap649"))
    df_mode = str(zg_cfg.get("dead_fish_mode", "cap699"))
    trap_mode = str(zg_cfg.get("trap_mode", "f17_locked3d_649"))
    turn_mode = str(zg_cfg.get("turn_mode", "turn10d_779"))
    dbl_mode = str(zg_cfg.get("doubled_60d_mode", "cap649"))
    st_cap_en = bool(zg_cfg.get("st_cap_enabled", True))
    v5_cfg = cfg.get("v5") or DEFAULT_CONFIG["v5"]
    v5_enabled = bool(v5_cfg.get("enabled", True))
    v6_cfg = cfg.get("v6") or DEFAULT_CONFIG["v6"]
    v6_enabled = bool(v6_cfg.get("enabled", True))
    v6_new5_soft_cap = v6_enabled and bool(v6_cfg.get("new5_p02_soft_cap_enabled", True))
    v6_new5_cap_val = float(v6_cfg.get("new5_p02_soft_cap", 64.9))

    c_scores = pd.to_numeric(pf_df["centipede_score"], errors="coerce").fillna(0.0).to_numpy(dtype=np.float64)
    if c_mode == "pen_lin":
        c_lo = float(zg_cfg.get("centipede_soft_lo", 40.0))
        c_hi = float(zg_cfg.get("centipede_soft_hi", 80.0))
        c_pen_max = float(zg_cfg.get("centipede_soft_max_pen", -15.0))
        delta_cent = c_pen_max * np.clip((c_scores - c_lo) / max(1e-6, c_hi - c_lo), 0.0, 1.0)
    else:
        delta_cent = np.zeros(len(codes), dtype=np.float64)

    total_raw = w_ml * d_ml + w_ywl * d_ywl + w_amv * d_amv + w_pos * d_pos + delta_bias + delta_cent
    total_raw = np.where(valid_bars, total_raw, np.nan)

    # 板块内相对分（不含板块主线维）
    w_in = w_ywl + w_amv + w_pos
    inner_raw = np.where(
        valid_bars & (w_in > 0),
        np.clip((w_ywl * d_ywl + w_amv * d_amv + w_pos * d_pos) / w_in + delta_bias + delta_cent, 0.0, 100.0),
        np.nan,
    )

    # 预留只读纯质地分 q_quality（Cand_B 35/25/40，仅受 broken_cap & low_dims 封顶）
    q_raw = np.where(valid_bars, np.clip(0.35 * d_ml + 0.25 * d_ywl + 0.40 * d_amv, 0.0, 100.0), np.nan)

    # ortho_v7 影子通道（固定零网格 20/40/40 + 分市值档归一化，只加不改，绝不改动现网 v6/old5）
    ortho_cfg = v6_cfg.get("ortho_v7") or DEFAULT_CONFIG["v6"]["ortho_v7"]
    ortho_iw = ortho_cfg.get("inner_weights") or DEFAULT_CONFIG["v6"]["ortho_v7"]["inner_weights"]
    wb_o = float(ortho_iw.get("bull_gated", 0.20))
    wa_o = float(ortho_iw.get("amv_cs_ols20_mcap", 0.40))
    wc_o = float(ortho_iw.get("calm_v7_mcap", 0.40))
    wml_o = float(ortho_cfg.get("mainline_weight", 0.25))
    p02_cap_o = float(ortho_cfg.get("p02_soft_cap", 64.9))
    d_bull_g = (
        pd.to_numeric(pf_df["dim_ywl_bull_gated"], errors="coerce").fillna(50.0).to_numpy(dtype=np.float64)
        if "dim_ywl_bull_gated" in pf_df.columns
        else np.full(len(codes), 50.0, dtype=np.float64)
    )
    d_amv_mcap = (
        pd.to_numeric(pf_df["dim_amv_cs_ols20_mcap"], errors="coerce").fillna(50.0).to_numpy(dtype=np.float64)
        if "dim_amv_cs_ols20_mcap" in pf_df.columns
        else np.full(len(codes), 50.0, dtype=np.float64)
    )
    d_calm_mcap = (
        pd.to_numeric(pf_df["dim_calm_v7_mcap"], errors="coerce").fillna(50.0).to_numpy(dtype=np.float64)
        if "dim_calm_v7_mcap" in pf_df.columns
        else np.full(len(codes), 50.0, dtype=np.float64)
    )
    ortho_inner_raw = np.where(
        valid_bars,
        np.clip(wb_o * d_bull_g + wa_o * d_amv_mcap + wc_o * d_calm_mcap + delta_cent, 0.0, 100.0),
        np.nan,
    )
    ortho_full_raw = np.where(
        valid_bars,
        wml_o * d_ml + (1.0 - wml_o) * ortho_inner_raw,
        np.nan,
    )
    # 2026-12-15 Exp3 深度回测大胜晋升（M2_FINAL_GRADE_A_BULL_GATE）：
    # Full-A OOS IC5 +0.0261->+0.0381, IC20 +0.0220->+0.0408, U40 Top30 Sh +0.01->+0.30, v7 OOS Sh -1.49->-1.29
    if bool(v6_cfg.get("promote_ortho_v7_core", True)):
        total_raw = np.where(valid_bars, np.clip(ortho_full_raw + delta_bias, 0.0, 100.0), np.nan)
        inner_raw = np.where(valid_bars, np.clip(ortho_inner_raw + delta_bias, 0.0, 100.0), np.nan)
    grade_a_bull_gate = bool(v6_cfg.get("grade_a_requires_ywl_pos", True))
    red_cfg = v6_cfg.get("redlines") or {}
    px_d_cap = float(red_cfg.get("price_d_cap", 1.05))
    px_c_cap = float(red_cfg.get("price_c_cap", 1.50))
    px_warn = float(red_cfg.get("price_warn", 2.00))
    amt_c_cap = float(red_cfg.get("amt5d_c_cap_wan", 1000.0))
    amt_warn = float(red_cfg.get("amt5d_warn_wan", 3000.0))
    t1d_cap = float(red_cfg.get("turn1d_cap", 0.20))
    t1d_warn = float(red_cfg.get("turn1d_warn", 0.15))
    t10d_cap = float(red_cfg.get("turn10d_cap", 1.50))
    left_side_high_col: List[bool] = []
    advisory_flags_col: List[List[str]] = []

    th = cfg.get("grade_thresholds") or DEFAULT_CONFIG["grade_thresholds"]
    caps = cfg.get("caps") or DEFAULT_CONFIG["caps"]
    names = load_name_map()

    out = uni.copy().set_index("code6")
    out["name"] = [names.get(c, c) for c in codes]

    # 板块内 20 日相对强弱百分位 rs_in_sec_rank（用于 v5 板块掐头去尾后排杂毛与 F19 错位判定）
    r20_ser = pd.to_numeric(pf_df["ret_20d"], errors="coerce") if "ret_20d" in pf_df.columns else pd.Series(np.nan, index=pf_df.index)
    rs_sec_df = pd.DataFrame({"sec": out["sector_code"], "r20": r20_ser.reindex(out.index), "vb": valid_bars})
    rs_in_sec = (
        rs_sec_df["r20"]
        .where(rs_sec_df["vb"])
        .groupby(rs_sec_df["sec"])
        .rank(pct=True, method="average")
    )

    grades_col: List[Optional[str]] = []
    reasons_col: List[str] = []
    final_scores: List[float] = []
    q_scores: List[float] = []
    pos_tags: List[str] = []
    action_tags: List[str] = []
    risk_flags_col: List[List[str]] = []
    zg_flags_col: List[List[str]] = []
    is_st_col: List[bool] = []
    # v5 新增列（只加不改名）
    v5_sec_scores: List[float] = []
    v5_sec_pinch: List[str] = []
    v5_sec_tags: List[List[str]] = []
    v5_strat_scores: List[Dict[str, float]] = []
    v5_strat_tags: List[Dict[str, List[str]]] = []
    v5_quick_tags_col: List[List[str]] = []
    v5_f14_left_col: List[bool] = []
    # v6 新增列（精纯池软封顶，只加不改名，绝不污染底座 score/pos_tag/action_tag）
    v6_clean_scores: List[float] = []
    v6_clean_grades: List[Optional[str]] = []
    v6_new5_capped_cnt = 0
    # ortho_v7 影子列（只加不改名，绝不污染底座 score/grade/rank）
    ortho_scores: List[float] = []
    ortho_grades: List[Optional[str]] = []
    ortho_inner_scores: List[float] = []
    cap_counts = {
        "st": 0,
        "broken": 0,
        "m2b_bias18": 0,
        "m3a_highpos": 0,
        "f4c_stall3d": 0,
        "sr3b_iso_spike": 0,
        "low_dims": 0,
        "centipede": 0,
        "yin34_3d": 0,
        "yin34_broad_3d": 0,
        "s1_bear": 0,
        "doubled_60d": 0,
        "dead_fish": 0,
        "turn_high": 0,
    }
    return (
        action_tags, advisory_flags_col, amt_c_cap, amt_warn, asof,
        c_mode, cap_counts, caps, codes, dbl_mode,
        df_mode, dim_order, dims_raw, final_scores, grade_a_bull_gate,
        grades_col, inner_raw, is_st_col, left_side_high_col, ml_df,
        ml_meta, n_dims_arr, names, ortho_cfg, ortho_full_raw,
        ortho_grades, ortho_inner_raw, ortho_inner_scores, ortho_scores, out,
        p02_cap_o, pf_df, pf_meta, pos_tags, px_c_cap,
        px_d_cap, px_warn, q_raw, q_scores, reasons_col,
        risk_flags_col, rs_in_sec, st_cap_en, t10d_cap, t1d_cap,
        t1d_warn, th, total_raw, trap_mode, turn_mode,
        v5_cfg, v5_enabled, v5_f14_left_col, v5_quick_tags_col, v5_sec_pinch,
        v5_sec_scores, v5_sec_tags, v5_strat_scores, v5_strat_tags, v6_cfg,
        v6_clean_grades, v6_clean_scores, v6_enabled, v6_new5_cap_val, v6_new5_capped_cnt,
        v6_new5_soft_cap, valid_bars, zg_cfg, zg_flags_col,
    )

from . import paths as _paths
_paths.register_module(sys.modules[__name__])
