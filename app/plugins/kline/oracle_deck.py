# -*- coding: utf-8 -*-
"""kline 本地确定性个股先知信号卡引擎（7 张 PIT 防未来 SignalCard，零模型心算，毫秒级直出）。"""
from __future__ import annotations

from datetime import date, timedelta
import math
import threading
from typing import Any, Dict, List, Optional, Sequence, Tuple

from app.core.contract import get_hook
from app.shared.plugin_kit import load_sibling_module

_C, _D, _SK, _DNA, _OV, _F10, _CM = (
    load_sibling_module(__file__, __package__ or "", "kline", n)
    for n in ("common", "daily", "skeleton", "dna", "overview", "f10", "chips_meta")
)

_DECK_LOCK = threading.Lock()
_DECK_CACHE: Dict[Tuple[Any, ...], Tuple[float, Any, Any, Dict[str, Any]]] = {}
_DECK_MAX, _TTL_LIVE_S, _TTL_POST_S = 128, 10.0, 900.0


def clear_oracle_cache() -> None:
    with _DECK_LOCK:
        _DECK_CACHE.clear()


def _card(cid: str, tier: str, title: str, badge: str, tone: str, summary_line: str) -> Dict[str, str]:
    return {"id": cid, "tier": tier, "title": title, "badge": badge, "tone": tone, "summary_line": summary_line}


def _calc_cyq_fast(
    norm_bars: Sequence[Dict[str, Any]], raw_bars: Sequence[Dict[str, Any]],
    float_fn: Any, ff_ratio: float, vwap_pos: Optional[Sequence[Any]], dec: int,
) -> Optional[Dict[str, Any]]:
    if len(norm_bars) < 15:
        return None
    win = list(norm_bars[-260:])
    vp_win = list(vwap_pos[-len(win):]) if isinstance(vwap_pos, Sequence) and len(vwap_pos) >= len(win) else [None] * len(win)
    lo = min(float(b["l"]) for b in win)
    hi = max(float(b["h"]) for b in win)
    last_c = float(win[-1]["c"])
    if hi <= lo + 1e-6:
        return None
    bins = 80
    step = (hi - lo) / (bins - 1)
    prices = [lo + step * k for k in range(bins)]
    dist = [0.0] * bins
    eff_ff = max(1.0, min(6.0, float(ff_ratio or 1.0)))
    sum_v = sum(max(0.0, float(b.get("v") or 0.0)) for b in win) or 1.0
    raw_len = len(raw_bars)
    for idx, b in enumerate(win):
        r_idx = int(b.get("raw_idx", idx))
        rb = raw_bars[r_idx] if 0 <= r_idx < raw_len and isinstance(raw_bars[r_idx], dict) else b
        d8 = _C._d8(rb.get("t8") or rb.get("t") or rb.get("date"))
        to_pct = _C._f(rb.get("turnover"))
        v = max(0.0, float(b.get("v") or _C._f(rb.get("volume")) or 0.0))
        if (to_pct is None or to_pct <= 0) and callable(float_fn) and d8:
            fsh = float_fn(d8)
            if fsh and fsh > 0 and v > 0:
                cand_to = (v / fsh) * 100.0
                if 0.0 < cand_to <= 100.0:
                    to_pct = cand_to
        raw_to = ((to_pct / 100.0) * eff_ff) if (to_pct and to_pct > 0) else (v / sum_v) * 2.2
        fe = max(0.001, min(0.65, 1.0 - math.exp(-raw_to))) if raw_to > 0 else 0.0
        keep = 1.0 - fe
        for k in range(bins):
            dist[k] *= keep
        bh, bl, bo, bc = float(b["h"]), float(b["l"]), float(b["o"]), float(b["c"])
        vp = vp_win[idx]
        mid = (bl + float(vp) * (bh - bl)) if (isinstance(vp, (int, float)) and 0.0 <= float(vp) <= 1.0 and bh > bl) else (bo + bc + bh + bl) * 0.25
        if bh - bl < step:
            pos = max(0.0, min(bins - 1.0, (mid - lo) / step))
            k0 = int(pos)
            f = pos - k0
            dist[k0] += fe * (1.0 - f)
            dist[min(bins - 1, k0 + 1)] += fe * f
            continue
        k_lo = max(0, int((bl - lo) / step))
        k_hi = min(bins - 1, int(math.ceil((bh - lo) / step)))
        weights, w_sum = [], 0.0
        for k in range(k_lo, k_hi + 1):
            pm = prices[k]
            tri = ((pm - bl) / max(1e-6, mid - bl)) if pm <= mid else ((bh - pm) / max(1e-6, bh - mid))
            w = max(0.04, tri)
            weights.append((k, w))
            w_sum += w
        if w_sum > 0:
            sc = fe / w_sum
            for k, w in weights:
                dist[k] += w * sc
    tot = sum(dist)
    if tot <= 1e-12:
        return None
    half = step * 0.5
    avg_cost = winner = 0.0
    poc_k = max(range(bins), key=lambda k: dist[k])
    acc_q: List[float] = []
    run_acc = 0.0
    for k in range(bins):
        pk = dist[k] / tot
        run_acc += pk
        acc_q.append(run_acc)
        avg_cost += prices[k] * pk
        b_lo = prices[k] - half
        if prices[k] + half <= last_c:
            winner += pk
        elif b_lo < last_c:
            winner += pk * ((last_c - b_lo) / step)
    q_price = lambda q: prices[next((i for i, a in enumerate(acc_q) if a >= q), bins - 1)]
    p05, p95 = q_price(0.05), q_price(0.95)
    con90 = ((p95 - p05) / max(1e-6, p95 + p05)) * 100.0
    return {
        "winner_pct": round(max(0.0, min(100.0, winner * 100.0)), 1),
        "avg_cost": round(avg_cost, dec),
        "poc_price": round(prices[poc_k], dec),
        "con90_pct": round(con90, 1),
    }


