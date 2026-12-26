# -*- coding: utf-8 -*-
"""kline 自适应操盘骨架纯数学与常量辅助模块（与前端 skeleton_calc.js 严格同源同口径）。"""
from __future__ import annotations

import math
from typing import Any, Dict, List, Optional, Sequence, Tuple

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
REGIME_CN: Dict[str, str] = {
    "TREND_MA": "趋势均线",
    "BOLL_BAND": "布林包络",
    "SLOPE_CHANNEL": "斜率通道",
    "BOX_RANGE": "水平箱体",
    "NOISY": "股性散乱",
    "INSUFFICIENT": "样本不足",
}
FAMILY_CN: Dict[str, str] = {
    "SYSTEM": "知行体系",
    "MA": "经典均线",
    "FIB": "斐波那契",
    "BOLL": "布林波动",
    "CHANNEL": "平行通道",
    "BOX": "箱体震荡",
    "NONE": "无显著骨架",
}


def round_n(v: float, d: int) -> float:
    p = 10 ** d
    val = (math.floor(abs(float(v)) * p + 0.5 + 1e-12) / p) * (-1.0 if float(v) < 0 else 1.0)
    return 0.0 if val == 0 else val


def limit_pct_of(code: str) -> float:
    d = "".join(ch for ch in str(code or "") if ch.isdigit())
    return 0.20 if d.startswith(("30", "68")) else (0.30 if d.startswith(("4", "8", "92")) else 0.10)


def is_etf_code(code: str) -> bool:
    body, _, sfx = str(code or "").strip().upper().partition(".")
    return len(body) == 6 and body.isdigit() and ((sfx == "SH" and body.startswith("5")) or (sfx == "SZ" and body.startswith(("15", "16", "18"))))


def quantile_sorted(sv: Sequence[float], q: float) -> float:
    m = len(sv)
    if m <= 1:
        return float(sv[0]) if m == 1 else 0.0
    pos = max(0.0, min(float(m - 1), q * (m - 1)))
    lo = int(math.floor(pos))
    hi = min(m - 1, lo + 1)
    return float(sv[lo]) * (1.0 - (pos - lo)) + float(sv[hi]) * (pos - lo)


def calc_ma(cs: Sequence[float], period: int) -> List[Optional[float]]:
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


def calc_ema(cs: Sequence[float], period: int, warmup: int = 0) -> List[Optional[float]]:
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


def norm_bars(raw_bars: Sequence[Dict[str, Any]], float_fn: Any) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    for idx, b in enumerate(raw_bars or ()):
        if not isinstance(b, dict):
            continue
        o = float_fn(b.get("open") if b.get("open") is not None else b.get("o"))
        h = float_fn(b.get("high") if b.get("high") is not None else b.get("h"))
        l = float_fn(b.get("low") if b.get("low") is not None else b.get("l"))
        c = float_fn(b.get("close") if b.get("close") is not None else b.get("c"))
        if o is None or h is None or l is None or c is None or l <= 0 or h < l or c <= 0:
            continue
        v = float_fn(b.get("volume") if b.get("volume") is not None else b.get("v")) or 0.0
        a = float_fn(b.get("amount") if b.get("amount") is not None else b.get("a")) or 0.0
        out.append({"raw_idx": idx, "i": len(out), "t": str(b.get("t8") or b.get("date") or b.get("t") or idx), "o": o, "h": h, "l": l, "c": c, "v": max(0.0, v), "a": max(0.0, a)})
    return out


def fit_log_channel(log_c: Sequence[float], log_h: Sequence[float], log_l: Sequence[float], start: int, end_excl: int) -> Optional[Dict[str, float]]:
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
    uo, do = quantile_sorted(res_hi, 0.88), quantile_sorted(res_lo, 0.12)
    cnt_in = sum(1 for rc in res_c if (do - 0.008) <= rc <= (uo + 0.008)) / float(m)
    lp = ym + slp * (m - xm)
    return {
        "ym": ym, "xm": xm, "slope": slp, "r2": r2, "contain": cnt_in,
        "up_off": uo, "dn_off": do,
        "mid_proj": math.exp(lp), "up_proj": math.exp(lp + uo), "dn_proj": math.exp(lp + do),
        "width_pct": math.exp(uo) - math.exp(do), "drift": slp * m,
    }
