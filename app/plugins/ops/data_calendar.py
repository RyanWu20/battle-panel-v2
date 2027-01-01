# -*- coding: utf-8 -*-
"""后台「数据完整度日历」：按月核对行情/AMV/恐慌广度/快讯，并只对不完整的交易日开放手动补数。"""
from __future__ import annotations

import calendar
import re
import statistics
from datetime import date, datetime, timedelta
from typing import Any, Dict, Optional

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel

LAYERS = (("kline", "行情"), ("amv", "AMV"), ("panic", "恐慌广度"), ("news", "快讯"))
SYNCABLE = ("partial", "missing")
POSTCLOSE_HM = (15, 30)
KLINE_MIN_RATIO = 0.9
MAX_SYNC_DATES = 60
RECENT_DAYS = 5
# A 股休市的「工作日」（上交所年度休市安排；周末不用列）。表外的年份按工作日处理，需要时在此补充。
# 2026/2027 对照：https://www.sse.com.cn/disclosure/dealinstruc/closed/
CN_MARKET_HOLIDAYS = frozenset("""
20250101 20250128 20250129 20250130 20250131 20250203 20250204 20250404 20250501 20250502 20250505 20250602
20251001 20251002 20251003 20251006 20251007 20251008
20260101 20260102 20260216 20260217 20260218 20260219 20260220 20260223 20260406 20260501 20260504 20260505
20260619 20260925 20261001 20261002 20261005 20261006 20261007
20270101 20270205 20270208 20270209 20270210 20270211 20270212 20270405 20270503 20270504 20270505
20270609 20270915 20271001 20271004 20271005 20271006 20271007
""".split())


def latest_trade_date8(day: date | datetime | None = None) -> str:
    """最近一个交易日。周末和休市表里的工作日都往前推。"""
    if isinstance(day, datetime):
        cur = day.date()
    elif isinstance(day, date):
        cur = day
    else:
        cur = date.today()
    while cur.weekday() >= 5 or cur.strftime("%Y%m%d") in CN_MARKET_HOLIDAYS:
        cur -= timedelta(days=1)
    return cur.strftime("%Y%m%d")


class DataSyncBody(BaseModel):
    date: str = ""
    dates: list[str] = []


def _d8(v: Any) -> str:
    return re.sub(r"\D", "", str(v or ""))[:8]


def _parse_date8(v: str) -> date:
    if not re.fullmatch(r"\d{8}", d8 := _d8(v)):
        raise ValueError(f"日期要 YYYYMMDD：{v!r}")
    return datetime.strptime(d8, "%Y%m%d").date()


def _db_counts(ctx: Any, db: str, sql_since: str, sql_days: str, lo: str, hi: str, dashed: bool) -> Optional[tuple]:
    """返回 (最早日期 d8, {d8: n})；库不存在/表缺失 → None（该层不参与判定）。"""
    try:
        con = ctx.db_read(db)
    except (FileNotFoundError, PermissionError, OSError):
        return None
    try:
        since = con.execute(sql_since).fetchone()
        fmt = (lambda s: f"{s[:4]}-{s[4:6]}-{s[6:]}") if dashed else (lambda s: s)
        rows = con.execute(sql_days, (fmt(lo), fmt(hi))).fetchall()
        return _d8(since[0]) if since and since[0] else "", {_d8(r[0]): int(r[1]) for r in rows}
    except Exception:  # noqa: BLE001
        return None
    finally:
        con.close()


def _panic_days(ctx: Any) -> Optional[tuple]:
    try:
        doc = ctx.panel_json("panic_breadth")
    except (FileNotFoundError, PermissionError, ValueError, OSError):
        return None
    days = {_d8(r.get("date")): 1 for r in (doc.get("series") if isinstance(doc, dict) else None) or [] if isinstance(r, dict) and r.get("date")}
    return (min(days) if days else ""), days


def _layer_sources(ctx: Any, lo: str, hi: str) -> Dict[str, Optional[tuple]]:
    return {
        "kline": _db_counts(ctx, "track_pool.db", "SELECT MIN(trade_date) FROM kline",
                            "SELECT trade_date, COUNT(*) FROM kline WHERE trade_date BETWEEN ? AND ? GROUP BY trade_date", lo, hi, False),
        "amv": _db_counts(ctx, "amv_board.db", "SELECT MIN(date) FROM daily_total",
                          "SELECT date, COUNT(*) FROM daily_total WHERE date BETWEEN ? AND ? GROUP BY date", lo, hi, True),
        "panic": _panic_days(ctx),
        "news": _db_counts(ctx, "news.db", "SELECT MIN(trade_date) FROM news_raw WHERE trade_date <> ''",
                           "SELECT trade_date, COUNT(*) FROM news_raw WHERE trade_date BETWEEN ? AND ? GROUP BY trade_date", lo, hi, False),
    }


def _market_open(ctx: Any, day: date) -> bool:
    """优先用项目交易日时钟；它降级成「只看工作日」时，改用内置休市表。"""
    if day.weekday() >= 5:
        return False
    tc = getattr(ctx, "trade_clock", None)
    if tc is not None:
        try:
            opened = bool(tc.is_trading_day(day))
            if not (tc.degraded() or {}).get("active"):
                return opened
        except Exception:  # noqa: BLE001
            pass
    return day.strftime("%Y%m%d") not in CN_MARKET_HOLIDAYS


