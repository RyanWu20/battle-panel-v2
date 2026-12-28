# -*- coding: utf-8 -*-
"""panel-v2 Factor Workbench V1.8 — Causal PIT Spatial Skeleton & Chip-Peak Factors (`<= 220` lines).

Provides two strictly causal (`asof <= t`, zero future leakage) Tier-A structural factors:
1. `sp_skel_chip_res` (`骨架筹码强共振`): Dual-rail / channel / box lower support x 120d turnover-decayed
   chip-peak resonance score (`score` / `filter` role).
2. `sp_anti_chase_brk` (`防半空追高破轨`): Safety guard penalizing un-anchored mid-air chases (`G2`) and
   volume outer-rail breakdown / bear-skeleton knives (`G4`) (default `veto` role).
"""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any, Callable, Dict, List, Tuple
import numpy as np

from app.shared.arena_qfq import load_qfq_bars_from_track_pool, norm_d8
from app.shared.spatial_resonance_pit import classify_spatial_resonance


def _prior_rolling_extrema_2d(mat: np.ndarray, win: int, *, is_max: bool) -> np.ndarray:
    """Strictly causal prior window `[max(0, t - win) : t]` extrema (excludes bar `t` to prevent self-masking)."""
    t_len, n_len = mat.shape
    out = np.full((t_len, n_len), np.nan, dtype=np.float64)
    fn = np.nanmax if is_max else np.nanmin
    for t in range(1, t_len):
        seg = mat[max(0, t - win) : t]
        has_v = np.any(np.isfinite(seg), axis=0)
        if np.any(has_v):
            out[t, has_v] = fn(seg[:, has_v], axis=0)
    out[0] = mat[0]
    return out


_CHIP_LOG_LO = np.log(0.50)
_CHIP_LOG_STEP = 0.014
_CHIP_N_BINS = 625
_CHIP_GRID = np.exp(_CHIP_LOG_LO + _CHIP_LOG_STEP * np.arange(_CHIP_N_BINS, dtype=np.float64))


def _price_to_bin(px: np.ndarray) -> np.ndarray:
    b = np.rint((np.log(np.maximum(px, 0.50)) - _CHIP_LOG_LO) / _CHIP_LOG_STEP).astype(np.int32)
    return np.clip(b, 0, _CHIP_N_BINS - 1)


def _causal_chip_peak_2d(
    o_q: np.ndarray,
    h_q: np.ndarray,
    l_q: np.ndarray,
    c_q: np.ndarray,
    vol_m: np.ndarray,
    flt_sh: np.ndarray,
    traded: np.ndarray,
    decay: float = 1.0,
    win: int = 120,
) -> np.ndarray:
    """True causal 120d turnover-decayed price-histogram modal Chip Peak (`argmax` density `poc_price`)."""
    t_len, n_len = c_q.shape
    tp = 0.25 * (o_q + h_q + l_q + c_q)
    raw_to = np.where((flt_sh > 0) & traded & (vol_m > 0), np.clip(vol_m / np.maximum(flt_sh, 1.0), 0.0, 1.0), 0.0)
    fe = np.where(traded, 1.0 - np.exp(-decay * np.where(raw_to > 0.0, raw_to, 0.015)), 0.0)
    b_lo = _price_to_bin(np.where(np.isfinite(l_q), l_q, c_q))
    b_tp = _price_to_bin(np.where(np.isfinite(tp), tp, c_q))
    b_hi = _price_to_bin(np.where(np.isfinite(h_q), h_q, c_q))

    dist = np.zeros((n_len, _CHIP_N_BINS), dtype=np.float32)
    has_hist = np.zeros(n_len, dtype=bool)
    poc = np.full((t_len, n_len), np.nan, dtype=np.float64)
    # Track per-step log-survival so contributions older than `win` (120 bars) are subtracted causally
    log_surv = np.zeros((t_len + 1, n_len), dtype=np.float64)
    dep_mass = np.zeros((t_len, n_len), dtype=np.float32)

    for t in range(t_len):
        fin = np.isfinite(c_q[t]) & (c_q[t] > 0)
        f_t = np.where(fin, fe[t], 0.0)
        one_minus = np.clip(1.0 - f_t, 1e-4, 1.0)
        log_surv[t + 1] = log_surv[t] + np.log(one_minus)
        dist *= one_minus.astype(np.float32)[:, None]

        # Causally expire exact bar `t - win` mass that survived `win` decays so window is strictly 120 bars
        old_t = t - win
        if old_t >= 0:
            rem_idx = np.flatnonzero(dep_mass[old_t] > 0.0)
            if len(rem_idx):
                surv_w = np.exp(log_surv[t + 1, rem_idx] - log_surv[old_t + 1, rem_idx]).astype(np.float32)
                w_old = dep_mass[old_t, rem_idx] * surv_w
                dist[rem_idx, b_lo[old_t, rem_idx]] = np.maximum(0.0, dist[rem_idx, b_lo[old_t, rem_idx]] - 0.20 * w_old)
                dist[rem_idx, b_tp[old_t, rem_idx]] = np.maximum(0.0, dist[rem_idx, b_tp[old_t, rem_idx]] - 0.60 * w_old)
                dist[rem_idx, b_hi[old_t, rem_idx]] = np.maximum(0.0, dist[rem_idx, b_hi[old_t, rem_idx]] - 0.20 * w_old)

        act = np.flatnonzero(fin & ((f_t > 0.0) | (~has_hist)))
        if len(act):
            m_t = np.where(f_t[act] > 0.0, f_t[act], 0.02).astype(np.float32)
            dep_mass[t, act] = m_t
            dist[act, b_lo[t, act]] += 0.20 * m_t
            dist[act, b_tp[t, act]] += 0.60 * m_t
            dist[act, b_hi[t, act]] += 0.20 * m_t
            has_hist[act] = True

        valid_j = np.flatnonzero(has_hist & fin)
        if len(valid_j):
            best_b = np.argmax(dist[valid_j], axis=1)
            poc[t, valid_j] = _CHIP_GRID[best_b]
    return poc


