# -*- coding: utf-8 -*-
"""fin_brick_cyq.py · 砖形图 DCBP+TSI(6,6)、因果筹码穿透(CYQ)与 L2 .cah 四档拆解纯标准库内核（<=450L）。

数学口径严格 1:1 对齐前端 `indicators_calc.js::calcBrick`、`chips_calc.js::calcDailyChips`
与 `engine/common/l2_mf.py::parse_cah`。
"""
from __future__ import annotations

import math
import struct
from pathlib import Path
from typing import Any

_CAH_REC_BYTES = 88
_CAH_SCALE = 50000.0


def _num(v: Any) -> float | None:
    if v is None or isinstance(v, bool):
        return None
    try:
        f = float(v)
        return f if math.isfinite(f) else None
    except (TypeError, ValueError):
        return None


def _clamp(v: float, lo: float, hi: float) -> float:
    return lo if v < lo else (hi if v > hi else v)


def _sma_weight(v: float, prev: float | None, s: float, n: float) -> float:
    return v if prev is None else (n * v + (s - n) * prev) / s


def _ema_step(v: float, prev: float, n: int) -> float:
    return prev + (2.0 / (n + 1.0)) * (v - prev)


def _bar_ohlc(b: dict[str, Any]) -> tuple[float, float, float, float] | None:
    c = _num(b.get("close") if "close" in b else b.get("c"))
    if c is None or c <= 0:
        return None
    o = _num(b.get("open") if "open" in b else b.get("o")) or c
    h = _num(b.get("high") if "high" in b else b.get("h")) or c
    l = _num(b.get("low") if "low" in b else b.get("l")) or c
    if o <= 0:
        o = c
    if h <= 0:
        h = c
    if l <= 0:
        l = c
    if h < l:
        h, l = l, h
    return o, h, l, c


def _bar_date(b: dict[str, Any]) -> str:
    raw = str(b.get("date") or b.get("t8") or b.get("t") or b.get("time") or "").strip()
    digits = "".join(ch for ch in raw if ch.isdigit())
    return f"{digits[:4]}-{digits[4:6]}-{digits[6:8]}" if len(digits) >= 8 else raw[:10]


