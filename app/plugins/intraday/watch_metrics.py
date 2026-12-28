# -*- coding: utf-8 -*-
"""自选盯盘轻量指标补齐（5 分钟涨速 + 5 日/ETF 量比）：纯内存快照 + 本地只读库批量缓存，零 TDX 单锁请求。"""
from __future__ import annotations

import datetime as dt
import re
import time
from typing import Any, Dict, List, Optional, Tuple

from app.shared.live_overlay import build_quote_index, get_live_snapshot, lookup_quote
from app.shared.panel_io import db_conn_opt, db_rows_safe, read_panel
from app.shared.values import as_float, is_finite

_ETF_RE = re.compile(r"^(?:50|51|52|53|56|58|158|159)\d{3,4}\.(?:SH|SZ)$", re.I)
_BASE_CACHE: Dict[str, Any] = {"key": "", "at": 0.0, "data": {}}
_BASE_TTL_S = 600.0


def _d8(raw: Any) -> str:
    digits = "".join(ch for ch in str(raw or "").strip()[:10] if ch.isdigit())
    return digits if len(digits) == 8 else ""


def _cutoff_d8(anchor_d8: str, days_back: int = 50) -> str:
    try:
        d = dt.datetime.strptime(anchor_d8, "%Y%m%d") - dt.timedelta(days=days_back)
        return d.strftime("%Y%m%d")
    except ValueError:
        return "00000000"


def _elapsed_minutes(qt_or_asof: Any, *, frozen: bool = False) -> int:
    if frozen:
        return 240
    s = str(qt_or_asof or "").strip()
    m = re.search(r"(\d{2}):(\d{2})", s)
    if not m:
        return 240 if len(_d8(s)) == 8 else 0
    hm = int(m.group(1)) * 60 + int(m.group(2))
    if hm < 570:
        return 0
    if hm <= 690:
        return max(1, hm - 570)
    if hm < 780:
        return 120
    return min(240, 120 + (hm - 780)) if hm < 900 else 240


def _load_5d_baselines(
    ctx: Any, codes: List[str], anchor_d8: str, *, sim_replay: bool = False,
) -> Dict[str, Tuple[Optional[float], Optional[float]]]:
    if not codes or len(anchor_d8) != 8:
        return {}
    sig = f"{anchor_d8}|" + ",".join(sorted(codes))
    now_m = time.monotonic()
    if not sim_replay and _BASE_CACHE["key"] == sig and (now_m - float(_BASE_CACHE["at"])) < _BASE_TTL_S:
        return _BASE_CACHE["data"]

    out: Dict[str, Tuple[Optional[float], Optional[float]]] = {}
    stock_codes = [c for c in codes if not _ETF_RE.match(c)]
    if stock_codes:
        low_d8 = _cutoff_d8(anchor_d8, 55)
        with db_conn_opt(ctx, "track_pool.db") as conn:
            if conn is not None:
                by_ts: Dict[str, List[Tuple[Optional[float], Optional[float]]]] = {}
                for i in range(0, len(stock_codes), 100):
                    ch = stock_codes[i:i + 100]
                    ph = ",".join("?" for _ in ch)
                    sql = (
                        f"SELECT ts_code, trade_date, vol, amount FROM kline "
                        f"WHERE ts_code IN ({ph}) AND trade_date < ? AND trade_date >= ? "
                        f"ORDER BY trade_date DESC"
                    )
                    for ts, _td, vol, amt in db_rows_safe(conn, sql, (*ch, anchor_d8, low_d8)):
                        arr = by_ts.setdefault(str(ts).upper(), [])
                        if len(arr) < 5:
                            arr.append((as_float(vol), as_float(amt)))
                for ts, arr in by_ts.items():
                    vols = [v / 100.0 for v, _ in arr if v is not None and v > 0]
                    amts = [a for _, a in arr if a is not None and a > 0]
                    out[ts] = (
                        (sum(vols) / len(vols)) if len(vols) >= 3 else None,
                        (sum(amts) / len(amts)) if len(amts) >= 3 else None,
                    )

    etf_doc = read_panel(ctx, "etf_snapshot_latest")
    etf_d8 = _d8((etf_doc or {}).get("date"))
    if isinstance(etf_doc, dict) and (not sim_replay or not etf_d8 or etf_d8 <= anchor_d8):
        for r in (etf_doc.get("rows") or ()):
            if not isinstance(r, dict):
                continue
            raw_c = str(r.get("code") or "").strip().upper()
            body = re.sub(r"\D", "", raw_c)
            if len(body) == 6 and (avg20 := as_float(r.get("avg20_amount"))) and avg20 > 0:
                sfx = "SH" if body.startswith("5") else "SZ"
                out[f"{body}.{sfx}"] = (None, avg20)

    if not sim_replay:
        _BASE_CACHE.update(key=sig, at=now_m, data=out)
    return out


