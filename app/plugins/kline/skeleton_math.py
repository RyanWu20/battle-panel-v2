# -*- coding: utf-8 -*-
"""kline 自适应快慢双轨骨架 v2 纯数学与评分辅助模块（与前端 skeleton_calc.js 严格同源同口径）。"""
from __future__ import annotations

import math
from typing import Any, Dict, List, Optional, Sequence, Tuple

MIN_VALID_BARS, CONFIRM_BARS, TOUCH_COOLDOWN = 35, 3, 4
NOISY_FLOOR, MIN_PERIOD_RATIO = 52.0, 2.2
BOX_WIN, CHAN_WIN = 36, 40
BOX_SPANS: Tuple[int, ...] = (24, 34, 44, 54, 66, 80, 96, 115)
CHAN_SPANS: Tuple[int, ...] = (28, 36, 44, 50, 58, 68, 80, 96)
CIRCLED_NUMS: Tuple[str, ...] = ("①", "②", "③", "④", "⑤")

FAST_CANDIDATES: Tuple[Tuple[str, str, str, float], ...] = (
    ("ma5", "MA5", "MA", 5),
    ("ma10", "MA10", "MA", 10),
    ("ma20", "MA20", "MA", 20),
)

SLOW_CANDIDATES: Tuple[Tuple[str, str, str, float], ...] = (
    ("ma30", "MA30", "MA", 30),
    ("ma60", "MA60", "MA", 60),
    ("ma120", "MA120", "MA", 120),
    ("ma250", "MA250", "MA", 250),
)

MA_CANDIDATES: Tuple[Tuple[str, str, str, float], ...] = FAST_CANDIDATES + SLOW_CANDIDATES

SLOW_COLINEAR_PAIRS: Tuple[Tuple[str, str, float], ...] = ()

FAST_COLINEAR_PAIRS: Tuple[Tuple[str, str, float], ...] = ()

REGIME_CN: Dict[str, str] = {
    "TREND_MA": "趋势双轨",
    "BOLL_BAND": "布林包络",
    "SLOPE_CHANNEL": "斜率通道",
    "BOX_RANGE": "水平箱体",
    "NOISY": "股性散乱",
    "INSUFFICIENT": "样本不足",
}

PAIR_STATE_CN: Dict[str, str] = {
    "BULL_RESONANCE": "多头共振",
    "BULL_PULLBACK": "多头回档",
    "BEAR_REBOUND": "空头反抽",
    "BEAR_SUPPRESS": "空头压制",
    "RANGE_OSC": "箱体/通道往返",
    "NOISY_WAIT": "散乱观望",
    "INSUFFICIENT": "样本不足",
}

FAMILY_CN: Dict[str, str] = {
    "MA": "经典均线",
    "BOLL": "布林波动",
    "CHANNEL": "平行通道",
    "BOX": "箱体震荡",
    "NONE": "无显著骨架",
}


def round_n(v: float, d: int) -> float:
    p = 10 ** d
    val = (math.floor(abs(float(v)) * p + 0.5 + 1e-12) / p) * (-1.0 if float(v) < 0 else 1.0)
    return 0.0 if val == 0 else val


def fmt_px(v: float, d: int) -> str:
    return f"{round_n(v, d):.{d}f}"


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


def distinct_pivots(vals: Sequence[float], top: bool, gap: int = 5) -> List[Tuple[int, float]]:
    m = len(vals)
    cands: List[Tuple[int, float]] = []
    for j in range(1, m - 1):
        lo_j, hi_j = max(0, j - 2), min(m - 1, j + 2)
        v = float(vals[j])
        seg = vals[lo_j : hi_j + 1]
        if top:
            if all(v >= x for x in seg) and any(v > x for x in seg):
                cands.append((j, v))
        else:
            if all(v <= x for x in seg) and any(v < x for x in seg):
                cands.append((j, v))
    cands.sort(key=lambda x: (-x[1] if top else x[1], x[0]))
    picked: List[Tuple[int, float]] = []
    for j, v in cands:
        if all(abs(j - pj) >= gap for pj, _ in picked):
            picked.append((j, v))
    return picked


