# -*- coding: utf-8 -*-
"""fupan_v3/calendar_events.py · 0ms 八类 A 股日历与节前流动性效应探针（取代旧版仅认周五探针）。"""
from __future__ import annotations

import calendar
import datetime as dt
from typing import Any, Dict, List, Optional, Sequence, Tuple

from .config import _norm_date8

# 2025-2027 A 股法定长假休市首日与名称（用于节前 T-2 计息 / T-1 提现卖股 / 最后交易日精确倒推）
_KNOWN_HOLIDAY_SPANS: Tuple[Tuple[str, str, str], ...] = (
    ("2025-01-01", "2025-01-01", "元旦"),
    ("2025-01-28", "2025-02-04", "春节"),
    ("2025-04-04", "2025-04-06", "清明"),
    ("2025-05-01", "2025-05-05", "五一"),
    ("2025-05-31", "2025-06-02", "端午"),
    ("2025-10-01", "2025-10-08", "国庆中秋"),
    ("2026-01-01", "2026-01-03", "元旦"),
    ("2026-02-15", "2026-02-23", "春节"),
    ("2026-04-04", "2026-04-06", "清明"),
    ("2026-05-01", "2026-05-05", "五一"),
    ("2026-06-19", "2026-06-21", "端午"),
    ("2026-09-25", "2026-09-27", "中秋"),
    ("2026-10-01", "2026-10-07", "国庆"),
    ("2027-01-01", "2027-01-03", "元旦"),
    ("2027-02-05", "2027-02-13", "春节"),
    ("2027-04-03", "2027-04-05", "清明"),
    ("2027-05-01", "2027-05-05", "五一"),
    ("2027-06-09", "2027-06-11", "端午"),
    ("2027-09-15", "2027-09-17", "中秋"),
    ("2027-10-01", "2027-10-07", "国庆"),
)


def _build_closed_holiday_map() -> Dict[dt.date, Tuple[str, int]]:
    out: Dict[dt.date, Tuple[str, int]] = {}
    for s_iso, e_iso, nm in _KNOWN_HOLIDAY_SPANS:
        s_dt = dt.date.fromisoformat(s_iso)
        e_dt = dt.date.fromisoformat(e_iso)
        eff_s, eff_e = s_dt, e_dt
        while (eff_s - dt.timedelta(days=1)).weekday() >= 5:
            eff_s -= dt.timedelta(days=1)
        while (eff_e + dt.timedelta(days=1)).weekday() >= 5:
            eff_e += dt.timedelta(days=1)
        span_days = (eff_e - eff_s).days + 1
        cur = s_dt
        while cur <= e_dt:
            out[cur] = (nm, span_days)
            cur += dt.timedelta(days=1)
    return out


_HOLIDAY_MAP = _build_closed_holiday_map()


def _is_expected_open_day(d: dt.date, holiday_map: Dict[dt.date, Tuple[str, int]]) -> bool:
    if d.weekday() >= 5 or d in holiday_map:
        return False
    if (d.month == 1 and d.day == 1) or (d.month == 5 and 1 <= d.day <= 3) or (d.month == 10 and 1 <= d.day <= 7):
        return False
    return True


def _next_open_days(cur: dt.date, count: int = 4, trading_dates_asc: Optional[Sequence[str]] = None) -> List[dt.date]:
    out: List[dt.date] = []
    if trading_dates_asc:
        cur8 = cur.strftime("%Y%m%d")
        for x in trading_dates_asc:
            s = str(x).replace("-", "")
            if len(s) == 8 and s > cur8:
                out.append(dt.datetime.strptime(s, "%Y%m%d").date())
                if len(out) >= count:
                    return out
    probe = out[-1] if out else cur
    while len(out) < count:
        probe += dt.timedelta(days=1)
        if _is_expected_open_day(probe, _HOLIDAY_MAP):
            out.append(probe)
    return out


