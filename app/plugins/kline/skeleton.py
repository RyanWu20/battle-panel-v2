# -*- coding: utf-8 -*-
"""kline 自适应操盘骨架与动态均线体系引擎（100% 因果防未来函数，与前端 skeleton_calc.js 同源同口径）。"""
from __future__ import annotations

import math
import threading
from typing import Any, Dict, List, Optional, Sequence, Tuple

from app.shared.plugin_kit import load_sibling_module

_C = load_sibling_module(__file__, __package__ or "", "kline", "common")
_D = load_sibling_module(__file__, __package__ or "", "kline", "daily")

MIN_VALID_BARS, CONFIRM_BARS, TOUCH_COOLDOWN = 35, 3, 4
NOISY_FLOOR, HYST_MARGIN, HYST_STREAK = 52.0, 5.5, 4
BOX_WIN, CHAN_WIN = 36, 40

_SKEL_CACHE_LOCK = threading.Lock()
_SKEL_CACHE: Dict[Tuple[Any, ...], Tuple[float, Any, Any, Dict[str, Any]]] = {}
_SKEL_CACHE_MAX, _SKEL_TTL_LIVE_S, _SKEL_TTL_POST_S = 128, 10.0, 1800.0

MA_CANDIDATES: Tuple[Tuple[str, str, str, int], ...] = (
    ("sys_white", "体系白线", "SYSTEM", 10),
    ("sys_yellow", "体系黄线", "SYSTEM", 57),
    ("ma5", "MA5", "MA", 5),
    ("ma10", "MA10", "MA", 10),
    ("ma20", "MA20", "MA", 20),
    ("ma30", "MA30", "MA", 30),
    ("ma60", "MA60", "MA", 60),
    ("ma120", "MA120", "MA", 120),
    ("ema8", "斐波EMA8", "FIB", 8),
    ("ema13", "斐波EMA13", "FIB", 13),
    ("ema21", "斐波EMA21", "FIB", 21),
    ("ema34", "斐波EMA34", "FIB", 34),
    ("ema55", "斐波EMA55", "FIB", 55),
    ("ema89", "斐波EMA89", "FIB", 89),
    ("ema144", "斐波EMA144", "FIB", 144),
)
COLINEAR_PAIRS: Tuple[Tuple[str, str, float], ...] = (
    ("ema21", "ma20", 2.2),
    ("ema34", "ma30", 2.0),
    ("ema55", "ma60", 2.0),
    ("ema144", "ma120", 2.0),
)
FAST_TRAIL_KEYS: Tuple[str, ...] = ("ma5", "ema8", "sys_white", "ma10", "ema13")
REGIME_CN: Dict[str, str] = {"TREND_MA": "趋势均线", "BOLL_BAND": "布林包络", "SLOPE_CHANNEL": "斜率通道", "BOX_RANGE": "水平箱体", "NOISY": "股性散乱", "INSUFFICIENT": "样本不足"}
FAMILY_CN: Dict[str, str] = {"SYSTEM": "知行体系", "MA": "经典均线", "FIB": "斐波那契", "BOLL": "布林波动", "CHANNEL": "平行通道", "BOX": "箱体震荡", "NONE": "无显著骨架"}


def clear_skeleton_cache() -> None:
    with _SKEL_CACHE_LOCK:
        _SKEL_CACHE.clear()


def _round_n(v: float, d: int) -> float:
    p = 10 ** d
    val = (math.floor(abs(float(v)) * p + 0.5 + 1e-12) / p) * (-1.0 if float(v) < 0 else 1.0)
    return 0.0 if val == 0 else val


def _limit_pct_of(code: str) -> float:
    d = "".join(ch for ch in str(code or "") if ch.isdigit())
    return 0.20 if d.startswith(("30", "68")) else (0.30 if d.startswith(("4", "8", "92")) else 0.10)


def _is_etf_code(code: str) -> bool:
    body, _, sfx = str(code or "").strip().upper().partition(".")
    return len(body) == 6 and body.isdigit() and ((sfx == "SH" and body.startswith("5")) or (sfx == "SZ" and body.startswith(("15", "16", "18"))))


def _quantile_sorted(sv: Sequence[float], q: float) -> float:
    m = len(sv)
    if m <= 1:
        return float(sv[0]) if m == 1 else 0.0
    pos = max(0.0, min(float(m - 1), q * (m - 1)))
    lo = int(math.floor(pos))
    hi = min(m - 1, lo + 1)
    return float(sv[lo]) * (1.0 - (pos - lo)) + float(sv[hi]) * (pos - lo)


def _calc_ma(cs: Sequence[float], period: int) -> List[Optional[float]]:
    n, p = len(cs), max(1, int(period))
    out: List[Optional[float]] = [None] * n
    s = 0.0
    for i, v in enumerate(cs):
        s += v
        if i >= p:
            s -= cs[i - p]
        if i >= p - 1:
            out[i] = s / p
    return out


def _calc_ema(cs: Sequence[float], period: int, warmup: int = 0) -> List[Optional[float]]:
    n = len(cs)
    if not n:
        return []
    k, prev = 2.0 / (max(1, int(period)) + 1.0), cs[0]
    out: List[Optional[float]] = [None] * n
    if warmup <= 0:
        out[0] = prev
    for i in range(1, n):
        prev += k * (cs[i] - prev)
        if i >= warmup:
            out[i] = prev
    return out


