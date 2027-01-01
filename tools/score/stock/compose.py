# -*- coding: utf-8 -*-
"""compose 主合成编排入口。"""
from __future__ import annotations

import sys
from typing import Any, Dict, Optional

import pandas as pd

from .compose_prepare import _compose_prepare
from .compose_rows import _compose_rows_loop
from .compose_finalize import _compose_finalize, _compose_build_payload


def compose(
    uni: pd.DataFrame, cfg: Dict[str, Any], dna_events_out: Optional[Dict[str, Any]] = None
) -> Dict[str, Any]:
    """个股打分主合成入口（签名与生产一致；production 输出逐字节对齐生产口径）。"""
    (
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
    ) = _compose_prepare(cfg, uni)
    v6_new5_capped_cnt = _compose_rows_loop(
        action_tags, advisory_flags_col, amt_c_cap, amt_warn, c_mode,
        cap_counts, caps, cfg, codes, dbl_mode,
        df_mode, final_scores, grade_a_bull_gate, grades_col, inner_raw,
        is_st_col, left_side_high_col, ml_df, n_dims_arr, names,
        ortho_full_raw, ortho_grades, ortho_inner_raw, ortho_inner_scores, ortho_scores,
        p02_cap_o, pf_df, pos_tags, px_c_cap, px_d_cap,
        px_warn, q_raw, q_scores, reasons_col, risk_flags_col,
        rs_in_sec, st_cap_en, t10d_cap, t1d_cap, t1d_warn,
        th, total_raw, trap_mode, turn_mode, v5_enabled,
        v5_f14_left_col, v5_quick_tags_col, v5_sec_pinch, v5_sec_scores, v5_sec_tags,
        v5_strat_scores, v5_strat_tags, v6_clean_grades, v6_clean_scores, v6_new5_cap_val,
        v6_new5_capped_cnt, v6_new5_soft_cap, valid_bars, zg_flags_col,
    )
    (
        cov, dist, dna_meta_summary, generated_at_str, grades,
        out, p13_dist, pinch_dist, pos_dist, v6_badges_cfg,
        wave_dist,
    ) = _compose_finalize(
        action_tags, advisory_flags_col, asof, cap_counts, dim_order,
        dims_raw, dna_events_out, final_scores, grades_col, inner_raw,
        is_st_col, left_side_high_col, ml_df, n_dims_arr, ortho_grades,
        ortho_inner_scores, ortho_scores, out, pf_df, pf_meta,
        pos_tags, q_scores, reasons_col, risk_flags_col, v5_f14_left_col,
        v5_quick_tags_col, v5_sec_pinch, v5_sec_scores, v5_sec_tags, v5_strat_scores,
        v5_strat_tags, v6_cfg, v6_clean_grades, v6_clean_scores, zg_flags_col,
    )
    payload = _compose_build_payload(
        asof, cap_counts, cfg, cov, dist,
        dna_meta_summary, generated_at_str, grades, ml_meta, ortho_cfg,
        out, p13_dist, pf_meta, pinch_dist, pos_dist,
        th, trap_mode, v5_cfg, v5_enabled, v6_badges_cfg,
        v6_cfg, v6_enabled, v6_new5_cap_val, v6_new5_capped_cnt, wave_dist,
        zg_cfg,
    )
    if _paths.PROFILE != "production":
        payload["meta"]["sources"]["ywl_trend"] = payload["meta"]["sources"]["ywl_trend"].replace(
            "track_pool.db via track_data.get_panel(with_float_shares=True) + engine/common/indicators.py",
            "track_pool.db + app/lib/indicators.py",
        )
    return payload


from . import paths as _paths
_paths.register_module(sys.modules[__name__])
