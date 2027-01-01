# -*- coding: utf-8 -*-
"""tools/agent_arena/auction_ops.py · 集合竞价快照、统计宽度指数盘口清洗与哨兵个股评估辅助。"""
from __future__ import annotations

import re, time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from typing import Any

from tools.agent_arena.auth import ArenaValidationError

TZ_SH = timezone(timedelta(hours=8))
BREADTH_INDEX_CODES: frozenset[str] = frozenset({"880005.SH", "880006.SH"})
MAX_AUCTION_CODES = 20
MICRO_POLL_WINDOW_END = "09:25:12"
MICRO_POLL_MAX_RETRIES = 2
MICRO_POLL_INTERVAL_S = 0.8


def _norm_hms(raw: Any, default: str = "") -> str:
    m = re.search(r"(\d{2}:\d{2}(?::\d{2})?)", str(raw or "").strip())
    return (f"{m.group(1)}:00" if len(m.group(1)) == 5 else m.group(1)) if m else default


def _bar_has_vol(b: dict[str, Any]) -> bool:
    return any((fv := _safe_float(b.get(k))) is not None and fv > 0 for k in ("volume", "vol", "vol_lots", "matched"))


def _d8(raw: Any) -> str:
    return "".join(ch for ch in str(raw or "") if ch.isdigit())[:8]


def _d8_to_iso(d8: str) -> str:
    return f"{d8[:4]}-{d8[4:6]}-{d8[6:8]}" if len(d8) == 8 and d8.isdigit() else d8


def _safe_float(val: Any) -> float | None:
    if val in (None, ""): return None
    try: return float(val)
    except (TypeError, ValueError): return None


