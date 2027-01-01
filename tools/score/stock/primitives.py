# -*- coding: utf-8 -*-
"""个股打分共享原语：滚动均线/极值/筹码峰、横截面分位、AMV/冷静分支柱与代码分类"""
from __future__ import annotations

import sys
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np
import pandas as pd

def is_st_name(name: str) -> bool:
    """判定 ST / *ST / 退市警示股（与 stock_names.json 195 只口径一致）。"""
    s = str(name or "").strip()
    if not s:
        return False
    return ("ST" in s.upper()) or ("退" in s)


def classify_mcap_tier(
    mcap_yi: Optional[float],
    bounds: Optional[Dict[str, float]] = None,
) -> int:
    """市值分档唯一纯函数（0=<40亿, 1=40-150亿中小盘, 2>=150亿大中盘中军；缺失/非正返回0）。"""
    if mcap_yi is None:
        return MCAP_TIER_SMALL
    try:
        val = float(mcap_yi)
    except (TypeError, ValueError):
        return MCAP_TIER_SMALL
    if not np.isfinite(val) or val <= 0.0:
        return MCAP_TIER_SMALL
    mid_min = float((bounds or {}).get("mid_min", 40.0))
    large_min = float((bounds or {}).get("large_min", 150.0))
    if val >= large_min:
        return MCAP_TIER_LARGE_CORE
    if val >= mid_min:
        return MCAP_TIER_MID_SMALL
    return MCAP_TIER_SMALL


def pct_rank(s: pd.Series) -> pd.Series:
    v = pd.to_numeric(s, errors="coerce")
    n = int(v.notna().sum())
    if n < MIN_XS:
        return pd.Series(np.nan, index=s.index, dtype="float64")
    r = v.rank(method="average", na_option="keep")
    return (r - 1.0) / float(n - 1) * 100.0


def compute_dim_ywl_bull_gated(
    dim_ywl_trend: Any,
    bias_w: Any,
    wave_stage: int,
    tau_lo: float = 4.0,
    tau_hi: float = 12.0,
    s_bear: float = 30.0,
) -> float:
    """严格因果非追高多头门控分（基于 {35,25,20,20} 子集和双射 + 乖离冷静门控，绝不改动 dim_ywl_trend）。"""
    if dim_ywl_trend is None:
        return np.nan
    try:
        ywl_f = float(dim_ywl_trend)
    except (TypeError, ValueError):
        return np.nan
    if not np.isfinite(ywl_f):
        return np.nan

    ywl_int = int(round(ywl_f))
    ws_int = int(wave_stage) if wave_stage is not None else 0
    if ywl_int in (80, 100):
        s_struct = 100.0 if ws_int in (1, 2) else 85.0
    elif ywl_int == 60:
        s_struct = 70.0
    elif ywl_int in (35, 55, 75):
        s_struct = 65.0
    elif ywl_int == 0:
        # 2026-12-15 深度回测修正：四项全空头不得高于部分多头(s_bear=30.0)
        s_struct = float(s_bear)
    elif ywl_int in (20, 25, 40, 45, 65):
        s_struct = float(s_bear)
    else:
        s_struct = 50.0

    bw_f = np.nan
    if bias_w is not None:
        try:
            bw_f = float(bias_w)
        except (TypeError, ValueError):
            bw_f = np.nan
    if np.isfinite(bw_f):
        g_calm = 1.0 - float(np.clip((bw_f - float(tau_lo)) / max(float(tau_hi) - float(tau_lo), 1e-6), 0.0, 1.0))
    else:
        g_calm = 0.5
    return float(50.0 + g_calm * max(s_struct - 50.0, 0.0) - max(50.0 - s_struct, 0.0))


