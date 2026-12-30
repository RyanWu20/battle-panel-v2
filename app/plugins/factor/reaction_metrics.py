# -*- coding: utf-8 -*-
"""panel-v2 Factor Workbench V1.10 — Vectorized PIT Reaction Ledger, 5-Step Waterfall & 1x H-Slot MTM (`<= 600` lines).

Implements strict A-share PIT execution physics matching `backtest_guard`:
- Unpolluted raw universe baseline (`cube['universe_mask']`) + unfiltered benchmark (`bench_pool_t` never drops `T+1` limit-up stocks);
- `T+1` open limit-up / suspension buy block + backward-scan limit-down exit delay;
- Entry-day `(s_{t+1}, b_{t+1})` QFQ re-anchoring (future dividends cancel to exact zero);
- Unified `18.0 bps` round-trip realistic friction (with `extra_cost_rt` support for `36.0 bps` stress tests);
- End-to-end `5 / 10 / 20`-day holding horizon & `1x` `H`-slot daily mark-to-market (`MTM`) MaxDD;
- Exact 3-column conservation (`kept_N + dropped_N == base_buyable_N`) & 4-step purification waterfall.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional, Sequence, Tuple
import numpy as np

COST_RT_REALISTIC = 0.0018  # Unified 18.0 bps round-trip realistic A-share friction
COST_RT_BPS = 18.0

ROLE_TIGHTNESS_CUTOFFS: Dict[str, Dict[str, float]] = {
    "loose": {"filter": 50.0, "veto": 12.0, "score": 40.0},
    "standard": {"filter": 65.0, "veto": 20.0, "score": 50.0},
    "strict": {"filter": 75.0, "veto": 30.0, "score": 65.0},
}


def build_next_sellable_idx(can_sell_open: np.ndarray) -> np.ndarray:
    """Backward `O(T)` scan returning earliest `u' >= u` with `can_sell_open[u', j] == True`."""
    t_len, n_len = can_sell_open.shape
    nxt = np.empty((t_len, n_len), dtype=np.int32)
    cur = np.full(n_len, max(0, t_len - 1), dtype=np.int32)
    for u in range(t_len - 1, -1, -1):
        ok = can_sell_open[u]
        cur = np.where(ok, u, cur)
        nxt[u] = cur
    return nxt


def reanchored_open_return(
    cube: Dict[str, Any],
    u_in_arr: np.ndarray,
    u_out_arr: np.ndarray,
    js_arr: np.ndarray,
) -> np.ndarray:
    """Entry-day `(s_{u_in}, b_{u_in})` QFQ re-anchored gross open-to-open return (future dividends cancel to zero)."""
    op = cube["open_prices"]
    ro = cube.get("raw_open", op)
    qs = cube.get("qfq_scale", np.ones_like(op))
    qo = cube.get("qfq_offset", np.zeros_like(op))
    ro_in, ro_out = ro[u_in_arr, js_arr], ro[u_out_arr, js_arr]
    s_in = np.where(qs[u_in_arr, js_arr] > 0, qs[u_in_arr, js_arr], 1.0)
    s_out = np.where(qs[u_out_arr, js_arr] > 0, qs[u_out_arr, js_arr], 1.0)
    b_in, b_out = qo[u_in_arr, js_arr], qo[u_out_arr, js_arr]
    px_out = ro_out * (s_out / s_in) + (b_out - b_in) / s_in
    ok_re = (ro_in > 0) & (px_out > 0) & np.isfinite(ro_in) & np.isfinite(px_out)
    fb_in, fb_out = np.maximum(op[u_in_arr, js_arr], 1e-8), op[u_out_arr, js_arr]
    fb_ret = np.where((op[u_in_arr, js_arr] > 0) & (fb_out > 0), fb_out / fb_in - 1.0, np.nan)
    return np.where(ok_re, px_out / np.maximum(ro_in, 1e-8) - 1.0, fb_ret)


def precompute_trade_outcomes(
    cube: Dict[str, Any],
    bench_univ: Optional[np.ndarray] = None,
) -> Dict[str, Any]:
    """Vectorized precomputation of entry-day re-anchored 5d/10d/20d net returns & unfiltered benchmarks.

    Note: `raw_univ = cube['universe_mask']` is ALWAYS used for tradability so `style_slice` / `mainline_only`
    never silently pollute the raw base-strategy baseline.
    """
    op = cube["open_prices"]
    cb, cs = cube["can_buy_open"], cube["can_sell_open"]
    raw_univ = cube["universe_mask"]
    bm_univ = bench_univ if bench_univ is not None else raw_univ
    t_len, n_len = op.shape
    nxt_s = build_next_sellable_idx(cs)

    def _reanchored_ret(u_in_arr: np.ndarray, u_out_arr: np.ndarray, js_arr: np.ndarray) -> np.ndarray:
        return reanchored_open_return(cube, u_in_arr, u_out_arr, js_arr)

    step_ret = np.zeros((t_len, n_len), dtype=np.float64)
    if t_len >= 2:
        u0 = np.arange(t_len - 1)[:, None]
        u1 = u0 + 1
        j_grid = np.arange(n_len)[None, :]
        sr = _reanchored_ret(u0, u1, j_grid)
        step_ret[:-1] = np.where(np.isfinite(sr), np.clip(sr, -0.35, 0.35), 0.0)

    net_mats: Dict[int, np.ndarray] = {}
    bm_vecs: Dict[int, np.ndarray] = {}
    u_acts: Dict[int, np.ndarray] = {}
    tradable_by_h: Dict[int, np.ndarray] = {}
    valid_t_end_by_h: Dict[int, int] = {}
    j_all = np.arange(n_len)[None, :]

    for h in (5, 10, 20):
        ve = max(0, t_len - h - 1)
        valid_t_end_by_h[h] = ve
        net_m = np.full((t_len, n_len), np.nan, dtype=np.float64)
        bm_v = np.full(t_len, np.nan, dtype=np.float64)
        ua_m = np.zeros((t_len, n_len), dtype=np.int32)
        tr_m = np.zeros((t_len, n_len), dtype=bool)
        if ve > 0:
            t_grid = np.arange(ve)[:, None]
            u_in_g = t_grid + 1
            u_nom_g = t_grid + 1 + h
            raw_bm_ret = _reanchored_ret(u_in_g, u_nom_g, j_all)
            bm_pool = bm_univ[:ve] & np.isfinite(raw_bm_ret)
            cnt_bm = np.sum(bm_pool, axis=1)
            sum_bm = np.sum(np.where(bm_pool, raw_bm_ret, 0.0), axis=1)
            ok_b = cnt_bm >= 1
            bm_v[:ve][ok_b] = sum_bm[ok_b] / cnt_bm[ok_b]

            u_act_g = nxt_s[u_nom_g, j_all]
            ua_m[:ve] = u_act_g
            tr_ret = _reanchored_ret(u_in_g, u_act_g, j_all)
            net_m[:ve] = tr_ret - COST_RT_REALISTIC
            tr_m[:ve] = (
                raw_univ[:ve]
                & cb[1 : ve + 1]
                & np.isfinite(net_m[:ve])
                & np.isfinite(bm_v[:ve, None])
            )
        net_mats[h] = net_m
        bm_vecs[h] = bm_v
        u_acts[h] = ua_m
        tradable_by_h[h] = tr_m

    return {
        "valid_t_end": valid_t_end_by_h[20],
        "valid_t_end_by_h": valid_t_end_by_h,
        "tradable_20": tradable_by_h[20],
        "tradable_by_h": tradable_by_h,
        "net_mats": net_mats,
        "bm_vecs": bm_vecs,
        "u_acts": u_acts,
        "net5": net_mats[5],
        "net10": net_mats[10],
        "net20": net_mats[20],
        "bm5": bm_vecs[5],
        "bm10": bm_vecs[10],
        "bm20": bm_vecs[20],
        "u_act20": u_acts[20],
        "step_ret": step_ret,
    }


def compute_1x_mtm_max_dd(
    buy_mask: np.ndarray,
    day_mask: np.ndarray,
    pre: Dict[str, Any],
    t_len: int,
    *,
    horizon_days: int = 20,
    extra_cost_rt: float = 0.0,
    u_out_mat: Optional[np.ndarray] = None,
    return_stats: bool = False,
) -> Any:
    """Compute non-leveraged `1x` `H`-slot daily mark-to-market portfolio MaxDD, NAV & cash-slot exposure."""
    h = int(horizon_days if horizon_days in (5, 10, 20) else 20)
    ve = int(pre["valid_t_end_by_h"][h])
    if ve <= 0 or t_len < 3:
        nav0 = np.ones(max(1, t_len), dtype=np.float64)
        st0 = {"avg_invested_pct": 0.0, "max_exposure": 0.0, "ann_return_1x_pct": 0.0, "calmar_1x": 0.0}
        return (0.0, nav0, st0) if return_stats else (0.0, nav0)
    step_ret = pre["step_ret"]
    u_src = u_out_mat if u_out_mat is not None else pre["u_acts"][h]
    slot_w = 1.0 / float(h)
    half_cost = 0.5 * (COST_RT_REALISTIC + float(extra_cost_rt))
    daily_port_ret = np.zeros(t_len, dtype=np.float64)
    daily_exp = np.zeros(t_len, dtype=np.float64)

    active_ts = np.flatnonzero(day_mask[:ve] & np.any(buy_mask[:ve], axis=1))
    for t in active_ts:
        js = np.flatnonzero(buy_mask[t])
        k = len(js)
        if k == 0:
            continue
        u_in = int(t + 1)
        if u_in >= t_len - 1:
            continue
        # Strict 1x cash cap: new cohort can only invest free cash not locked by delayed prior slots (`max_exposure <= 1.0`)
        avail_cash = max(0.0, 1.0 - float(daily_exp[u_in + 1]))
        eff_slot_w = min(slot_w, avail_cash)
        if eff_slot_w <= 1e-9:
            continue
        u_outs = u_src[t, js]
        w_each = eff_slot_w / float(k)
        daily_port_ret[u_in] -= eff_slot_w * half_cost
        u_nom = u_in + h
        is_nom = (u_outs == u_nom) & (u_nom <= t_len - 1)
        if np.any(is_nom):
            js_nom = js[is_nom]
            cnt_nom = float(len(js_nom))
            daily_port_ret[u_in + 1 : u_nom + 1] += w_each * np.sum(step_ret[u_in:u_nom, js_nom], axis=1)
            daily_exp[u_in + 1 : u_nom + 1] += w_each * cnt_nom
            daily_port_ret[u_nom] -= w_each * cnt_nom * half_cost
        if not np.all(is_nom):
            js_del = js[~is_nom]
            uo_del = u_outs[~is_nom]
            max_u = int(np.max(uo_del))
            for u in range(u_in, min(max_u, t_len - 1)):
                alive = uo_del > u
                if np.any(alive):
                    daily_port_ret[u + 1] += w_each * float(np.sum(step_ret[u, js_del[alive]]))
                    daily_exp[u + 1] += w_each * float(np.sum(alive))
                exiting = uo_del == (u + 1)
                if np.any(exiting):
                    daily_port_ret[u + 1] -= w_each * float(np.sum(exiting)) * half_cost

    nav = np.cumprod(1.0 + np.clip(daily_port_ret, -0.35, 0.35))
    peaks = np.maximum.accumulate(np.insert(nav, 0, 1.0))[1:]
    max_dd = float(np.min(nav / peaks - 1.0)) if len(nav) else 0.0
    if not return_stats:
        return max_dd, nav

    dm_idx = np.flatnonzero(day_mask[:ve])
    if len(dm_idx) > 0:
        w_lo = int(dm_idx[0]) + 1
        w_hi = min(t_len, int(dm_idx[-1]) + 1 + h)
    else:
        w_lo, w_hi = 1, min(t_len, ve + h)
    exp_win = daily_exp[w_lo:w_hi]
    act_days = max(20, int(len(dm_idx)) or ve)
    avg_inv = float(np.mean(exp_win)) * 100.0 if len(exp_win) else 0.0
    end_idx = min(t_len - 1, w_hi - 1)
    start_nav = float(nav[w_lo - 1]) if w_lo >= 1 and (w_lo - 1) < len(nav) else 1.0
    term_nav = float(np.clip((nav[end_idx] / max(start_nav, 1e-8)) if end_idx >= 0 else 1.0, 0.05, 50.0))
    ann_ret = float(term_nav ** (242.0 / float(act_days)) - 1.0)
    calmar = ann_ret / max(abs(max_dd), 0.01)
    stats = {
        "avg_invested_pct": round(avg_inv, 1),
        "max_exposure": round(float(np.max(daily_exp)) if len(daily_exp) else 0.0, 4),
        "ann_return_1x_pct": round(ann_ret * 100.0, 2),
        "calmar_1x": round(calmar, 3),
    }
    return max_dd, nav, stats


def _safe_mean_pct(arr: np.ndarray) -> float:
    fin = arr[np.isfinite(arr)]
    return round(float(np.mean(fin)) * 100.0, 2) if len(fin) else 0.0


def summarize_mask_column(
    buy_mask: np.ndarray,
    day_mask: np.ndarray,
    pre: Dict[str, Any],
    t_len: int,
    *,
    horizon_days: int = 20,
    base_n: Optional[int] = None,
    base_ex_h: Optional[float] = None,
    base_ex20: Optional[float] = None,
    extra_cost_rt: float = 0.0,
    u_out_mat: Optional[np.ndarray] = None,
    early_trig_mask: Optional[np.ndarray] = None,
    bm_dur: Optional[np.ndarray] = None,
    cube: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Compute full metrics for one column (`原策略基线` / `提纯保留组` / `弃选组`) at `horizon_days`."""
    h = int(horizon_days if horizon_days in (5, 10, 20) else 20)
    ve = int(pre["valid_t_end_by_h"][h])
    eff = buy_mask[:ve] & day_mask[:ve, None]
    n_sig = int(np.sum(eff))
    d_act = int(np.sum(np.any(eff, axis=1)))
    keep_rate = 100.0 if base_n is None else (round((n_sig / float(base_n)) * 100.0, 1) if base_n > 0 else 0.0)
    if n_sig == 0:
        d_ex_h = round(0.0 - float(base_ex_h or 0.0), 2) if base_ex_h is not None else 0.0
        d_ex20 = round(0.0 - float(base_ex20 or 0.0), 2) if base_ex20 is not None else d_ex_h
        return {
            "horizon_days": h,
            "n": 0, "active_days": 0, "keep_rate_pct": keep_rate,
            "avg_hold_days": float(h),
            "win_rate_pct": 0.0, "abs_win_rate_pct": 0.0,
            "ex_h_pct": 0.0, "ex5_pct": 0.0, "ex10_pct": 0.0, "ex20_pct": 0.0,
            "delta_ex_h_pct": d_ex_h, "delta_ex20_pct": d_ex20,
            "cr5_pct": 0.0, "mtm_max_dd_pct": 0.0,
            "mtm_nav": np.ones(max(1, t_len), dtype=np.float64),
        }

    ts_idx, js_idx = np.nonzero(eff)
    ext = float(extra_cost_rt)
    n5 = pre["net5"][ts_idx, js_idx] - ext
    n10 = pre["net10"][ts_idx, js_idx] - ext
    n20 = pre["net20"][ts_idx, js_idx] - ext
    ex5 = n5 - pre["bm5"][ts_idx]
    ex10 = n10 - pre["bm10"][ts_idx]
    ex20 = n20 - pre["bm20"][ts_idx]

    u_in_arr = ts_idx + 1
    if u_out_mat is not None and cube is not None:
        u_out_arr = u_out_mat[ts_idx, js_idx]
        nh = reanchored_open_return(cube, u_in_arr, u_out_arr, js_idx) - COST_RT_REALISTIC - ext
        if bm_dur is not None:
            max_tau = bm_dur.shape[1] - 1
            tau_bm = np.minimum(np.clip(u_out_arr - u_in_arr, 1, max_tau), np.maximum(1, (t_len - 1) - u_in_arr))
            ex_h = nh - bm_dur[ts_idx, tau_bm]
        else:
            ex_h = nh - pre["bm_vecs"][h][ts_idx]
        avg_hold = round(float(np.mean(u_out_arr - u_in_arr)), 2)
    else:
        nh = pre["net_mats"][h][ts_idx, js_idx] - ext
        ex_h = nh - pre["bm_vecs"][h][ts_idx]
        avg_hold = round(float(np.mean(pre["u_acts"][h][ts_idx, js_idx] - u_in_arr)), 2)

    ex_h_pct = _safe_mean_pct(ex_h)
    ex5_pct = _safe_mean_pct(ex5)
    ex10_pct = _safe_mean_pct(ex10)
    ex20_pct = _safe_mean_pct(ex20)

    fin_h = np.isfinite(ex_h)
    win_pct = round(float(np.mean(ex_h[fin_h] > 0.0)) * 100.0, 1) if np.any(fin_h) else 0.0
    abs_win_pct = round(float(np.mean(nh[np.isfinite(nh)] > 0.0)) * 100.0, 1) if np.any(np.isfinite(nh)) else 0.0
    n5_eff = np.where(u_out_mat is not None and (u_out_mat[ts_idx, js_idx] - u_in_arr) < 5, nh, n5) if u_out_mat is not None else n5
    fin_n5 = n5_eff[np.isfinite(n5_eff)]
    cr5_pct = round(float(np.mean(fin_n5 <= -0.05)) * 100.0, 1) if len(fin_n5) else 0.0
    max_dd, nav = compute_1x_mtm_max_dd(buy_mask, day_mask, pre, t_len, horizon_days=h, extra_cost_rt=ext, u_out_mat=u_out_mat)
    delta_ex_h = 0.0 if base_ex_h is None else round(ex_h_pct - float(base_ex_h), 2)
    delta_ex20 = 0.0 if base_ex20 is None else round(ex20_pct - float(base_ex20), 2)

    return {
        "horizon_days": h,
        "n": n_sig,
        "active_days": d_act,
        "keep_rate_pct": keep_rate,
        "avg_hold_days": avg_hold,
        "win_rate_pct": win_pct,
        "abs_win_rate_pct": abs_win_pct,
        "ex_h_pct": ex_h_pct,
        "ex5_pct": ex5_pct,
        "ex10_pct": ex10_pct,
        "ex20_pct": ex20_pct,
        "delta_ex_h_pct": delta_ex_h,
        "delta_ex20_pct": delta_ex_h if h == 20 else delta_ex20,
        "cr5_pct": cr5_pct,
        "mtm_max_dd_pct": round(max_dd * 100.0, 2),
        "mtm_nav": nav,
    }