def format_breadth_index_quote(
    ts: str, q5_doc: dict[str, Any], bars_series: dict[str, Any], *,
    is_auction_breadth: bool, fresh: bool, fresh_reason: str, cur_sh: datetime, sim_date: str = "",
) -> dict[str, Any]:
    """清洗 880005.SH / 880006.SH 宽度统计指数盘口，剔除个股涨跌停笼子与伪涨跌幅。"""
    qt_raw = str(q5_doc.get("quote_time") or "").strip()
    m_qt = re.search(r"(\d{2}:\d{2}(?::\d{2})?)", qt_raw)
    qt_hms = (m_qt.group(1) + (":00" if len(m_qt.group(1)) == 5 else "")) if m_qt else ""
    bar_lt = bars_series.get("latest") if isinstance(bars_series.get("latest"), dict) else {}
    raw_asof_d8, today_d8 = _d8(q5_doc.get("asof")), cur_sh.strftime("%Y%m%d")
    mkt_d8 = _d8(sim_date) or _d8(bar_lt.get("time_label") or bar_lt.get("date")) or (raw_asof_d8 if raw_asof_d8 and raw_asof_d8 <= today_d8 else today_d8)
    mkt_iso = _d8_to_iso(mkt_d8) if mkt_d8 else str(q5_doc.get("asof") or "")[:10]
    eff_hms = "15:00:00" if (qt_hms and qt_hms > "15:00:00") else qt_hms
    mkt_asof = f"{mkt_iso} {eff_hms}".strip() if mkt_iso else q5_doc.get("asof")
    last_v = None if is_auction_breadth else _safe_float(q5_doc.get("last"))
    hi_v = None if is_auction_breadth else _safe_float(q5_doc.get("high"))
    lo_v = None if is_auction_breadth else _safe_float(q5_doc.get("low"))
    ticks = q5_doc.get("ticks") if isinstance(q5_doc.get("ticks"), list) else []
    tick_n = None
    if ticks and isinstance(ticks[0], dict) and ticks[0].get("n") is not None:
        raw_n = _safe_float(ticks[0].get("n"))
        if raw_n is not None and raw_n >= 0 and int(round(raw_n)) % 1000 == 0 and 0 <= (cand_n := int(round(raw_n)) // 1000) <= 6000:
            tick_n = cand_n
    if ts == "880005.SH":
        up_c = int(round(last_v)) if last_v is not None else None
        tot_c = int(round(hi_v)) if (hi_v is not None and hi_v > 0) else None
        flat_c = int(round(lo_v)) if (lo_v is not None and (not tot_c or lo_v <= tot_c * 0.25)) else None
        dn_c = None
        if up_c is not None:
            if tick_n is not None and (not tot_c or abs((up_c + tick_n + (flat_c or 0)) - tot_c) <= 40):
                dn_c = tick_n
            elif tot_c is not None and tot_c >= up_c + (flat_c or 0):
                dn_c = tot_c - up_c - (flat_c or 0)
        breadth = {"index_kind": "advance_decline", "up": up_c, "down": dn_c, "flat": flat_c, "total": tot_c, "quote_time": qt_raw or None, "asof": mkt_asof}
    else:
        lu_c = int(round(last_v)) if last_v is not None else None
        ld_c = tick_n if (not is_auction_breadth and lu_c is not None) else None
        breadth = {"index_kind": "limit_up_down", "limit_up": lu_c, "limit_down": ld_c, "quote_time": qt_raw or None, "asof": mkt_asof}
    return {
        "ts_code": ts, "quote_kind": "breadth_index", "last": last_v, "pre_close": None, "change_pct": None,
        "high": hi_v, "low": lo_v, "limit_up": None, "limit_down": None, "quote_time": q5_doc.get("quote_time"),
        "asof": mkt_asof, "asks": [], "bids": [], "stats": {}, "ticks": [],
        "breadth": breadth, "fresh": fresh, "freshness_reason": fresh_reason,
    }


def _resolve_ex_right_pre_close(panel: Any, ts: str, target_d8: str, *, sim_session: str | None = None, q5_doc: dict[str, Any] | None = None, intra_pc: float | None = None, today_d8: str = "") -> float | None:
    if isinstance(q5_doc, dict) and (not target_d8 or target_d8 == today_d8):
        if (q_pc := _safe_float(q5_doc.get("pre_close"))) is not None and q_pc > 0:
            return round(q_pc, 3)
    qfq_doc = panel._get_optional(f"/api/p/kline/bars/{ts}", params={"limit": 15, "adjust": "qfq"}, use_cache=True, sim_session=sim_session)
    qfq_bars = [b for b in (qfq_doc.get("bars") or []) if isinstance(b, dict) and _d8(b.get("date") or b.get("trade_date")) <= target_d8]
    prior_bars = [b for b in qfq_bars if _d8(b.get("date") or b.get("trade_date")) < target_d8]
    if prior_bars and (pq := _safe_float(prior_bars[-1].get("close"))) and pq > 0:
        return round(pq, 3)
    return round(intra_pc, 3) if (intra_pc and intra_pc > 0) else None


def _fetch_q5_and_intra(
    panel: Any, ts: str, req_d8: str, ref_d8: str, today_d8: str, eff_hms: str,
    *, sim_session: str | None, bypass_cache: bool, batch_codes: str = "",
) -> tuple[dict[str, Any], dict[str, Any]]:
    use_c = not bypass_cache
    q_kw = {"refresh": 1} if bypass_cache else None
    i_kw: dict[str, Any] = {**({"refresh": 1} if bypass_cache else {}), **({"batch_codes": batch_codes} if batch_codes else {})} or None  # type: ignore[assignment]
    q5 = panel._get_optional(f"/api/p/kline/quote5/{ts}", params=q_kw, use_cache=use_c, sim_session=sim_session) if req_d8 == ref_d8 else {}
    is_live_today = (not sim_session) and (req_d8 == today_d8)
    if is_live_today:
        intra = panel._get_optional(f"/api/p/kline/intraday/{ts}", params=i_kw, use_cache=use_c)
    else:
        hdrs = {"X-Sim-Session": sim_session or "arena_auc_ro", "X-Sim-Date": req_d8, "X-Sim-Time": eff_hms}
        try:
            resp = panel._client.request("GET", f"/api/p/kline/intraday/{ts}", params=i_kw, headers=hdrs, timeout=6.0)
            intra = resp.json() if resp.status_code == 200 else {}
        except Exception:  # noqa: BLE001
            intra = {}
    return (q5 if isinstance(q5, dict) else {}), (intra if isinstance(intra, dict) else {})


def _resolve_three_tier_open(
    panel: Any, ts: str, req_d8: str, today_d8: str, eff_hms: str,
    *, sim_session: str | None, q5: dict[str, Any], intra: dict[str, Any], explicit_0925_pts: list[dict[str, Any]],
) -> tuple[bool, str, float | None, float | None, float | None, str]:
    iso = _d8_to_iso(req_d8)
    is_live_today = (not sim_session) and (req_d8 == today_d8)
    q5_open, q5_oamt = _safe_float(q5.get("open")), _safe_float(q5.get("open_amount"))
    q5_tot = _safe_float((q5.get("stats") or {}).get("total_vol")) if isinstance(q5.get("stats"), dict) else None
    q5_qt = _norm_hms(q5.get("quote_time"))
    q5_d8 = _d8(q5.get("asof"))

    # Tier 1: opening_match_today / opening_match_history (via intra.settled_open or explicit 09:25:00 match point)
    so = intra.get("settled_open") if isinstance(intra.get("settled_open"), dict) else {}
    if so.get("is_settled") and str(so.get("source") or "") == "eltdx:opening_match":
        if (op1 := _safe_float(so.get("price"))) and op1 > 0 and (vl1 := _safe_float(so.get("volume_lots"))) and vl1 > 0:
            amt1 = round(q5_oamt, 2) if (is_live_today and q5_oamt and q5_oamt > 0 and q5_open and abs(q5_open - op1) <= 0.02) else (_safe_float(so.get("amount")) or round(op1 * vl1 * 100.0, 2))
            return True, "SETTLED_BY_AUCTION", round(op1, 3), round(vl1, 2), round(amt1, 2), f"{iso} {_norm_hms(so.get('time'), '09:25:00')}"
    if explicit_0925_pts:
        pt25 = explicit_0925_pts[-1]
        op25 = _safe_float(pt25.get("price"))
        vl25 = _safe_float(pt25.get("matched") if pt25.get("matched") is not None else pt25.get("volume"))
        if op25 and op25 > 0 and vl25 and vl25 > 0:
            return True, "SETTLED_BY_AUCTION", round(op25, 3), round(vl25, 2), round(op25 * vl25 * 100.0, 2), f"{iso} 09:25:00"

    # Tier 2: quote5.open + open_amount (live today with quote_time >= 09:25:00 and total_vol > 0)
    if is_live_today and (not q5_d8 or q5_d8 == req_d8) and q5_qt >= "09:25:00" and q5_open and q5_open > 0 and q5_tot and q5_tot > 0:
        by_auc = (eff_hms < "09:30:00") or bool(q5_oamt and q5_oamt > 0)
        lots2 = round(q5_tot, 2) if eff_hms < "09:30:00" else (round(q5_oamt / (q5_open * 100.0), 2) if (q5_oamt and q5_oamt > 0) else None)
        amt2 = round(q5_oamt, 2) if (q5_oamt and q5_oamt > 0) else (round(q5_open * q5_tot * 100.0, 2) if eff_hms < "09:30:00" else None)
        st2 = "SETTLED_BY_AUCTION" if by_auc else "SETTLED_FIRST_CONTINUOUS_TRADE"
        return True, st2, round(q5_open, 3), lots2, amt2, f"{iso} {'09:25:00' if by_auc else q5_qt}"
    if so.get("is_settled") and str(so.get("source") or "") == "eltdx:depth" and (op_d := _safe_float(so.get("price"))) and op_d > 0:
        st_d = str(so.get("status") or "SETTLED_BY_AUCTION")
        return True, st_d, round(op_d, 3), _safe_float(so.get("volume_lots")), _safe_float(so.get("amount")), f"{iso} {_norm_hms(so.get('time'), '09:25:00')}"

    # Tier 3: First valid 1m bar or raw daily bar on req_d8 with volume > 0 (strictly blocks zero-volume suspended bars)
    if eff_hms >= "09:30:00" or ((not sim_session) and req_d8 < today_d8):
        if so.get("is_settled") and str(so.get("source") or "").startswith("bar_") and (op_b := _safe_float(so.get("price"))) and op_b > 0:
            return True, "SETTLED_FROM_BAR", round(op_b, 3), None, None, f"{iso} {_norm_hms(so.get('time'), '09:30:00')}"
        intra_d8 = _d8(intra.get("date"))
        pts_m = (intra.get("points") or intra.get("bars") or []) if (not intra_d8 or intra_d8 == req_d8) else []
        traded_pt = next((p for p in pts_m if isinstance(p, dict) and _bar_has_vol(p)), None)
        if traded_pt is not None and isinstance(pts_m[0], dict):
            op_m = _safe_float(pts_m[0].get("open") or pts_m[0].get("close")) if (str(pts_m[0].get("t") or "") == "09:30" and str(traded_pt.get("t") or "") == "09:31") else _safe_float(traded_pt.get("open") or traded_pt.get("close"))
            if op_m and op_m > 0:
                return True, "SETTLED_FROM_BAR", round(op_m, 3), None, None, f"{iso} {_norm_hms(traded_pt.get('t'), '09:30:00')}"
        raw_doc = panel._get_optional(f"/api/p/kline/bars/{ts}", params={"limit": 5, "adjust": "raw"}, use_cache=True, sim_session=sim_session)
        for db in reversed(raw_doc.get("bars") or [] if isinstance(raw_doc, dict) else []):
            if isinstance(db, dict) and _d8(db.get("date") or db.get("trade_date")) == req_d8:
                if _bar_has_vol(db) and (op_day := _safe_float(db.get("open"))) and op_day > 0:
                    return True, "SETTLED_FROM_BAR", round(op_day, 3), None, None, f"{iso} 09:30:00"
                break
    return False, "UNSETTLED", None, None, None, f"{iso} {eff_hms}"


def build_auction_snapshot(
    panel: Any, ts_codes: list[str], *, normalize_code_fn: Any, date: str = "",
    sim_session: str | None = None, sim_date: str = "", sim_time: str = "",
    now_dt: datetime | None = None, sleep_fn: Any = None,
) -> dict[str, Any]:
    """构建集合竞价快照：物理隔离时钟阶段与三级真实开盘价确权，彻底阻断 09:24:59 前虚拟价冒充定格价。"""
    if not isinstance(ts_codes, list) or not ts_codes:
        raise ArenaValidationError("ts_codes 必须为非空证券代码数组。", error_code="invalid_ts_codes")
    if len(ts_codes) > MAX_AUCTION_CODES:
        raise ArenaValidationError(f"单次最多查询 {MAX_AUCTION_CODES} 只标的竞价快照。", error_code="too_many_ts_codes")
    codes, bad = [], []
    for raw_c in ts_codes:
        nc = normalize_code_fn(str(raw_c or ""))
        if not nc: bad.append(str(raw_c))
        elif nc not in codes: codes.append(nc)
    if bad:
        raise ArenaValidationError(f"存在非法证券代码: {bad}", error_code="invalid_ts_code", details={"invalid_codes": bad})

    cur_sh = now_dt or datetime.now(TZ_SH)
    today_d8, wall_hms = cur_sh.strftime("%Y%m%d"), cur_sh.strftime("%H:%M:%S")
    sim_d8 = _d8(sim_date)
    ref_d8 = sim_d8 if sim_session else today_d8
    req_d8 = _d8(date) if str(date or "").strip() else ref_d8
    if not req_d8 or len(req_d8) != 8:
        raise ArenaValidationError(f"非法日期参数 date={date!r}（需 YYYYMMDD 或 YYYY-MM-DD）", error_code="invalid_date")
    if sim_session and sim_d8 and req_d8 > sim_d8:
        raise ArenaValidationError(f"回放防未来拦截：请求竞价日期 {req_d8} 晚于当前仿真日期 {sim_d8}。", error_code="future_date_forbidden")

    def _cur_eff_hms(slept_s: float = 0.0) -> str:
        if sim_session and req_d8 == sim_d8:
            return _norm_hms(sim_time or "15:00:00", "15:00:00")
        if (not sim_session) and req_d8 == today_d8:
            dt_now = (cur_sh + timedelta(seconds=slept_s)) if now_dt is not None else datetime.now(TZ_SH)
            return dt_now.strftime("%H:%M:%S")
        return "15:00:00"

    def _extract_virt(q5_d: dict[str, Any], intra_d: dict[str, Any], hms_now: str, c_stage: str) -> tuple[list[dict[str, Any]], list[dict[str, Any]], float | None, float | None, float | None, int | None, str | None]:
        all_a = [p for p in (intra_d.get("auction") or []) if isinstance(p, dict) and _norm_hms(p.get("t")) <= hms_now] if c_stage != "PRE_AUCTION" else []
        v_pts = [p for p in all_a if "09:15:00" <= _norm_hms(p.get("t")) < "09:25:00"]
        e_0925 = [p for p in all_a if _norm_hms(p.get("t")) >= "09:25:00"]
        v_px = v_lots = unm_s = None
        v_asof: str | None = None
        t_dir: int | None = None
        if v_pts:
            lv = v_pts[-1]
            v_px = _safe_float(lv.get("price"))
            v_lots = _safe_float(lv.get("matched") if lv.get("matched") is not None else lv.get("volume"))
            unm, udir = _safe_float(lv.get("unmatched")), lv.get("un_dir")
            if unm is not None:
                unm_s = 0.0 if unm == 0 else (round(unm * (1.0 if int(udir) >= 0 else -1.0), 2) if udir in (1, -1, "1", "-1") else None)
            if len(v_pts) >= 2 and v_px is not None and (pv := _safe_float(v_pts[-2].get("price"))) is not None:
                t_dir = 1 if v_px > pv + 1e-6 else (-1 if v_px < pv - 1e-6 else 0)
            elif v_px is not None:
                t_dir = 0
            if vt := _norm_hms(lv.get("t")):
                v_asof = f"{iso_d8} {vt}"
        elif c_stage == "CALL_AUCTION":
            bids, asks = q5_d.get("bids") or [], q5_d.get("asks") or []
            b1 = _safe_float(bids[0].get("price") if (bids and isinstance(bids[0], dict)) else None)
            a1 = _safe_float(asks[0].get("price") if (asks and isinstance(asks[0], dict)) else None)
            v_px = b1 if (b1 and a1 and abs(b1 - a1) < 1e-6) else _safe_float(q5_d.get("last"))
            if v_px is not None:
                v_asof = f"{iso_d8} {_norm_hms(q5_d.get('quote_time'), hms_now)}"
        return v_pts, e_0925, v_px, v_lots, unm_s, t_dir, v_asof

    eff_hms = _cur_eff_hms(0.0)
    clock_stage = "PRE_AUCTION" if eff_hms < "09:15:00" else ("CALL_AUCTION" if eff_hms < "09:25:00" else "POST_AUCTION")
    eff_sleep = sleep_fn if callable(sleep_fn) else time.sleep
    iso_d8 = _d8_to_iso(req_d8)
    batch_csv = ",".join(codes) if len(codes) > 1 else ""
    raw_map: dict[str, tuple[dict[str, Any], dict[str, Any]]] = {}
    raw_map[codes[0]] = _fetch_q5_and_intra(panel, codes[0], req_d8, ref_d8, today_d8, eff_hms, sim_session=sim_session, bypass_cache=False, batch_codes=batch_csv)
    if len(codes) > 1:
        with ThreadPoolExecutor(max_workers=min(6, len(codes) - 1)) as pool:
            futs = {ts: pool.submit(_fetch_q5_and_intra, panel, ts, req_d8, ref_d8, today_d8, eff_hms, sim_session=sim_session, bypass_cache=False) for ts in codes[1:]}
            for ts, fut in futs.items():
                raw_map[ts] = fut.result()

    st_map: dict[str, dict[str, Any]] = {}
    for ts in codes:
        q5, intra = raw_map[ts]
        cur_h = _cur_eff_hms(0.0)
        c_st = "PRE_AUCTION" if cur_h < "09:15:00" else ("CALL_AUCTION" if cur_h < "09:25:00" else "POST_AUCTION")
        v_pts, e_25, v_px, v_lots, unm_s, t_dir, v_asof = _extract_virt(q5, intra, cur_h, c_st)
        intra_pc = _safe_float(intra.get("today_pre_close") if _d8(intra.get("today_date")) == req_d8 else (intra.get("pre_close") or intra.get("prev_close")))
        pre_c = _resolve_ex_right_pre_close(panel, ts, req_d8, sim_session=sim_session, q5_doc=q5 if not sim_session else None, intra_pc=intra_pc, today_d8=today_d8)
        is_set, op_st, op_px, op_lots, op_amt, set_asof = (False, "PRE_AUCTION" if c_st == "PRE_AUCTION" else "UNSETTLED_VIRTUAL", None, None, None, f"{iso_d8} {cur_h}")
        if c_st == "POST_AUCTION":
            is_set, op_st, op_px, op_lots, op_amt, set_asof = _resolve_three_tier_open(panel, ts, req_d8, today_d8, cur_h, sim_session=sim_session, q5=q5, intra=intra, explicit_0925_pts=e_25)
        st_map[ts] = {"q5": q5, "intra": intra, "c_st": c_st, "v_pts": v_pts, "e_25": e_25, "v_px": v_px, "v_lots": v_lots, "unm_s": unm_s, "t_dir": t_dir, "v_asof": v_asof, "pre_c": pre_c, "is_set": is_set, "op_st": op_st, "op_px": op_px, "op_lots": op_lots, "op_amt": op_amt, "set_asof": set_asof, "polls": 0}

    slept_total = 0.0
    for _ in range(MICRO_POLL_MAX_RETRIES):
        cur_h = _cur_eff_hms(slept_total)
        if not ((not sim_session) and req_d8 == today_d8 and "09:25:00" <= cur_h < MICRO_POLL_WINDOW_END):
            break
        pend_codes = [ts for ts in codes if st_map[ts]["c_st"] == "POST_AUCTION" and not st_map[ts]["is_set"] and st_map[ts]["v_pts"]]
        if not pend_codes:
            break
        eff_sleep(MICRO_POLL_INTERVAL_S)
        slept_total += MICRO_POLL_INTERVAL_S
        cur_h = _cur_eff_hms(slept_total)
        p_csv = ",".join(pend_codes) if len(pend_codes) > 1 else ""
        refreshed: dict[str, tuple[dict[str, Any], dict[str, Any]]] = {pend_codes[0]: _fetch_q5_and_intra(panel, pend_codes[0], req_d8, ref_d8, today_d8, cur_h, sim_session=sim_session, bypass_cache=True, batch_codes=p_csv)}
        if len(pend_codes) > 1:
            with ThreadPoolExecutor(max_workers=min(6, len(pend_codes) - 1)) as pool:
                pfuts = {ts: pool.submit(_fetch_q5_and_intra, panel, ts, req_d8, ref_d8, today_d8, cur_h, sim_session=sim_session, bypass_cache=True) for ts in pend_codes[1:]}
                for ts, fut in pfuts.items():
                    refreshed[ts] = fut.result()
        for ts in pend_codes:
            s = st_map[ts]
            s["polls"] += 1
            s["q5"], s["intra"] = refreshed[ts]
            v_pts2, e_25_2, v_px2, v_lots2, unm_s2, t_dir2, v_asof2 = _extract_virt(s["q5"], s["intra"], cur_h, "POST_AUCTION")
            if v_pts2:
                s["v_pts"], s["v_px"], s["v_lots"], s["unm_s"], s["t_dir"], s["v_asof"] = v_pts2, v_px2, v_lots2, unm_s2, t_dir2, v_asof2
            s["e_25"] = e_25_2
            s["is_set"], s["op_st"], s["op_px"], s["op_lots"], s["op_amt"], s["set_asof"] = _resolve_three_tier_open(panel, ts, req_d8, today_d8, cur_h, sim_session=sim_session, q5=s["q5"], intra=s["intra"], explicit_0925_pts=e_25_2)

    final_hms = _cur_eff_hms(slept_total)
    items: list[dict[str, Any]] = []
    for ts in codes:
        s = st_map[ts]
        q5, c_st, v_pts, e_25, pre_c = s["q5"], s["c_st"], s["v_pts"], s["e_25"], s["pre_c"]
        v_px, v_lots, v_asof, unm_s, t_dir = s["v_px"], s["v_lots"], s["v_asof"], s["unm_s"], s["t_dir"]
        is_settled, open_status, open_px, open_lots, open_amt, settled_asof = s["is_set"], s["op_st"], s["op_px"], s["op_lots"], s["op_amt"], s["set_asof"]
        if c_st in ("PRE_AUCTION", "CALL_AUCTION"):
            item_stage = c_st
        elif is_settled:
            item_stage = "AUCTION_SETTLED"
            if e_25 and v_pts and open_px is not None and (lv_px := _safe_float(v_pts[-1].get("price"))) is not None:
                t_dir = 1 if open_px > lv_px + 1e-6 else (-1 if open_px < lv_px - 1e-6 else 0)
        elif "09:25:00" <= final_hms < MICRO_POLL_WINDOW_END and v_pts:
            item_stage = open_status = "OPEN_MATCH_PENDING"
        elif q5.get("bids") or q5.get("asks") or v_pts:
            item_stage = open_status = "AUCTION_NO_MATCH"
        else:
            item_stage = open_status = "SUSPENDED_OR_NO_QUOTE"

        open_pct = round((open_px / pre_c - 1.0) * 100.0, 2) if (is_settled and open_px and pre_c and pre_c > 0) else None
        tail_rush = round((open_px / v_px - 1.0) * 100.0, 2) if (is_settled and open_px and v_px and v_px > 0) else None
        if c_st == "CALL_AUCTION":
            compat_px, compat_lots = v_px, v_lots
            compat_pct = round((v_px / pre_c - 1.0) * 100.0, 2) if (v_px and pre_c and pre_c > 0) else None
            compat_amt = round(v_px * v_lots * 100.0, 2) if (v_px is not None and v_lots is not None) else None
            item_asof = v_asof or f"{iso_d8} {final_hms}"
        elif is_settled:
            compat_px, compat_pct, compat_lots, compat_amt, item_asof = open_px, open_pct, open_lots, open_amt, settled_asof
        else:
            compat_px = compat_pct = compat_lots = compat_amt = None
            item_asof = f"{iso_d8} {final_hms}"

        f10 = panel._get_optional(f"/api/f10_brief/{ts}", use_cache=True, sim_session=sim_session)
        ff_shares = _safe_float(f10.get("free_float_shares") or f10.get("float_shares"))
        if (not ff_shares or ff_shares <= 0) and (fmcap := _safe_float(f10.get("float_mcap"))) and fmcap > 0 and (ref_p := pre_c or open_px or v_px or _safe_float(q5.get("last"))) and ref_p > 0:
            ff_shares = round((fmcap * 1e8 if fmcap < 1e7 else fmcap) / ref_p, 0)
        to_pct = round((compat_lots * 100.0) / ff_shares * 100.0, 4) if (compat_lots is not None and ff_shares and ff_shares > 0) else None

        items.append({
            "ts_code": ts, "trade_date": iso_d8, "stage": item_stage, "clock_stage": c_st,
            "open_price_status": open_status, "is_settled_open": is_settled, "pre_close": pre_c,
            "last_virtual_price": v_px, "last_virtual_asof": v_asof, "last_virtual_vol_lots": v_lots,
            "open_price": open_px, "open_open_pct": open_pct, "open_match_lots": open_lots,
            "open_match_amount": open_amt, "tail_rush_pct": tail_rush,
            "auction_price": compat_px, "auction_open_pct": compat_pct,
            "auction_vol_lots": compat_lots, "auction_amount": compat_amt,
            "free_float_shares": ff_shares, "turnover_float_pct": to_pct,
            "unmatched_signed_lots": unm_s, "tail_tick_dir": t_dir,
            "tick_count": len(v_pts), "micro_poll_attempts": s["polls"], "asof": item_asof,
        })
    stages = {it["stage"] for it in items}
    top_stage = items[0]["stage"] if len(stages) == 1 else ("AUCTION_SETTLED" if "AUCTION_SETTLED" in stages else items[0]["stage"])
    return {"ok": True, "trade_date": iso_d8, "stage": top_stage, "clock_stage": items[0]["clock_stage"], "count": len(items), "items": items}


def evaluate_stock_wake_rule(
    rule: dict[str, Any], *, ts: str, rtype: str, thr: float, now_dt: datetime,
    stock_brief: dict[str, Any], vol_ratio_fn: Any, prev_raw_close: float | None = None,
) -> tuple[bool, str, dict[str, Any]]:
    """评估个股哨兵规则：严格 fresh 守门、竞价专用规则隔离、文案与快照同源、除权跳空防误触。"""
    quote = stock_brief.get("quote") if isinstance(stock_brief.get("quote"), dict) else {}
    latest = stock_brief.get("latest") if isinstance(stock_brief.get("latest"), dict) else {}
    is_fresh, q_last, q_chg, pre_c = quote.get("fresh") is True, _safe_float(quote.get("last")), _safe_float(quote.get("change_pct")), _safe_float(quote.get("pre_close"))
    hhmm = now_dt.strftime("%H:%M")

    if rtype in ("auction_price_above", "auction_price_below"):
        if not ("09:15" <= hhmm < "09:30"):
            return False, "", {}
        bids, asks = quote.get("bids") or [], quote.get("asks") or []
        b1 = _safe_float(bids[0].get("price") if (bids and isinstance(bids[0], dict)) else (bids[0][0] if (bids and isinstance(bids[0], (list, tuple)) and bids[0]) else None))
        a1 = _safe_float(asks[0].get("price") if (asks and isinstance(asks[0], dict)) else (asks[0][0] if (asks and isinstance(asks[0], (list, tuple)) and asks[0]) else None))
        auc_px = q_last if q_last is not None else (b1 if (b1 is not None and a1 is not None and abs(b1 - a1) < 1e-6) else b1)
        if auc_px is None or auc_px <= 0:
            return False, "", {}
        auc_chg = round((auc_px / pre_c - 1.0) * 100.0, 2) if (pre_c and pre_c > 0) else q_chg
        snap = {"ts_code": ts, "last": auc_px, "change_pct": auc_chg, "pre_close": pre_c, "fresh": is_fresh, "stage": "CALL_AUCTION", "quote_time": quote.get("quote_time") or latest.get("quote_time") or now_dt.strftime("%H:%M:%S"), "bid1": (bids or [None])[0], "ask1": (asks or [None])[0]}
        if rtype == "auction_price_above" and auc_px >= thr:
            return True, f"{ts} 竞价虚拟撮合 {float(snap['last']):.2f} 突破上沿 {thr:.2f}", snap
        if rtype == "auction_price_below" and auc_px <= thr:
            return True, f"{ts} 竞价虚拟撮合 {float(snap['last']):.2f} 跌破下沿 {thr:.2f}", snap
        return False, "", {}

    if rtype in ("price_above", "price_below", "pct_change"):
        if not is_fresh or q_last is None:
            return False, "", {}
        snap = {"ts_code": ts, "last": q_last, "change_pct": q_chg, "pre_close": pre_c, "fresh": True, "quote_time": quote.get("quote_time") or latest.get("quote_time"), "bid1": (quote.get("bids") or [None])[0], "ask1": (quote.get("asks") or [None])[0]}
        if rtype == "price_below" and q_last <= thr:
            prc = prev_raw_close if prev_raw_close is not None else _safe_float(stock_brief.get("prev_raw_close") or quote.get("prev_raw_close"))
            if pre_c and prc and prc > pre_c + 0.005 and thr > pre_c:
                adj_thr = round(thr * (pre_c / prc), 3)
                if q_last > adj_thr + 1e-6:
                    snap.update(corporate_action_suspected=True, adjusted_threshold=round(adj_thr, 2), prev_raw_close=prc)
                    return True, f"[corporate_action_suspected] {ts} 除权跳空防误触：现价 {float(snap['last']):.2f} 低于除权前阈值 {thr:.2f}（今日除权参考价 {pre_c:.2f} < 昨未复权收盘 {prc:.2f}，折算阈值约 {adj_thr:.2f}，未破折算位，本次免扣 AP）", snap
            return True, f"{ts} 现价 {float(snap['last']):.2f} 跌破下沿 {thr:.2f}", snap
        if rtype == "price_above" and q_last >= thr:
            return True, f"{ts} 现价 {float(snap['last']):.2f} 突破上沿 {thr:.2f}", snap
        if rtype == "pct_change" and q_chg is not None and ((thr >= 0 and q_chg >= thr) or (thr < 0 and q_chg <= thr)):
            return True, f"{ts} 现价 {float(snap['last']):.2f} 涨跌幅 {q_chg:+.2f}% 触发阈值 {thr:+.2f}%", snap
        return False, "", {}

    if rtype == "volume_spike" and is_fresh and q_last is not None and (vr := vol_ratio_fn(stock_brief)) is not None and vr >= thr:
        snap = {"ts_code": ts, "last": q_last, "change_pct": q_chg, "fresh": is_fresh, "quote_time": quote.get("quote_time") or latest.get("quote_time"), "bid1": (quote.get("bids") or [None])[0], "ask1": (quote.get("asks") or [None])[0], "vol_ratio": vr}
        return True, f"{ts} 现价 {q_last:.2f} 放量倍数 {vr:.2f}x >= 阈值 {thr:.2f}x", snap
    return False, "", {}


def get_auction_snapshot_op(
    storage: Any, panel: Any, tracer: Any, seat: dict[str, Any], *,
    ts_codes: list[str], date: str = "", replay_uid: str | None = None, thought: str = "",
) -> dict[str, Any]:
    from tools.agent_arena import blind_mask as _bm, replay_ops as _replay_ops, spectate_pacing as _pacing  # noqa: PLC0415
    target_uid, mode, sim_session, camp = _replay_ops.resolve_replay_context(storage, seat, replay_uid)
    blind_spec = (camp.get("blind_spec") if isinstance(camp, dict) and camp.get("blind_mode") else None)
    ev_td = str(camp.get("trade_date") or "") if isinstance(camp, dict) else ""
    ev_tm = str(camp.get("sim_time") or "") if isinstance(camp, dict) else ""
    real_codes = [_bm.resolve_input_code(blind_spec, c) if blind_spec else c for c in (ts_codes or [])]
    real_date = (_bm.resolve_input_date(blind_spec, date) if (blind_spec and date and hasattr(_bm, "resolve_input_date")) else date)
    res = panel.get_auction_snapshot(real_codes, date=real_date, sim_session=sim_session, sim_date=ev_td, sim_time=ev_tm)
    res["mode"] = mode
    norm_codes = [str(x.get("ts_code") or "") for x in (res.get("items") or []) if isinstance(x, dict) and x.get("ts_code")]
    tracer.record(seat["agent_id"], seat["session_epoch"], tool="get_auction_snapshot", ts_codes=norm_codes, sections=["auction"])
    storage.append_event(
        agent_id=seat["agent_id"], sim_uid=target_uid, mode=mode,
        session_epoch=seat["session_epoch"], event_type="TOOL_SCAN",
        trade_date=ev_td, sim_time=ev_tm,
        payload={"tool": "get_auction_snapshot", "ts_codes": norm_codes, "stage": res.get("stage"), "thought": _pacing.clean_thought(thought)},
    )
    return _replay_ops.mask_tool_output_if_blind(storage, seat, camp, res)


def evaluate_sector_move_rule(rule: dict[str, Any], thr: float, sector_doc: dict[str, Any] | None) -> tuple[bool, str, dict[str, Any]]:
    sec_key = str(rule.get("sector_code") or "").strip().lower()
    rows = [r for b in ("mainline_top", "intraday_pct_top", "rank_top") for r in ((sector_doc or {}).get(b) or []) if isinstance(r, dict)]
    for r in rows:
        code_s = str(r.get("code") or r.get("sector_code") or "").strip().lower()
        name_s = str(r.get("name") or r.get("sector_name") or "").strip().lower()
        if sec_key and sec_key not in (code_s, name_s) and sec_key not in name_s:
            continue
        pct_v = r.get("pct") if r.get("pct") is not None else r.get("change_pct")
        if pct_v not in (None, ""):
            pct_f = float(pct_v)
            if (thr >= 0 and pct_f >= thr) or (thr < 0 and pct_f <= thr):
                nm = r.get("name") or r.get("code") or sec_key
                return True, f"板块异动 {nm} 涨跌幅 {pct_f:+.2f}% 触发阈值 {thr:+.2f}%", {"sector_code": r.get("code") or sec_key, "sector_name": nm, "pct": pct_f, "grade": r.get("grade")}
    return False, "", {}
