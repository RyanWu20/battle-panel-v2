# -*- coding: utf-8 -*-
"""
职责：
    纯量价结构洁净度与对称派发共享算子库主入口（SSOT）：聚合 `hygiene_core.py` 基础风控
    算子，并提供真实 N 型/紧致箱体与关键 K 成本锚识别 `evaluate_n_structure_and_anchor`、
    五维美学重构 `compute_purified_5d_aesthetics` 及完美图「木桶短板 + 顶部稀缺渐近防打表」
    评分提纯 `purify_perfect_chart_score`。

设计初心：
    1. 与 `hygiene_core.py` 分层解耦，严格控制在 300 行以内，全程零 MA5_VOL、物理截断零泄漏；
    2. 对外统一导出完整 `__all__`，供 `tools/perfect_chart/features.py`、`perfect_chart_engine.py`、
       `stock_score_engine.py` 及 `夏天-activity/工具/chart_hygiene_lib.py` 单点消费。

数据源与口径：
    输入前复权 OHLCV 与百分比换手率 `turn_pct`，入口严格切片至 `[:idx + 1]`。

上下游调用关系：
    - 上游：`tools/perfect_chart/hygiene_core.py`。
    - 下游：完美图引擎、个股打分引擎及工作区 `chart_hygiene_lib.py` 桥接。
"""
from __future__ import annotations

import math
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np

import importlib.util
from pathlib import Path

try:
    from tools.perfect_chart.hygiene_core import (
        EPS, _bar_clv, _clip, _prior_med_vol, _slice_ohlcv, anchored_vwap_qfq,
        classify_turnover_regime, compute_overhead_v20_at, detect_symmetric_distribution,
        diagnose_candles_and_centipede, is_20cm_stock,
    )
except ImportError:
    _core_path = Path(__file__).resolve().parent / "hygiene_core.py"
    _cspec = importlib.util.spec_from_file_location("_panel_v2_pc_hygiene_core", str(_core_path))
    assert _cspec is not None and _cspec.loader is not None
    _cmod = importlib.util.module_from_spec(_cspec)
    _cspec.loader.exec_module(_cmod)
    EPS, _bar_clv, _clip, _prior_med_vol, _slice_ohlcv = _cmod.EPS, _cmod._bar_clv, _cmod._clip, _cmod._prior_med_vol, _cmod._slice_ohlcv
    anchored_vwap_qfq, classify_turnover_regime = _cmod.anchored_vwap_qfq, _cmod.classify_turnover_regime
    compute_overhead_v20_at, detect_symmetric_distribution = _cmod.compute_overhead_v20_at, _cmod.detect_symmetric_distribution
    diagnose_candles_and_centipede, is_20cm_stock = _cmod.diagnose_candles_and_centipede, _cmod.is_20cm_stock

__all__ = [
    "is_20cm_stock",
    "anchored_vwap_qfq",
    "compute_overhead_v20_at",
    "diagnose_candles_and_centipede",
    "detect_symmetric_distribution",
    "evaluate_n_structure_and_anchor",
    "classify_turnover_regime",
    "compute_purified_5d_aesthetics",
    "purify_perfect_chart_score",
    "evaluate_full_hygiene",
    "HARD_DIRTY_FLAGS",
    "SOFT_WICK_FLAGS",
]

HARD_DIRTY_FLAGS = frozenset({
    "高位蜈蚣出货", "蜈蚣做T", "反向重炮30d冷却", "高位派发20d冷却", "高位天量派发",
    "S1大绿帽冷却", "双头巨阴", "对称下跌飞刀", "放量破坑沿", "3/4阴量",
})
SOFT_WICK_FLAGS = frozenset({"避雷针长上影", "异常下插针", "单日异常大风车", "死鱼盘"})