def calc_neckline_anchors(
    os_: Sequence[float],
    hs: Sequence[float],
    ls: Sequence[float],
    cs: Sequence[float],
    atr: Sequence[float],
) -> Tuple[List[float], List[float]]:
    n = len(cs)
    h_neck, l_neck = list(hs), list(ls)
    if n < 3:
        return h_neck, l_neck
    t = n - 1
    b_hi = [max(os_[i], cs[i]) for i in range(n)]
    b_lo = [min(os_[i], cs[i]) for i in range(n)]
    for k in range(t - 1):
        bhi_k, blo_k = b_hi[k], b_lo[k]
        body_k = bhi_k - blo_k
        up_w, dn_w = hs[k] - bhi_k, blo_k - ls[k]
        thr_w = max(1.0 * body_k, 0.45 * atr[k])
        j0, j1 = max(0, k - 2), min(t, k + 2)
        if up_w > thr_w:
            if all(
                b_hi[j] < bhi_k + 0.35 * up_w and hs[j] < hs[k] - 0.18 * atr[k]
                for j in range(j0, j1 + 1)
                if j != k
            ):
                h_neck[k] = bhi_k + 0.20 * up_w
        if dn_w > thr_w:
            if all(
                b_lo[j] > blo_k - 0.35 * dn_w and ls[j] > ls[k] + 0.18 * atr[k]
                for j in range(j0, j1 + 1)
                if j != k
            ):
                l_neck[k] = blo_k - 0.20 * dn_w
    return h_neck, l_neck