def compute_cs_ols_neg_resid_pct_rank_by_mcap(
    amv_log20: pd.Series,
    ret20: pd.Series,
    valid_mask: pd.Series,
    mcap_tier: pd.Series,
    min_n: int = 15,
    mcap_valid: Optional[pd.Series] = None,
    winsor: bool = True,
) -> pd.Series:
    """严格因果当日分市值档截面 OLS（amv_log20 ~ ret20，1%-99% 缩尾）负残差百分位（档内样本不足或缺失市值时回退全市场当日截面）。"""
    amv_s = pd.to_numeric(amv_log20, errors="coerce")
    ret_s = pd.to_numeric(ret20, errors="coerce")
    vm = valid_mask.reindex(amv_s.index).fillna(False).astype(bool)
    mt_raw = pd.to_numeric(mcap_tier.reindex(amv_s.index), errors="coerce")
    if mcap_valid is not None:
        mt_ok = mcap_valid.reindex(amv_s.index).fillna(False).astype(bool) & mt_raw.notna()
    else:
        mt_ok = mt_raw.notna()
    mt = mt_raw.fillna(-1).astype(int)
    m_all = vm & np.isfinite(amv_s) & np.isfinite(ret_s)

    def _fit_rank(mask_g: pd.Series) -> pd.Series:
        x = ret_s.loc[mask_g].to_numpy(dtype=np.float64)
        y = amv_s.loc[mask_g].to_numpy(dtype=np.float64)
        if winsor and len(x) >= 20:
            x_lo, x_hi = np.percentile(x, [1.0, 99.0])
            y_lo, y_hi = np.percentile(y, [1.0, 99.0])
            x_fit = np.clip(x, x_lo, x_hi)
            y_fit = np.clip(y, y_lo, y_hi)
        else:
            x_fit, y_fit = x, y
        xm, ym = float(x_fit.mean()), float(y_fit.mean())
        denom = float(np.sum((x_fit - xm) ** 2))
        b = float(np.sum((x_fit - xm) * (y_fit - ym)) / denom) if denom > 1e-12 else 0.0
        a = ym - b * xm
        neg_res = pd.Series(-(y - (a + b * x)), index=amv_s.index[mask_g], dtype="float64")
        r = neg_res.rank(method="average")
        return (r - 1.0) / float(max(len(r) - 1, 1)) * 100.0

    out = pd.Series(np.nan, index=amv_s.index, dtype="float64")
    if int(m_all.sum()) >= MIN_XS:
        out.loc[m_all] = _fit_rank(m_all)

    for mt_v in (MCAP_TIER_SMALL, MCAP_TIER_MID_SMALL, MCAP_TIER_LARGE_CORE):
        m = m_all & mt_ok & (mt == mt_v)
        if int(m.sum()) >= int(min_n):
            out.loc[m] = _fit_rank(m)
    return out


def compute_dim_calm_v7_by_mcap(
    dim_pos_calm: pd.Series,
    delta_bias: pd.Series,
    valid_mask: pd.Series,
    mcap_tier: pd.Series,
    alpha: float = 0.45,
    min_n: int = 15,
    mcap_valid: Optional[pd.Series] = None,
    rank_method: str = "max",
    clean_fallback: bool = True,
) -> Tuple[pd.Series, pd.Series]:
    """统一正交冷静分（alpha * pos_calm + (1-alpha) * bias_100）及其当日分市值档截面百分位（默认 method='max' 消除饱和并列天花板，档内不足回退全市场百分位）。"""
    pc = pd.to_numeric(dim_pos_calm, errors="coerce")
    db = pd.to_numeric(delta_bias.reindex(pc.index), errors="coerce").fillna(0.0)
    vm = valid_mask.reindex(pc.index).fillna(False).astype(bool)
    mt_raw = pd.to_numeric(mcap_tier.reindex(pc.index), errors="coerce")
    if mcap_valid is not None:
        mt_ok = mcap_valid.reindex(pc.index).fillna(False).astype(bool) & mt_raw.notna()
    else:
        mt_ok = mt_raw.notna()
    mt = mt_raw.fillna(-1).astype(int)
    bias_100 = 100.0 + (100.0 / 12.0) * db
    m_fin = vm & np.isfinite(pc)
    calm_raw = pd.Series(
        np.where(m_fin, np.clip(float(alpha) * pc + (1.0 - float(alpha)) * bias_100, 0.0, 100.0), np.nan),
        index=pc.index,
        dtype="float64",
    )

    def _rank_pct(ser: pd.Series, method: str) -> pd.Series:
        r = ser.rank(method=method)
        return (r - 1.0) / float(max(len(r) - 1, 1)) * 100.0

    if clean_fallback and int(m_fin.sum()) >= MIN_XS:
        out = pd.Series(np.nan, index=pc.index, dtype="float64")
        out.loc[m_fin] = _rank_pct(calm_raw.loc[m_fin], rank_method)
    else:
        out = calm_raw.copy()

    for mt_v in (MCAP_TIER_SMALL, MCAP_TIER_MID_SMALL, MCAP_TIER_LARGE_CORE):
        m = m_fin & mt_ok & (mt == mt_v)
        if int(m.sum()) >= int(min_n):
            out.loc[m] = _rank_pct(calm_raw.loc[m], rank_method)
    return calm_raw, out


