# -*- coding: utf-8 -*-
"""tools/selection_hygiene.py · 选股引擎纯标准库因果排雷与结构校验（零 numpy / 零 MA5_VOL）。

职责：
  1. 纯 Python 标准库实现与主风控同口径的严格因果检测（仅看 [:idx+1]，零未来函数）：
     - 反向重炮30d冷却（高位双派发重炮夹缩量反抽）与 高位派发20d冷却；
     - 20日惯犯蜈蚣（高位蜈蚣出货 / 蜈蚣做T）+ 10日 C_tight 锯齿 + 5日未收复异常针（小十字星豁免）；
     - 位置×量价分级换手（高位天量派发 / 高位换手过热 / 低位换手激活）；
     - 上方筹码套牢流 OVERHEAD_V20（> 6.0 告警）；
     - 真 N 型结构（实体主峰 + 放量关键K或放量推升波段 + 缩量回踩）与 紧致箱体（<=14%/18%）；
     - K线干净度（0–100）。
  2. 当 score/latest.json 已有同一标的记录（score_rec）时，无缝并入其已算好的排雷/DNA 状态，
     确保规则选股、个股打分与形态筛查三处风控完全同源。
"""
from __future__ import annotations

import math
from typing import Any, Dict, List, Optional, Sequence


def is_20cm_code(code: str) -> bool:
    c6 = str(code or "").strip().split(".")[0]
    return len(c6) == 6 and c6.isdigit() and (c6.startswith(("30", "68", "8", "4", "92")))


def _mean(xs: Sequence[float]) -> float:
    return (sum(xs) / float(len(xs))) if xs else 0.0


def _std(xs: Sequence[float]) -> float:
    n = len(xs)
    if n < 2:
        return 0.0
    m = sum(xs) / float(n)
    return math.sqrt(sum((x - m) ** 2 for x in xs) / float(n - 1))


def _pos_60d(highs: Sequence[float], lows: Sequence[float], close_val: float, idx: int) -> tuple[float, float]:
    lo_s = max(0, idx - 59)
    hh60 = max(highs[lo_s : idx + 1])
    ll60 = min(lows[lo_s : idx + 1])
    pos = (close_val - ll60) / max(hh60 - ll60, 1e-8) if hh60 > ll60 else 0.5
    runup = (hh60 / ll60 - 1.0) * 100.0 if ll60 > 0 else 0.0
    return pos, runup


def _compute_overhead_v20(
    opens: Sequence[float], highs: Sequence[float], lows: Sequence[float],
    closes: Sequence[float], vols: Sequence[float], idx: int,
) -> Optional[float]:
    if idx < 22:
        return None
    pct = [0.0] * (idx + 1)
    for t in range(1, idx + 1):
        if closes[t - 1] > 0:
            pct[t] = (closes[t] / closes[t - 1] - 1.0) * 100.0
    total = 0.0
    start_t = max(1, idx - 20)
    for t in range(start_t, idx):  # 严格不含当日 idx（REF(SUM(FS,20),1)）
        pc = closes[t - 1]
        if pc <= 0:
            continue
        w45 = max(1, t - 44)
        pm, ps = _mean(pct[w45 : t + 1]), _std(pct[w45 : t + 1])
        ret_z = ((pct[t] - pm) / ps) if ps > 1e-9 else 0.0
        vm45 = _mean(vols[w45 : t + 1])
        vr = vols[t] / max(vm45, 1.0)
        w20 = max(0, t - 19)
        hh20, ll20 = max(highs[w20 : t + 1]), min(lows[w20 : t + 1])
        top_prox = (highs[t] - ll20) / (hh20 - ll20 + 0.001)
        fs = 0.0
        if opens[t] > closes[t] and closes[t] < pc:
            fs += top_prox * vr * max(0.0, -ret_z)
        if opens[t] > closes[t] and closes[t] >= pc:
            fs += top_prox * vr * ((opens[t] - closes[t]) / pc * 100.0) * 0.5
        total += fs
    return round(total, 3)


