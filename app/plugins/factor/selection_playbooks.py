# -*- coding: utf-8 -*-
"""panel-v2 Factor Workbench V1.9 — Single-Source Causal Selection Playbooks (`selection_playbooks.py`, <= 340 lines).

Vectorized 2D `[T, N]` causal implementations of the 7 panel selection playbooks + defensive peer benchmark,
aligned directly with `app/shared/selection_public_math.py`.
Strictly forbids OR-stitching single-day snapshot tables (`buy_signal.db`, `perfect_chart/*.json`, `slot_*.json`).
"""
from __future__ import annotations

import bisect
import contextlib
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
import numpy as np

from app.shared.arena_qfq import is_index_or_breadth_code, norm_d8
from app.shared.plugin_kit import TTLCache, load_sibling_module as _load_sibling

_store = _load_sibling(__file__, __package__ or "", "factor", "tensor_store")

PLAYBOOK_SCHEMA_VER = "playbook_v19_2"
_PLAYBOOK_MEM_CACHE = TTLCache(max_size=6)
_OHLCV_MEM_CACHE = TTLCache(max_size=4)

BUILTIN_SELECTION_PLAYBOOKS: Tuple[Dict[str, Any], ...] = (
    {"id": "sel:b1", "label": "B1 缩量低吸", "default_horizon": 10, "desc": "双线多头+缩量回踩支撑且J值低位转强"},
    {"id": "sel:b2", "label": "B2 放量突破", "default_horizon": 20, "desc": "多头趋势+放量实体阳线突破起跳"},
    {"id": "sel:b3", "label": "B3 强势中继", "default_horizon": 5, "desc": "B2放量突破次日缩量企稳不破阳线实体的右侧中继"},
    {"id": "sel:brick", "label": "砖形图转强", "default_horizon": 10, "desc": "均线多头下绿砖缩量转红砖反包确立"},
    {"id": "sel:needle", "label": "单针急洗", "default_horizon": 5, "desc": "长周期强势+短周期RSV急杀洗盘承接"},
    {"id": "sel:p35_def", "label": "P35 倍量防守", "default_horizon": 10, "desc": "倍量重炮阳柱后缩量回踩砖形/单针与关键K下影防守"},
    {"id": "sel:pc_sa", "label": "多战法共振", "default_horizon": 20, "desc": "双战法同日触发或趋势量价高分截面因果共振"},
)

PLAYBOOK_IDS: Tuple[str, ...] = tuple(p["id"] for p in BUILTIN_SELECTION_PLAYBOOKS)
PLAYBOOK_DEFAULT_HORIZON: Dict[str, int] = {p["id"]: int(p["default_horizon"]) for p in BUILTIN_SELECTION_PLAYBOOKS}
ALL_MASK_KEYS: Tuple[str, ...] = (
    *PLAYBOOK_IDS,
    "peer_b1",
    "peer_b2",
    "peer_brick",
    "peer_needle",
    "peer_defense",
)


def _sma_cn_2d(mat: np.ndarray, n: int, m: int = 1) -> np.ndarray:
    """Vectorized Tonghuashun `SMA(X, N, M)` across columns (strictly forward causal `0..t`)."""
    t_len, n_len = mat.shape
    out = np.full((t_len, n_len), np.nan, dtype=np.float64)
    alpha = float(m) / float(n)
    cur = np.full(n_len, np.nan, dtype=np.float64)
    for t in range(t_len):
        row = mat[t]
        fin = np.isfinite(row)
        init = fin & ~np.isfinite(cur)
        upd = fin & np.isfinite(cur)
        cur[init] = row[init]
        cur[upd] = alpha * row[upd] + (1.0 - alpha) * cur[upd]
        out[t] = cur
    return out


def _ema_2d(mat: np.ndarray, span: int) -> np.ndarray:
    return _sma_cn_2d(mat, span + 1, 2)


def _roll_extrema_2d(mat: np.ndarray, win: int, is_max: bool) -> np.ndarray:
    t_len, n_len = mat.shape
    out = np.full((t_len, n_len), np.nan, dtype=np.float64)
    fn = np.nanmax if is_max else np.nanmin
    for t in range(t_len):
        seg = mat[max(0, t - win + 1) : t + 1]
        has_v = np.any(np.isfinite(seg), axis=0)
        if np.any(has_v):
            out[t, has_v] = fn(seg[:, has_v], axis=0)
    return out


def _roll_count_2d(cond: np.ndarray, win: int) -> np.ndarray:
    """Causal rolling count of True booleans over `[max(0, t-win+1) .. t]`."""
    c_int = cond.astype(np.int32)
    csum = np.vstack([np.zeros((1, cond.shape[1]), dtype=np.int32), np.cumsum(c_int, axis=0)])
    t_idx = np.arange(1, cond.shape[0] + 1)
    lo_idx = np.maximum(0, t_idx - int(win))
    return csum[t_idx] - csum[lo_idx]


