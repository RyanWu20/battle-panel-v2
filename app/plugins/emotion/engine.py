# -*- coding: utf-8 -*-
"""emotion 插件 · 情绪连续打分口径 v2.1（严格因果 60 日窗口 + 七因子含昨涨停承接 pm_fade，纯函数，零 IO）。"""
from __future__ import annotations

import math
import statistics
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

from app.shared.values import as_float as _f, pct_rank_half_tie as _pct_rank_half_tie

BASE_SCORE, WINDOW, PROMOTION_BASE, MIN_PROMOTION_SAMPLE = 50.0, 60, 0.20, 10
PROMOTION_LABEL, BURST_BASE, FADE_BASE, BURST_SIGN = "涨停连板率", 0.31, -0.35, -1
MIN_LIVE_BURST_SAMPLE, MIN_HIST_SAMPLE = 10, 5
_INTRADAY_ZT_ANCHORS: Tuple[Tuple[float, float], ...] = (
    (575, 0.30), (585, 0.41), (600, 0.52), (630, 0.66), (690, 0.82),
    (780, 0.82), (810, 0.92), (840, 0.94), (870, 1.00),
)
CALIBER_VERSION, CALIBER_REVISED = "v2.1", "2026-12-26"
CALIBER_REVISION_NOTE = (
    "严格因果 60 日窗口（零当日自引用）；升级对数涨停项、动态炸板锚（回退 31%）、连续净涨跌停比；"
    "激活昨涨停日内承接度 pm_fade（回退 -0.35pp）；最高板含全市场上涨占比 <25% 普跌否决保护"
)
BANDS = ((70.0, "亢奋"), (55.0, "偏热"), (40.0, "中性"), (25.0, "偏冷"), (0.0, "冰点"))
FACTOR_KEYS = ("zt_total", "promotion", "burst", "dt_vs_zt", "pm_fade", "height", "lb2plus")
FACTOR_LABELS = {
    "zt_total": "涨停家数", "promotion": PROMOTION_LABEL, "burst": "炸板率",
    "dt_vs_zt": "跌停 vs 涨停", "pm_fade": "昨涨停承接", "height": "最高板", "lb2plus": "连板数",
}

band_of = lambda score: None if score is None else next((lbl for lo, lbl in BANDS if score >= lo), BANDS[-1][1])
_clamp = lambda value, low, high: max(low, min(high, value))
pct_rank = lambda window_values, value: _pct_rank_half_tie(window_values, value, min_sample=MIN_HIST_SAMPLE)


def rolling_median_prev(values: Sequence[Optional[float]], window: int = WINDOW, min_sample: int = MIN_HIST_SAMPLE) -> List[Optional[float]]:
    out: List[Optional[float]] = []
    for i in range(len(values)):
        c = [v for v in values[max(0, i - window): i] if v is not None]
        out.append(statistics.median(c) if len(c) >= min_sample else None)
    return out


def rolling_percentile_prev(values: Sequence[Optional[float]], window: int = WINDOW) -> List[Optional[float]]:
    return [pct_rank(values[max(0, i - window): i], values[i]) for i in range(len(values))]


rolling_median, rolling_percentile = rolling_median_prev, rolling_percentile_prev


def _parse_hm_minutes(hm_str: Any) -> Optional[float]:
    s = str(hm_str or "").strip()
    s = s[11:] if (len(s) >= 16 and s[10] in (" ", "T")) else s
    if len(parts := s.split(":")) < 2:
        return None
    try:
        hh, mm = int(parts[0]), int(parts[1])
        ss = int(parts[2][:2]) if len(parts) >= 3 and parts[2][:2].isdigit() else 0
    except ValueError:
        return None
    return (hh * 60.0 + mm + ss / 60.0) if (0 <= hh < 24 and 0 <= mm < 60 and 0 <= ss < 60) else None


