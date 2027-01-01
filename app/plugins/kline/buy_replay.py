# -*- coding: utf-8 -*-
"""K线 v2「历史买点复盘主图指标（B1 Episode 归并 + B2 升级收束 + 失败留痕）」Python 薄封装（真源复用 tools.selection_public_core）。"""
from __future__ import annotations

import math, re
from typing import Any, Dict, List, Optional, Sequence, Tuple
from tools import selection_public_core as _SPC

HORIZONS: Tuple[int, ...] = (5, 10, 20)


def _num(v: Any) -> float:
    if v is None or v == "" or isinstance(v, bool):
        return _SPC.NAN
    try:
        f = float(v)
        return f if math.isfinite(f) else _SPC.NAN
    except (TypeError, ValueError):
        return _SPC.NAN


def _d8(bar: Dict[str, Any]) -> str:
    return re.sub(r"\D", "", str(bar.get("t8") or bar.get("t") or bar.get("date") or ""))[:8]


def is_halted_bar(bar: Optional[Dict[str, Any]]) -> bool:
    return not isinstance(bar, dict) or not ((v := _num(bar.get("volume", bar.get("v", 0.0)))) == v and v > 0.0)


def limit_up_board_thr(code: str) -> float:
    c, digits = str(code or "").strip().upper(), re.sub(r"\D", "", str(code or ""))
    return 29.3 if (c.endswith(".BJ") or re.match(r"^(4|8|92)", digits)) else (19.3 if re.match(r"^(30|68)", digits) else 9.5)


def is_one_word_limit_up(next_bar: Optional[Dict[str, Any]], prev_close: float, code: str = "") -> bool:
    if not isinstance(next_bar, dict) or is_halted_bar(next_bar) or not (prev_close == prev_close and prev_close > 0.0):
        return False
    hi, lo, cl = _num(next_bar.get("high", next_bar.get("h"))), _num(next_bar.get("low", next_bar.get("l"))), _num(next_bar.get("close", next_bar.get("c")))
    return bool(hi == hi and lo == lo and cl == cl and abs(hi - lo) <= 1e-6 and ((cl - prev_close) / prev_close) * 100.0 >= limit_up_board_thr(code))


def extract_ohlcv(bars: Sequence[Dict[str, Any]]) -> Tuple[List[float], List[float], List[float], List[float], List[float]]:
    return ([_num(b.get("open", b.get("o"))) for b in bars], [_num(b.get("high", b.get("h"))) for b in bars], [_num(b.get("low", b.get("l"))) for b in bars], [_num(b.get("close", b.get("c"))) for b in bars], [_num(b.get("volume", b.get("v"))) for b in bars])