def evaluate_n_structure_and_anchor(
    o: Sequence[float], h: Sequence[float], l: Sequence[float],
    c: Sequence[float], v: Sequence[float], idx: int,
    is_20cm: bool = False, dates: Optional[Sequence[str]] = None,
    white_t: Optional[float] = None, yellow_t: Optional[float] = None, white_slope_5d: float = 0.0,
    is_centipede_habit: bool = False, has_hard_dist: bool = False, has_wick_issue: bool = False,
) -> Dict[str, Any]:
    """真实 N 型波段、主力关键 K 成本锚（Anchored VWAP）、紧致箱体与底部真 N 通道判定。"""
    oa, ha, la, ca, va = _slice_ohlcv(o, h, l, c, v, idx)
    n = ca.size
    if n < 25:
        return {
            "has_valid_n_structure": False, "has_tight_box": False, "has_key_k_anchor": False,
            "has_bottom_key_k_30d": False, "bottom_true_n_ok": False, "structure_type": "无结构降级",
            "key_k_anchor_idx": None, "key_k_anchor_date": "", "anchored_vwap": None,
            "dist_avwap_pct": None, "wave_a_pct": 0.0, "retrace_ratio": 1.0,
            "box15_width_pct": 30.0, "n_structure_score": 30.0,
        }

    s_kk = max(20, n - 45)
    zt_thr, min_ret, min_body = (19.2, 5.4, 4.0) if is_20cm else (9.5, 4.8, 3.2)
    kk_list: List[Dict[str, Any]] = []
    for t in range(s_kk, n):
        pc, pv, ot, ht, lt, ct, vt = float(ca[t - 1]), float(va[t - 1]), float(oa[t]), float(ha[t]), float(la[t]), float(ca[t]), float(va[t])
        if pc <= 0.0 or vt <= 0.0 or ht <= 0.0 or (med20 := _prior_med_vol(va, t, 20)) <= 0.0:
            continue
        rv20, rv1 = vt / med20, (vt / pv if pv > 0.0 else 1.0)
        s60 = max(0, t - 60)
        ll60, hh60 = (float(np.nanmin(la[s60:t])) if t > s60 else lt), (float(np.nanmax(ha[s60:t])) if t > s60 else ht)
        ll20, hh20 = float(np.nanmin(la[max(0, t - 20) : t])), float(np.nanmax(ha[max(0, t - 20) : t]))
        ext60, run20 = pc / max(ll60, EPS), (hh20 / max(ll20, EPS) - 1.0) * 100.0
        pos60_p = (pc - ll60) / max(hh60 - ll60, EPS) if hh60 > ll60 else 0.5
        is_bot = (pos60_p <= 0.45) or (ext60 <= 1.25)
        if not (is_bot or (ext60 <= 1.65 and run20 <= 38.0)):
            continue
        ret, body_pct = (ct / pc - 1.0) * 100.0, ((ct - ot) / pc) * 100.0
        clv = _bar_clv(ot, ht, lt, ct, ret)
        is_zt = ret >= zt_thr and clv >= 0.90
        hit = (
            (is_zt and rv20 >= 2.20)
            or (ct > ot and ret >= min_ret and body_pct >= min_body and clv >= 0.60 and rv1 >= 1.40 and rv20 >= 2.00)
            or (ct > ot and ret >= min_ret and body_pct >= min_body and clv >= 0.60 and rv1 >= 1.15 and rv20 >= 3.50)
            or (is_bot and ct > ot and ret >= 4.0 and body_pct >= 2.8 and clv >= 0.60 and rv1 >= 1.75 and rv20 >= 2.50)
        )
        if (not hit) and t >= s_kk + 1:
            pc_p = float(ca[t - 2]) if t >= 2 else pc
            ret_p = (pc / max(pc_p, EPS) - 1.0) * 100.0
            clv_p = _bar_clv(float(oa[t - 1]), float(ha[t - 1]), float(la[t - 1]), pc, ret_p)
            med20_p = _prior_med_vol(va, t - 1, 20)
            rv20_p = pv / max(med20_p, EPS) if med20_p > 0.0 else 9.9
            zt_shrink_p = ret_p >= zt_thr and clv_p >= 0.90 and (rv20_p <= 1.25 or (t >= 2 and pv < float(va[t - 2])))
            fade_t = ((ht - ct) / ht) * 100.0
            if zt_shrink_p and ct >= ot and ret >= (3.0 if is_20cm else 2.0) and clv >= 0.55 and fade_t <= (7.0 if is_20cm else 5.5) and rv1 >= 1.35 and rv20 >= 1.50:
                hit = True
        if hit:
            kk_list.append({"t": t, "lo": lt, "op": ot, "vol": vt, "is_bot": is_bot, "date": str(dates[t]) if dates is not None and t < len(dates) else ""})

    latest_kk = kk_list[-1] if kk_list else None
    has_bot_kk_30d = any(k["is_bot"] and ((n - 1) - k["t"]) <= 30 for k in kk_list)
    anc_idx = latest_kk["t"] if latest_kk is not None else None
    anc_date = latest_kk["date"] if latest_kk is not None else ""
    avwap = anchored_vwap_qfq(ha, la, ca, va, anc_idx, n - 1) if anc_idx is not None else None
    c_now = float(ca[-1])
    dist_avwap = round((c_now / avwap - 1.0) * 100.0, 2) if (avwap is not None and avwap > 0.0) else None

    # 实体稳健高点定峰，防止单根避雷针上影伪造 A 浪峰
    w_s = max(0, n - 46)
    rob_hi = np.maximum(oa[w_s:n], ca[w_s:n]) + 0.35 * np.maximum(ha[w_s:n] - np.maximum(oa[w_s:n], ca[w_s:n]), 0.0)
    l_seg, v_seg = la[w_s:n], va[w_s:n]
    has_valid_n, wave_a_pct, retrace, vol_shrink_ok, def_hold_ok = False, 0.0, 1.0, False, False
    if len(rob_hi) >= 8:
        pk_rel = int(np.argmax(rob_hi[:-2]))
        tr_rel = int(np.argmin(l_seg[: pk_rel + 1]))
        pk_abs, tr_abs = w_s + pk_rel, w_s + tr_rel
        pk_val, tr_val = float(rob_hi[pk_rel]), max(float(l_seg[tr_rel]), EPS)
        wave_a_pct = (pk_val / tr_val - 1.0) * 100.0
        today_brk = (c_now > float(oa[-1])) and ((c_now / max(float(ca[-2]), EPS) - 1.0) >= 0.03)
        pb_end = len(l_seg) - 1 if (today_brk and pk_rel < len(l_seg) - 2) else len(l_seg)
        pull_lo = float(np.min(l_seg[pk_rel:pb_end]))
        retrace = _clip((pk_val - pull_lo) / max(pk_val - tr_val, EPS), 0.0, 1.5)
        wave_v_pk, pb_v = float(np.max(v_seg[tr_rel : pk_rel + 1])), v_seg[pk_rel + 1 : pb_end]
        vol_shrink_ok = pb_v.size > 0 and wave_v_pk > 0.0 and (float(np.min(pb_v)) / wave_v_pk <= 0.65 or float(np.mean(pb_v)) / wave_v_pk <= 0.78)
        has_wave_kk = any(tr_abs - 2 <= k["t"] <= n - 1 for k in kk_list)
        def_lo = min(latest_kk["lo"], avwap * 0.985) if (latest_kk is not None and avwap is not None) else (latest_kk["lo"] if latest_kk is not None else tr_val * 1.01)
        def_hold_ok = (c_now >= def_lo * 0.985) and (pull_lo >= tr_val * 0.98)
        has_valid_n = bool(wave_a_pct >= (14.0 if is_20cm else 10.0) and 0.20 <= retrace <= 0.78 and (n - 1) - pk_abs >= 2 and vol_shrink_ok and def_hold_ok and has_wave_kk)

    b_s = max(0, n - 16)
    b_hi = float(np.nanmax(ha[b_s : n - 1])) if n - 1 > b_s + 3 else 0.0
    b_lo = max(float(np.nanmin(la[b_s : n - 1])), EPS) if n - 1 > b_s + 3 else 1.0
    box15_w, box_lim = ((b_hi / b_lo - 1.0) * 100.0 if b_hi > 0.0 else 30.0), (18.0 if is_20cm else 14.0)
    has_tight_box = bool(box15_w <= box_lim and (not is_centipede_habit) and (bool(kk_list) or c_now >= b_hi * 0.985))

    wy_near = False
    if yellow_t is not None and math.isfinite(yellow_t) and yellow_t > 0.0:
        w_ok = white_t is not None and math.isfinite(white_t) and white_t > 0.0
        wy_near = (c_now >= yellow_t * 0.99) or (w_ok and white_t >= yellow_t * 0.94 and white_slope_5d > 0.0 and c_now >= white_t * 0.99)
    bottom_true_n = bool(wy_near and has_bot_kk_30d and (has_valid_n or has_tight_box) and (not is_centipede_habit) and (not has_hard_dist) and (not has_wick_issue))

    if has_valid_n:
        n_sc = 72.0 + 14.0 * (1.0 - min(abs(retrace - 0.45) / 0.35, 1.0)) + (8.0 if (dist_avwap is not None and -4.0 <= dist_avwap <= 8.0) else 4.0) + (6.0 if vol_shrink_ok else 0.0)
        stype = "底部真N型" if (bottom_true_n and white_t is not None and yellow_t is not None and white_t <= yellow_t) else "真N型回踩"
    elif has_tight_box:
        n_sc, stype = 64.0 + _clip((box_lim - box15_w) * 1.2, 0.0, 10.0) + (8.0 if latest_kk is not None else 0.0), "紧致箱体"
    else:
        n_sc, stype = min(48.0, 30.0 + (10.0 if latest_kk is not None else 0.0) + (8.0 if wave_a_pct >= 10.0 and def_hold_ok else 0.0)), "无结构降级"

    return {
        "has_valid_n_structure": has_valid_n, "has_tight_box": has_tight_box, "has_key_k_anchor": latest_kk is not None,
        "has_bottom_key_k_30d": has_bot_kk_30d, "bottom_true_n_ok": bottom_true_n, "structure_type": stype,
        "key_k_anchor_idx": anc_idx, "key_k_anchor_date": anc_date, "anchored_vwap": avwap,
        "dist_avwap_pct": dist_avwap, "wave_a_pct": round(wave_a_pct, 2), "retrace_ratio": round(retrace, 3),
        "box15_width_pct": round(box15_w, 2), "n_structure_score": round(_clip(n_sc, 0.0, 100.0), 1),
    }