def fit_best_envelope(
    is_chan: bool,
    cs: Sequence[float],
    hs: Sequence[float],
    ls: Sequence[float],
    h_neck: Sequence[float],
    l_neck: Sequence[float],
    atr: Sequence[float],
    locked: Sequence[bool],
    path_pref: Sequence[float],
    above_ma20: Sequence[int],
    fv_ma20: int,
    lb: int,
    er30: float,
    k_confirm: int = CONFIRM_BARS,
) -> Optional[Dict[str, Any]]:
    t = len(cs) - 1
    min_sp = 28 if is_chan else 24
    if t < min_sp:
        return None
    max_sp = min(max(lb + (36 if is_chan else 55), 96 if is_chan else 115), t)
    base_sp = CHAN_SPANS if is_chan else BOX_SPANS
    spans = sorted({*(s for s in base_sp if s <= max_sp), *([max_sp] if max_sp >= min_sp else [])})
    best: Optional[Dict[str, Any]] = None

    for span in spans:
        s0 = t - span
        if span < min_sp:
            continue
        if not is_chan:
            ps_l = path_pref[t + 1] - path_pref[s0 + 1]
            er_l = abs(cs[t] - cs[s0]) / max(1e-6, ps_l) if ps_l > 0 else 0.0
            if er30 > 0.30 or er_l > 0.30:
                continue
            unit = quantile_sorted(sorted(atr[s0:t]), 0.5)
            tops = distinct_pivots(h_neck[s0:t], True, 5)
            bots = distinct_pivots(l_neck[s0:t], False, 5)
            if len(tops) < 2 or len(bots) < 2:
                continue
            if (tops[0][1] - tops[1][1]) > 0.78 * unit or (bots[1][1] - bots[0][1]) > 0.78 * unit:
                continue
            b_hi = (tops[0][1] + tops[1][1] + tops[2][1]) / 3.0 if (len(tops) >= 3 and (tops[1][1] - tops[2][1]) <= 0.48 * unit) else 0.5 * (tops[0][1] + tops[1][1])
            b_lo = (bots[0][1] + bots[1][1] + bots[2][1]) / 3.0 if (len(bots) >= 3 and (bots[2][1] - bots[1][1]) <= 0.48 * unit) else 0.5 * (bots[0][1] + bots[1][1])
            b_mid = 0.5 * (b_hi + b_lo)
            if b_hi <= b_lo or b_mid <= 0:
                continue
            width_pct = (b_hi - b_lo) / b_mid
            aatr = (b_hi - b_lo) / atr[t]
            if not (0.045 <= width_pct <= 0.28 and 2.1 <= aatr <= 9.0):
                continue
            up_wick_off = max(0.0, min(max(hs[s0:t]) - b_hi, 1.6 * atr[t]))
            dn_wick_off = max(0.0, min(b_lo - min(ls[s0:t]), 1.6 * atr[t]))
            slp = slope_pct = r2 = uo = do = ym = xm = m20_coh = 0.0
            uat = lambda _k, _h=b_hi: _h
            mat = lambda _k, _m=b_mid: _m
            dat = lambda _k, _l=b_lo: _l
        else:
            m20_s0 = max(s0, max(0, fv_ma20))
            m20_coh = abs((above_ma20[t + 1] - above_ma20[m20_s0]) / max(1, t - m20_s0 + 1) - 0.5) * 2.0
            if m20_coh > 0.68:
                continue
            xm = (span - 1) * 0.5
            sum_y = 0.0
            for j in range(span):
                sum_y += cs[s0 + j]
            ym = sum_y / span
            if ym <= 0:
                continue
            sxx = sxy = syy = 0.0
            for j in range(span):
                dx, dy = j - xm, cs[s0 + j] - ym
                sxx += dx * dx
                sxy += dx * dy
                syy += dy * dy
            if sxx <= 1e-9:
                continue
            slp = sxy / sxx
            r2 = max(0.0, min(1.0, (sxy * sxy) / (sxx * syy))) if syy > 1e-10 else 0.0
            if abs(slp) / ym < 0.0014 or abs(slp * span) / ym < 0.065 or r2 < 0.45:
                continue
            res_h = [h_neck[s0 + j] - (ym + slp * (j - xm)) for j in range(span)]
            res_l = [l_neck[s0 + j] - (ym + slp * (j - xm)) for j in range(span)]
            unit = quantile_sorted(sorted(atr[s0:t]), 0.5)
            tops = distinct_pivots(res_h, True, 5)
            bots = distinct_pivots(res_l, False, 5)
            if len(tops) < 2 or len(bots) < 2:
                continue
            if (tops[0][1] - tops[1][1]) > 0.72 * unit or (bots[1][1] - bots[0][1]) > 0.72 * unit:
                continue
            uo = (tops[0][1] + tops[1][1] + tops[2][1]) / 3.0 if (len(tops) >= 3 and (tops[1][1] - tops[2][1]) <= 0.48 * unit) else 0.5 * (tops[0][1] + tops[1][1])
            do = (bots[0][1] + bots[1][1] + bots[2][1]) / 3.0 if (len(bots) >= 3 and (bots[2][1] - bots[1][1]) <= 0.48 * unit) else 0.5 * (bots[0][1] + bots[1][1])
            if uo <= 0.005 * ym or do >= -0.005 * ym:
                continue
            max_rh_raw = max(hs[s0 + j] - (ym + slp * (j - xm)) for j in range(span))
            min_rl_raw = min(ls[s0 + j] - (ym + slp * (j - xm)) for j in range(span))
            up_wick_off = max(0.0, min(max_rh_raw - uo, 1.6 * atr[t]))
            dn_wick_off = max(0.0, min(do - min_rl_raw, 1.6 * atr[t]))
            uat = lambda k, _ym=ym, _slp=slp, _s0=s0, _xm=xm, _uo=uo: _ym + _slp * ((k - _s0) - _xm) + _uo
            mat = lambda k, _ym=ym, _slp=slp, _s0=s0, _xm=xm: _ym + _slp * ((k - _s0) - _xm)
            dat = lambda k, _ym=ym, _slp=slp, _s0=s0, _xm=xm, _do=do: _ym + _slp * ((k - _s0) - _xm) + _do
            b_hi, b_mid, b_lo = uat(t), mat(t), dat(t)
            if b_lo <= 0 or b_mid <= 0:
                continue
            band_w = uo - do
            width_pct = band_w / b_mid
            cwa = band_w / atr[t]
            if not (0.04 <= width_pct <= 0.26 and (band_w / ym) <= 0.26 and 2.0 <= cwa <= 8.0):
                continue
            slope_pct = slp / ym

        if cs[t] > b_hi + 0.35 * atr[t] or cs[t] < b_lo - 0.35 * atr[t] or hs[t] > b_hi + 0.75 * atr[t] or ls[t] < b_lo - 0.75 * atr[t]:
            continue

        breach, in_cnt, mf, prev_sgn, consec_out, fb_cnt = False, 0, 0, 0, 0, 0
        for k in range(s0, t + 1):
            uk, mk, dk, ak = uat(k), mat(k), dat(k), atr[k]
            if k < t:
                if cs[k] > uk + 1.15 * ak or cs[k] < dk - 1.15 * ak:
                    breach = True
                    break
                if cs[k] > uk + 0.25 * ak or cs[k] < dk - 0.25 * ak:
                    consec_out += 1
                    fb_cnt += 1
                    if consec_out >= 2 or fb_cnt > 2:
                        breach = True
                        break
                else:
                    consec_out = 0
            elif consec_out > 0 and (cs[t] > uk + 0.25 * ak or cs[t] < dk - 0.25 * ak):
                breach = True
                break
            if (dk - 0.15 * ak) <= cs[k] <= (uk + 0.15 * ak):
                in_cnt += 1
            dm = cs[k] - mk
            sgn = 1 if dm > 1e-9 else (-1 if dm < -1e-9 else 0)
            if sgn != 0:
                if prev_sgn != 0 and sgn != prev_sgn:
                    mf += 1
                prev_sgn = sgn
        if breach or mf < 3:
            continue
        contain = in_cnt / float(span + 1)
        if contain < 0.88:
            continue

        evs: List[Tuple[int, int, str, float, float]] = []
        last_sup = last_res = -99
        for u in range(s0 + 1, t - k_confirm + 1):
            if locked[u]:
                continue
            au, uu, du = atr[u], uat(u), dat(u)
            lo_w, hi_w = max(s0, u - 2), min(t, u + 2)
            is_loc_lo = all(l_neck[u] <= l_neck[q] for q in range(lo_w, hi_w + 1))
            is_loc_hi = all(h_neck[u] >= h_neck[q] for q in range(lo_w, hi_w + 1))
            if is_loc_lo and (u - last_sup >= 5) and l_neck[u] <= du + 0.32 * au:
                rb = max(hs[j] - l_neck[u] for j in range(u + 1, u + k_confirm + 1))
                bk = min(cs[j] - dat(j) for j in range(u + 1, u + k_confirm + 1))
                oc = 1 if (rb >= 0.80 * au and bk >= -0.25 * au and cs[u + k_confirm] >= dat(u + k_confirm) - 0.15 * au) else (-1 if bk < -0.45 * au else 0)
                evs.append((u, oc, "sup", ls[u], du))
                last_sup = u
            elif is_loc_hi and (u - last_res >= 5) and h_neck[u] >= uu - 0.32 * au:
                dp_v = max(h_neck[u] - ls[j] for j in range(u + 1, u + k_confirm + 1))
                bk = max(cs[j] - uat(j) for j in range(u + 1, u + k_confirm + 1))
                oc = 1 if (dp_v >= 0.80 * au and bk <= 0.25 * au and cs[u + k_confirm] <= uat(u + k_confirm) + 0.15 * au) else (-1 if bk > 0.45 * au else 0)
                evs.append((u, oc, "res", hs[u], uu))
                last_res = u

        wins = [e for e in evs if e[1] == 1]
        fails = sum(1 for e in evs if e[1] == -1)
        tot, w_cnt = len(evs), len(wins)
        sw = sum(1 for e in wins if e[2] == "sup")
        rw = sum(1 for e in wins if e[2] == "res")
        if sw < 2 or rw < 2:
            continue
        span_cov = (wins[-1][0] - wins[0][0]) / float(span)
        if span_cov < 0.40:
            continue

        align_pen = ((tops[0][1] - tops[1][1]) + (bots[1][1] - bots[0][1])) / max(1e-6, unit)
        span_bonus = min(4.5, span * 0.035)
        if not is_chan:
            dr_b = abs(cs[t] - cs[s0]) / max(1e-6, b_hi - b_lo)
            sc = max(
                0.0,
                min(
                    98.0,
                    ((w_cnt + 1.6 * 0.35) / (tot + 1.6)) * 36.0
                    + contain * 21.0
                    + min(19.0, w_cnt * 4.4)
                    + min(8.0, span_cov * 10.0)
                    + span_bonus
                    + max(0.0, (0.30 - er30) * 32.0)
                    - align_pen * 4.5
                    - max(0.0, (dr_b - 0.50) * 24.0)
                    - fails * 5.0,
                ),
            )
        else:
            sc = max(
                0.0,
                min(
                    98.0,
                    ((w_cnt + 1.6 * 0.35) / (tot + 1.6)) * 34.0
                    + contain * 19.0
                    + min(12.0, r2 * 16.0)
                    + min(19.0, w_cnt * 4.4)
                    + min(8.0, mf * 1.6)
                    + min(6.0, span_cov * 8.0)
                    + span_bonus
                    - align_pen * 4.5
                    - max(0.0, (er30 - 0.36) * 42.0)
                    - max(0.0, (m20_coh - 0.48) * 36.0)
                    - fails * 5.0,
                ),
            )
        if sc > 0 and (best is None or sc > best["rawScore"]):
            best = {
                "s0": s0, "span": span, "rawScore": sc, "wins": wins, "tests": tot, "winCnt": w_cnt,
                "mflips": mf, "bHi": b_hi, "bMid": b_mid, "bLo": b_lo, "widthPct": width_pct,
                "ym": ym, "xm": xm, "slope": slp, "slopePct": slope_pct, "r2": r2, "upOff": uo, "dnOff": do,
                "upWickOff": up_wick_off, "dnWickOff": dn_wick_off,
            }
    return best