def is_hs_a_code6(code6: str) -> bool:
    """沪深全 A 剔北交（复用 bj_scope.is_hs_a + SH 60/68 / SZ 00/30 校验）。"""
    c = str(code6 or "").strip()
    if len(c) != 6 or not c.isdigit():
        return False
    if str(TOOLS) not in sys.path:
        sys.path.insert(0, str(TOOLS))
    try:
        import bj_scope  # noqa: E402
        if not bj_scope.is_hs_a(c):
            return False
    except Exception:
        pass
    return c.startswith(("60", "68", "00", "30"))


def is_20cm_code(code6: str) -> bool:
    """判断是否为 20cm 涨跌停板块（创业板 300/301 或科创板 688/689）。"""
    c = str(code6 or "").strip().split(".")[0]
    return c.startswith(("30", "68"))


def _compute_causal_n_structure(
    h: np.ndarray, l: np.ndarray
) -> Tuple[np.ndarray, np.ndarray]:
    """严格因果 5 根分型确认的前 N 高 / 前 N 低序列（在 bar k 仅使用 <= k 数据，零未来函数）。"""
    n = len(h)
    nh = np.full(n, np.nan, dtype=np.float64)
    nl = np.full(n, np.nan, dtype=np.float64)
    cur_nh = np.nan
    cur_nl = np.nan
    for k in range(4, n):
        m = k - 2
        if h[m] > h[m - 1] and h[m] > h[m + 1] and h[m] >= h[m - 2] and h[m] >= h[m + 2]:
            cur_nh = float(h[m])
        if l[m] < l[m - 1] and l[m] < l[m + 1] and l[m] <= l[m - 2] and l[m] <= l[m + 2]:
            cur_nl = float(l[m])
        nh[k] = cur_nh
        nl[k] = cur_nl
    return nh, nl


def _tdx_sma_1d(arr: np.ndarray, period: int, weight: int = 1) -> np.ndarray:
    """通达信 SMA(X, N, M) 严格因果 1D 递推（首有效值初始化，零未来函数）。"""
    n = len(arr)
    out = np.full(n, np.nan, dtype=np.float64)
    cur = np.nan
    alpha = float(weight) / float(period)
    beta = 1.0 - alpha
    for k in range(n):
        xk = float(arr[k])
        if not np.isfinite(xk):
            continue
        if not np.isfinite(cur):
            cur = xk
        else:
            cur = alpha * xk + beta * cur
        out[k] = cur
    return out


def _rolling_max_1d(arr: np.ndarray, win: int) -> np.ndarray:
    """严格因果 1D 滚动最大值（向量化 C 内核，忽略 NaN，窗口全 NaN 返回 NaN）。"""
    n = len(arr)
    if n == 0:
        return np.empty(0, dtype=np.float64)
    w = min(int(win), n)
    fin = np.isfinite(arr)
    safe = np.where(fin, arr, -np.inf)
    out = np.empty(n, dtype=np.float64)
    out[: w - 1] = np.maximum.accumulate(safe[: w - 1])
    if n >= w:
        sw = np.lib.stride_tricks.sliding_window_view(safe, w)
        out[w - 1 :] = sw.max(axis=1)
    return np.where(np.isfinite(out), out, np.nan)


def _rolling_min_1d(arr: np.ndarray, win: int) -> np.ndarray:
    """严格因果 1D 滚动最小值（向量化 C 内核，忽略 NaN，窗口全 NaN 返回 NaN）。"""
    n = len(arr)
    if n == 0:
        return np.empty(0, dtype=np.float64)
    w = min(int(win), n)
    fin = np.isfinite(arr)
    safe = np.where(fin, arr, np.inf)
    out = np.empty(n, dtype=np.float64)
    out[: w - 1] = np.minimum.accumulate(safe[: w - 1])
    if n >= w:
        sw = np.lib.stride_tricks.sliding_window_view(safe, w)
        out[w - 1 :] = sw.min(axis=1)
    return np.where(np.isfinite(out), out, np.nan)