def compute_purified_5d_aesthetics(
    geo: np.ndarray, candle_diag: Dict[str, Any], n_diag: Dict[str, Any], dist_diag: Dict[str, Any],
    turn_diag: Optional[Dict[str, Any]] = None, ov_diag: Optional[Dict[str, Any]] = None,
) -> Dict[str, float]:
    """重构五维纯量价美学分：趋势双线去虚高、N型关键位与K线干净度改用实证因果算子。"""
    d1 = 42.0 + (14.0 if geo[0] > 0.5 else -12.0) + _clip(float(geo[1]) * 1.8, -12.0, 12.0) + _clip(float(geo[5]) * 14.0, 0.0, 14.0) - (14.0 if geo[6] > 95.0 else 0.0)
    d2 = float(n_diag["n_structure_score"])
    d3 = 45.0 + _clip((float(geo[26]) - 1.0) * 28.0, -25.0, 30.0) + _clip((float(geo[27]) - 1.0) * 18.0, -15.0, 20.0) + _clip(-float(geo[28]) * 18.0, -15.0, 15.0)
    d4 = float(candle_diag["candle_clean_score"])
    d5 = (
        100.0 - (35.0 if dist_diag.get("rev_cannon_cool_30d") else 0.0) - (28.0 if dist_diag.get("dist_cool_20d") else 0.0)
        - (30.0 if candle_diag.get("is_centipede_habit") else 0.0) - (25.0 if (turn_diag and turn_diag.get("is_high_dist")) else 0.0)
        - (16.0 if candle_diag.get("bad_upper_wick") else 0.0) - (14.0 if candle_diag.get("bad_lower_wick") else 0.0)
        - (14.0 if candle_diag.get("unrepaired_pinwheel_5d") else 0.0) - (8.0 if (ov_diag and ov_diag.get("overhead_high")) else 0.0)
        - 25.0 * float(geo[43]) - 18.0 * float(geo[42]) - 18.0 * float(geo[44]) - 14.0 * float(geo[45]) - 22.0 * float(geo[46]) - 22.0 * float(geo[47]) - 14.0 * float(geo[41])
    )
    return {k: round(_clip(v, 0.0, 100.0), 1) for k, v in (("趋势双线", d1), ("N型关键位", d2), ("逐日量能呼吸", d3), ("K线干净度", d4), ("无出货瑕疵", d5))}


