# -*- coding: utf-8 -*-
"""Strictly-causal PIT Spatial Skeleton x 120d Chip-Peak Resonance Engine (Step 2).

Shared read-only math kernel for `tools/selection_top30.py` and `app/plugins/factor/`:
1. Physical truncation `bars_seq[max(0, t_idx - 250) : t_idx + 1]` + signal-day `(qfq_scale, qfq_offset)`
   re-anchoring via `arena_qfq.reanchor_qfq` — future bars and future dividends cancel to exact zero.
2. Direct reuse of `app/plugins/kline/skeleton.py` (`kline v0.9.79`) and 1:1 causal 120-day chip peak.
3. Enforces the Step 1 empirical verdict: 4 conditional pool bonuses (`GO-1..4`), 2 hard vetoes
   (`VETO-1..2`), and strict omission of all 3 falsified rules (`CUT-1..3`).
"""
from __future__ import annotations

import math
import re
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np

from app.plugins.kline import skeleton as _SK
from app.plugins.kline import skeleton_math as _SM
from app.shared.arena_qfq import norm_d8, reanchor_qfq


def _is_fin(v: Any) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(float(v))


def _is_fin_pos(v: Any) -> bool:
    return _is_fin(v) and float(v) > 0.0


def _clamp(v: float, lo: float, hi: float) -> float:
    return lo if v < lo else (hi if v > hi else v)


def compute_pit_vwap_pos(
    qfq_high: float,
    qfq_low: float,
    vol: float,
    amount: float,
    qfq_scale: float = 1.0,
    qfq_offset: float = 0.0,
) -> Optional[float]:
    """Causal per-bar VWAP relative position in `[0, 1]`, isomorphic to `chips_meta.py`."""
    if not (vol > 0.0 and amount > 0.0 and qfq_high > qfq_low + 1e-9 and qfq_scale > 0.0):
        return None
    vwap_q = (amount / vol) * qfq_scale + qfq_offset
    span = qfq_high - qfq_low
    tol = max(0.01, span * 0.02)
    if (qfq_low - tol) <= vwap_q <= (qfq_high + tol):
        return round(_clamp((vwap_q - qfq_low) / span, 0.0, 1.0), 4)
    return None


def _bar_ohlc(bar: Dict[str, Any]) -> Optional[Tuple[float, float, float, float]]:
    c_raw = bar.get("close") if bar.get("close") is not None else bar.get("c")
    if not _is_fin_pos(c_raw):
        return None
    c0 = float(c_raw)
    o_raw = bar.get("open") if bar.get("open") is not None else bar.get("o")
    h_raw = bar.get("high") if bar.get("high") is not None else bar.get("h")
    l_raw = bar.get("low") if bar.get("low") is not None else bar.get("l")
    o0 = float(o_raw) if _is_fin_pos(o_raw) else c0
    h0 = float(h_raw) if _is_fin_pos(h_raw) else c0
    l0 = float(l_raw) if _is_fin_pos(l_raw) else c0
    return (o0, l0, h0, c0) if h0 < l0 else (o0, h0, l0, c0)