def compute_causal_spatial_factor_matrices(
    o_q: np.ndarray,
    h_q: np.ndarray,
    l_q: np.ndarray,
    c_q: np.ndarray,
    vol_m: np.ndarray,
    flt_sh: np.ndarray,
    traded: np.ndarray,
    rolling_mean_fn: Callable[[np.ndarray, int], np.ndarray],
) -> Tuple[np.ndarray, np.ndarray]:
    """Compute `[T_all, N]` causal matrices for `(sp_skel_chip_res, sp_anti_chase_brk)` in <100ms."""
    t_len, n_len = c_q.shape
    prev_c = np.vstack([c_q[:1], c_q[:-1]])
    prev_v = np.vstack([vol_m[:1], vol_m[:-1]])
    tr = np.maximum(h_q - l_q, np.maximum(np.abs(h_q - prev_c), np.abs(l_q - prev_c)))
    atr = np.maximum(rolling_mean_fn(tr, 14), np.maximum(0.008 * np.maximum(c_q, 1e-6), 0.02))

    ma10 = rolling_mean_fn(c_q, 10)
    ma20 = rolling_mean_fn(c_q, 20)
    ma60 = rolling_mean_fn(c_q, 60)
    ma60_p5 = np.vstack([ma60[:5], ma60[:-5]]) if t_len > 5 else ma60
    vol_ma20 = rolling_mean_fn(np.where(traded, vol_m, np.nan), 20)

    ma_bull = np.isfinite(ma20) & np.isfinite(ma60) & (ma20 >= ma60) & (ma60 >= ma60_p5 - 1e-6)
    ma_bear = np.isfinite(ma20) & np.isfinite(ma60) & (ma20 < ma60) & (ma60 < ma60_p5)

    neck_l = 0.5 * (np.minimum(o_q, c_q) + l_q)
    prior_lo = _prior_rolling_extrema_2d(neck_l, 35, is_max=False)
    prior_wick_lo = _prior_rolling_extrema_2d(l_q, 35, is_max=False)

    chip_px = _causal_chip_peak_2d(o_q, h_q, l_q, c_q, vol_m, flt_sh, traded, decay=1.0, win=120)

    s_atr = np.maximum(atr, 1e-4)
    d_fast = np.where(np.isfinite(ma20), (c_q - ma20) / s_atr, 0.0)
    d_slow = np.where(np.isfinite(ma60), (c_q - ma60) / s_atr, 0.0)
    d_box = np.where(np.isfinite(prior_lo), (c_q - prior_lo) / s_atr, 0.0)
    l_d_box = np.where(np.isfinite(prior_lo), (l_q - prior_lo) / s_atr, 0.0)
    d_chip = np.where(np.isfinite(chip_px), (c_q - chip_px) / s_atr, 0.0)
    l_d_chip = np.where(np.isfinite(chip_px), (l_q - chip_px) / s_atr, 0.0)

    hit_fast = ma_bull & (c_q >= ma60) & (c_q >= ma20 - 0.35 * s_atr) & ((l_q <= ma20 + 0.60 * s_atr) | (c_q <= ma20 + 0.60 * s_atr))
    hit_slow = ma_bull & (c_q >= ma60 - 0.15 * s_atr) & ((l_q <= ma60 + 0.60 * s_atr) | (c_q <= ma60 + 0.60 * s_atr))
    hit_env = (~ma_bear) & np.isfinite(prior_wick_lo) & (c_q >= prior_wick_lo) & ((l_d_box <= 0.55) | (d_box <= 0.55)) & (d_box >= -0.30)
    hit_skel = hit_fast | hit_slow | hit_env
    hit_chip = (~ma_bear) & np.isfinite(chip_px) & (d_chip >= -0.20) & ((np.abs(l_d_chip) <= 0.60) | ((d_chip >= 0.0) & (d_chip <= 0.75)))

    has_pv = np.isfinite(prev_v) & (prev_v > 0.0)
    has_ma = np.isfinite(vol_ma20) & (vol_ma20 > 0.0)
    v_ref = np.where(has_pv & has_ma, np.minimum(prev_v, vol_ma20), np.where(has_pv, prev_v, np.where(has_ma, vol_ma20, np.nan)))
    vol_expand = traded & (has_pv | has_ma) & (vol_m >= 1.15 * v_ref)
    rail_brk = vol_expand & (
        (np.isfinite(prior_wick_lo) & (c_q < prior_wick_lo))
        | (np.isfinite(ma60) & (c_q < ma60 - 0.35 * s_atr) & (c_q < prev_c))
    )

    ret5 = np.zeros((t_len, n_len), dtype=np.float64)
    if t_len > 5:
        ok5 = (c_q[:-5] > 0) & np.isfinite(c_q[:-5]) & np.isfinite(c_q[5:])
        ret5[5:][ok5] = c_q[5:][ok5] / c_q[:-5][ok5] - 1.0
    midair_chase = (~hit_skel) & (~hit_chip) & (~ma_bear) & ((d_fast > 1.35) | (d_chip > 1.65) | (ret5 > 0.12))

    # 1) sp_skel_chip_res: higher = stronger causal skeleton x 120d chip peak dual static resonance (G3 > G1 > G2 > G4)
    prox = np.minimum(np.abs(d_chip), np.minimum(np.abs(d_fast), np.abs(d_box)))
    res_score = (
        np.where(hit_skel & hit_chip, 2.20, np.where(hit_skel | hit_chip, 1.05, -0.15))
        - 0.22 * np.clip(prox, 0.0, 6.0)
        + np.where(ma_bull, 0.25, 0.0)
        - np.where(ma_bear, 1.35, 0.0)
        - np.where(rail_brk, 1.85, 0.0)
    )

    # 2) sp_anti_chase_brk: higher = safer anchored structure; deeply negative on G4 breakdown or G2 mid-air chase
    chase_excess = np.clip(np.maximum(d_fast - 1.35, 0.0) + 0.7 * np.maximum(d_chip - 1.50, 0.0), 0.0, 6.0)
    guard_score = (
        np.where(hit_skel & hit_chip, 1.25, np.where(hit_skel | hit_chip, 0.85, 0.20))
        - np.where(midair_chase, 1.75 + 0.35 * chase_excess, 0.05 * chase_excess)
        - np.where(ma_bear & (d_slow < 0.0), 2.15, 0.0)
        - np.where(rail_brk, 3.30, 0.0)
    )

    valid_px = traded & np.isfinite(c_q) & (c_q > 0)
    return np.where(valid_px, res_score, np.nan), np.where(valid_px, guard_score, np.nan)


