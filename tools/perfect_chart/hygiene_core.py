# -*- coding: utf-8 -*-
"""
职责：
    纯量价基础风控与形态因果算子核（零 MA5_VOL、物理截断零泄漏）：提供 `is_20cm_stock`、
    前复权事件锚定成本 `anchored_vwap_qfq`、上方筹码套牢流 `compute_overhead_v20_at`、
    惯犯型蜈蚣/偶发大风车/影线干净度 `diagnose_candles_and_centipede`、对称派发冷却
    `detect_symmetric_distribution`（DIST_KEY_K 20日 + REVERSE_DOUBLE_CANNON 30日）及
    分级天量派发 `classify_turnover_regime`。

设计初心：
    拆分基础因果算子与上层结构/打分融合，保持每文件 <= 420 行（严格遵守 panel-v2 600 行红线）。

数据源与口径：
    输入前复权 OHLCV 与百分比口径换手率 `turn_pct`；入口物理切片 `[:idx + 1]`，零未来函数。

上下游调用关系：
    - 上游：纯 NumPy + 标准库，无外部 I/O。
    - 下游：`tools/perfect_chart/hygiene.py` 重导出，供完美图与个股打分引擎共用。
"""
from __future__ import annotations

import math
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np

EPS = 1e-8


def is_20cm_stock(code6: Optional[str]) -> bool:
    s = str(code6 or "").strip().split(".")[0]
    return len(s) >= 2 and s.startswith(("30", "68"))


def _clip(x: float, lo: float, hi: float) -> float:
    return lo if x < lo else (hi if x > hi else x)


def _bar_clv(o_t: float, h_t: float, l_t: float, c_t: float, ret: float) -> float:
    rng = h_t - l_t
    return _clip((c_t - l_t) / rng, 0.0, 1.0) if rng > 1e-12 else (1.0 if ret > 0.0 else (0.0 if ret < 0.0 else 0.5))


def _slice_ohlcv(
    o: Sequence[float], h: Sequence[float], l: Sequence[float],
    c: Sequence[float], v: Sequence[float], idx: int,
) -> Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    end = int(idx) + 1
    return (
        np.asarray(o[:end], dtype=np.float64), np.asarray(h[:end], dtype=np.float64),
        np.asarray(l[:end], dtype=np.float64), np.asarray(c[:end], dtype=np.float64),
        np.asarray(v[:end], dtype=np.float64),
    )


def anchored_vwap_qfq(
    h: np.ndarray, l: np.ndarray, c: np.ndarray, v: np.ndarray, start_idx: int, end_idx: int,
) -> Optional[float]:
    """前复权典型价成交量加权均价（严格 [start_idx .. end_idx]）。"""
    s, e = int(start_idx), int(end_idx)
    if s < 0 or e < s or e >= len(c):
        return None
    hs, ls, cs, vs = h[s : e + 1], l[s : e + 1], c[s : e + 1], v[s : e + 1]
    ok = np.isfinite(hs) & np.isfinite(ls) & np.isfinite(cs) & np.isfinite(vs) & (vs > 0.0)
    if not np.any(ok) or (sv := float(np.sum(vs[ok]))) <= EPS:
        return None
    val = float(np.sum(((hs[ok] + ls[ok] + cs[ok]) / 3.0) * vs[ok]) / sv)
    return round(val, 4) if (math.isfinite(val) and val > 0.0) else None


def _prior_med_vol(v: np.ndarray, t: int, win: int = 20) -> float:
    seg = v[max(0, t - win) : t]
    pos = seg[np.isfinite(seg) & (seg > 0.0)]
    return float(np.median(pos)) if pos.size else (float(v[t]) if (t < v.size and math.isfinite(float(v[t]))) else 0.0)


def _prior_mean_vol(v: np.ndarray, t: int, win: int = 20) -> float:
    seg = v[max(0, t - win) : t]
    pos = seg[np.isfinite(seg) & (seg > 0.0)]
    return float(np.mean(pos)) if pos.size else 0.0