def intraday_zt_progress(hm_str: str) -> float:
    if (mins := _parse_hm_minutes(hm_str)) is None:
        return 1.0
    if mins <= _INTRADAY_ZT_ANCHORS[0][0]: return _INTRADAY_ZT_ANCHORS[0][1]
    if mins >= _INTRADAY_ZT_ANCHORS[-1][0]: return _INTRADAY_ZT_ANCHORS[-1][1]
    for (t0, p0), (t1, p1) in zip(_INTRADAY_ZT_ANCHORS, _INTRADAY_ZT_ANCHORS[1:]):
        if mins <= t1:
            return round(p1 if t1 == t0 else p0 + (mins - t0) / (t1 - t0) * (p1 - p0), 4)
    return 1.0


def _row_burst(row: Mapping[str, Any]) -> Optional[float]:
    zt, ever = _f(row.get("zt_total")), _f(row.get("zt_ever"))
    return ((ever - zt) / ever) if (zt is not None and ever is not None and ever > 0) else None


def _row_fade(row: Mapping[str, Any]) -> Tuple[Optional[float], Optional[int]]:
    if not isinstance(prem := row.get("premium"), Mapping):
        return None, None
    if "fade_base" in prem or "fade_mean" in prem:
        f_base, f_val = int(prem.get("fade_base") or 0), _f(prem.get("fade_mean"))
        return (f_val, f_base) if (f_base >= MIN_PROMOTION_SAMPLE and f_val is not None) else (None, f_base)
    base, mean, open_mean = int(prem.get("base") or 0), _f(prem.get("mean")), _f(prem.get("open_mean"))
    return ((mean - open_mean), base) if (base >= MIN_PROMOTION_SAMPLE and mean is not None and open_mean is not None) else (None, base)


def _factor(key: str, raw: Any, threshold: Any, points: float, participated: bool, note: str = "", **extra: Any) -> Dict[str, Any]:
    return {"key": key, "label": FACTOR_LABELS[key], "raw": raw, "threshold": threshold, "points": round(points, 2), "participated": bool(participated), "note": note, **extra}


