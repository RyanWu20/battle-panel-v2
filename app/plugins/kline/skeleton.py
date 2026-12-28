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
_calc_ma, _fit_best_envelope, _calc_neckline_anchors = _SM.calc_ma, _SM.fit_best_envelope, _SM.calc_neckline_anchors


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
    lb_num = _C._f(lookback)
    lb_tr = int(math.trunc(lb_num)) if (lb_num is not None and math.isfinite(lb_num)) else 0
    lb = max(30, min(120, lb_tr if lb_tr != 0 else 60))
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

    os_, cs, hs, ls = [b["o"] for b in bars], [b["c"] for b in bars], [b["h"] for b in bars], [b["l"] for b in bars]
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
    h_neck, l_neck = _calc_neckline_anchors(os_, hs, ls, cs, atr)

    smap: Dict[str, List[Optional[float]]] = {
        "ma5": _calc_ma(cs, 5), "ma10": _calc_ma(cs, 10), "ma20": _calc_ma(cs, 20),
        "ma30": _calc_ma(cs, 30), "ma60": _calc_ma(cs, 60), "ma120": _calc_ma(cs, 120), "ma250": _calc_ma(cs, 250),
    }

    m20 = smap["ma20"]
    boll_up: List[Optional[float]] = [None] * n
    boll_dn: List[Optional[float]] = [None] * n
    for i in range(19, n):
        mu = float(m20[i])  # type: ignore[arg-type]
        sd = math.sqrt(sum((cs[j] - mu) ** 2 for j in range(i - 19, i + 1)) / 20.0)
        boll_up[i], boll_dn[i] = mu + 2.0 * sd, mu - 2.0 * sd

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
            for u in range(max(1, fv), n - K):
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
    l_bu = -99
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
            is_ultra = eff_per >= 120
            da_cap = 4.2 + min(eff_per, 65) * 0.08
            st_mda_cap = (5.6 if wins == 0 else 7.6) if is_ultra else (da_cap + 1.0)
            steady_stay = (
                coh >= 0.88 and whip <= 0.035 and (er30 >= 0.24 or sl_drift >= 1.4)
                and eff_w >= 16 and mean_da <= st_mda_cap
                and (not is_ultra or dist_atr <= (6.2 if wins == 0 else 8.2))
            )
            has_proof = (
                (wins >= 2)
                or (wins == 1 and coh >= 0.55 and whip <= 0.085 and (er30 >= 0.24 or mean_da <= da_cap) and (not is_ultra or dist_atr <= 8.5))
                or steady_stay
            )
            proof_pen = 0.0 if has_proof else (11.0 if wins == 1 else 23.0)
            stay_bonus = ((14.5 if is_ultra else 18.0) * coh if wins == 0 else ((3.5 if is_ultra else 7.0) * coh if wins == 1 else 0.0)) if steady_stay else 0.0
            span_pen, dist_slope = max(0.0, (18 - eff_w) * 0.55), (3.4 if is_ultra else 2.4)
            sc = max(0.0, min(99.0, shrunk * 48.0 + min(1.0, wins / 2.2) * 18.0 + coh * 24.0 + min(8.0, er30 * 18.0) + stay_bonus - max(0.0, (dist_atr - (da_cap + 0.6)) * dist_slope) - max(0.0, (mean_da - da_cap) * dist_slope) - max(0.0, (whip - 0.055) * 185.0) - fails * 5.5 - proof_pen - span_pen))
            slow_rows.append({"key": key, "label": lbl, "family": fam, "familyCn": FAMILY_CN[fam], "effPeriod": eff_per, "regime": "TREND_MA", "role": "slow", "score": _round_n(sc, 1), "rawScore": sc, "wins": wins, "tests": tot, "winRatePct": _round_n((wins / tot) * 100.0, 1) if tot else 0.0, "whipRatePct": _round_n(whip * 100.0, 1), "price": _round_n(lv, dec), "distPct": _round_n(((cs[t] - lv) / lv) * 100.0, 2)})
        slow_rows.sort(key=lambda r: -r["rawScore"])
        _SM.dedup_colinear(slow_rows, SLOW_COLINEAR_PAIRS)

        Wf = min(35, W)
        for key, lbl, fam, eff_per in FAST_CANDIDATES:
            lv, fv = smap[key][t], first_valid[key]
            if lv is None or lv <= 0 or fv < 0 or (t - fv + 1) < 12:
                continue
            fw = min(Wf, t - fv + 1)
            f0, ev_w = t - fw + 1, min(max(Wf, int(math.ceil(eff_per * 2))), W)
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

    box_fit: Optional[Dict[str, Any]] = None
    chan_fit: Optional[Dict[str, Any]] = None
    if norm_mode != "ma_only":
        box_fit = _fit_best_envelope(False, cs, hs, ls, h_neck, l_neck, atr, locked, path_pref, above_pref["ma20"], first_valid["ma20"], lb, er30, K)
        if box_fit is not None:
            b_mid, box_sc, bwins, btot = box_fit["bMid"], box_fit["rawScore"], box_fit["winCnt"], box_fit["tests"]
            env_rows.append({"key": "box", "label": "水平箱体", "family": "BOX", "familyCn": FAMILY_CN["BOX"], "effPeriod": box_fit["span"], "regime": "BOX_RANGE", "role": "rail", "score": _round_n(box_sc, 1), "rawScore": box_sc, "wins": bwins, "tests": btot, "winRatePct": _round_n((bwins / btot) * 100.0, 1) if btot else 0.0, "whipRatePct": 0.0, "price": _round_n(b_mid, dec), "distPct": _round_n(((cs[t] - b_mid) / b_mid) * 100.0, 2)})

        chan_fit = _fit_best_envelope(True, cs, hs, ls, h_neck, l_neck, atr, locked, path_pref, above_pref["ma20"], first_valid["ma20"], lb, er30, K)
        if chan_fit is not None:
            mp, ch_sc, cwins, ctot = chan_fit["bMid"], chan_fit["rawScore"], chan_fit["winCnt"], chan_fit["tests"]
            env_rows.append({"key": "channel", "label": "上升通道" if chan_fit["slope"] >= 0 else "下降通道", "family": "CHANNEL", "familyCn": FAMILY_CN["CHANNEL"], "effPeriod": chan_fit["span"], "regime": "SLOPE_CHANNEL", "role": "rail", "score": _round_n(ch_sc, 1), "rawScore": ch_sc, "wins": cwins, "tests": ctot, "winRatePct": _round_n((cwins / ctot) * 100.0, 1) if ctot else 0.0, "whipRatePct": _round_n((chan_fit["mflips"] / max(1, chan_fit["span"])) * 100.0, 1), "price": _round_n(mp, dec), "distPct": _round_n(((cs[t] - mp) / mp) * 100.0, 2)})

        if boll_up[t] is not None and m20[t] is not None:
            boll_brk = t >= 1 and boll_up[t - 1] is not None and boll_dn[t - 1] is not None and (cs[t] > float(boll_up[t - 1]) + 1.15 * atr[t - 1] or cs[t] < float(boll_dn[t - 1]) - 1.15 * atr[t - 1])  # type: ignore[arg-type]
            b_lo_idx = max(19, w0)
            blevs = [e for e in boll_evs if b_lo_idx <= e[0] <= t - K]
            bltot, blwins, blfails = len(blevs), sum(1 for e in blevs if e[1] == 1), sum(1 for e in blevs if e[1] == -1)
            bsup, bres = sum(1 for e in blevs if e[1] == 1 and e[2] == "sup"), sum(1 for e in blevs if e[1] == 1 and e[2] == "res")
            m20_whip = (cross_pref["ma20"][t + 1] - cross_pref["ma20"][w0 + 1]) / max(1, W)
            bl_sc = max(0.0, min(97.0, ((blwins + 1.6 * 0.35) / (bltot + 1.6)) * 50.0 + min(1.0, blwins / 3.2) * 18.0 + min(8.0, m20_whip * 45.0) - blfails * 5.0)) if (not boll_brk and bltot >= 3 and bsup >= 1 and bres >= 1 and er30 <= 0.34) else 0.0
            if bl_sc > 0:
                mv = float(m20[t])  # type: ignore[arg-type]
                env_rows.append({"key": "boll20", "label": "BOLL布林带", "family": "BOLL", "familyCn": FAMILY_CN["BOLL"], "effPeriod": 20, "regime": "BOLL_BAND", "role": "rail", "score": _round_n(bl_sc, 1), "rawScore": bl_sc, "wins": blwins, "tests": bltot, "winRatePct": _round_n((blwins / bltot) * 100.0, 1), "whipRatePct": _round_n(m20_whip * 100.0, 1), "price": _round_n(mv, dec), "distPct": _round_n(((cs[t] - mv) / mv) * 100.0, 2)})

    env_rows.sort(key=lambda r: -r["rawScore"])

    def pick_fast_for(sw: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        return next((f for f in fast_rows if (sw["effPeriod"] / f["effPeriod"]) >= (MIN_PERIOD_RATIO - 1e-9)), None)

    fast_win: Optional[Dict[str, Any]] = None
    slow_win: Optional[Dict[str, Any]] = None
    trend_sc = 0.0
    if slow_rows and fast_rows:
        for s_cand in slow_rows:
            if s_cand["rawScore"] < NOISY_FLOOR:
                continue
            fw_cand = pick_fast_for(s_cand)
            if fw_cand is None:
                continue
            cand_sc = max(0.56 * s_cand["rawScore"] + 0.44 * fw_cand["rawScore"], 0.44 * s_cand["rawScore"] + 0.56 * fw_cand["rawScore"]) if fw_cand["rawScore"] >= NOISY_FLOOR else (0.58 * s_cand["rawScore"] + 0.42 * fw_cand["rawScore"])
            if cand_sc >= NOISY_FLOOR and cand_sc > trend_sc:
                slow_win, fast_win, trend_sc = s_cand, fw_cand, cand_sc
        s_top, f_top = slow_rows[0], fast_rows[0]
        if slow_win is None and s_top["rawScore"] >= 32.0 and (f_top["rawScore"] >= 56.0 or (n < 65 and f_top["rawScore"] >= NOISY_FLOOR)):
            elig_s = [s for s in slow_rows if s["rawScore"] >= 32.0 and (s["effPeriod"] / f_top["effPeriod"]) >= (MIN_PERIOD_RATIO - 1e-9)]
            if elig_s:
                cand_sw = elig_s[0]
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
    elif cur_reg == "BOX_RANGE" and box_fit is not None:
        pair_state, direction = "RANGE_OSC", "neutral"
        b0, b_hi, b_mid, b_lo = box_fit["s0"], box_fit["bHi"], box_fit["bMid"], box_fit["bLo"]
        up_px, md_px, dn_px = _round_n(b_hi, dec), _round_n(b_mid, dec), _round_n(b_lo, dec)
        uw_c, lw_c = _round_n(b_hi + box_fit["upWickOff"], dec), _round_n(b_lo - box_fit["dnWickOff"], dec)
        uw_px = uw_c if (box_fit["upWickOff"] >= 0.35 * last_atr and (uw_c - up_px) >= 0.35 * last_atr - 1e-9) else None
        lw_px = lw_c if (box_fit["dnWickOff"] >= 0.35 * last_atr and (dn_px - lw_c) >= 0.35 * last_atr - 1e-9) else None
        up_m, md_m, dn_m = map_raw([up_px if k >= b0 else None for k in range(n)]), map_raw([md_px if k >= b0 else None for k in range(n)]), map_raw([dn_px if k >= b0 else None for k in range(n)])
        dyn_raw = list(md_m)
        bias_pct = ((last_c - b_mid) / b_mid) * 100.0 if b_mid > 0 else 0.0
        envelope = {"kind": "box", "startIdx": bars[b0]["raw_idx"], "endIdx": bars[last_i]["raw_idx"], "upper": up_m, "mid": md_m, "lower": dn_m, "upperPrice": up_px, "midPrice": md_px, "lowerPrice": dn_px, "upperWickPrice": uw_px, "lowerWickPrice": lw_px, "widthPct": _round_n(((b_hi - b_lo) / max(1e-6, b_mid)) * 100.0, 2), "slopePctPerBar": 0.0, "r2": 0.0}
    elif cur_reg == "SLOPE_CHANNEL" and chan_fit is not None:
        pair_state = "RANGE_OSC"
        c0 = chan_fit["s0"]
        direction = "bull" if chan_fit["slope"] >= 0 else "bear"
        up_a: List[Optional[float]] = [None] * n
        md_a: List[Optional[float]] = [None] * n
        dn_a: List[Optional[float]] = [None] * n
        for j in range(n - c0):
            ly = chan_fit["ym"] + chan_fit["slope"] * (j - chan_fit["xm"])
            md_a[c0 + j], up_a[c0 + j], dn_a[c0 + j] = _round_n(ly, dec), _round_n(ly + chan_fit["upOff"], dec), _round_n(ly + chan_fit["dnOff"], dec)
        md_m = map_raw(md_a)
        dyn_raw = list(md_m)
        bias_pct = ((last_c - chan_fit["bMid"]) / chan_fit["bMid"]) * 100.0 if chan_fit["bMid"] > 0 else 0.0
        up_px_c, dn_px_c = float(up_a[last_i]), float(dn_a[last_i])  # type: ignore[arg-type]
        uw_c, lw_c = _round_n(chan_fit["bHi"] + chan_fit["upWickOff"], dec), _round_n(chan_fit["bLo"] - chan_fit["dnWickOff"], dec)
        uw_px = uw_c if (chan_fit["upWickOff"] >= 0.35 * last_atr and (uw_c - up_px_c) >= 0.35 * last_atr - 1e-9) else None
        lw_px = lw_c if (chan_fit["dnWickOff"] >= 0.35 * last_atr and (dn_px_c - lw_c) >= 0.35 * last_atr - 1e-9) else None
        envelope = {"kind": "channel", "startIdx": bars[c0]["raw_idx"], "endIdx": bars[last_i]["raw_idx"], "upper": map_raw(up_a), "mid": md_m, "lower": map_raw(dn_a), "upperPrice": up_a[last_i], "midPrice": md_a[last_i], "lowerPrice": dn_a[last_i], "upperWickPrice": uw_px, "lowerWickPrice": lw_px, "widthPct": _round_n(chan_fit["widthPct"] * 100.0, 2), "slopePctPerBar": _round_n(chan_fit["slopePct"] * 100.0, 3), "r2": _round_n(chan_fit["r2"], 3)}
    elif cur_reg == "BOLL_BAND" and boll_up[last_i] is not None and m20[last_i] is not None:
        pair_state = "RANGE_OSC"
        b0 = max(19, last_i - lb)
        bu_l, md_l, bd_l = float(boll_up[last_i]), float(m20[last_i]), float(boll_dn[last_i])  # type: ignore[arg-type]
        pv3 = m20[max(0, last_i - 3)]
        direction = "bull" if (last_c >= md_l and (pv3 is None or md_l >= float(pv3) * 0.998)) else ("bear" if last_c < md_l else "neutral")
        up_m = map_raw([_round_n(float(boll_up[k]), dec) if (k >= b0 and boll_up[k] is not None) else None for k in range(n)])
        md_m = map_raw([_round_n(float(m20[k]), dec) if (k >= b0 and m20[k] is not None) else None for k in range(n)])
        dn_m = map_raw([_round_n(float(boll_dn[k]), dec) if (k >= b0 and boll_dn[k] is not None) else None for k in range(n)])
        dyn_raw = list(md_m)
        bias_pct = ((last_c - md_l) / md_l) * 100.0 if md_l > 0 else 0.0
        envelope = {"kind": "boll", "startIdx": bars[b0]["raw_idx"], "endIdx": bars[last_i]["raw_idx"], "upper": up_m, "mid": md_m, "lower": dn_m, "upperPrice": _round_n(bu_l, dec), "midPrice": _round_n(md_l, dec), "lowerPrice": _round_n(bd_l, dec), "upperWickPrice": None, "lowerWickPrice": None, "widthPct": _round_n(((bu_l - bd_l) / max(1e-6, md_l)) * 100.0, 2), "slopePctPerBar": 0.0, "r2": 0.0}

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
    elif cur_reg == "BOX_RANGE" and box_fit is not None:
        e_wins = box_fit["wins"]
        win_total = len(e_wins)
        raw_anc = [(e[0], e[2], e[3], e[4], "rail", cur_key) for e in _SM.select_balanced_rail_wins(e_wins, 5)]
    elif cur_reg == "SLOPE_CHANNEL" and chan_fit is not None:
        e_wins = chan_fit["wins"]
        win_total = len(e_wins)
        raw_anc = [(e[0], e[2], e[3], e[4], "rail", cur_key) for e in _SM.select_balanced_rail_wins(e_wins, 5)]
    elif cur_reg == "BOLL_BAND":
        b_lo_idx = max(19, last_i - lb)
        e_wins = [e for e in boll_evs if b_lo_idx <= e[0] <= win_hi and e[1] == 1]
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
    limit: int = 320,
    mode: str = "auto",
    lookback: int = 60,
    include_series: bool = False,
    asof: Optional[str] = None,
) -> Dict[str, Any]:
    p = str(period or "d").strip().lower()
    p = p if p in _C.KLINE_PERIODS else "d"
    lim, lb = max(120, min(500, int(limit or 320))), max(30, min(120, int(lookback or 60)))
    norm_mode = mode if mode in ("auto", "ma_only", "box_channel") else "auto"
    req_d8 = _C._d8(asof)
    sim_replay, sim_scope, q = _C._is_sim_replay(ctx), _C._sim_scope(ctx, "stream"), getattr(ctx, "quotes", None)
    cache_key = (id(ctx), id(q), str(ts_code).strip().upper(), p, lim, norm_mode, lb, bool(include_series), req_d8, sim_scope)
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

    if (sim_replay or len(req_d8) == 8) and raw_bars:
        if sim_replay:
            sim_c = _C._sim_context(ctx)
            sim_d8 = _C._d8(getattr(sim_c, "as_of_date", "")) or _C._d8(getattr(sim_c, "daily_watermark", ""))
            cut_d8 = (min(req_d8, sim_d8) if len(req_d8) == 8 else sim_d8) if len(sim_d8) == 8 else ""
        else:
            cut_d8 = req_d8
        raw_bars = [
            b for b in raw_bars
            if isinstance(b, dict)
            and len(d8 := (_C._d8(b.get("t8")) or _C._d8(b.get("t")) or _C._d8(b.get("date")))) == 8
            and d8 <= cut_d8
        ] if len(cut_d8) == 8 else []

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