def _build_turnover_fe(
    arr: Sequence[Dict[str, Any]], start_floor: int, end_idx: int, decay: float,
) -> Tuple[np.ndarray, int]:
    length = end_idx - start_floor + 1
    fe = np.zeros(length, dtype=np.float64)
    ratios: List[float] = []
    has_any_to = False
    for i in range(start_floor, end_idx + 1):
        b = arr[i]
        to_v, vol_v = b.get("turnover"), (b.get("volume") if b.get("volume") is not None else b.get("v"))
        if _is_fin_pos(to_v):
            has_any_to = True
            if _is_fin_pos(vol_v):
                ratios.append(float(to_v) / float(vol_v))
    if has_any_to:
        ratios.sort()
        med = ratios[len(ratios) // 2] if ratios else 0.0
        for i in range(start_floor, end_idx + 1):
            b = arr[i]
            to_v, vol_v = b.get("turnover"), (b.get("volume") if b.get("volume") is not None else b.get("v"))
            if _is_fin(to_v) and float(to_v) >= 0.0:
                raw_to = float(to_v) / 100.0
            elif _is_fin_pos(vol_v) and med > 0.0:
                raw_to = (float(vol_v) * med) / 100.0
            else:
                raw_to = 0.0
            fe[i - start_floor] = (1.0 - math.exp(-decay * raw_to)) if raw_to > 0.0 else 0.0
        return fe, start_floor

    fb_floor = max(start_floor, end_idx - 209)
    fb_len = max(1, end_idx - fb_floor + 1)
    sum_vol = sum(
        float(v) for i in range(fb_floor, end_idx + 1)
        if _is_fin_pos(v := (arr[i].get("volume") if arr[i].get("volume") is not None else arr[i].get("v")))
    )
    for i in range(fb_floor, end_idx + 1):
        vol_v = arr[i].get("volume") if arr[i].get("volume") is not None else arr[i].get("v")
        v = float(vol_v) if _is_fin_pos(vol_v) else 0.0
        raw_to = (v / sum_vol) if sum_vol > 0.0 else (1.0 / fb_len)
        fe[i - start_floor] = (1.0 - math.exp(-decay * raw_to)) if raw_to > 0.0 else 0.0
    return fe, fb_floor


def _add_point_mass(dist: np.ndarray, lo: float, step: float, bins: int, mid: float, mass: float) -> None:
    pos = _clamp((mid - lo) / step, 0.0, float(bins - 1))
    k0 = int(math.floor(pos))
    f = pos - k0
    dist[k0] += mass * (1.0 - f)
    dist[min(bins - 1, k0 + 1)] += mass * f


def calc_daily_chips(
    bars: Sequence[Dict[str, Any]],
    idx: Optional[int] = None,
    *,
    win: int = 120,
    bins: int = 150,
    decay: float = 1.0,
) -> Optional[Dict[str, Any]]:
    """1:1 causal 120d turnover-decayed chip distribution (`poc_price`), zero future lookahead."""
    n_arr = len(bars)
    if n_arr == 0:
        return None
    a = (n_arr - 1) if idx is None else int(_clamp(math.floor(float(idx)), 0, n_arr - 1))
    n_bins, max_win = max(2, int(bins)), max(1, int(win))
    eff_decay = _clamp(float(decay) if _is_fin(decay) else 1.0, 0.5, 2.0)
    start_floor = max(0, a - max_win + 1)
    fe, fb_floor = _build_turnover_fe(bars, start_floor, a, eff_decay)

    surv, start_idx = 1.0, a
    for i in range(a, fb_floor - 1, -1):
        start_idx = i
        surv *= (1.0 - float(fe[i - start_floor]))
        if (a - i + 1) >= 60 and surv < 0.005:
            break

    hi, lo = -math.inf, math.inf
    parsed_ohlc: List[Optional[Tuple[float, float, float, float]]] = []
    for i in range(start_idx, a + 1):
        p = _bar_ohlc(bars[i])
        parsed_ohlc.append(p)
        if p is not None:
            hi, lo = max(hi, p[1]), min(lo, p[2])
    if not (math.isfinite(hi) and math.isfinite(lo)):
        return None
    if hi <= lo:
        pad = max(0.01, lo * 0.01)
        lo, hi = max(1e-6, lo - pad), hi + pad

    step = max(1e-6, (hi - lo) / float(n_bins - 1))
    half = step * 0.5
    prices = lo + step * np.arange(n_bins, dtype=np.float64)
    dist = np.zeros(n_bins, dtype=np.float64)

    for off, i in enumerate(range(start_idx, a + 1)):
        f = float(fe[i - start_floor])
        dist *= (1.0 - f)
        p = parsed_ohlc[off]
        if f <= 0.0 or p is None:
            continue
        o0, h0, l0, c0 = p
        span = h0 - l0
        vp = bars[i].get("vwap_pos")
        mid = (l0 + float(vp) * span) if (_is_fin(vp) and 0.0 <= float(vp) <= 1.0 and span > 1e-12) else _clamp((o0 + c0 + h0 + l0) * 0.25, l0, h0)
        if span < step:
            _add_point_mass(dist, lo, step, n_bins, mid, f)
            continue
        k_lo = max(0, int(math.floor((l0 - lo) / step)))
        k_hi = min(n_bins - 1, int(math.ceil((h0 - lo) / step)))
        px_sl = prices[k_lo : k_hi + 1]
        seg_lo, seg_hi = np.maximum(l0, px_sl - half), np.minimum(h0, px_sl + half)
        dw = np.maximum(0.0, seg_hi - seg_lo)
        pos_dw = dw > 0.0
        if not np.any(pos_dw):
            _add_point_mass(dist, lo, step, n_bins, mid, f)
            continue
        pm = (seg_lo + seg_hi) * 0.5
        left = pm <= mid
        raw_tri = np.empty_like(pm)
        raw_tri[left] = ((pm[left] - l0) / (mid - l0)) if (mid > l0) else 1.0
        raw_tri[~left] = ((h0 - pm[~left]) / (h0 - mid)) if (h0 > mid) else 1.0
        tri_w = np.where(pos_dw, (0.02 + 0.98 * np.maximum(0.0, raw_tri)) * dw, 0.0)
        tri_sum = float(np.sum(tri_w))
        if tri_sum <= 0.0:
            _add_point_mass(dist, lo, step, n_bins, mid, f)
            continue
        b_lo, b_hi = min(o0, c0), max(o0, c0)
        if b_hi > b_lo:
            body_w = np.where(pos_dw, np.maximum(0.0, np.minimum(seg_hi, b_hi) - np.maximum(seg_lo, b_lo)), 0.0)
            body_sum = float(np.sum(body_w))
            w = (0.65 * (tri_w / tri_sum) + 0.35 * (body_w / body_sum)) if body_sum > 0.0 else (tri_w / tri_sum)
        else:
            w = tri_w / tri_sum
        w_sum = float(np.sum(w))
        if w_sum > 0.0:
            dist[k_lo : k_hi + 1] += w * (f / w_sum)
        else:
            _add_point_mass(dist, lo, step, n_bins, mid, f)

    tot = float(np.sum(dist))
    if not (tot > 0.0):
        return None
    dist /= tot
    poc_idx = int(np.argmax(dist))
    return {"poc_price": float(prices[poc_idx]), "poc_density": float(dist[poc_idx])}


def _reanchor_bar_to_t(raw_bar: Dict[str, Any], s_anc: float, b_anc: float, decimals: int) -> Optional[Dict[str, Any]]:
    rc = raw_bar.get("raw_close") if raw_bar.get("raw_close") is not None else raw_bar.get("close")
    if not _is_fin_pos(rc):
        return None
    rc_f = float(rc)
    ro_raw = raw_bar.get("raw_open") if raw_bar.get("raw_open") is not None else raw_bar.get("open")
    rh_raw = raw_bar.get("raw_high") if raw_bar.get("raw_high") is not None else raw_bar.get("high")
    rl_raw = raw_bar.get("raw_low") if raw_bar.get("raw_low") is not None else raw_bar.get("low")
    ro_f = float(ro_raw) if _is_fin_pos(ro_raw) else rc_f
    rh_f = float(rh_raw) if _is_fin_pos(rh_raw) else max(ro_f, rc_f)
    rl_f = float(rl_raw) if _is_fin_pos(rl_raw) else min(ro_f, rc_f)
    if rh_f < rl_f:
        rh_f, rl_f = rl_f, rh_f

    sd_raw, bd_raw = raw_bar.get("qfq_scale"), raw_bar.get("qfq_offset")
    sd = float(sd_raw) if _is_fin_pos(sd_raw) else 1.0
    bd = float(bd_raw) if (_is_fin_pos(sd_raw) and _is_fin(bd_raw)) else 0.0
    eff_s = round(sd / s_anc, 8)
    eff_b = round((bd - b_anc) / s_anc, 8)
    if abs(eff_s - 1.0) <= 1e-9 and abs(eff_b) <= 1e-9:
        qo, qh, ql, qc = round(ro_f, decimals), round(rh_f, decimals), round(rl_f, decimals), round(rc_f, decimals)
    else:
        qo = reanchor_qfq(ro_f, eff_s, eff_b, 1.0, 0.0, decimals=decimals)
        qh = reanchor_qfq(rh_f, eff_s, eff_b, 1.0, 0.0, decimals=decimals)
        ql = reanchor_qfq(rl_f, eff_s, eff_b, 1.0, 0.0, decimals=decimals)
        qc = reanchor_qfq(rc_f, eff_s, eff_b, 1.0, 0.0, decimals=decimals)
    if qh < ql:
        qh, ql = ql, qh

    vol = max(0.0, float(raw_bar.get("vol") if raw_bar.get("vol") is not None else (raw_bar.get("volume") or 0.0)))
    amt = max(0.0, float(raw_bar.get("amount") or 0.0))
    fsh = raw_bar.get("float_shares")
    to_pct = raw_bar.get("turnover")
    if not _is_fin_pos(to_pct) and _is_fin_pos(fsh) and vol > 0.0:
        cand = (vol / float(fsh)) * 100.0
        to_pct = cand if 0.0 < cand <= 100.0 else None
    else:
        to_pct = float(to_pct) if _is_fin_pos(to_pct) else None

    vp = compute_pit_vwap_pos(qh, ql, vol, amt, eff_s, eff_b)
    d8 = norm_d8(raw_bar.get("trade_date") or raw_bar.get("t8") or raw_bar.get("date") or raw_bar.get("t"))
    return {
        "t": d8, "t8": d8, "date": d8,
        "open": qo, "high": qh, "low": ql, "close": qc,
        "volume": vol, "amount": amt, "turnover": to_pct, "vwap_pos": vp,
    }


def build_pit_causal_window(
    bars_seq: Sequence[Dict[str, Any]],
    t_idx: int,
    *,
    code: str = "",
    max_lookback: int = 250,
) -> Tuple[List[Dict[str, Any]], float, float, int]:
    """Physically slice `bars_seq[max(0, t_idx - max_lookback) : t_idx + 1]` and re-anchor to `t_idx`."""
    if t_idx < 0 or t_idx >= len(bars_seq):
        raise IndexError(f"t_idx={t_idx} out of bounds for sequence length {len(bars_seq)}")
    raw_win = bars_seq[max(0, int(t_idx) - int(max_lookback)) : int(t_idx) + 1]
    decimals = 3 if _SM.is_etf_code(code) else 2
    anc = raw_win[-1]
    s_raw, b_raw = anc.get("qfq_scale"), anc.get("qfq_offset")
    s_anc = float(s_raw) if _is_fin_pos(s_raw) else 1.0
    b_anc = float(b_raw) if (_is_fin_pos(s_raw) and _is_fin(b_raw)) else 0.0
    out = [b for rb in raw_win if (b := _reanchor_bar_to_t(rb, s_anc, b_anc, decimals)) is not None]
    return out, s_anc, b_anc, decimals


def _calc_atr_and_bear(nb: Sequence[Dict[str, Any]], decimals: int) -> Tuple[List[float], Optional[float], bool]:
    n = len(nb)
    tick = 0.001 if decimals == 3 else 0.01
    os_, hs, ls, cs = [float(b["o"]) for b in nb], [float(b["h"]) for b in nb], [float(b["l"]) for b in nb], [float(b["c"]) for b in nb]
    atr = [0.0] * n
    cur_atr = 0.0
    for i in range(n):
        tr = (hs[i] - ls[i]) if i == 0 else max(hs[i] - ls[i], abs(hs[i] - cs[i - 1]), abs(ls[i] - cs[i - 1]))
        cur_atr = (cur_atr * i + tr) / (i + 1.0) if i < 14 else (cur_atr * 13.0 + tr) / 14.0
        atr[i] = max(cur_atr, 0.008 * cs[i], tick * 2.0)
    ma20 = (sum(cs[-20:]) / 20.0) if n >= 20 else None
    ma60 = (sum(cs[-60:]) / 60.0) if n >= 60 else None
    ma60_p5 = (sum(cs[-65:-5]) / 60.0) if n >= 65 else ma60
    ma_bear = bool(ma20 is not None and ma60 is not None and ma60_p5 is not None and ma20 < ma60 and ma60 < ma60_p5)

    r_half: Optional[float] = None
    t = n - 1
    if ma_bear and ma60 is not None and cs[t] < ma60 and t >= 35:
        h_neck, l_neck = _SM.calc_neckline_anchors(os_, hs, ls, cs, atr)
        best_span = -1.0
        for ph0 in range(max(0, t - 55), t - 7):
            h0 = h_neck[ph0]
            if h0 <= 0.0 or any(h_neck[q] > h0 + 1e-9 for q in range(max(0, ph0 - 2), min(t, ph0 + 2) + 1)):
                continue
            pl0 = min(range(ph0 + 6, t + 1), key=lambda k: l_neck[k])
            l0 = l_neck[pl0]
            if pl0 > t - 2 or l0 <= 0.0 or any(h_neck[k] > h0 + 1e-9 for k in range(ph0 + 1, pl0 + 1)):
                continue
            if any(cs[k] < l0 or ls[k] < min(l0, ls[pl0]) - 1e-9 for k in range(pl0 + 1, t + 1)):
                continue
            if 0.15 <= (h0 - l0) / h0 <= 0.45:
                rh_cand = 0.5 * (h0 + l0)
                if ma60 > 1.03 * rh_cand and (h0 - l0) > best_span:
                    best_span, r_half = (h0 - l0), _SM.round_n(rh_cand, decimals)
    return atr, r_half, ma_bear


def classify_spatial_resonance(
    bars_seq: Sequence[Dict[str, Any]],
    t_idx: int,
    *,
    code: str = "",
    has_b2: bool = False,
    is_bull_amv: bool = False,
    chip_win: int = 120,
) -> Dict[str, Any]:
    """Classify signal at `t_idx` into static disjoint groups (`G3`, `G1_SINGLE`, `G2`, `G4`).

    Strictly omits falsified `CUT-2` (`1.35 ATR` B2 launch / post-breakout chase compatibility),
    and exempts tailwind (`AMV多`) `B2` near box/channel ceiling from `G4` false kills.
    """
    win_bars, s_anc, b_anc, dec = build_pit_causal_window(bars_seq, t_idx, code=code, max_lookback=250)
    nb = _SM.norm_bars(win_bars, float)
    n = len(nb)
    if n < _SK.MIN_VALID_BARS:
        return {
            "group": "G2", "regime": "INSUFFICIENT", "pair_state": "INSUFFICIENT", "direction": "neutral",
            "hit_box_lower": False, "hit_chan_lower": False, "hit_boll_lower": False,
            "hit_ma_fast": False, "hit_ma_slow": False, "hit_chip": False, "hit_chip_pure": False,
            "hit_skel_static": False, "g4_reason": "", "chip_peak": None, "atr14": 0.0,
            "close_t": float(nb[-1]["c"]) if nb else 0.0, "lower_rail": None, "lower_outer": None,
            "s_anc": s_anc, "b_anc": b_anc,
        }

    sk = _SK.analyze_skeleton_bars(win_bars, code=code, period="d")
    cyq = calc_daily_chips(win_bars, idx=len(win_bars) - 1, win=chip_win)
    chip_peak = _SM.round_n(float(cyq["poc_price"]), dec) if cyq is not None else None
    atr, r_half, ma_bear = _calc_atr_and_bear(nb, dec)
    atr_t = float(atr[-1])

    c_t, h_t, l_t, v_t = float(nb[-1]["c"]), float(nb[-1]["h"]), float(nb[-1]["l"]), float(nb[-1]["v"])
    c_p1, l_p1, v_p1 = float(nb[-2]["c"]), float(nb[-2]["l"]), float(nb[-2]["v"])
    prior_vols = [float(nb[k]["v"]) for k in range(max(0, n - 21), n - 1) if float(nb[k]["v"]) > 0.0]
    vol_ma20 = (sum(prior_vols) / len(prior_vols)) if prior_vols else 0.0
    v_refs = [x for x in (v_p1, vol_ma20) if x > 0.0]
    vol_expand = (v_t > 0.0 and bool(v_refs) and v_t >= 1.15 * min(v_refs))

    reg = str(sk.get("regime") or "NOISY")
    p_state = str(sk.get("pairState") or "NOISY_WAIT")
    direction = str(sk.get("direction") or "neutral")
    env = sk.get("envelope") if isinstance(sk.get("envelope"), dict) else None
    fl = sk.get("fastLine") if isinstance(sk.get("fastLine"), dict) else None
    sl = sk.get("slowLine") if isinstance(sk.get("slowLine"), dict) else None

    b2_ceiling_exempt = False
    if has_b2 and (is_bull_amv or v_t >= max(v_p1 * 1.25, vol_ma20 * 1.10)):
        if reg in ("BOX_RANGE", "SLOPE_CHANNEL") and env is not None and direction != "bear":
            up_n = float(env["upperPrice"])
            if is_bull_amv or (c_p1 <= up_n + 0.08 * atr_t and c_t > up_n - 0.40 * atr_t):
                b2_ceiling_exempt = True

    g4_reason = ""
    if direction == "bear" or p_state in ("BEAR_SUPPRESS", "BEAR_REBOUND") or ma_bear:
        g4_reason = "bear_suppress"
    else:
        if reg in ("BOX_RANGE", "SLOPE_CHANNEL", "BOLL_BAND") and env is not None:
            lo_n, up_n = float(env["lowerPrice"]), float(env["upperPrice"])
            lo_out = float(env["lowerWickPrice"]) if env.get("lowerWickPrice") is not None else (lo_n - 0.25 * atr_t)
            up_out = float(env["upperWickPrice"]) if env.get("upperWickPrice") is not None else (up_n + 0.25 * atr_t)
            if c_t < lo_out and vol_expand:
                g4_reason = "rail_breakdown"
            elif (not b2_ceiling_exempt) and (((up_n - 0.40 * atr_t) <= c_t <= up_out) or (h_t >= (up_n - 0.25 * atr_t) and c_t <= up_n)):
                g4_reason = "ceiling_block"
        elif reg == "TREND_MA" and sl is not None:
            sl_px = float(sl["price"])
            sl_def = float(sl.get("defensePrice") or (sl_px - 0.85 * atr_t))
            if c_t < min(sl_def, sl_px - 0.35 * atr_t) and vol_expand:
                g4_reason = "rail_breakdown"

        if not g4_reason and reg == "NOISY" and c_t < c_p1 and vol_expand and n >= _SK.MIN_VALID_BARS + 1:
            sk_prev = _SK.analyze_skeleton_bars(win_bars[:-1], code=code, period="d")
            p_reg = str(sk_prev.get("regime") or "")
            p_env = sk_prev.get("envelope") if isinstance(sk_prev.get("envelope"), dict) else None
            p_sl = sk_prev.get("slowLine") if isinstance(sk_prev.get("slowLine"), dict) else None
            if p_reg in ("BOX_RANGE", "SLOPE_CHANNEL") and p_env is not None:
                p_lo = float(p_env["lowerPrice"])
                p_out = float(p_env["lowerWickPrice"]) if p_env.get("lowerWickPrice") is not None else (p_lo - 0.25 * atr_t)
                if c_t < p_out:
                    g4_reason = "rail_breakdown"
            elif p_reg == "TREND_MA" and p_sl is not None and str(sk_prev.get("direction")) == "bull":
                if c_t < float(p_sl["price"]) - 0.45 * atr_t:
                    g4_reason = "rail_breakdown"

        if not g4_reason and r_half is not None and (r_half - 0.40 * atr_t) <= c_t <= (r_half + 0.15 * atr_t):
            g4_reason = "half_rebound_cap"

    if g4_reason:
        return {
            "group": "G4", "regime": reg, "pair_state": p_state, "direction": direction,
            "hit_box_lower": False, "hit_chan_lower": False, "hit_boll_lower": False,
            "hit_ma_fast": False, "hit_ma_slow": False, "hit_chip": False, "hit_chip_pure": False,
            "hit_skel_static": False, "g4_reason": g4_reason, "chip_peak": chip_peak,
            "atr14": round(atr_t, 4), "close_t": c_t, "lower_rail": None, "lower_outer": None,
            "s_anc": s_anc, "b_anc": b_anc,
        }

    valid_skel = (
        (reg == "TREND_MA" and p_state in ("BULL_RESONANCE", "BULL_PULLBACK") and fl is not None and sl is not None)
        or (reg == "BOX_RANGE" and env is not None)
        or (reg == "SLOPE_CHANNEL" and env is not None and float(env.get("slopePctPerBar") or 0.0) >= 0.0)
        or (reg == "BOLL_BAND" and env is not None and direction != "bear")
    )

    hit_box_lower = hit_chan_lower = hit_boll_lower = hit_ma_fast = hit_ma_slow = False
    lower_rail = lower_outer = None

    if valid_skel and reg in ("BOX_RANGE", "SLOPE_CHANNEL", "BOLL_BAND") and env is not None:
        lo_n = float(env["lowerPrice"])
        lo_out = float(env["lowerWickPrice"]) if env.get("lowerWickPrice") is not None else (lo_n - 0.25 * atr_t)
        hi_sup = lo_n + 0.55 * atr_t
        in_band = (c_t >= lo_out) and (
            (lo_out <= l_t <= hi_sup) or (lo_out <= c_t <= hi_sup) or (lo_out <= l_p1 <= hi_sup) or (lo_out <= c_p1 <= hi_sup)
        )
        if reg == "BOX_RANGE":
            hit_box_lower = in_band
        elif reg == "SLOPE_CHANNEL":
            hit_chan_lower = in_band
        else:
            hit_boll_lower = in_band
        lower_rail, lower_outer = lo_n, lo_out
    elif valid_skel and reg == "TREND_MA" and fl is not None and sl is not None:
        f_px, s_px = float(fl["price"]), float(sl["price"])
        s_vals = [v for v in (sl.get("values") or ()) if v is not None]
        s_prev = float(s_vals[-4]) if len(s_vals) >= 4 else (float(s_vals[-2]) if len(s_vals) >= 2 else s_px)
        if (s_px >= s_prev - 1e-6) and (c_t >= s_px):
            if ((f_px - 0.35 * atr_t) <= l_t <= (f_px + 0.60 * atr_t) or (f_px - 0.35 * atr_t) <= c_t <= (f_px + 0.60 * atr_t)) and c_t >= (f_px - 0.35 * atr_t):
                hit_ma_fast = True
            if (s_px - 0.35 * atr_t) <= l_t <= (s_px + 0.60 * atr_t) or s_px <= c_t <= (s_px + 0.60 * atr_t):
                hit_ma_slow = True
        lower_rail = s_px if hit_ma_slow else (f_px if hit_ma_fast else s_px)
        lower_outer = float(sl.get("defensePrice") or (s_px - 0.85 * atr_t))

    # CUT-2: Strictly static chip support on valid non-bear skeleton (NO 1.35 ATR launch or breakout chase!)
    hit_chip = bool(
        valid_skel and chip_peak is not None and chip_peak > 0.0
        and c_t >= (chip_peak - 0.20 * atr_t)
        and (abs(l_t - chip_peak) <= (0.60 * atr_t) or (0.0 <= (c_t - chip_peak) <= (0.75 * atr_t)))
    )
    if hit_chip and lower_rail is None and chip_peak is not None:
        lower_rail, lower_outer = chip_peak, _SM.round_n(chip_peak - 0.60 * atr_t, dec)

    hit_skel_static = hit_box_lower or hit_chan_lower or hit_boll_lower or hit_ma_fast or hit_ma_slow
    hit_chip_pure = bool(hit_chip and not hit_skel_static)
    grp = "G3" if (hit_skel_static and hit_chip) else ("G1_SINGLE" if (hit_skel_static or hit_chip) else "G2")
    return {
        "group": grp, "regime": reg, "pair_state": p_state, "direction": direction,
        "hit_box_lower": hit_box_lower, "hit_chan_lower": hit_chan_lower, "hit_boll_lower": hit_boll_lower,
        "hit_ma_fast": hit_ma_fast, "hit_ma_slow": hit_ma_slow, "hit_chip": hit_chip,
        "hit_chip_pure": hit_chip_pure, "hit_skel_static": hit_skel_static, "g4_reason": "",
        "chip_peak": chip_peak, "atr14": round(atr_t, 4), "close_t": c_t,
        "lower_rail": lower_rail, "lower_outer": lower_outer, "s_anc": s_anc, "b_anc": b_anc,
    }


def evaluate_top30_spatial_decision(
    sp: Dict[str, Any],
    *,
    eligible_strats: Sequence[str],
    style_pool: str = "",
    state3: str = "",
    breadth_l2: Optional[float] = None,
) -> Dict[str, Any]:
    """Apply exact approved 4 Bonuses (`GO-1..4`) + 2 Hard Vetoes (`VETO-1..2`) + 3 Banned Cuts."""
    strats = [str(s) for s in (eligible_strats or ())]
    sset = set(strats)
    pool = str(style_pool or "").strip().lower()
    grp = str(sp.get("group") or "G2")
    g4_rsn = str(sp.get("g4_reason") or "")
    is_bull = (str(state3 or "").strip() == "多") or (breadth_l2 is not None and float(breadth_l2) >= 0.50)

    # 1) Hard Vetoes (kick out of Top30 -> downgrade to observation with explicit reason)
    if "B2" in sset and pool == "hotmoney" and grp == "G2":
        return {
            "vetoed": True, "veto_code": "VETO-1", "veto_badge": "半空追高禁",
            "veto_reason": "VETO-1：游资弹性池 B2 处于 G2 半空悬空追高（无下轨/筹码托底），移出精选Top30降为观察",
            "bonus": 0.0, "go_rules": [], "badges": [], "group": grp, "style_pool": pool,
        }

    b1_g4_trap = ("B1" in sset) and (grp == "G4") and (g4_rsn in ("bear_suppress", "rail_breakdown", "half_rebound_cap"))
    brick_hot_g4 = ("砖形图" in sset) and (pool == "hotmoney") and (grp == "G4")
    b2_only_bull_ceil = (sset == {"B2"}) and is_bull and (g4_rsn == "ceiling_block")
    if (b1_g4_trap or brick_hot_g4) and not b2_only_bull_ceil:
        detail = "当日放量击穿下沿外轨飞刀" if g4_rsn == "rail_breakdown" else (
            "游资弹性池砖形图逆风破轨/压制" if brick_hot_g4 else "空头骨架压制逆势接飞刀"
        )
        return {
            "vetoed": True, "veto_code": "VETO-2", "veto_badge": "破轨压制禁",
            "veto_reason": f"VETO-2：{detail}（命中 G4 负共振陷阱），移出精选Top30降为观察",
            "bonus": 0.0, "go_rules": [], "badges": [], "group": grp, "style_pool": pool,
        }

    # 2) 4 Approved Conditional Bonuses (CONDITIONAL GO controlled cap <= 6.0; CUT-1..3 strictly 0)
    candidates: List[Tuple[float, str, Dict[str, str]]] = []
    if grp != "G4":
        # GO-1: B2 static channel lower rail OR pure single-dim chip peak (outside growth pool where GO-3 governs)
        if "B2" in sset and pool != "growth":
            if sp.get("hit_chan_lower"):
                candidates.append((5.0, "GO-1", {"label": "★通道底起爆", "cls": "r", "desc": "B2 紧贴平行/上升通道下轨静态缓冲带起跳"}))
            elif sp.get("hit_chip_pure"):
                candidates.append((5.0, "GO-1", {"label": "★筹码峰起爆", "cls": "r", "desc": "B2 纯单维120日筹码主峰静态托底起跳"}))

        # GO-2: Whitehorse resonance home (incl. dividend x chip_peak) on B1 / B2 / 砖形图
        has_core3 = bool(sset & {"B1", "B2", "砖形图"})
        if has_core3 and (pool == "whitehorse" or (pool == "dividend" and sp.get("hit_chip"))):
            if grp == "G3":
                lbl = "★白马双共振" if pool == "whitehorse" else "★红利双共振"
                candidates.append((6.0, "GO-2", {"label": lbl, "cls": "r", "desc": f"{lbl[1:]}（骨架下沿×120日筹码主峰同踩）"}))
            elif grp == "G1_SINGLE":
                lbl = "★白马共振" if pool == "whitehorse" else "★红利筹码峰"
                candidates.append((3.0, "GO-2", {"label": lbl, "cls": "q", "desc": f"{lbl[1:]}单维静态空间支撑共振"}))

        # GO-3: Institutional Growth ONLY for B2 x chip_peak (CUT-3: fast/slow MA get 0!)
        if pool == "growth" and "B2" in sset and sp.get("hit_chip") and grp in ("G3", "G1_SINGLE"):
            candidates.append((3.0, "GO-3", {"label": "★成长筹码峰", "cls": "q", "desc": "机构成长池 B2 命中120日筹码主峰静态托底"}))

        # GO-4: Full-pool Brick x G3 dual resonance low-DD stabilizer
        if "砖形图" in sset and grp == "G3":
            candidates.append((3.0, "GO-4", {"label": "★双轨筹码托底", "cls": "p", "desc": "砖形图命中骨架×筹码双重强共振稳回撤底仓"}))

    bonus = min(6.0, max((c[0] for c in candidates), default=0.0))
    seen_lbl: set[str] = set()
    badges: List[Dict[str, str]] = []
    for _sc, _rid, b in sorted(candidates, key=lambda x: -x[0]):
        if b["label"] not in seen_lbl:
            seen_lbl.add(b["label"])
            badges.append(b)
    go_rules = list(dict.fromkeys(c[1] for c in sorted(candidates, key=lambda x: -x[0])))
    return {
        "vetoed": False, "veto_code": "", "veto_badge": "", "veto_reason": "",
        "bonus": round(bonus, 2), "go_rules": go_rules, "badges": badges,
        "group": grp, "style_pool": pool,
    }


def clean_spatial_tip(raw: Any) -> str:
    """Strip internal rule codes (`GO-x`/`VETO-x`/`G2`/`G3`/`G4`/`+x分`) into zero-chatter trader language."""
    tip = re.sub(r"(?:VETO|GO)-\d+[：:]\s*", "", str(raw or ""))
    tip = tip.replace("处于 G2 ", "处于").replace("（命中 G4 负共振陷阱）", "").replace("命中 G3 ", "命中").replace("精选Top30", "精选池")
    tip = re.sub(r"\bG[1-4](?:_SINGLE)?\s*", "", tip)
    return re.sub(r"[，,]\s*\+\d+(?:\.\d+)?分", "", re.sub(r"（\+\d+(?:\.\d+)?分）", "", tip)).strip()


def summarize_spatial_micro_badge(sp_dec: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """Format SSOT spatial resonance decision into a single zero-chatter UI micro-badge (or None when neutral)."""
    if not isinstance(sp_dec, dict):
        return None
    if sp_dec.get("vetoed") and (v_lbl := str(sp_dec.get("veto_badge") or "").strip()):
        tip = clean_spatial_tip(sp_dec.get("veto_reason") or v_lbl)
        return {"active": True, "kind": "veto", "tone": "warn", "cls": "w", "label": v_lbl, "tip": tip, "bonus": 0.0}
    badges = sp_dec.get("badges")
    if isinstance(badges, list) and badges and isinstance(b0 := badges[0], dict):
        if lbl := str(b0.get("label") or "").strip():
            tip = clean_spatial_tip(b0.get("desc") or lbl)
            anchors = [
                *( [f"下沿 {float(sp_dec['lower_rail']):.2f}"] if _is_fin_pos(sp_dec.get("lower_rail")) else [] ),
                *( [f"筹码峰 {float(sp_dec['chip_peak']):.2f}"] if _is_fin_pos(sp_dec.get("chip_peak")) else [] ),
            ]
            if anchors:
                tip = f"{tip} · {' / '.join(anchors)}"
            bonus = float(sp_dec.get("bonus") or 0.0)
            return {
                "active": True, "kind": "boost", "tone": "up" if bonus >= 5.0 else "accent",
                "cls": str(b0.get("cls") or "q"), "label": lbl, "tip": tip, "bonus": round(bonus, 2),
            }
    return None
