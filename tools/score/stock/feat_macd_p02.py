# -*- coding: utf-8 -*-
"""特征阶段三：MACD背离/F16/F17_C1/F18抗跌/F20脚印与P02 S1前置"""
from __future__ import annotations

import sys
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np

from .primitives import _rolling_max_1d, _rolling_min_1d

def _v3_phase_03(
    a12, a26, a9, c, c_now,
    c_prev, code6, dates, dea, dif,
    e12, e26, f4c_ago, h, hist,
    is_20cm_stk, l, ll60_l_arr, ma20_v_prev, ma5_v,
    n, nh_arr, nh_now, nl_arr, nl_now,
    o, p02_cool_days, r1, rec, sec_pct_by_date,
    v_eff, w_stage, white, yellow,
):
    """特征子阶段 3（原 L1892-2190 原序切分，语句逐字保留）。"""
    for k in range(1, n):
        ck = float(c[k])
        e12 = a12 * ck + (1.0 - a12) * e12
        e26 = a26 * ck + (1.0 - a26) * e26
        dk = e12 - e26
        dea = a9 * dk + (1.0 - a9) * dea
        dif[k] = dk
        hist[k] = 2.0 * (dk - dea)

    # F14 N 型新低 + MACD 底背离（严格因果段状态机 + 左侧场景锁：必须非右侧多头波段且 DIF < 0）
    if n >= 35 and w_stage == 0 and dif[-1] < 0.0 and np.isfinite(nl_now) and nl_now > 0 and (not np.isfinite(nh_now) or c_now < nh_now):
        prev_nl_v = np.nan
        prev_seg_min_dif = np.nan
        prev_seg_garea = 0.0
        cur_seg_min_dif = np.nan
        cur_seg_garea = 0.0
        for k in range(1, n):
            nlk = nl_arr[k]
            dk = dif[k]
            hk = hist[k]
            hp = hist[k - 1]
            nl_chg = np.isfinite(nlk) and (not np.isfinite(prev_nl_v) or abs(nlk - prev_nl_v) > nlk * 0.002)
            if nl_chg:
                if np.isfinite(cur_seg_min_dif):
                    prev_seg_min_dif = cur_seg_min_dif
                    prev_seg_garea = cur_seg_garea
                prev_nl_v = nlk
                cur_seg_min_dif = dk
                cur_seg_garea = max(-hk, 0.0)
            elif hk < 0.0 and hp >= 0.0:
                if np.isfinite(cur_seg_min_dif) and cur_seg_garea > 0.0:
                    prev_seg_min_dif = cur_seg_min_dif
                    prev_seg_garea = cur_seg_garea
                cur_seg_min_dif = dk
                cur_seg_garea = -hk
            elif hk < 0.0:
                cur_seg_min_dif = min(cur_seg_min_dif, dk) if np.isfinite(cur_seg_min_dif) else dk
                cur_seg_garea += -hk
        low4 = float(np.min(l[-4:]))
        dif_div = (
            np.isfinite(prev_seg_min_dif)
            and np.isfinite(cur_seg_min_dif)
            and (prev_seg_min_dif < -0.005 * c_now)
            and (cur_seg_min_dif > prev_seg_min_dif * 0.85)
        )
        area_div = (prev_seg_garea > 1e-6) and (cur_seg_garea > 0.0) and (cur_seg_garea < prev_seg_garea * 0.70)
        turn_up = ((hist[-1] > hist[-2]) or (dif[-1] > dif[-2])) and (c_now >= float(o[-1]))
        f14_liq_ok = (not np.isfinite(rec.get("amt_5d_wan", np.nan))) or (float(rec["amt_5d_wan"]) >= 3000.0)
        f14_px_ok = (not np.isfinite(rec.get("close_raw", np.nan))) or (float(rec["close_raw"]) >= 2.0)
        rec["f14_macd_bot_div"] = bool((low4 <= nl_now * 1.02) and (dif_div or area_div) and turn_up and f14_liq_ok and f14_px_ok)

    # F15 右肩/冲刺新高 + MACD 顶背离（近 3 日）
    top_div_3d = False
    for k in range(max(61, n - 3), n):
        lp_c = float(np.max(c[max(0, k - 59) : k - 4]))
        lp_dif = float(np.max(dif[max(0, k - 59) : k - 4]))
        hh60_p = float(np.max(h[max(0, k - 60) : k]))
        r60_k = (c[k] / c[k - 60] - 1.0) * 100.0 if c[k - 60] > 0 else 0.0
        nhk = nh_arr[k]
        nh_ok = np.isfinite(nhk) and nhk > 0 and c[k] >= nhk * 0.98
        cond_td = (
            lp_dif > 0.0
            and h[k] >= lp_c * 0.98
            and (nh_ok or h[k] >= hh60_p * 0.99)
            and r60_k >= 15.0
            and dif[k] < lp_dif * 0.85
            and hist[k] < hist[k - 1]
            and ((np.isfinite(ma20_v_prev[k]) and ma5_v[k] < ma20_v_prev[k] * 0.95) or (np.isfinite(v_eff[k]) and v_eff[k] < ma5_v[k]))
        )
        if cond_td:
            top_div_3d = True
            break
    rec["f15_macd_top_div_3d"] = bool(top_div_3d)

    # 7.12 F16 左侧下跌放量砸盘
    if n >= 6 and c[-6] > 0 and np.isfinite(ma20_v_prev[-1]) and ma20_v_prev[-1] > 0:
        r5_v = (c_now / float(c[-6]) - 1.0) * 100.0
        rec["f16_dn_vol_dump"] = bool(r5_v <= -5.0 and c_now < float(o[-1]) and np.isfinite(v_eff[-1]) and v_eff[-1] >= 1.5 * ma20_v_prev[-1])

    # 7.13 F17_C1 60日高点突破口 3/4 阴量假突破（2026-12-19 C1：前日阳线门控 20cm 4.5%/10cm 3.0%，突破基准=60日收盘箱体上沿首次越过）
    locked_3d = False
    f17_ago = -1
    py3_thr = 4.5 if is_20cm_stk else 3.0
    for k in range(max(2, n - 3), n):
        py3 = np.isfinite(r1[k - 1]) and (r1[k - 1] >= py3_thr) and (c[k - 1] > o[k - 1])
        prev_brk = False
        if py3 and k >= 21:
            hh60_prev = float(np.max(c[max(0, k - 61) : k - 1]))
            prev_brk = bool(c[k - 2] <= hh60_prev and c[k - 1] > hh60_prev)
        lk_k = prev_brk and (c[k] < o[k]) and np.isfinite(v_eff[k]) and np.isfinite(v_eff[k - 1]) and (v_eff[k] > 0.75 * v_eff[k - 1])
        if k == n - 1:
            rec["f17_prev_is_breakout"] = bool(prev_brk)
            rec["f17_34_yin_locked"] = bool(lk_k)
        if lk_k and (k == n - 1 or c_now < max(float(o[k]), float(c[k]))):
            locked_3d = True
            f17_ago = (n - 1) - k
    rec["f17_34_yin_locked_3d"] = bool(locked_3d)

    # 7.14 F18 板块挨打日抗跌先手（近 20 日，无挨打日严格保持 NaN）
    if dates is not None and sec_pct_by_date:
        beat_ex: List[float] = []
        for k in range(max(1, n - 20), n):
            d_raw = str(dates[k])
            d_iso = f"{d_raw[:4]}-{d_raw[4:6]}-{d_raw[6:8]}" if len(d_raw) == 8 else d_raw
            spct = sec_pct_by_date.get(d_iso)
            if spct is not None and spct <= -1.5 and np.isfinite(r1[k]):
                ex = float(r1[k] - spct)
                if (c[k] < o[k]) and (r1[k] <= -3.0) and np.isfinite(ma20_v_prev[k]) and np.isfinite(v_eff[k]) and (v_eff[k] >= 1.8 * ma20_v_prev[k]):
                    ex = min(ex, -3.0)
                beat_ex.append(ex)
        if beat_ex:
            rec["f18_sec_beat_resilience"] = float(np.mean(beat_ex))
            rec["f18_sec_beat_days"] = len(beat_ex)

    # 7.15 F20 温和资金脚印 vs 连板妖股 A 杀红灯（近 30 日）
    zt_thr = 19.5 if str(code6).startswith(("30", "68")) else 9.5
    consec = 0
    max_consec30 = 0
    big_yang30 = 0
    for k in range(max(0, n - 30), n):
        is_zt_k = np.isfinite(r1[k]) and (r1[k] >= zt_thr)
        if is_zt_k:
            consec += 1
            if consec > max_consec30:
                max_consec30 = consec
        else:
            consec = 0
        if is_zt_k or (np.isfinite(r1[k]) and r1[k] >= 7.0 and c[k] > o[k]):
            big_yang30 += 1
    rec["f20_max_consec_30d"] = int(max_consec30)
    rec["f20_big_yang_30d"] = int(big_yang30)
    hh20_h = float(np.max(h[-20:]))
    r20_v = rec["ret_20d"]
    r60_v = rec["ret_60d"]
    t10_v = rec["turn_10d"]
    rec["f20_yaogu_ashar"] = bool(
        (max_consec30 >= 3)
        or (np.isfinite(r20_v) and r20_v >= 60.0 and np.isfinite(t10_v) and t10_v >= 60.0)
        or (np.isfinite(r60_v) and r60_v >= 60.0 and hh20_h > 0 and c_now < hh20_h * 0.85)
    )
    rec["f20_mild_footprint"] = bool(
        (1 <= big_yang30 <= 3) and (max_consec30 <= 2) and np.isfinite(r20_v) and (r20_v < 45.0)
    )

    # 8) v6 严格因果完美图形徽章与主力出货五式冷却锁（P02/P03/P04/P05/P13/P14/P15，零近似对齐回测）
    ma20_v_prev_v6 = ma20_v_prev.copy()
    if n >= 5:
        ma20_v_prev_v6[:5] = np.nan
    else:
        ma20_v_prev_v6[:] = np.nan
    max20_v_arr = _rolling_max_1d(v_eff, 20)
    max20_v_prev = np.empty(n, dtype=np.float64)
    max20_v_prev[0] = np.nan
    max20_v_prev[1:] = max20_v_arr[:-1]

    body_ret = np.where((o > 0.0) & np.isfinite(o) & np.isfinite(c), (c / o - 1.0) * 100.0, np.nan)
    amp1 = np.where(np.isfinite(c_prev) & (c_prev > 0.0) & np.isfinite(h) & np.isfinite(l), (h - l) / c_prev * 100.0, np.nan)
    gap_open = np.where(np.isfinite(c_prev) & (c_prev > 0.0) & np.isfinite(o), (o / c_prev - 1.0) * 100.0, np.nan)

    c_lag20 = np.full(n, np.nan, dtype=np.float64)
    if n > 20:
        c_lag20[20:] = c[:-20]
    c_lag60 = np.full(n, np.nan, dtype=np.float64)
    if n > 60:
        c_lag60[60:] = c[:-60]
    ret20_arr = np.where(np.isfinite(c_lag20) & (c_lag20 > 0.0), (c / c_lag20 - 1.0) * 100.0, np.nan)
    ret60_arr = np.where(np.isfinite(c_lag60) & (c_lag60 > 0.0), (c / c_lag60 - 1.0) * 100.0, np.nan)

    hh60_h = _rolling_max_1d(h, 60)
    span60 = hh60_h - ll60_l_arr
    pos60_arr = np.full(n, np.nan, dtype=np.float64)
    np.divide(c - ll60_l_arr, span60, out=pos60_arr, where=np.isfinite(span60) & (span60 > 1e-9))
    is_yin = np.isfinite(c) & np.isfinite(o) & (c < o)
    is_yang = np.isfinite(c) & np.isfinite(o) & (c > o)
    is_dn_day = is_yin | (np.isfinite(r1) & (r1 < 0.0))

    # F03 ER20（末日严格因果，供 P04 与 P15 复用）
    f03_er20 = np.nan
    if n >= 21 and np.isfinite(c[-21]):
        abs_dc20 = np.abs(c[-20:] - c[-21:-1])
        if np.sum(np.isfinite(abs_dc20)) >= 15:
            s_abs = float(np.nansum(abs_dc20))
            if s_abs > 1e-12:
                f03_er20 = float(abs(c_now - float(c[-21])) / s_abs)
    rec["f03_er20"] = f03_er20

    # 8.1 P02 主力出货五式（v6.1 严格 PIT 实证升级：共同前置=脱离成本区 + 加速斜率变陡；S1 15日冷、S2 10日冷、S3 仅黄警、S4 硬红、S5 橙警）
    ll120_l_arr = _rolling_min_1d(l, 120)
    hh250_h_arr = _rolling_max_1d(h, 250)
    ll250_l_arr = _rolling_min_1d(l, 250)
    span250 = hh250_h_arr - ll250_l_arr
    pos250_arr = np.full(n, np.nan, dtype=np.float64)
    np.divide(c - ll250_l_arr, span250, out=pos250_arr, where=np.isfinite(span250) & (span250 > 1e-9))
    if n < 120:
        pos250_arr = np.where(np.isfinite(pos250_arr), pos250_arr, pos60_arr)
    gain_ll60 = np.where(np.isfinite(ll60_l_arr) & (ll60_l_arr > 0.0), (h / ll60_l_arr - 1.0) * 100.0, np.nan)
    gain_ll120 = np.where(np.isfinite(ll120_l_arr) & (ll120_l_arr > 0.0), (h / ll120_l_arr - 1.0) * 100.0, np.nan)

    # 严格 t-1 触发前状态（斜率变陡与偏离均线）
    c_l1_p = np.r_[np.nan, c[:-1]]
    yl_l1_p = np.r_[np.nan, yellow[:-1]]
    wl_l1_p = np.r_[np.nan, white[:-1]]
    by_pre = np.where(np.isfinite(yl_l1_p) & (yl_l1_p > 0.0), (c_l1_p / yl_l1_p - 1.0) * 100.0, np.nan)
    bw_pre = np.where(np.isfinite(wl_l1_p) & (wl_l1_p > 0.0), (c_l1_p / wl_l1_p - 1.0) * 100.0, np.nan)
    c_l11_p = np.full(n, np.nan, dtype=np.float64)
    c_l31_p = np.full(n, np.nan, dtype=np.float64)
    if n > 11:
        c_l11_p[11:] = c[:-11]
    if n > 31:
        c_l31_p[31:] = c[:-31]
    ret10_pre = np.where(np.isfinite(c_l11_p) & (c_l11_p > 0.0), (c_l1_p / c_l11_p - 1.0) * 100.0, np.nan)
    ret20_prior = np.where(np.isfinite(c_l31_p) & (c_l31_p > 0.0), (c_l11_p / c_l31_p - 1.0) * 100.0, np.nan)
    slope_diff = ret10_pre - 1.5 * np.maximum(ret20_prior * 0.5, 0.0)
    is_zt_arr = np.isfinite(r1) & (r1 >= (19.5 if is_20cm_stk else 9.5))
    zt2_consec = np.r_[False, is_zt_arr[1:] & is_zt_arr[:-1]]
    had_consec_zt15 = _rolling_max_1d(zt2_consec.astype(np.float64), 15) > 0.5

    p02_cost_exit = (
        np.isfinite(pos250_arr) & (pos250_arr >= 0.45)
        & (
            (np.isfinite(gain_ll60) & (gain_ll60 >= (45.0 if is_20cm_stk else 35.0)))
            | (np.isfinite(by_pre) & (by_pre >= (16.0 if is_20cm_stk else 12.0)))
            | (np.isfinite(gain_ll120) & (gain_ll120 >= (60.0 if is_20cm_stk else 45.0)))
        )
    )
    p02_slope_accel = (
        (np.isfinite(ret10_pre) & (ret10_pre >= (20.0 if is_20cm_stk else 14.0)) & np.isfinite(slope_diff) & (slope_diff >= 5.0))
        | (np.isfinite(bw_pre) & (bw_pre >= (9.0 if is_20cm_stk else 6.0)))
        | had_consec_zt15
    )

    vr20_arr = np.where(
        np.isfinite(ma20_v_prev_v6) & (ma20_v_prev_v6 > 0.0) & np.isfinite(v_eff),
        v_eff / ma20_v_prev_v6,
        np.nan,
    )
    s1_vol_ok = np.isfinite(vr20_arr) & (
        (vr20_arr >= 2.2)
        | ((vr20_arr >= 1.8) & np.isfinite(max20_v_prev) & (max20_v_prev > 0.0) & (v_eff >= max20_v_prev * 0.98))
    )
    s1_drop_ok = (
        (is_yin & np.isfinite(body_ret) & (body_ret <= (-4.5 if is_20cm_stk else -3.5)))
        | (np.isfinite(r1) & (r1 <= (-5.5 if is_20cm_stk else -4.0)))
        | (np.isfinite(gap_open) & (gap_open >= 2.5) & is_yin & np.isfinite(body_ret) & (body_ret <= (-4.0 if is_20cm_stk else -3.0)))
    )
    p02_s1_arr = p02_cost_exit & p02_slope_accel & s1_vol_ok & s1_drop_ok
    rec["p02_s1_giant_yin"] = bool(p02_s1_arr[-1])

    # 统一 v4 is_s1_top_bear_3d / 5d 至新版 P02 S1（近 3/5 日内触发且未收复上沿，实证消除低位误杀与双口径冲突）
    def _s1_unrecl_ago(win: int) -> int:
        _ago = -1
        for kk in range(max(0, n - win), n):
            if bool(p02_s1_arr[kk]) and (kk == n - 1 or c_now < max(float(o[kk]), float(c[kk]))):
                _ago = (n - 1) - kk
        return _ago

    s1_ago = _s1_unrecl_ago(5)
    rec["is_s1_top_bear_3d"] = _s1_unrecl_ago(3) >= 0
    rec["is_s1_top_bear_5d"] = s1_ago >= 0

    # 2026-12-19 三大窗口态标签：记录最近一次未收复触发的距今交易日数 + 触发日（未触发不写键，保持 JSON 极小）
    def _wtm_d(kk: int) -> str:
        if dates is None or len(dates) != n:
            return ""
        d_raw = str(dates[kk])
        return f"{d_raw[:4]}-{d_raw[4:6]}-{d_raw[6:8]}" if len(d_raw) == 8 else d_raw

    _wtm: Dict[str, Dict[str, Any]] = {}
    for _key, _ago in (("s1", s1_ago), ("f4c", f4c_ago), ("f17", f17_ago)):
        if _ago >= 0:
            _wtm[_key] = {"d": _wtm_d(n - 1 - _ago), "ago": int(_ago)}
    rec["win_tag_meta"] = _wtm

    s1_hits = np.flatnonzero(p02_s1_arr)
    cool_lim = max(0, int(p02_cool_days))
    if len(s1_hits) > 0:
        last_s1_k = int(s1_hits[-1])
        days_s1 = (n - 1) - last_s1_k
        cool_20 = 0 <= days_s1 <= cool_lim
        cool_rem = max(0, cool_lim - days_s1) if cool_20 else 0
        trig_d = ""
        if dates is not None and len(dates) == n:
            d_raw = str(dates[last_s1_k])
            trig_d = f"{d_raw[:4]}-{d_raw[4:6]}-{d_raw[6:8]}" if len(d_raw) == 8 else d_raw
    else:
        days_s1 = -1
        cool_20 = False
        cool_rem = 0
        trig_d = ""
    rec["p02_days_since_s1"] = int(days_s1)
    rec["p02_s1_cool_20d"] = bool(cool_20)
    rec["p02_s1_cool_rem"] = int(cool_rem)
    rec["p02_s1_trigger_date"] = trig_d

    # S2 加速后次高点巨量长阴（实证 OOS ex5=-0.92% t=-2.63，10日冷却 OOS ex5=-0.60% t=-2.10 -> 晋升硬红灯）
    hh20_arr_p02 = _rolling_max_1d(h, 20)
    h_lag2 = np.full(n, np.nan, dtype=np.float64)
    if n > 2:
        h_lag2[2:] = h[:-2]
    return (
        amp1, body_ret, by_pre, cool_20, f03_er20,
        h_lag2, hh20_arr_p02, hh60_h, is_dn_day, is_yang,
        is_yin, ma20_v_prev_v6, p02_cost_exit, p02_slope_accel, vr20_arr,
    )

from . import paths as _paths
_paths.register_module(sys.modules[__name__])
