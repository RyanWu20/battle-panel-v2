# -*- coding: utf-8 -*-
"""特征阶段四：P02出货五式/P03坑沿/P04流畅/P05十字/P13-P15徽章/SR250-CYQ"""
from __future__ import annotations

import sys

import numpy as np

from .primitives import _compute_p01_healthy_waves_last, _rolling_max_1d, _rolling_min_1d, _tdx_sma_1d
from .sr250 import compute_sr250_and_flip

def _v3_phase_04(
    amp1, amp20_p, body_ret, by_pre, c,
    c_now, cool_20, f03_er20, h, h_lag2,
    hh20_arr_p02, hh60_h, is_20cm_stk, is_dn_day, is_yang,
    is_yin, l, lt_now, ma20_tp_prev, ma20_v_prev_v6,
    n, nh_now, nl_now, o, p02_cost_exit,
    p02_s2_cool_days, p02_slope_accel, r1, rec, st_now,
    turn_frac_arr, v, v_eff, vr20_arr, yellow,
):
    """特征子阶段 4（原 L2191-2560 原序切分，语句逐字保留）。"""
    h_pre2_15 = _rolling_max_1d(h_lag2, 14)
    is_subpeak_arr = (
        np.isfinite(h_pre2_15) & (h_pre2_15 > 0.0)
        & (h >= 0.90 * h_pre2_15) & (h <= 1.02 * h_pre2_15)
        & np.isfinite(hh20_arr_p02) & (h_pre2_15 >= hh20_arr_p02 * 0.995)
    )
    s2_body_arr = (
        is_yin
        & (
            (np.isfinite(body_ret) & (body_ret <= (-3.5 if is_20cm_stk else -2.5)))
            | (np.isfinite(r1) & (r1 <= (-4.5 if is_20cm_stk else -3.0)))
        )
        & np.isfinite(vr20_arr) & (vr20_arr >= 1.8)
    )
    p02_s2_arr = p02_cost_exit & (p02_slope_accel | (np.isfinite(by_pre) & (by_pre >= 12.0))) & is_subpeak_arr & s2_body_arr
    rec["p02_s2_subpeak_yin"] = bool(p02_s2_arr[-1])
    s2_hits = np.flatnonzero(p02_s2_arr)
    s2_cool_lim = max(0, int(p02_s2_cool_days))
    p02_s2_cool = bool(len(s2_hits) > 0 and 0 <= ((n - 1) - int(s2_hits[-1])) <= s2_cool_lim)
    rec["p02_s2_cool_10d"] = p02_s2_cool

    # S3 加速新高后阶梯放量下跌（实证 OOS 存在超跌反抽 ex20=+0.58% -> 仅作橙色 warn 提示，绝不进硬红灯）
    near_nh5 = _rolling_max_1d((np.isfinite(hh60_h) & (hh60_h > 0.0) & (h >= hh60_h * 0.985)).astype(np.float64), 5) > 0.5
    ve_l1_p = np.r_[np.nan, v_eff[:-1]]
    ve_l2_p = np.r_[np.nan, np.nan, v_eff[:-2]] if n >= 2 else np.full(n, np.nan)
    yin_l1_p = np.r_[False, is_yin[:-1]]
    yin_l2_p = np.r_[False, False, is_yin[:-2]] if n >= 2 else np.zeros(n, dtype=bool)
    r2_cum_p = np.full(n, np.nan, dtype=np.float64)
    r3_cum_p = np.full(n, np.nan, dtype=np.float64)
    if n > 2:
        r2_cum_p[2:] = np.where(c[:-2] > 0.0, (c[2:] / c[:-2] - 1.0) * 100.0, np.nan)
    if n > 3:
        r3_cum_p[3:] = np.where(c[:-3] > 0.0, (c[3:] / c[:-3] - 1.0) * 100.0, np.nan)
    s3_2bar = near_nh5 & is_yin & yin_l1_p & np.isfinite(v_eff) & np.isfinite(ve_l1_p) & (v_eff > ve_l1_p * 1.10) & np.isfinite(vr20_arr) & (vr20_arr >= 1.5) & np.isfinite(r2_cum_p) & (r2_cum_p <= (-8.0 if is_20cm_stk else -5.5))
    s3_3bar = near_nh5 & is_yin & yin_l1_p & yin_l2_p & np.isfinite(v_eff) & np.isfinite(ve_l1_p) & np.isfinite(ve_l2_p) & (v_eff > ve_l1_p) & (ve_l1_p > ve_l2_p) & np.isfinite(vr20_arr) & (vr20_arr >= 1.4) & np.isfinite(r3_cum_p) & (r3_cum_p <= (-9.0 if is_20cm_stk else -6.5))
    rec["p02_s3_step_down"] = bool(p02_cost_exit[-1] and p02_slope_accel[-1] and (s3_2bar[-1] or s3_3bar[-1]))

    # S4 双头双巨量阴（间距 5..35 日均近 60 高区，前置升级为脱离成本区 p02_cost_exit）
    heavy_top_yin = (
        is_yin
        & ((np.isfinite(body_ret) & (body_ret <= -2.0)) | (np.isfinite(r1) & (r1 <= -2.5)))
        & np.isfinite(vr20_arr) & (vr20_arr >= 1.6)
        & np.isfinite(hh60_h) & (hh60_h > 0.0) & (h >= 0.92 * hh60_h)
    )
    lo_s4 = max(0, n - 36)
    hi_s4 = max(0, n - 5)
    prev_hty_5_35 = bool(np.any(heavy_top_yin[lo_s4:hi_s4])) if hi_s4 > lo_s4 else False
    p02_s4 = bool(p02_cost_exit[-1] and heavy_top_yin[-1] and prev_hty_5_35)
    rec["p02_s4_double_top_yin"] = p02_s4

    # S5 顶部绿肥红瘦（橙色 warn 徽章，前置升级为脱离成本区 p02_cost_exit）
    dn10_m = is_dn_day[-10:]
    v10 = v_eff[-10:]
    v_dn10 = v10[dn10_m & np.isfinite(v10)]
    v_up10 = v10[(~dn10_m) & np.isfinite(v10)]
    hh10_h = float(np.nanmax(h[-10:]))
    p02_s5 = bool(
        p02_cost_exit[-1]
        and int(np.sum(dn10_m)) >= 3
        and len(v_dn10) >= 3
        and len(v_up10) >= 1
        and float(np.mean(v_up10)) > 1e-6
        and (float(np.mean(v_dn10)) / float(np.mean(v_up10)) >= 1.40)
        and np.isfinite(hh10_h) and hh10_h > 0.0 and c_now < 0.96 * hh10_h
    )
    rec["p02_s5_top_green_fat"] = p02_s5
    rec["p02_hard_red"] = bool(cool_20 or p02_s2_cool or p02_s4)

    # 8.2 P03 关键 K 管辖与坑沿守卫
    up_keyk_evt = (
        is_yang
        & np.isfinite(r1) & (r1 >= 4.5)
        & np.isfinite(body_ret) & (body_ret >= 3.0)
        & np.isfinite(ma20_v_prev_v6) & (ma20_v_prev_v6 > 0.0) & np.isfinite(v_eff) & (v_eff >= 1.8 * ma20_v_prev_v6)
    )
    dn_keyk_evt = (
        is_yin
        & ((np.isfinite(r1) & (r1 <= -4.0)) | (np.isfinite(body_ret) & (body_ret <= -3.5)))
        & np.isfinite(ma20_v_prev_v6) & (ma20_v_prev_v6 > 0.0) & np.isfinite(v_eff) & (v_eff >= 1.8 * ma20_v_prev_v6)
    )
    uk_age = 999
    uk_low = np.nan
    dk_age = 999
    dk_high = np.nan
    dk_unrecl = False
    p03_has_dn20 = False
    p03_pit_hold = False
    for k in range(n):
        uk_age = min(uk_age + 1, 999)
        dk_age = min(dk_age + 1, 999)
        if dk_unrecl and np.isfinite(c[k]) and np.isfinite(dk_high) and c[k] >= dk_high:
            dk_unrecl = False
        if k == n - 1:
            p03_has_dn20 = bool(dk_unrecl and dk_age <= 20)
            has_uk45 = (uk_age <= 45) and np.isfinite(uk_low)
            hold_lt = (not np.isfinite(lt_now)) or (c_now >= lt_now * 0.98)
            p03_pit_hold = bool(
                has_uk45 and np.isfinite(c_now) and (c_now >= uk_low)
                and (float(l[-1]) >= uk_low * 0.985) and hold_lt and (not p03_has_dn20)
            )
        if up_keyk_evt[k]:
            uk_age = 0
            uk_low = float(l[k])
        if dn_keyk_evt[k]:
            dk_age = 0
            dk_high = float(h[k])
            dk_unrecl = True
    rec["p03_has_down_keyk_20d"] = p03_has_dn20
    rec["p03_pit_rim_hold"] = p03_pit_hold

    # 8.3 P04 量价流畅无锯齿度（2026-12-15 Exp1d 修正：带方向上涨流畅 + 禁追高 bias_w<8% & ret20<25% & C>=LT）
    hl_span20 = np.maximum(h[-20:] - l[-20:], 1e-6)
    sh_1d = ((h[-20:] - np.maximum(o[-20:], c[-20:])) + (np.minimum(o[-20:], c[-20:]) - l[-20:])) / hl_span20
    sh_fin = sh_1d[np.isfinite(sh_1d)]
    shadow20 = float(np.mean(sh_fin)) if len(sh_fin) >= 10 else np.nan
    amp_w = amp1[-20:]
    amp_fin = amp_w[np.isfinite(amp_w)]
    if len(amp_fin) >= 10:
        amp20_m = float(np.mean(amp_fin))
        amp20_s = float(np.std(amp_fin, ddof=0))
        amp_cv20 = (amp20_s / amp20_m) if amp20_m > 1e-6 else np.nan
    else:
        amp_cv20 = np.nan
    stall_1d = (
        np.isfinite(ma20_v_prev_v6[-20:]) & (ma20_v_prev_v6[-20:] > 0.0)
        & np.isfinite(v_eff[-20:]) & (v_eff[-20:] >= 1.4 * ma20_v_prev_v6[-20:])
        & np.isfinite(r1[-20:]) & (np.abs(r1[-20:]) < 1.5)
    ).astype(np.float64)
    stall20 = float(np.mean(stall_1d))

    r20_p04 = float(rec["ret_20d"]) if np.isfinite(rec.get("ret_20d", np.nan)) else 0.0
    bw_p04 = float(rec["bias_w"]) if np.isfinite(rec.get("bias_w", np.nan)) else 99.0
    p04_bull_ok = bool(np.isfinite(lt_now) and c_now >= lt_now and r20_p04 > 0.0 and r20_p04 < 25.0 and bw_p04 < 8.0)
    er20_up = f03_er20 if (np.isfinite(f03_er20) and r20_p04 > 0.0) else 0.0
    er20_safe = float(np.clip(er20_up / 0.60, 0.0, 1.0))
    cent_safe = float(np.clip(1.0 - float(rec["centipede_score"]) / 100.0, 0.0, 1.0))
    sh_safe = float(np.clip(1.0 - shadow20, 0.0, 1.0)) if np.isfinite(shadow20) else 0.5
    cv_safe = float(np.clip(1.0 - amp_cv20 / 1.2, 0.0, 1.0)) if np.isfinite(amp_cv20) else 0.5
    st_safe = float(np.clip(1.0 - stall20 / 0.25, 0.0, 1.0))
    p04_val = float(np.clip(100.0 * (0.30 * sh_safe + 0.25 * er20_safe + 0.25 * cent_safe + 0.10 * cv_safe + 0.10 * st_safe), 0.0, 100.0))
    rec["p04_smoothness"] = p04_val if p04_bull_ok else min(p04_val, 59.9)

    # 8.4 P05 B1 异动缩量十字星（严格因果 KDJ(9,3,3) + 近20日放量阳峰值缩量比）
    llv9 = _rolling_min_1d(l, 9)
    hhv9 = _rolling_max_1d(h, 9)
    span9 = hhv9 - llv9
    rsv9 = np.full(n, 50.0, dtype=np.float64)
    np.divide((c - llv9) * 100.0, span9, out=rsv9, where=np.isfinite(span9) & (span9 > 1e-12))
    rsv9 = np.where(np.isfinite(c) & np.isfinite(llv9) & np.isfinite(hhv9), rsv9, np.nan)
    kdj_k = _tdx_sma_1d(rsv9, 3, 1)
    kdj_d = _tdx_sma_1d(kdj_k, 3, 1)
    kdj_j_now = float(3.0 * kdj_k[-1] - 2.0 * kdj_d[-1]) if (np.isfinite(kdj_k[-1]) and np.isfinite(kdj_d[-1])) else np.nan

    ab_lo = max(0, n - 21)
    ab_surge_win = (
        is_yang[ab_lo : n - 1]
        & np.isfinite(r1[ab_lo : n - 1]) & (r1[ab_lo : n - 1] >= 3.0)
        & np.isfinite(ma20_v_prev_v6[ab_lo : n - 1]) & (ma20_v_prev_v6[ab_lo : n - 1] > 0.0)
        & np.isfinite(v_eff[ab_lo : n - 1]) & (v_eff[ab_lo : n - 1] >= 1.4 * ma20_v_prev_v6[ab_lo : n - 1])
    )
    has_ab_20d = bool(np.any(ab_surge_win))
    up_vol_mask = (
        is_yang[ab_lo : n - 1]
        & np.isfinite(r1[ab_lo : n - 1]) & (r1[ab_lo : n - 1] > 0.0)
        & np.isfinite(v_eff[ab_lo : n - 1])
    )
    peak_up_vol_20 = float(np.max(v_eff[ab_lo : n - 1][up_vol_mask])) if np.any(up_vol_mask) else np.nan
    if np.isfinite(peak_up_vol_20) and peak_up_vol_20 > 1e-6 and np.isfinite(v_eff[-1]):
        sr_val = float(np.clip(float(v_eff[-1]) / peak_up_vol_20, 0.0, 5.0))
        rec["p05_shrink_ratio"] = sr_val
        if (1.0 / 6.0) <= sr_val <= (1.0 / 3.0):
            sr_sc = 35.0
        elif (1.0 / 3.0) < sr_val <= 0.55:
            sr_sc = 35.0 * (0.55 - sr_val) / (0.55 - 1.0 / 3.0)
        elif 0.08 <= sr_val < (1.0 / 6.0):
            sr_sc = 35.0 * (sr_val - 0.08) / (1.0 / 6.0 - 0.08)
        else:
            sr_sc = 0.0
    else:
        sr_sc = 0.0
    doji_ok = np.isfinite(r1[-1]) and (-2.0 <= r1[-1] <= 1.8) and np.isfinite(amp1[-1]) and (amp1[-1] <= 7.0)
    doji_tight = doji_ok and np.isfinite(body_ret[-1]) and (abs(body_ret[-1]) <= 1.5)
    p05_sc = (
        (30.0 if has_ab_20d else 0.0)
        + sr_sc
        + (25.0 if doji_tight else (15.0 if doji_ok else 0.0))
        + (10.0 if (np.isfinite(kdj_j_now) and kdj_j_now < 10.0) else 0.0)
    )
    p05_bull_gate = (
        np.isfinite(lt_now) and c_now >= lt_now
        and (not bool(rec["p02_hard_red"]))
        and (not bool(rec["p03_has_down_keyk_20d"]))
        and ((not np.isfinite(rec.get("amt_5d_wan", np.nan))) or float(rec["amt_5d_wan"]) >= 3000.0)
    )
    rec["p05_b1_peak_shrink_doji"] = float(np.clip(p05_sc, 0.0, 100.0)) if p05_bull_gate else min(float(np.clip(p05_sc, 0.0, 100.0)), 64.9)

    # 8.5 P13 砖形图三式 & P14 砖形图健康度（纯徽章，严禁入线性打分）
    hhv4 = _rolling_max_1d(h, 4)
    llv4 = _rolling_min_1d(l, 4)
    hl4 = hhv4 - llv4 + 0.001
    var1a = np.where(np.isfinite(hl4) & (hl4 > 1e-9), (hhv4 - c) / hl4 * 100.0 - 90.0, np.nan)
    var3a = np.where(np.isfinite(hl4) & (hl4 > 1e-9), (c - llv4) / hl4 * 100.0, np.nan)
    var2a = _tdx_sma_1d(var1a, 4, 1)
    var4a = _tdx_sma_1d(var3a, 6, 1)
    var5a = _tdx_sma_1d(var4a, 6, 1)
    var6a = var5a - var2a
    brick = np.where(np.isfinite(var6a) & (var6a > 4.0), var6a - 4.0, 0.0)

    rs_cur = 0
    gs_cur = 0
    gs_prev = 0
    for k in range(1, n):
        if k == n - 1:
            gs_prev = gs_cur
        is_r = brick[k] > brick[k - 1]
        is_g = (brick[k] < brick[k - 1]) or (brick[k] == 0.0)
        rs_cur = min(rs_cur + 1, 999) if is_r else 0
        gs_cur = min(gs_cur + 1, 999) if is_g else 0

    br_1 = float(brick[-2])
    br_2 = float(brick[-3])
    br_3 = float(brick[-4])
    today_red = float(brick[-1]) - br_1
    yest_green = br_2 - br_1
    first_red = (rs_cur == 1) and (today_red > 0.0)
    bull_ywl = np.isfinite(st_now) and np.isfinite(lt_now) and (st_now > lt_now) and (c_now >= lt_now)

    style3_fanbao = bool(
        bull_ywl
        and (gs_prev == 1) and (br_2 >= br_3) and (br_2 > 0.0)
        and np.isfinite(v[-2]) and np.isfinite(v[-3]) and (v[-2] < v[-3])
        and (c_now > float(h[-2])) and first_red
    )
    p01_waves = _compute_p01_healthy_waves_last(h, l, v, yellow) if (bull_ywl and first_red and gs_prev >= 2) else 0
    style1_n_jump = bool(bull_ywl and (p01_waves >= 1) and first_red and (gs_prev >= 2))
    style2_side_jump = bool(
        bull_ywl and np.isfinite(amp20_p) and (amp20_p <= 20.0)
        and first_red and (gs_prev >= 2) and (c_now >= st_now * 0.98)
    )
    p13_clean = (
        c_now > float(o[-1])
        and np.isfinite(r1[-1]) and float(r1[-1]) > 0.0
        and float(rec.get("usr_now", 0.0)) < 0.40
        and (not bool(rec["is_dead_fish"]))
        and (not bool(rec["p02_hard_red"]))
        and (not bool(rec["p03_has_down_keyk_20d"]))
    )
    rec["p13_brick_pattern_type"] = (3 if style3_fanbao else (1 if style1_n_jump else (2 if style2_side_jump else 0))) if p13_clean else 0

    # 8.5b P14 砖形图健康度 v7（红队终审锁定：纯图形徽章，严禁入线性打分，严格因果）
    bull_ywl_v7 = bool(np.isfinite(st_now) and np.isfinite(lt_now) and (st_now > lt_now))
    bw_v = rec["bias_w"]
    not_doubled_60d_v = bool(rec["not_doubled_60d"])
    p02_hard_red_today = bool(rec["p02_hard_red"])
    w6_h = h[-6:]
    w6_l = l[-6:]
    hh6 = float(np.nanmax(w6_h)) if np.any(np.isfinite(w6_h)) else np.nan
    ll6 = float(np.nanmin(w6_l)) if np.any(np.isfinite(w6_l)) else np.nan
    brick_amp = (
        ((hh6 - ll6) / ll6 * 100.0)
        if (np.isfinite(ll6) and ll6 > 0.0 and np.isfinite(hh6))
        else np.nan
    )
    p14_raw = (
        (20.0 if bull_ywl_v7 else 0.0)
        + (25.0 if (np.isfinite(brick_amp) and brick_amp < 10.0)
           else (10.0 if (np.isfinite(brick_amp) and brick_amp < 15.0) else -15.0))
        + (25.0 if (np.isfinite(bw_v) and (-2.0 <= bw_v <= 6.0))
           else (-25.0 if (np.isfinite(bw_v) and bw_v > 10.0) else 0.0))
        + (20.0 if (np.isfinite(kdj_j_now) and kdj_j_now < 60.0)
           else (-20.0 if (np.isfinite(kdj_j_now) and kdj_j_now >= 80.0) else 0.0))
        + (10.0 if not_doubled_60d_v else -30.0)
        - (30.0 if bool(rec["is_centipede"]) else 0.0)
        - (25.0 if p02_hard_red_today else 0.0)
    )
    p14_gate = bool(bull_ywl_v7 and np.isfinite(lt_now) and c_now >= lt_now and (not bool(rec["is_dead_fish"])) and float(brick[-1]) > 0.0)
    rec["p14_brick_health"] = float(np.clip(p14_raw, 0.0, 100.0)) if p14_gate else min(float(np.clip(p14_raw, 0.0, 100.0)), 74.9)

    # 8.5c 2026-12-15 v6.1 250日结构压制 + CYQ筹码峰 + 顶底互换（严格因果）
    lt_t5_v = float(yellow[-6]) if (n >= 6 and np.isfinite(yellow[-6])) else np.nan
    ma20_tf_prev = ma20_tp_prev / 100.0
    sr250 = compute_sr250_and_flip(
        o, h, l, c, turn_frac_arr, ma20_tf_prev,
        st_now, lt_now, lt_t5_v, nl_now, nh_now,
        float(rec.get("atr20_pct", np.nan)),
        is_20cm_stk,
        bool(rec["trap_veto_v61"] or rec["p02_hard_red"] or rec.get("f17_34_yin_locked_3d")),
    )
    rec.update(sr250)
    # 同步门控 p03_pit_rim_hold：必须 C >= lt_now 且无 P02 冷却
    if bool(rec["p03_pit_rim_hold"]) and (not (np.isfinite(lt_now) and c_now >= lt_now) or bool(rec["p02_hard_red"])):
        rec["p03_pit_rim_hold"] = False

    # 8.6 P15 单针主升斜率洗盘 v7（红队终审锁定：纯图形徽章，20日 log-OLS 斜率/R² + 精确单针 LONG/SHORT）
    w20_c = c[-20:]
    n20 = len(w20_c)
    if n20 >= 2 and bool(np.all(np.isfinite(w20_c) & (w20_c > 0.0))):
        x20 = np.arange(n20, dtype=np.float64)
        xd20 = x20 - float(np.mean(x20))
        sxx20 = float(np.sum(xd20 * xd20))
        log_c20 = np.log(w20_c)
        yd20 = log_c20 - float(np.mean(log_c20))
        sxy20 = float(np.sum(xd20 * yd20))
        syy20 = float(np.sum(yd20 * yd20))
        slope_lin20_pct = (sxy20 / sxx20) * 100.0 if sxx20 > 0.0 else np.nan
        r2_lin20 = (
            float(np.clip((sxy20 * sxy20) / (sxx20 * syy20), 0.0, 1.0))
            if (sxx20 > 0.0 and syy20 > 1e-12)
            else 0.0
        )
    else:
        slope_lin20_pct = np.nan
        r2_lin20 = np.nan
    angle_lin20 = float(np.degrees(np.arctan(slope_lin20_pct))) if np.isfinite(slope_lin20_pct) else 0.0

    w3_l = l[-3:]
    w3_c = c[-3:]
    llv3_l = float(np.nanmin(w3_l)) if np.any(np.isfinite(w3_l)) else np.nan
    hhv3_c = float(np.nanmax(w3_c)) if np.any(np.isfinite(w3_c)) else np.nan
    nd_short = (
        ((c_now - llv3_l) / (hhv3_c - llv3_l) * 100.0)
        if (np.isfinite(llv3_l) and np.isfinite(hhv3_c) and (hhv3_c - llv3_l) > 1e-9)
        else np.nan
    )
    w21_l = l[-21:]
    w21_c = c[-21:]
    llv21_l = float(np.nanmin(w21_l)) if np.any(np.isfinite(w21_l)) else np.nan
    hhv21_c = float(np.nanmax(w21_c)) if np.any(np.isfinite(w21_c)) else np.nan
    nd_long = (
        ((c_now - llv21_l) / (hhv21_c - llv21_l) * 100.0)
        if (np.isfinite(llv21_l) and np.isfinite(hhv21_c) and (hhv21_c - llv21_l) > 1e-9)
        else np.nan
    )

    v_prev5 = v[-6:-1]
    v_prev5_fin = v_prev5[np.isfinite(v_prev5)]
    v_prev5_mean = float(np.mean(v_prev5_fin)) if len(v_prev5_fin) > 0 else np.nan
    vr5 = (
        (float(v[-1]) / v_prev5_mean)
        if (np.isfinite(v[-1]) and np.isfinite(v_prev5_mean) and v_prev5_mean > 1e-9)
        else np.nan
    )

    p15_slope_v7 = (
        bull_ywl_v7
        and not_doubled_60d_v
        and (15.0 <= angle_lin20 <= 55.0)
        and np.isfinite(r2_lin20) and (r2_lin20 >= 0.50)
    )
    p15_slope_mid_v7 = (
        bull_ywl_v7
        and (angle_lin20 >= 10.0)
        and np.isfinite(r2_lin20) and (r2_lin20 >= 0.35)
    )
    p15_long_v7 = np.isfinite(nd_long) and (nd_long >= 80.0)
    p15_short_v7 = np.isfinite(nd_short) and (nd_short <= 30.0)
    p15_short_mid_v7 = np.isfinite(nd_short) and (nd_short <= 40.0)
    p15_vol_v7 = np.isfinite(vr5) and (vr5 < 1.8)
    p15_bias_v7 = np.isfinite(bw_v) and (bw_v <= 8.0)

    p15_raw = (
        (35.0 if p15_slope_v7 else (15.0 if p15_slope_mid_v7 else 0.0))
        + (25.0 if p15_long_v7 else 0.0)
        + (20.0 if p15_short_v7 else (8.0 if p15_short_mid_v7 else 0.0))
        + (10.0 if p15_vol_v7 else 0.0)
        + (10.0 if p15_bias_v7 else -15.0)
        - (30.0 if (not not_doubled_60d_v) else 0.0)
        - (30.0 if p02_hard_red_today else 0.0)
    )
    rec["p15_needle_slope_wash"] = float(np.clip(p15_raw, 0.0, 100.0))

from . import paths as _paths
_paths.register_module(sys.modules[__name__])