def build_factor_keep_mask(
    clean_factors: Dict[str, np.ndarray],
    eff_univ: np.ndarray,
    factor_roles: Dict[str, str],
    mkt_gate_mask: Optional[np.ndarray] = None,
    active_rows: Optional[np.ndarray] = None,
    *,
    tightness: str = "standard",
) -> np.ndarray:
    """Build causal `[T, N]` boolean purification keep mask using unified `ROLE_TIGHTNESS_CUTOFFS`."""
    t_len, n_len = eff_univ.shape
    keep = np.ones((t_len, n_len), dtype=bool)
    if mkt_gate_mask is not None:
        keep &= mkt_gate_mask[:, None]
    if not clean_factors:
        return keep

    cuts = ROLE_TIGHTNESS_CUTOFFS.get(tightness, ROLE_TIGHTNESS_CUTOFFS["standard"])
    ts_iter = np.flatnonzero(active_rows) if active_rows is not None else range(t_len)
    score_fids = [fid for fid in clean_factors if factor_roles.get(fid, "score") not in ("filter", "veto")]
    for fid, mat in clean_factors.items():
        rk = factor_roles.get(fid, "score")
        if rk not in ("filter", "veto"):
            continue
        q_cut = cuts["filter"] if rk == "filter" else cuts["veto"]
        for t in ts_iter:
            v = eff_univ[t] & np.isfinite(mat[t])
            if int(np.sum(v)) >= 8:
                thr = float(np.percentile(mat[t, v], q_cut))
                if rk == "filter":
                    keep[t] &= np.isfinite(mat[t]) & (mat[t] >= thr)
                else:
                    keep[t] &= (~np.isfinite(mat[t])) | (mat[t] >= thr)

    if score_fids:
        acc = np.zeros((t_len, n_len), dtype=np.float64)
        cnt_m = np.zeros((t_len, n_len), dtype=np.int32)
        for fid in score_fids:
            mat = clean_factors[fid]
            fin = np.isfinite(mat)
            acc += np.where(fin, mat, 0.0)
            cnt_m += fin.astype(np.int32)
        comp = np.where(cnt_m > 0, acc / np.maximum(cnt_m, 1), np.nan)
        q_score = cuts["score"]
        for t in ts_iter:
            v = eff_univ[t] & np.isfinite(comp[t])
            if int(np.sum(v)) >= 8:
                med = float(np.percentile(comp[t, v], q_score))
                keep[t] &= np.isfinite(comp[t]) & (comp[t] >= med)
    return keep


