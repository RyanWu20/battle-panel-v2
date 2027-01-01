# -*- coding: utf-8 -*-
"""特征阶段一：黄白线/高位红线/F4c/V1/S1-S3/卫生与3-4阴量底座"""
from __future__ import annotations

import sys

import numpy as np

from .paths import _load_ywl_fn
from tools.perfect_chart.hygiene import classify_turnover_regime, compute_overhead_v20_at, detect_symmetric_distribution, diagnose_candles_and_centipede

def _v3_phase_01(c, code6, fsh, h, l, n, o, rec, v, ywl_fn):
    """特征子阶段 1（原 L1321-1617 原序切分，语句逐字保留）。"""


    if ywl_fn is None:
        ywl_fn = _load_ywl_fn()

    c_now = float(c[-1])
    ma20 = float(np.mean(c[-20:]))
    rec["above_ma20"] = bool(c_now > ma20)

    if c[-6] > 0:
        rec["ret_5d"] = (c_now / float(c[-6]) - 1.0) * 100.0
    if c[-11] > 0:
        rec["ret_10d"] = (c_now / float(c[-11]) - 1.0) * 100.0
    if c[-21] > 0:
        rec["ret_20d"] = (c_now / float(c[-21]) - 1.0) * 100.0

    # 1) 日频黄白线（仓内唯一实现）
    yellow_raw, white_raw = ywl_fn(c.tolist())
    yellow = np.array([np.nan if x is None else float(x) for x in yellow_raw], dtype=np.float64)
    white = np.array([np.nan if x is None else float(x) for x in white_raw], dtype=np.float64)
    st_now, lt_now = float(white[-1]), float(yellow[-1])
    rec["st_t1"] = st_now
    rec["lt_t1"] = lt_now

    # ATR20
    c_prev = np.empty(n, dtype=np.float64)
    c_prev[0] = np.nan
    c_prev[1:] = c[:-1]
    tr = np.where(
        np.isfinite(c_prev),
        np.maximum(h - l, np.maximum(np.abs(h - c_prev), np.abs(l - c_prev))),
        h - l,
    )
    atr20 = float(np.mean(tr[-20:]))

    if np.isfinite(st_now) and st_now > 0:
        bw = (c_now - st_now) / st_now * 100.0
        rec["bias_w"] = bw
        rec["m2b_bias18"] = bool(bw > 18.0)
        if np.isfinite(atr20) and atr20 > 1e-8:
            rec["bias_atr_w"] = (c_now - st_now) / atr20

    # M1_ywl_trend: 35*I[ST>LT] + 25*I[C>=LT] + 20*I[LT>=LT_{t-5}] + 20*I[ST>=ST_{t-5}]
    if (
        n >= 6
        and np.isfinite(lt_now)
        and np.isfinite(yellow[-6])
        and np.isfinite(st_now)
        and np.isfinite(white[-6])
    ):
        rec["dim_ywl_trend"] = (
            35.0 * float(st_now > lt_now)
            + 25.0 * float(c_now >= lt_now)
            + 20.0 * float(lt_now >= yellow[-6])
            + 20.0 * float(st_now >= white[-6])
        )
        if (
            st_now > lt_now
            and lt_now >= yellow[-6]
            and np.isfinite(rec["bias_w"])
            and -3.0 <= rec["bias_w"] <= 3.0
            and c_now >= 0.98 * lt_now
        ):
            rec["m4_ywl_pullback"] = True
    else:
        # 2026-12-15 Exp2 修复次新(<119根K线) MA114 预热不足假 50 分：改降级短中均线趋势，不再硬填 50
        rec["is_short_ipo"] = True
        if n >= 60 and np.isfinite(st_now) and np.isfinite(white[-6]):
            ma57_now = float(np.mean(c[-57:]))
            ma57_t5 = float(np.mean(c[-62:-5])) if n >= 62 else ma57_now
            rec["dim_ywl_trend"] = (
                35.0 * float(st_now > ma57_now)
                + 25.0 * float(c_now >= ma57_now)
                + 20.0 * float(ma57_now >= ma57_t5)
                + 20.0 * float(st_now >= white[-6])
            )
        else:
            rec["dim_ywl_trend"] = np.nan

    # 2) ZG 高位红线 M3a: dist120 < 10% & rise20 > 50%
    hi120 = float(np.max(h[-120:]))
    dist120 = ((hi120 / c_now - 1.0) * 100.0) if (hi120 > 0 and c_now > 0) else 999.0
    rise20 = rec["ret_20d"] if np.isfinite(rec["ret_20d"]) else 0.0
    rec["m3a_highpos"] = bool(dist120 < 10.0 and rise20 > 50.0)

    # 统一提前计算除权安全换手口径 v_eff / ma5_v / ma20_v / ma20_v_prev 与 is_20cm_stk（供 V1/P02/F04-F18 共享，fsh 缺失时自动回退 v）
    is_20cm_stk = str(code6).startswith(("300", "301", "688", "689"))
    tr_pct = np.where(np.isfinite(c_prev) & (c_prev > 0), tr / c_prev * 100.0, np.nan)
    r1 = np.where(np.isfinite(c_prev) & (c_prev > 0), (c / c_prev - 1.0) * 100.0, np.nan)
    if fsh is not None and len(fsh) == n:
        fsh_arr = np.asarray(fsh, dtype=np.float64)
        turn_p = np.where(np.isfinite(v) & np.isfinite(fsh_arr) & (fsh_arr > 0), v / fsh_arr * 100.0, np.nan)
    else:
        turn_p = np.full(n, np.nan, dtype=np.float64)
    use_turn_vol = bool(np.sum(np.isfinite(turn_p[-25:])) >= 15)
    v_eff = np.where(np.isfinite(turn_p) & (turn_p >= 0), turn_p, np.nan) if use_turn_vol else np.where(np.isfinite(v) & (v >= 0), v, np.nan)
    v_clean = np.where(np.isfinite(v_eff), v_eff, 0.0)
    cs_v = np.concatenate([[0.0], np.cumsum(v_clean)])
    idx_a = np.arange(n)
    lo5 = np.maximum(0, idx_a - 4)
    lo20 = np.maximum(0, idx_a - 19)
    ma5_v = (cs_v[idx_a + 1] - cs_v[lo5]) / np.maximum(1, idx_a - lo5 + 1)
    ma20_v = (cs_v[idx_a + 1] - cs_v[lo20]) / np.maximum(1, idx_a - lo20 + 1)
    ma20_v_prev = np.empty(n, dtype=np.float64)
    ma20_v_prev[0] = np.nan
    ma20_v_prev[1:] = ma20_v[:-1]

    # 3) 高位放量滞涨/长上影 3 日未收复 F4c（2026-12-19 放量锚统一除权安全 v_eff / ma20_v_prev，与 P02/V1/F17 同口径）
    f4c = False
    f4c_ago = -1
    for k in range(max(20, n - 3), n):
        w60_lo = max(0, k - 59)
        hh60_k = float(np.max(h[w60_lo : k + 1]))
        ll60_k = float(np.min(l[w60_lo : k + 1]))
        p60_k = ((c[k] - ll60_k) / (hh60_k - ll60_k) * 100.0) if (hh60_k > ll60_k) else 0.0
        r20_k = ((c[k] / c[k - 20] - 1.0) * 100.0) if (k >= 20 and c[k - 20] > 0) else 0.0
        avg20_v = float(ma20_v_prev[k]) if np.isfinite(ma20_v_prev[k]) else 0.0
        vr20_k = (float(v_eff[k]) / avg20_v) if (avg20_v > 0 and np.isfinite(v_eff[k])) else 0.0
        ret1_k = (c[k] / c[k - 1] - 1.0) if (k >= 1 and c[k - 1] > 0) else 0.0
        rng_k = float(h[k] - l[k])
        if rng_k > 1e-8:
            usr_k = (float(h[k]) - max(float(o[k]), float(c[k]))) / rng_k
            clv_k = (2.0 * float(c[k]) - float(h[k]) - float(l[k])) / rng_k
        else:
            usr_k, clv_k = 0.0, 0.0
        is_f4b_k = (
            (p60_k >= 70.0 or r20_k >= 20.0)
            and vr20_k >= 2.0
            and ((usr_k >= 0.45 and ret1_k < 0.04) or (ret1_k <= 0.01 and clv_k <= -0.40))
        )
        if is_f4b_k and c_now < float(h[k]):
            f4c = True
            f4c_ago = (n - 1) - k
    rec["f4c_stall3d"] = f4c

    # 4) 修正版 V1（仅作橙色风险提示，不封顶）：60 根内除权安全天量巨阴（10cm<-5% / 20cm<-7%）后未收复
    start_v1 = max(20, n - 60)
    v1_body_th = -7.0 if is_20cm_stk else -5.0
    for i in range(start_v1, n):
        avg20_i = float(ma20_v_prev[i]) if np.isfinite(ma20_v_prev[i]) else 0.0
        vi = float(v_eff[i]) if np.isfinite(v_eff[i]) else 0.0
        if avg20_i <= 0 or o[i] <= 0:
            continue
        body_ret = (float(c[i]) / float(o[i]) - 1.0) * 100.0
        if vi > avg20_i * 2.5 and body_ret < v1_body_th:
            top = max(float(o[i]), float(c[i]))
            max_after = float(np.max(c[i + 1 :])) if (i + 1 < n) else float(c[i])
            if max_after < top:
                rec["v1_unreclaimed"] = True
                break

    # 5) 零权重形态标签：S1 近压蓄势 / S2 突破慎追 / S3 破后缩量回踩（严格因果）
    def _upper_resist_at(idx: int) -> float:
        if idx < 25:
            return np.nan
        # 箱体检测（20日横盘振幅<=18%且净位移/振幅<=0.55）
        b_hi = float(np.max(h[idx - 20 : idx]))
        b_lo = float(np.min(l[idx - 20 : idx]))
        amp = (b_hi - b_lo) / b_lo if b_lo > 0 else 1.0
        net = abs(float(c[idx - 1]) / float(c[idx - 20]) - 1.0) if c[idx - 20] > 0 else 1.0
        if amp <= 0.18 and (amp > 1e-6 and net / amp <= 0.55):
            return b_hi
        # 否则用 [idx-60, idx-5] 严格截断前高
        lo_i = max(0, idx - 60)
        hi_i = max(lo_i + 1, idx - 4)
        return float(np.max(h[lo_i:hi_i]))

    u_now = _upper_resist_at(n - 1)
    avg20_now = float(np.mean(v[n - 21 : n - 1]))
    rng_now = float(h[-1] - l[-1])
    usr_now = ((float(h[-1]) - max(float(o[-1]), c_now)) / rng_now) if rng_now > 1e-8 else 0.0
    ret1_now = (c_now / float(c[-2]) - 1.0) if c[-2] > 0 else 0.0

    if np.isfinite(u_now) and u_now > 0:
        d_res = (u_now - c_now) / u_now
        if c_now <= u_now and 0.0 <= d_res <= 0.04:
            if ret1_now < 0.02 or usr_now >= 0.35 or (avg20_now > 0 and float(v[-1]) < 1.2 * avg20_now):
                rec["s1_near_resist"] = True
        if (
            c_now > u_now
            and float(c[-2]) <= u_now * 1.01
            and (c_now - u_now) / u_now <= 0.07
            and avg20_now > 0
            and float(v[-1]) / avg20_now >= 1.35
            and c_now > float(o[-1])
            and usr_now < 0.35
        ):
            rec["s2_valid_breakout"] = True

    # S3: 近 [t-12, t-2] 存在有效突破日 k，此后不破 0.985*u_k 且当日缩量贴近上沿
    if not rec["s2_valid_breakout"] and n >= 35:
        for k in range(n - 3, max(24, n - 14), -1):
            uk = _upper_resist_at(k)
            if not (np.isfinite(uk) and uk > 0):
                continue
            avg20_k = float(np.mean(v[k - 20 : k]))
            rng_k = float(h[k] - l[k])
            usr_k = ((float(h[k]) - max(float(o[k]), float(c[k]))) / rng_k) if rng_k > 1e-8 else 0.0
            is_brk_k = (
                float(c[k]) > uk
                and float(c[k - 1]) <= uk * 1.01
                and (float(c[k]) - uk) / uk <= 0.07
                and avg20_k > 0
                and float(v[k]) / avg20_k >= 1.35
                and float(c[k]) > float(o[k])
                and usr_k < 0.35
            )
            if not is_brk_k:
                continue
            min_c_after = float(np.min(c[k + 1 :]))
            if (
                min_c_after >= uk * 0.985
                and c_now >= uk * 0.99
                and c_now <= uk * 1.05
                and float(v[-1]) <= 0.75 * float(v[k])
            ):
                rec["s3_breakout_pullback"] = True
                break

    # 6) v4 Z 哥严格因果特征（低波死鱼 / 蜈蚣图 / 3/4阴量假突破 / 换手发散 / 60日翻倍；S1 统一由下方新版 P02 产出）
    if np.sum(np.isfinite(tr_pct[-20:])) >= 15:
        rec["atr20_pct"] = float(np.nanmean(tr_pct[-20:]))
    ll20 = float(np.nanmin(l[-20:]))
    hh20 = float(np.nanmax(h[-20:]))
    if np.isfinite(ll20) and ll20 > 0:
        rec["amp20_pct"] = float((hh20 - ll20) / ll20 * 100.0)
    if np.sum(np.isfinite(r1[-20:])) >= 15:
        rec["max1d_ret_20d"] = float(np.nanmax(r1[-20:]))
    if np.sum(np.isfinite(turn_p[-20:])) >= 10:
        rec["turn20_mean"] = float(np.nanmean(turn_p[-20:]))

    atr20_p = rec["atr20_pct"]
    amp20_p = rec["amp20_pct"]
    m1d_p = rec["max1d_ret_20d"]
    t20m_p = rec["turn20_mean"]
    cond_df1 = np.isfinite(atr20_p) and np.isfinite(amp20_p) and (atr20_p < 2.8) and (amp20_p < 15.0)
    cond_df2 = np.isfinite(m1d_p) and np.isfinite(t20m_p) and (m1d_p < 3.5) and (t20m_p < 0.80)
    rec["is_dead_fish"] = bool(cond_df1 or cond_df2)
    # 2026-12-19 F：低波稳爬子集（is_dead_fish 不变、69.9 封顶不变，仅拆语义）——n>=121、120日收涨、多头排列 c>MA60>MA120
    _ma60_n, _ma120_n = (float(np.mean(c[-60:])) if n >= 60 else np.nan), (float(np.mean(c[-120:])) if n >= 120 else np.nan)
    rec["is_low_vol_trend"] = bool(
        rec["is_dead_fish"]
        and n >= 121
        and c_now > float(c[-121])
        and np.isfinite(_ma60_n) and np.isfinite(_ma120_n)
        and _ma60_n > 0.0 and _ma120_n > 0.0
        and c_now > _ma60_n > _ma120_n
    )

    # 6.2 蜈蚣图 + 对称派发 + 分级天量派发 + 上方套牢墙（统一复用 chart_hygiene_lib SSOT；保留 centipede_score/is_centipede 10日 C_tight 对拍）
    _hyg_cd = diagnose_candles_and_centipede(o, h, l, c, v, n - 1, is_20cm=is_20cm_stk)
    _hyg_dt = detect_symmetric_distribution(o, h, l, c, v, n - 1, is_20cm=is_20cm_stk)
    _hyg_tn = classify_turnover_regime(
        o, h, l, c, v, turn_p, n - 1, is_20cm=is_20cm_stk,
        yellow_t=float(yellow[-1]) if np.isfinite(yellow[-1]) else None,
    )
    _hyg_ov = compute_overhead_v20_at(o, h, l, c, v, n - 1)
    rec["centipede_score"] = _hyg_cd["centipede_score_10d"]
    rec["is_centipede"] = _hyg_cd["is_centipede_10d"]
    rec["is_centipede_habit"] = _hyg_cd["is_centipede_habit"]
    rec["centipede_label"] = _hyg_cd["centipede_label"]
    rec["dist_cool_20d"] = _hyg_dt["dist_cool_20d"]
    rec["rev_cannon_cool_30d"] = _hyg_dt["rev_cannon_cool_30d"]
    rec["turn_regime"] = _hyg_tn["regime"]
    rec["turn_regime_label"] = _hyg_tn["label"]
    rec["overhead_v20"] = _hyg_ov["overhead_v20"] if _hyg_ov["overhead_v20"] is not None else np.nan
    rec["overhead_high"] = _hyg_ov["overhead_high"]

    # 6.3 四分之三阴量假突破（当日 & 近 3 日未收复）
    rec["is_34_yin_trap"] = bool(
        np.isfinite(r1[-2])
        and (r1[-2] >= 3.0)
        and (c[-2] > o[-2])
        and (c_now < o[-1])
        and (v[-1] > 0.75 * v[-2])
    )
    trap_3d = False
    for k in range(max(2, n - 3), n):
        is_34_k = (
            np.isfinite(r1[k - 1])
            and (r1[k - 1] >= 3.0)
            and (c[k - 1] > o[k - 1])
            and (c[k] < o[k])
            and (v[k] > 0.75 * v[k - 1])
        )
        if is_34_k and (k == n - 1 or c_now < max(float(o[k]), float(c[k]))):
            trap_3d = True
            break
    rec["is_34_yin_trap_3d"] = bool(trap_3d)

    # 6.4 S1 顶部放量长阴（2026-12-15 PIT 实证统一至下方新版 P02 S1：脱离成本区 + 斜率加速 + 除权安全 v_eff + 10/20cm，消除双口径打架）

    # 6.5 换手发散（10日累计 & Z 哥正本近30日最近3根大阳线换手和，缺失 fail-safe 放行）
    if np.sum(np.isfinite(turn_p[-10:])) >= 5:
        t10 = float(np.nansum(turn_p[-10:]))
        rec["turn_10d"] = t10
        rec["turn_ok_38"] = bool(t10 < 38.0)
    w30_lo = max(1, n - 30)
    big_yang_idx = [i for i in range(w30_lo, n) if np.isfinite(r1[i]) and r1[i] >= 3.0 and c[i] > o[i]]
    return (
        amp20_p, big_yang_idx, c_now, c_prev, f4c_ago,
        idx_a, is_20cm_stk, lo20, lt_now, ma20_v,
        ma20_v_prev, ma5_v, r1, st_now, turn_p,
        v_clean, v_eff, white, yellow,
    )

from . import paths as _paths
_paths.register_module(sys.modules[__name__])
