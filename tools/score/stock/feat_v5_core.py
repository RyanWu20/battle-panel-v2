# -*- coding: utf-8 -*-
"""特征阶段二：市值分档/炸板上影/分型N结构/F02波段/F04-F10核心因子"""
from __future__ import annotations

import sys

import numpy as np

from .primitives import _compute_causal_n_structure, _rolling_max_1d, _rolling_min_1d, classify_mcap_tier, compute_dim_ywl_bull_gated

def _v3_phase_02(
    amt, big_yang_idx, c, c_now, c_raw,
    fsh, h, idx_a, is_20cm_stk, l,
    lo20, lt_now, ma20_v, ma20_v_prev, ma5_v,
    n, o, r1, rec, st_now,
    turn_p, v_clean, v_eff, white, yellow,
):
    """特征子阶段 2（原 L1618-1891 原序切分，语句逐字保留）。"""
    last3 = big_yang_idx[-3:]
    if last3:
        t_vals = [turn_p[i] for i in last3]
        if all(np.isfinite(x) for x in t_vals):
            ty3 = float(sum(t_vals))
            rec["turn_yang3_30d"] = ty3
            rec["turn_yang3_ok"] = bool(ty3 < 38.0)

    # 6.6 60 日翻倍高位
    ll60 = float(np.nanmin(l[-60:]))
    if np.isfinite(ll60) and ll60 > 0:
        ratio60 = float(c_now / ll60)
        rec["llv60_ratio"] = ratio60
        rec["not_doubled_60d"] = bool(ratio60 < 2.0)

    # 7) v5 严格因果核心因子与场景锁（F01/F02/F04/F05/F06/F07/F09/F10/F11/F14/F15/F16/F17/F18/F20）
    if n >= 61 and c[-61] > 0:
        rec["ret_60d"] = float((c_now / float(c[-61]) - 1.0) * 100.0)

    # 7.1 T-1 PIT 流通市值（亿元）与 mcap_tier 枚举（0=<40亿, 1=40-150亿, 2>=150亿）
    if fsh is not None and len(fsh) == n and n >= 2:
        fsh_arr_v5 = np.asarray(fsh, dtype=np.float64)
        px_prev = (
            float(c_raw[-2])
            if (c_raw is not None and len(c_raw) == n and np.isfinite(c_raw[-2]) and c_raw[-2] > 0)
            else float(c[-2])
        )
        if np.isfinite(px_prev) and px_prev > 0 and np.isfinite(fsh_arr_v5[-2]) and fsh_arr_v5[-2] > 0:
            mc_yi = float(px_prev * fsh_arr_v5[-2] / 1e8)
            rec["mcap_yi"] = mc_yi
            rec["mcap_tier"] = classify_mcap_tier(mc_yi)

    # 2026-12-15 A 股制度红线特征（面值/流动性/涨跌停锁死/炸板/短期A杀/单日天量换手）
    lim_r_stk = 0.195 if is_20cm_stk else 0.095
    rec["is_short_ipo"] = bool(rec.get("is_short_ipo") or (n < 119))
    cr_now = float(c_raw[-1]) if (c_raw is not None and len(c_raw) == n and np.isfinite(c_raw[-1]) and c_raw[-1] > 0) else np.nan
    rec["close_raw"] = round(cr_now, 3) if np.isfinite(cr_now) else np.nan
    if amt is not None and len(amt) == n:
        amt_a = np.asarray(amt, dtype=np.float64)
        a5_sl = amt_a[-5:]
        a5_fin = a5_sl[np.isfinite(a5_sl) & (a5_sl >= 0)]
        rec["amt_5d_wan"] = round(float(np.mean(a5_fin)) / 10000.0, 1) if len(a5_fin) >= 3 else np.nan
    else:
        rec["amt_5d_wan"] = np.nan

    ret1_frac = (c_now / float(c[-2]) - 1.0) if (n >= 2 and c[-2] > 0) else np.nan
    is_zt_now = bool(np.isfinite(ret1_frac) and ret1_frac >= lim_r_stk and c_now >= float(h[-1]) - 1e-4)
    is_dt_now = bool(np.isfinite(ret1_frac) and ret1_frac <= -lim_r_stk and c_now <= float(l[-1]) + 1e-4)
    one_word_now = bool(abs(float(h[-1]) - float(l[-1])) <= 1e-4 and abs(float(o[-1]) - c_now) <= 1e-4)
    rec["is_limit_down"] = is_dt_now
    rec["is_yizi_zt"] = bool(is_zt_now and one_word_now)
    rec["is_feng_zt"] = is_zt_now
    rec["usr_now"] = float((float(h[-1]) - max(float(o[-1]), c_now)) / max(float(h[-1]) - float(l[-1]), 1e-6)) if float(h[-1]) > float(l[-1]) else 0.0

    # 近3/5日炸板、近3日长上影/T+1高开闷杀、短期A杀
    zb_flags = np.zeros(n, dtype=bool)
    ush_flags = np.zeros(n, dtype=bool)
    gap_dump_flags = np.zeros(n, dtype=bool)
    wick_thr_stk = 0.035 if is_20cm_stk else 0.020
    for kk in range(max(1, n - 5), n):
        pk_c = float(c[kk - 1])
        if pk_c > 0:
            if (float(h[kk]) / pk_c - 1.0) >= lim_r_stk and (float(c[kk]) / pk_c - 1.0) < lim_r_stk - 0.015:
                zb_flags[kk] = True
            if (float(o[kk]) / pk_c - 1.0) >= 0.02 and float(o[kk]) > 0 and (float(c[kk]) / float(o[kk]) - 1.0) <= -0.025:
                gap_dump_flags[kk] = True
        rng_k = float(h[kk]) - float(l[kk])
        if rng_k > 1e-6 and float(c[kk]) > 0:
            wk = float(h[kk]) - max(float(o[kk]), float(c[kk]))
            if (wk / rng_k) >= 0.45 and (wk / float(c[kk])) >= wick_thr_stk:
                ush_flags[kk] = True
    rec["zhaban_today"] = bool(zb_flags[-1])
    rec["zhaban_3d"] = bool(np.any(zb_flags[-3:]))
    rec["zhaban_5d"] = bool(np.any(zb_flags[-5:]))
    rec["trap_veto_v61"] = bool(np.any(zb_flags[-5:]) or np.any(ush_flags[-3:]) or np.any(gap_dump_flags[-3:]))
    hh20_now = float(np.nanmax(h[-20:])) if n >= 20 else float(np.nanmax(h))
    dd20_now = (c_now / hh20_now - 1.0) if (hh20_now > 0 and np.isfinite(c_now)) else 0.0
    r5_frac = (rec["ret_5d"] / 100.0) if np.isfinite(rec.get("ret_5d", np.nan)) else 0.0
    rec["akill_now"] = bool(dd20_now <= -0.20 and r5_frac <= -0.10)

    # 换手率特征（v_eff / ma5_v / ma20_v / ma20_v_prev 已在上方统一计算）
    turn_frac_arr = np.where(np.isfinite(turn_p) & (turn_p >= 0), turn_p / 100.0, np.nan)
    rec["turn_1d_frac"] = float(turn_frac_arr[-1]) if np.isfinite(turn_frac_arr[-1]) else np.nan
    t10_sl = turn_frac_arr[-10:]
    rec["turn_10d_frac"] = float(np.nansum(t10_sl)) if np.any(np.isfinite(t10_sl)) else np.nan

    # 7.2 严格因果分型 N 高 / N 低（F01 / F02 / F04 / F07 / F14 / F17 共用）
    nh_arr, nl_arr = _compute_causal_n_structure(h, l)
    nh_now = float(nh_arr[-1]) if np.isfinite(nh_arr[-1]) else np.nan
    nl_now = float(nl_arr[-1]) if np.isfinite(nl_arr[-1]) else np.nan

    # 7.3 F02 客观三波段计数（严格因果递推，逐 bar 记录 f02_stage_arr 供 v6 P02 严格因果复用）
    tp_fin = np.isfinite(turn_p)
    tp_val = np.where(tp_fin, turn_p, 0.0)
    cs_tp_v = np.concatenate([[0.0], np.cumsum(tp_val)])
    cs_tp_c = np.concatenate([[0], np.cumsum(tp_fin.astype(np.int32))])
    lo10 = np.maximum(0, idx_a - 9)
    c10_tp = cs_tp_c[idx_a + 1] - cs_tp_c[lo10]
    ma10_tp = np.where(c10_tp >= 5, (cs_tp_v[idx_a + 1] - cs_tp_v[lo10]) / np.maximum(1, c10_tp), np.nan)
    c20_tp = cs_tp_c[idx_a + 1] - cs_tp_c[lo20]
    ma20_tp = np.where(c20_tp >= 10, (cs_tp_v[idx_a + 1] - cs_tp_v[lo20]) / np.maximum(1, c20_tp), np.nan)
    ma20_tp_prev = np.empty(n, dtype=np.float64)
    ma20_tp_prev[0] = np.nan
    ma20_tp_prev[1:] = ma20_tp[:-1]
    tacc_arr = np.where(
        np.isfinite(ma10_tp) & np.isfinite(ma20_tp_prev) & (ma20_tp_prev > 1e-6),
        np.clip(ma10_tp / ma20_tp_prev, 0.0, 10.0),
        1.0,
    )
    hh60_c_arr = _rolling_max_1d(c, 60)
    ll60_l_arr = _rolling_min_1d(l, 60)

    f02_stage_arr = np.zeros(n, dtype=np.int8)
    wave_active = False
    step_cnt = 0
    anchor_low = np.nan
    wave_start_px = np.nan
    last_cnt_nh = np.nan
    w_stage = 0
    w_gain = np.nan
    for k in range(n):
        stk = float(white[k]) if np.isfinite(white[k]) else np.nan
        ltk = float(yellow[k]) if np.isfinite(yellow[k]) else np.nan
        ck = float(c[k])
        lk = float(l[k])
        if not (np.isfinite(stk) and np.isfinite(ltk) and ltk > 0 and np.isfinite(ck)):
            continue
        hh60_ck = float(hh60_c_arr[k])
        deep_dd = np.isfinite(hh60_ck) and (hh60_ck > 0) and (ck <= hh60_ck * 0.80) and (ck < stk)
        reset = (ck < ltk) or (stk < ltk) or deep_dd
        if reset:
            wave_active = False
            step_cnt = 0
            anchor_low = min(anchor_low, lk) if np.isfinite(anchor_low) else lk
            wave_start_px = np.nan
            last_cnt_nh = np.nan
            w_stage = 0
            w_gain = np.nan
            continue
        if stk > ltk and ck >= ltk:
            if (not wave_active) and (ck >= stk):
                wave_active = True
                step_cnt = 1
                ll60_k = float(ll60_l_arr[k])
                base_px = min(anchor_low, lk) if np.isfinite(anchor_low) else (ll60_k if np.isfinite(ll60_k) else lk)
                wave_start_px = max(base_px, 1e-6)
                last_cnt_nh = nh_arr[k]
                anchor_low = np.nan
            elif wave_active:
                nhk = nh_arr[k]
                if np.isfinite(nhk):
                    if not np.isfinite(last_cnt_nh):
                        last_cnt_nh = nhk
                    elif nhk > last_cnt_nh * 1.03 and ck > last_cnt_nh:
                        step_cnt = min(step_cnt + 1, 9)
                        last_cnt_nh = nhk
        if wave_active and np.isfinite(wave_start_px) and wave_start_px > 0:
            w_gain = (ck / wave_start_px - 1.0) * 100.0
            tacc_k = float(tacc_arr[k])
            if (step_cnt >= 3) or (w_gain >= 55.0) or (step_cnt >= 2 and w_gain >= 35.0 and tacc_k >= 1.5):
                st_k = 3
            elif (step_cnt == 2) or (w_gain >= 25.0):
                st_k = 2
            else:
                st_k = 1
            f02_stage_arr[k] = st_k
            if k == n - 1:
                w_stage = st_k
    if np.isfinite(rec.get("dim_ywl_trend", np.nan)) and float(rec["dim_ywl_trend"]) <= 55.0:
        w_stage = 0
    rec["f02_wave_stage"] = int(w_stage)
    rec["f02_wave_step"] = int(step_cnt)
    rec["f02_wave_gain_pct"] = float(w_gain) if np.isfinite(w_gain) else np.nan
    rec["dim_ywl_bull_gated"] = compute_dim_ywl_bull_gated(
        rec["dim_ywl_trend"], rec["bias_w"], rec["f02_wave_stage"]
    )

    # 7.4 F04 过前 N 高防骗炮质量（风化天数>=10 + 前高下缩量横蓄 + 破后缩量回踩守住）
    if np.isfinite(nh_now) and nh_now > 0:
        nh_age = 1
        for k in range(n - 2, max(-1, n - 61), -1):
            if np.isfinite(nh_arr[k]) and abs(nh_arr[k] - nh_now) <= nh_now * 0.002:
                nh_age += 1
            else:
                break
        coil_cnt = 0
        for k in range(max(1, n - 5), n - 1):
            if (
                np.isfinite(nh_arr[k]) and nh_arr[k] > 0
                and nh_arr[k] * 0.95 <= c[k] <= nh_arr[k] * 1.005
                and np.isfinite(ma20_v_prev[k]) and np.isfinite(v_eff[k]) and v_eff[k] < ma20_v_prev[k]
            ):
                coil_cnt += 1
        retest = False
        for k in range(max(1, n - 6), n - 1):
            nhp = nh_arr[k - 1]
            if np.isfinite(nhp) and nhp > 0 and c[k] > nhp and c[k - 1] <= nhp:
                if c_now >= nhp * 0.985 and l[-1] <= nhp * 1.02 and np.isfinite(v_eff[-1]) and v_eff[-1] < ma5_v[-1]:
                    retest = True
                    break
        rec["f04_break_quality"] = float((1.0 if nh_age >= 10 else 0.0) + (1.0 if coil_cnt >= 2 else 0.0) + (1.0 if retest else 0.0))

    # 7.5 F05 上方套牢墙厚度（[n-120..n-2] 不含当日，典型价落在 [1.03*C, 1.15*C] 的累计换手率 %）
    lo5_w = max(0, n - 120)
    tp_win = (h[lo5_w : n - 1] + l[lo5_w : n - 1] + c[lo5_w : n - 1]) / 3.0
    tn_win = turn_p[lo5_w : n - 1]
    if np.sum(np.isfinite(tn_win)) >= 20 and np.isfinite(c_now) and c_now > 0:
        in_band = (tp_win >= c_now * 1.03) & (tp_win <= c_now * 1.15) & np.isfinite(tn_win)
        rec["f05_overhang_turn"] = float(np.sum(np.where(in_band, tn_win, 0.0)))

    # 7.6 F06 主力点火大阳成本锚（近 30 日不含当日）
    ig_idx = -1
    for k in range(max(1, n - 31), n - 1):
        if (
            np.isfinite(r1[k]) and r1[k] >= 5.0 and c[k] > o[k]
            and np.isfinite(ma20_v_prev[k]) and ma20_v_prev[k] > 0 and np.isfinite(v_eff[k]) and v_eff[k] >= 2.0 * ma20_v_prev[k]
        ):
            ig_idx = k
    if ig_idx >= 0:
        ig_mid = 0.5 * (float(o[ig_idx]) + float(c[ig_idx]))
        if ig_mid > 0:
            rec["f06_ignite_dist_mid"] = float((c_now / ig_mid - 1.0) * 100.0)
            rec["f06_ignite_hold_open"] = 1 if c_now >= float(o[ig_idx]) else 0

    # 7.7 F07 距前 N 高反弹空间（%）& 止损防线 2%-8% 甜蜜带
    if np.isfinite(nh_now) and nh_now > 0 and c_now > 0:
        rec["f07_room_to_nh"] = float((nh_now / c_now - 1.0) * 100.0)
    stop_candidates = [x for x in (nl_now, st_now, lt_now) if np.isfinite(x) and 0 < x < c_now]
    if stop_candidates and c_now > 0:
        best_stop = max(stop_candidates)
        s_dist = (c_now - best_stop) / c_now
        rec["f07_stop_sweet"] = bool(0.02 <= s_dist <= 0.08)

    # 7.8 F09 成交量红肥绿瘦比（近 20 日）
    m20v_now = float(ma20_v[-1])
    if np.isfinite(m20v_now) and m20v_now > 0:
        w20_c, w20_o, w20_v, w20_r = c[-20:], o[-20:], v_clean[-20:], r1[-20:]
        is_yg = w20_c > w20_o
        is_yn = w20_c < w20_o
        avg_yg = (float(np.sum(np.where(is_yg, w20_v, 0.0))) + m20v_now) / (float(np.sum(is_yg)) + 1.0)
        avg_yn = (float(np.sum(np.where(is_yn, w20_v, 0.0))) + m20v_now) / (float(np.sum(is_yn)) + 1.0)
        rg = float(np.clip(avg_yg / avg_yn, 0.2, 5.0)) if avg_yn > 0 else np.nan
        is_up = np.isfinite(w20_r) & (w20_r > 0)
        is_dn = np.isfinite(w20_r) & (w20_r < 0)
        avg_up = (float(np.sum(np.where(is_up, w20_v, 0.0))) + m20v_now) / (float(np.sum(is_up)) + 1.0)
        avg_dn = (float(np.sum(np.where(is_dn, w20_v, 0.0))) + m20v_now) / (float(np.sum(is_dn)) + 1.0)
        ud = float(np.clip(avg_up / avg_dn, 0.2, 5.0)) if avg_dn > 0 else np.nan
        if np.isfinite(rg) and np.isfinite(ud):
            rec["f09_breath_ratio"] = 0.5 * rg + 0.5 * ud

    # 7.9 F10 回调日下影暗接度（近 10 日）
    hl_rng = h[-10:] - l[-10:]
    clv10 = np.where(hl_rng > 1e-12, np.clip((c[-10:] - l[-10:]) / np.where(hl_rng > 1e-12, hl_rng, 1.0), 0.0, 1.0), 0.5)
    dn10 = np.isfinite(r1[-10:]) & (r1[-10:] < 0)
    rec["f10_down_clv_10d"] = float(np.mean(clv10[dn10])) if np.any(dn10) else float(np.mean(clv10))

    # 7.10 F11 极致地量 / 空头衰竭度（左侧专用）
    w60_m5 = ma5_v[max(0, n - 60) :]
    if len(w60_m5) >= 20 and np.isfinite(ma5_v[-1]):
        vol5_pct60 = float(np.mean(w60_m5 <= ma5_v[-1]))
        body_arr = np.abs(c - o)
        ma10_b = float(np.nanmean(body_arr[-10:]))
        b_shr = float(np.clip(body_arr[-1] / ma10_b, 0.0, 3.0)) if ma10_b > 1e-8 else 1.0
        rec["f11_bear_exhaust"] = (1.0 - vol5_pct60) * 0.6 + (1.0 - min(b_shr / 1.5, 1.0)) * 0.4

    # 7.11 严格因果 MACD (12, 26, 9) -> F14 底背离 & F15 右肩顶背离
    a12, a26, a9 = 2.0 / 13.0, 2.0 / 27.0, 2.0 / 10.0
    dif = np.empty(n, dtype=np.float64)
    hist = np.empty(n, dtype=np.float64)
    e12 = float(c[0])
    e26 = float(c[0])
    dea = 0.0
    dif[0] = 0.0
    hist[0] = 0.0
    return (
        a12, a26, a9, dea, dif,
        e12, e26, hist, ll60_l_arr, ma20_tp_prev,
        nh_arr, nh_now, nl_arr, nl_now, turn_frac_arr,
        w_stage,
    )

from . import paths as _paths
_paths.register_module(sys.modules[__name__])