def purify_perfect_chart_score(
    raw_model_score: float, strategy: str, dims_5d: Dict[str, float],
    dirty_flags: Sequence[str], n_diag: Dict[str, Any], cfg_purify: Optional[Dict[str, Any]] = None,
) -> Tuple[float, List[str]]:
    """完美图分数提纯：去白黄线偏置 + 木桶短板约束 + 硬/软封顶闸门 + 顶部稀缺渐近防打表。"""
    p = cfg_purify or {}
    w_model = float(p.get("model_weight", 0.55))
    d_wy, d_n, d_v, d_cl, d_ok = (float(dims_5d.get(k, 50.0)) for k in ("趋势双线", "N型关键位", "逐日量能呼吸", "K线干净度", "无出货瑕疵"))
    struct_clean = 0.35 * d_n + 0.30 * d_cl + 0.20 * d_v + 0.10 * d_ok + 0.05 * d_wy
    score, cap_reasons = w_model * float(raw_model_score) + (1.0 - w_model) * struct_clean, []

    core_min, stave_gap = min(d_n, d_cl, d_ok), float(p.get("weakest_link_margin", 16.0))
    if core_min < 70.0 and score > core_min + stave_gap:
        score = core_min + stave_gap

    flags_set = set(dirty_flags or ())
    hard_hits, soft_hits = [f for f in dirty_flags if f in HARD_DIRTY_FLAGS], [f for f in dirty_flags if f in SOFT_WICK_FLAGS]
    if "反向重炮30d冷却" in flags_set:
        score = min(score, float(p.get("rev_cannon_cap", 45.0)))
        cap_reasons.append("反向重炮30d硬冷却")
    elif hard_hits:
        score = min(score, float(p.get("hard_dirty_cap", 64.9)))
        cap_reasons.append(f"硬脏图/派发封顶({','.join(hard_hits[:2])})")
    if soft_hits:
        score = min(score, float(p.get("soft_wick_cap", 69.9)))
        cap_reasons.append(f"近期影线/形态待消化({','.join(soft_hits[:2])})")
    clean_min = float(p.get("clean_min_for_sa", 55.0))
    if d_cl < clean_min:
        score = min(score, float(p.get("low_clean_cap", 72.0)))
        cap_reasons.append(f"K线干净度不足({d_cl:.0f}<{clean_min:.0f})")

    has_n, has_box = bool(n_diag.get("has_valid_n_structure")), bool(n_diag.get("has_tight_box"))
    if strategy in ("B1", "B2", "NEEDLE") and not has_n:
        score = min(score, float(p.get("no_n_cap", 72.0)))
        cap_reasons.append("无有效N型结构")
    elif strategy == "BRICK" and not (has_n or has_box):
        score = min(score, float(p.get("brick_no_struct_cap", 69.9)))
        cap_reasons.append("无N型或紧致箱体")
    elif strategy == "B3" and not (has_n or has_box):
        score = min(score, float(p.get("no_n_cap", 72.0)))
        cap_reasons.append("无有效N型或箱体支撑")

    if score > 80.0 and not cap_reasons:
        score = 80.0 + 16.0 * math.tanh((score - 80.0) / 13.5)
        if min(d_n, d_cl, d_v, d_ok) >= 85.0 and float(raw_model_score) >= 92.0 and not flags_set:
            score = min(97.5, score + 1.8)
    return round(_clip(score, 0.0, 98.0), 1), cap_reasons