def compute_overhead_v20_at(
    o: Sequence[float], h: Sequence[float], l: Sequence[float],
    c: Sequence[float], v: Sequence[float], idx: int,
    ov_win: int = 20, vol_win: int = 45, hl_win: int = 20, ret_z_win: int = 45,
    fake_green_weight: float = 0.1, warn_thr: float = 6.0,
) -> Dict[str, Any]:
    """严格因果计算上方套牢筹码流 OVERHEAD_V20（与 _shared/risk_filters.py 数学等价）。"""
    o_a, h_a, l_a, c_a, v_a = _slice_ohlcv(o, h, l, c, v, idx)
    ok = np.isfinite(o_a) & np.isfinite(h_a) & np.isfinite(l_a) & np.isfinite(c_a) & np.isfinite(v_a) & (c_a > 0.0)
    oa, ha, la, ca, va = o_a[ok], h_a[ok], l_a[ok], c_a[ok], v_a[ok]
    n = ca.size
    if n <= max(vol_win, hl_win):
        return {"overhead_v20": None, "ret_z": None, "overhead_high": False}
    lc = np.empty(n, dtype=np.float64)
    lc[0], lc[1:] = np.nan, ca[:-1]
    pct = np.where(lc > 0.0, (ca - lc) / np.where(lc > 0.0, lc, 1.0) * 100.0, np.nan)
    flows, rz_last = [], float("nan")
    for k in range(max(0, n - ov_win - 1), n):
        rz_k = float("nan")
        if k >= ret_z_win:
            p_seg = pct[k - ret_z_win + 1 : k + 1]
            if p_seg.size == ret_z_win and np.all(np.isfinite(p_seg)):
                sd = float(np.std(p_seg, ddof=1))
                rz_k = 0.0 if sd <= 0.0 else (float(pct[k]) - float(np.mean(p_seg))) / sd
        if k == n - 1:
            rz_last = rz_k
            continue
        fl = 0.0
        if k >= max(vol_win, hl_win) - 1 and oa[k] > ca[k] and math.isfinite(lc[k]) and lc[k] > 0.0:
            llv, hhv = float(np.min(la[k - hl_win + 1 : k + 1])), float(np.max(ha[k - hl_win + 1 : k + 1]))
            tp = (float(ha[k]) - llv) / (hhv - llv + 0.001)
            vr = float(va[k]) / max(float(np.mean(va[k - vol_win + 1 : k + 1])), 1.0)
            if ca[k] < lc[k] and math.isfinite(rz_k):
                fl = tp * vr * max(0.0, -rz_k)
            elif ca[k] >= lc[k]:
                fl = tp * vr * ((float(oa[k]) - float(ca[k])) / float(lc[k]) * 100.0) * fake_green_weight
        flows.append(fl)
    if len(flows) < ov_win:
        return {"overhead_v20": None, "ret_z": round(rz_last, 4) if math.isfinite(rz_last) else None, "overhead_high": False}
    ov_val = float(sum(flows[-ov_win:]))
    return {
        "overhead_v20": round(ov_val, 3) if math.isfinite(ov_val) else None,
        "ret_z": round(rz_last, 4) if math.isfinite(rz_last) else None,
        "overhead_high": bool(math.isfinite(ov_val) and ov_val > warn_thr),
    }