def _diagnose_candles(
    opens: Sequence[float], highs: Sequence[float], lows: Sequence[float],
    closes: Sequence[float], vols: Sequence[float], idx: int, is_20cm: bool,
) -> Dict[str, Any]:
    mult = 1.5 if is_20cm else 1.0
    c_tight_10d = eff_5d = eff_10d = eff_20d = pw_10d = pw_20d = 0
    bad_wick_flags: List[str] = []
    pen_10d = 0.0
    win_start = max(20, idx - 19)
    for t in range(win_start, idx + 1):
        pc = closes[t - 1]
        hi, lo, op, cl, vv = highs[t], lows[t], opens[t], closes[t], vols[t]
        if pc <= 0 or hi <= lo:
            continue
        v20 = _mean(vols[t - 20 : t])  # 严格不含当日
        if v20 <= 0:
            continue
        rng_p = (hi - lo) / pc
        up_p = (hi - max(op, cl)) / pc
        dn_p = (min(op, cl) - lo) / pc
        body_p = abs(cl - op) / pc
        sh_ratio = (up_p + dn_p) / max(rng_p, 1e-9)
        vr20 = vv / v20
        rv1 = (vv / vols[t - 1]) if vols[t - 1] > 0 else 1.0
        is_small_doji = (rng_p < 0.032 * mult and body_p < 0.015 * mult and vr20 < 1.15)
        is_ctight = (
            rng_p >= 0.035 * mult
            and (max(up_p, dn_p) >= 0.025 * mult or (up_p + dn_p) >= 0.0375 * mult)
            and sh_ratio >= 0.55
            and vr20 >= 0.85
        )
        is_pinwheel = (
            not is_small_doji
            and rng_p >= 0.050 * mult
            and up_p >= 0.020 * mult
            and dn_p >= 0.020 * mult
            and sh_ratio >= 0.65
            and body_p / max(rng_p, 1e-9) <= 0.35
            and (vr20 >= 1.00 or rv1 >= 1.25)
        )
        is_eff = is_ctight or is_pinwheel
        if is_eff:
            eff_20d += 1
            if t >= idx - 9:
                eff_10d += 1
                pen_10d += 14.0 if is_pinwheel else 10.0
            if t >= idx - 4:
                eff_5d += 1
        if t >= idx - 9 and is_ctight:
            c_tight_10d += 1
        if is_pinwheel:
            pw_20d += 1
            if t >= idx - 9:
                pw_10d += 1
        # 近 5 日未收复单日异常影线/大风车（收复即清零）
        if t >= idx - 4 and not is_small_doji:
            reclaimed_hi = any(closes[k] >= hi * 0.995 for k in range(t + 1, idx + 1))
            if is_pinwheel and not reclaimed_hi and "单日异常大风车" not in bad_wick_flags:
                bad_wick_flags.append("单日异常大风车")
                pen_10d += 18.0
            elif up_p >= 0.038 * mult and up_p > max(body_p * 1.4, 0.018 * mult) and vr20 >= 1.10 and not reclaimed_hi:
                if "避雷针长上影" not in bad_wick_flags:
                    bad_wick_flags.append("避雷针长上影")
                    pen_10d += 18.0
            elif dn_p >= 0.042 * mult and dn_p > max(body_p * 1.5, 0.020 * mult) and vr20 >= 1.25 and cl <= pc * 0.99:
                if "异常下插针" not in bad_wick_flags:
                    bad_wick_flags.append("异常下插针")
                    pen_10d += 14.0

    pos60, runup60 = _pos_60d(highs, lows, closes[idx], idx)
    cent_score = min(100, c_tight_10d * 20)
    is_cent = cent_score >= 80
    is_habit = bool(eff_10d >= 4 or eff_5d >= 3 or (eff_20d >= 6 and eff_10d >= 3) or pw_10d >= 3 or (pw_20d >= 4 and pw_10d >= 2))
    cent_label = ""
    if is_habit:
        cent_label = "高位蜈蚣出货" if (pos60 >= 0.65 or runup60 >= 25.0) else "蜈蚣做T"
    clean_score = max(0.0, min(100.0, 100.0 - pen_10d - (25.0 if is_habit else 0.0)))
    return {
        "centipede_score": cent_score,
        "is_centipede": is_cent,
        "is_centipede_habit": is_habit,
        "centipede_label": cent_label,
        "bad_wick_flags": bad_wick_flags,
        "has_bad_wick_5d": bool(bad_wick_flags),
        "candle_clean_score": round(clean_score, 1),
    }


