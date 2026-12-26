# -*- coding: utf-8 -*-
"""kline 自适应快慢双轨骨架 v2 引擎（100% 因果防未来函数，彻底废除分段跳崖折线，与前端 skeleton_calc.js 严格同源同口径）。"""
from __future__ import annotations

import math
import threading
from typing import Any, Dict, List, Optional, Sequence, Tuple

from app.shared.plugin_kit import load_sibling_module

_C = load_sibling_module(__file__, __package__ or "", "kline", "common")
_D = load_sibling_module(__file__, __package__ or "", "kline", "daily")
_SM = load_sibling_module(__file__, __package__ or "", "kline", "skeleton_math")

MIN_VALID_BARS, CONFIRM_BARS, TOUCH_COOLDOWN = _SM.MIN_VALID_BARS, _SM.CONFIRM_BARS, _SM.TOUCH_COOLDOWN
NOISY_FLOOR, MIN_PERIOD_RATIO = _SM.NOISY_FLOOR, _SM.MIN_PERIOD_RATIO
BOX_WIN, CHAN_WIN = _SM.BOX_WIN, _SM.CHAN_WIN

_SKEL_CACHE_LOCK = threading.Lock()
_SKEL_CACHE: Dict[Tuple[Any, ...], Tuple[float, Any, Any, Dict[str, Any]]] = {}
_SKEL_CACHE_MAX, _SKEL_TTL_LIVE_S, _SKEL_TTL_POST_S = 128, 10.0, 1800.0

FAST_CANDIDATES, SLOW_CANDIDATES, MA_CANDIDATES = _SM.FAST_CANDIDATES, _SM.SLOW_CANDIDATES, _SM.MA_CANDIDATES
SLOW_COLINEAR_PAIRS, FAST_COLINEAR_PAIRS = _SM.SLOW_COLINEAR_PAIRS, _SM.FAST_COLINEAR_PAIRS
REGIME_CN, PAIR_STATE_CN, FAMILY_CN = _SM.REGIME_CN, _SM.PAIR_STATE_CN, _SM.FAMILY_CN
_round_n, _limit_pct_of, _is_etf_code = _SM.round_n, _SM.limit_pct_of, _SM.is_etf_code
_quantile_sorted, _calc_ma, _calc_ema, _fit_log_channel = _SM.quantile_sorted, _SM.calc_ma, _SM.calc_ema, _SM.fit_log_channel


def clear_skeleton_cache() -> None:
    with _SKEL_CACHE_LOCK:
        _SKEL_CACHE.clear()