def _barslast_2d(cond: np.ndarray) -> np.ndarray:
    """Causal `BARSLAST(cond)` in 2D (`NaN` before first trigger)."""
    t_len, n_len = cond.shape
    out = np.full((t_len, n_len), np.nan, dtype=np.float64)
    last = np.full(n_len, -1, dtype=np.int32)
    for t in range(t_len):
        hit = cond[t]
        last = np.where(hit, t, last)
        valid = last >= 0
        out[t, valid] = float(t) - last[valid].astype(np.float64)
    return out


def compute_playbook_masks_from_ohlcv(
    o_q: np.ndarray,
    h_q: np.ndarray,
    l_q: np.ndarray,
    c_q: np.ndarray,
    v_m: np.ndarray,
    um_ev: np.ndarray,
    *,
    quadrant_ev: Optional[np.ndarray] = None,
    pv_corr_ev: Optional[np.ndarray] = None,
) -> Dict[str, np.ndarray]:
    """Pure causal `[T_all, N] -> [T_ev, N]` playbook signal generator (zero future leakage)."""
    t_all, n_len = c_q.shape
    t_ev = um_ev.shape[0]
    sl_ev = slice(t_all - t_ev, t_all)

    prev_c = np.vstack([np.full((1, n_len), np.nan), c_q[:-1]])
    prev_v = np.vstack([np.zeros((1, n_len), dtype=np.float64), v_m[:-1]])
    pct = np.where(prev_c > 0, (c_q / np.maximum(prev_c, 1e-8) - 1.0) * 100.0, 0.0)
    prev_pct = np.vstack([np.zeros((1, n_len), dtype=np.float64), pct[:-1]])
    amp_d = np.where(prev_c > 0, (h_q - l_q) / np.maximum(prev_c, 1e-8) * 100.0, 0.0)
    body_d = np.where(prev_c > 0, (o_q - c_q) / np.maximum(prev_c, 1e-8) * 100.0, 0.0)

    # Dual-line skeleton (`ST_T1` = EMA(EMA(C,10),10), `LT_T1` = (MA14+MA28+MA57+MA114)/4)
    st_t1 = _ema_2d(_ema_2d(c_q, 10), 10)
    ma5 = _store._rolling_mean_2d(c_q, 5)
    prev_ma5 = np.vstack([ma5[:1], ma5[:-1]])
    ma14 = _store._rolling_mean_2d(c_q, 14)
    ma28 = _store._rolling_mean_2d(c_q, 28)
    ma57 = _store._rolling_mean_2d(c_q, 57)
    ma114 = _store._rolling_mean_2d(c_q, 114)
    lt_t1 = (
        np.where(np.isfinite(ma14) & np.isfinite(ma28) & np.isfinite(ma57) & np.isfinite(ma114), (ma14 + ma28 + ma57 + ma114) / 4.0, np.nan)
        if t_all >= 114
        else np.where(np.isfinite(ma57), (ma14 + ma28 + ma57) / 3.0, ma28)
    )
    prev_st = np.vstack([st_t1[:1], st_t1[:-1]])
    prev_lt = np.vstack([lt_t1[:1], lt_t1[:-1]])

    cross_st_lt = (st_t1 > lt_t1) & (prev_st <= prev_lt)
    c_days = _barslast_2d(cross_st_lt)
    lt_dir = np.where(lt_t1 >= prev_lt * 0.9999, 1, -1)
    prev_lt_dir = np.vstack([lt_dir[:1], lt_dir[:-1]])
    flip_c30 = _roll_count_2d(lt_dir != prev_lt_dir, 30)
    waiver = ((c_days >= 0.0) & (c_days <= 30.0) & (st_t1 > lt_t1)) | (st_t1 > lt_t1 * 1.03)
    lt_filter = (flip_c30 <= 2) | waiver

    # KDJ(9,3,3) & RSI(6)
    ll9, hh9 = _roll_extrema_2d(l_q, 9, False), _roll_extrema_2d(h_q, 9, True)
    rsv9 = np.where(np.isfinite(hh9), (c_q - ll9) / np.maximum(hh9 - ll9 + 0.001, 1e-6) * 100.0, 50.0)
    k_kdj = _sma_cn_2d(rsv9, 3, 1)
    d_kdj = _sma_cn_2d(k_kdj, 3, 1)
    j_kdj = 3.0 * k_kdj - 2.0 * d_kdj
    prev_j = np.vstack([j_kdj[:1], j_kdj[:-1]])
    prev2_j = np.vstack([prev_j[:1], prev_j[:-1]])
    ll_j8 = _roll_extrema_2d(j_kdj, 8, False)

    cdiff = np.where(np.isfinite(prev_c), c_q - prev_c, np.nan)
    rsi6 = _sma_cn_2d(np.maximum(cdiff, 0.0), 6, 1) / np.maximum(_sma_cn_2d(np.abs(cdiff), 6, 1), 1e-8) * 100.0
    prev_rsi6 = np.vstack([rsi6[:1], rsi6[:-1]])

    v_pos = np.where(v_m > 0, v_m, np.nan)
    vm3 = _store._rolling_mean_2d(v_pos, 3)
    vm5 = _store._rolling_mean_2d(v_pos, 5)
    vm10 = _store._rolling_mean_2d(v_pos, 10)
    vm20 = _store._rolling_mean_2d(v_pos, 20)
    ll_v10 = _roll_extrema_2d(v_pos, 10, False)

    # Brick series (`compute_brick_series` + `compute_brick`: exact `ZHU_P | ZHU_O` alignment with selection_public_math)
    ll4, hh4 = _roll_extrema_2d(l_q, 4, False), _roll_extrema_2d(h_q, 4, True)
    hl4 = np.where(np.isfinite(hh4) & np.isfinite(ll4), hh4 - ll4 + 0.001, np.nan)
    var2a = _sma_cn_2d(np.where(hl4 != 0.0, (hh4 - c_q) / hl4 * 100.0 - 90.0, np.nan), 4, 1)
    var5a = _sma_cn_2d(_sma_cn_2d(np.where(hl4 != 0.0, (c_q - ll4) / hl4 * 100.0, np.nan), 6, 1), 6, 1)
    brick = np.where(np.isfinite(var5a) & np.isfinite(var2a) & ((var5a - var2a) > 4.0), (var5a - var2a) - 4.0, 0.0)
    br_1 = np.vstack([np.full((1, n_len), np.nan), brick[:-1]])
    br_2 = np.vstack([np.full((1, n_len), np.nan), br_1[:-1]])
    br_3 = np.vstack([np.full((1, n_len), np.nan), br_2[:-1]])
    today_is_red = np.isfinite(br_1) & (brick > br_1)
    red_1st = np.isfinite(br_1) & np.isfinite(br_2) & ((br_1 <= 0.0) | (br_2 >= br_1)) & (brick > br_1)
    y_green = np.isfinite(br_1) & np.isfinite(br_2) & ((br_1 < br_2) | ((br_1 == 0.0) & (br_2 > 0.0)))
    brick_rev = today_is_red & y_green & ((brick - br_1) >= (br_2 - br_1) * 0.66) & ((brick - br_1) > 0.0)
    trend_up_br = (st_t1 > lt_t1) & (c_q >= st_t1)
    hhv15 = _roll_extrema_2d(h_q, 15, True)
    bl_h15 = _barslast_2d(np.isfinite(hhv15) & (h_q >= hhv15 - 1e-12))
    adj_br = np.vstack([np.full((1, n_len), np.nan), bl_h15[:-1] + 1.0])
    cand_zp = trend_up_br & brick_rev & np.isfinite(adj_br) & (adj_br >= 3.0) & (adj_br <= 12.0)
    zhu_p = np.zeros((t_all, n_len), dtype=bool)
    for ti, ji in zip(*np.nonzero(cand_zp)):
        if ti >= 1 and np.isfinite(adj_br[ti - 1, ji]) and adj_br[ti - 1, ji] > 0.0 and np.isfinite(st_t1[ti - 1, ji]):
            lo_idx = max(0, (ti - 1) - int(adj_br[ti - 1, ji]) + 1)
            seg_h, seg_l = h_q[lo_idx:ti, ji], l_q[lo_idx:ti, ji]
            if np.any(np.isfinite(seg_h)) and np.any(np.isfinite(seg_l)):
                r_hi, r_lo = float(np.nanmax(seg_h)), float(np.nanmin(seg_l))
                if (r_lo + 0.001) != 0.0 and ((r_hi - r_lo) / (r_lo + 0.001) * 100.0 < 20.0) and (r_lo >= st_t1[ti - 1, ji] * 0.97):
                    zhu_p[ti, ji] = True
    v_1_nan = np.vstack([np.full((1, n_len), np.nan), v_m[:-1]])
    v_2_nan = np.vstack([np.full((1, n_len), np.nan), v_1_nan[:-1]])
    c_2_nan = np.vstack([np.full((1, n_len), np.nan), prev_c[:-1]])
    h_1_nan = np.vstack([np.full((1, n_len), np.nan), h_q[:-1]])
    zhu_o = (
        trend_up_br & np.isfinite(br_2) & np.isfinite(br_3) & (br_2 >= br_3) & (br_2 > 0.0)
        & np.isfinite(br_1) & (br_1 < br_2) & np.isfinite(v_1_nan) & np.isfinite(v_2_nan) & (v_1_nan < v_2_nan)
        & np.isfinite(prev_c) & np.isfinite(c_2_nan) & (c_2_nan > 0.0) & ((prev_c / np.maximum(c_2_nan, 1e-8)) >= 0.92)
        & today_is_red & ((np.isfinite(h_1_nan) & (c_q > h_1_nan)) | ((prev_c > 0.0) & ((c_q / np.maximum(prev_c, 1e-8)) > 1.04)))
    )
    m_brick = zhu_p | zhu_o

    # 1) B1 (`compute_b1`: cool-off safe mode + volume shrink + low J turn / top resonance)
    hh20, ll20 = _roll_extrema_2d(h_q, 20, True), _roll_extrema_2d(l_q, 20, False)
    rng20 = (hh20 - ll20) / np.maximum(ll20, 1e-8) * 100.0
    bad_dump = ((body_d > 6.0) | (-pct > 5.5)) & ((v_m > vm5 * 1.3) | (v_m > vm10 * 1.5)) & (rng20 > 15.0)
    dday = np.nan_to_num(_barslast_2d(bad_dump), nan=1e6)
    cool_off = np.where(_roll_count_2d(bad_dump, 10) >= 2, 10.0, 5.0)
    near_ma5 = (c_q > ma5) | (ma5 >= prev_ma5) | (np.abs(c_q - ma5) / np.maximum(ma5, 1e-8) * 100.0 < 1.5)
    safe_mode = (dday >= cool_off) & np.where((dday >= cool_off) & (dday <= 15.0), (amp_d <= 10.0) & (pct >= -4.0) & (pct <= 4.0) & near_ma5, True)
    sw_h30, sw_l30 = _roll_extrema_2d(h_q, 30, True), _roll_extrema_2d(l_q, 30, False)
    sw_up = (sw_h30 - sw_l30) / np.maximum(sw_l30, 1e-8) * 100.0
    cur_dd = (sw_h30 - l_q) / np.maximum(sw_h30, 1e-8) * 100.0
    flat_z = (sw_up > 40.0) & (cur_dd / np.maximum(sw_up + 0.001, 1e-6) < 0.35)
    v_shrink = vm3 < vm10
    env_ok = (st_t1 > lt_t1) & (c_q >= lt_t1 * 0.95) & (pct > -3.0) & safe_mode & v_shrink & (flat_z | ((sw_up <= 40.0) & (cur_dd < 20.0))) & lt_filter
    phys_ok = ((v_m <= ll_v10 * 1.1) & (np.abs(body_d) < 3.7)) | v_shrink
    b1_y = env_ok & (j_kdj < 16.0) & (rsi6 > prev_rsi6) & (c_q > o_q) & (pct <= 4.0)
    b1_w = env_ok & (j_kdj < 16.0) & phys_ok & (~b1_y) & (pct <= 4.0)
    j_cur_ok = j_kdj < np.where(flat_z, 35.0, 30.0)
    j_his_ok = ll_j8 < np.where(flat_z, 30.0, 22.0)
    top_res = env_ok & red_1st & j_cur_ok & j_his_ok & (((rsi6 > prev_rsi6) & (c_q > o_q)) | phys_ok) & (pct <= 4.0)
    m_b1 = b1_y | b1_w | top_res

    # 2) B2 & 3) B3 (`compute_b234`: first breakout in J-upswing + next-day true <=0.9x volume shrink relay)
    j_up = j_kdj > prev_j
    up_days = _barslast_2d(j_up & (prev_j <= prev2_j))
    k_shape = ((h_q - np.maximum(c_q, o_q)) <= np.maximum(0.0, c_q - np.minimum(o_q, np.where(np.isfinite(prev_c), prev_c, o_q)))) & (c_q > prev_c)
    tr_ok = waiver | ((st_t1 > lt_t1) & (c_q > lt_t1) & (flip_c30 <= 2))
    above_lt = c_q > lt_t1
    raw_b2 = (pct >= 3.7) & (v_m > prev_v) & k_shape & (prev_pct < 3.7) & (prev_j < 39.0) & j_up & tr_ok & above_lt
    m_b2 = np.zeros((t_all, n_len), dtype=bool)
    raw_csum = np.vstack([np.zeros((1, n_len), dtype=np.int32), np.cumsum(raw_b2.astype(np.int32), axis=0)])
    for t in range(t_all):
        js = np.flatnonzero(raw_b2[t] & np.isfinite(up_days[t]))
        if len(js):
            lo = np.maximum(0, t - up_days[t, js].astype(np.int32))
            cnt_in_wave = raw_csum[t + 1, js] - raw_csum[lo, js]
            m_b2[t, js[cnt_in_wave == 1]] = True
    b2_prev = np.vstack([np.zeros((1, n_len), dtype=bool), m_b2[:-1]])
    m_b3 = b2_prev & (np.abs(pct) < 5.05) & (v_m > 0) & (v_m <= prev_v * 0.90) & j_up & tr_ok & above_lt

    # 5) Single Needle (`compute_needle`: A_GOLD | B_WHITE)
    ll3, hhc3 = _roll_extrema_2d(l_q, 3, False), _roll_extrema_2d(c_q, 3, True)
    ll21, hhc21 = _roll_extrema_2d(l_q, 21, False), _roll_extrema_2d(c_q, 21, True)
    short3 = (c_q - ll3) / np.maximum(hhc3 - ll3, 1e-6) * 100.0
    long21 = (c_q - ll21) / np.maximum(hhc21 - ll21, 1e-6) * 100.0
    a_gold = ((long21 >= 79.0) & (short3 <= 30.0)) | (((long21 - short3) > 58.0) & (long21 > 70.0))
    a_gold_prev = np.vstack([np.zeros((1, n_len), dtype=bool), a_gold[:-1]])
    e6 = _roll_count_2d(long21 > 80.0, 6) == 6
    e4 = _roll_count_2d(long21 > 80.0, 4) == 4
    e9 = _roll_count_2d(long21 > 85.0, 9) == 9
    b_white = (
        ((_roll_count_2d(short3 < 70.0, 5) >= 3) & e6 & (short3 < 70.0))
        | ((_roll_count_2d(short3 < 60.0, 3) >= 2) & e4 & (short3 < 60.0))
        | (a_gold_prev & (long21 > 75.0) & (short3 < 50.0))
        | ((_roll_count_2d(short3 < 75.0, 8) >= 4) & e9 & (short3 < 60.0))
    )
    m_needle = a_gold | b_white

    # 6) P35 Double-Volume Pillar Defense (`sel:p35_def`, strictly requires `recent_dv`) + Pure Lower-Shadow Hold (`peer_defense`)
    lw_sh = (np.minimum(o_q, c_q) - l_q) / np.maximum(h_q - l_q, np.maximum(c_q * 1e-3, 1e-6))
    m_def = (v_m > 0) & (v_m <= vm20 * 0.78) & (lw_sh >= 0.34) & (c_q >= ll20 * 1.005) & (c_q <= hh20 * 0.93) & (pct >= -3.5) & (pct <= 2.6)
    double_v = ((np.isfinite(v_1_nan) & (v_m >= v_1_nan * 1.9)) | (v_m >= vm5 * 2.0)) & (c_q > o_q)
    yin_heavy = ((c_q < o_q) | (c_q < prev_c)) & (v_m > vm10 * 1.2)
    recent_dv = (_roll_count_2d(double_v, 18) - double_v.astype(np.int32)) >= 1
    no_heavy_dump = _roll_count_2d(yin_heavy, 10) <= 1
    m_p35 = (m_def | m_brick | m_needle) & recent_dv & no_heavy_dump & (v_m > 0) & (v_m <= vm10 * 0.95)

    # Slice to evaluation window `[T_ev, N]` & apply PIT universe mask
    ev_b1 = m_b1[sl_ev] & um_ev
    ev_b2 = m_b2[sl_ev] & um_ev
    ev_b3 = m_b3[sl_ev] & um_ev
    ev_brick = m_brick[sl_ev] & um_ev
    ev_needle = m_needle[sl_ev] & um_ev
    ev_def = m_def[sl_ev] & um_ev
    ev_p35 = m_p35[sl_ev] & um_ev

    # 7) Causal Multi-Playbook & S/A Structure Resonance (`sel:pc_sa` — zero JSON snapshot stitching!)
    hit_cnt = (
        ev_b1.astype(np.int32)
        + ev_b2.astype(np.int32)
        + ev_b3.astype(np.int32)
        + ev_brick.astype(np.int32)
        + ev_needle.astype(np.int32)
        + ev_def.astype(np.int32)
    )
    ev_pc_sa = (hit_cnt >= 2) & um_ev
    if quadrant_ev is not None and pv_corr_ev is not None:
        any_core = (hit_cnt >= 1) & um_ev
        for t in range(t_ev):
            v = um_ev[t] & np.isfinite(quadrant_ev[t]) & np.isfinite(pv_corr_ev[t])
            if int(np.sum(v)) >= 12:
                sc = quadrant_ev[t] + 0.8 * pv_corr_ev[t]
                thr = float(np.percentile(sc[v], 78.0))
                ev_pc_sa[t] |= any_core[t] & v & (sc >= thr)

    return {
        "sel:b1": ev_b1,
        "sel:b2": ev_b2,
        "sel:b3": ev_b3,
        "sel:brick": ev_brick,
        "sel:needle": ev_needle,
        "sel:p35_def": ev_p35,
        "sel:pc_sa": ev_pc_sa,
        "peer_b1": ev_b1,
        "peer_b2": ev_b2,
        "peer_brick": ev_brick,
        "peer_needle": ev_needle,
        "peer_defense": ev_def,
    }