def _detect_distribution(
    opens: Sequence[float], highs: Sequence[float], lows: Sequence[float],
    closes: Sequence[float], vols: Sequence[float], idx: int, is_20cm: bool,
) -> Dict[str, Any]:
    mult = 1.5 if is_20cm else 1.0
    dist_idx: List[int] = []
    start_t = max(20, idx - 35)
    for t in range(start_t, idx + 1):
        pc = closes[t - 1]
        if pc <= 0:
            continue
        v20 = _mean(vols[t - 20 : t])
        vprev = vols[t - 1]
        if v20 <= 0 or vprev <= 0:
            continue
        pos, runup = _pos_60d(highs, lows, max(opens[t], highs[t]), t)
        if not (pos >= 0.65 and runup >= 25.0):
            continue
        ret = (closes[t] / pc - 1.0) * 100.0
        body_drop = (opens[t] - closes[t]) / pc * 100.0
        up_p = (highs[t] - max(opens[t], closes[t])) / pc * 100.0
        vr20, vr1 = vols[t] / v20, vols[t] / vprev
        heavy_bear = (ret <= -4.5 * mult or body_drop >= 5.0 * mult) and (vr20 >= 1.60 or vr1 >= 1.50)
        heavy_stall = (up_p >= 4.0 * mult and closes[t] < opens[t] and vr20 >= 2.0)
        if heavy_bear or heavy_stall:
            dist_idx.append(t)

    dist_cool = False
    for t in reversed(dist_idx):
        if idx - t > 20:
            break
        peak_ref = max(opens[t], highs[t]) * 0.995
        if not any(closes[k] >= peak_ref for k in range(t + 1, idx + 1)):
            dist_cool = True
            break

    rev_cannon = False
    for j in range(len(dist_idx) - 1, 0, -1):
        t2 = dist_idx[j]
        if idx - t2 > 30:
            break
        for i in range(j - 1, -1, -1):
            t1 = dist_idx[i]
            gap = t2 - t1
            if gap < 2 or gap > 12:
                continue
            mid_v = _mean(vols[t1 + 1 : t2])
            if mid_v < 0.85 * min(vols[t1], vols[t2]):
                peak_ref = max(highs[t1], highs[t2]) * 0.995
                if not any(closes[k] >= peak_ref for k in range(t2 + 1, idx + 1)):
                    rev_cannon = True
                    break
        if rev_cannon:
            break

    return {"dist_cool_20d": dist_cool, "rev_cannon_cool_30d": rev_cannon}


def _classify_turnover(
    opens: Sequence[float], highs: Sequence[float], lows: Sequence[float],
    closes: Sequence[float], vols: Sequence[float], float_shares: float, idx: int,
) -> tuple[str, str]:
    if float_shares <= 0 or idx < 10:
        return "", ""
    t1d = vols[idx] / float_shares
    t10d = sum(vols[max(0, idx - 9) : idx + 1]) / float_shares
    if t1d < 0.15 and t10d < 1.20:
        return "", ""
    pos60, runup60 = _pos_60d(highs, lows, closes[idx], idx)
    pc = closes[idx - 1]
    ret = (closes[idx] / pc - 1.0) * 100.0 if pc > 0 else 0.0
    up_ratio = (highs[idx] - max(opens[idx], closes[idx])) / max(highs[idx] - lows[idx], 1e-8)
    weak_close = (closes[idx] < opens[idx]) or (ret < 2.0) or (up_ratio >= 0.40)
    if pos60 >= 0.65 and runup60 >= 30.0:
        if (t1d >= 0.20 or t10d >= 1.50) and weak_close:
            return "HIGH_DIST", "高位天量派发"
        if t1d >= 0.15 or t10d >= 1.20:
            return "HIGH_OVERHEAT", "高位换手过热"
    elif pos60 <= 0.45 and runup60 < 25.0 and closes[idx] >= opens[idx] and ret >= 2.0 and up_ratio < 0.35:
        return "LOW_ACTIVATE", "低位换手激活"
    return "", ""


