# -*- coding: utf-8 -*-
"""panel-v2 Factor Workbench V1.8 — Vectorized PIT Reaction Ledger & 1x 20-Slot MTM Metrics (`<= 360` lines).

Implements strict A-share PIT execution physics matching `backtest_guard`:
- Unfiltered universe benchmark (`bench_pool_t` never drops `T+1` limit-up stocks);
- `T+1` open limit-up / suspension buy block + backward-scan limit-down exit delay;
- Entry-day `(s_{t+1}, b_{t+1})` QFQ re-anchoring (future dividends cancel to exact zero);
- `25.2 bps` round-trip realistic friction & `1x` 20-slot daily mark-to-market (`MTM`) MaxDD;
- Exact 3-column conservation: `kept_N + dropped_N == base_buyable_N`.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional, Sequence, Tuple
import numpy as np

from app.shared.plugin_kit import load_sibling_module as _load_sibling

_arena = _load_sibling(__file__, __package__ or "", "factor", "strategy_arena")
COST_RT_REALISTIC = 0.00252  # 25.2 bps round-trip realistic A-share friction
HALF_COST = COST_RT_REALISTIC * 0.5
MTM_SLOTS = 20


def precompute_trade_outcomes(
    cube: Dict[str, Any],
    eff_univ: np.ndarray,
) -> Dict[str, Any]:
    """Vectorized precomputation of entry-day re-anchored 5d/10d/20d net returns & unfiltered benchmarks."""
    op = cube["open_prices"]
    ro = cube.get("raw_open", op)
    qs = cube.get("qfq_scale", np.ones_like(op))
    qo = cube.get("qfq_offset", np.zeros_like(op))
    cb, cs = cube["can_buy_open"], cube["can_sell_open"]
    t_len, n_len = op.shape
    nxt_s = _arena._build_next_sellable_idx(cs)
    valid_t_end = max(0, t_len - 21)

    def _reanchored_ret(u_in_arr: np.ndarray, u_out_arr: np.ndarray, js_arr: np.ndarray) -> np.ndarray:
        ro_in = ro[u_in_arr, js_arr]
        ro_out = ro[u_out_arr, js_arr]
        s_in = np.where(qs[u_in_arr, js_arr] > 0, qs[u_in_arr, js_arr], 1.0)
        s_out = np.where(qs[u_out_arr, js_arr] > 0, qs[u_out_arr, js_arr], 1.0)
        b_in, b_out = qo[u_in_arr, js_arr], qo[u_out_arr, js_arr]
        px_out = ro_out * (s_out / s_in) + (b_out - b_in) / s_in
        ok_re = (ro_in > 0) & (px_out > 0) & np.isfinite(ro_in) & np.isfinite(px_out)
        fb_in, fb_out = np.maximum(op[u_in_arr, js_arr], 1e-8), op[u_out_arr, js_arr]
        fb_ret = np.where((op[u_in_arr, js_arr] > 0) & (fb_out > 0), fb_out / fb_in - 1.0, np.nan)
        return np.where(ok_re, px_out / np.maximum(ro_in, 1e-8) - 1.0, fb_ret)

    # Daily open-to-open step returns (u -> u+1) re-anchored at u (adjacent-day ratio cancels future dividends)
    step_ret = np.zeros((t_len, n_len), dtype=np.float64)
    if t_len >= 2:
        u0 = np.arange(t_len - 1)[:, None]
        u1 = u0 + 1
        j_grid = np.arange(n_len)[None, :]
        sr = _reanchored_ret(u0, u1, j_grid)
        step_ret[:-1] = np.where(np.isfinite(sr), np.clip(sr, -0.35, 0.35), 0.0)

    net_mats: Dict[int, np.ndarray] = {}
    bm_vecs: Dict[int, np.ndarray] = {}
    u_act20 = np.zeros((t_len, n_len), dtype=np.int32)
    j_all = np.arange(n_len)[None, :]

    for h in (5, 10, 20):
        ve = max(0, t_len - h - 1)
        net_m = np.full((t_len, n_len), np.nan, dtype=np.float64)
        bm_v = np.full(t_len, np.nan, dtype=np.float64)
        if ve > 0:
            t_grid = np.arange(ve)[:, None]
            u_in_g = t_grid + 1
            u_nom_g = t_grid + 1 + h
            # 1) Unfiltered universe benchmark (NO can_buy_open limit-up exclusion!)
            raw_bm_ret = _reanchored_ret(u_in_g, u_nom_g, j_all)
            bm_pool = eff_univ[:ve] & np.isfinite(raw_bm_ret)
            cnt_bm = np.sum(bm_pool, axis=1)
            sum_bm = np.sum(np.where(bm_pool, raw_bm_ret, 0.0), axis=1)
            ok_b = cnt_bm >= 1
            bm_v[:ve][ok_b] = sum_bm[ok_b] / cnt_bm[ok_b]

            # 2) Tradable exit with backward-scan limit-down delay & realistic friction
            u_act_g = nxt_s[u_nom_g, j_all]
            if h == 20:
                u_act20[:ve] = u_act_g
            tr_ret = _reanchored_ret(u_in_g, u_act_g, j_all)
            net_m[:ve] = tr_ret - COST_RT_REALISTIC
        net_mats[h] = net_m
        bm_vecs[h] = bm_v

    tradable_20 = np.zeros((t_len, n_len), dtype=bool)
    if valid_t_end > 0:
        tradable_20[:valid_t_end] = (
            eff_univ[:valid_t_end]
            & cb[1 : valid_t_end + 1]
            & np.isfinite(net_mats[20][:valid_t_end])
            & np.isfinite(net_mats[10][:valid_t_end])
            & np.isfinite(net_mats[5][:valid_t_end])
            & np.isfinite(bm_vecs[20][:valid_t_end, None])
        )

    return {
        "valid_t_end": valid_t_end,
        "tradable_20": tradable_20,
        "net5": net_mats[5],
        "net10": net_mats[10],
        "net20": net_mats[20],
        "bm5": bm_vecs[5],
        "bm10": bm_vecs[10],
        "bm20": bm_vecs[20],
        "u_act20": u_act20,
        "step_ret": step_ret,
    }


def compute_1x_mtm_max_dd(
    buy_mask: np.ndarray,
    day_mask: np.ndarray,
    pre: Dict[str, Any],
    t_len: int,
) -> Tuple[float, np.ndarray]:
    """Compute non-leveraged `1x` 20-slot daily mark-to-market portfolio MaxDD & equity curve."""
    ve = int(pre["valid_t_end"])
    if ve <= 0 or t_len < 3:
        return 0.0, np.ones(max(1, t_len), dtype=np.float64)
    step_ret = pre["step_ret"]
    u_act20 = pre["u_act20"]
    slot_w = 1.0 / float(MTM_SLOTS)
    daily_port_ret = np.zeros(t_len, dtype=np.float64)

    active_ts = np.flatnonzero(day_mask[:ve] & np.any(buy_mask[:ve], axis=1))
    for t in active_ts:
        js = np.flatnonzero(buy_mask[t])
        k = len(js)
        if k == 0:
            continue
        u_in = int(t + 1)
        u_outs = u_act20[t, js]
        w_each = slot_w / float(k)
        daily_port_ret[u_in] -= slot_w * HALF_COST
        u_nom = u_in + 20
        is_nom = (u_outs == u_nom) & (u_nom <= t_len - 1)
        if np.any(is_nom):
            js_nom = js[is_nom]
            daily_port_ret[u_in + 1 : u_nom + 1] += w_each * np.sum(step_ret[u_in:u_nom, js_nom], axis=1)
            daily_port_ret[u_nom] -= w_each * float(len(js_nom)) * HALF_COST
        if not np.all(is_nom):
            js_del = js[~is_nom]
            uo_del = u_outs[~is_nom]
            max_u = int(np.max(uo_del))
            for u in range(u_in, min(max_u, t_len - 1)):
                alive = uo_del > u
                if np.any(alive):
                    daily_port_ret[u + 1] += w_each * float(np.sum(step_ret[u, js_del[alive]]))
                exiting = uo_del == (u + 1)
                if np.any(exiting):
                    daily_port_ret[u + 1] -= w_each * float(np.sum(exiting)) * HALF_COST

    nav = np.cumprod(1.0 + np.clip(daily_port_ret, -0.25, 0.25))
    peaks = np.maximum.accumulate(np.insert(nav, 0, 1.0))[1:]
    max_dd = float(np.min(nav / peaks - 1.0)) if len(nav) else 0.0
    return max_dd, nav


def summarize_mask_column(
    buy_mask: np.ndarray,
    day_mask: np.ndarray,
    pre: Dict[str, Any],
    t_len: int,
    *,
    base_n: Optional[int] = None,
    base_ex20: Optional[float] = None,
) -> Dict[str, Any]:
    """Compute full metrics for one column (`原策略基线` / `提纯保留组` / `弃选组`)."""
    ve = int(pre["valid_t_end"])
    eff = buy_mask[:ve] & day_mask[:ve, None]
    n_sig = int(np.sum(eff))
    d_act = int(np.sum(np.any(eff, axis=1)))
    keep_rate = 100.0 if base_n is None else (round((n_sig / float(base_n)) * 100.0, 1) if base_n > 0 else 0.0)
    if n_sig == 0:
        return {
            "n": 0, "active_days": 0, "keep_rate_pct": keep_rate,
            "win_rate_pct": 0.0, "abs_win_rate_pct": 0.0,
            "ex5_pct": 0.0, "ex10_pct": 0.0, "ex20_pct": 0.0,
            "delta_ex20_pct": round(0.0 - float(base_ex20 or 0.0), 2) if base_ex20 is not None else 0.0,
            "cr5_pct": 0.0, "mtm_max_dd_pct": 0.0,
            "mtm_nav": np.ones(max(1, t_len), dtype=np.float64),
        }

    ts_idx, js_idx = np.nonzero(eff)
    n5 = pre["net5"][ts_idx, js_idx]
    n10 = pre["net10"][ts_idx, js_idx]
    n20 = pre["net20"][ts_idx, js_idx]
    ex5 = n5 - pre["bm5"][ts_idx]
    ex10 = n10 - pre["bm10"][ts_idx]
    ex20 = n20 - pre["bm20"][ts_idx]

    ex5_pct = round(float(np.mean(ex5)) * 100.0, 2)
    ex10_pct = round(float(np.mean(ex10)) * 100.0, 2)
    ex20_pct = round(float(np.mean(ex20)) * 100.0, 2)
    win_pct = round(float(np.mean(ex20 > 0.0)) * 100.0, 1)
    abs_win_pct = round(float(np.mean(n20 > 0.0)) * 100.0, 1)
    cr5_pct = round(float(np.mean(n5 <= -0.05)) * 100.0, 1)
    max_dd, nav = compute_1x_mtm_max_dd(buy_mask, day_mask, pre, t_len)
    delta_ex20 = 0.0 if base_ex20 is None else round(ex20_pct - float(base_ex20), 2)

    return {
        "n": n_sig,
        "active_days": d_act,
        "keep_rate_pct": keep_rate,
        "win_rate_pct": win_pct,
        "abs_win_rate_pct": abs_win_pct,
        "ex5_pct": ex5_pct,
        "ex10_pct": ex10_pct,
        "ex20_pct": ex20_pct,
        "delta_ex20_pct": delta_ex20,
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
) -> np.ndarray:
    """Build causal `[T, N]` boolean purification keep mask for `filter` / `veto` / `score` roles."""
    t_len, n_len = eff_univ.shape
    keep = np.ones((t_len, n_len), dtype=bool)
    if mkt_gate_mask is not None:
        keep &= mkt_gate_mask[:, None]
    if not clean_factors:
        return keep

    ts_iter = np.flatnonzero(active_rows) if active_rows is not None else range(t_len)
    score_fids = [fid for fid in clean_factors if factor_roles.get(fid, "score") not in ("filter", "veto")]
    for fid, mat in clean_factors.items():
        rk = factor_roles.get(fid, "score")
        if rk not in ("filter", "veto"):
            continue
        q_cut = 55.0 if rk == "filter" else 22.0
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
        for t in ts_iter:
            v = eff_univ[t] & np.isfinite(comp[t])
            if int(np.sum(v)) >= 8:
                med = float(np.percentile(comp[t, v], 50.0))
                keep[t] &= np.isfinite(comp[t]) & (comp[t] >= med)
    return keep


def build_three_column_ledger(
    base_buyable: np.ndarray,
    keep_cond: np.ndarray,
    day_mask: np.ndarray,
    pre: Dict[str, Any],
    t_len: int,
) -> Dict[str, Any]:
    """Guarantees exact conservation: `kept.n + dropped.n == baseline.n`."""
    kept_mask = base_buyable & keep_cond
    drop_mask = base_buyable & (~keep_cond)
    col_base = summarize_mask_column(base_buyable, day_mask, pre, t_len)
    col_kept = summarize_mask_column(kept_mask, day_mask, pre, t_len, base_n=col_base["n"], base_ex20=col_base["ex20_pct"])
    col_drop = summarize_mask_column(drop_mask, day_mask, pre, t_len, base_n=col_base["n"], base_ex20=col_base["ex20_pct"])
    return {
        "baseline": col_base,
        "kept": col_kept,
        "dropped": col_drop,
        "delta_ex20_pct": col_kept["delta_ex20_pct"],
        "delta_cr5_pct": round(col_kept["cr5_pct"] - col_base["cr5_pct"], 2) if col_kept["n"] > 0 else 0.0,
        "delta_dd_pct": round(col_kept["mtm_max_dd_pct"] - col_base["mtm_max_dd_pct"], 2) if col_kept["n"] > 0 else 0.0,
    }


def resolve_discovery_oos_masks(dates_d8: Sequence[str], valid_t_end: int) -> Tuple[np.ndarray, np.ndarray, str, bool]:
    """Strict non-overlapping Discovery (`< 2025-04-01`) vs Frozen OOS (`>= 2025-04-01`) day masks."""
    t_len = len(dates_d8)
    disc = np.zeros(t_len, dtype=bool)
    oos = np.zeros(t_len, dtype=bool)
    oos_idx = next((i for i, d in enumerate(dates_d8[:valid_t_end]) if str(d) >= "20250401"), -1)
    # Require >= 15 non-overlapping Discovery days (`t + 21 < oos_idx`) and >= 15 Frozen OOS days
    if oos_idx >= 36 and (valid_t_end - oos_idx) >= 15:
        disc[: max(0, oos_idx - 21)] = True
        oos[oos_idx:valid_t_end] = True
        return disc, oos, "2025-04-01", True

    t_mid = max(10, valid_t_end // 2)
    disc_end = max(5, t_mid - min(21, max(2, t_mid // 3)))
    disc[:disc_end] = True
    oos[t_mid:valid_t_end] = True
    split_d8 = str(dates_d8[t_mid]) if t_mid < len(dates_d8) else ""
    split_iso = f"{split_d8[:4]}-{split_d8[4:6]}-{split_d8[6:8]}" if len(split_d8) == 8 else "中点切分"
    return disc, oos, split_iso, False