def calc_brick_snapshot(bars: list[dict[str, Any]]) -> dict[str, Any] | None:
    """1:1 复刻 indicators_calc.js::calcBrick，输出最新砖形图、TSI(6,6)、DCBP 谷底共振与真假翻红状态。"""
    clean: list[tuple[str, float, float, float, float, float]] = []
    for b in bars or ():
        if isinstance(b, dict) and (ohlc := _bar_ohlc(b)) is not None:
            vol = _num(b.get("volume") if "volume" in b else b.get("v")) or 0.0
            clean.append((_bar_date(b), ohlc[0], ohlc[1], ohlc[2], ohlc[3], max(0.0, vol)))
    n = len(clean)
    if n < 5:
        return None

    values: list[float] = [0.0] * n
    tsi: list[float | None] = [None] * n
    tsi_delta: list[float | None] = [None] * n
    dcbp: list[bool] = [False] * n
    rev_states: list[str | None] = [None] * n
    reversals: list[dict[str, Any]] = []

    v2: float | None = None
    v4: float | None = None
    v5: float | None = None
    en1: float | None = None
    en2: float | None = None
    ed1: float | None = None
    ed2: float | None = None

    for i in range(n):
        hi = max(clean[x][2] for x in range(max(0, i - 3), i + 1))
        lo = min(clean[x][3] for x in range(max(0, i - 3), i + 1))
        span = hi - lo
        c = clean[i][4]
        v2 = _sma_weight(0.0 if span == 0 else ((hi - c) / span) * 100.0 - 90.0, v2, 4.0, 1.0)
        v4 = _sma_weight(0.0 if span == 0 else ((c - lo) / span) * 100.0, v4, 6.0, 1.0)
        v5 = _sma_weight(v4, v5, 6.0, 1.0)
        bv = v5 - v2
        values[i] = max(0.0, (bv if bv > 4.0 else 0.0) - 4.0)

        if i > 0:
            df = c - clean[i - 1][4]
            adf = abs(df)
            en1 = df if en1 is None else _ema_step(df, en1, 6)
            en2 = en1 if en2 is None else _ema_step(en1, en2, 6)
            ed1 = adf if ed1 is None else _ema_step(adf, ed1, 6)
            ed2 = ed1 if ed2 is None else _ema_step(ed1, ed2, 6)
            tsi[i] = (100.0 * en2 / ed2) if (ed2 is not None and ed2 > 1e-12) else 0.0
            if tsi[i - 1] is not None and tsi[i] is not None:
                tsi_delta[i] = tsi[i] - tsi[i - 1]

    rising = [1 if (i > 0 and values[i] > values[i - 1]) else 0 for i in range(n)]
    run, run_dir = 0, 0
    for i in range(1, n):
        m, m1 = tsi[i], tsi[i - 1]
        if i >= 7 and m is not None and m1 is not None and m > m1 and m1 < 0:
            win6 = tsi[i - 6 : i]
            if all(x is not None for x in win6):
                min_prev = min(float(x) for x in win6 if x is not None)
                if m1 <= min_prev + 1e-12:
                    dcbp[i] = True
        first_red = i >= 2 and rising[i - 1] == 0 and rising[i] == 1
        is_rev = (
            first_red
            and (values[i - 2] - values[i - 1]) > 0
            and (values[i] - values[i - 1]) > ((values[i - 2] - values[i - 1]) * 2.0 / 3.0)
        )
        if first_red:
            dm = tsi_delta[i]
            weak = dm is not None and dm <= 0
            resonant = (not weak) and dcbp[i]
            if is_rev or resonant:
                state = "resonant" if resonant else ("weak" if weak else "normal")
                label = "B+" if resonant else ("b" if weak else "B")
                rev_states[i] = state
                reversals.append({
                    "idx": i, "date": clean[i][0], "bars_ago": n - 1 - i,
                    "label": label, "state": state, "weak": weak, "resonant": resonant,
                    "tsi": round(m, 2) if m is not None else None,
                    "tsi_delta": round(dm, 2) if dm is not None else None,
                })
            elif weak:
                rev_states[i] = "weak"

        step = 1 if values[i] > values[i - 1] else (-1 if values[i] < values[i - 1] else 0)
        if step == 0:
            run, run_dir = 0, 0
        elif step == run_dir:
            run += 1
        else:
            run, run_dir = 1, step

    last_idx = n - 1
    cur_v, prev_v = values[last_idx], values[last_idx - 1]
    direction = "red_rising" if cur_v > prev_v else ("green_falling" if cur_v < prev_v else "flat")
    today_rev = reversals[-1] if (reversals and reversals[-1]["idx"] == last_idx) else None
    recent_rev = reversals[-1] if (reversals and reversals[-1]["bars_ago"] <= 12) else None

    # 因果选股信号 ZHU_P(红转折>=2/3绿柱) / ZHU_O(倍量或大阳共振)
    prev_green = max(0.0, values[last_idx - 2] - prev_v) if last_idx >= 2 else 0.0
    cur_red = max(0.0, cur_v - prev_v)
    zhu_p = bool(last_idx >= 2 and rising[last_idx - 1] == 0 and rising[last_idx] == 1 and prev_green > 0 and cur_red > prev_green * (2.0 / 3.0))
    c_now, c_prev = clean[last_idx][4], clean[last_idx - 1][4]
    v_now, v_prev = clean[last_idx][5], clean[last_idx - 1][5]
    zhu_o = bool(zhu_p and ((v_prev > 0 and v_now >= 1.8 * v_prev) or (c_prev > 0 and (c_now / c_prev - 1.0) >= 0.045)))

    label_cn_map = {
        "B+": "B+ · DCBP谷底共振真翻红",
        "B": "B · 有效翻红(TSI动量同步向上)",
        "b": "b · 假翻红警示(TSI动量未拐头)",
    }
    today_lbl = today_rev["label"] if today_rev else ("b" if rev_states[last_idx] == "weak" else None)
    return {
        "asof": clean[last_idx][0],
        "brick_value": round(cur_v, 2),
        "prev_brick": round(prev_v, 2),
        "brick_delta": round(cur_v - prev_v, 2),
        "direction": direction,
        "streak_bars": run * (1 if run_dir >= 0 else -1),
        "tsi_6_6": round(tsi[last_idx], 2) if tsi[last_idx] is not None else None,
        "tsi_delta": round(tsi_delta[last_idx], 2) if tsi_delta[last_idx] is not None else None,
        "dcbp_today": dcbp[last_idx],
        "today_reversal_label": today_lbl,
        "today_reversal_cn": label_cn_map.get(today_lbl or "", "无当日翻红信号"),
        "recent_reversal": recent_rev,
        "zhu_signals": {"zhu_p_turn": zhu_p, "zhu_o_strong": zhu_o},
    }