def diagnose_snapshot_spatial(
    ctx: Any,
    codes: List[str],
    asof_d8: str,
    float_map: Dict[str, float],
) -> Dict[str, Dict[str, Any]]:
    """Run exact `kline v0.9.79` + 120d `calc_daily_chips` snapshot classification for Mode B static pool."""
    eff_d8 = norm_d8(asof_d8)
    clean_codes = sorted({str(c).strip().upper() for c in codes if str(c).strip()})
    if not eff_d8 or not clean_codes:
        return {}
    min_d8 = (datetime.strptime(eff_d8, "%Y%m%d") - timedelta(days=420)).strftime("%Y%m%d")
    bmap = load_qfq_bars_from_track_pool(ctx, clean_codes, min_date=min_d8, max_date=eff_d8, anchor_date=eff_d8)
    out: Dict[str, Dict[str, Any]] = {}
    for code in clean_codes:
        seq = bmap.get(code) or []
        if len(seq) < 20:
            continue
        fsh = float(float_map.get(code) or float_map.get(code[:6]) or 0.0)
        raw_seq = [{**b, "float_shares": fsh} for b in seq if norm_d8(b.get("trade_date")) <= eff_d8]
        if len(raw_seq) < 20:
            continue
        sp = classify_spatial_resonance(raw_seq, len(raw_seq) - 1, code=code, has_b2=False, is_bull_amv=False, chip_win=120)
        out[code] = sp
    return out