def build_three_column_ledger(
    base_buyable: np.ndarray,
    keep_cond: np.ndarray,
    day_mask: np.ndarray,
    pre: Dict[str, Any],
    t_len: int,
    *,
    horizon_days: int = 20,
    extra_cost_rt: float = 0.0,
    u_out_mat: Optional[np.ndarray] = None,
    early_trig_mask: Optional[np.ndarray] = None,
    bm_dur: Optional[np.ndarray] = None,
    cube: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Guarantees exact conservation: `kept.n + dropped.n == baseline.n` at `horizon_days`."""
    h = int(horizon_days if horizon_days in (5, 10, 20) else 20)
    kept_mask = base_buyable & keep_cond
    drop_mask = base_buyable & (~keep_cond)
    col_base = summarize_mask_column(base_buyable, day_mask, pre, t_len, horizon_days=h, extra_cost_rt=extra_cost_rt)
    col_kept = summarize_mask_column(
        kept_mask, day_mask, pre, t_len, horizon_days=h,
        base_n=col_base["n"], base_ex_h=col_base["ex_h_pct"], base_ex20=col_base["ex20_pct"],
        extra_cost_rt=extra_cost_rt, u_out_mat=u_out_mat, early_trig_mask=early_trig_mask, bm_dur=bm_dur, cube=cube,
    )
    col_drop = summarize_mask_column(
        drop_mask, day_mask, pre, t_len, horizon_days=h,
        base_n=col_base["n"], base_ex_h=col_base["ex_h_pct"], base_ex20=col_base["ex20_pct"], extra_cost_rt=extra_cost_rt,
    )
    return {
        "horizon_days": h,
        "baseline": col_base,
        "kept": col_kept,
        "dropped": col_drop,
        "delta_ex_h_pct": col_kept["delta_ex_h_pct"],
        "delta_ex20_pct": col_kept["delta_ex_h_pct"] if h == 20 else col_kept["delta_ex20_pct"],
        "delta_cr5_pct": round(col_kept["cr5_pct"] - col_base["cr5_pct"], 2) if col_kept["n"] > 0 else 0.0,
        "delta_dd_pct": round(col_kept["mtm_max_dd_pct"] - col_base["mtm_max_dd_pct"], 2) if col_kept["n"] > 0 else 0.0,
    }


def build_purification_waterfall(
    raw_buyable: np.ndarray,
    pool_mask: np.ndarray,
    mkt_gate_mask: Optional[np.ndarray],
    factor_keep_mask: np.ndarray,
    day_mask: np.ndarray,
    pre: Dict[str, Any],
    t_len: int,
    *,
    horizon_days: int = 20,
    u_out_mat: Optional[np.ndarray] = None,
    early_trig_mask: Optional[np.ndarray] = None,
    bm_dur: Optional[np.ndarray] = None,
    cube: Optional[Dict[str, Any]] = None,
) -> List[Dict[str, Any]]:
    """4-Step (or 5-Step when exit rules active) Purification Waterfall isolating each layer's edge."""
    h = int(horizon_days if horizon_days in (5, 10, 20) else 20)
    gate_2d = mkt_gate_mask[:, None] if mkt_gate_mask is not None else np.ones_like(raw_buyable, dtype=bool)
    m0 = raw_buyable
    m1 = m0 & pool_mask
    m2 = m1 & gate_2d
    m3 = m2 & factor_keep_mask

    c0 = summarize_mask_column(m0, day_mask, pre, t_len, horizon_days=h)
    base_n, base_ex = c0["n"], c0["ex_h_pct"]
    steps_raw = [
        ("raw_playbook", "① 裸战法基线", c0),
        ("after_style_pool", "② +股票范围", summarize_mask_column(m1, day_mask, pre, t_len, horizon_days=h, base_n=base_n, base_ex_h=base_ex)),
        ("after_market_gate", "③ +开仓闸门", summarize_mask_column(m2, day_mask, pre, t_len, horizon_days=h, base_n=base_n, base_ex_h=base_ex)),
        ("after_factors", "④ +因子提纯", summarize_mask_column(m3, day_mask, pre, t_len, horizon_days=h, base_n=base_n, base_ex_h=base_ex)),
    ]
    if u_out_mat is not None and cube is not None:
        steps_raw.append((
            "after_exits",
            "⑤ +离场风控",
            summarize_mask_column(
                m3, day_mask, pre, t_len, horizon_days=h, base_n=base_n, base_ex_h=base_ex,
                u_out_mat=u_out_mat, early_trig_mask=early_trig_mask, bm_dur=bm_dur, cube=cube,
            ),
        ))
    out: List[Dict[str, Any]] = []
    prev_ex: Optional[float] = float(base_ex) if c0["n"] > 0 else None
    for sid, lbl, col in steps_raw:
        has_n = col["n"] > 0
        ex_v = float(col["ex_h_pct"]) if has_n else None
        step_d = (0.0 if sid == "raw_playbook" else (round(ex_v - prev_ex, 2) if (ex_v is not None and prev_ex is not None) else None)) if has_n else None
        if ex_v is not None:
            prev_ex = ex_v
        out.append({
            "step_id": sid,
            "label": lbl,
            "n": col["n"],
            "active_days": col["active_days"],
            "keep_rate_pct": col["keep_rate_pct"],
            "win_rate_pct": col["win_rate_pct"] if has_n else None,
            "ex_h_pct": ex_v,
            "step_delta_ex_pct": step_d,
            "cum_delta_ex_pct": col["delta_ex_h_pct"] if has_n else None,
            "cr5_pct": col["cr5_pct"] if has_n else None,
            "mtm_max_dd_pct": col["mtm_max_dd_pct"] if has_n else None,
        })
    return out


def resolve_discovery_oos_masks(dates_d8: Sequence[str], valid_t_end: int, *, gap_days: int = 21) -> Tuple[np.ndarray, np.ndarray, str, bool]:
    """Strict non-overlapping Discovery (`< 2025-04-01`) vs Frozen OOS (`>= 2025-04-01`) day masks."""
    t_len = len(dates_d8)
    disc = np.zeros(t_len, dtype=bool)
    oos = np.zeros(t_len, dtype=bool)
    gap = max(6, int(gap_days))
    oos_idx = next((i for i, d in enumerate(dates_d8[:valid_t_end]) if str(d) >= "20250401"), -1)
    if oos_idx >= (gap + 15) and (valid_t_end - oos_idx) >= 15:
        disc[: max(0, oos_idx - gap)] = True
        oos[oos_idx:valid_t_end] = True
        return disc, oos, "2025-04-01", True

    t_mid = max(10, valid_t_end // 2)
    disc_end = max(5, t_mid - min(gap, max(2, t_mid // 3)))
    disc[:disc_end] = True
    oos[t_mid:valid_t_end] = True
    split_d8 = str(dates_d8[t_mid]) if t_mid < len(dates_d8) else ""
    split_iso = f"{split_d8[:4]}-{split_d8[4:6]}-{split_d8[6:8]}" if len(split_d8) == 8 else "中点切分"
    return disc, oos, split_iso, False