def _norm_bars(raw_bars: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    for idx, b in enumerate(raw_bars or ()):
        if not isinstance(b, dict):
            continue
        o = _C._f(b.get("open") if b.get("open") is not None else b.get("o"))
        h = _C._f(b.get("high") if b.get("high") is not None else b.get("h"))
        l = _C._f(b.get("low") if b.get("low") is not None else b.get("l"))
        c = _C._f(b.get("close") if b.get("close") is not None else b.get("c"))
        if o is None or h is None or l is None or c is None or l <= 0 or h < l or c <= 0:
            continue
        v = _C._f(b.get("volume") if b.get("volume") is not None else b.get("v")) or 0.0
        a = _C._f(b.get("amount") if b.get("amount") is not None else b.get("a")) or 0.0
        out.append({"raw_idx": idx, "i": len(out), "t": str(b.get("t8") or b.get("date") or b.get("t") or idx), "o": o, "h": h, "l": l, "c": c, "v": max(0.0, v), "a": max(0.0, a)})
    return out


def _fit_log_channel(log_c: Sequence[float], log_h: Sequence[float], log_l: Sequence[float], start: int, end_excl: int) -> Optional[Dict[str, float]]:
    m = end_excl - start
    if m < 20:
        return None
    xm, ym = (m - 1) * 0.5, sum(log_c[start:end_excl]) / m
    sxx = sxy = syy = 0.0
    for j in range(m):
        dx, dy = j - xm, log_c[start + j] - ym
        sxx += dx * dx
        sxy += dx * dy
        syy += dy * dy
    if sxx <= 1e-9:
        return None
    slp = sxy / sxx
    r2 = max(0.0, min(1.0, (sxy * sxy) / (sxx * syy))) if syy > 1e-10 else 0.0
    res_c = [log_c[start + j] - (ym + slp * (j - xm)) for j in range(m)]
    res_hi = sorted(log_h[start + j] - (ym + slp * (j - xm)) for j in range(m))
    res_lo = sorted(log_l[start + j] - (ym + slp * (j - xm)) for j in range(m))
    uo, do = _quantile_sorted(res_hi, 0.88), _quantile_sorted(res_lo, 0.12)
    cnt_in = sum(1 for rc in res_c if (do - 0.008) <= rc <= (uo + 0.008)) / float(m)
    lp = ym + slp * (m - xm)
    return {"ym": ym, "xm": xm, "slope": slp, "r2": r2, "contain": cnt_in, "up_off": uo, "dn_off": do, "mid_proj": math.exp(lp), "up_proj": math.exp(lp + uo), "dn_proj": math.exp(lp + do), "width_pct": math.exp(uo) - math.exp(do), "drift": slp * m}


def analyze_skeleton_bars(raw_bars: Sequence[Dict[str, Any]], *, code: str = "", period: str = "d", mode: str = "auto", lookback: int = 60, is_etf: Optional[bool] = None) -> Dict[str, Any]:
    raw_len = len(raw_bars or ())
    bars = _norm_bars(raw_bars)
    n = len(bars)
    etf = _is_etf_code(code) if is_etf is None else bool(is_etf)
    dec, tick = (3, 0.001) if etf else (2, 0.01)
    lb = max(30, min(120, int(lookback or 60)))
    norm_mode = mode if mode in ("auto", "ma_only", "box_channel") else "auto"
    if n < MIN_VALID_BARS:
        return {
            "available": False, "code": str(code or "").strip().upper(), "period": period, "mode": norm_mode,
            "regime": "INSUFFICIENT", "regimeCn": REGIME_CN["INSUFFICIENT"], "family": "NONE", "familyCn": FAMILY_CN["NONE"],
            "winnerKey": "none", "winnerLabel": "样本不足", "score": 0.0, "confidence": "none", "direction": "neutral",
            "dynamicLine": [None] * raw_len, "segments": [], "tactical": None, "envelope": None, "anchors": [], "levels": None, "candidates": [],
            "stats": {"validBars": n, "winCount": 0, "er30": 0.0, "atrPct": 0.0, "switchCount60": 0, "overextended": False, "biasPct": 0.0},
            "verdict": f"当前有效 K 线仅 {n} 根（需 ≥{MIN_VALID_BARS} 根），暂不强行拟合操盘骨架。",
        }

    cs, hs, ls = [b["c"] for b in bars], [b["h"] for b in bars], [b["l"] for b in bars]
    log_c, log_h, log_l = [math.log(x) for x in cs], [math.log(x) for x in hs], [math.log(x) for x in ls]
    lim_pct = _limit_pct_of(code)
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
    boll_up, boll_dn = [None] * n, [None] * n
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
    ma_events: Dict[str, List[Tuple[int, int, str, float, float]]] = {}
    cross_pref: Dict[str, List[int]] = {}
    above_pref: Dict[str, List[int]] = {}
    dist_pref: Dict[str, List[float]] = {}
    cand_meta = {k: (lbl, fam, per) for k, lbl, fam, per in MA_CANDIDATES}

    for key, _lbl, _fam, per in MA_CANDIDATES:
        ln = smap[key]
        cp, ap, dp = [0] * (n + 1), [0] * (n + 1), [0.0] * (n + 1)
        for i in range(n):
            lv = ln[i]
            flp = i > 0 and lv is not None and ln[i - 1] is not None and ((cs[i] - lv) * (cs[i - 1] - float(ln[i - 1])) < 0)  # type: ignore[arg-type]
            cp[i + 1] = cp[i] + (1 if flp else 0)
            ap[i + 1] = ap[i] + (1 if (lv is not None and cs[i] >= lv) else 0)
            dp[i + 1] = dp[i] + (abs(cs[i] - lv) / atr[i] if lv is not None else 0.0)
        cross_pref[key], above_pref[key], dist_pref[key] = cp, ap, dp
        evs: List[Tuple[int, int, str, float, float]] = []
        last_u = -99
        for u in range(max(1, min(per - 1, 96)), n - K):
            if u - last_u < TOUCH_COOLDOWN or locked[u] or ln[u] is None or ln[u - 1] is None or ln[u + K] is None:
                continue
            au, lu_v, lp_v = atr[u], float(ln[u]), float(ln[u - 1])  # type: ignore[arg-type]
            tol = 0.42 * au
            if cs[u - 1] >= lp_v - 0.15 * au and ls[u] <= lu_v + tol:
                md = min(cs[j] - float(ln[j]) for j in range(u, u + K + 1) if ln[j] is not None)
                rb = max(hs[j] - min(ls[u], lu_v) for j in range(u + 1, u + K + 1))
                hd = cs[u + K] >= float(ln[u + K]) - 0.15 * au  # type: ignore[arg-type]
                evs.append((u, 1 if (md >= -0.85 * au and hd and rb >= 0.80 * au) else (-1 if (md < -0.85 * au or cs[u + K] < float(ln[u + K]) - 0.45 * au) else 0), "sup", ls[u], lu_v))  # type: ignore[arg-type]
                last_u = u
            elif cs[u - 1] <= lp_v + 0.15 * au and hs[u] >= lu_v - tol:
                md = max(cs[j] - float(ln[j]) for j in range(u, u + K + 1) if ln[j] is not None)
                dr = max(max(hs[u], lu_v) - ls[j] for j in range(u + 1, u + K + 1))
                hd = cs[u + K] <= float(ln[u + K]) + 0.15 * au  # type: ignore[arg-type]
                evs.append((u, 1 if (md <= 0.85 * au and hd and dr >= 0.80 * au) else (-1 if (md > 0.85 * au or cs[u + K] > float(ln[u + K]) + 0.45 * au) else 0), "res", hs[u], lu_v))  # type: ignore[arg-type]
                last_u = u
        ma_events[key] = evs

    boll_evs, box_evs, chan_evs = [], [], []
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
                dp, bk = max(hs[u] - ls[j] for j in range(u + 1, u + K + 1)), max(cs[j] - float(boll_up[j]) for j in range(u + 1, u + K + 1))  # type: ignore[arg-type]
                boll_evs.append((u, 1 if (dp >= 0.85 * au and bk <= 0.65 * au) else (-1 if bk > 0.75 * au else 0), "res", hs[u], bu_v))
                l_bu = u
        cb = causal_box[u]
        if u - l_bx >= TOUCH_COOLDOWN and cb is not None:
            b_hi, _, b_lo = cb
            if ls[u] <= b_lo + 0.38 * au:
                rb, bk = max(hs[j] - ls[u] for j in range(u + 1, u + K + 1)), min(cs[j] - b_lo for j in range(u + 1, u + K + 1))
                box_evs.append((u, 1 if (rb >= 0.80 * au and bk >= -0.65 * au) else (-1 if bk < -0.80 * au else 0), "sup", ls[u], b_lo))
                l_bx = u
            elif hs[u] >= b_hi - 0.38 * au:
                dp, bk = max(hs[u] - ls[j] for j in range(u + 1, u + K + 1)), max(cs[j] - b_hi for j in range(u + 1, u + K + 1))
                box_evs.append((u, 1 if (dp >= 0.80 * au and bk <= 0.65 * au) else (-1 if bk > 0.80 * au else 0), "res", hs[u], b_hi))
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
                dp = max((causal_chan[j]["up_proj"] if causal_chan[j] is not None else cu_v) - ls[j] for j in range(u + 1, u + K + 1))  # type: ignore[index]
                bk = max(cs[j] - (causal_chan[j]["up_proj"] if causal_chan[j] is not None else cu_v) for j in range(u + 1, u + K + 1))  # type: ignore[index]
                chan_evs.append((u, 1 if (dp >= 0.80 * au and bk <= 0.75 * au) else (-1 if bk > 0.90 * au else 0), "res", hs[u], cu_v))
                l_ch = u

    def eval_bar(t: int) -> Tuple[str, str, str, str, float, Dict[str, float], List[Dict[str, Any]], float]:
        W, ern = min(lb, t), min(30, t)
        w0 = t - W
        ps = path_pref[t + 1] - path_pref[t - ern + 1]
        er30 = abs(cs[t] - cs[t - ern]) / max(1e-6, ps) if ps > 0 else 0.0
        ranked: List[Dict[str, Any]] = []
        sc_map: Dict[str, float] = {}

        if norm_mode != "box_channel":
            ma_rows: List[Dict[str, Any]] = []
            sw = min(25, W)
            for key, lbl, fam, _per in MA_CANDIDATES:
                lv = smap[key][t]
                if lv is None or lv <= 0 or smap[key][t - sw] is None:
                    continue
                evs = [e for e in ma_events[key] if w0 <= e[0] <= t - K]
                tot, wins, fails = len(evs), sum(1 for e in evs if e[1] == 1), sum(1 for e in evs if e[1] == -1)
                whip = (cross_pref[key][t + 1] - cross_pref[key][w0 + 1]) / max(1, W)
                coh = abs((above_pref[key][t + 1] - above_pref[key][t - sw + 1]) / max(1, sw) - 0.5) * 2.0
                mean_da = (dist_pref[key][t + 1] - dist_pref[key][t - sw + 1]) / max(1, sw)
                dist_atr = abs(cs[t] - lv) / atr[t]
                has_proof = wins >= 2 or (wins >= 1 and er30 >= 0.34 and mean_da <= 2.1)
                proof_pen = 0.0 if has_proof else (14.0 if wins == 1 else 26.0)
                shrunk = (wins + 1.6 * 0.35) / (tot + 1.6)
                sc = max(0.0, min(99.0, shrunk * 54.0 + min(1.0, wins / 2.6) * 20.0 + coh * 18.0 + min(7.0, er30 * 16.0) - max(0.0, (dist_atr - 3.0) * 3.5) - max(0.0, (mean_da - 2.6) * 3.0) - max(0.0, (whip - 0.075) * 135.0) - fails * 5.0 - proof_pen))
                ma_rows.append({"key": key, "label": lbl, "family": fam, "familyCn": FAMILY_CN[fam], "regime": "TREND_MA", "score": _round_n(sc, 1), "rawScore": sc, "wins": wins, "tests": tot, "winRatePct": _round_n((wins / tot) * 100.0, 1) if tot else 0.0, "whipRatePct": _round_n(whip * 100.0, 1), "price": _round_n(lv, dec), "distPct": _round_n(((cs[t] - lv) / lv) * 100.0, 2)})
                sc_map[key] = sc
            ma_rows.sort(key=lambda r: -r["rawScore"])
            if len(ma_rows) >= 2:
                top_k = ma_rows[0]["key"]
                for fk, mk, margin in COLINEAR_PAIRS:
                    if top_k == fk:
                        alt = next((r for r in ma_rows if r["key"] == mk), None)
                        if alt is not None and (ma_rows[0]["rawScore"] - alt["rawScore"]) < margin:
                            ma_rows.remove(alt)
                            ma_rows.insert(0, alt)
                        break
            ranked.extend(ma_rows)

        if norm_mode != "ma_only":
            cb_now = causal_box[t]
            if cb_now is not None and t >= 26:
                b_hi, b_mid, b_lo = cb_now
                nb = min(BOX_WIN, t)
                amp, aatr = (b_hi - b_lo) / max(1e-6, b_mid), (b_hi - b_lo) / atr[t]
                bevs = [e for e in box_evs if max(0, t - nb) <= e[0] <= t - K]
                btot, bwins, bfails = len(bevs), sum(1 for e in bevs if e[1] == 1), sum(1 for e in bevs if e[1] == -1)
                sw_cnt, rw_cnt = sum(1 for e in bevs if e[1] == 1 and e[2] == "sup"), sum(1 for e in bevs if e[1] == 1 and e[2] == "res")
                contain = sum(1 for k in range(t - nb, t + 1) if (b_lo - 0.35 * atr[k]) <= cs[k] <= (b_hi + 0.35 * atr[k])) / (nb + 1.0)
                dr = abs(cs[t] - cs[t - nb]) / max(1e-6, b_hi - b_lo)
                box_sc = max(0.0, min(98.0, ((bwins + 1.6 * 0.35) / (btot + 1.6)) * 42.0 + contain * 26.0 + min(20.0, (sw_cnt + rw_cnt) * 5.2) + max(0.0, (0.30 - er30) * 40.0) - max(0.0, (dr - 0.55) * 26.0) - bfails * 5.0)) if (0.045 <= amp <= 0.34 and 2.1 <= aatr <= 9.5 and sw_cnt >= 1 and rw_cnt >= 1 and er30 <= 0.30) else 0.0
                sc_map["box"] = box_sc
                if box_sc > 0:
                    ranked.append({"key": "box", "label": "水平箱体", "family": "BOX", "familyCn": FAMILY_CN["BOX"], "regime": "BOX_RANGE", "score": _round_n(box_sc, 1), "rawScore": box_sc, "wins": bwins, "tests": btot, "winRatePct": _round_n((bwins / btot) * 100.0, 1) if btot else 0.0, "whipRatePct": 0.0, "price": _round_n(b_mid, dec), "distPct": _round_n(((cs[t] - b_mid) / b_mid) * 100.0, 2)})

            cc_now = causal_chan[t]
            if cc_now is not None and t >= 28:
                nc = min(CHAN_WIN, t)
                cevs = [e for e in chan_evs if max(0, t - nc) <= e[0] <= t - K]
                ctot, cwins, cfails = len(cevs), sum(1 for e in cevs if e[1] == 1), sum(1 for e in cevs if e[1] == -1)
                c_sw, c_rw = sum(1 for e in cevs if e[1] == 1 and e[2] == "sup"), sum(1 for e in cevs if e[1] == 1 and e[2] == "res")
                mflips = chan_cross[t + 1] - chan_cross[t - nc + 1]
                cwa = (cs[t] * cc_now["width_pct"]) / atr[t]
                ch_sc = max(0.0, min(98.0, ((cwins + 1.6 * 0.35) / (ctot + 1.6)) * 42.0 + cc_now["contain"] * 24.0 + min(10.0, cc_now["r2"] * 16.0) + min(20.0, (c_sw + c_rw) * 5.4) + min(10.0, mflips * 2.0) - cfails * 5.0)) if (abs(cc_now["drift"]) >= 0.055 and cc_now["r2"] >= 0.38 and cc_now["contain"] >= 0.78 and 1.8 <= cwa <= 8.0 and c_sw >= 1 and c_rw >= 1 and mflips >= 2) else 0.0
                sc_map["channel"] = ch_sc
                if ch_sc > 0:
                    mp = cc_now["mid_proj"]
                    ranked.append({"key": "channel", "label": "上升通道" if cc_now["slope"] >= 0 else "下降通道", "family": "CHANNEL", "familyCn": FAMILY_CN["CHANNEL"], "regime": "SLOPE_CHANNEL", "score": _round_n(ch_sc, 1), "rawScore": ch_sc, "wins": cwins, "tests": ctot, "winRatePct": _round_n((cwins / ctot) * 100.0, 1) if ctot else 0.0, "whipRatePct": _round_n((mflips / max(1, nc)) * 100.0, 1), "price": _round_n(mp, dec), "distPct": _round_n(((cs[t] - mp) / mp) * 100.0, 2)})

            if boll_up[t] is not None and m20[t] is not None:
                blevs = [e for e in boll_evs if w0 <= e[0] <= t - K]
                bltot, blwins, blfails = len(blevs), sum(1 for e in blevs if e[1] == 1), sum(1 for e in blevs if e[1] == -1)
                bsup, bres = sum(1 for e in blevs if e[1] == 1 and e[2] == "sup"), sum(1 for e in blevs if e[1] == 1 and e[2] == "res")
                m20_whip = (cross_pref["ma20"][t + 1] - cross_pref["ma20"][w0 + 1]) / max(1, W)
                bl_sc = max(0.0, min(97.0, ((blwins + 1.6 * 0.35) / (bltot + 1.6)) * 50.0 + min(1.0, blwins / 3.2) * 18.0 + min(8.0, m20_whip * 45.0) - blfails * 5.0)) if (bltot >= 3 and bsup >= 1 and bres >= 1 and er30 <= 0.34) else 0.0
                sc_map["boll20"] = bl_sc
                if bl_sc > 0:
                    mv = float(m20[t])  # type: ignore[arg-type]
                    ranked.append({"key": "boll20", "label": "BOLL布林带", "family": "BOLL", "familyCn": FAMILY_CN["BOLL"], "regime": "BOLL_BAND", "score": _round_n(bl_sc, 1), "rawScore": bl_sc, "wins": blwins, "tests": bltot, "winRatePct": _round_n((blwins / bltot) * 100.0, 1), "whipRatePct": _round_n(m20_whip * 100.0, 1), "price": _round_n(mv, dec), "distPct": _round_n(((cs[t] - mv) / mv) * 100.0, 2)})

        ranked.sort(key=lambda r: -r["rawScore"])
        if not ranked or ranked[0]["rawScore"] < NOISY_FLOOR:
            return ("NOISY", "noisy", "杂波散乱", "NONE", ranked[0]["rawScore"] if ranked else 0.0, sc_map, ranked, er30)
        top = ranked[0]
        return (top["regime"], top["key"], top["label"], top["family"], top["rawScore"], sc_map, ranked, er30)

    def line_val_at(key: str, idx: int) -> Optional[float]:
        if key in smap:
            return smap[key][idx]
        if key == "boll20":
            return m20[idx]
        if key == "box":
            return causal_box[idx][1] if causal_box[idx] is not None else None
        return causal_chan[idx]["mid_proj"] if (key == "channel" and causal_chan[idx] is not None) else None

    walk_start = MIN_VALID_BARS - 1
    cur_reg, cur_key, cur_lbl, cur_fam, cur_sc, _, last_ranked, last_er = eval_bar(walk_start)
    streak_key, streak_cnt, switches_60 = "", 0, 0
    sw_cut = max(walk_start + 1, n - 60)
    bar_winner: List[Tuple[str, str, str, str]] = [("NOISY", "noisy", "杂波散乱", "NONE")] * n
    bar_winner[walk_start] = (cur_reg, cur_key, cur_lbl, cur_fam)

    for t in range(walk_start + 1, n):
        reg, key, lbl, fam, sc, sc_map, ranked, er_now = eval_bar(t)
        last_ranked, last_er = ranked, er_now
        inc_now = sc_map.get(cur_key, 0.0) if cur_key != "noisy" else (NOISY_FLOOR - 1.0)
        hard_brk = False
        if cur_key in smap and t >= 2:
            lt, l1, l2 = smap[cur_key][t], smap[cur_key][t - 1], smap[cur_key][t - 2]
            if lt is not None and l1 is not None and l2 is not None:
                dt, d1, d2 = cs[t] - lt, cs[t - 1] - l1, cs[t - 2] - l2
                i4 = max(0, t - 4)
                l4 = smap[cur_key][i4] if smap[cur_key][i4] is not None else lt
                hard_brk = (abs(dt) > 1.85 * atr[t] and (dt * d1 < 0 or dt * d2 < 0)) or (abs(dt) > 1.15 * atr[t] and abs(d1) > 1.05 * atr[t - 1] and dt * d1 > 0 and dt * (cs[i4] - l4) < 0)
        elif cur_key == "box" and causal_box[t] is not None:
            b_hi, _, b_lo = causal_box[t]  # type: ignore[misc]
            hard_brk = cs[t] > b_hi + 1.15 * atr[t] or cs[t] < b_lo - 1.15 * atr[t]

        noisy_fade = cur_key != "noisy" and inc_now < NOISY_FLOOR - 4.5 and reg == "NOISY"
        if key == cur_key:
            cur_reg, cur_lbl, cur_fam, cur_sc, streak_key, streak_cnt = reg, lbl, fam, sc, "", 0
        elif hard_brk or noisy_fade or (sc >= inc_now + HYST_MARGIN) or (cur_key == "noisy" and sc >= NOISY_FLOOR + 3.0):
            streak_key, streak_cnt = (key, streak_cnt + 1) if streak_key == key else (key, 1)
            need_n = 1 if hard_brk else (3 if noisy_fade else HYST_STREAK)
            if streak_cnt >= need_n:
                cur_reg, cur_key, cur_lbl, cur_fam, cur_sc = reg, key, lbl, fam, sc
                streak_key, streak_cnt = "", 0
                if t >= sw_cut:
                    switches_60 += 1
        else:
            cur_sc, streak_key, streak_cnt = inc_now, "", 0
        bar_winner[t] = (cur_reg, cur_key, cur_lbl, cur_fam)

    def map_raw(arr: Sequence[Optional[float]]) -> List[Optional[float]]:
        out_a: List[Optional[float]] = [None] * raw_len
        for idx_i in range(n):
            out_a[bars[idx_i]["raw_idx"]] = arr[idx_i]
        return out_a

    dyn_norm: List[Optional[float]] = [None] * n
    segments: List[Dict[str, Any]] = []
    seg_s, seg_m = -1, None

    def flush_seg(s0: int, s1: int, meta: Tuple[str, str, str, str]) -> None:
        rg, ky, lbt, fm = meta
        if ky == "noisy" or s1 < s0:
            return
        vals: List[Optional[float]] = [None] * n
        lo_k = max(walk_start, s0 - 1) if segments else s0
        for k in range(lo_k, s1 + 1):
            v = line_val_at(ky, k) if k >= s0 else dyn_norm[k]
            vals[k] = _round_n(v, dec) if v is not None else None
        ve, vb = line_val_at(ky, s1), line_val_at(ky, s0)
        sd = "neutral" if rg in ("BOX_RANGE", "NOISY") else ("bull" if (ve is not None and cs[s1] >= ve and (vb is None or ve >= vb * 0.997)) else ("bear" if (ve is not None and cs[s1] < ve) else "bull"))
        segments.append({"from": bars[s0]["raw_idx"], "to": bars[s1]["raw_idx"], "regime": rg, "key": ky, "label": lbt, "family": fm, "dir": sd, "values": map_raw(vals)})

    for i in range(walk_start, n):
        meta = bar_winner[i]
        v = line_val_at(meta[1], i)
        dyn_norm[i] = _round_n(v, dec) if v is not None else None
        if seg_m is None:
            seg_s, seg_m = i, meta
        elif meta[1] != seg_m[1]:
            flush_seg(seg_s, i - 1, seg_m)
            seg_s, seg_m = i, meta
    if seg_m is not None and seg_s >= 0:
        flush_seg(seg_s, n - 1, seg_m)

    last_i, last_c, last_atr = n - 1, cs[n - 1], atr[n - 1]
    prim_val = line_val_at(cur_key, last_i)
    direction = "neutral"
    if cur_reg == "SLOPE_CHANNEL" and causal_chan[last_i] is not None:
        direction = "bull" if causal_chan[last_i]["slope"] >= 0 else "bear"  # type: ignore[index]
    elif cur_reg in ("TREND_MA", "BOLL_BAND") and prim_val is not None:
        pv3 = line_val_at(cur_key, max(0, last_i - 3))
        direction = "bull" if (last_c >= prim_val and (pv3 is None or prim_val >= pv3 * 0.998)) else ("bear" if last_c < prim_val else "neutral")

    envelope: Optional[Dict[str, Any]] = None
    if cur_reg == "BOX_RANGE":
        b0 = max(0, n - BOX_WIN)
        b_hi, b_lo = _quantile_sorted(sorted(hs[b0:n]), 0.90), _quantile_sorted(sorted(ls[b0:n]), 0.10)
        b_mid = 0.5 * (b_hi + b_lo)
        envelope = {"kind": "box", "startIdx": bars[b0]["raw_idx"], "endIdx": bars[last_i]["raw_idx"], "upper": map_raw([_round_n(b_hi, dec) if k >= b0 else None for k in range(n)]), "mid": map_raw([_round_n(b_mid, dec) if k >= b0 else None for k in range(n)]), "lower": map_raw([_round_n(b_lo, dec) if k >= b0 else None for k in range(n)]), "upperPrice": _round_n(b_hi, dec), "midPrice": _round_n(b_mid, dec), "lowerPrice": _round_n(b_lo, dec), "widthPct": _round_n(((b_hi - b_lo) / max(1e-6, b_mid)) * 100.0, 2), "slopePctPerBar": 0.0, "r2": 0.0}
    elif cur_reg == "SLOPE_CHANNEL":
        c0 = max(0, n - CHAN_WIN)
        fit = _fit_log_channel(log_c, log_h, log_l, c0, n)
        if fit is not None:
            up_a, md_a, dn_a = [None] * n, [None] * n, [None] * n
            for j in range(n - c0):
                ly = fit["ym"] + fit["slope"] * (j - fit["xm"])
                md_a[c0 + j], up_a[c0 + j], dn_a[c0 + j] = _round_n(math.exp(ly), dec), _round_n(math.exp(ly + fit["up_off"]), dec), _round_n(math.exp(ly + fit["dn_off"]), dec)
            envelope = {"kind": "channel", "startIdx": bars[c0]["raw_idx"], "endIdx": bars[last_i]["raw_idx"], "upper": map_raw(up_a), "mid": map_raw(md_a), "lower": map_raw(dn_a), "upperPrice": up_a[last_i], "midPrice": md_a[last_i], "lowerPrice": dn_a[last_i], "widthPct": _round_n(fit["width_pct"] * 100.0, 2), "slopePctPerBar": _round_n(fit["slope"] * 100.0, 3), "r2": _round_n(fit["r2"], 3)}
    elif cur_reg == "BOLL_BAND" and boll_up[last_i] is not None and m20[last_i] is not None:
        b0 = max(19, n - lb)
        bu_l, md_l, bd_l = float(boll_up[last_i]), float(m20[last_i]), float(boll_dn[last_i])  # type: ignore[arg-type]
        envelope = {"kind": "boll", "startIdx": bars[b0]["raw_idx"], "endIdx": bars[last_i]["raw_idx"], "upper": map_raw([_round_n(float(boll_up[k]), dec) if (k >= b0 and boll_up[k] is not None) else None for k in range(n)]), "mid": map_raw([_round_n(float(m20[k]), dec) if (k >= b0 and m20[k] is not None) else None for k in range(n)]), "lower": map_raw([_round_n(float(boll_dn[k]), dec) if (k >= b0 and boll_dn[k] is not None) else None for k in range(n)]), "upperPrice": _round_n(bu_l, dec), "midPrice": _round_n(md_l, dec), "lowerPrice": _round_n(bd_l, dec), "widthPct": _round_n(((bu_l - bd_l) / max(1e-6, md_l)) * 100.0, 2), "slopePctPerBar": 0.0, "r2": 0.0}

    ev_pool = ma_events.get(cur_key, []) if cur_key in ma_events else (box_evs if cur_key == "box" else (chan_evs if cur_key == "channel" else (boll_evs if cur_key == "boll20" else [])))
    win_evs = [e for e in ev_pool if max(0, last_i - lb) <= e[0] <= last_i - K and e[1] == 1]
    win_total = len(win_evs)
    anchors = [{"i": bars[u]["raw_idx"], "t": bars[u]["t"], "kind": side, "price": _round_n(tp, dec), "linePrice": _round_n(lp, dec), "ord": idx + 1} for idx, (u, _oc, side, tp, lp) in enumerate(win_evs[-6:])]

    bias_pct = ((last_c - prim_val) / prim_val) * 100.0 if (prim_val and prim_val > 0) else 0.0
    eff_per_of = lambda k_id: 18 if k_id == "sys_white" else cand_meta.get(k_id, ("", "", 0))[2]
    cur_eff_per = eff_per_of(cur_key)
    overext = bool(cur_reg == "TREND_MA" and prim_val is not None and cur_eff_per >= 10 and abs(last_c - prim_val) > max(2.6 * last_atr, 0.11 * prim_val))
    tactical: Optional[Dict[str, Any]] = None
    if overext and prim_val is not None:
        fc = next((r for r in last_ranked if r["key"] in FAST_TRAIL_KEYS and eff_per_of(r["key"]) < cur_eff_per and smap[r["key"]][last_i] is not None and ((last_c > prim_val and prim_val < float(smap[r["key"]][last_i]) <= last_c * 1.02) or (last_c < prim_val and last_c * 0.98 <= float(smap[r["key"]][last_i]) < prim_val))), None)  # type: ignore[arg-type]
        if fc is not None:
            fv = float(smap[fc["key"]][last_i])  # type: ignore[arg-type]
            ts0 = max(0, n - 30)
            tactical = {"key": fc["key"], "label": fc["label"], "price": _round_n(fv, dec), "distPct": _round_n(((last_c - fv) / fv) * 100.0, 2), "values": map_raw([_round_n(float(smap[fc["key"]][k]), dec) if (k >= ts0 and smap[fc["key"]][k] is not None) else None for k in range(n)])}  # type: ignore[arg-type]

    levels: Optional[Dict[str, Any]] = None
    if cur_reg in ("BOX_RANGE", "SLOPE_CHANNEL", "BOLL_BAND") and envelope is not None:
        up_p, md_p, dn_p = envelope["upperPrice"], envelope["midPrice"], envelope["lowerPrice"]
        def_p = _round_n((dn_p - 0.55 * last_atr) if direction != "bear" else (up_p + 0.55 * last_atr), dec)
        tu = "箱顶" if cur_reg == "BOX_RANGE" else ("通道上轨" if cur_reg == "SLOPE_CHANNEL" else "布林上轨")
        td = "箱底" if cur_reg == "BOX_RANGE" else ("通道下轨" if cur_reg == "SLOPE_CHANNEL" else "布林下轨")
        levels = {"primaryPrice": md_p, "primaryLabel": cur_lbl, "distPct": _round_n(((last_c - md_p) / md_p) * 100.0, 2) if md_p else 0.0, "upperPrice": up_p, "upperLabel": tu, "lowerPrice": dn_p, "lowerLabel": td, "defensePrice": def_p, "defenseLabel": "破轨防守" if direction != "bear" else "反抽止损"}
    elif cur_reg == "TREND_MA" and prim_val is not None:
        pv = _round_n(prim_val, dec)
        is_sup = last_c >= prim_val
        def_p = _round_n((prim_val - 0.85 * last_atr) if is_sup else (prim_val + 0.85 * last_atr), dec)
        levels = {"primaryPrice": pv, "primaryLabel": cur_lbl, "distPct": _round_n(bias_pct, 2), "upperPrice": tactical["price"] if (not is_sup and tactical) else (None if is_sup else pv), "upperLabel": "" if is_sup else f"{cur_lbl}压制", "lowerPrice": pv if is_sup else None, "lowerLabel": f"{cur_lbl}支撑" if is_sup else "", "defensePrice": def_p, "defenseLabel": "破线防守" if is_sup else "突破反转"}

    f_sc = _round_n(cur_sc, 1) if cur_reg != "NOISY" else _round_n(last_ranked[0]["rawScore"] if last_ranked else 0.0, 1)
    f_sc_int = int(_round_n(f_sc, 0))
    conf = "none" if cur_reg == "NOISY" else ("high" if f_sc >= 68.0 else ("medium" if f_sc >= 56.0 else "low"))
    top_cands = [{k: v for k, v in r.items() if k != "rawScore"} for r in last_ranked[:5]]

    if cur_reg == "NOISY":
        verdict = f"近期均线穿轴频繁或无有效回踩应验（最高契合 {f_sc_int}/100），属股性散乱期，宜少动等结构收敛。"
    elif cur_reg == "BOX_RANGE" and envelope is not None:
        verdict = f"识别为水平箱体骨性（契合 {f_sc_int}/100，箱宽 {envelope['widthPct']:.1f}%）：箱底 {envelope['lowerPrice']} 低吸、箱顶 {envelope['upperPrice']} 防受阻，禁按单均线追涨杀跌。"
    elif cur_reg == "SLOPE_CHANNEL" and envelope is not None:
        verdict = f"沿{cur_lbl}平行往返（契合 {f_sc_int}/100，R²={envelope['r2']:.2f}）：上轨 {envelope['upperPrice']} 防回落，下轨 {envelope['lowerPrice']} 看承接。"
    elif cur_reg == "BOLL_BAND" and envelope is not None:
        verdict = f"受布林波动带主导（契合 {f_sc_int}/100，带宽 {envelope['widthPct']:.1f}%）：中轨 {envelope['midPrice']} 定强弱，上下轨（{envelope['upperPrice']}/{envelope['lowerPrice']}）看收放。"
    else:
        bias_s = f"{'+' if bias_pct >= 0 else ''}{_round_n(bias_pct, 1):.1f}%"
        act = f"现价偏离主线 {bias_s} 乖离偏热，短线改盯 {tactical['label']}({tactical['price']}) 护航勿追高" if (overext and tactical) else (
            f"现价依托 {cur_lbl}({levels['primaryPrice']}) 上方运行，回踩不破 {levels['defensePrice']} 按线上持有" if (levels and last_c >= (prim_val or 0))
            else f"现价受制于 {cur_lbl}({levels['primaryPrice'] if levels else '—'}) 下方，未突破 {levels['defensePrice'] if levels else '—'} 前防反抽受阻"
        )
        verdict = f"识别为「{FAMILY_CN.get(cur_fam, '')}·{cur_lbl}」操盘骨性（契合 {f_sc_int}/100，实证应验 {win_total} 次）：{act}。"

    return {
        "available": True, "code": str(code or "").strip().upper(), "period": period, "mode": norm_mode,
        "regime": cur_reg, "regimeCn": REGIME_CN.get(cur_reg, cur_reg),
        "family": cur_fam if cur_reg != "NOISY" else "NONE", "familyCn": FAMILY_CN.get(cur_fam if cur_reg != "NOISY" else "NONE", ""),
        "winnerKey": cur_key, "winnerLabel": cur_lbl if cur_reg != "NOISY" else "杂波散乱",
        "score": f_sc, "confidence": conf, "direction": direction,
        "dynamicLine": map_raw(dyn_norm), "segments": segments, "tactical": tactical, "envelope": envelope,
        "anchors": anchors, "levels": levels, "candidates": top_cands,
        "stats": {"validBars": n, "winCount": win_total, "er30": _round_n(last_er, 3), "atrPct": _round_n((last_atr / last_c) * 100.0, 2), "switchCount60": switches_60, "overextended": overext, "biasPct": _round_n(bias_pct, 2)},
        "verdict": verdict,
    }


def build_skeleton(ctx: Any, ts_code: str, *, period: str = "d", limit: int = 240, mode: str = "auto", lookback: int = 60, include_series: bool = False) -> Dict[str, Any]:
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
            raw_bars = [b for b in raw_bars if not (d8 := _C._d8(b.get("t") or b.get("date"))) or d8 <= cut_d8]

    res = analyze_skeleton_bars(raw_bars, code=canon_code, period=p, mode=norm_mode, lookback=lb)
    asof = _C._d8_dash(raw_bars[-1].get("t") or raw_bars[-1].get("date")) if raw_bars else ""
    out: Dict[str, Any] = {
        "ok": True, "code": canon_code, "asof": asof, "source": source, "sim_replay": sim_replay, "pit_safe": True,
        **{k: v for k, v in res.items() if include_series or k not in ("dynamicLine", "segments")},
    }
    if not include_series and out.get("envelope"):
        out["envelope"] = {k: v for k, v in out["envelope"].items() if k not in ("upper", "mid", "lower")}
    if not include_series and out.get("tactical"):
        out["tactical"] = {k: v for k, v in out["tactical"].items() if k != "values"}

    if raw_bars:
        _C._ttl_put(_SKEL_CACHE, _SKEL_CACHE_LOCK, _SKEL_CACHE_MAX, cache_key, ctx, q, out, _SKEL_TTL_POST_S if (_C._is_postclose(ctx) and not sim_replay) else _SKEL_TTL_LIVE_S)
    return out