def _evaluate_structure(
    opens: Sequence[float], highs: Sequence[float], lows: Sequence[float],
    closes: Sequence[float], vols: Sequence[float], idx: int, is_20cm: bool,
) -> Dict[str, Any]:
    if idx < 25:
        return {"has_valid_n_structure": False, "is_tight_box": False, "structure_type": "样本不足"}
    w0 = max(0, idx - 34)
    # 实体主峰（避开孤立避雷针）
    peak_i = w0
    peak_val = max(opens[w0], closes[w0])
    for t in range(w0 + 1, idx + 1):
        sb = max(opens[t], closes[t])
        if sb >= peak_val:
            peak_val, peak_i = sb, t
    trough_start = max(0, peak_i - 25)
    trough_val = min(lows[trough_start : peak_i + 1])
    rally_pct = (peak_val / trough_val - 1.0) * 100.0 if trough_val > 0 else 0.0
    pb_days = idx - peak_i
    pb_pct = (1.0 - closes[idx] / peak_val) * 100.0 if peak_val > 0 else 0.0

    # 关键K放量或持续推升放量 + 回踩缩量
    has_keyk = False
    for t in range(max(1, trough_start), peak_i + 1):
        pc = closes[t - 1]
        if pc <= 0 or vols[t - 1] <= 0:
            continue
        ret_t = (closes[t] / pc - 1.0) * 100.0
        v20_t = _mean(vols[max(0, t - 20) : t])
        if closes[t] >= opens[t] and ret_t >= (3.2 if not is_20cm else 4.5) and (vols[t] >= 1.40 * vols[t - 1] or (v20_t > 0 and vols[t] >= 1.50 * v20_t)):
            has_keyk = True
            break
    rally_v = _mean(vols[max(0, peak_i - 10) : peak_i + 1])
    base_v = _mean(vols[max(0, peak_i - 25) : max(1, peak_i - 10)])
    pb_v = _mean(vols[peak_i + 1 : idx + 1]) if pb_days >= 1 else vols[idx]
    smooth_rally_ok = (rally_pct >= 10.0 and base_v > 0 and rally_v >= 1.15 * base_v and pb_v <= 0.72 * rally_v)
    vol_shrink_ok = (rally_v <= 0) or (pb_v <= 0.85 * rally_v) or (vols[idx] <= 0.80 * rally_v)

    valid_n = bool(
        (has_keyk or smooth_rally_ok)
        and rally_pct >= 9.0
        and 1 <= pb_days <= 22
        and -1.0 <= pb_pct <= (26.0 if is_20cm else 20.0)
        and vol_shrink_ok
    )
    # 紧致箱体（砖形图/B3允许）：近15日区间振幅<=14%（20cm<=18%）
    b0 = max(0, idx - 14)
    bh, bl = max(highs[b0 : idx + 1]), min(lows[b0 : idx + 1])
    box_amp = (bh / bl - 1.0) * 100.0 if bl > 0 else 99.0
    tight_box = bool((not valid_n) and box_amp <= (18.0 if is_20cm else 14.0))
    st_type = "真N型回踩" if valid_n else ("紧致箱体" if tight_box else "无结构降级")
    return {"has_valid_n_structure": valid_n, "is_tight_box": tight_box, "structure_type": st_type}


