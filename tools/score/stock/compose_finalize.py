# -*- coding: utf-8 -*-
"""compose 收尾与 JSON 契约组装阶段"""
from __future__ import annotations

import json
import sys
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np
import pandas as pd

def _compose_finalize(
    action_tags, advisory_flags_col, asof, cap_counts, dim_order,
    dims_raw, dna_events_out, final_scores, grades_col, inner_raw,
    is_st_col, left_side_high_col, ml_df, n_dims_arr, ortho_grades,
    ortho_inner_scores, ortho_scores, out, pf_df, pf_meta,
    pos_tags, q_scores, reasons_col, risk_flags_col, v5_f14_left_col,
    v5_quick_tags_col, v5_sec_pinch, v5_sec_scores, v5_sec_tags, v5_strat_scores,
    v5_strat_tags, v6_cfg, v6_clean_grades, v6_clean_scores, zg_flags_col,
):
    """收尾阶段：合并行字段为 DataFrame、计算排名/评级分布/覆盖率与元信息字典"""

    out["score"] = final_scores
    out["score_in_sector"] = np.round(inner_raw, 2)
    out["q_quality"] = q_scores
    out["grade"] = grades_col
    out["grade_reason"] = reasons_col
    out["pos_tag"] = pos_tags
    out["action_tag"] = action_tags
    out["risk_flags"] = risk_flags_col
    out["zg_flags"] = zg_flags_col
    out["bias_w"] = pd.to_numeric(pf_df["bias_w"], errors="coerce").round(2)
    out["atr20_pct"] = pd.to_numeric(pf_df["atr20_pct"], errors="coerce").round(2)
    out["centipede_score"] = pd.to_numeric(pf_df["centipede_score"], errors="coerce").fillna(0).astype(int)
    out["turn_10d"] = pd.to_numeric(pf_df["turn_10d"], errors="coerce").round(2)
    out["llv60_ratio"] = pd.to_numeric(pf_df["llv60_ratio"], errors="coerce").round(2)
    out["is_dead_fish"] = pf_df["is_dead_fish"].fillna(False).astype(bool)
    out["is_low_vol_trend"] = pf_df["is_low_vol_trend"].fillna(False).astype(bool) if "is_low_vol_trend" in pf_df.columns else False
    out["is_centipede"] = pf_df["is_centipede"].fillna(False).astype(bool)
    out["is_st"] = is_st_col
    # v5 只加不改名扩展字段
    out["wave_stage"] = pd.to_numeric(pf_df["f02_wave_stage"], errors="coerce").fillna(0).astype(int) if "f02_wave_stage" in pf_df.columns else 0
    out["mcap_tier"] = pd.to_numeric(pf_df["mcap_tier"], errors="coerce").fillna(0).astype(int) if "mcap_tier" in pf_df.columns else 0
    out["mcap_yi"] = pd.to_numeric(pf_df["mcap_yi"], errors="coerce").round(1) if "mcap_yi" in pf_df.columns else np.nan
    out["f17_yin34_locked_3d"] = pf_df["f17_34_yin_locked_3d"].fillna(False).astype(bool) if "f17_34_yin_locked_3d" in pf_df.columns else False
    out["f14_left_signal"] = v5_f14_left_col
    out["score_in_sector_v5"] = v5_sec_scores
    out["sector_pinch"] = v5_sec_pinch
    out["sector_tags"] = v5_sec_tags
    out["strat_scores"] = v5_strat_scores
    out["strat_tags"] = v5_strat_tags
    out["v5_quick_tags"] = v5_quick_tags_col
    # v6 只加不改名扩展字段（精纯池软封顶 + 出货五式冷却锁 + 6 项人眼图形徽章）
    out["score_clean_v6"] = v6_clean_scores
    out["grade_clean_v6"] = v6_clean_grades
    # ortho_v7 影子通道字段（只加不改名，绝不污染现网 score/grade/rank/strat_scores）
    out["dim_ywl_bull_gated"] = (
        pd.to_numeric(pf_df["dim_ywl_bull_gated"], errors="coerce").round(2)
        if "dim_ywl_bull_gated" in pf_df.columns
        else np.nan
    )
    out["dim_amv_cs_ols20_mcap"] = (
        pd.to_numeric(pf_df["dim_amv_cs_ols20_mcap"], errors="coerce").round(2)
        if "dim_amv_cs_ols20_mcap" in pf_df.columns
        else np.nan
    )
    out["dim_calm_v7_mcap"] = (
        pd.to_numeric(pf_df["dim_calm_v7_mcap"], errors="coerce").round(2)
        if "dim_calm_v7_mcap" in pf_df.columns
        else np.nan
    )
    out["score_ortho_v7_inner"] = ortho_inner_scores
    out["score_ortho_v7"] = ortho_scores
    out["grade_ortho_v7"] = ortho_grades
    out["p02_s1_cool_20d"] = pf_df["p02_s1_cool_20d"].fillna(False).astype(bool) if "p02_s1_cool_20d" in pf_df.columns else False
    out["p02_days_since_s1"] = pd.to_numeric(pf_df["p02_days_since_s1"], errors="coerce").fillna(-1).astype(int) if "p02_days_since_s1" in pf_df.columns else -1
    out["p02_s1_cool_rem"] = pd.to_numeric(pf_df["p02_s1_cool_rem"], errors="coerce").fillna(0).astype(int) if "p02_s1_cool_rem" in pf_df.columns else 0
    out["p02_s1_trigger_date"] = pf_df["p02_s1_trigger_date"].fillna("").astype(str) if "p02_s1_trigger_date" in pf_df.columns else ""
    out["win_tag_meta"] = (
        pd.Series([v if isinstance(v, dict) else {} for v in pf_df["win_tag_meta"]], index=pf_df.index)
        if "win_tag_meta" in pf_df.columns
        else pd.Series([{} for _ in range(len(out))], index=out.index)
    )
    out["p02_s2_subpeak_yin"] = pf_df["p02_s2_subpeak_yin"].fillna(False).astype(bool) if "p02_s2_subpeak_yin" in pf_df.columns else False
    out["p02_s2_cool_10d"] = pf_df["p02_s2_cool_10d"].fillna(False).astype(bool) if "p02_s2_cool_10d" in pf_df.columns else False
    out["p02_s3_step_down"] = pf_df["p02_s3_step_down"].fillna(False).astype(bool) if "p02_s3_step_down" in pf_df.columns else False
    out["p02_s4_double_top_yin"] = pf_df["p02_s4_double_top_yin"].fillna(False).astype(bool) if "p02_s4_double_top_yin" in pf_df.columns else False
    out["p02_s5_top_green_fat"] = pf_df["p02_s5_top_green_fat"].fillna(False).astype(bool) if "p02_s5_top_green_fat" in pf_df.columns else False
    out["p02_hard_red"] = pf_df["p02_hard_red"].fillna(False).astype(bool) if "p02_hard_red" in pf_df.columns else False
    out["p03_has_down_keyk_20d"] = pf_df["p03_has_down_keyk_20d"].fillna(False).astype(bool) if "p03_has_down_keyk_20d" in pf_df.columns else False
    out["p03_pit_rim_hold"] = pf_df["p03_pit_rim_hold"].fillna(False).astype(bool) if "p03_pit_rim_hold" in pf_df.columns else False
    out["p04_smoothness"] = pd.to_numeric(pf_df["p04_smoothness"], errors="coerce").round(1) if "p04_smoothness" in pf_df.columns else np.nan
    out["p05_b1_peak_shrink_doji"] = pd.to_numeric(pf_df["p05_b1_peak_shrink_doji"], errors="coerce").round(1) if "p05_b1_peak_shrink_doji" in pf_df.columns else np.nan
    out["p05_shrink_ratio"] = pd.to_numeric(pf_df["p05_shrink_ratio"], errors="coerce").round(3) if "p05_shrink_ratio" in pf_df.columns else np.nan
    out["p13_brick_pattern_type"] = pd.to_numeric(pf_df["p13_brick_pattern_type"], errors="coerce").fillna(0).astype(int) if "p13_brick_pattern_type" in pf_df.columns else 0
    out["p14_brick_health"] = pd.to_numeric(pf_df["p14_brick_health"], errors="coerce").round(1) if "p14_brick_health" in pf_df.columns else np.nan
    out["p15_needle_slope_wash"] = pd.to_numeric(pf_df["p15_needle_slope_wash"], errors="coerce").round(1) if "p15_needle_slope_wash" in pf_df.columns else np.nan
    # Stock-DNA R3 附加只读列（绝不改动 score / grade / rank / score_clean_v6 / score_in_sector_v5 / pos_tag / action_tag）
    out["dna_r3_tox"] = pd.to_numeric(pf_df["dna_r3_tox"], errors="coerce").round(4) if "dna_r3_tox" in pf_df.columns else np.nan
    out["dna_r1_pct"] = pd.to_numeric(pf_df["dna_r1_pct"], errors="coerce").round(4) if "dna_r1_pct" in pf_df.columns else np.nan
    out["dna_r2_pct"] = pd.to_numeric(pf_df["dna_r2_pct"], errors="coerce").round(4) if "dna_r2_pct" in pf_df.columns else np.nan
    out["dna_r3_score"] = pd.to_numeric(pf_df["dna_r3_score"], errors="coerce").round(1) if "dna_r3_score" in pf_df.columns else np.nan
    out["dna_badge"] = pf_df["dna_badge"].fillna("").astype(str) if "dna_badge" in pf_df.columns else ""
    out["sec_vol_pct"] = pd.to_numeric(pf_df["sec_vol_pct"], errors="coerce").round(4) if "sec_vol_pct" in pf_df.columns else np.nan
    out["sec_vol_badge"] = pf_df["sec_vol_badge"].fillna("").astype(str) if "sec_vol_badge" in pf_df.columns else ""
    out["dna_idio_akill_120"] = pd.to_numeric(pf_df["dna_idio_akill_120"], errors="coerce").fillna(0).astype(int) if "dna_idio_akill_120" in pf_df.columns else 0
    out["dna_victim_akill_120"] = pd.to_numeric(pf_df["dna_victim_akill_120"], errors="coerce").fillna(0).astype(int) if "dna_victim_akill_120" in pf_df.columns else 0
    out["dna_idio_fbrk_250"] = pd.to_numeric(pf_df["dna_idio_fbrk_250"], errors="coerce").fillna(0).astype(int) if "dna_idio_fbrk_250" in pf_df.columns else 0
    out["dna_drift_alarm"] = pf_df["dna_drift_alarm"].fillna(False).astype(bool) if "dna_drift_alarm" in pf_df.columns else False
    out["dna_ver"] = pf_df["dna_ver"].fillna("r3_v1").astype(str) if "dna_ver" in pf_df.columns else "r3_v1"
    for k in dim_order:
        out["dim_" + k] = dims_raw[k].round(2)
    out["mainline_grade"] = ml_df["mainline_grade"]
    out["mainline_state"] = ml_df["mainline_state"]
    out["mainline_label"] = ml_df["mainline_label"]
    out["best_ml_code"] = ml_df["best_ml_code"]
    out["stock_role"] = ml_df["role_label"]
    out["n_dims"] = n_dims_arr
    # v6.1 2026-12-15 只加不改名扩展字段（250日压制/CYQ/顶底互换/A股红线/v3概念明细）
    out["close_raw"] = pd.to_numeric(pf_df["close_raw"], errors="coerce").round(3) if "close_raw" in pf_df.columns else np.nan
    out["amt_5d_wan"] = pd.to_numeric(pf_df["amt_5d_wan"], errors="coerce").round(1) if "amt_5d_wan" in pf_df.columns else np.nan
    out["is_limit_down"] = pf_df["is_limit_down"].fillna(False).astype(bool) if "is_limit_down" in pf_df.columns else False
    out["above_lt"] = (
        (pd.to_numeric(pf_df["close"], errors="coerce") >= pd.to_numeric(pf_df["lt_t1"], errors="coerce"))
        .fillna(False).astype(bool)
    )
    out["cyq_winner"] = pd.to_numeric(pf_df["cyq_winner"], errors="coerce").round(4) if "cyq_winner" in pf_df.columns else np.nan
    out["cyq_poc"] = pd.to_numeric(pf_df["cyq_poc"], errors="coerce").round(2) if "cyq_poc" in pf_df.columns else np.nan
    out["cyq_overhang_15"] = pd.to_numeric(pf_df["cyq_overhang_15"], errors="coerce").round(4) if "cyq_overhang_15" in pf_df.columns else np.nan
    out["sr250_d_overhead"] = pd.to_numeric(pf_df["sr250_d_overhead"], errors="coerce").round(4) if "sr250_d_overhead" in pf_df.columns else np.nan
    out["sr250_overhead_src"] = pf_df["sr250_overhead_src"].fillna("").astype(str) if "sr250_overhead_src" in pf_df.columns else ""
    out["support_flip_hold"] = pf_df["support_flip_hold"].fillna(False).astype(bool) if "support_flip_hold" in pf_df.columns else False
    out["flipped_support"] = pd.to_numeric(pf_df["flipped_support"], errors="coerce").round(2) if "flipped_support" in pf_df.columns else np.nan
    out["f07_stop_sweet_v61"] = pf_df["f07_stop_sweet_v61"].fillna(False).astype(bool) if "f07_stop_sweet_v61" in pf_df.columns else False
    out["f04_break_qual_v61"] = pf_df["f04_break_qual_v61"].fillna(False).astype(bool) if "f04_break_qual_v61" in pf_df.columns else False
    out["broken_primary"] = ml_df["broken_primary"].astype(bool) if "broken_primary" in ml_df.columns else False
    out["broken_concept_soft"] = ml_df["broken_concept_soft"].astype(bool) if "broken_concept_soft" in ml_df.columns else False
    out["broken_c_names"] = ml_df["broken_c_names"] if "broken_c_names" in ml_df.columns else [[] for _ in range(len(out))]
    out["mainline_ver"] = ml_df["mainline_ver"].astype(str) if "mainline_ver" in ml_df.columns else "v3"
    out["left_side_high_score"] = left_side_high_col
    out["advisory_flags"] = advisory_flags_col
    out["is_centipede_habit"] = pf_df["is_centipede_habit"].fillna(False).astype(bool) if "is_centipede_habit" in pf_df.columns else False
    out["centipede_label"] = pf_df["centipede_label"].fillna("").astype(str) if "centipede_label" in pf_df.columns else ""
    out["dist_cool_20d"] = pf_df["dist_cool_20d"].fillna(False).astype(bool) if "dist_cool_20d" in pf_df.columns else False
    out["rev_cannon_cool_30d"] = pf_df["rev_cannon_cool_30d"].fillna(False).astype(bool) if "rev_cannon_cool_30d" in pf_df.columns else False
    out["turn_regime"] = pf_df["turn_regime"].fillna("").astype(str) if "turn_regime" in pf_df.columns else ""
    out["turn_regime_label"] = pf_df["turn_regime_label"].fillna("").astype(str) if "turn_regime_label" in pf_df.columns else ""
    out["overhead_v20"] = pd.to_numeric(pf_df["overhead_v20"], errors="coerce").round(3) if "overhead_v20" in pf_df.columns else np.nan
    out["overhead_high"] = pf_df["overhead_high"].fillna(False).astype(bool) if "overhead_high" in pf_df.columns else False
    out = out.reset_index()

    scored = out[out["score"].notna()].copy()
    # 2026-12-15 复合单调排名：(等级序 S>A>B>C>D, 综合分, 内生分) 打破同分扎堆并杜绝等级倒挂
    _g_ord_map = {"S": 4, "A": 3, "B": 2, "C": 1, "D": 0}
    scored["_g_ord"] = scored["grade"].map(_g_ord_map).fillna(-1).astype(int)
    scored["_in_sc"] = pd.to_numeric(scored["score_in_sector"], errors="coerce").fillna(-1.0)
    scored = scored.sort_values(
        ["_g_ord", "score", "_in_sc", "code6"],
        ascending=[False, False, False, True],
    )
    scored["rank"] = np.arange(1, len(scored) + 1, dtype=int)
    inner_rank = scored["score_in_sector"].groupby(scored["sector_code"]).rank(ascending=False, method="min")
    scored["rank_in_sector"] = inner_rank.where(scored["score_in_sector"].notna()).astype("Int64")
    inner_rank_v5 = scored["score_in_sector_v5"].groupby(scored["sector_code"]).rank(ascending=False, method="min")
    scored["rank_in_sector_v5"] = inner_rank_v5.where(scored["score_in_sector_v5"].notna()).astype("Int64")
    out = out.merge(scored[["code6", "rank", "rank_in_sector", "rank_in_sector_v5"]], on="code6", how="left")
    out = out.sort_values(
        ["rank", "score_in_sector", "code6"],
        ascending=[True, False, True],
        na_position="last",
    ).reset_index(drop=True)

    cov = {
        "universe": int(len(out)),
        "scored": int(out["score"].notna().sum()),
        "dims": {k: int(out["dim_" + k].notna().sum()) for k in dim_order},
        "caps": cap_counts,
        "action_tags": int((out["action_tag"] != "").sum()),
        "reweight": {
            "mode": "neutral_fill_50",
            "stocks_with_missing_dim": int((out["n_dims"] < len(dim_order)).sum()),
            "by_n_dims": {str(k): int(v) for k, v in out["n_dims"].value_counts().sort_index().items()},
            "missing_dim_counts": {k: int(out["dim_" + k].isna().sum()) for k in dim_order},
        },
    }
    dist: Dict[str, float] = {}
    s_ser = out["score"].dropna()
    if len(s_ser):
        for q in (10, 25, 50, 75, 90):
            dist["p%d" % q] = round(float(np.percentile(s_ser, q)), 2)
        dist["min"] = round(float(s_ser.min()), 2)
        dist["max"] = round(float(s_ser.max()), 2)
        dist["mean"] = round(float(s_ser.mean()), 2)
    grades = {k: int(v) for k, v in out["grade"].value_counts().items()} if out["grade"].notna().any() else {}
    pos_dist = {k: int(v) for k, v in out["pos_tag"].value_counts().items() if k}

    pinch_dist = {k: int(v) for k, v in out["sector_pinch"].value_counts().items() if k}
    wave_dist = {str(k): int(v) for k, v in out["wave_stage"].value_counts().sort_index().items()}
    v6_badges_cfg = v6_cfg.get("badges") or DEFAULT_CONFIG["v6"]["badges"]
    p13_dist = {str(k): int(v) for k, v in out["p13_brick_pattern_type"].value_counts().sort_index().items() if int(k) > 0}
    generated_at_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    dna_payload = pf_meta.get("dna_payload") or {}
    dna_ver = str(dna_payload.get("ver") or "r3_v1")
    dna_events = dna_payload.get("events") or {}
    dna_mkt_ctx = dna_payload.get("mkt_ctx") or {
        "dates": [],
        "mkt_ret1": [],
        "mkt_ret5": [],
        "mkt_gb": [],
        "mkt_fade_share": [],
        "mkt_fy_share": [],
    }
    dna_tox_s = out["dna_r3_tox"].fillna(-1.0)
    dna_meta_summary = {
        "ver": dna_ver,
        "n_valid": int(out["dna_r3_tox"].notna().sum()),
        "high_risk_ge90": int((dna_tox_s >= 0.90).sum()),
        "warn_80_90": int(((dna_tox_s >= 0.80) & (dna_tox_s < 0.90)).sum()),
        "high_vol_sec_ge80": int((out["sec_vol_pct"].fillna(-1.0) >= 0.80).sum()),
        "drift_alarm_count": int(out["dna_drift_alarm"].sum()),
        "events_stocks": int(len(dna_events)),
    }
    if dna_events_out is not None:
        dna_events_out.clear()
        dna_events_out.update({
            "meta": {
                "asof": asof,
                "generated_at": generated_at_str,
                "ver": dna_ver,
                "n_stocks": int(len(out)),
            },
            "mkt_ctx": dna_mkt_ctx,
            "events": dna_events,
        })
    return (
        cov, dist, dna_meta_summary, generated_at_str, grades,
        out, p13_dist, pinch_dist, pos_dist, v6_badges_cfg,
        wave_dist,
    )