def evaluate_full_hygiene(
    o: Sequence[float], h: Sequence[float], l: Sequence[float],
    c: Sequence[float], v: Sequence[float], idx: int,
    code6: Optional[str] = None, dates: Optional[Sequence[str]] = None,
    turn_pct: Optional[Sequence[float]] = None, strategy: str = "",
    white_t: Optional[float] = None, yellow_t: Optional[float] = None, white_slope_5d: float = 0.0,
) -> Dict[str, Any]:
    """一站式严格因果体检聚合入口（供完美图与打分引擎共用）。"""
    is_20 = is_20cm_stock(code6)
    candle = diagnose_candles_and_centipede(o, h, l, c, v, idx, is_20cm=is_20, strategy=strategy)
    dist = detect_symmetric_distribution(o, h, l, c, v, idx, is_20cm=is_20, dates=dates)
    turn = classify_turnover_regime(o, h, l, c, v, turn_pct, idx, is_20cm=is_20, yellow_t=yellow_t)
    ov = compute_overhead_v20_at(o, h, l, c, v, idx)
    n_st = evaluate_n_structure_and_anchor(
        o, h, l, c, v, idx, is_20cm=is_20, dates=dates,
        white_t=white_t, yellow_t=yellow_t, white_slope_5d=white_slope_5d,
        is_centipede_habit=candle["is_centipede_habit"],
        has_hard_dist=bool(dist["dist_cool_20d"] or dist["rev_cannon_cool_30d"] or turn["is_high_dist"]),
        has_wick_issue=bool(candle["bad_upper_wick"] or candle["bad_lower_wick"] or candle["unrepaired_pinwheel_5d"]),
    )
    return {"is_20cm": is_20, "candle": candle, "dist": dist, "turn": turn, "overhead": ov, "n_struct": n_st}