def _norm_bars(raw_bars: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    return _SM.norm_bars(raw_bars, _C._f)


def analyze_skeleton_bars(
    raw_bars: Sequence[Dict[str, Any]],
    *,
    code: str = "",
    period: str = "d",
    mode: str = "auto",
    lookback: int = 60,
    is_etf: Optional[bool] = None,
) -> Dict[str, Any]:
    raw_len = len(raw_bars or ())
    bars = _norm_bars(raw_bars)
    n = len(bars)
    canon_code = str(code or "").strip().upper()
    etf = _is_etf_code(canon_code) if is_etf is None else bool(is_etf)
    dec, tick = (3, 0.001) if etf else (2, 0.01)
    lb = max(30, min(120, int(lookback or 60)))
    norm_mode = mode if mode in ("auto", "ma_only", "box_channel") else "auto"
    if n < MIN_VALID_BARS:
        return {
            "available": False, "code": canon_code, "period": period, "mode": norm_mode,
            "regime": "INSUFFICIENT", "regimeCn": REGIME_CN["INSUFFICIENT"],
            "pairState": "INSUFFICIENT", "pairStateCn": PAIR_STATE_CN["INSUFFICIENT"],
            "family": "NONE", "familyCn": FAMILY_CN["NONE"],
            "winnerKey": "none", "winnerLabel": "样本不足", "score": 0.0, "confidence": "none", "direction": "neutral",
            "fastLine": None, "slowLine": None, "dynamicLine": [None] * raw_len, "envelope": None,
            "anchors": [], "levels": None, "fastCandidates": [], "slowCandidates": [], "candidates": [],
            "stats": {"validBars": n, "winCount": 0, "fastWins": 0, "slowWins": 0, "periodRatio": 0.0, "er30": 0.0, "atrPct": 0.0, "overextended": False, "biasPct": 0.0},
            "verdict": f"当前有效 K 线仅 {n} 根（需 ≥{MIN_VALID_BARS} 根），暂不强行拟合操盘骨架。",
        }

    cs, hs, ls = [b["c"] for b in bars], [b["h"] for b in bars], [b["l"] for b in bars]
    log_c, log_h, log_l = [math.log(x) for x in cs], [math.log(x) for x in hs], [math.log(x) for x in ls]
    lim_pct = _limit_pct_of(canon_code)
    atr, locked, path_pref = [0.0] * n, [False] * n, [0.0] * (n + 1)
    cur_atr = 0.0
    for i in range(n):
        tr = (hs[i] - ls[i]) if i == 0 else max(hs[i] - ls[i], abs(hs[i] - cs[i - 1]), abs(ls[i] - cs[i - 1]))
        cur_atr = (cur_atr * i + tr) / (i + 1.0) if i < 14 else (cur_atr * 13.0 + tr) / 14.0
        atr[i] = max(cur_atr, 0.008 * cs[i], tick * 2.0)
        if i > 0 and (hs[i] - ls[i]) <= max(tick, 0.0025 * cs[i - 1]) and abs(cs[i] / cs[i - 1] - 1.0) >= lim_pct * 0.96:
            locked[i] = True
        path_pref[i + 1] = path_pref[i] + (0.0 if (i == 0 or locked[i]) else abs(cs[i] - cs[i - 1]))

    e10 = _calc_ema(cs, 10, 0)
    white = _calc_ema([float(x) for x in e10], 10, 0)
    m14, m28, m57, m114 = _calc_ma(cs, 14), _calc_ma(cs, 28), _calc_ma(cs, 57), _calc_ma(cs, 114)
    yellow: List[Optional[float]] = [(m14[i] + m28[i] + m57[i] + m114[i]) * 0.25 if (m14[i] is not None and m114[i] is not None) else None for i in range(n)]  # type: ignore[operator]
    smap: Dict[str, List[Optional[float]]] = {
        "sys_white": white, "sys_yellow": yellow,
        "ma5": _calc_ma(cs, 5), "ma10": _calc_ma(cs, 10), "ma20": _calc_ma(cs, 20),
        "ma30": _calc_ma(cs, 30), "ma60": _calc_ma(cs, 60), "ma120": _calc_ma(cs, 120),
    }
    for p in (8, 13, 21, 34, 55, 89, 144):
        smap[f"ema{p}"] = _calc_ema(cs, p, warmup=min(p - 1, 96))

    m20 = smap["ma20"]
    boll_up: List[Optional[float]] = [None] * n
    boll_dn: List[Optional[float]] = [None] * n
    for i in range(19, n):
        mu = float(m20[i])  # type: ignore[arg-type]
        sd = math.sqrt(sum((cs[j] - mu) ** 2 for j in range(i - 19, i + 1)) / 20.0)
        boll_up[i], boll_dn[i] = mu + 2.0 * sd, mu - 2.0 * sd

    causal_box: List[Optional[Tuple[float, float, float]]] = [None] * n
    causal_chan: List[Optional[Dict[str, float]]] = [None] * n
    for i in range(22, n):
        b0 = max(0, i - BOX_WIN)
        if i - b0 >= 20:
            b_hi, b_lo = _quantile_sorted(sorted(hs[b0:i]), 0.90), _quantile_sorted(sorted(ls[b0:i]), 0.10)
            causal_box[i] = (b_hi, 0.5 * (b_hi + b_lo), b_lo)
        c0 = max(0, i - CHAN_WIN)
        if i - c0 >= 24:
            causal_chan[i] = _fit_log_channel(log_c, log_h, log_l, c0, i)

    K = CONFIRM_BARS
    ma_events: Dict[str, List[Tuple[int, int, str, float, float, float]]] = {}
    cross_pref: Dict[str, List[int]] = {}
    above_pref: Dict[str, List[int]] = {}
    dist_pref: Dict[str, List[float]] = {}
    first_valid: Dict[str, int] = {}

    for key, _lbl, _fam, _eff in MA_CANDIDATES:
        ln = smap[key]
        fv = next((idx for idx, val in enumerate(ln) if val is not None), -1)
        first_valid[key] = fv
        cp, ap, dp = [0] * (n + 1), [0] * (n + 1), [0.0] * (n + 1)
        for i in range(n):
            lv = ln[i]
            flp = i > 0 and lv is not None and ln[i - 1] is not None and ((cs[i] - lv) * (cs[i - 1] - float(ln[i - 1])) < 0)  # type: ignore[arg-type]
            cp[i + 1] = cp[i] + (1 if flp else 0)
            ap[i + 1] = ap[i] + (1 if (lv is not None and cs[i] >= lv) else 0)
            dp[i + 1] = dp[i] + (abs(cs[i] - lv) / atr[i] if lv is not None else 0.0)
        cross_pref[key], above_pref[key], dist_pref[key] = cp, ap, dp
        evs: List[Tuple[int, int, str, float, float, float]] = []
        if fv >= 0:
            last_u = -99
            for u in range(max(1, fv, 9 if key == "sys_white" else 0), n - K):
                if u - last_u < TOUCH_COOLDOWN or locked[u] or ln[u] is None or ln[u - 1] is None or ln[u + K] is None:
                    continue
                au, lu_v, lp_v = atr[u], float(ln[u]), float(ln[u - 1])  # type: ignore[arg-type]
                tol = 0.42 * au
                if cs[u - 1] >= lp_v - 0.15 * au and ls[u] <= lu_v + tol:
                    md = min(cs[j] - float(ln[j]) for j in range(u, u + K + 1) if ln[j] is not None)
                    rb = max(hs[j] - min(ls[u], lu_v) for j in range(u + 1, u + K + 1))
                    hd = cs[u + K] >= float(ln[u + K]) - 0.15 * au  # type: ignore[arg-type]
                    oc = 1 if (md >= -0.85 * au and hd and rb >= 0.80 * au) else (-1 if (md < -0.85 * au or cs[u + K] < float(ln[u + K]) - 0.45 * au) else 0)  # type: ignore[arg-type]
                    evs.append((u, oc, "sup", ls[u], lu_v, rb / au))
                    last_u = u
                elif cs[u - 1] <= lp_v + 0.15 * au and hs[u] >= lu_v - tol:
                    md = max(cs[j] - float(ln[j]) for j in range(u, u + K + 1) if ln[j] is not None)
                    dr = max(max(hs[u], lu_v) - ls[j] for j in range(u + 1, u + K + 1))
                    hd = cs[u + K] <= float(ln[u + K]) + 0.15 * au  # type: ignore[arg-type]
                    oc = 1 if (md <= 0.85 * au and hd and dr >= 0.80 * au) else (-1 if (md > 0.85 * au or cs[u + K] > float(ln[u + K]) + 0.45 * au) else 0)  # type: ignore[arg-type]
                    evs.append((u, oc, "res", hs[u], lu_v, dr / au))
                    last_u = u
        ma_events[key] = evs

    boll_evs: List[Tuple[int, int, str, float, float]] = []
    box_evs: List[Tuple[int, int, str, float, float]] = []
    chan_evs: List[Tuple[int, int, str, float, float]] = []
    chan_cross = [0] * (n + 1)
    l_bu = l_bx = l_ch = -99
    for i in range(1, n):
        c1, c0 = causal_chan[i], causal_chan[i - 1]
        chan_cross[i + 1] = chan_cross[i] + (1 if (c1 and c0 and (cs[i] - c1["mid_proj"]) * (cs[i - 1] - c0["mid_proj"]) < 0) else 0)

    for u in range(22, n - K):
        if locked[u]:
            continue
        au = atr[u]
        if u - l_bu >= TOUCH_COOLDOWN and boll_up[u] is not None and boll_up[u + K] is not None:
            bu_v, bd_v = float(boll_up[u]), float(boll_dn[u])  # type: ignore[arg-type]
            if ls[u] <= bd_v + 0.35 * au:
                rb, bk = max(hs[j] - ls[u] for j in range(u + 1, u + K + 1)), min(cs[j] - float(boll_dn[j]) for j in range(u + 1, u + K + 1))  # type: ignore[arg-type]
                boll_evs.append((u, 1 if (rb >= 0.85 * au and bk >= -0.65 * au) else (-1 if bk < -0.75 * au else 0), "sup", ls[u], bd_v))
                l_bu = u
            elif hs[u] >= bu_v - 0.35 * au:
                dp_v, bk = max(hs[u] - ls[j] for j in range(u + 1, u + K + 1)), max(cs[j] - float(boll_up[j]) for j in range(u + 1, u + K + 1))  # type: ignore[arg-type]
                boll_evs.append((u, 1 if (dp_v >= 0.85 * au and bk <= 0.65 * au) else (-1 if bk > 0.75 * au else 0), "res", hs[u], bu_v))
                l_bu = u
        cb = causal_box[u]
        if u - l_bx >= TOUCH_COOLDOWN and cb is not None:
            b_hi, _, b_lo = cb
            if ls[u] <= b_lo + 0.38 * au:
                rb, bk = max(hs[j] - ls[u] for j in range(u + 1, u + K + 1)), min(cs[j] - b_lo for j in range(u + 1, u + K + 1))
                box_evs.append((u, 1 if (rb >= 0.80 * au and bk >= -0.65 * au) else (-1 if bk < -0.80 * au else 0), "sup", ls[u], b_lo))
                l_bx = u
            elif hs[u] >= b_hi - 0.38 * au:
                dp_v, bk = max(hs[u] - ls[j] for j in range(u + 1, u + K + 1)), max(cs[j] - b_hi for j in range(u + 1, u + K + 1))
                box_evs.append((u, 1 if (dp_v >= 0.80 * au and bk <= 0.65 * au) else (-1 if bk > 0.80 * au else 0), "res", hs[u], b_hi))
                l_bx = u
        cc = causal_chan[u]
        if u - l_ch >= TOUCH_COOLDOWN and cc is not None:
            cu_v, cd_v = cc["up_proj"], cc["dn_proj"]
            if ls[u] <= cd_v + 0.38 * au:
                rb = max(hs[j] - (causal_chan[j]["dn_proj"] if causal_chan[j] is not None else cd_v) for j in range(u + 1, u + K + 1))  # type: ignore[index]
                bk = min(cs[j] - (causal_chan[j]["dn_proj"] if causal_chan[j] is not None else cd_v) for j in range(u + 1, u + K + 1))  # type: ignore[index]
                chan_evs.append((u, 1 if (rb >= 0.80 * au and bk >= -0.75 * au) else (-1 if bk < -0.90 * au else 0), "sup", ls[u], cd_v))
                l_ch = u
            elif hs[u] >= cu_v - 0.38 * au:
                dp_v = max((causal_chan[j]["up_proj"] if causal_chan[j] is not None else cu_v) - ls[j] for j in range(u + 1, u + K + 1))  # type: ignore[index]
                bk = max(cs[j] - (causal_chan[j]["up_proj"] if causal_chan[j] is not None else cu_v) for j in range(u + 1, u + K + 1))  # type: ignore[index]
                chan_evs.append((u, 1 if (dp_v >= 0.80 * au and bk <= 0.75 * au) else (-1 if bk > 0.90 * au else 0), "res", hs[u], cu_v))
                l_ch = u

    t = last_i = n - 1
    last_c, last_atr = cs[t], atr[t]
    W, ern = min(lb, t), min(30, t)
    w0 = t - W
    ps = path_pref[t + 1] - path_pref[t - ern + 1]
    er30 = abs(cs[t] - cs[t - ern]) / max(1e-6, ps) if ps > 0 else 0.0
    slow_rows: List[Dict[str, Any]] = []
    fast_rows: List[Dict[str, Any]] = []
    env_rows: List[Dict[str, Any]] = []

    min_slow_span = 6 if n < 65 else min(40, W)
    if norm_mode != "box_channel":
        for key, lbl, fam, eff_per in SLOW_CANDIDATES:
            lv, fv = smap[key][t], first_valid[key]
            if lv is None or lv <= 0 or fv < 0 or (t - fv + 1) < min_slow_span:
                continue
            eff_w = min(W, t - fv + 1)
            s0, sw_s = t - eff_w + 1, min(30, eff_w)
            evs_s = [e for e in ma_events[key] if w0 <= e[0] <= t - K]
            tot, wins, fails = len(evs_s), sum(1 for e in evs_s if e[1] == 1), sum(1 for e in evs_s if e[1] == -1)
            whip = (cross_pref[key][t + 1] - cross_pref[key][max(w0 + 1, fv + 1)]) / max(1, eff_w)
            coh = abs((above_pref[key][t + 1] - above_pref[key][s0]) / max(1, eff_w) - 0.5) * 2.0
            mean_da = (dist_pref[key][t + 1] - dist_pref[key][t - sw_s + 1]) / max(1, sw_s)
            dist_atr = abs(cs[t] - lv) / atr[t]
            shrunk = (wins + 1.6 * 0.35) / (tot + 1.6)
            sl_drift = abs(lv - float(smap[key][s0])) / atr[t] if smap[key][s0] is not None else 0.0
            da_cap = 4.2 + eff_per * 0.08
            steady_stay = coh >= 0.88 and whip <= 0.035 and (er30 >= 0.24 or sl_drift >= 1.4) and eff_w >= 16 and mean_da <= (da_cap + 1.0)
            has_proof = (wins >= 2) or (wins == 1 and coh >= 0.55 and whip <= 0.085 and (er30 >= 0.24 or mean_da <= da_cap)) or steady_stay
            proof_pen = 0.0 if has_proof else (11.0 if wins == 1 else 23.0)
            stay_bonus = (18.0 * coh if wins == 0 else (7.0 * coh if wins == 1 else 0.0)) if steady_stay else 0.0
            span_pen = max(0.0, (18 - eff_w) * 0.55)
            sc = max(0.0, min(99.0, shrunk * 48.0 + min(1.0, wins / 2.2) * 18.0 + coh * 24.0 + min(8.0, er30 * 18.0) + stay_bonus - max(0.0, (dist_atr - (da_cap + 0.6)) * 2.4) - max(0.0, (mean_da - da_cap) * 2.4) - max(0.0, (whip - 0.055) * 185.0) - fails * 5.5 - proof_pen - span_pen))
            slow_rows.append({"key": key, "label": lbl, "family": fam, "familyCn": FAMILY_CN[fam], "effPeriod": eff_per, "regime": "TREND_MA", "role": "slow", "score": _round_n(sc, 1), "rawScore": sc, "wins": wins, "tests": tot, "winRatePct": _round_n((wins / tot) * 100.0, 1) if tot else 0.0, "whipRatePct": _round_n(whip * 100.0, 1), "price": _round_n(lv, dec), "distPct": _round_n(((cs[t] - lv) / lv) * 100.0, 2)})
        slow_rows.sort(key=lambda r: -r["rawScore"])
        _SM.dedup_colinear(slow_rows, SLOW_COLINEAR_PAIRS)

        Wf = min(35, W)
        for key, lbl, fam, eff_per in FAST_CANDIDATES:
            lv, fv = smap[key][t], first_valid[key]
            if lv is None or lv <= 0 or fv < 0 or (t - fv + 1) < 12:
                continue
            fw = min(Wf, t - fv + 1)
            f0, ev_w = t - fw + 1, min(max(Wf, eff_per * 2), W)
            evs_f = [e for e in ma_events[key] if (t - ev_w) <= e[0] <= t - K]
            tot = len(evs_f)
            win_evs_f = [e for e in evs_f if e[1] == 1]
            wins, fails = len(win_evs_f), sum(1 for e in evs_f if e[1] == -1)
            mean_rb = (sum(e[5] for e in win_evs_f) / wins) if wins > 0 else 0.0
            elast = max(0.0, min(1.0, (mean_rb - 0.70) / 1.50)) if wins > 0 else 0.0
            whip = (cross_pref[key][t + 1] - cross_pref[key][max(f0, fv + 1)]) / max(1, fw)
            coh = abs((above_pref[key][t + 1] - above_pref[key][f0]) / max(1, fw) - 0.5) * 2.0
            mean_da = (dist_pref[key][t + 1] - dist_pref[key][f0]) / max(1, fw)
            dist_atr = abs(cs[t] - lv) / atr[t]
            track_sc = max(0.0, 1.0 - max(0.0, mean_da - 0.85) / 2.40) * 14.0
            shrunk = (wins + 1.6 * 0.35) / (tot + 1.6)
            tight_ride = coh >= 0.88 and whip <= 0.04 and mean_da <= 1.85 and er30 >= 0.34
            has_proof = (wins >= 2) or (wins == 1 and (coh >= 0.58 or er30 >= 0.32) and mean_da <= 2.35) or tight_ride
            proof_pen = 0.0 if has_proof else (12.0 if wins == 1 else 24.0)
            ride_bonus = (7.0 * coh) if (wins == 0 and tight_ride) else 0.0
            sc = max(0.0, min(99.0, shrunk * 44.0 + min(1.0, wins / 2.5) * 16.0 + track_sc + coh * 15.0 + elast * 6.0 + min(5.0, er30 * 12.0) + ride_bonus - max(0.0, (dist_atr - 2.6) * 3.8) - max(0.0, (whip - 0.09) * 125.0) - fails * 5.0 - proof_pen))
            fast_rows.append({"key": key, "label": lbl, "family": fam, "familyCn": FAMILY_CN[fam], "effPeriod": eff_per, "regime": "TREND_MA", "role": "fast", "score": _round_n(sc, 1), "rawScore": sc, "wins": wins, "tests": tot, "winRatePct": _round_n((wins / tot) * 100.0, 1) if tot else 0.0, "whipRatePct": _round_n(whip * 100.0, 1), "price": _round_n(lv, dec), "distPct": _round_n(((cs[t] - lv) / lv) * 100.0, 2)})
        fast_rows.sort(key=lambda r: -r["rawScore"])
        _SM.dedup_colinear(fast_rows, FAST_COLINEAR_PAIRS)

    if norm_mode != "ma_only":
        cb_now = causal_box[t]
        if cb_now is not None and t >= 26:
            b_hi, b_mid, b_lo = cb_now
            box_brk = cs[t] > b_hi + 1.15 * atr[t] or cs[t] < b_lo - 1.15 * atr[t]
            nb = min(BOX_WIN, t)
            amp, aatr = (b_hi - b_lo) / max(1e-6, b_mid), (b_hi - b_lo) / atr[t]
            bevs = [e for e in box_evs if max(0, t - nb) <= e[0] <= t - K]
            btot, bwins, bfails = len(bevs), sum(1 for e in bevs if e[1] == 1), sum(1 for e in bevs if e[1] == -1)
            sw_cnt, rw_cnt = sum(1 for e in bevs if e[1] == 1 and e[2] == "sup"), sum(1 for e in bevs if e[1] == 1 and e[2] == "res")
            contain = sum(1 for k in range(t - nb, t + 1) if (b_lo - 0.35 * atr[k]) <= cs[k] <= (b_hi + 0.35 * atr[k])) / (nb + 1.0)
            dr_b = abs(cs[t] - cs[t - nb]) / max(1e-6, b_hi - b_lo)
            box_sc = max(0.0, min(98.0, ((bwins + 1.6 * 0.35) / (btot + 1.6)) * 42.0 + contain * 26.0 + min(20.0, (sw_cnt + rw_cnt) * 5.2) + max(0.0, (0.30 - er30) * 40.0) - max(0.0, (dr_b - 0.55) * 26.0) - bfails * 5.0)) if (not box_brk and 0.045 <= amp <= 0.34 and 2.1 <= aatr <= 9.5 and sw_cnt >= 1 and rw_cnt >= 1 and er30 <= 0.30) else 0.0
            if box_sc > 0:
                env_rows.append({"key": "box", "label": "水平箱体", "family": "BOX", "familyCn": FAMILY_CN["BOX"], "effPeriod": BOX_WIN, "regime": "BOX_RANGE", "role": "rail", "score": _round_n(box_sc, 1), "rawScore": box_sc, "wins": bwins, "tests": btot, "winRatePct": _round_n((bwins / btot) * 100.0, 1) if btot else 0.0, "whipRatePct": 0.0, "price": _round_n(b_mid, dec), "distPct": _round_n(((cs[t] - b_mid) / b_mid) * 100.0, 2)})

        cc_now = causal_chan[t]
        if cc_now is not None and t >= 28:
            chan_brk = cs[t] > cc_now["up_proj"] + 1.15 * atr[t] or cs[t] < cc_now["dn_proj"] - 1.15 * atr[t]
            nc = min(CHAN_WIN, t)
            cevs = [e for e in chan_evs if max(0, t - nc) <= e[0] <= t - K]
            ctot, cwins, cfails = len(cevs), sum(1 for e in cevs if e[1] == 1), sum(1 for e in cevs if e[1] == -1)
            c_sw, c_rw = sum(1 for e in cevs if e[1] == 1 and e[2] == "sup"), sum(1 for e in cevs if e[1] == 1 and e[2] == "res")
            mflips = chan_cross[t + 1] - chan_cross[t - nc + 1]
            m20_s0 = max(t - nc, first_valid["ma20"])
            m20_coh = abs((above_pref["ma20"][t + 1] - above_pref["ma20"][m20_s0]) / max(1, t - m20_s0 + 1) - 0.5) * 2.0
            cwa = (cs[t] * cc_now["width_pct"]) / atr[t]
            ch_sc = max(0.0, min(98.0, ((cwins + 1.6 * 0.35) / (ctot + 1.6)) * 42.0 + cc_now["contain"] * 24.0 + min(10.0, cc_now["r2"] * 16.0) + min(20.0, (c_sw + c_rw) * 5.4) + min(10.0, mflips * 2.0) - max(0.0, (er30 - 0.36) * 45.0) - max(0.0, (m20_coh - 0.55) * 38.0) - cfails * 5.0)) if (not chan_brk and abs(cc_now["drift"]) >= 0.055 and cc_now["r2"] >= 0.38 and cc_now["contain"] >= 0.78 and 1.8 <= cwa <= 8.0 and c_sw >= 1 and c_rw >= 1 and mflips >= 2) else 0.0
            if ch_sc > 0:
                mp = cc_now["mid_proj"]
                env_rows.append({"key": "channel", "label": "上升通道" if cc_now["slope"] >= 0 else "下降通道", "family": "CHANNEL", "familyCn": FAMILY_CN["CHANNEL"], "effPeriod": CHAN_WIN, "regime": "SLOPE_CHANNEL", "role": "rail", "score": _round_n(ch_sc, 1), "rawScore": ch_sc, "wins": cwins, "tests": ctot, "winRatePct": _round_n((cwins / ctot) * 100.0, 1) if ctot else 0.0, "whipRatePct": _round_n((mflips / max(1, nc)) * 100.0, 1), "price": _round_n(mp, dec), "distPct": _round_n(((cs[t] - mp) / mp) * 100.0, 2)})

        if boll_up[t] is not None and m20[t] is not None:
            boll_brk = t >= 1 and boll_up[t - 1] is not None and boll_dn[t - 1] is not None and (cs[t] > float(boll_up[t - 1]) + 1.15 * atr[t - 1] or cs[t] < float(boll_dn[t - 1]) - 1.15 * atr[t - 1])  # type: ignore[arg-type]
            blevs = [e for e in boll_evs if w0 <= e[0] <= t - K]
            bltot, blwins, blfails = len(blevs), sum(1 for e in blevs if e[1] == 1), sum(1 for e in blevs if e[1] == -1)
            bsup, bres = sum(1 for e in blevs if e[1] == 1 and e[2] == "sup"), sum(1 for e in blevs if e[1] == 1 and e[2] == "res")
            m20_whip = (cross_pref["ma20"][t + 1] - cross_pref["ma20"][w0 + 1]) / max(1, W)
            bl_sc = max(0.0, min(97.0, ((blwins + 1.6 * 0.35) / (bltot + 1.6)) * 50.0 + min(1.0, blwins / 3.2) * 18.0 + min(8.0, m20_whip * 45.0) - blfails * 5.0)) if (not boll_brk and bltot >= 3 and bsup >= 1 and bres >= 1 and er30 <= 0.34) else 0.0
            if bl_sc > 0:
                mv = float(m20[t])  # type: ignore[arg-type]
                env_rows.append({"key": "boll20", "label": "BOLL布林带", "family": "BOLL", "familyCn": FAMILY_CN["BOLL"], "effPeriod": 20, "regime": "BOLL_BAND", "role": "rail", "score": _round_n(bl_sc, 1), "rawScore": bl_sc, "wins": blwins, "tests": bltot, "winRatePct": _round_n((blwins / bltot) * 100.0, 1), "whipRatePct": _round_n(m20_whip * 100.0, 1), "price": _round_n(mv, dec), "distPct": _round_n(((cs[t] - mv) / mv) * 100.0, 2)})

    env_rows.sort(key=lambda r: -r["rawScore"])

    def pick_fast_for(sw: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        elig = [f for f in fast_rows if (sw["effPeriod"] / f["effPeriod"]) >= (MIN_PERIOD_RATIO - 1e-9)]
        if not elig:
            return None
        top_f = elig[0]
        same_f = next((f for f in elig if f["family"] == sw["family"]), None)
        return same_f if (same_f is not None and (top_f["rawScore"] - same_f["rawScore"]) < 2.0) else top_f

    fast_win: Optional[Dict[str, Any]] = None
    slow_win: Optional[Dict[str, Any]] = None
    trend_sc = 0.0
    if slow_rows and fast_rows:
        s_top, f_top = slow_rows[0], fast_rows[0]
        if s_top["rawScore"] >= NOISY_FLOOR:
            fw_cand = pick_fast_for(s_top)
            if fw_cand is not None:
                cand_sc = max(0.56 * s_top["rawScore"] + 0.44 * fw_cand["rawScore"], 0.44 * s_top["rawScore"] + 0.56 * fw_cand["rawScore"]) if fw_cand["rawScore"] >= NOISY_FLOOR else (0.58 * s_top["rawScore"] + 0.42 * fw_cand["rawScore"])
                if cand_sc >= NOISY_FLOOR:
                    slow_win, fast_win, trend_sc = s_top, fw_cand, cand_sc
        if slow_win is None and s_top["rawScore"] >= 32.0 and (f_top["rawScore"] >= 56.0 or (n < 65 and f_top["rawScore"] >= NOISY_FLOOR)):
            elig_s = [s for s in slow_rows if s["rawScore"] >= 32.0 and (s["effPeriod"] / f_top["effPeriod"]) >= (MIN_PERIOD_RATIO - 1e-9)]
            if elig_s:
                top_s = elig_s[0]
                same_s = next((s for s in elig_s if s["family"] == f_top["family"]), None)
                cand_sw = same_s if (same_s is not None and (top_s["rawScore"] - same_s["rawScore"]) < 2.0) else top_s
                cand_sc = 0.68 * f_top["rawScore"] + 0.32 * cand_sw["rawScore"]
                if cand_sc >= NOISY_FLOOR:
                    slow_win, fast_win, trend_sc = cand_sw, f_top, cand_sc
            else:
                fw_cand = pick_fast_for(s_top)
                if fw_cand is not None and fw_cand["rawScore"] >= NOISY_FLOOR:
                    cand_sc = 0.68 * fw_cand["rawScore"] + 0.32 * s_top["rawScore"]
                    if cand_sc >= NOISY_FLOOR:
                        slow_win, fast_win, trend_sc = s_top, fw_cand, cand_sc

    best_env = env_rows[0] if env_rows else None
    best_env_sc = best_env["rawScore"] if best_env is not None else 0.0
    if best_env is not None and best_env_sc >= NOISY_FLOOR and best_env_sc >= trend_sc:
        cur_reg, cur_key, cur_lbl, cur_fam, cur_sc = best_env["regime"], best_env["key"], best_env["label"], best_env["family"], best_env_sc
        fast_win = slow_win = None
    elif fast_win is not None and slow_win is not None and trend_sc >= NOISY_FLOOR:
        cur_reg, cur_key = "TREND_MA", f"{fast_win['key']}+{slow_win['key']}"
        cur_lbl, cur_fam, cur_sc = f"{fast_win['label']} + {slow_win['label']}", slow_win["family"], trend_sc
    else:
        cur_reg, cur_key, cur_lbl, cur_fam = "NOISY", "noisy", "股性散乱", "NONE"
        cur_sc = min(NOISY_FLOOR - 0.1, max([r["rawScore"] for r in (env_rows + slow_rows + fast_rows)] or [0.0]))
        fast_win = slow_win = None

    def map_raw(arr: Sequence[Optional[float]]) -> List[Optional[float]]:
        out_a: List[Optional[float]] = [None] * raw_len
        for idx_i in range(n):
            out_a[bars[idx_i]["raw_idx"]] = arr[idx_i]
        return out_a

    fast_line_obj: Optional[Dict[str, Any]] = None
    slow_line_obj: Optional[Dict[str, Any]] = None
    envelope: Optional[Dict[str, Any]] = None
    dyn_raw: List[Optional[float]] = [None] * raw_len
    pair_state, direction, period_ratio, bias_pct, overext = "NOISY_WAIT", "neutral", 0.0, 0.0, False

    if cur_reg == "TREND_MA" and fast_win is not None and slow_win is not None:
        fk, sk_key = fast_win["key"], slow_win["key"]
        f_vals = map_raw([_round_n(float(v), dec) if v is not None else None for v in smap[fk]])
        s_vals = map_raw([_round_n(float(v), dec) if v is not None else None for v in smap[sk_key]])
        dyn_raw = list(s_vals)
        c_px = _round_n(last_c, dec)
        s_prev3_raw = smap[sk_key][max(0, last_i - 3)]
        s_prev3 = _round_n(float(s_prev3_raw), dec) if s_prev3_raw is not None else None
        pair_state = _SM.classify_pair_state(c_px, fast_win["price"], slow_win["price"], s_prev3, last_atr)
        direction = "bull" if pair_state in ("BULL_RESONANCE", "BULL_PULLBACK") else "bear"
        s_raw_now = float(smap[sk_key][last_i])  # type: ignore[arg-type]
        def_px = _round_n((s_raw_now - 0.85 * last_atr) if direction == "bull" else (s_raw_now + 0.85 * last_atr), dec)
        period_ratio = _round_n(slow_win["effPeriod"] / fast_win["effPeriod"], 2)
        bias_pct = ((last_c - s_raw_now) / s_raw_now) * 100.0 if s_raw_now > 0 else 0.0
        overext = bool(abs(last_c - s_raw_now) > max(2.6 * last_atr, 0.11 * s_raw_now))
        fast_line_obj = {"key": fk, "label": fast_win["label"], "family": fast_win["family"], "familyCn": fast_win["familyCn"], "effPeriod": fast_win["effPeriod"], "score": fast_win["score"], "wins": fast_win["wins"], "tests": fast_win["tests"], "winRatePct": fast_win["winRatePct"], "whipRatePct": fast_win["whipRatePct"], "price": fast_win["price"], "distPct": fast_win["distPct"], "values": f_vals}
        slow_line_obj = {"key": sk_key, "label": slow_win["label"], "family": slow_win["family"], "familyCn": slow_win["familyCn"], "effPeriod": slow_win["effPeriod"], "score": slow_win["score"], "wins": slow_win["wins"], "tests": slow_win["tests"], "winRatePct": slow_win["winRatePct"], "whipRatePct": slow_win["whipRatePct"], "price": slow_win["price"], "distPct": slow_win["distPct"], "defensePrice": def_px, "values": s_vals}
    elif cur_reg == "BOX_RANGE":
        pair_state, direction = "RANGE_OSC", "neutral"
        b0 = max(0, last_i - BOX_WIN)
        b_hi, b_mid, b_lo = causal_box[last_i] if causal_box[last_i] is not None else (_quantile_sorted(sorted(hs[b0:last_i]), 0.90), 0.0, _quantile_sorted(sorted(ls[b0:last_i]), 0.10))  # type: ignore[misc]
        if causal_box[last_i] is None:
            b_mid = 0.5 * (b_hi + b_lo)
        up_m, md_m, dn_m = map_raw([_round_n(b_hi, dec) if k >= b0 else None for k in range(n)]), map_raw([_round_n(b_mid, dec) if k >= b0 else None for k in range(n)]), map_raw([_round_n(b_lo, dec) if k >= b0 else None for k in range(n)])
        dyn_raw = list(md_m)
        bias_pct = ((last_c - b_mid) / b_mid) * 100.0 if b_mid > 0 else 0.0
        envelope = {"kind": "box", "startIdx": bars[b0]["raw_idx"], "endIdx": bars[last_i]["raw_idx"], "upper": up_m, "mid": md_m, "lower": dn_m, "upperPrice": _round_n(b_hi, dec), "midPrice": _round_n(b_mid, dec), "lowerPrice": _round_n(b_lo, dec), "widthPct": _round_n(((b_hi - b_lo) / max(1e-6, b_mid)) * 100.0, 2), "slopePctPerBar": 0.0, "r2": 0.0}
    elif cur_reg == "SLOPE_CHANNEL":
        pair_state = "RANGE_OSC"
        c0 = max(0, last_i - CHAN_WIN)
        fit = causal_chan[last_i] if causal_chan[last_i] is not None else _fit_log_channel(log_c, log_h, log_l, c0, last_i)
        if fit is not None:
            direction = "bull" if fit["slope"] >= 0 else "bear"
            up_a, md_a, dn_a = [None] * n, [None] * n, [None] * n
            for j in range(n - c0):
                ly = fit["ym"] + fit["slope"] * (j - fit["xm"])
                md_a[c0 + j], up_a[c0 + j], dn_a[c0 + j] = _round_n(math.exp(ly), dec), _round_n(math.exp(ly + fit["up_off"]), dec), _round_n(math.exp(ly + fit["dn_off"]), dec)
            md_m = map_raw(md_a)
            dyn_raw = list(md_m)
            bias_pct = ((last_c - fit["mid_proj"]) / fit["mid_proj"]) * 100.0 if fit["mid_proj"] > 0 else 0.0
            envelope = {"kind": "channel", "startIdx": bars[c0]["raw_idx"], "endIdx": bars[last_i]["raw_idx"], "upper": map_raw(up_a), "mid": md_m, "lower": map_raw(dn_a), "upperPrice": up_a[last_i], "midPrice": md_a[last_i], "lowerPrice": dn_a[last_i], "widthPct": _round_n(fit["width_pct"] * 100.0, 2), "slopePctPerBar": _round_n(fit["slope"] * 100.0, 3), "r2": _round_n(fit["r2"], 3)}
    elif cur_reg == "BOLL_BAND" and boll_up[last_i] is not None and m20[last_i] is not None:
        pair_state = "RANGE_OSC"
        b0 = max(19, n - lb)
        bu_l, md_l, bd_l = float(boll_up[last_i]), float(m20[last_i]), float(boll_dn[last_i])  # type: ignore[arg-type]
        pv3 = m20[max(0, last_i - 3)]
        direction = "bull" if (last_c >= md_l and (pv3 is None or md_l >= float(pv3) * 0.998)) else ("bear" if last_c < md_l else "neutral")
        up_m = map_raw([_round_n(float(boll_up[k]), dec) if (k >= b0 and boll_up[k] is not None) else None for k in range(n)])
        md_m = map_raw([_round_n(float(m20[k]), dec) if (k >= b0 and m20[k] is not None) else None for k in range(n)])
        dn_m = map_raw([_round_n(float(boll_dn[k]), dec) if (k >= b0 and boll_dn[k] is not None) else None for k in range(n)])
        dyn_raw = list(md_m)
        bias_pct = ((last_c - md_l) / md_l) * 100.0 if md_l > 0 else 0.0
        envelope = {"kind": "boll", "startIdx": bars[b0]["raw_idx"], "endIdx": bars[last_i]["raw_idx"], "upper": up_m, "mid": md_m, "lower": dn_m, "upperPrice": _round_n(bu_l, dec), "midPrice": _round_n(md_l, dec), "lowerPrice": _round_n(bd_l, dec), "widthPct": _round_n(((bu_l - bd_l) / max(1e-6, md_l)) * 100.0, 2), "slopePctPerBar": 0.0, "r2": 0.0}

    win_lo, win_hi = max(0, last_i - lb), last_i - K
    raw_anc: List[Tuple[int, str, float, float, str, str]] = []
    fast_win_cnt = slow_win_cnt = win_total = 0
    if cur_reg == "TREND_MA" and fast_line_obj is not None and slow_line_obj is not None:
        fk, sk_key = fast_line_obj["key"], slow_line_obj["key"]
        s_wins = [e for e in ma_events[sk_key] if win_lo <= e[0] <= win_hi and e[1] == 1]
        f_wins = [e for e in ma_events[fk] if win_lo <= e[0] <= win_hi and e[1] == 1]
        slow_win_cnt, fast_win_cnt = len(s_wins), len(f_wins)
        win_total = slow_win_cnt + fast_win_cnt
        sel_s = s_wins[-3:]
        filt_f = [e for e in f_wins if all(abs(e[0] - s[0]) >= 3 for s in sel_s)]
        sel_f = filt_f[-((5 - len(sel_s)) if len(sel_s) >= 2 else 3):]
        raw_anc = sorted([(e[0], e[2], e[3], e[4], "slow", sk_key) for e in sel_s] + [(e[0], e[2], e[3], e[4], "fast", fk) for e in sel_f], key=lambda item: item[0])
    elif cur_reg in ("BOX_RANGE", "SLOPE_CHANNEL", "BOLL_BAND"):
        ev_pool = box_evs if cur_reg == "BOX_RANGE" else (chan_evs if cur_reg == "SLOPE_CHANNEL" else boll_evs)
        e_wins = [e for e in ev_pool if win_lo <= e[0] <= win_hi and e[1] == 1]
        win_total = len(e_wins)
        raw_anc = [(e[0], e[2], e[3], e[4], "rail", cur_key) for e in _SM.select_balanced_rail_wins(e_wins, 5)]

    anchors = _SM.build_anchors(raw_anc, bars, hs, ls, last_i, cur_reg, dec)
    levels: Optional[Dict[str, Any]] = None
    if cur_reg in ("BOX_RANGE", "SLOPE_CHANNEL", "BOLL_BAND") and envelope is not None:
        up_p, md_p, dn_p = envelope["upperPrice"], envelope["midPrice"], envelope["lowerPrice"]
        def_p = _round_n((dn_p - 0.55 * last_atr) if direction != "bear" else (up_p + 0.55 * last_atr), dec)
        tu = "箱顶" if cur_reg == "BOX_RANGE" else ("通道上轨" if cur_reg == "SLOPE_CHANNEL" else "布林上轨")
        td = "箱底" if cur_reg == "BOX_RANGE" else ("通道下轨" if cur_reg == "SLOPE_CHANNEL" else "布林下轨")
        levels = {"primaryPrice": md_p, "primaryLabel": cur_lbl, "distPct": _round_n(((last_c - md_p) / md_p) * 100.0, 2) if md_p else 0.0, "fastPrice": None, "fastLabel": "", "slowPrice": None, "slowLabel": "", "upperPrice": up_p, "upperLabel": tu, "lowerPrice": dn_p, "lowerLabel": td, "defensePrice": def_p, "defenseLabel": "破轨防守" if direction != "bear" else "反抽止损"}
    elif cur_reg == "TREND_MA" and fast_line_obj is not None and slow_line_obj is not None:
        fp_v, sp_v = fast_line_obj["price"], slow_line_obj["price"]
        f_hi = fp_v >= sp_v
        levels = {"primaryPrice": sp_v, "primaryLabel": slow_line_obj["label"], "distPct": slow_line_obj["distPct"], "fastPrice": fp_v, "fastLabel": fast_line_obj["label"], "slowPrice": sp_v, "slowLabel": slow_line_obj["label"], "upperPrice": fp_v if f_hi else sp_v, "upperLabel": fast_line_obj["label"] if f_hi else slow_line_obj["label"], "lowerPrice": sp_v if f_hi else fp_v, "lowerLabel": slow_line_obj["label"] if f_hi else fast_line_obj["label"], "defensePrice": slow_line_obj["defensePrice"], "defenseLabel": "破底防守" if direction == "bull" else "反抽防守"}

    f_sc = _round_n(cur_sc, 1)
    f_sc_int = int(_round_n(f_sc, 0))
    conf = "none" if cur_reg == "NOISY" else ("high" if f_sc >= 68.0 else ("medium" if f_sc >= 56.0 else "low"))
    strip_raw = lambda r: {k: v for k, v in r.items() if k != "rawScore"}
    fast_cands, slow_cands = [strip_raw(r) for r in fast_rows[:3]], [strip_raw(r) for r in slow_rows[:3]]
    top_cands = [strip_raw(r) for r in sorted(env_rows + slow_rows + fast_rows, key=lambda r: -r["rawScore"])[:5]]
    verdict = _SM.format_skeleton_verdict(cur_reg, cur_lbl, pair_state, f_sc_int, dec, envelope, levels, fast_line_obj, slow_line_obj)

    return {
        "available": True, "code": canon_code, "period": period, "mode": norm_mode,
        "regime": cur_reg, "regimeCn": REGIME_CN.get(cur_reg, cur_reg),
        "pairState": pair_state, "pairStateCn": PAIR_STATE_CN.get(pair_state, pair_state),
        "family": cur_fam if cur_reg != "NOISY" else "NONE",
        "familyCn": FAMILY_CN.get(cur_fam if cur_reg != "NOISY" else "NONE", ""),
        "winnerKey": cur_key, "winnerLabel": cur_lbl if cur_reg != "NOISY" else "股性散乱",
        "score": f_sc, "confidence": conf, "direction": direction,
        "fastLine": fast_line_obj, "slowLine": slow_line_obj,
        "dynamicLine": dyn_raw, "envelope": envelope, "anchors": anchors, "levels": levels,
        "fastCandidates": fast_cands, "slowCandidates": slow_cands, "candidates": top_cands,
        "stats": {"validBars": n, "winCount": win_total, "fastWins": fast_win_cnt, "slowWins": slow_win_cnt, "periodRatio": period_ratio, "er30": _round_n(er30, 3), "atrPct": _round_n((last_atr / last_c) * 100.0, 2), "overextended": overext, "biasPct": _round_n(bias_pct, 2)},
        "verdict": verdict,
    }


def build_skeleton(
    ctx: Any,
    ts_code: str,
    *,
    period: str = "d",
    limit: int = 240,
    mode: str = "auto",
    lookback: int = 60,
    include_series: bool = False,
) -> Dict[str, Any]:
    p = str(period or "d").strip().lower()
    p = p if p in _C.KLINE_PERIODS else "d"
    lim, lb = max(120, min(500, int(limit or 240))), max(30, min(120, int(lookback or 60)))
    norm_mode = mode if mode in ("auto", "ma_only", "box_channel") else "auto"
    sim_replay, sim_scope, q = _C._is_sim_replay(ctx), _C._sim_scope(ctx, "stream"), getattr(ctx, "quotes", None)
    cache_key = (id(ctx), id(q), str(ts_code).strip().upper(), p, lim, norm_mode, lb, bool(include_series), sim_scope)
    if (hit := _C._ttl_get(_SKEL_CACHE, _SKEL_CACHE_LOCK, cache_key, ctx, q)) is not None:
        return hit

    raw_bars, canon_code, source = [], str(ts_code or "").strip().upper(), "none"
    try:
        kdoc = _D.build_kline(ctx, ts_code, period=p, limit=lim, include_mf=False, include_chips_meta=False)
        raw_bars, canon_code, source = list(kdoc.get("bars") or []), str(kdoc.get("code") or canon_code), str(kdoc.get("source") or "kline")
    except Exception:  # noqa: BLE001
        if p == "d":
            bdoc = _D.build_bars(ctx, ts_code, lim, "qfq")
            raw_bars, canon_code, source = list(bdoc.get("bars") or []), str(bdoc.get("code") or canon_code), str(bdoc.get("source") or "bars")

    if sim_replay and raw_bars:
        sim_c = _C._sim_context(ctx)
        cut_d8 = _C._d8(getattr(sim_c, "as_of_date", "") or getattr(sim_c, "daily_watermark", ""))
        if len(cut_d8) == 8:
            raw_bars = [
                b for b in raw_bars
                if isinstance(b, dict)
                and len(d8 := (_C._d8(b.get("t8")) or _C._d8(b.get("t")) or _C._d8(b.get("date")))) == 8
                and d8 <= cut_d8
            ]

    res = analyze_skeleton_bars(raw_bars, code=canon_code, period=p, mode=norm_mode, lookback=lb)
    asof = _C._d8_dash(raw_bars[-1].get("t") or raw_bars[-1].get("date")) if raw_bars else ""
    out: Dict[str, Any] = {
        "ok": True, "code": canon_code, "asof": asof, "source": source, "sim_replay": sim_replay, "pit_safe": True,
        **{k: v for k, v in res.items() if include_series or k != "dynamicLine"},
    }
    if not include_series:
        if out.get("envelope"):
            out["envelope"] = {k: v for k, v in out["envelope"].items() if k not in ("upper", "mid", "lower")}
        if out.get("fastLine"):
            out["fastLine"] = {k: v for k, v in out["fastLine"].items() if k != "values"}
        if out.get("slowLine"):
            out["slowLine"] = {k: v for k, v in out["slowLine"].items() if k != "values"}

    if raw_bars:
        _C._ttl_put(_SKEL_CACHE, _SKEL_CACHE_LOCK, _SKEL_CACHE_MAX, cache_key, ctx, q, out, _SKEL_TTL_POST_S if (_C._is_postclose(ctx) and not sim_replay) else _SKEL_TTL_LIVE_S)
    return out