def _compute_p01_healthy_waves_last(
    h: np.ndarray, l: np.ndarray, v: np.ndarray, lt: np.ndarray
) -> int:
    """严格因果 1D 近 90 日健康 N 波计数（仅内部供 P13 砖形N型起跳判定，不进打分/徽章）。"""
    n = len(h)
    if n < 5:
        return 0
    v_safe = np.where(np.isfinite(v), v, 0.0)
    v_cs = np.cumsum(v_safe)

    piv_type = 0  # 0=未初始化, 1=低点, 2=高点
    piv_k = -1
    piv_px = np.nan

    pend_up_valid = False
    pend_up_low = np.nan
    pend_up_high = np.nan
    pend_up_avgv = np.nan
    pend_up_peakv = np.nan

    w_end_k = [-999, -999, -999, -999]
    w_healthy = [False, False, False, False]

    for k in range(4, n):
        m = k - 2
        hm = float(h[m])
        lm = float(l[m])
        tc = (
            np.isfinite(hm)
            and hm >= h[m - 2] and hm >= h[m - 1] and hm >= h[m + 1] and hm >= h[m + 2]
            and (hm > h[m - 1] or hm > h[m + 1])
        )
        bc = (
            np.isfinite(lm)
            and lm <= l[m - 2] and lm <= l[m - 1] and lm <= l[m + 1] and lm <= l[m + 2]
            and (lm < l[m - 1] or lm < l[m + 1])
        )
        if tc and bc:
            continue

        if bc:
            if piv_type == 0:
                piv_type, piv_k, piv_px = 1, m, lm
            elif piv_type == 1 and lm < piv_px:
                piv_k, piv_px = m, lm
            elif piv_type == 2 and (m - piv_k) >= 2:
                cnt_dn = max(m - piv_k, 1)
                avg_dn = float(v_cs[m] - v_cs[piv_k]) / cnt_dn
                min_dn = float(np.fmin(v[m], np.fmin(v[m + 1], v[k])))
                ltm = float(lt[m]) if np.isfinite(lt[m]) else np.nan
                no_break_lt = (not np.isfinite(ltm)) or (lm >= ltm * 0.98)
                if pend_up_valid:
                    vr = (pend_up_avgv / avg_dn) if avg_dn > 1e-6 else 1.0
                    shrink = np.isfinite(pend_up_peakv) and pend_up_peakv > 1e-6 and (min_dn <= 0.45 * pend_up_peakv)
                    hl_ok = lm >= pend_up_low * 0.99
                    healthy = bool(((vr >= 1.15) or shrink) and hl_ok and no_break_lt)
                    w_end_k = [m] + w_end_k[:3]
                    w_healthy = [healthy] + w_healthy[:3]
                    pend_up_valid = False
                piv_type, piv_k, piv_px = 1, m, lm

        if tc:
            if piv_type == 0:
                piv_type, piv_k, piv_px = 2, m, hm
            elif piv_type == 2 and hm > piv_px:
                piv_k, piv_px = m, hm
                if np.isfinite(pend_up_high):
                    pend_up_high = max(pend_up_high, hm)
            elif piv_type == 1 and (m - piv_k) >= 2:
                cnt_up = max(m - piv_k, 1)
                avg_up = float(v_cs[m] - v_cs[piv_k]) / cnt_up
                peak_up = float(np.fmax(v[m], np.fmax(v[m - 1], avg_up * 1.5)))
                pend_up_valid = True
                pend_up_low = piv_px
                pend_up_high = hm
                pend_up_avgv = avg_up
                pend_up_peakv = peak_up
                piv_type, piv_k, piv_px = 2, m, hm

    last_k = n - 1
    return sum(1 for ek, ok in zip(w_end_k, w_healthy) if ok and (last_k - ek) <= 90)


