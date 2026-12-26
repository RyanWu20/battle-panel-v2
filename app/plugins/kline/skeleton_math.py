# -*- coding: utf-8 -*-
"""kline 自适应快慢双轨骨架 v2 纯数学与评分辅助模块（与前端 skeleton_calc.js 严格同源同口径）。"""
from __future__ import annotations

import math
from typing import Any, Dict, List, Optional, Sequence, Tuple

MIN_VALID_BARS, CONFIRM_BARS, TOUCH_COOLDOWN = 35, 3, 4
NOISY_FLOOR, MIN_PERIOD_RATIO = 52.0, 2.2
BOX_WIN, CHAN_WIN = 36, 40
CIRCLED_NUMS: Tuple[str, ...] = ("①", "②", "③", "④", "⑤")

FAST_CANDIDATES: Tuple[Tuple[str, str, str, int], ...] = (
    ("ma5", "MA5", "MA", 5),
    ("ema8", "斐波EMA8", "FIB", 8),
    ("ma10", "MA10", "MA", 10),
    ("ema13", "斐波EMA13", "FIB", 13),
    ("sys_white", "体系白线", "SYSTEM", 18),
    ("ma20", "MA20", "MA", 20),
    ("ema21", "斐波EMA21", "FIB", 21),
)

SLOW_CANDIDATES: Tuple[Tuple[str, str, str, int], ...] = (
    ("ma30", "MA30", "MA", 30),
    ("ema34", "斐波EMA34", "FIB", 34),
    ("ema55", "斐波EMA55", "FIB", 55),
    ("sys_yellow", "体系黄线", "SYSTEM", 57),
    ("ma60", "MA60", "MA", 60),
    ("ema89", "斐波EMA89", "FIB", 89),
    ("ma120", "MA120", "MA", 120),
    ("ema144", "斐波EMA144", "FIB", 144),
)

MA_CANDIDATES: Tuple[Tuple[str, str, str, int], ...] = FAST_CANDIDATES + SLOW_CANDIDATES

SLOW_COLINEAR_PAIRS: Tuple[Tuple[str, str, float], ...] = (
    ("ema34", "ma30", 2.0),
    ("ema55", "ma60", 2.0),
    ("ema144", "ma120", 2.0),
)

FAST_COLINEAR_PAIRS: Tuple[Tuple[str, str, float], ...] = (
    ("ema21", "ma20", 2.0),
    ("ma20", "sys_white", 2.0),
    ("ema21", "sys_white", 2.0),
)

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


def dedup_colinear(rows: List[Dict[str, Any]], pairs: Sequence[Tuple[str, str, float]]) -> None:
    if len(rows) < 2:
        return
    for fk, mk, margin in pairs:
        i_fk = next((idx for idx, r in enumerate(rows) if r["key"] == fk), -1)
        i_mk = next((idx for idx, r in enumerate(rows) if r["key"] == mk), -1)
        if 0 <= i_fk < i_mk:
            max_above = max(rows[k]["rawScore"] for k in range(i_fk, i_mk))
            if (max_above - rows[i_mk]["rawScore"]) < margin:
                item = rows.pop(i_mk)
                rows.insert(i_fk, item)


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
        return f"识别为水平箱体骨性（契合 {f_sc_int}/100，箱宽 {envelope['widthPct']:.1f}%）：箱底 {fmt_px(envelope['lowerPrice'], dec)} 看承接低吸、箱顶 {fmt_px(envelope['upperPrice'], dec)} 防受阻，失守 {fmt_px(levels['defensePrice'], dec)} 防破箱。"
    if cur_reg == "SLOPE_CHANNEL" and envelope is not None:
        return f"沿{cur_lbl}平行往返（契合 {f_sc_int}/100，R²={envelope['r2']:.2f}）：上轨 {fmt_px(envelope['upperPrice'], dec)} 防回落，下轨 {fmt_px(envelope['lowerPrice'], dec)} 看承接。"
    if cur_reg == "BOLL_BAND" and envelope is not None:
        return f"受布林波动带主导（契合 {f_sc_int}/100，带宽 {envelope['widthPct']:.1f}%）：中轨 {fmt_px(envelope['midPrice'], dec)} 定强弱，上下轨（{fmt_px(envelope['upperPrice'], dec)}/{fmt_px(envelope['lowerPrice'], dec)}）高抛低吸。"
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