def calc_cyq_snapshot(bars: list[dict[str, Any]], chips_meta: dict[str, Any] | None = None, *, bins: int = 150) -> dict[str, Any] | None:
    """1:1 复刻 chips_calc.js::calcDailyChips（自由流通换手衰减 hybrid 三角+实体分布），穿透获利盘与上方套牢压制。"""
    arr = [b for b in (bars or ()) if isinstance(b, dict) and _bar_ohlc(b) is not None]
    if len(arr) < 5:
        return None
    meta = chips_meta if isinstance(chips_meta, dict) else {}
    raw_ff = _num(meta.get("free_float_ratio"))
    ff_ratio = _clamp(raw_ff, 1.0, 6.0) if (raw_ff is not None and raw_ff > 1.0) else 1.0
    vwap_pos = meta.get("vwap_pos") if isinstance(meta.get("vwap_pos"), list) and len(meta.get("vwap_pos")) == len(bars) else None
    # 若存在过滤，仅在长度完全一致时启用 vwap_pos
    if vwap_pos is not None and len(arr) != len(bars):
        vwap_pos = None

    a = len(arr) - 1
    start_floor = max(0, a - 480 + 1)
    fe: list[float] = [0.0] * (a - start_floor + 1)
    ratios: list[float] = []
    has_any_to = False
    for i in range(start_floor, a + 1):
        to_v = _num(arr[i].get("turnover"))
        vol_v = _num(arr[i].get("volume") if "volume" in arr[i] else arr[i].get("v"))
        if to_v is not None and to_v > 0:
            has_any_to = True
            if vol_v is not None and vol_v > 0:
                ratios.append(to_v / vol_v)

    if has_any_to:
        ratios.sort()
        med = ratios[len(ratios) // 2] if ratios else 0.0
        for i in range(start_floor, a + 1):
            to_v = _num(arr[i].get("turnover"))
            vol_v = _num(arr[i].get("volume") if "volume" in arr[i] else arr[i].get("v"))
            raw_to = (to_v / 100.0) * ff_ratio if (to_v is not None and to_v >= 0) else (
                ((vol_v * med) / 100.0) * ff_ratio if (vol_v is not None and vol_v > 0 and med > 0) else 0.0
            )
            fe[i - start_floor] = (1.0 - math.exp(-raw_to)) if raw_to > 0 else 0.0
        fb_floor = start_floor
    else:
        fb_floor = max(start_floor, a - 209)
        fb_len = a - fb_floor + 1
        sum_vol = sum((_num(arr[i].get("volume") if "volume" in arr[i] else arr[i].get("v")) or 0.0) for i in range(fb_floor, a + 1))
        for i in range(fb_floor, a + 1):
            vv = max(0.0, _num(arr[i].get("volume") if "volume" in arr[i] else arr[i].get("v")) or 0.0)
            raw_to = (vv / sum_vol) if sum_vol > 0 else (1.0 / max(1, fb_len))
            fe[i - start_floor] = (1.0 - math.exp(-raw_to)) if raw_to > 0 else 0.0

    surv = 1.0
    start_idx = a
    for i in range(a, fb_floor - 1, -1):
        start_idx = i
        surv *= (1.0 - fe[i - start_floor])
        if (a - i + 1) >= 60 and surv < 0.005:
            break

    hi, lo = -math.inf, math.inf
    for i in range(start_idx, a + 1):
        ohlc = _bar_ohlc(arr[i])
        if ohlc:
            hi = max(hi, ohlc[1])
            lo = min(lo, ohlc[2])
    if not (math.isfinite(hi) and math.isfinite(lo)):
        return None
    if hi <= lo:
        pad = max(0.01, lo * 0.01)
        lo, hi = max(1e-6, lo - pad), hi + pad
    step = max(1e-6, (hi - lo) / (bins - 1))
    prices = [lo + step * q for q in range(bins)]
    dist = [0.0] * bins
    half = step * 0.5

    def _add_point(mid_p: float, mass: float) -> None:
        pos = _clamp((mid_p - lo) / step, 0.0, float(bins - 1))
        k0 = int(math.floor(pos))
        frac = pos - k0
        dist[k0] += mass * (1.0 - frac)
        dist[min(bins - 1, k0 + 1)] += mass * frac

    for i in range(start_idx, a + 1):
        f = fe[i - start_floor]
        keep = 1.0 - f
        for k in range(bins):
            dist[k] *= keep
        if f <= 0:
            continue
        ohlc = _bar_ohlc(arr[i])
        if not ohlc:
            continue
        o0, h0, l0, c0 = ohlc
        span = h0 - l0
        vp = _num(vwap_pos[i]) if vwap_pos is not None else None
        mid = (l0 + vp * span) if (vp is not None and 0.0 <= vp <= 1.0 and span > 1e-12) else _clamp((o0 + c0 + h0 + l0) * 0.25, l0, h0)
        if span < step:
            _add_point(mid, f)
            continue
        k_lo = max(0, int(math.floor((l0 - lo) / step)))
        k_hi = min(bins - 1, int(math.ceil((h0 - lo) / step)))
        b_lo, b_hi = min(o0, c0), max(o0, c0)
        tri_w: dict[int, float] = {}
        body_w: dict[int, float] = {}
        tri_sum = body_sum = 0.0
        for k in range(k_lo, k_hi + 1):
            seg_lo, seg_hi = max(l0, prices[k] - half), min(h0, prices[k] + half)
            dw = seg_hi - seg_lo
            if dw <= 0:
                continue
            pm = (seg_lo + seg_hi) * 0.5
            raw_tri = ((pm - l0) / (mid - l0) if mid > l0 else 1.0) if pm <= mid else ((h0 - pm) / (h0 - mid) if h0 > mid else 1.0)
            tw = (0.02 + 0.98 * max(0.0, raw_tri)) * dw
            bw = max(0.0, min(seg_hi, b_hi) - max(seg_lo, b_lo)) if b_hi > b_lo else 0.0
            tri_w[k], body_w[k] = tw, bw
            tri_sum += tw
            body_sum += bw
        if tri_sum > 0:
            use_body = body_sum > 0
            w_map = {k: (0.65 * (tw / tri_sum) + 0.35 * (body_w[k] / body_sum)) if use_body else (tw / tri_sum) for k, tw in tri_w.items()}
            w_sum = sum(w_map.values())
            if w_sum > 0:
                sc = f / w_sum
                for k, wv in w_map.items():
                    dist[k] += wv * sc
                continue
        _add_point(mid, f)

    total = sum(dist)
    last_ohlc = _bar_ohlc(arr[a])
    if total <= 0 or not last_ohlc:
        return None
    close = last_ohlc[3]
    pct = [d / total for d in dist]
    avg_cost = sum(prices[k] * pct[k] for k in range(bins))
    poc_idx = max(range(bins), key=lambda k: pct[k])
    winner = 0.0
    overhang_10 = 0.0
    hi_10 = close * 1.10
    for k in range(bins):
        pk = pct[k]
        b_lo, b_hi = prices[k] - half, prices[k] + half
        if b_hi <= close:
            winner += pk
        elif b_lo < close:
            winner += pk * ((close - b_lo) / step)
        ov_lo, ov_hi = max(b_lo, close), min(b_hi, hi_10)
        if ov_hi > ov_lo:
            overhang_10 += pk * ((ov_hi - ov_lo) / step)

    def _quant(q: float) -> float:
        acc = 0.0
        for k in range(bins):
            pk = pct[k]
            if acc + pk >= q:
                frac = _clamp((q - acc) / pk, 0.0, 1.0) if pk > 0 else 0.5
                return _clamp(prices[k] + (frac - 0.5) * step, lo, hi)
            acc += pk
        return hi

    p05, p15, p50, p85, p95 = (_quant(q) for q in (0.05, 0.15, 0.50, 0.85, 0.95))
    win_pct = round(_clamp(winner, 0.0, 1.0) * 100.0, 2)
    con70 = ((p85 - p15) / (p85 + p15) * 100.0) if (p85 + p15) > 0 else 0.0
    con90 = ((p95 - p05) / (p95 + p05) * 100.0) if (p95 + p05) > 0 else 0.0
    basis = "free_float" if (has_any_to and ff_ratio > 1.001) else ("float" if has_any_to else "volume")
    return {
        "asof": _bar_date(arr[a]),
        "close": round(close, 3),
        "winner_pct": win_pct,
        "trapped_pct": round(100.0 - win_pct, 2),
        "overhead_10pct_mass": round(_clamp(overhang_10, 0.0, 1.0) * 100.0, 2),
        "avg_cost": round(avg_cost, 3),
        "median_cost": round(p50, 3),
        "poc_price": round(prices[poc_idx], 3),
        "cost_90_band": [round(p05, 3), round(p95, 3)],
        "con70_pct": round(con70, 2),
        "con90_pct": round(con90, 2),
        "basis": basis,
        "used_bars": a - start_idx + 1,
    }


def read_cah_four_tier(ts_code: str, target_d8: str | None, cache_dir: Path) -> dict[str, Any] | None:
    """从本地 L2 .cah 88B 缓存精确还原超大单/大单/中单/小单四档净额（万元），无缓存诚实返回 None。"""
    s = str(ts_code or "").strip().upper()
    c6, _, suf = s.partition(".")
    if len(c6) != 6 or not c6.isdigit():
        return None
    mkt = suf.lower() if suf in ("SH", "SZ") else ("sh" if c6[0] in "56" else ("sz" if c6[0] in "0123" else ""))
    if not mkt:
        return None
    cah_file = Path(cache_dir) / f"{mkt}{c6}.cah"
    if not cah_file.is_file():
        return None
    try:
        blob = cah_file.read_bytes()
    except OSError:
        return None
    n = len(blob) // _CAH_REC_BYTES
    if n <= 0:
        return None
    want_int = int(target_d8.replace("-", "")) if (target_d8 and target_d8.replace("-", "").isdigit()) else None
    chosen: tuple[int, float, tuple[int, ...]] | None = None
    for idx in range(n - 1, -1, -1):
        off = idx * _CAH_REC_BYTES
        d_int = struct.unpack_from("<I", blob, off)[0]
        amt = struct.unpack_from("<f", blob, off + 8)[0]
        b_slots = struct.unpack_from("<16H", blob, off + 0x2C)
        if want_int is None or d_int == want_int or (chosen is None and d_int <= want_int):
            chosen = (d_int, amt, b_slots)
            if want_int is None or d_int == want_int:
                break
    if chosen is None or chosen[1] <= 0:
        return None
    d_int, amt, b_slots = chosen
    mat = [[b_slots[r * 4 + c] * amt / _CAH_SCALE for c in range(4)] for r in range(4)]
    if sum(mat[r][0] + mat[r][1] for r in range(4)) <= 0:
        return None
    names = ("super", "big", "mid", "small")
    nets_wan = {f"{names[r]}_net_wan": round((mat[r][0] - mat[r][1]) * 0.0001, 2) for r in range(4)}
    act_wan = {f"{names[r]}_active_net_wan": round((mat[r][2] - mat[r][3]) * 0.0001, 2) for r in range(4)}
    return {
        "date": str(d_int),
        "exact_date_match": (want_int is None or d_int == want_int),
        **nets_wan,
        "main_2tier_net_wan": round(nets_wan["super_net_wan"] + nets_wan["big_net_wan"], 2),
        **act_wan,
    }