def _detect_struct_and_resonance(bars: Sequence[Dict[str, Any]], skel: Dict[str, Any], dec: int, tick: float) -> Dict[str, Any]:
    n = len(bars)
    if n < 15:
        return {"resonances": [], "gaps": [], "climax_floor": None, "broken_neck": None, "atr": []}
    atr = [0.0] * n
    cur = 0.0
    for i, b in enumerate(bars):
        tr = (b["h"] - b["l"]) if i == 0 else max(b["h"] - b["l"], abs(b["h"] - bars[i - 1]["c"]), abs(b["l"] - bars[i - 1]["c"]))
        cur = (cur * i + tr) / (i + 1.0) if i < 14 else (cur * 13.0 + tr) / 14.0
        atr[i] = max(cur, tick * 2.0)
    last_c, last_atr = bars[-1]["c"], atr[-1]
    tol = max(tick * 2.0, min(0.48 * last_atr, 0.012 * last_c))

    up_g: List[Dict[str, float]] = []
    dn_g: List[Dict[str, float]] = []
    for i in range(1, n):
        b, pv = bars[i], bars[i - 1]
        while up_g and b["l"] <= up_g[-1]["lo"]:
            up_g.pop()
        if up_g and b["l"] < up_g[-1]["hi"]:
            up_g[-1]["hi"] = b["l"]
        while dn_g and b["h"] >= dn_g[-1]["hi"]:
            dn_g.pop()
        if dn_g and b["h"] > dn_g[-1]["lo"]:
            dn_g[-1]["lo"] = b["h"]
        min_g = max(2.0 * tick, 0.0022 * pv["c"], 0.12 * atr[i - 1])
        if b["l"] - pv["h"] >= min_g:
            up_g.append({"dir": 1.0, "lo": pv["h"], "hi": b["l"], "mid": (pv["h"] + b["l"]) * 0.5})
        elif pv["l"] - b["h"] >= min_g:
            dn_g.append({"dir": -1.0, "lo": b["h"], "hi": pv["l"], "mid": (b["h"] + pv["l"]) * 0.5})
    near_gaps = [g for g in (dn_g[-1:] + up_g[-1:]) if abs(g["mid"] - last_c) / max(1e-6, last_c) <= 0.20]

    climax_floor: Optional[float] = None
    if n >= 26:
        vs = [float(b.get("v") or b.get("a") or 0.0) for b in bars]
        best_i, best_r = -1, 2.4
        for i in range(max(20, n - 25), n - 2):
            avg_v = sum(vs[i - 20:i]) / 20.0
            if avg_v > 0 and vs[i] / avg_v > best_r:
                best_r, best_i = vs[i] / avg_v, i
        if best_i >= 0 and best_i + 1 < n:
            lp = min(b["l"] for b in bars[best_i + 1:])
            if last_c >= lp and (last_c - lp) / max(1e-6, last_c) <= 0.18:
                climax_floor = round(lp, dec)

    broken_neck: Optional[float] = None
    if n >= 35:
        for i in range(max(3, n - 70), n - 6):
            pk = bars[i]["h"]
            if pk < max(b["h"] for b in bars[max(0, i - 3):i]):
                continue
            brk = next((k for k in range(i + 1, n) if bars[k]["h"] > pk), -1)
            if brk >= i + 18 and (n - 1 - brk) <= 22 and last_c >= pk - tol:
                broken_neck = round(pk, dec)

    rails: List[Tuple[str, float]] = []
    reg = str(skel.get("regime") or "")
    if reg == "TREND_MA":
        if isinstance(sl := skel.get("slowLine"), dict) and sl.get("price") is not None:
            rails.append((str(sl.get("label") or "慢轨"), float(sl["price"])))
        if isinstance(fl := skel.get("fastLine"), dict) and fl.get("price") is not None:
            rails.append((str(fl.get("label") or "快轨"), float(fl["price"])))
    elif isinstance(lvs := skel.get("levels"), dict):
        if lvs.get("upperPrice") is not None:
            rails.append((str(lvs.get("upperLabel") or "上轨"), float(lvs["upperPrice"])))
        if lvs.get("lowerPrice") is not None:
            rails.append((str(lvs.get("lowerLabel") or "下轨"), float(lvs["lowerPrice"])))

    cands: List[Tuple[str, float]] = []
    for g in near_gaps:
        cands.append(("缺口撑" if g["dir"] > 0 else "缺口压", g["mid"]))
    if climax_floor is not None:
        cands.append(("天量底", climax_floor))
    if broken_neck is not None:
        cands.append(("颈线撑", broken_neck))

    resonances: List[str] = []
    for rl_lb, rl_p in rails:
        for st_lb, st_p in cands:
            if abs(rl_p - st_p) <= tol:
                resonances.append(f"★{rl_lb}×{st_lb} {rl_p:.{dec}f}")
                break
    return {"resonances": resonances, "gaps": near_gaps, "climax_floor": climax_floor, "broken_neck": broken_neck, "atr": atr}