def dedup_colinear(rows: List[Dict[str, Any]], pairs: Sequence[Tuple[str, str, float]]) -> None:
    if len(rows) < 2:
        return
    for fk, mk, margin in pairs:
        i_fk = next((idx for idx, r in enumerate(rows) if r["key"] == fk), -1)
        i_mk = next((idx for idx, r in enumerate(rows) if r["key"] == mk), -1)
        if 0 <= i_fk < i_mk and (rows[i_fk]["rawScore"] - rows[i_mk]["rawScore"]) < margin:
            rows.insert(i_mk, rows.pop(i_fk))


def classify_pair_state(close_px: float, fast_px: float, slow_px: float, slow_prev3: Optional[float], atr_v: float = 0.0) -> str:
    slow_up = (slow_prev3 is None) or (slow_px >= slow_prev3 * 0.9985)
    if close_px >= fast_px and fast_px >= slow_px:
        return "BULL_RESONANCE"
    if slow_px <= close_px < fast_px:
        return "BULL_PULLBACK"
    if fast_px <= close_px <= slow_px and fast_px < slow_px:
        return "BEAR_REBOUND"
    if close_px < fast_px and fast_px <= slow_px:
        return "BEAR_SUPPRESS"
    if fast_px < slow_px <= close_px:
        return "BULL_RESONANCE" if slow_up else "BEAR_REBOUND"
    return "BULL_PULLBACK" if (slow_up and atr_v > 0 and close_px >= slow_px - 0.35 * atr_v) else "BEAR_SUPPRESS"