def diagnose_candles_and_centipede(
    o: Sequence[float], h: Sequence[float], l: Sequence[float],
    c: Sequence[float], v: Sequence[float], idx: int,
    is_20cm: bool = False, strategy: str = "",
) -> Dict[str, Any]:
    """统一实证版影线洁净度、单日偶发针与「惯犯型蜈蚣图」诊断（天然豁免缩量小十字星，单根永不判蜈蚣）。"""
    oa, ha, la, ca, va = _slice_ohlcv(o, h, l, c, v, idx)
    n, m = ca.size, (1.5 if is_20cm else 1.0)
    if n < 2:
        return {
            "ctight_cnt_10d": 0, "centipede_score_10d": 0, "is_centipede_10d": False,
            "eff_cnt_5d": 0, "eff_cnt_10d": 0, "eff_cnt_20d": 0, "pw_cnt_10d": 0, "pw_cnt_20d": 0,
            "is_centipede_habit": False, "centipede_label": "", "bad_upper_wick": False,
            "bad_lower_wick": False, "bad_lower_wick_needle": False, "unrepaired_pinwheel_5d": False,
            "excessive_wick_10d": False, "candle_clean_score": 50.0,
        }
    s20 = max(20, n - 20)
    is_ct, is_pw = np.zeros(n, dtype=bool), np.zeros(n, dtype=bool)
    for t in range(s20, n):
        pc, hi, lo, op, cl, vv = float(ca[t - 1]), float(ha[t]), float(la[t]), float(oa[t]), float(ca[t]), float(va[t])
        rng, v20 = hi - lo, float(np.mean(va[t - 20 : t]))
        if pc <= 0.0 or rng <= 0.0 or (not math.isfinite(v20)) or v20 <= 0.0 or (not math.isfinite(vv)):
            continue
        u, d, amp = hi - max(op, cl), min(op, cl) - lo, rng / pc
        w_rat, vr20 = (u + d) / rng, vv / v20
        rv1 = vv / max(float(va[t - 1]), EPS) if float(va[t - 1]) > 0.0 else 1.0
        if amp >= 0.035 * m and (max(u, d) / pc >= 0.025 * m or (u + d) / pc >= 0.0375 * m) and w_rat >= 0.55 and vr20 >= 0.85:
            is_ct[t] = True
        if u / pc >= 0.020 * m and d / pc >= 0.020 * m and w_rat >= 0.65 and abs(cl - op) / rng <= 0.35 and amp >= 0.050 * m and (vr20 >= 1.00 or rv1 >= 1.25):
            is_pw[t] = True

    eff = is_ct | is_pw
    ctight_cnt_10d = int(np.sum(is_ct[max(20, n - 10) : n]))
    eff_cnt_5d, eff_cnt_10d, eff_cnt_20d = int(np.sum(eff[max(20, n - 5) : n])), int(np.sum(eff[max(20, n - 10) : n])), int(np.sum(eff[s20:n]))
    pw_cnt_10d, pw_cnt_20d = int(np.sum(is_pw[max(20, n - 10) : n])), int(np.sum(is_pw[s20:n]))
    is_habit = bool(eff_cnt_10d >= 4 or eff_cnt_5d >= 3 or (eff_cnt_20d >= 6 and eff_cnt_10d >= 2) or pw_cnt_10d >= 3 or (pw_cnt_20d >= 4 and pw_cnt_10d >= 2))

    l60_s, c_now = max(0, n - 60), float(ca[-1])
    hh60, ll60 = float(np.nanmax(ha[l60_s:n])), float(np.nanmin(la[l60_s:n]))
    pos60 = (c_now - ll60) / max(hh60 - ll60, EPS) if hh60 > ll60 else 0.5
    gain60 = (c_now / max(ll60, EPS) - 1.0) * 100.0 if ll60 > 0.0 else 0.0
    cent_label = ("高位蜈蚣出货" if (pos60 >= 0.65 or gain60 >= 25.0) else "蜈蚣做T") if is_habit else ""

    bad_up = bad_dn = bad_dn_needle = unrep_pw = False
    for k in range(max(1, n - 5), n):
        pc, hi, lo, op, cl = float(ca[k - 1]), float(ha[k]), float(la[k]), float(oa[k]), float(ca[k])
        rng = hi - lo
        if pc <= 0.0 or rng <= EPS:
            continue
        u, d, b_abs = hi - max(op, cl), min(op, cl) - lo, abs(cl - op)
        if not ((k < n - 1) and (c_now >= hi * 0.995)):
            if (u / rng >= 0.50 and u / pc >= 0.028 * m) or (u / max(b_abs, pc * 0.003) >= 2.2 and rng / pc >= 0.045 * m and u / rng >= 0.45 and cl <= hi * 0.975):
                bad_up = True
            if is_pw[k]:
                unrep_pw = True
        if not ((k < n - 1) and (c_now > max(op, cl) * 1.02) and (float(la[-1]) > min(op, cl))):
            prior_lo10 = float(np.nanmin(la[max(0, k - 10) : k])) if k > 0 else lo
            if (d / rng >= 0.55 and d / pc >= 0.032 * m) and (cl < op or d / pc >= 0.045 * m or lo < prior_lo10 * 0.99):
                if not (strategy == "NEEDLE" and k == n - 1 and cl >= op * 0.99):
                    bad_dn = True
                if not (k == n - 1 and cl >= op * 0.99):
                    bad_dn_needle = True

    w_pen_sum = w_wt_sum = act_wick_sum = body_rat_sum = 0.0
    act_cnt = body_cnt = 0
    for k in range(max(1, n - 10), n):
        pc, hi, lo, op, cl, vv = float(ca[k - 1]), float(ha[k]), float(la[k]), float(oa[k]), float(ca[k]), float(va[k])
        rng = hi - lo
        if pc <= 0.0 or rng <= EPS:
            continue
        amp, wr = rng / pc, (hi - max(op, cl) + min(op, cl) - lo) / rng
        v20 = _prior_mean_vol(va, k, 20) if k >= 20 else vv
        pv_k = float(va[k - 1]) if k >= 1 else vv
        if amp < 0.025 * m and (v20 <= 0.0 or vv <= v20 * 1.05 or vv <= pv_k):
            w_pen_sum += 0.02
            w_wt_sum += 0.4
        else:
            wt = _clip(amp / (0.035 * m), 0.7, 2.2)
            w_pen_sum += max(0.0, wr - 0.32) * wt
            w_wt_sum += wt
            act_cnt += 1
            act_wick_sum += wr
            body_rat_sum += abs(cl - op) / rng
            body_cnt += 1

    excessive_wick = bool(act_cnt >= 5 and (act_wick_sum / act_cnt) >= 0.58)
    clean = 88.0 - ((w_pen_sum / w_wt_sum) if w_wt_sum > 0.0 else 0.0) * 68.0 + _clip(((body_rat_sum / body_cnt if body_cnt else 0.50) - 0.45) / 0.35, -0.5, 1.0) * 8.0
    clean -= (28.0 if is_habit else 0.0) + (18.0 if bad_up else 0.0) + (16.0 if bad_dn else 0.0) + (15.0 if unrep_pw else 0.0) + (12.0 if excessive_wick else 0.0) + 5.5 * min(3, eff_cnt_10d)
    return {
        "ctight_cnt_10d": ctight_cnt_10d, "centipede_score_10d": int(min(100, ctight_cnt_10d * 20)), "is_centipede_10d": bool(ctight_cnt_10d >= 4),
        "eff_cnt_5d": eff_cnt_5d, "eff_cnt_10d": eff_cnt_10d, "eff_cnt_20d": eff_cnt_20d, "pw_cnt_10d": pw_cnt_10d, "pw_cnt_20d": pw_cnt_20d,
        "is_centipede_habit": is_habit, "centipede_label": cent_label, "bad_upper_wick": bad_up, "bad_lower_wick": bad_dn,
        "bad_lower_wick_needle": bad_dn_needle, "unrepaired_pinwheel_5d": unrep_pw, "excessive_wick_10d": excessive_wick,
        "candle_clean_score": round(_clip(clean, 0.0, 100.0), 1),
    }