def _compose_build_payload(
    asof, cap_counts, cfg, cov, dist,
    dna_meta_summary, generated_at_str, grades, ml_meta, ortho_cfg,
    out, p13_dist, pf_meta, pinch_dist, pos_dist,
    th, trap_mode, v5_cfg, v5_enabled, v6_badges_cfg,
    v6_cfg, v6_enabled, v6_new5_cap_val, v6_new5_capped_cnt, wave_dist,
    zg_cfg,
):
    """产物组装阶段：按唯一 JSON 契约返回 meta 与 rows 负载"""

    return {
        "meta": {
            "version": int(cfg.get("version", 6)),
            "profile": str(cfg.get("profile", "strict")),
            "generated_at": generated_at_str,
            "asof": asof,
            "caliber": (
                "v6板块P02排雷+精纯池软封顶+6项完美图形徽章：继承v5四维正交底座与6战法骨架（P02不进is_ox、不动旧5战法排位）；"
                "板块核心分叠加P02 S1 20日冷却锁与双头巨量阴(扣20封顶<=44.9)；精纯池默认对P02软封顶64.9(不硬拦)；"
                "350日预拉精确现算P03/P04/P05/P13/P14/P15大白话徽章"
            ),
            "weights": cfg["weights"],
            "grade_cutoffs": [th["S"], th["A"], th["B"], th["C"]],
            "grade_labels": cfg.get("grade_labels") or ["S", "A", "B", "C", "D"],
            "coverage": cov,
            "distribution": dist,
            "grades": grades,
            "pos_tags": pos_dist,
            "v5": {
                "enabled": v5_enabled,
                "spec_version": str(v5_cfg.get("spec_version", "v5.0-frozen-IS-rev2")),
                "new5_clean_use_base_only": bool(v5_cfg.get("new5_clean_use_base_only", True)),
                "trap_mode": trap_mode,
                "f17_locked_3d": int(cap_counts["yin34_3d"]),
                "yin34_broad_3d": int(cap_counts["yin34_broad_3d"]),
                "f14_left_count": int(out["f14_left_signal"].sum()),
                "sector_pinch_counts": pinch_dist,
                "wave_stage_counts": wave_dist,
            },
            "v6": {
                "enabled": v6_enabled,
                "spec_version": str(v6_cfg.get("spec_version", "v6.0-frozen-IS-p2")),
                "kline_lookback_days": int(v6_cfg.get("kline_lookback_days", KLINE_LOOKBACK_DAYS)),
                "sector_p02_enabled": bool(v6_cfg.get("sector_p02_enabled", True)),
                "old5_p02_soft_cap_enabled": bool(v6_cfg.get("old5_p02_soft_cap_enabled", False)),
                "new5_p02_soft_cap_enabled": bool(v6_cfg.get("new5_p02_soft_cap_enabled", True)),
                "new5_p02_soft_cap": v6_new5_cap_val,
                "p14_in_score": bool(v6_cfg.get("p14_in_score", False)),
                "p16_in_sector_core": bool(v6_cfg.get("p16_in_sector_core", False)),
                "p02_s1_cool_20d_count": int(out["p02_s1_cool_20d"].sum()),
                "p02_s2_cool_10d_count": int(out["p02_s2_cool_10d"].sum()),
                "p02_s3_count": int(out["p02_s3_step_down"].sum()),
                "p02_s4_count": int(out["p02_s4_double_top_yin"].sum()),
                "p02_hard_red_count": int(out["p02_hard_red"].sum()),
                "p02_s5_count": int(out["p02_s5_top_green_fat"].sum()),
                "new5_soft_capped_count": int(v6_new5_capped_cnt),
                "p03_pit_hold_count": int(out["p03_pit_rim_hold"].sum()),
                "p03_down_keyk_count": int(out["p03_has_down_keyk_20d"].sum()),
                "p04_smooth_ge65_count": int((out["p04_smoothness"].fillna(-1.0) >= float(v6_badges_cfg.get("p04_min", 65.0))).sum()),
                "p05_doji_ge70_count": int((out["p05_b1_peak_shrink_doji"].fillna(-1.0) >= float(v6_badges_cfg.get("p05_min", 70.0))).sum()),
                "p13_type_counts": p13_dist,
                "p14_health_ge70_count": int((out["p14_brick_health"].fillna(-1.0) >= 70.0).sum()),
                "p14_health_ge80_count": int((out["p14_brick_health"].fillna(-1.0) >= float(v6_badges_cfg.get("p14_min", 80.0))).sum()),
                "p15_needle_ge65_count": int((out["p15_needle_slope_wash"].fillna(-1.0) >= float(v6_badges_cfg.get("p15_min", 65.0))).sum()),
                "centipede_pstd_10cm": float(zg_cfg.get("centipede_pstd_10cm", 2.0)),
                "centipede_pstd_20cm": float(zg_cfg.get("centipede_pstd_20cm", 3.2)),
                "ortho_v7": {
                    "enabled": bool(ortho_cfg.get("enabled", True)),
                    "shadow_only": bool(ortho_cfg.get("shadow_only", True)),
                    "spec_version": str(ortho_cfg.get("spec_version", "ortho-v7-mcap-k1-20-40-40")),
                    "n_scored": int(out["score_ortho_v7"].notna().sum()),
                    "n_amv_cs_ols20_mcap": int(pf_meta.get("n_amv_cs_ols20_mcap", 0)),
                    "grades": (
                        {k: int(v) for k, v in out["grade_ortho_v7"].value_counts().items()}
                        if out["grade_ortho_v7"].notna().any()
                        else {}
                    ),
                },
            },
            "dna": dna_meta_summary,
            "sources": {
                "mainline": "%s（asof=%s，大盘AMV=%s）"
                            % (
                                "data/panel/amv_mainline_v3_latest.json" if str(ml_meta.get("ver") or "v3") == "v3" else "data/panel/amv_mainline_latest.json",
                                ml_meta.get("asof"),
                                ml_meta.get("amv_regime"),
                            ),
                "ywl_trend": "track_pool.db via track_data.get_panel(with_float_shares=True) + engine/common/indicators.py::yellow_white_lines（K线至 %s）"
                             % pf_meta.get("kline_last"),
                "amv_health": "amv_board.db::stock_amv（IS冻结OLS去偏残差，覆盖 %d 只；stock_flow 0%% 影子期）"
                              % pf_meta.get("n_amv_health", 0),
            },
        },
        "rows": json.loads(out.to_json(orient="records", force_ascii=False)),
    }

from . import paths as _paths
_paths.register_module(sys.modules[__name__])