def select_balanced_rail_wins(e_wins: Sequence[Tuple[int, int, str, float, float]], cap: int = 5) -> List[Tuple[int, int, str, float, float]]:
    if len(e_wins) <= cap:
        return list(e_wins)
    tail = list(e_wins[-cap:])
    sides = {e[2] for e in tail}
    if "sup" not in sides:
        prev_sup = next((e for e in reversed(e_wins[:-cap]) if e[2] == "sup"), None)
        if prev_sup is not None:
            tail = sorted([prev_sup, *tail[1:]], key=lambda x: x[0])
    elif "res" not in sides:
        prev_res = next((e for e in reversed(e_wins[:-cap]) if e[2] == "res"), None)
        if prev_res is not None:
            tail = sorted([prev_res, *tail[1:]], key=lambda x: x[0])
    return tail


def build_anchors(
    raw_anc: Sequence[Tuple[int, str, float, float, str, str]],
    bars: Sequence[Dict[str, Any]],
    hs: Sequence[float],
    ls: Sequence[float],
    last_i: int,
    cur_reg: str,
    dec: int,
) -> List[Dict[str, Any]]:
    anchors: List[Dict[str, Any]] = []
    pref_cnt: Dict[str, int] = {}
    for idx, (u, side, tp, lp, role, lkey) in enumerate(raw_anc):
        hi_end = min(last_i, u + 8)
        if side == "sup":
            peak_p = max(hs[j] for j in range(u + 1, hi_end + 1))
            sw_val = round_n(max(0.0, ((peak_p - ls[u]) / ls[u]) * 100.0), 1)
            sw_txt = f"+{abs(sw_val):.1f}%"
        else:
            trough_p = min(ls[j] for j in range(u + 1, hi_end + 1))
            sw_val = round_n(-max(0.0, ((hs[u] - trough_p) / hs[u]) * 100.0), 1)
            sw_txt = f"-{abs(sw_val):.1f}%"
        if role == "fast":
            prefix = "快踩" if side == "sup" else "快压"
        elif role == "slow":
            prefix = "慢撑" if side == "sup" else "慢压"
        elif cur_reg == "BOX_RANGE":
            prefix = "箱底" if side == "sup" else "箱顶"
        else:
            prefix = "下轨" if side == "sup" else "上轨"
        r_ord = pref_cnt.get(prefix, 0) + 1
        pref_cnt[prefix] = r_ord
        circ = CIRCLED_NUMS[min(r_ord - 1, len(CIRCLED_NUMS) - 1)]
        anchors.append({
            "i": bars[u]["raw_idx"], "t": bars[u]["t"], "role": role, "lineKey": lkey, "kind": side,
            "price": round_n(tp, dec), "linePrice": round_n(lp, dec), "swingPct": sw_val,
            "ord": idx + 1, "roleOrd": r_ord, "tag": f"{prefix}{circ} {sw_txt}",
        })
    return anchors