def evaluate_selection_hygiene(
    dates: Sequence[str], opens: Sequence[float], highs: Sequence[float],
    lows: Sequence[float], closes: Sequence[float], vols: Sequence[float],
    *, float_shares: float = 0.0, code: str = "", score_rec: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """严格因果综合体检（纯标准库，自动融合 score_rec 已有排雷字段）。"""
    _ = dates
    idx = len(closes) - 1
    is20 = is_20cm_code(code)
    cdl = _diagnose_candles(opens, highs, lows, closes, vols, idx, is20)
    dist = _detect_distribution(opens, highs, lows, closes, vols, idx, is20)
    ov20 = _compute_overhead_v20(opens, highs, lows, closes, vols, idx)
    ov_hi = bool(ov20 is not None and ov20 > 6.0)
    t_reg, t_lbl = _classify_turnover(opens, highs, lows, closes, vols, float_shares, idx)
    st = _evaluate_structure(opens, highs, lows, closes, vols, idx, is20)

    # 融合 score/latest.json 的 SSOT 排雷结果（若存在）
    sr = score_rec if isinstance(score_rec, dict) else {}
    sr_rflags = set(sr.get("risk_flags") or ()) if isinstance(sr.get("risk_flags"), list) else set()
    rev_c30 = bool(dist["rev_cannon_cool_30d"] or sr.get("rev_cannon_cool_30d") or ("反向重炮30d冷却" in sr_rflags))
    dist_c20 = bool(
        dist["dist_cool_20d"] or sr.get("dist_cool_20d") or sr.get("p02_s1_cool_20d")
        or ("高位派发20d冷却" in sr_rflags) or ("出货冷却期" in sr_rflags)
    )
    s1_bear_3d = bool(
        sr.get("p02_s2_cool_10d") or sr.get("p02_s4_double_top_yin") or sr.get("p02_hard_red")
        or ({"高位放量长阴", "高位放量滞涨", "弱板孤立暴涨", "近5日炸板", "连板妖股防A杀", "短期A杀中"} & sr_rflags)
    )
    is_habit = bool(cdl["is_centipede_habit"] or sr.get("is_centipede_habit"))
    is_cent = bool(cdl["is_centipede"] or sr.get("is_centipede"))
    cent_lbl = str(sr.get("centipede_label") or cdl["centipede_label"] or ("蜈蚣图" if is_cent else ""))
    if sr.get("turn_regime"):
        t_reg = str(sr.get("turn_regime") or t_reg)
        t_lbl = str(sr.get("turn_regime_label") or t_lbl)
    if sr.get("overhead_v20") is not None:
        try:
            ov20 = round(float(sr["overhead_v20"]), 3)
            ov_hi = bool(sr.get("overhead_high") or ov20 > 6.0)
        except (TypeError, ValueError):
            pass
    dna_tox = sr.get("dna_r3_tox")
    dna_block = bool(dna_tox is not None and float(dna_tox) >= 0.85)
    # 3/4 阴量假突破（近3日未收复 + score_rec 双源）
    is_34_yin = False
    for t in range(max(2, idx - 2), idx + 1):
        if (
            closes[t - 2] > 0 and vols[t - 1] > 0
            and ((closes[t - 1] / closes[t - 2] - 1.0) * 100.0 >= 3.0)
            and closes[t - 1] > opens[t - 1]
            and closes[t] < opens[t]
            and vols[t] > 0.75 * vols[t - 1]
            and not any(closes[k] >= max(opens[t], highs[t]) * 0.995 for k in range(t + 1, idx + 1))
        ):
            is_34_yin = True
            break
    f17_block = bool(sr.get("f17_yin34_locked_3d") or is_34_yin or ("突破口3/4阴量假突破" in sr_rflags))
    # 近15日高位放量长阴（S1 大绿帽硬阻断，与完美图 15 日冷却口径一致）
    s1_local = False
    m_s1 = 1.5 if is20 else 1.0
    for t in range(max(20, idx - 14), idx + 1):
        pc = closes[t - 1]
        if pc <= 0:
            continue
        v20_t = _mean(vols[t - 20 : t])
        if v20_t <= 0:
            continue
        pos_t, run_t = _pos_60d(highs, lows, max(opens[t], highs[t]), t)
        ret_t = (closes[t] / pc - 1.0) * 100.0
        body_drop_t = (opens[t] - closes[t]) / pc * 100.0
        if pos_t >= 0.58 and run_t >= 15.0 and (ret_t <= -4.0 * m_s1 or body_drop_t >= 4.5 * m_s1) and (vols[t] / v20_t >= 1.35):
            if not any(closes[k] >= max(opens[t], highs[t]) * 0.995 for k in range(t + 1, idx + 1)):
                s1_local = True
                break
    p02_block = bool(s1_bear_3d or s1_local)
    not_dbl60 = True
    if idx >= 19 and closes[idx] > 0:
        ll60 = min(x for x in lows[max(0, idx - 59) : idx + 1] if x > 0)
        not_dbl60 = (closes[idx] / ll60) < 2.0

    hard_reasons: List[str] = []
    for cond, lbl in (
        (rev_c30, "反向重炮30d冷却"),
        (dist_c20, "高位派发20d冷却"),
        (t_reg == "HIGH_DIST", "高位天量派发"),
        (is_habit or is_cent, cent_lbl or "蜈蚣图"),
        (dna_block, "独立恶庄高危"),
        (f17_block, "假突破阴"),
        (p02_block and not (rev_c30 or dist_c20), "出货冷却期"),
        (not not_dbl60, "60日翻倍高位"),
    ):
        if cond and lbl not in hard_reasons:
            hard_reasons.append(lbl)

    warn_reasons: List[str] = list(cdl["bad_wick_flags"])
    if ov_hi:
        warn_reasons.append("上方重套牢")
    if t_reg == "HIGH_OVERHEAT":
        warn_reasons.append("高位换手过热")

    return {
        "hygiene_ok": len(hard_reasons) == 0,
        "hard_reasons": hard_reasons,
        "warn_reasons": warn_reasons,
        "hygiene_flags": hard_reasons + [w for w in warn_reasons if w not in hard_reasons],
        "rev_cannon_cool_30d": rev_c30,
        "dist_cool_20d": dist_c20,
        "is_centipede": is_cent,
        "is_centipede_habit": is_habit,
        "centipede_label": cent_lbl,
        "turn_regime": t_reg,
        "turn_regime_label": t_lbl,
        "overhead_v20": ov20,
        "overhead_high": ov_hi,
        "dna_tox_block": dna_block,
        "has_bad_wick_5d": cdl["has_bad_wick_5d"],
        "candle_clean_score": cdl["candle_clean_score"],
        **st,
    }