def _load_bulk_qfq_matrices(
    ctx: Any, codes: List[str], all_dates: List[str], eff_d8: str
) -> Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Vectorized bulk QFQ OHLCV loader (~35x faster than per-stock dict loops, 100% aligned with arena_qfq)."""
    t_all, n_len = len(all_dates), len(codes)
    o_q, h_q, l_q, c_q = [np.full((t_all, n_len), np.nan, dtype=np.float64) for _ in range(4)]
    v_m = np.zeros((t_all, n_len), dtype=np.float64)
    if not codes or not all_dates:
        return o_q, h_q, l_q, c_q, v_m
    d_to_i = {d: i for i, d in enumerate(all_dates)}
    c_to_j = {str(c).upper(): j for j, c in enumerate(codes)}
    lo_d8 = all_dates[0]
    is_idx = np.array([is_index_or_breadth_code(c) for c in codes], dtype=bool)
    f_last = ["99991231" if is_idx[j] else "" for j in range(n_len)]

    conn = ctx.db_read("track_pool.db")
    try:
        k_cols = {str(r[1]).lower() for r in conn.execute("PRAGMA table_info(kline)").fetchall()}
        if not {"ts_code", "trade_date", "close"}.issubset(k_cols):
            return o_q, h_q, l_q, c_q, v_m
        f_cols = {str(r[1]).lower() for r in conn.execute("PRAGMA table_info(factor)").fetchall()}
        has_factor = {"ts_code", "trade_date", "qfq_scale", "qfq_offset"}.issubset(f_cols)
        c_cols = {str(r[1]).lower() for r in conn.execute("PRAGMA table_info(corp_action)").fetchall()}
        has_corp = {"ts_code", "event_date", "m", "c"}.issubset(c_cols)

        sel_o = "open" if "open" in k_cols else "close"
        sel_h = "high" if "high" in k_cols else "close"
        sel_l = "low" if "low" in k_cols else "close"
        sel_v = "vol" if "vol" in k_cols else ("volume" if "volume" in k_cols else "0")

        ro, rh, rl, rc = [np.full((t_all, n_len), np.nan, dtype=np.float64) for _ in range(4)]

        def _ingest_kline_rows(rows: Any) -> None:
            for r in rows:
                if (j := c_to_j.get(str(r[0] or "").upper())) is None:
                    continue
                if (ti := d_to_i.get(norm_d8(r[1]))) is None or r[5] is None:
                    continue
                c_v = float(r[5])
                if c_v <= 0.0:
                    continue
                o_v = float(r[2]) if (r[2] is not None and float(r[2]) > 0.0) else c_v
                h_v = float(r[3]) if (r[3] is not None and float(r[3]) > 0.0) else max(o_v, c_v)
                l_v = float(r[4]) if (r[4] is not None and float(r[4]) > 0.0) else min(o_v, c_v)
                ro[ti, j], rh[ti, j], rl[ti, j], rc[ti, j] = o_v, h_v, l_v, c_v
                v_m[ti, j] = float(r[6] or 0.0)

        use_chunks = 0 < n_len <= 900
        up_codes = [str(c).upper() for c in codes]
        if use_chunks:
            for ci in range(0, n_len, 600):
                sub_c = up_codes[ci : ci + 600]
                ph = ",".join("?" for _ in sub_c)
                _ingest_kline_rows(conn.execute(
                    f"SELECT ts_code, trade_date, {sel_o}, {sel_h}, {sel_l}, close, {sel_v} "
                    f"FROM kline WHERE ts_code IN ({ph}) AND trade_date >= ? AND trade_date <= ?",
                    (*sub_c, lo_d8, eff_d8),
                ))
        else:
            _ingest_kline_rows(conn.execute(
                f"SELECT ts_code, trade_date, {sel_o}, {sel_h}, {sel_l}, close, {sel_v} "
                f"FROM kline WHERE trade_date >= ? AND trade_date <= ?",
                (lo_d8, eff_d8),
            ))

        eff_s = np.ones((t_all, n_len), dtype=np.float64)
        eff_b = np.zeros((t_all, n_len), dtype=np.float64)
        if has_factor:
            s_anc = np.ones(n_len, dtype=np.float64)
            b_anc = np.zeros(n_len, dtype=np.float64)
            for r in conn.execute(
                "SELECT f.ts_code, f.trade_date, f.qfq_scale, f.qfq_offset FROM factor f "
                "JOIN (SELECT ts_code, MAX(trade_date) AS md FROM factor WHERE trade_date <= ? GROUP BY ts_code) m "
                "ON f.ts_code = m.ts_code AND f.trade_date = m.md",
                (eff_d8,),
            ):
                j = c_to_j.get(str(r[0] or "").upper())
                if j is not None and not is_idx[j] and r[2] is not None and float(r[2]) > 0.0:
                    s_anc[j], b_anc[j], f_last[j] = float(r[2]), float(r[3] or 0.0), norm_d8(r[1])

            sd_m = np.ones((t_all, n_len), dtype=np.float64)
            bd_m = np.zeros((t_all, n_len), dtype=np.float64)
            if use_chunks:
                for ci in range(0, n_len, 600):
                    sub_c = up_codes[ci : ci + 600]
                    ph = ",".join("?" for _ in sub_c)
                    for r in conn.execute(
                        f"SELECT ts_code, trade_date, qfq_scale, qfq_offset FROM factor WHERE ts_code IN ({ph}) AND trade_date >= ? AND trade_date <= ?",
                        (*sub_c, lo_d8, eff_d8),
                    ):
                        j = c_to_j.get(str(r[0] or "").upper())
                        if j is not None and (ti := d_to_i.get(norm_d8(r[1]))) is not None and r[2] is not None:
                            if float(r[2]) > 0.0:
                                sd_m[ti, j] = float(r[2])
                            bd_m[ti, j] = float(r[3] or 0.0)
            else:
                for r in conn.execute(
                    "SELECT ts_code, trade_date, qfq_scale, qfq_offset FROM factor WHERE trade_date >= ? AND trade_date <= ?",
                    (lo_d8, eff_d8),
                ):
                    j = c_to_j.get(str(r[0] or "").upper())
                    if j is not None and (ti := d_to_i.get(norm_d8(r[1]))) is not None and r[2] is not None:
                        if float(r[2]) > 0.0:
                            sd_m[ti, j] = float(r[2])
                        bd_m[ti, j] = float(r[3] or 0.0)

            eff_s = sd_m / s_anc[None, :]
            eff_b = (bd_m - b_anc[None, :]) / s_anc[None, :]
            if np.any(is_idx):
                eff_s[:, is_idx], eff_b[:, is_idx] = 1.0, 0.0

        if has_corp:
            for r_ca in conn.execute(
                "SELECT ts_code, event_date, m, c FROM corp_action WHERE event_date <= ? ORDER BY event_date ASC",
                (int(eff_d8),),
            ):
                j = c_to_j.get(str(r_ca[0] or "").upper())
                ed8 = norm_d8(r_ca[1])
                if j is not None and ed8 and not is_idx[j] and ed8 > f_last[j]:
                    m_v, c_v = float(r_ca[2] or 1.0), float(r_ca[3] or 0.0)
                    if m_v > 0.0 and (abs(m_v - 1.0) > 1e-9 or abs(c_v) > 1e-9):
                        cut_ti = bisect.bisect_left(all_dates, ed8)
                        if cut_ti > 0:
                            eff_s[:cut_ti, j] /= m_v
                            eff_b[:cut_ti, j] = (eff_b[:cut_ti, j] - c_v) / m_v
    finally:
        conn.close()

    valid = np.isfinite(rc)
    for src, dst in ((ro, o_q), (rh, h_q), (rl, l_q), (rc, c_q)):
        adj = src * eff_s + eff_b
        dst[valid] = np.round(np.where(adj[valid] > 0.0, adj[valid], (src * eff_s)[valid]), 3)
    return o_q, h_q, l_q, c_q, v_m


def load_eval_ohlcv_with_warmup(ctx: Any, cube: Dict[str, Any], *, warmup_bars: int = 125) -> Dict[str, Any]:
    """Load & forward-fill causal QFQ `[T_all, N]` OHLCV + raw `traded` mask (shared by playbooks & exit_rules)."""
    eff_d8 = str(cube["cutoff_d8"])
    dates_ev, codes = list(cube["dates"]), list(cube["codes"])
    t_ev, n_len = len(dates_ev), len(codes)
    okey = (str(getattr(ctx, "data_dir", "")), cube.get("cache_scope"), eff_d8, t_ev, n_len, int(warmup_bars))
    if (hit := _OHLCV_MEM_CACHE.get(okey, ttl=3600.0)) is not None:
        return hit

    warm_dates: List[str] = []
    if dates_ev and hasattr(ctx, "db_read"):
        warm_d8 = (datetime.strptime(dates_ev[0], "%Y%m%d") - timedelta(days=max(195, int(warmup_bars * 1.6)))).strftime("%Y%m%d")
        with contextlib.suppress(Exception):
            conn = ctx.db_read("track_pool.db")
            try:
                cal = conn.execute(
                    "SELECT DISTINCT trade_date FROM kline WHERE ts_code IN ('000001.SH','000001.SZ','600519.SH') AND trade_date >= ? AND trade_date <= ? ORDER BY trade_date ASC",
                    (warm_d8, eff_d8),
                ).fetchall()
                if not cal:
                    cal = conn.execute(
                        "SELECT DISTINCT trade_date FROM kline WHERE trade_date >= ? AND trade_date <= ? ORDER BY trade_date ASC",
                        (warm_d8, eff_d8),
                    ).fetchall()
                warm_dates = [norm_d8(r[0]) for r in cal if norm_d8(r[0]) and norm_d8(r[0]) < dates_ev[0]][-int(warmup_bars) :]
            finally:
                conn.close()

    all_dates = [*warm_dates, *dates_ev]
    t_all = len(all_dates)
    o_q, h_q, l_q, c_q, v_m = (
        _load_bulk_qfq_matrices(ctx, codes, all_dates, eff_d8)
        if hasattr(ctx, "db_read")
        else (*[np.full((t_all, n_len), np.nan, dtype=np.float64) for _ in range(4)], np.zeros((t_all, n_len), dtype=np.float64))
    )
    if not np.any(np.isfinite(c_q)) and "open_prices" in cube:
        all_dates, t_all = list(dates_ev), t_ev
        op = np.asarray(cube["open_prices"], dtype=np.float64)
        rc = np.asarray(cube.get("raw_close", op), dtype=np.float64)
        qs = np.asarray(cube.get("qfq_scale", np.ones_like(op)), dtype=np.float64)
        qo = np.asarray(cube.get("qfq_offset", np.zeros_like(op)), dtype=np.float64)
        c_q = np.where(rc > 0, rc * qs + qo, op)
        o_q = np.where(op > 0, op, c_q)
        h_q = np.maximum(o_q, c_q) * 1.008
        l_q = np.minimum(o_q, c_q) * 0.992
        v_m = np.where(np.isfinite(c_q) & (c_q > 0), 1.0, 0.0)

    traded = (v_m > 0) & np.isfinite(c_q) & (c_q > 0)
    for t in range(1, t_all):
        m = ~np.isfinite(c_q[t]) & np.isfinite(c_q[t - 1])
        o_q[t, m], h_q[t, m], l_q[t, m], c_q[t, m] = c_q[t - 1, m], c_q[t - 1, m], c_q[t - 1, m], c_q[t - 1, m]

    bundle = {
        "all_dates": all_dates, "o_q": o_q, "h_q": h_q, "l_q": l_q,
        "c_q": c_q, "v_m": v_m, "traded": traded, "sl_ev": slice(t_all - t_ev, t_all),
    }
    _OHLCV_MEM_CACHE.set(okey, bundle)
    return bundle


def get_or_build_playbook_masks(ctx: Any, cube: Dict[str, Any]) -> Dict[str, np.ndarray]:
    """Return cached `[T, N]` causal boolean masks for all 7 selection playbooks + 5 peer benchmarks."""
    eff_d8, in_rep = str(cube["cutoff_d8"]), bool(cube["is_replay"])
    dates_ev, codes = list(cube["dates"]), list(cube["codes"])
    t_ev, n_len = len(dates_ev), len(codes)
    mkey = (str(ctx.data_dir), PLAYBOOK_SCHEMA_VER, cube.get("cache_scope"), eff_d8, t_ev, n_len)
    if (hit := _PLAYBOOK_MEM_CACHE.get(mkey, ttl=3600.0)) is not None:
        return hit

    npz_fp = Path(ctx.data_dir) / "cache" / f"playbook_signals_{eff_d8}_{t_ev}_{n_len}.npz"
    if not in_rep and npz_fp.is_file():
        with contextlib.suppress(Exception), np.load(npz_fp, allow_pickle=False) as z:
            if str(z["schema_ver"][0]) == PLAYBOOK_SCHEMA_VER and list(z["codes"].tolist()) == codes:
                loaded = {k: np.unpackbits(z[k], axis=1)[:, :n_len].astype(bool) for k in ALL_MASK_KEYS}
                _PLAYBOOK_MEM_CACHE.set(mkey, loaded)
                return loaded

    ob = load_eval_ohlcv_with_warmup(ctx, cube, warmup_bars=125)
    q_ev = cube["tensor"][:, :, cube["factor_idx"]["dl_quadrant_score"]].astype(np.float64) if "dl_quadrant_score" in cube["factor_idx"] else None
    p_ev = cube["tensor"][:, :, cube["factor_idx"]["pv_corr_10d"]].astype(np.float64) if "pv_corr_10d" in cube["factor_idx"] else None
    masks = compute_playbook_masks_from_ohlcv(ob["o_q"], ob["h_q"], ob["l_q"], ob["c_q"], ob["v_m"], cube["universe_mask"], quadrant_ev=q_ev, pv_corr_ev=p_ev)

    if not in_rep:
        with contextlib.suppress(Exception):
            npz_fp.parent.mkdir(parents=True, exist_ok=True)
            packed = {k: np.packbits(masks[k].astype(np.uint8), axis=1) for k in ALL_MASK_KEYS}
            np.savez_compressed(
                npz_fp,
                schema_ver=np.array([PLAYBOOK_SCHEMA_VER], dtype="U20"),
                codes=np.array(codes, dtype="U12"),
                **packed,
            )
    _PLAYBOOK_MEM_CACHE.set(mkey, masks)
    return masks