def _day_state(day: date, layers: Dict[str, Optional[bool]], now: datetime, is_open: bool = True) -> str:
    if not is_open:
        return "rest"
    if day > now.date():
        return "future"
    if day == now.date() and (now.hour, now.minute) < POSTCLOSE_HM:
        return "pending"
    expected = [v for v in layers.values() if v is not None]
    if not expected:
        return "none"
    return "complete" if all(expected) else ("missing" if not any(expected) else "partial")


def build_calendar(ctx: Any, month: str = "", now: Optional[datetime] = None) -> Dict[str, Any]:
    now = now or datetime.now()
    if not re.fullmatch(r"\d{4}-\d{2}", month or ""):
        month = now.strftime("%Y-%m")
    year, mon = int(month[:4]), int(month[5:])
    if not 1 <= mon <= 12:
        raise ValueError(f"月份要 YYYY-MM：{month!r}")
    last = calendar.monthrange(year, mon)[1]
    lo, hi = f"{year}{mon:02d}01", f"{year}{mon:02d}{last:02d}"
    sources = _layer_sources(ctx, lo, hi)
    kline_counts = [n for n in ((sources["kline"] or ("", {}))[1]).values() if n > 0]
    kline_min = max(1, int(statistics.median(kline_counts) * KLINE_MIN_RATIO)) if kline_counts else 1
    days = []
    for n in range(1, last + 1):
        day = date(year, mon, n)
        d8, counts, flags = day.strftime("%Y%m%d"), {}, {}
        for key, _label in LAYERS:
            src = sources[key]
            if src is None or not src[0] or d8 < src[0]:
                flags[key], counts[key] = None, 0
                continue
            counts[key] = src[1].get(d8, 0)
            flags[key] = counts[key] >= (kline_min if key == "kline" else 1)
        # 休市表只管「当天没数据」的情况：行情库里已有这天的数据，就按交易日算
        is_open = _market_open(ctx, day) or counts["kline"] >= kline_min
        days.append({"date": d8, "weekday": day.weekday(), "state": _day_state(day, flags, now, is_open), "layers": flags, "counts": counts})
    return {"ok": True, "month": month, "layers": [{"key": k, "label": v} for k, v in LAYERS], "days": days}


def recent_days(ctx: Any, n: int = RECENT_DAYS, now: Optional[datetime] = None) -> list:
    """最近 n 个已有结论的交易日（含未收盘的今天；休市/未到/无历史的不算），按时间正序。"""
    now = now or datetime.now()
    year, mon, out = now.year, now.month, []
    for _ in range(4):  # 最多回看 4 个月，足够跨过春节/国庆
        doc = build_calendar(ctx, f"{year}-{mon:02d}", now=now)
        out = [d for d in doc["days"] if d["state"] not in ("rest", "future", "none")] + out
        if len(out) >= n:
            break
        year, mon = (year - 1, 12) if mon == 1 else (year, mon - 1)
    return out[-n:]


def register_routes(router: APIRouter, ctx: Any, ops_run_mod: Any) -> None:
    @router.get("/ops/data_calendar")
    def data_calendar(month: str = Query(default="")) -> Dict[str, Any]:
        try:
            doc = build_calendar(ctx, month)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        doc["recent"] = recent_days(ctx)
        gen = ops_run_mod.data_generation()
        doc["sync"] = {**ops_run_mod.data_sync_progress(), "busy": bool(gen["busy"]), "refresh": gen["refresh"], "generation": gen["seq"]}
        return doc

    @router.post("/ops/data_sync")
    def data_sync(body: DataSyncBody) -> Dict[str, Any]:
        raw = body.dates or ([body.date] if body.date else [])
        if not raw or len(raw) > MAX_SYNC_DATES:
            raise HTTPException(status_code=400, detail=f"补数日期要 1~{MAX_SYNC_DATES} 个")
        try:
            days = sorted({_parse_date8(v) for v in raw})
            months: Dict[str, Dict[str, Any]] = {}
            states = {}
            for day in days:
                doc = months.setdefault(day.strftime("%Y-%m"), build_calendar(ctx, day.strftime("%Y-%m")))
                states[day.strftime("%Y%m%d")] = next(d["state"] for d in doc["days"] if d["date"] == day.strftime("%Y%m%d"))
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        if bad := {d: s for d, s in states.items() if s not in SYNCABLE}:
            raise HTTPException(status_code=409, detail="只有数据不完整的交易日才能补数：" + "，".join(f"{d}（{s}）" for d, s in bad.items()))
        try:
            res = ops_run_mod.run_data_sync(list(states))
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        except RuntimeError as exc:
            raise HTTPException(status_code=503, detail=f"补数不可用：{exc}")
        if not res.get("ok"):
            raise HTTPException(status_code=409, detail=f"已有补数任务在跑，稍后再试（{res.get('reason') or 'busy'}）")
        return {"ok": True, "dates": list(states), "started": True}

    @router.get("/ops/data_generation")
    def data_generation() -> Dict[str, Any]:
        return {"ok": True, **ops_run_mod.data_generation()}

    @router.post("/ops/refresh_all")
    def refresh_all() -> Dict[str, Any]:
        try:
            res = ops_run_mod.start_refresh_all()
        except RuntimeError as exc:
            raise HTTPException(status_code=503, detail=f"刷新不可用：{exc}")
        if not res.get("ok"):
            raise HTTPException(status_code=409, detail=f"补数或刷新还没跑完，稍后再试（{res.get('reason') or 'busy'}）")
        return {"ok": True, "started": True}