def _holiday_between(d0: dt.date, d1: dt.date) -> Tuple[Optional[str], int]:
    closed_days = (d1 - d0).days - 1
    if closed_days <= 0:
        return None, 0
    cur = d0 + dt.timedelta(days=1)
    while cur < d1:
        if cur in _HOLIDAY_MAP:
            nm, span = _HOLIDAY_MAP[cur]
            return nm, max(closed_days, span)
        if cur.month == 1 and cur.day == 1:
            return "元旦", closed_days
        if cur.month == 5 and 1 <= cur.day <= 3:
            return "五一", closed_days
        if cur.month == 10 and 1 <= cur.day <= 7:
            return "国庆", closed_days
        cur += dt.timedelta(days=1)
    if closed_days >= 3:
        return "小长假", closed_days
    return None, closed_days


def _nth_weekday_of_month(year: int, month: int, weekday: int, nth: int) -> dt.date:
    first = dt.date(year, month, 1)
    offset = (weekday - first.weekday()) % 7
    return first + dt.timedelta(days=offset + 7 * (nth - 1))


def probe_calendar_events(
    d8: str,
    trading_dates_asc: Optional[Sequence[str]] = None,
) -> Dict[str, Any]:
    """0ms 探测目标交易日命中的八类 A 股日历与流动性机制窗口。"""
    c8 = _norm_date8(d8)
    d = dt.datetime.strptime(c8, "%Y%m%d").date()
    nxt = _next_open_days(d, count=4, trading_dates_asc=trading_dates_asc)
    d_next1, d_next2 = nxt[0], nxt[1]

    events: List[Dict[str, Any]] = []

    def _add(code: str, title: str, detail: str, *, severity: str = "info", passive_rebal: bool = False) -> None:
        events.append({
            "code": code,
            "title": title,
            "detail": detail,
            "severity": severity,
            "is_passive_rebalance": passive_rebal,
        })

    hol_after_today, span0 = _holiday_between(d, d_next1)
    hol_after_next1, span1 = _holiday_between(d_next1, d_next2)

    if hol_after_next1:
        _add(
            "HOLIDAY_T1_CASH_OUT",
            f"{hol_after_next1}节前T-1最后提现卖股日",
            f"距{hol_after_next1}休市（共休{span1}天）仅剩明日1个交易日，今日为节前最后可取现卖股窗口，午后中小微盘易现结账抽血；同时今日操作1天期逆回购（GC001）可跨节享长假计息",
            severity="high",
        )
    elif hol_after_today:
        _add(
            "HOLIDAY_LAST_DAY",
            f"{hol_after_today}节前最后交易日",
            f"明日进入{hol_after_today}休市（共休{span0}天），节前取现抛压已于昨日出清，今日盘面博弈节后先手筹码与权重护盘",
            severity="warn",
        )
    else:
        hol_after_next2, span2 = _holiday_between(d_next2, nxt[2])
        if hol_after_next2 and span2 >= 4:
            _add(
                "HOLIDAY_T2_CARRY",
                f"{hol_after_next2}长假T-2资金预热窗",
                f"距{hol_after_next2}长假（休{span2}天）剩2个交易日，留意明日T-1提现卖压与跨节逆回购利率脉冲",
                severity="info",
            )

    cross_month_1 = d_next1.month != d.month
    cross_month_2 = (not cross_month_1) and (d_next2.month != d.month)
    if cross_month_1 or cross_month_2:
        tag_pos = "收官日" if cross_month_1 else "倒数第2交易日"
        if d.month == 12:
            _add(
                "YEAR_END_NAV",
                f"年末机构护净值窗（全年{tag_pos}）",
                "公募/险资全年净值排名最后冲刺，资金倾向拉抬上证50/沪深300核心重仓权重并清理边缘亏损小票",
                severity="high",
            )
        elif d.month in (3, 6, 9):
            q_cn = "半年末" if d.month == 6 else f"Q{d.month // 3}季末"
            _add(
                "QUARTER_END_NAV",
                f"{q_cn}机构结账与护净值窗（{tag_pos}）",
                f"{q_cn}银证流动性考核叠加机构重仓股护市值，防范高低切换与隔夜回购利率翘尾",
                severity="warn",
            )
        else:
            _add(
                "MONTH_END_LIQ",
                f"{d.month}月末资金面收敛窗（{tag_pos}）",
                "月末最后两日场内短端资金偏紧，纯情绪高标接力溢价通常收敛",
                severity="info",
            )

    fri3 = _nth_weekday_of_month(d.year, d.month, calendar.FRIDAY, 3)
    if d == fri3:
        _add(
            "IF_DELIVERY",
            f"{d.month}月股指期货交割日（第3周五）",
            "IF/IH/IC/IM当月合约今日交割，尾盘基差收敛易放大权重分时波动，勿将被动平仓误读为趋势破位",
            severity="warn",
            passive_rebal=True,
        )

    wed4 = _nth_weekday_of_month(d.year, d.month, calendar.WEDNESDAY, 4)
    if d == wed4:
        _add(
            "ETF_OPTION_EXPIRY",
            f"{d.month}月ETF期权到期行权日（第4周三）",
            "50ETF/300ETF/500ETF/科创50ETF期权当月合约到期，留意最大痛点附近Gamma对冲压制宽基振幅",
            severity="info",
            passive_rebal=True,
        )

    fri2 = _nth_weekday_of_month(d.year, d.month, calendar.FRIDAY, 2)
    if d.month in (3, 6, 9, 12) and d == fri2:
        _add(
            "CSI_REBALANCE",
            f"{d.month}月第2周五（宽基指数样本调整生效窗）",
            "沪深300/中证500/上证50等样本股定期调仓生效前最后一个交易日，尾盘集合竞价被动基金集中换仓易致脉冲放量",
            severity="warn",
            passive_rebal=True,
        )
    if d.month in (2, 5, 8, 11) and cross_month_1:
        _add(
            "MSCI_REBALANCE",
            f"{d.month}月末MSCI季度调仓尾盘生效窗",
            "外资被动指数基金常在14:57收盘集合竞价集中调仓，严禁将尾盘3分钟脉冲放量误判为主动抢筹",
            severity="warn",
            passive_rebal=True,
        )

    md_num = d.month * 100 + d.day
    if 115 <= md_num <= 131:
        _add(
            "EARNINGS_MINEFIELD",
            "年报业绩预告法定强制披露雷区（1月中下旬）",
            "1月31日为年报预亏/扭亏/大幅变动强制预告死线，越临近月底垃圾微盘股与商誉减值暴雷密度越高",
            severity="high",
        )
    elif 415 <= md_num <= 430:
        _add(
            "EARNINGS_MINEFIELD",
            "年报尾声与一季报密集披露雷区（4月下半月）",
            "绩差公司扎堆4月下旬披露年报及ST戴帽风险集中释放，严控无业绩支撑纯题材仓位",
            severity="high",
        )
    elif 710 <= md_num <= 715 or 1012 <= md_num <= 1031:
        lbl = "中报业绩预告窗口（7月中旬）" if d.month == 7 else "三季报密集披露窗口（10月中下旬）"
        _add(
            "EARNINGS_MINEFIELD",
            lbl,
            "财报验证期机构对业绩低于预期的高位成长股容忍度极低，防范闪崩杀估值",
            severity="warn",
        )

    passive_reasons = [e["title"] for e in events if e["is_passive_rebalance"]]
    summary_line = " ｜ ".join(f"【{e['title']}】{e['detail']}" for e in events) if events else ""
    return {
        "date": c8,
        "events": events,
        "has_passive_rebalance": bool(passive_reasons),
        "passive_reason": "、".join(passive_reasons),
        "has_holiday_cashout": any(e["code"] in ("HOLIDAY_T1_CASH_OUT", "HOLIDAY_LAST_DAY") for e in events),
        "summary_line": summary_line,
    }


def is_rebalance_calendar_day(d8: str, trading_dates_asc: Optional[Sequence[str]] = None) -> Tuple[bool, str]:
    """向下兼容原 _is_rebalance_calendar_day(d8) 签名。"""
    res = probe_calendar_events(d8, trading_dates_asc=trading_dates_asc)
    return res["has_passive_rebalance"], res["passive_reason"]