def fast_cyq_250(
    o: np.ndarray,
    h: np.ndarray,
    l: np.ndarray,
    c: np.ndarray,
    turn_frac: np.ndarray,
    bins: int = 64,
    decay: float = 1.0,
) -> Dict[str, Any]:
    """与前端 chips_calc.js 数学同源的 O(T) 向量化 CYQ 筹码分布（严格因果，无前视）。"""
    n = len(c)
    if n < 15 or not np.isfinite(c[-1]) or c[-1] <= 0:
        return {"poc": np.nan, "winner": np.nan, "over_15": np.nan, "over_peak": np.nan, "sup_peak": np.nan}
    tf = np.clip(np.where(np.isfinite(turn_frac), turn_frac, 0.0), 0.0, 1.0)
    fe = 1.0 - np.exp(-decay * tf)
    # 反向存活累乘 O(T)
    keep = 1.0 - fe
    surv = np.ones(n, dtype=np.float64)
    if n >= 2:
        surv[:-1] = np.cumprod(keep[1:][::-1])[::-1]
    start = 0
    if n > 60:
        below = np.where(surv[: n - 60] < 0.005)[0]
        if len(below) > 0:
            start = int(below[-1]) + 1
    w = fe[start:] * surv[start:]
    w_sum = float(w.sum())
    if w_sum <= 1e-12:
        return {"poc": np.nan, "winner": np.nan, "over_15": np.nan, "over_peak": np.nan, "sup_peak": np.nan}
    w = w / w_sum

    o_s, h_s, l_s, c_s = o[start:], h[start:], l[start:], c[start:]
    p_min = float(np.nanmin(l_s))
    p_max = float(np.nanmax(h_s))
    if not (np.isfinite(p_min) and np.isfinite(p_max)) or p_max <= p_min * 1.001:
        return {"poc": float(c[-1]), "winner": 0.5, "over_15": 0.0, "over_peak": np.nan, "sup_peak": np.nan}

    edges = np.linspace(p_min, p_max, bins + 1)
    centers = 0.5 * (edges[:-1] + edges[1:])
    step = (p_max - p_min) / bins

    avg_p = 0.25 * (o_s + h_s + l_s + c_s)
    hi = np.maximum(h_s, l_s + step * 0.5)
    lo = l_s
    b_lo = np.minimum(o_s, c_s)
    b_hi = np.maximum(np.maximum(o_s, c_s), b_lo + step * 0.5)

    P = centers[None, :]
    ls = np.maximum(avg_p - lo, step * 0.5)[:, None]
    rs = np.maximum(hi - avg_p, step * 0.5)[:, None]
    tri = np.where(
        (P >= lo[:, None]) & (P <= avg_p[:, None]),
        (P - lo[:, None]) / ls,
        np.where((P > avg_p[:, None]) & (P <= hi[:, None]), (hi[:, None] - P) / rs, 0.0),
    )
    near_idx = np.clip(np.where(np.isfinite(avg_p), ((avg_p - p_min) / step), 0.0).astype(np.int64), 0, bins - 1)
    tri_s = tri.sum(axis=1, keepdims=True)
    zt = tri_s[:, 0] <= 1e-12
    if np.any(zt):
        tri[zt, near_idx[zt]] = 1.0
        tri_s = tri.sum(axis=1, keepdims=True)
    tri /= np.maximum(tri_s, 1e-12)

    body = ((P >= b_lo[:, None]) & (P <= b_hi[:, None])).astype(np.float64)
    body_s = body.sum(axis=1, keepdims=True)
    zb = body_s[:, 0] <= 1e-12
    if np.any(zb):
        body[zb, near_idx[zb]] = 1.0
        body_s = body.sum(axis=1, keepdims=True)
    body /= np.maximum(body_s, 1e-12)

    dist = w @ (0.65 * tri + 0.35 * body)
    sm = dist.copy()
    sm[1:-1] = 0.22 * dist[:-2] + 0.56 * dist[1:-1] + 0.22 * dist[2:]
    sm[0] = 0.78 * dist[0] + 0.22 * dist[1]
    sm[-1] = 0.22 * dist[-2] + 0.78 * dist[-1]
    sm /= max(float(sm.sum()), 1e-12)

    c_now = float(c[-1])
    poc = float(centers[int(np.argmax(sm))])
    winner = float(sm[centers <= c_now].sum())
    over_15 = float(sm[(centers > c_now) & (centers <= c_now * 1.15)].sum())

    # 局部密集筹码峰（半径 2，±2.5% 带宽质量 >= 12%）
    over_peak = np.nan
    sup_peak = np.nan
    is_pk = (
        (sm[2:-2] >= sm[1:-3]) & (sm[2:-2] >= sm[3:-1])
        & (sm[2:-2] >= sm[:-4]) & (sm[2:-2] >= sm[4:])
        & (sm[2:-2] > 0.015)
    )
    for k in (np.where(is_pk)[0] + 2):
        pk_p = float(centers[k])
        bm = float(sm[(centers >= pk_p * 0.975) & (centers <= pk_p * 1.025)].sum())
        if bm >= 0.12:
            if pk_p > c_now * 1.005 and (over_15 >= 0.20 or bm >= 0.15):
                if not np.isfinite(over_peak) or pk_p < over_peak:
                    over_peak = pk_p
            elif pk_p < c_now * 0.995 and bm >= 0.15:
                if not np.isfinite(sup_peak) or pk_p > sup_peak:
                    sup_peak = pk_p
    return {"poc": poc, "winner": winner, "over_15": over_15, "over_peak": over_peak, "sup_peak": sup_peak}

from . import paths as _paths
_paths.register_module(sys.modules[__name__])
