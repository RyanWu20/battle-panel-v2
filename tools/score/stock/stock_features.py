# -*- coding: utf-8 -*-
"""个股单票严格因果特征主编排器与 v3-v6 向后兼容别名"""
from __future__ import annotations

import sys
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np

from .feat_base_hygiene import _v3_phase_01
from .feat_macd_p02 import _v3_phase_03
from .feat_v5_core import _v3_phase_02
from .feat_v6_badges import _v3_phase_04

def compute_single_stock_v3_features(
    o: np.ndarray,
    h: np.ndarray,
    l: np.ndarray,
    c: np.ndarray,
    v: np.ndarray,
    ywl_fn=None,
    fsh: Optional[np.ndarray] = None,
    c_raw: Optional[np.ndarray] = None,
    dates: Optional[Sequence[str]] = None,
    sec_pct_by_date: Optional[Dict[str, float]] = None,
    code6: str = "",
    p02_cool_days: int = 15,
    p02_s2_cool_days: int = 10,
    centipede_pstd_10cm: float = 2.0,
    centipede_pstd_20cm: float = 3.2,
    amt: Optional[np.ndarray] = None,
) -> Dict[str, Any]:
    """计算单只股票在末日 t 的全部严格因果 v3/v4/v5/v6 特征（完全向后兼容 5 参/6 参调用）。"""
    n = len(c)
    rec: Dict[str, Any] = {
        "valid_bars": n >= MIN_BARS,
        "above_ma20": False,
        "close": float(c[-1]) if n else np.nan,
        "st_t1": np.nan,
        "lt_t1": np.nan,
        "dim_ywl_trend": np.nan,
        "dim_ywl_bull_gated": np.nan,
        "bias_w": np.nan,
        "bias_atr_w": np.nan,
        "ret_5d": np.nan,
        "ret_10d": np.nan,
        "ret_20d": np.nan,
        "ret_60d": np.nan,
        "m2b_bias18": False,
        "m3a_highpos": False,
        "f4c_stall3d": False,
        "m4_ywl_pullback": False,
        "s1_near_resist": False,
        "s2_valid_breakout": False,
        "s3_breakout_pullback": False,
        "v1_unreclaimed": False,
        # v4 Z 哥严格因果排雷与弹性诊断特征
        "atr20_pct": np.nan,
        "amp20_pct": np.nan,
        "max1d_ret_20d": np.nan,
        "turn20_mean": np.nan,
        "is_dead_fish": False,
        "is_low_vol_trend": False,
        "centipede_score": 0,
        "is_centipede": False,
        "is_34_yin_trap": False,
        "is_34_yin_trap_3d": False,
        "is_s1_top_bear_3d": False,
        "is_s1_top_bear_5d": False,
        "turn_10d": np.nan,
        "turn_ok_38": True,
        "turn_yang3_30d": 0.0,
        "turn_yang3_ok": True,
        "llv60_ratio": np.nan,
        "not_doubled_60d": True,
        # v5 严格因果核心因子与场景锁特征
        "mcap_yi": np.nan,
        "mcap_tier": MCAP_TIER_SMALL,
        "f02_wave_stage": 0,
        "f02_wave_step": 0,
        "f02_wave_gain_pct": np.nan,
        "f04_break_quality": np.nan,
        "f05_overhang_turn": np.nan,
        "f06_ignite_dist_mid": np.nan,
        "f06_ignite_hold_open": -1,
        "f07_room_to_nh": np.nan,
        "f07_stop_sweet": False,
        "f09_breath_ratio": np.nan,
        "f10_down_clv_10d": np.nan,
        "f11_bear_exhaust": np.nan,
        "f14_macd_bot_div": False,
        "f15_macd_top_div_3d": False,
        "f16_dn_vol_dump": False,
        "f17_prev_is_breakout": False,
        "f17_34_yin_locked": False,
        "f17_34_yin_locked_3d": False,
        "f18_sec_beat_resilience": np.nan,
        "f18_sec_beat_days": 0,
        "f20_max_consec_30d": 0,
        "f20_big_yang_30d": 0,
        "f20_yaogu_ashar": False,
        "f20_mild_footprint": False,
        # v6 严格因果完美图形徽章与主力出货五式冷却锁特征
        "f03_er20": np.nan,
        "p02_s1_giant_yin": False,
        "p02_s2_subpeak_yin": False,
        "p02_s2_cool_10d": False,
        "p02_s3_step_down": False,
        "p02_s4_double_top_yin": False,
        "p02_s5_top_green_fat": False,
        "p02_days_since_s1": -1,
        "p02_s1_cool_20d": False,
        "p02_s1_cool_rem": 0,
        "p02_s1_trigger_date": "",
        "win_tag_meta": {},
        "p02_hard_red": False,
        "p03_has_down_keyk_20d": False,
        "p03_pit_rim_hold": False,
        "p04_smoothness": np.nan,
        "p05_b1_peak_shrink_doji": np.nan,
        "p05_shrink_ratio": np.nan,
        "p13_brick_pattern_type": 0,
        "p14_brick_health": np.nan,
        "p15_needle_slope_wash": np.nan,
    }
    if n < MIN_BARS:
        return rec
    (
        amp20_p, big_yang_idx, c_now, c_prev, f4c_ago,
        idx_a, is_20cm_stk, lo20, lt_now, ma20_v,
        ma20_v_prev, ma5_v, r1, st_now, turn_p,
        v_clean, v_eff, white, yellow,
    ) = _v3_phase_01(c, code6, fsh, h, l, n, o, rec, v, ywl_fn)
    (
        a12, a26, a9, dea, dif,
        e12, e26, hist, ll60_l_arr, ma20_tp_prev,
        nh_arr, nh_now, nl_arr, nl_now, turn_frac_arr,
        w_stage,
    ) = _v3_phase_02(
        amt, big_yang_idx, c, c_now, c_raw,
        fsh, h, idx_a, is_20cm_stk, l,
        lo20, lt_now, ma20_v, ma20_v_prev, ma5_v,
        n, o, r1, rec, st_now,
        turn_p, v_clean, v_eff, white, yellow,
    )
    (
        amp1, body_ret, by_pre, cool_20, f03_er20,
        h_lag2, hh20_arr_p02, hh60_h, is_dn_day, is_yang,
        is_yin, ma20_v_prev_v6, p02_cost_exit, p02_slope_accel, vr20_arr,
    ) = _v3_phase_03(
        a12, a26, a9, c, c_now,
        c_prev, code6, dates, dea, dif,
        e12, e26, f4c_ago, h, hist,
        is_20cm_stk, l, ll60_l_arr, ma20_v_prev, ma5_v,
        n, nh_arr, nh_now, nl_arr, nl_now,
        o, p02_cool_days, r1, rec, sec_pct_by_date,
        v_eff, w_stage, white, yellow,
    )
    _v3_phase_04(
        amp1, amp20_p, body_ret, by_pre, c,
        c_now, cool_20, f03_er20, h, h_lag2,
        hh20_arr_p02, hh60_h, is_20cm_stk, is_dn_day, is_yang,
        is_yin, l, lt_now, ma20_tp_prev, ma20_v_prev_v6,
        n, nh_now, nl_now, o, p02_cost_exit,
        p02_s2_cool_days, p02_slope_accel, r1, rec, st_now,
        turn_frac_arr, v, v_eff, vr20_arr, yellow,
    )
    return rec


compute_single_stock_v4_features = compute_single_stock_v3_features
compute_single_stock_v5_features = compute_single_stock_v3_features
compute_single_stock_v6_features = compute_single_stock_v3_features

from . import paths as _paths
_paths.register_module(sys.modules[__name__])
