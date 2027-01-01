# -*- coding: utf-8 -*-
"""250 日压制与顶底互换（SR250 + CYQ 筹码峰）特征计算"""
from __future__ import annotations

import sys
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np

from .primitives import fast_cyq_250

def compute_sr250_and_flip(
    o: np.ndarray,
    h: np.ndarray,
    l: np.ndarray,
    c: np.ndarray,
    turn_frac: np.ndarray,
    ma20_turn_prev: np.ndarray,
    st_now: float,
    lt_now: float,
    lt_t5: float,
    nl_now: float,
    nh_now: float,
    atr20_pct: float,
    is_20cm: bool,
    trap_veto: bool,
    cyq_bins: int = 64,
    rr_min: float = 1.0,
    win_min: float = 0.50,
) -> Dict[str, Any]:
    """250日因果 N 型高点/筹码密集峰压制 + 突破回踩不破「顶底互换」识别 + v6.1 防线/过前高门控。"""
    n = len(c)
    c_now = float(c[-1]) if n else np.nan
    atr = (atr20_pct / 100.0) if (np.isfinite(atr20_pct) and atr20_pct > 0) else 0.04
    cyq = fast_cyq_250(o, h, l, c, turn_frac, bins=cyq_bins)
    win_v = cyq["winner"]
    ov15_v = cyq["over_15"]
    poc_v = cyq["poc"]
    cyq_over_p = cyq["over_peak"]
    cyq_sup_p = cyq["sup_peak"]

    # 1) 因果 L=5 250日 N 型高点（最晚确认于 n-6，零前视）+ 250日最高点
    s0 = max(0, n - 250)
    pk_list: List[Tuple[float, int]] = []
    prom_thr = max(0.05, 1.2 * atr)
    for m in range(max(s0 + 5, 5), max(s0 + 5, n - 5)):
        hm = float(h[m])
        if not np.isfinite(hm) or hm <= 0:
            continue
        if hm >= float(np.nanmax(h[m - 5 : m + 6])) - 1e-6:
            min_l = float(np.nanmin(l[m - 5 : m + 6]))
            if (hm - min_l) / hm >= prom_thr:
                pk_list.append((hm, m))
    if n - 3 > s0:
        sl_h = h[s0 : n - 2]
        if np.any(np.isfinite(sl_h)):
            pk_list.append((float(np.nanmax(sl_h)), s0 + int(np.nanargmax(sl_h))))

    # 聚类相近高点
    clust_tol = max(0.025, 0.5 * atr)
    zones: List[Tuple[float, int]] = []
    for pv, pm in sorted(pk_list, key=lambda x: x[0]):
        if zones and abs(pv - zones[-1][0]) / max(zones[-1][0], 1e-6) <= clust_tol:
            zones[-1] = (max(zones[-1][0], pv), max(zones[-1][1], pm))
        else:
            zones.append((pv, pm))

    # 2) 最近头顶压制（黄线 / 250日N高 / CYQ筹码峰）
    npeak_over = np.nan
    for pv, _pm in zones:
        if pv > c_now * 1.005:
            if not np.isfinite(npeak_over) or pv < npeak_over:
                npeak_over = pv
    best_over = np.nan
    over_src = ""
    if np.isfinite(lt_now) and lt_now > c_now:
        best_over, over_src = lt_now, "yellow"
    if np.isfinite(npeak_over) and (not np.isfinite(best_over) or npeak_over < best_over):
        best_over, over_src = npeak_over, "npeak250"
    if np.isfinite(cyq_over_p) and (not np.isfinite(best_over) or cyq_over_p < best_over):
        best_over, over_src = cyq_over_p, "cyq_peak"
    d_overhead = ((best_over - c_now) / c_now) if (np.isfinite(best_over) and c_now > 0) else 0.50
    heavy_wall = bool(np.isfinite(win_v) and np.isfinite(ov15_v) and (win_v < 0.45) and (ov15_v >= 0.35))

    # 3) 有效突破 -> 缩量回踩不破「顶底互换」
    brk_m = 0.015 if is_20cm else 0.010
    hold_tol = 0.020 if is_20cm else 0.015
    hi_band = 1.10 if is_20cm else 1.08
    flip_hold = False
    flipped_sup = np.nan
    above_lt = bool(np.isfinite(lt_now) and np.isfinite(c_now) and c_now >= lt_now)
    lt_not_fall = bool(np.isfinite(lt_now) and np.isfinite(lt_t5) and lt_now >= 0.995 * lt_t5)

    if above_lt and n >= 10:
        cand_R: List[Tuple[float, int]] = []
        for pv, pm in zones:
            if pv * 0.995 <= c_now <= pv * hi_band:
                cand_R.append((pv, pm))
        if np.isfinite(cyq_sup_p) and np.isfinite(win_v) and win_v >= 0.65 and (cyq_sup_p * 0.995 <= c_now <= cyq_sup_p * hi_band):
            if np.any(c[max(0, n - 31) : max(1, n - 2)] < 0.985 * cyq_sup_p):
                cand_R.append((cyq_sup_p, max(0, n - 31)))

        for R, zm in cand_R:
            k_start = max(zm + 5, n - 26, 1)
            k_end = n - 1  # k <= n-2
            for k in range(k_end - 1, k_start - 1, -1):
                hk, lk, ok, ck = float(h[k]), float(l[k]), float(o[k]), float(c[k])
                usr_k = (hk - max(ok, ck)) / max(hk - lk, 1e-6) if hk > lk else 0.0
                if float(c[k - 1]) <= 1.01 * R and ck > R * (1.0 + brk_m) and ck > ok and usr_k < 0.38:
                    mtk = float(ma20_turn_prev[k]) if np.isfinite(ma20_turn_prev[k]) else np.nan
                    tk = float(turn_frac[k]) if np.isfinite(turn_frac[k]) else 0.0
                    vol_ok = np.isfinite(mtk) and mtk > 0 and tk >= 1.30 * mtk
                    two_close_ok = (k + 1 < n) and (float(c[k + 1]) > R * (1.0 + brk_m))
                    if not (vol_ok or two_close_ok):
                        continue
                    post_c = c[k + 1 :]
                    if len(post_c) == 0 or float(np.nanmin(post_c)) < R * (1.0 - hold_tol):
                        continue
                    low5 = float(np.nanmin(l[max(k + 1, n - 5) :]))
                    if low5 > R * (1.0 + max(0.025, 0.55 * atr)):
                        continue
                    t_now = float(turn_frac[-1]) if np.isfinite(turn_frac[-1]) else 0.0
                    t_prev = float(turn_frac[-2]) if (n >= 2 and np.isfinite(turn_frac[-2])) else t_now
                    t_rec = t_now if (n - 1 == k + 1) else min(t_now, 0.5 * (t_now + t_prev))
                    if tk <= 0 or t_rec <= 0.85 * tk:
                        if not np.isfinite(flipped_sup) or R > flipped_sup:
                            flipped_sup = R
                            flip_hold = True
                        break

    # 4) v6.1 防线舒服 (f07_stop_sweet_v61, Exp1 G10: win>=50%, rr>=1.0, 10/20cm 均衡)
    bull_ma = bool(above_lt and np.isfinite(st_now) and (st_now > lt_now) and lt_not_fall)
    sup_cands: List[Tuple[float, bool]] = []
    if flip_hold and np.isfinite(flipped_sup):
        sup_cands.append((flipped_sup, True))
    if bull_ma and np.isfinite(st_now) and st_now < c_now:
        sup_cands.append((st_now, False))
    if bull_ma and np.isfinite(lt_now) and lt_now <= c_now:
        sup_cands.append((lt_now, True))
    if above_lt and np.isfinite(cyq_sup_p) and cyq_sup_p < c_now and np.isfinite(win_v) and win_v >= 0.55:
        sup_cands.append((cyq_sup_p, False))
    if bull_ma and np.isfinite(nl_now) and nl_now < c_now:
        sup_cands.append((nl_now, False))

    f07_v61 = False
    if sup_cands and above_lt and (not heavy_wall) and (not trap_veto) and np.isfinite(win_v) and win_v >= win_min:
        best_sup, is_flip_or_y = (flipped_sup, True) if (flip_hold and np.isfinite(flipped_sup)) else max(sup_cands, key=lambda x: x[0])
        s_dist = (c_now - best_sup) / c_now
        max_d = min(0.10 if is_20cm else 0.08, 1.8 * atr)
        lo_d = -0.005 if is_flip_or_y else max(0.01, 0.30 * atr)
        min_denom = max(max(s_dist, 0.0), 0.035 if is_20cm else 0.025)
        if lo_d <= s_dist <= max_d and d_overhead >= max(0.06, rr_min * min_denom):
            f07_v61 = True

    # 5) v6.1 蓄势过前高 (f04_break_qual_v61, Exp1c: 250日邻近缩量横蓄或顶底互换, 禁假突破)
    fake_brk_5d = False
    if np.isfinite(nh_now) and nh_now > 0:
        for kk in range(max(0, n - 5), n):
            if float(h[kk]) > 1.005 * nh_now and float(c[kk]) < nh_now:
                fake_brk_5d = True
                break
    target_r = npeak_over if np.isfinite(npeak_over) else nh_now
    coil_lo_m = 0.93 if is_20cm else 0.95
    coil_ok = False
    if np.isfinite(target_r) and target_r > 0 and (coil_lo_m * target_r <= c_now <= 1.03 * target_r):
        c_cnt = 0
        for kk in range(max(0, n - 5), n):
            mtk = float(ma20_turn_prev[kk]) if np.isfinite(ma20_turn_prev[kk]) else np.nan
            tk = float(turn_frac[kk]) if np.isfinite(turn_frac[kk]) else np.nan
            if np.isfinite(mtk) and np.isfinite(tk) and tk < mtk and (coil_lo_m * target_r <= float(c[kk]) <= 1.03 * target_r):
                c_cnt += 1
        coil_ok = c_cnt >= 2
    f04_v61 = bool(above_lt and lt_not_fall and (not heavy_wall) and (not trap_veto) and (not fake_brk_5d) and (flip_hold or coil_ok))

    return {
        "cyq_winner": round(float(win_v), 4) if np.isfinite(win_v) else np.nan,
        "cyq_poc": round(float(poc_v), 2) if np.isfinite(poc_v) else np.nan,
        "cyq_overhang_15": round(float(ov15_v), 4) if np.isfinite(ov15_v) else np.nan,
        "sr250_d_overhead": round(float(d_overhead), 4) if np.isfinite(d_overhead) else np.nan,
        "sr250_overhead_src": over_src,
        "support_flip_hold": bool(flip_hold),
        "flipped_support": round(float(flipped_sup), 2) if np.isfinite(flipped_sup) else np.nan,
        "f07_stop_sweet_v61": bool(f07_v61),
        "f04_break_qual_v61": bool(f04_v61),
        "is_short_hist": bool(n < 250),
    }

from . import paths as _paths
_paths.register_module(sys.modules[__name__])