def _calc_targets_and_odds(
    bars: Sequence[Dict[str, Any]], atr: Sequence[float], skel: Dict[str, Any],
    *, dec: int, tick: float, float_mv_yi: Optional[float], amv_bear: bool,
) -> Dict[str, Any]:
    n = len(bars)
    last_c = bars[-1]["c"]
    cs = [b["c"] for b in bars]
    ma20 = sum(cs[-20:]) / 20.0 if n >= 20 else None
    ma60 = sum(cs[-60:]) / 60.0 if n >= 60 else None
    ma60_prev = sum(cs[-65:-5]) / 60.0 if n >= 65 else ma60
    ma60_falling = bool(ma60 is not None and ma60_prev is not None and ma60 < ma60_prev)
    is_bear = str(skel.get("direction") or "") == "bear" or bool(ma20 and ma60 and ma20 < ma60 and ma60_falling)

    lvs = skel.get("levels") if isinstance(skel.get("levels"), dict) else {}
    def_p = _C._f(lvs.get("defensePrice"))
    def_lb = str(lvs.get("defenseLabel") or "破位防守")
    up_rail = _C._f(lvs.get("upperPrice"))
    up_rail_lb = str(lvs.get("upperLabel") or "上轨")

    if is_bear and n >= 40:
        win = bars[-100:]
        h_idx = max(range(len(win) - 5), key=lambda i: win[i]["h"])
        h0 = win[h_idx]["h"]
        l_sub = win[h_idx + 1:]
        l0 = min(b["l"] for b in l_sub) if l_sub else win[-1]["l"]
        drop_pct = (h0 - l0) / max(1e-6, h0) * 100.0
        if drop_pct >= 14.0:
            mid = round((h0 + l0) * 0.5, dec)
            dist_pct = (mid - last_c) / max(1e-6, last_c) * 100.0
            nuance = "高压解套顶(MA60高悬,实证受阻70-79%)" if (ma60 and ma60 > 1.03 * mid) else "熊末钝化二分位(实证受阻~64%)"
            badge = "触及二分位压" if abs(dist_pct) <= 2.2 else ("反抽二分位前" if dist_pct > 0 else "站上二分位")
            tone = "warn" if dist_pct <= 3.0 else "neutral"
            stop_s = f" · {def_lb} {def_p:.{dec}f}" if def_p else ""
            return _card(
                "target_odds", "T1", "量度目标与赔率", badge, tone,
                f"空头反抽二分位 {mid:.{dec}f}（距今{dist_pct:+.1f}%，前波跌幅-{drop_pct:.1f}%）｜{nuance}{stop_s}",
            )

    if n >= 30:
        search_lo = max(5, n - 45)
        h_idx = max(range(search_lo, n - 2), key=lambda i: bars[i]["h"])
        h1_hl = bars[h_idx]["h"]
        pre_lo = min(b["l"] for b in bars[max(0, h_idx - 25):h_idx + 1])
        l1 = min(b["l"] for b in bars[h_idx + 1:])
        pit_pct = (h1_hl - l1) / max(1e-6, h1_hl) * 100.0
        rally_pct = (h1_hl - pre_lo) / max(1e-6, pre_lo) * 100.0
        if rally_pct >= 10.0 and 5.0 <= pit_pct <= 32.0 and last_c >= l1 * 1.015:
            body_hi = max(bars[h_idx]["o"], bars[h_idx]["c"])
            wick = max(0.0, h1_hl - body_hi)
            atr_h = atr[h_idx] if h_idx < len(atr) else tick * 5.0
            h1_neck = (body_hi + 0.20 * wick) if wick >= 0.35 * atr_h else h1_hl
            t1 = round(2.0 * h1_neck - l1, dec)
            up_pct = (t1 - last_c) / max(1e-6, last_c) * 100.0
            vs = [float(b.get("v") or b.get("a") or 0.0) for b in bars]
            v_pre = sum(vs[max(0, h_idx - 9):h_idx + 1]) / max(1, min(10, h_idx + 1))
            v_pit = sum(vs[h_idx + 1:]) / max(1, n - 1 - h_idx)
            shrink_ratio = (v_pit / v_pre) if v_pre > 0 else 1.0
            tos = [float(b["turnover"]) for b in bars[-5:] if _C._f(b.get("turnover")) is not None]
            avg_to5 = sum(tos) / len(tos) if tos else 0.0
            eff_def = def_p if (def_p and def_p < last_c) else round(l1, dec)
            risk_pct = max(0.4, (last_c - eff_def) / max(1e-6, last_c) * 100.0) if last_c > eff_def else 3.0
            r_mult = round(max(0.0, up_pct) / risk_pct, 2)
            golden = (
                8.0 <= pit_pct <= 22.0 and shrink_ratio < 0.78
                and (ma60 is None or last_c >= ma60 * 0.985)
                and (float_mv_yi is None or float_mv_yi >= 35.0)
                and avg_to5 < 15.0 and not amv_bear
            )
            if pit_pct > 25.0:
                qual, tone = f"⚠深坑{pit_pct:.1f}%破位低胜率", "down"
            elif avg_to5 >= 15.0:
                qual, tone = f"⚠高换手({avg_to5:.1f}%)追高负期望", "warn"
            elif golden:
                qual, tone = "★黄金挖坑5门全过(OOS触达~66%)", ("up" if r_mult >= 1.5 else "accent")
            else:
                qual, tone = f"N字挖坑-{pit_pct:.1f}%(缩量{shrink_ratio:.2f}x)", ("up" if r_mult >= 1.8 else "neutral")
            badge = f"赔率 {r_mult:.2f}R" if up_pct > 0 else "已达第一目标"
            return _card(
                "target_odds", "T1", "量度目标与赔率", badge, tone,
                f"挖坑第一目标(2H-L) {t1:.{dec}f}（空间{up_pct:+.1f}%）｜防守锚 {eff_def:.{dec}f}（风险-{risk_pct:.1f}%，赔率{r_mult:.2f}R）｜{qual}",
            )

    if up_rail and def_p and up_rail > last_c > def_p:
        up_pct = (up_rail - last_c) / last_c * 100.0
        rk_pct = max(0.4, (last_c - def_p) / last_c * 100.0)
        rm = round(up_pct / rk_pct, 2)
        return _card(
            "target_odds", "T1", "区间空间与赔率", f"赔率 {rm:.2f}R", "up" if rm >= 1.8 else ("down" if rm < 0.8 else "neutral"),
            f"上方{up_rail_lb} {up_rail:.{dec}f}（+{up_pct:.1f}%）｜下方{def_lb} {def_p:.{dec}f}（-{rk_pct:.1f}%）｜客观盈亏比 {rm:.2f}R",
        )
    stop_txt = f"下方{def_lb} {def_p:.{dec}f}（距今{(def_p - last_c) / last_c * 100:+.1f}%）" if def_p else "暂无清晰对称量度箱/坑"
    return _card("target_odds", "T1", "量度目标与赔率", "趋势跟踪态", "neutral", f"{stop_txt}｜未检出标准挖坑或空头二分位，按慢轨移动止盈防守")