def score_factors(
    row: Mapping[str, Any], *, zt_threshold: Optional[float], promotion_rate: Optional[float],
    lb_percentile: Optional[float], promotion_base: Optional[int] = None,
    burst_threshold: Optional[float] = None, fade_threshold: Optional[float] = None,
    is_live: bool = False, live_progress: Optional[float] = None, live_phase: Optional[str] = None,
) -> List[Dict[str, Any]]:
    zt, ever, dt = _f(row.get("zt_total")), _f(row.get("zt_ever")), _f(row.get("dt_total"))
    height, lb2, rate, prog = _f(row.get("height")), _f(row.get("lb2plus")), _f(promotion_rate), _f(live_progress)
    eff_burst_thr = BURST_BASE if burst_threshold is None else float(burst_threshold)
    eff_fade_thr = FADE_BASE if fade_threshold is None else float(fade_threshold)
    phase = str(live_phase or row.get("live_phase") or "")
    out: List[Dict[str, Any]] = []

    if zt is None or zt_threshold is None or zt_threshold <= 0:
        out.append(_factor("zt_total", zt, zt_threshold, 0.0, False, "缺 zt_total 或因果阈值样本"))
    elif is_live and prog is not None and 0.0 < prog < 1.0:
        eff = zt_threshold * prog
        pts = _clamp(math.log(max(zt, 1.0) / max(eff, 1.0)) * 20.0, -15.0, 15.0)
        out.append(_factor("zt_total", zt, round(eff, 2), pts, True,
                           f"同时段预期 {eff:.1f} 家（进度 {prog * 100.0:.0f}%），因果 60 日 q50={zt_threshold:.1f}",
                           raw_threshold=round(zt_threshold, 2), progress=round(prog, 4)))
    else:
        pts = _clamp(math.log(max(zt, 1.0) / max(zt_threshold, 1.0)) * 20.0, -15.0, 15.0)
        out.append(_factor("zt_total", zt, round(zt_threshold, 2), pts, True, "因果 60 日 q50 为中枢，对数缩放（上限 ±15）"))

    base_n = None if promotion_base is None else int(promotion_base)
    if rate is None:
        out.append(_factor("promotion", None, PROMOTION_BASE, 0.0, False, "该因子不可用（无晋级率样本）"))
    elif base_n is not None and base_n < MIN_PROMOTION_SAMPLE:
        out.append(_factor("promotion", round(rate, 4), PROMOTION_BASE, 0.0, False, f"样本不足：昨日全涨停仅 {base_n} 只（<{MIN_PROMOTION_SAMPLE}），不给分"))
    else:
        out.append(_factor("promotion", round(rate, 4), PROMOTION_BASE, _clamp((rate - PROMOTION_BASE) * 100.0, -10.0, 10.0),
                           True, "涨停连板率（昨日全涨停→今日连板）" + ("·库内原值，无样本数" if base_n is None else f"·分母 {base_n} 只")))

    if ever is None or zt is None or ever <= 0:
        out.append(_factor("burst", None, round(eff_burst_thr, 4), 0.0, False, "缺 zt_ever 或曾涨停为 0"))
    else:
        burst = (ever - zt) / ever
        if is_live and ever < MIN_LIVE_BURST_SAMPLE:
            out.append(_factor("burst", round(burst, 4), round(eff_burst_thr, 4), 0.0, False, "早盘曾涨停样本不足（<10 只），暂不给分"))
        else:
            b_pts = _clamp(-(burst - eff_burst_thr) * 100.0 * 0.6, -15.0, 15.0)
            out.append(_factor("burst", round(burst, 4), round(eff_burst_thr, 4), b_pts, True, f"曾涨停 {ever:g} 家、涨停 {zt:g} 家（锚 {eff_burst_thr * 100:.1f}%）"))

    if dt is None or zt is None or (zt + dt) < 0:
        out.append(_factor("dt_vs_zt", None, None, 0.0, False, "缺 dt_total 或 zt_total"))
    else:
        d_pts = 0.0 if (dt == 0 and zt == 0) else round(((zt - dt) / (zt + dt)) * 10.0, 4)
        d_note = "涨停 0 对跌停 0，无方向" if (dt == 0 and zt == 0) else f"连续净涨跌停比 (涨停 {zt:g} − 跌停 {dt:g}) / ({zt:g} + {dt:g})"
        out.append(_factor("dt_vs_zt", {"dt": dt, "zt": zt}, 0.0, d_pts, True, d_note))

    fade_val, fade_base = _row_fade(row)
    if (is_live and phase == "PREOPEN") or fade_val is None:
        why_fade = "集合竞价阶段不计日内承接" if (is_live and phase == "PREOPEN") else (f"样本不足：昨涨停 {fade_base} 只（<{MIN_PROMOTION_SAMPLE}）" if (fade_base is not None and 0 < fade_base < MIN_PROMOTION_SAMPLE) else "缺昨涨停日内承接样本")
        out.append(_factor("pm_fade", None if fade_val is None else round(fade_val, 2), round(eff_fade_thr, 2), 0.0, False, why_fade))
    else:
        f_pts = _clamp((fade_val - eff_fade_thr) * 4.0, -15.0, 15.0)
        out.append(_factor("pm_fade", round(fade_val, 2), round(eff_fade_thr, 2), f_pts, True, f"昨涨停均涨−开盘均涨 {fade_val:+.2f}pp（锚 {eff_fade_thr:+.2f}pp，样本 {fade_base} 只）"))

    if height is None:
        out.append(_factor("height", None, None, 0.0, False, "缺 height"))
    else:
        h_pts = -7.0 if height <= 2 else (-2.0 if height == 3 else (2.0 if height == 4 else 7.0))
        up_c, dn_c = _f(row.get("up_cnt")), _f(row.get("down_cnt"))
        broad_weak = up_c is not None and dn_c is not None and (up_c + dn_c) > 0 and (up_c / (up_c + dn_c)) < 0.25
        if broad_weak and h_pts > 0.0:
            h_pts, h_note = 0.0, f"最高 {height:g} 板（全市场上涨占比 <25%，高度不记正分）"
        else:
            h_note = "≤2 板 −7；3 板 −2；4 板 +2；≥5 板 +7" + ("（全市场上涨占比 <25%，高度不记正分）" if broad_weak else "")
        out.append(_factor("height", height, None, h_pts, True, h_note))

    out.append(_factor("lb2plus", lb2, lb_percentile, 0.0, False, "缺 lb2plus 或因果分位样本 <5") if (lb2 is None or lb_percentile is None)
               else _factor("lb2plus", lb2, round(lb_percentile, 4), _clamp((lb_percentile - 0.5) * 16.0, -8.0, 8.0), True, f"因果 60 日分位 {lb_percentile * 100:.0f}%（上限 ±8）"))
    return out