def format_skeleton_verdict(
    cur_reg: str,
    cur_lbl: str,
    pair_state: str,
    f_sc_int: int,
    dec: int,
    envelope: Optional[Dict[str, Any]],
    levels: Optional[Dict[str, Any]],
    fast_line: Optional[Dict[str, Any]],
    slow_line: Optional[Dict[str, Any]],
) -> str:
    if cur_reg == "NOISY":
        return f"近期均线穿轴频繁且无有效包络边界（最高契合 {f_sc_int}/100），属股性散乱期，主图不强画均线，宜少动观望等结构收敛。"
    if cur_reg == "BOX_RANGE" and envelope is not None and levels is not None:
        return f"识别为水平箱体骨性（契合 {f_sc_int}/100，箱宽 {fmt_px(envelope['widthPct'], 1)}%）：箱底 {fmt_px(envelope['lowerPrice'], dec)} 看承接低吸、箱顶 {fmt_px(envelope['upperPrice'], dec)} 防受阻，失守 {fmt_px(levels['defensePrice'], dec)} 防破箱。"
    if cur_reg == "SLOPE_CHANNEL" and envelope is not None:
        return f"沿{cur_lbl}平行往返（契合 {f_sc_int}/100，R²={fmt_px(envelope['r2'], 2)}）：上轨 {fmt_px(envelope['upperPrice'], dec)} 防回落，下轨 {fmt_px(envelope['lowerPrice'], dec)} 看承接。"
    if cur_reg == "BOLL_BAND" and envelope is not None:
        return f"受布林波动带主导（契合 {f_sc_int}/100，带宽 {fmt_px(envelope['widthPct'], 1)}%）：中轨 {fmt_px(envelope['midPrice'], dec)} 定强弱，上下轨（{fmt_px(envelope['upperPrice'], dec)}/{fmt_px(envelope['lowerPrice'], dec)}）高抛低吸。"
    if fast_line is not None and slow_line is not None:
        fl, fp_s = fast_line["label"], fmt_px(fast_line["price"], dec)
        sl, sp_s = slow_line["label"], fmt_px(slow_line["price"], dec)
        dp_s = fmt_px(slow_line["defensePrice"], dec)
        if pair_state == "BULL_RESONANCE":
            return f"双轨多头共振（契合 {f_sc_int}/100）：快线{fl}({fp_s})卡进攻节奏，回踩快线低吸、有效跌破减半仓；慢线{sl}({sp_s})定多空底盘，失守 {dp_s} 清仓防守。"
        if pair_state == "BULL_PULLBACK":
            return f"多头回档洗盘（契合 {f_sc_int}/100）：现价跌回快线{fl}({fp_s})下方休整勿追高，紧盯慢线{sl}({sp_s})承接二次上车位，有效跌破 {dp_s} 离场。"
        if pair_state == "BEAR_REBOUND":
            return f"空头弱势反抽（契合 {f_sc_int}/100）：现价站上快线{fl}({fp_s})但受制于慢线{sl}({sp_s})压制，靠近慢线防受阻回落，站稳 {dp_s} 方可转多。"
        return f"双轨空头压制（契合 {f_sc_int}/100）：现价受快线{fl}({fp_s})与慢线{sl}({sp_s})双轨压制，未放量站回快线前耐心观望。"
    return f"当前骨性契合 {f_sc_int}/100。"