def detect_symmetric_distribution(
    o: Sequence[float], h: Sequence[float], l: Sequence[float],
    c: Sequence[float], v: Sequence[float], idx: int,
    is_20cm: bool = False, dates: Optional[Sequence[str]] = None,
) -> Dict[str, Any]:
    """对称派发冷却算子：DIST_KEY_K（20日冷却）与 REVERSE_DOUBLE_CANNON（30日硬冷却），零 MA5_VOL。"""
    oa, ha, la, ca, va = _slice_ohlcv(o, h, l, c, v, idx)
    n = ca.size
    if n < 25:
        return {"dist_cool_20d": False, "dist_cool_rem": 0, "dist_date": "", "rev_cannon_cool_30d": False, "rev_cannon_cool_rem": 0, "rev_cannon_date": "", "dist_event_count": 0}
    body_thr, ret_thr, fade_thr = (5.2, 5.5, 8.5) if is_20cm else (4.2, 4.5, 7.0)
    dist_ev: List[Dict[str, Any]] = []
    for t in range(max(20, n - 55), n):
        pc, pv, ot, ht, lt, ct, vt = float(ca[t - 1]), float(va[t - 1]), float(oa[t]), float(ha[t]), float(la[t]), float(ca[t]), float(va[t])
        if pc <= 0.0 or ht <= 0.0 or vt <= 0.0:
            continue
        med20, pk20 = _prior_med_vol(va, t, 20), float(np.nanmax(va[max(0, t - 19) : t + 1]))
        hh60, ll60 = float(np.nanmax(ha[max(0, t - 59) : t + 1])), float(np.nanmin(la[max(0, t - 59) : t + 1]))
        hh20, ll20 = float(np.nanmax(ha[max(0, t - 19) : t + 1])), float(np.nanmin(la[max(0, t - 19) : t + 1]))
        if med20 <= 0.0 or pk20 <= 0.0 or ll60 <= 0.0 or ll20 <= 0.0:
            continue
        pos60, run60, run20 = (ht - ll60) / max(hh60 - ll60, EPS), (hh60 / ll60 - 1.0) * 100.0, (hh20 / ll20 - 1.0) * 100.0
        rv20, rv1, v_pk20 = vt / med20, (vt / pv if pv > 0.0 else 1.0), vt / pk20
        if not (pos60 >= 0.72 and (run60 >= 30.0 or run20 >= 20.0) and rv20 >= 1.55 and (v_pk20 >= 0.65 or rv1 >= 1.30)):
            continue
        ret, body_pct, fade_pct = (ct / pc - 1.0) * 100.0, ((ct - ot) / pc) * 100.0, ((ht - ct) / ht) * 100.0
        clv, is_yin = _bar_clv(ot, ht, lt, ct, ret), (ct < ot)
        if (is_yin and (body_pct <= -body_thr or ret <= -ret_thr) and clv <= 0.40) or (fade_pct >= fade_thr and clv <= 0.38 and (is_yin or rv20 >= 2.50)):
            dist_ev.append({"t": t, "hi": ht, "lo": lt, "vol": vt, "date": str(dates[t]) if dates is not None and t < len(dates) else ""})

    rev_active, rev_rem, rev_date = False, 0, ""
    for i in range(len(dist_ev) - 1):
        e1, e2 = dist_ev[i], dist_ev[i + 1]
        gap, mid_v, pk_v = e2["t"] - e1["t"] - 1, va[e1["t"] + 1 : e2["t"]], max(e1["vol"], e2["vol"])
        if not (1 <= gap <= 12) or mid_v.size == 0 or pk_v <= 0.0 or float(np.mean(mid_v)) / pk_v > 0.80:
            continue
        b_lo, b_hi = float(np.nanmin(la[e1["t"] : e2["t"] + 1])), float(np.nanmax(ha[e1["t"] : e2["t"] + 1]))
        if b_lo <= 0.0 or (b_hi / b_lo - 1.0) > 0.45 or e2["hi"] < e1["lo"] * 0.90 or (age := (n - 1) - e2["t"]) > 30:
            continue
        relieved, shrink_days = False, 0
        for j in range(e2["t"] + 1, n):
            if _prior_med_vol(va, j, 20) > 0.0 and float(va[j]) <= pk_v * 0.55 and float(ca[j]) >= b_lo * 0.95:
                shrink_days += 1
            if shrink_days >= 3:
                rv1_j = float(va[j]) / max(float(va[j - 1]), EPS)
                clv_j = _bar_clv(float(oa[j]), float(ha[j]), float(la[j]), float(ca[j]), float(ca[j] / ca[j - 1] - 1.0))
                if float(ca[j]) > b_hi and float(ca[j]) > float(oa[j]) and clv_j >= 0.60 and rv1_j >= 1.20:
                    relieved = True
                    break
        if not relieved:
            rev_active, rev_rem, rev_date = True, max(0, 30 - age), e2["date"]

    dist_active, dist_rem, dist_date = False, 0, ""
    for ev in reversed(dist_ev):
        if (age := (n - 1) - ev["t"]) > 20:
            continue
        reclaimed = any(
            float(ca[j]) > ev["hi"] and float(ca[j]) > float(oa[j])
            and _bar_clv(float(oa[j]), float(ha[j]), float(la[j]), float(ca[j]), float(ca[j] / ca[j - 1] - 1.0)) >= 0.60
            and float(va[j]) / max(float(va[j - 1]), EPS) >= 1.15
            for j in range(ev["t"] + 1, n)
        )
        if not reclaimed:
            dist_active, dist_rem, dist_date = True, max(0, 20 - age), ev["date"]
            break

    return {
        "dist_cool_20d": dist_active, "dist_cool_rem": dist_rem, "dist_date": dist_date,
        "rev_cannon_cool_30d": rev_active, "rev_cannon_cool_rem": rev_rem, "rev_cannon_date": rev_date,
        "dist_event_count": len(dist_ev),
    }