def build_watch_metrics(
    ctx: Any, codes: str, *, sim_replay: bool = False, watermark8: str = "",
) -> Dict[str, Any]:
    uniq = list(dict.fromkeys(
        c.strip().upper() for c in str(codes or "").split(",") if c.strip()
    ))[:300]
    if not uniq:
        return {"ok": True, "trade_date": None, "asof": "", "metrics": {}}

    snap = get_live_snapshot(ctx, codes=uniq, include_etf=True, allow_fetch=False, wait_s=0.0)
    quotes = snap.get("quotes") if isinstance(snap.get("quotes"), dict) else {}
    if not quotes and not sim_replay:
        exp_d8 = ""
        tc = getattr(ctx, "trade_clock", None)
        if callable(fn := getattr(tc, "expected_data_date8", None)):
            try:
                exp_d8 = _d8(fn())
            except Exception:  # noqa: BLE001
                exp_d8 = ""
        if exp_d8:
            snap = get_live_snapshot(ctx, codes=uniq, include_etf=True, allow_fetch=False, for_date=exp_d8)
            quotes = snap.get("quotes") if isinstance(snap.get("quotes"), dict) else {}

    td8 = _d8(snap.get("trade_date") or snap.get("asof")) or watermark8 or dt.datetime.now().strftime("%Y%m%d")
    if sim_replay and watermark8 and td8 > watermark8:
        td8 = watermark8
    asof = str(snap.get("asof") or "")
    phase = str(snap.get("phase") or "").lower()
    frozen = bool(snap.get("frozen_close")) or phase in ("post_close", "post_close_solidified", "pre_open", "non_trading", "holiday", "weekend")
    q_idx = build_quote_index(quotes)
    base_map = _load_5d_baselines(ctx, uniq, td8, sim_replay=sim_replay)

    metrics: Dict[str, Dict[str, Optional[float]]] = {}
    for ts in uniq:
        q = lookup_quote(q_idx, ts)
        if not isinstance(q, dict):
            continue
        p5 = round(float(q["pct_5m"]), 2) if is_finite(q.get("pct_5m")) else None
        em = _elapsed_minutes(q.get("quote_time") or q.get("asof") or asof, frozen=frozen)
        avg_hands, avg_amt = base_map.get(ts, (None, None))
        vol = as_float(q.get("volume"))
        amt = as_float(q.get("amount"))
        vr: Optional[float] = None
        if em > 0:
            if not _ETF_RE.match(ts) and vol and vol > 0 and avg_hands and avg_hands > 0:
                vr = round((vol / float(em)) / (avg_hands / 240.0), 2)
            elif amt and amt > 0 and avg_amt and avg_amt > 0:
                vr = round((amt / float(em)) / (avg_amt / 240.0), 2)
        if p5 is not None or vr is not None:
            metrics[ts] = {"pct_5m": p5, "vol_ratio": vr}

    return {"ok": True, "trade_date": td8, "asof": asof, "frozen": frozen, "metrics": metrics}