def calc_buy_signals(bars: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    if not bars:
        return {"B": {}, "b1": {"B1_Y": [], "B1_W": [], "B1_Q": [], "TOP_RES": []}, "b234": {"B2": [], "B3": [], "B4": []}}
    o, h, l, c, v = extract_ohlcv(bars)
    B = _SPC.base_vars(o, h, l, c, v)
    return {"B": B, "b1": _SPC.compute_b1(o, h, l, c, v, B, brick_series=_SPC.compute_brick_series(h, l, c)), "b234": _SPC.compute_b234(o, h, l, c, v, B)}


def build_buy_episodes(bars: Sequence[Dict[str, Any]], sigs: Optional[Dict[str, Any]] = None, *, max_watch_bars: int = 15, cooldown_bars: int = 2) -> Dict[str, List[Dict[str, Any]]]:
    if not (n := len(bars)):
        return {"episodes": [], "standaloneB2": []}
    sg = sigs if sigs is not None else calc_buy_signals(bars)
    _, _, l, c, _ = extract_ohlcv(bars)
    lt, b1_y, b1_w, b2 = sg["B"]["LT_T1"], sg["b1"]["B1_Y"], sg["b1"]["B1_W"], sg["b234"]["B2"]
    raw_b1 = [bool(b1_y[i] or b1_w[i]) for i in range(n)]
    episodes, standalone_b2, state, cool_until, ep = [], [], "IDLE", -1, None
    for t in range(n):
        halted = is_halted_bar(bars[t])
        if state == "COOLDOWN":
            if t > cool_until or not raw_b1[t]:
                state = "IDLE"
            else:
                continue
        if state == "WATCHING" and ep is not None:
            if not halted and b2[t]:
                ep.update(status="CONFIRMED_B2", outcome="confirmed_b2", startMarker="dot", b2Idx=t, b2Time=bars[t].get("time"), b2D8=_d8(bars[t]), endIdx=t, endBandIdx=t)
                state, cool_until, ep = ("COOLDOWN" if cooldown_bars > 0 else "IDLE"), t + cooldown_bars, None
            elif c[t] == c[t] and c[t] < ep["invalidPrice"] * 0.998:
                ep.update(status="FAILED", outcome="failed", startMarker="failed", failReason="breakdown", failIdx=t, failTime=bars[t].get("time"), failD8=_d8(bars[t]), endIdx=t, endBandIdx=t)
                state, cool_until, ep = ("COOLDOWN" if cooldown_bars > 0 else "IDLE"), t + cooldown_bars, None
            elif ep["startClose"] > 0 and c[t] == c[t] and c[t] >= ep["startClose"] * 1.10:
                ep.update(status="ESCAPED", outcome="escaped", escapeIdx=t, endIdx=t, endBandIdx=t)
                state, ep = "IDLE", None
            elif t - ep["startIdx"] >= max_watch_bars:
                ep.update(status="FAILED", outcome="failed", startMarker="failed", failReason="timeout", failIdx=t, failTime=bars[t].get("time"), failD8=_d8(bars[t]), endIdx=t, endBandIdx=t)
                state, cool_until, ep = ("COOLDOWN" if cooldown_bars > 0 else "IDLE"), t + cooldown_bars, None
            else:
                if c[t] == c[t] and c[t] > ep["peakClose"]:
                    ep["peakClose"] = c[t]
                ep["endBandIdx"] = t
                if not halted and raw_b1[t]:
                    ep["rawDays"].append(t)
                    ep.update(lastB1Idx=t, hasY=bool(ep["hasY"] or b1_y[t]), hasW=bool(ep["hasW"] or b1_w[t]))
            continue
        if state == "IDLE" and not halted:
            if raw_b1[t]:
                inv = min(l[t], lt[t] * 0.95) if (lt[t] == lt[t] and l[t] == l[t]) else l[t]
                ep = {"id": len(episodes) + 1, "startIdx": t, "startTime": bars[t].get("time"), "startD8": _d8(bars[t]), "firstKind": "Y" if b1_y[t] else "W", "hasY": bool(b1_y[t]), "hasW": bool(b1_w[t]), "rawDays": [t], "lastB1Idx": t, "endBandIdx": t, "invalidPrice": inv, "startClose": c[t], "peakClose": c[t], "status": "OPEN", "outcome": "open", "startMarker": "b1_first", "b2Idx": None, "b2Time": None, "b2D8": "", "failIdx": None, "failTime": None, "failD8": "", "failReason": None, "escapeIdx": None, "endIdx": None}
                episodes.append(ep)
                state = "WATCHING"
            elif b2[t]:
                standalone_b2.append({"origin": "standalone", "b2Idx": t, "time": bars[t].get("time"), "d8": _d8(bars[t]), "close": c[t]})
    return {"episodes": episodes, "standaloneB2": standalone_b2}


def _eval_anchor_forward(bars: Sequence[Dict[str, Any]], idx: int, code: str) -> Tuple[Dict[int, Optional[float]], Dict[int, bool], bool]:
    n, base_c = len(bars), (_num(bars[idx].get("close", bars[idx].get("c"))) if 0 <= idx < len(bars) else _SPC.NAN)
    blocked, fwd, halted_ex = bool(idx + 1 < n and is_one_word_limit_up(bars[idx + 1], base_c, code)), {}, {}
    for h in HORIZONS:
        if idx + h >= n:
            fwd[h], halted_ex[h] = None, False
        elif any(is_halted_bar(bars[k]) for k in range(idx, idx + h + 1)):
            fwd[h], halted_ex[h] = None, True
        else:
            ec = _num(bars[idx + h].get("close", bars[idx + h].get("c")))
            fwd[h], halted_ex[h] = (((ec - base_c) / base_c) * 100.0 if (base_c == base_c and base_c > 0 and ec == ec) else None), False
    return fwd, halted_ex, blocked


def summarize_episodes(episodes: Sequence[Dict[str, Any]], bars: Sequence[Dict[str, Any]], *, code: str = "", horizon: int = 10, adj: str = "front", standalone_b2: Sequence[Dict[str, Any]] = ()) -> Dict[str, Any]:
    hz = horizon if horizon in HORIZONS else 10
    for ep in episodes:
        ep["forward"], ep["haltedExcluded"], ep["limitUpBlocked"] = _eval_anchor_forward(bars, ep["startIdx"], code)
        if ep.get("b2Idx") is not None:
            ep["b2Forward"], ep["b2HaltedExcluded"], ep["b2LimitUpBlocked"] = _eval_anchor_forward(bars, ep["b2Idx"], code)
    for sb in standalone_b2:
        sb["forward"], sb["haltedExcluded"], sb["limitUpBlocked"] = _eval_anchor_forward(bars, sb["b2Idx"], code)
    mk = lambda arr: {"count": len(arr), "wins": sum(1 for r in arr if r > 0), "winRate": (sum(1 for r in arr if r > 0) / len(arr) * 100.0) if arr else None, "meanRet": (sum(arr) / len(arr)) if arr else None}
    by_h = {h: {"all": mk([ep["forward"][h] for ep in episodes if ep["forward"][h] is not None]), "tradable": mk([ep["forward"][h] for ep in episodes if ep["forward"][h] is not None and not ep["limitUpBlocked"]]), "excluded": sum(1 for ep in episodes if ep["haltedExcluded"][h]), "limitUpBlocked": sum(1 for ep in episodes if ep["forward"][h] is not None and ep["limitUpBlocked"]), "pending": sum(1 for ep in episodes if ep["forward"][h] is None and not ep["haltedExcluded"][h])} for h in HORIZONS}
    cur, is_qfq = by_h[hz], str(adj or "").lower() in ("front", "qfq")
    return {"total": len(episodes), "confirmedB2": sum(1 for e in episodes if e["outcome"] == "confirmed_b2"), "failed": sum(1 for e in episodes if e["outcome"] == "failed"), "failedBreakdown": sum(1 for e in episodes if e.get("failReason") == "breakdown"), "failedTimeout": sum(1 for e in episodes if e.get("failReason") == "timeout"), "open": sum(1 for e in episodes if e["outcome"] == "open"), "escaped": sum(1 for e in episodes if e["outcome"] == "escaped"), "standaloneB2": len(standalone_b2), "horizon": hz, "isQfq": is_qfq, "adjLabel": "前复权" if is_qfq else "非前复权", "excluded": cur["excluded"], "limitUpBlocked": cur["limitUpBlocked"], "pending": cur["pending"], "all": cur["all"], "tradable": cur["tradable"], "sufficient": cur["tradable"]["count"] >= 5, "byHorizon": by_h}


def calc_buy_replay(bars: Sequence[Dict[str, Any]], *, code: str = "", period: str = "d", horizon: int = 10, adj: str = "front", is_ti: bool = False, is_index: bool = False, max_watch_bars: int = 15, cooldown_bars: int = 2) -> Dict[str, Any]:
    p = str(period or "d").lower()
    if p not in ("d", "w") or is_ti or is_index or len(bars) < 2:
        return {"available": False, "reason": "ineligible", "episodes": [], "standaloneB2": [], "summary": None}
    if p == "w" and sum(1 for b in bars if not is_halted_bar(b)) < 114:
        return {"available": False, "reason": "warmup", "episodes": [], "standaloneB2": [], "summary": None}
    sigs = calc_buy_signals(bars)
    built = build_buy_episodes(bars, sigs, max_watch_bars=max_watch_bars, cooldown_bars=cooldown_bars)
    return {"available": True, "episodes": built["episodes"], "standaloneB2": built["standaloneB2"], "summary": summarize_episodes(built["episodes"], bars, code=code, horizon=horizon, adj=adj, standalone_b2=built["standaloneB2"]), "signals": sigs}