def _pack_point(date: str, factors: List[Dict[str, Any]], zt_thr: Optional[float], sample_n: int) -> Dict[str, Any]:
    total = _clamp(BASE_SCORE + sum(f["points"] for f in factors if f["participated"]), 0.0, 100.0)
    return {
        "date": date, "score": round(total, 2), "band": band_of(total),
        "n_factors": sum(1 for f in factors if f["participated"]), "factors": factors,
        "zt_threshold": None if zt_thr is None else round(zt_thr, 2), "sample_n": sample_n,
    }


def _causal_window_stats(win_rows: Sequence[Mapping[str, Any]], cur_lb: Optional[float]) -> Tuple[Optional[float], float, float, Optional[float], int]:
    zt_v = [v for r in win_rows if (v := _f(r.get("zt_total"))) is not None]
    burst_v = [v for r in win_rows if (v := _row_burst(r)) is not None]
    fade_v = [v for r in win_rows if (v := _row_fade(r)[0]) is not None]
    zt_thr = statistics.median(zt_v) if len(zt_v) >= 2 else None
    burst_thr = statistics.median(burst_v) if len(burst_v) >= MIN_HIST_SAMPLE else BURST_BASE
    fade_thr = statistics.median(fade_v) if len(fade_v) >= MIN_HIST_SAMPLE else FADE_BASE
    lb_pct = pct_rank([_f(r.get("lb2plus")) for r in win_rows], cur_lb)
    return zt_thr, burst_thr, fade_thr, lb_pct, len(zt_v)


def score_series(rows: Sequence[Dict[str, Any]], promotions: Dict[str, Any]) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    for i, row in enumerate(rows):
        win_rows = rows[max(0, i - WINDOW): i]
        zt_thr, burst_thr, fade_thr, lb_pct, sample_n = _causal_window_stats(win_rows, _f(row.get("lb2plus")))
        date, sample = str(row.get("trade_date") or ""), promotions.get(str(row.get("trade_date") or ""))
        rate, base_n = (_f(sample.get("rate")), sample.get("base")) if isinstance(sample, dict) else (_f(sample), None)
        factors = score_factors(
            row, zt_threshold=zt_thr, promotion_rate=rate, lb_percentile=lb_pct,
            promotion_base=base_n, burst_threshold=burst_thr, fade_threshold=fade_thr,
        )
        out.append(_pack_point(date, factors, zt_thr, sample_n))
    return out


def score_live_point(
    live_row: Dict[str, Any], history_rows: Sequence[Dict[str, Any]], *,
    promotion_rate: Optional[float], promotion_base: Optional[int] = None,
    live_progress: Optional[float] = None, live_phase: Optional[str] = None,
) -> Dict[str, Any]:
    win_rows = list(history_rows[-WINDOW:]) if history_rows else []
    zt_thr, burst_thr, fade_thr, lb_pct, sample_n = _causal_window_stats(win_rows, _f(live_row.get("lb2plus")))
    factors = score_factors(
        live_row, zt_threshold=zt_thr, promotion_rate=promotion_rate, lb_percentile=lb_pct,
        promotion_base=promotion_base, burst_threshold=burst_thr, fade_threshold=fade_thr,
        is_live=True, live_progress=live_progress, live_phase=live_phase,
    )
    return _pack_point(str(live_row.get("trade_date") or ""), factors, zt_thr, sample_n)