def classify_turnover_regime(
    o: Sequence[float], h: Sequence[float], l: Sequence[float],
    c: Sequence[float], v: Sequence[float], turn_pct: Optional[Sequence[float]],
    idx: int, is_20cm: bool = False, yellow_t: Optional[float] = None,
) -> Dict[str, Any]:
    """分级「天量派发」：拆分 高位天量派发(硬红灯) / 高位换手过热(橙警) / 低位换手激活(不误杀)。"""
    res = {"regime": "NORMAL", "label": "", "is_high_dist": False, "is_overheat": False, "is_low_activate": False, "turn_1d_pct": None, "turn_10d_pct": None}
    if turn_pct is None or idx < 1:
        return res
    oa, ha, la, ca, _ = _slice_ohlcv(o, h, l, c, v, idx)
    ta = np.asarray(turn_pct[: int(idx) + 1], dtype=np.float64)
    if (n := min(ca.size, ta.size)) < 2:
        return res
    t1d = float(ta[n - 1])
    t10_sl = ta[max(0, n - 10) : n]
    t10d = float(np.nansum(t10_sl)) if np.any(np.isfinite(t10_sl)) else float("nan")
    res["turn_1d_pct"] = round(t1d, 2) if math.isfinite(t1d) else None
    res["turn_10d_pct"] = round(t10d, 2) if math.isfinite(t10d) else None
    if not (math.isfinite(t1d) or math.isfinite(t10d)):
        return res

    t1d_hi, t10d_hi, t1d_warm = (25.0, 180.0, 20.0) if is_20cm else (18.0, 130.0, 14.0)
    c_now, pc, ot, ht, lt = float(ca[n - 1]), float(ca[n - 2]), float(oa[n - 1]), float(ha[n - 1]), float(la[n - 1])
    if pc <= 0.0 or ht <= 0.0:
        return res
    s60 = max(0, n - 60)
    hh60, ll60 = float(np.nanmax(ha[s60:n])), float(np.nanmin(la[s60:n]))
    pos60 = (c_now - ll60) / max(hh60 - ll60, EPS) if hh60 > ll60 else 0.5
    gain60 = (c_now / max(ll60, EPS) - 1.0) * 100.0 if ll60 > 0.0 else 0.0
    bias_y = ((c_now / yellow_t - 1.0) * 100.0) if (yellow_t is not None and math.isfinite(yellow_t) and yellow_t > 0.0) else 0.0

    is_high, is_low = (pos60 >= 0.70 or gain60 >= 30.0 or bias_y >= 12.0), (pos60 < 0.60 and gain60 < 25.0 and bias_y < 10.0)
    day_r, lim_r = (c_now / pc - 1.0), (0.192 if is_20cm else 0.095)
    is_zt = day_r >= lim_r and c_now >= ht - 1e-4
    is_zb = ((ht / pc - 1.0) >= lim_r) and (not is_zt)
    clv, fade = _bar_clv(ot, ht, lt, c_now, day_r * 100.0), ((ht - c_now) / pc) * 100.0
    is_dist_bar = (c_now < ot) or (fade >= (6.5 if is_20cm else 5.0)) or (clv <= 0.45) or is_zb
    is_strong_yang = (c_now > ot) and (clv >= 0.65) and (not is_zb)

    huge_t1, huge_t10 = (math.isfinite(t1d) and t1d >= t1d_hi), (math.isfinite(t10d) and t10d >= t10d_hi)
    huge_turn = huge_t1 or huge_t10
    extreme_mid_dist = (not is_low) and math.isfinite(t1d) and t1d >= t1d_hi * 1.40 and (c_now < ot or clv <= 0.40 or is_zb)

    if (is_high and huge_turn and (is_dist_bar or (math.isfinite(t10d) and t10d >= t10d_hi * 1.15))) or extreme_mid_dist:
        res.update(regime="HIGH_DIST", label="高位天量派发", is_high_dist=True)
    elif (is_high and (huge_turn or (math.isfinite(t1d) and t1d >= t1d_warm))) or ((not is_low) and huge_t1 and is_strong_yang):
        res.update(regime="HIGH_OVERHEAT", label="高位换手过热", is_overheat=True)
    elif is_low and math.isfinite(t1d) and t1d >= t1d_warm and c_now > ot and clv >= 0.70 and (not is_zb):
        res.update(regime="LOW_ACTIVATE", label="低位换手激活", is_low_activate=True)
    return res