def analyze_oracle_bars(
    raw_bars: Sequence[Dict[str, Any]],
    *,
    code: str = "",
    skel: Optional[Dict[str, Any]] = None,
    float_fn: Any = None,
    chips_meta: Optional[Dict[str, Any]] = None,
    market_info: Optional[Dict[str, Any]] = None,
    sector_info: Optional[Dict[str, Any]] = None,
    score_info: Optional[Dict[str, Any]] = None,
    dna_info: Optional[Dict[str, Any]] = None,
    ov_info: Optional[Dict[str, Any]] = None,
    f10_info: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    canon = str(code or "").strip().upper()
    is_etf = _SK._is_etf_code(canon)
    dec, tick = (3, 0.001) if is_etf else (2, 0.01)
    bars = _SK._norm_bars(raw_bars)
    if not bars:
        return {"ok": False, "code": canon, "asof": "", "cards": []}
    last_raw = raw_bars[bars[-1]["raw_idx"]]
    asof = _C._d8_dash(last_raw.get("t8") or last_raw.get("t") or last_raw.get("date")) or ""
    last_c = bars[-1]["c"]
    chg_1d = ((last_c / bars[-2]["c"] - 1.0) * 100.0) if len(bars) >= 2 and bars[-2]["c"] > 0 else 0.0
    chg_5d = ((last_c / bars[-6]["c"] - 1.0) * 100.0) if len(bars) >= 6 and bars[-6]["c"] > 0 else 0.0
    chg_20d = ((last_c / bars[-21]["c"] - 1.0) * 100.0) if len(bars) >= 21 and bars[-21]["c"] > 0 else 0.0

    sk = skel if isinstance(skel, dict) and skel.get("available") is not None else _SK.analyze_skeleton_bars(raw_bars, code=canon, period="d")
    st_res = _detect_struct_and_resonance(bars, sk, dec, tick)

    mkt = market_info or {}
    amv_st = str(mkt.get("amv_state") or "—")
    amv_bear = "空" in amv_st or "退" in amv_st or "冰" in amv_st
    cap_pct = mkt.get("position_cap")
    emo_st = str(mkt.get("emotion_stage") or "")
    c1 = _card(
        "market_gate", "T2", "大盘与仓位门控",
        f"{amv_st}" + (f"·上限{cap_pct}%" if cap_pct is not None else ""),
        "down" if amv_bear else ("up" if "多" in amv_st else "neutral"),
        f"{mkt.get('date') or asof}｜AMV体制: {amv_st}"
        + (f"（总仓上限 {cap_pct}%）" if cap_pct is not None else "")
        + (f"｜情绪温度计: {emo_st}" if emo_st else ""),
    )

    sec = sector_info or {}
    sec_nm = str(sec.get("sector") or (f10_info or {}).get("industry") or "未归类")
    v3_g = str(sec.get("v3_grade") or "—")
    q60, sec_pct, sec_d1, flow_5d = sec.get("q60_pct"), _C._f(sec.get("pct")), _C._f(sec.get("d1")), _C._f(sec.get("flow_5d_yi"))
    trap = bool(sec_pct is not None and sec_pct < 0 and sec_d1 is not None and sec_d1 > 0)
    sec_tone = "warn" if (trap or (q60 is not None and q60 >= 90)) else ("up" if v3_g in ("S", "A") else ("down" if v3_g == "D" else "neutral"))
    sec_badge = "⚠虚正陷阱" if trap else (f"{v3_g}级·{q60:.0f}%分位" if q60 is not None else f"主线 {v3_g}级")
    sec_parts = [f"板块: {sec_nm}（主线{v3_g}级）"]
    if sec_pct is not None:
        sec_parts.append(f"当日{sec_pct:+.2f}%")
    if q60 is not None:
        sec_parts.append(f"60日热度分位 {q60:.0f}%{'(高拥挤)' if q60 >= 90 else ''}")
    if flow_5d is not None:
        sec_parts.append(f"5日主力{flow_5d:+.1f}亿")
    if trap:
        sec_parts.append("⚠下跌日d1>0虚正换手陷阱")
    c2 = _card("sector_rank", "T1", "板块身位与分位", sec_badge, sec_tone, "｜".join(sec_parts))

    reg_cn = str(sk.get("winnerLabel") or sk.get("regimeCn") or "均线态")
    ps_cn = str(sk.get("pairStateCn") or "")
    lvs = sk.get("levels") if isinstance(sk.get("levels"), dict) else {}
    rail_bits = []
    if lvs.get("fastPrice") is not None and lvs.get("slowPrice") is not None:
        rail_bits.append(f"快轨{lvs.get('fastLabel')} {float(lvs['fastPrice']):.{dec}f} / 慢轨{lvs.get('slowLabel')} {float(lvs['slowPrice']):.{dec}f}")
    elif lvs.get("upperPrice") is not None and lvs.get("lowerPrice") is not None:
        rail_bits.append(f"{lvs.get('upperLabel')} {float(lvs['upperPrice']):.{dec}f} / {lvs.get('lowerLabel')} {float(lvs['lowerPrice']):.{dec}f}")
    if st_res["resonances"]:
        rail_bits.append("共振: " + "、".join(st_res["resonances"]))
    if st_res["climax_floor"] is not None:
        rail_bits.append(f"天量守低 {st_res['climax_floor']:.{dec}f}")
    for g in st_res["gaps"]:
        rail_bits.append(f"{'↑缺口撑' if g['dir'] > 0 else '↓缺口压'} {g['lo']:.{dec}f}-{g['hi']:.{dec}f}")
    sk_badge = st_res["resonances"][0].split(" ")[0] if st_res["resonances"] else (ps_cn or reg_cn)
    sk_tone = "accent" if st_res["resonances"] else ("up" if sk.get("direction") == "bull" else ("down" if sk.get("direction") == "bear" else "neutral"))
    c3 = _card(
        "skeleton_res", "T1", "快慢骨架与共振", sk_badge[:16], sk_tone,
        f"{asof} 收 {last_c:.{dec}f}（1d {chg_1d:+.2f}% / 5d {chg_5d:+.2f}% / 20d {chg_20d:+.2f}%）｜{reg_cn}·{ps_cn}"
        + (("｜" + " · ".join(rail_bits)) if rail_bits else ""),
    )

    f_mv = _C._f((f10_info or {}).get("float_mv"))
    float_mv_yi = (f_mv / 1e8 if f_mv > 1e6 else f_mv) if f_mv is not None else None
    c4 = _calc_targets_and_odds(bars, st_res["atr"], sk, dec=dec, tick=tick, float_mv_yi=float_mv_yi, amv_bear=amv_bear)

    cm = chips_meta or {}
    cyq = _calc_cyq_fast(bars, raw_bars, float_fn, float(cm.get("free_float_ratio") or 1.0), cm.get("vwap_pos"), dec)
    if cyq:
        wp, ac, poc, c90 = cyq["winner_pct"], cyq["avg_cost"], cyq["poc_price"], cyq["con90_pct"]
        shape = "单峰密集" if c90 <= 12.5 else ("筹码发散" if c90 >= 22.0 else "温和聚拢")
        cyq_tone = "up" if (wp >= 75.0 and c90 <= 16.0) else ("down" if wp <= 20.0 else "neutral")
        c5 = _card("chips_cyq", "T2", "筹码峰与获利盘", f"获利 {wp:.0f}%·{shape}", cyq_tone, f"获利盘 {wp:.1f}%｜平均成本 {ac:.{dec}f}｜POC主峰 {poc:.{dec}f}（现价较主峰{(last_c / max(1e-6, poc) - 1) * 100:+.1f}%）｜90%集中度 {c90:.1f}%({shape})")
    else:
        c5 = _card("chips_cyq", "T2", "筹码峰与获利盘", "指数/无换手", "neutral", "当前标的缺少流通换手序列，跳过筹码峰估算（—）")

    sc_d, dna_d, ov_d, f10_d = score_info or {}, dna_info or {}, ov_info or {}, f10_info or {}
    r3 = _C._f(sc_d.get("dna_r3_tox") if sc_d.get("dna_r3_tox") is not None else dna_d.get("r3_tox"))
    inst = ov_d.get("inst") if isinstance(ov_d.get("inst"), dict) else {}
    stags = list(ov_d.get("smart_tags") or ())
    unl = ov_d.get("next_unlock") if isinstance(ov_d.get("next_unlock"), dict) else None
    t3_bits = []
    if f10_d.get("main_bz"):
        t3_bits.append(f"主营 {f10_d['main_bz']}")
    pe_v, pb_v = f10_d.get("pe_ttm"), _C._f(f10_d.get("pb"))
    if float_mv_yi is not None or pe_v is not None or pb_v is not None:
        pe_s = f"{float(pe_v):.1f}" if isinstance(pe_v, (int, float)) else (str(pe_v) if pe_v else "—")
        pb_s = f" / PB {pb_v:.2f}" if pb_v and pb_v > 0 else ""
        t3_bits.append(f"流值 {f'{float_mv_yi:.0f}亿' if float_mv_yi else '—'} / PE {pe_s}{pb_s}")
    if f10_d.get("fin_line"):
        t3_bits.append(str(f10_d["fin_line"]))
    if f10_d.get("buyside_line"):
        t3_bits.append(str(f10_d["buyside_line"]))
    elif inst.get("count") is not None:
        chg_i = inst.get("count_chg")
        t3_bits.append(f"机构 {inst['count']}家({f'{chg_i:+d}' if isinstance(chg_i, int) else '—'} / 占流通{inst.get('float_pct', '—')}%)")
    if stags:
        t3_bits.append("底牌: " + "·".join(str(x) for x in stags[:4]))
    if sc_d.get("score") is not None:
        t3_bits.append(f"综合分 {sc_d['score']}({sc_d.get('grade') or '—'})")
    if r3 is not None:
        t3_bits.append(f"DNA毒性 {r3:.2f}{'⚠恶庄高危' if r3 >= 0.80 else '(干净)'}")
    if unl and unl.get("date"):
        t3_bits.append(f"⚠解禁预警: {unl['date']}({unl.get('float_pct') or '—'}%流通)")
    risk_hi = bool((r3 is not None and r3 >= 0.80) or (unl and (_C._f(unl.get("float_pct")) or 0) >= 5.0))
    t3_badge = "⚠排雷警戒" if risk_hi else (stags[0] if stags else (str(f10_d.get("inst_badge") or "") or (f"评分{sc_d.get('grade')}" if sc_d.get("grade") else "底牌干净")))
    c6 = _card("inst_risk", "T3", "基本面与机构底牌", str(t3_badge)[:14], "down" if risk_hi else ("up" if (stags or f10_d.get("inst_badge")) else "neutral"), "｜".join(t3_bits) if t3_bits else "暂无财务与机构扩展缓存（—）")

    return {
        "ok": True, "code": canon, "asof": asof, "close": round(last_c, dec),
        "chg_1d_pct": round(chg_1d, 2), "chg_5d_pct": round(chg_5d, 2), "chg_20d_pct": round(chg_20d, 2),
        "cards": [c1, c2, c3, c4, c5, c6],
        "skeleton_brief": {"regime": sk.get("regime"), "winnerLabel": reg_cn, "pairStateCn": ps_cn, "levels": lvs, "resonances": st_res["resonances"]},
        "cyq": cyq,
    }


def _query_sector_metrics(ctx: Any, c6: str, asof_dash: str, *, sim_replay: bool = False) -> Dict[str, Any]:
    out: Dict[str, Any] = {}
    ml = None if sim_replay else _C._safe_call(ctx, "panel_json", "amv_mainline_latest")
    if isinstance(ml, dict):
        sec_nm = str(((ml.get("stock_summary") or {}).get(c6) or {}).get("role_sector_name") or "")
        if sec_nm:
            out["sector"] = sec_nm
            for code, info in (ml.get("by_code") or {}).items():
                if isinstance(info, dict) and str(info.get("name") or "") == sec_nm:
                    out.update(sector_code=str(code), v3_grade=info.get("grade"), pct=info.get("pct"), d1=info.get("d1"))
                    break
    b_code = str(out.get("sector_code") or "").split(".")[0]
    if b_code and len(asof_dash) == 10:
        try:
            d_hi = date.fromisoformat(asof_dash)
            lo_60, lo_15 = (d_hi - timedelta(days=120)).isoformat(), (d_hi - timedelta(days=20)).isoformat()
        except ValueError:
            lo_60 = lo_15 = "2020-01-01"
        rows = _C._db_rows(ctx, _C.AMV_DB, "SELECT date, d1, sh_s FROM sector_daily WHERE date>=? AND date<=? AND code=? ORDER BY date DESC LIMIT 60", (lo_60, asof_dash, b_code))
        if rows:
            shs = [float(r[2]) for r in rows if _C._f(r[2]) is not None]
            if len(shs) >= 10:
                cur_sh = shs[0]
                out["q60_pct"] = round(sum(1 for x in shs if x <= cur_sh) / len(shs) * 100.0, 1)
            if out.get("d1") is None and _C._f(rows[0][1]) is not None:
                out["d1"] = round(float(rows[0][1]) * 100.0, 3)
        f_rows = _C._db_rows(ctx, _C.AMV_DB, "SELECT flow_main FROM board_flow WHERE date>=? AND date<=? AND board_code=? ORDER BY date DESC LIMIT 5", (lo_15, asof_dash, b_code))
        if f_rows:
            vals = [float(r[0]) for r in f_rows if _C._f(r[0]) is not None]
            if vals:
                out["flow_5d_yi"] = round(sum(vals) / 1e4, 2)
    return out


def _query_pit_fundamentals(ctx: Any, canon: str, asof_d8: str, last_close: Optional[float], *, sim_replay: bool = False) -> Dict[str, Any]:
    if len(asof_d8) != 8: return {}
    asof_dash = f"{asof_d8[:4]}-{asof_d8[4:6]}-{asof_d8[6:8]}"
    out, q_map = {}, {"0331": "Q1", "0630": "H1", "0930": "Q3", "1231": "年报"}
    for ed, nm, rr, gm in _C._db_rows(ctx, _C.LOCAL_DAILY_DB, "SELECT eff_trade_date, item_name, rev_ratio_pct, gross_margin_pct FROM fina_mainbz_pit WHERE ts_code=? AND eff_trade_date<=? AND dim_type!='地区' AND is_generic_ifrs15=0 ORDER BY report_date DESC, item_rank ASC LIMIT 2", (canon, asof_dash)) or ():
        if len(ed8 := _C._d8(ed)) == 8 and ed8 <= asof_d8 and str(nm or "").strip():
            r_s, g_s = (f"{float(rr):.0f}%" if _C._f(rr) is not None else ""), (f"·毛利{float(gm):.1f}%" if _C._f(gm) is not None else "")
            out["main_bz"] = f"{str(nm).strip()[:14]}({r_s}{g_s})" if (r_s or g_s) else str(nm).strip()[:14]
            break
    tot_sh = float(fa[0][0]) if (not sim_replay and (fa := _C._db_rows(ctx, _C.LOCAL_DAILY_DB, "SELECT total_shares FROM float_anchor WHERE ts_code=? LIMIT 1", (canon,))) and (_C._f(fa[0][0]) or 0) > 0) else None
    mkt_cap = (last_close * tot_sh) if (last_close and last_close > 0 and tot_sh) else None
    for r in _C._db_rows(ctx, _C.LOCAL_DAILY_DB, "SELECT report_date, stock_ann_date, eff_ann_date, buyside_ff_pct, long_ff_pct, inst_q_rank, roe_ttm, rev_yoy, net_yoy, ocf_ttm, np_ttm, book_equity FROM inst_holding_pit WHERE ts_code=? AND stock_ann_date<? ORDER BY report_date DESC LIMIT 4", (canon, asof_d8)) or ():
        rep8, s_ann, e_ann = _C._d8(r[0]), _C._d8(r[1]), _C._d8(r[2])
        if "fin_line" not in out and len(rep8) == 8 and len(s_ann) == 8 and s_ann < asof_d8:
            fb = [x for x in (f"营收{float(r[7]):+.1f}%" if _C._f(r[7]) is not None else "", f"净利{float(r[8]):+.1f}%" if _C._f(r[8]) is not None else "", f"ROE {float(r[6]):.1f}%" if _C._f(r[6]) is not None else "", f"经营现金流{float(r[9]) / 1e8:+.1f}亿" if _C._f(r[9]) is not None else "") if x]
            if fb: out["fin_line"] = f"{rep8[2:4]}{q_map.get(rep8[4:], '')}: " + "·".join(fb)
            np_v, eq_v = _C._f(r[10]), _C._f(r[11])
            if mkt_cap and np_v is not None: out["pe_ttm"] = round(mkt_cap / np_v, 1) if np_v > 0 else "亏损"
            if mkt_cap and eq_v and eq_v > 0: out["pb"] = round(mkt_cap / eq_v, 2)
        eff8, bs_v, lg_v, qr_v = (e_ann if len(e_ann) == 8 else s_ann), _C._f(r[3]), _C._f(r[4]), _C._f(r[5])
        if "buyside_line" not in out and len(eff8) == 8 and eff8 < asof_d8 and bs_v is not None:
            sub = "·".join(x for x in (f"{qr_v:.0f}%分位" if qr_v is not None else "", f"长线{lg_v:.1f}%" if (lg_v and lg_v >= 0.5) else "") if x)
            out["buyside_line"] = f"买方机构 {bs_v:.1f}%" + (f"({sub})" if sub else "")
            if bs_v >= 25.0: out["inst_badge"] = f"机构重仓{bs_v:.0f}%"
        if "fin_line" in out and "buyside_line" in out: break
    if "pe_ttm" not in out:
        ex = _C._db_rows(ctx, _C.LOCAL_DAILY_DB, "SELECT trade_date, static_pe_ttm FROM fundamental_extra WHERE ts_code=? AND trade_date<=? ORDER BY trade_date DESC LIMIT 1", (canon, asof_d8))
        if ex and len(td8 := _C._d8(ex[0][0])) == 8 and _C._f(ex[0][1]) is not None:
            try:
                if 0 <= (date.fromisoformat(asof_dash) - date.fromisoformat(f"{td8[:4]}-{td8[4:6]}-{td8[6:8]}")).days <= 15:
                    out["pe_ttm"] = round(float(ex[0][1]), 1) if float(ex[0][1]) > 0 else "亏损"
            except ValueError: pass
    if "fin_line" not in out:
        for r in _C._db_rows(ctx, _C.LOCAL_DAILY_DB, "SELECT report_date, announce_time, roe, rev_growth, gross_margin, net_growth FROM fundamental WHERE ts_code=? AND announce_time<? ORDER BY report_date DESC LIMIT 2", (canon, asof_d8)) or ():
            rep8, ann8 = _C._d8(r[0]), _C._d8(r[1])
            if len(rep8) == 8 and len(ann8) == 8 and ann8 < asof_d8:
                bits = [x for x in (f"营收{float(r[3]):+.1f}%" if _C._f(r[3]) is not None else "", f"净利{float(r[5]):+.1f}%" if _C._f(r[5]) is not None else "", f"ROE {float(r[2]):.1f}%" if _C._f(r[2]) is not None else "", f"毛利{float(r[4]):.1f}%" if _C._f(r[4]) is not None else "") if x]
                if bits: out["fin_line"] = f"{rep8[2:4]}{q_map.get(rep8[4:], '')}: " + "·".join(bits)
                break
    return out


def build_oracle_deck(ctx: Any, ts_code: str) -> Dict[str, Any]:
    sim_replay, sim_scope, q = _C._is_sim_replay(ctx), _C._sim_scope(ctx, "stream"), getattr(ctx, "quotes", None)
    canon = str(ts_code or "").strip().upper()
    cache_key = (id(ctx), id(q), canon, sim_scope)
    if (hit := _C._ttl_get(_DECK_CACHE, _DECK_LOCK, cache_key, ctx, q)) is not None:
        return hit

    raw_bars: List[Dict[str, Any]] = []
    chips_meta: Dict[str, Any] = {}
    try:
        kdoc = _D.build_kline(ctx, canon, period="d", limit=320, include_mf=False, include_chips_meta=True)
        raw_bars, canon = list(kdoc.get("bars") or []), str(kdoc.get("code") or canon)
        chips_meta = kdoc.get("chips_meta") if isinstance(kdoc.get("chips_meta"), dict) else {}
    except Exception:  # noqa: BLE001
        bdoc = _D.build_bars(ctx, canon, 320, "qfq")
        raw_bars, canon = list(bdoc.get("bars") or []), str(bdoc.get("code") or canon)

    cut_d8, wm_d8 = "", ""
    if sim_replay and raw_bars:
        sim_c = _C._sim_context(ctx)
        wm_d8 = _C._d8(getattr(sim_c, "daily_watermark", ""))
        cut_d8 = _C._d8(getattr(sim_c, "as_of_date", "")) or wm_d8
        raw_bars = [
            b for b in raw_bars
            if isinstance(b, dict) and len(d8 := (_C._d8(b.get("t8")) or _C._d8(b.get("t")) or _C._d8(b.get("date")))) == 8 and d8 <= cut_d8
        ] if len(cut_d8) == 8 else []
        if isinstance(vp := chips_meta.get("vwap_pos"), list) and len(vp) > len(raw_bars):
            chips_meta = {**chips_meta, "vwap_pos": vp[:len(raw_bars)]}

    if not raw_bars:
        return {"ok": False, "code": canon, "asof": "", "cards": []}

    asof_dash = _C._d8_dash(raw_bars[-1].get("t8") or raw_bars[-1].get("t") or raw_bars[-1].get("date")) or ""
    asof_d8 = cut_d8 or _C._d8(asof_dash)
    c6 = canon.split(".")[0]
    float_fn, latest_fsh = _CM.float_shares_timeline(ctx, canon)

    dna_doc, ov_doc, f10_doc, score_row = {}, {}, {}, {}
    try:
        dna_doc = _DNA.build_dna(ctx, canon, include_5m=False) or {}
    except Exception:  # noqa: BLE001
        pass
    try:
        if sc_idx := _DNA._read_score_latest_index(ctx):
            sc_d8 = _C._d8(sc_idx.get("asof"))
            if not sim_replay or (len(sc_d8) == 8 and len(wm_d8) == 8 and sc_d8 <= wm_d8):
                score_row = (sc_idx.get("rows") or {}).get(c6) or {}
    except Exception:  # noqa: BLE001
        pass
    last_close = _C._f(raw_bars[-1].get("c") if raw_bars[-1].get("c") is not None else raw_bars[-1].get("close"))
    fsh_pit = float_fn(asof_d8) if (callable(float_fn) and len(asof_d8) == 8) else latest_fsh
    if (fsh_use := fsh_pit or latest_fsh) and fsh_use > 0 and last_close and last_close > 0:
        f10_doc["float_mv"] = round(last_close * fsh_use, 2)
    f10_doc.update(_query_pit_fundamentals(ctx, canon, asof_d8, last_close, sim_replay=sim_replay))
    if not sim_replay:
        try:
            glb = _C._glb(ctx, canon)
        except Exception:  # noqa: BLE001
            parts = canon.split(".")
            glb = f"{parts[1].lower()}{parts[0]}" if len(parts) == 2 else canon.lower()
        ov_doc = _OV._ov_disk_load(ctx, glb) or {}
        if b2 := _F10._f10_b2_load(ctx, glb):
            val = b2.get("val") if isinstance(b2.get("val"), dict) else {}
            f10_doc.update({k: v for k, v in {"pe_ttm": val.get("pe_ttm"), "pb": val.get("pb_mrq"), "float_mv": val.get("float_mcap"), "industry": b2.get("sector")}.items() if v is not None and (not isinstance(v, (int, float)) or v > 0)})

    emo_stage = ""
    emo_d8 = wm_d8 if sim_replay else asof_d8
    if len(emo_d8) == 8:
        s_rows = _C._db_rows(ctx, _C.LOCAL_DAILY_DB, "SELECT stage, zt_total, reseal_rate FROM sentiment WHERE trade_date<=? AND ts='close' ORDER BY trade_date DESC LIMIT 1", (emo_d8,))
        if s_rows and s_rows[0][0]:
            zt_s = f"·涨停{int(s_rows[0][1])}" if _C._f(s_rows[0][1]) is not None else ""
            emo_stage = f"{s_rows[0][0]}{zt_s}"

    sec_info = _query_sector_metrics(ctx, c6, asof_dash, sim_replay=sim_replay)
    res = analyze_oracle_bars(
        raw_bars, code=canon, float_fn=float_fn, chips_meta=chips_meta,
        market_info={"date": asof_dash, "emotion_stage": emo_stage},
        sector_info=sec_info, score_info=score_row, dna_info=dna_doc, ov_info=ov_doc, f10_info=f10_doc,
    )
    res["dna"] = {k: dna_doc[k] for k in ("r3_tox", "grade", "level", "label", "summary", "flags") if dna_doc.get(k) is not None}
    res["f10_fast"] = {k: v for k, v in f10_doc.items() if v is not None}
    res["sector_info"] = sec_info
    _C._ttl_put(_DECK_CACHE, _DECK_LOCK, _DECK_MAX, cache_key, ctx, q, res, _TTL_POST_S if (_C._is_postclose(ctx) and not sim_replay) else _TTL_LIVE_S)
    return res
