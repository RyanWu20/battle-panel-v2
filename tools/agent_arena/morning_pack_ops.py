# -*- coding: utf-8 -*-
"""tools/agent_arena/morning_pack_ops.py · 早盘同会话双拍（09:25 盘前定标 + 09:31 开盘承接五维卡）数据组装。"""
from __future__ import annotations

import datetime as _dt
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from tools.agent_arena.panel_client import normalize_ts_code
from tools.agent_arena.pending_note_ops import collect_wake_focus_codes
from tools.agent_arena.storage import TZ_SH, read_json_safe, read_jsonl_safe

OVERNIGHT_GLOBAL_SPECS: tuple[tuple[str, str], ...] = (
    ("A_IXIC", "纳指"),
    ("A_SPX", "标普"),
    ("A_SOX", "费半"),
    ("A_HXC", "金龙"),
    ("CNY0", "A50"),
)
_HIGH_NEWS_GRADES: frozenset[str] = frozenset({"S", "A+", "A", "B", "1", "2", "HIGH", "重要", "核心", "重点"})


def _f(val: Any) -> float | None:
    if val in (None, ""):
        return None
    try:
        return float(val)
    except (TypeError, ValueError):
        return None


def _d8(raw: Any) -> str:
    return "".join(ch for ch in str(raw or "") if ch.isdigit())[:8]


def _fmt_wan(val: float | None) -> str:
    if val is None:
        return "-"
    av = abs(val)
    if av >= 1e8:
        return f"{val / 1e8:+.2f}亿" if val < 0 else f"{val / 1e8:.2f}亿"
    if av >= 1e4:
        return f"{val / 1e4:.0f}万"
    return f"{val:.0f}元"


def _fmt_signed_wan(val: float | None) -> str:
    if val is None:
        return "-"
    if abs(val) >= 1e8:
        return f"{val / 1e8:+.2f}亿"
    if abs(val) >= 1e4:
        return f"{val / 1e4:+.0f}万"
    return f"{val:+.0f}元"


def summarize_intraday_doc(intra_doc: dict[str, Any] | None, *, target_d8: str = "") -> dict[str, Any]:
    """从 /api/p/kline/intraday/{ts} 提取当日分时均价（VWAP）与首分钟（09:31）成交强度摘要。"""
    if not isinstance(intra_doc, dict):
        return {"date": None, "settled_open": None, "vwap": None, "last": None, "vs_vwap_pct": None, "above_vwap": None, "first_1m_amount": None, "first_1m_vol_lots": None, "bars_count": 0, "asof_slot": None}
    doc_d8 = _d8(intra_doc.get("date"))
    settled = intra_doc.get("settled_open") if isinstance(intra_doc.get("settled_open"), dict) else None
    same_day = (not target_d8) or (not doc_d8) or (doc_d8 == target_d8)
    raw_pts = (intra_doc.get("points") or []) if same_day and isinstance(intra_doc.get("points"), list) else []
    traded = [p for p in raw_pts if isinstance(p, dict) and (_f(p.get("volume")) or 0.0) > 0]
    vwap = last = vs_vwap = first_amt = first_lots = None
    above_vwap: bool | None = None
    asof_slot = None
    if traded:
        tail = traded[-1]
        vwap, last = _f(tail.get("avg")), _f(tail.get("close"))
        asof_slot = str(tail.get("t") or "") or None
        if last is not None and vwap and vwap > 0:
            vs_vwap = round((last / vwap - 1.0) * 100.0, 2)
            above_vwap = bool(last >= vwap)
        p0 = next((p for p in traded if str(p.get("t") or "") == "09:31"), None) or next((p for p in traded if "09:31" <= str(p.get("t") or "") <= "09:35"), None)
        if p0 is not None:
            first_amt = _f(p0.get("amount"))
            if (fv := _f(p0.get("volume"))) is not None and fv > 0:
                first_lots = round(fv / 100.0, 1)
    return {
        "date": doc_d8 or None, "pre_close": _f(intra_doc.get("pre_close")), "settled_open": settled,
        "vwap": round(vwap, 3) if vwap else None, "last": round(last, 3) if last else None,
        "vs_vwap_pct": vs_vwap, "above_vwap": above_vwap,
        "first_1m_amount": round(first_amt, 2) if first_amt else None, "first_1m_vol_lots": first_lots,
        "bars_count": len(traded), "asof_slot": asof_slot,
    }


def fetch_overnight_global_summary(panel: Any) -> dict[str, Any]:
    """拉取隔夜外盘一行速览（A_IXIC/A_SPX/A_SOX/A_HXC/CNY0），异常或休市优雅降级。"""
    get_opt = getattr(panel, "_get_optional", None)
    items: list[dict[str, Any]] = []
    parts: list[str] = []
    if callable(get_opt):
        for code, label in OVERNIGHT_GLOBAL_SPECS:
            try:
                doc = get_opt(f"/api/p/kline/quote5/{code}", use_cache=True)
            except Exception:  # noqa: BLE001
                doc = {}
            if not isinstance(doc, dict) or doc.get("_error") or doc.get("sim_sealed"):
                continue
            last, pct = _f(doc.get("last") if doc.get("last") is not None else doc.get("price")), _f(doc.get("change_pct"))
            if last is None and pct is None:
                continue
            items.append({"code": code, "name": label, "last": last, "change_pct": pct, "asof": doc.get("asof")})
            pct_s = f"{pct:+.2f}%" if pct is not None else "-"
            px_s = f"{last:.2f}" if last is not None else "-"
            parts.append(f"{label}({code}) {px_s}({pct_s})")
    line = " | ".join(parts) if parts else "隔夜外盘暂不可用（休市或通道降级，以 A 股实盘竞价为准）"
    return {"available": bool(parts), "items": items, "line": line}


def extract_seat_morning_plan(storage: Any, agent_id: str) -> dict[str, Any]:
    """提取本席位昨夜 latest_debrief.headline 与 journal.jsonl 最新一条 tomorrow_calls 预案。"""
    adir = storage.agent_dir(agent_id)
    deb = read_json_safe(adir / "latest_debrief.json", None)
    headline = ""
    if isinstance(deb, dict):
        headline = str(deb.get("headline") or "").strip()[:70]
        if not headline and deb.get("summary"):
            headline = str(deb["summary"]).splitlines()[0].strip()[:70]
    j_rows = read_jsonl_safe(adir / "journal.jsonl")
    last_j = j_rows[-1] if j_rows and isinstance(j_rows[-1], dict) else {}
    calls = [c for c in (last_j.get("tomorrow_calls") or []) if isinstance(c, dict)][:4]
    call_parts: list[str] = []
    for c in calls:
        sym = normalize_ts_code(str(c.get("symbol") or c.get("ts_code") or "")) or str(c.get("symbol") or "")
        act = str(c.get("planned_action") or "WATCH_ONLY")
        pb = str(c.get("playbook_id") or "")
        tc = c.get("trigger_cond") if isinstance(c.get("trigger_cond"), dict) else {}
        cond_s = ",".join(f"{k}={v}" for k, v in tc.items() if v not in (None, "")) or "-"
        inv = c.get("invalidation_price")
        pb_s = f"[{pb}]" if pb else ""
        call_parts.append(f"{sym}{pb_s} {act}(触发:{cond_s} / 证伪:{inv if inv is not None else '-'})")
    return {
        "headline": headline,
        "journal_date": str(last_j.get("trade_date") or ""),
        "tomorrow_calls": calls,
        "calls_line": " ; ".join(call_parts) if call_parts else "昨夜未留结构化 tomorrow_calls（按持仓风控与主线承接观察）",
    }


def fetch_morning_top_news(panel: Any, *, limit: int = 5) -> list[str]:
    """复用 /api/p/news/latest 提取隔夜至早间高优快讯 Top 5。"""
    fn = getattr(panel, "get_news_brief", None)
    if not callable(fn):
        return []
    try:
        doc = fn(limit=25)
    except Exception:  # noqa: BLE001
        return []
    items = [r for r in (((doc or {}).get("news") or {}).get("items") or []) if isinstance(r, dict)]
    if not items:
        return []
    hi, normal = [], []
    for r in reversed(items):
        g = str(r.get("grade") or "").strip().upper()
        (hi if g in _HIGH_NEWS_GRADES else normal).append(r)
    picked, seen = [], set()
    for r in hi + normal:
        title = " ".join(str(r.get("title") or "").split()).strip()
        if not title or title in seen:
            continue
        seen.add(title)
        tl = str(r.get("time_label") or "")[-8:].strip() or "--:--"
        g_raw = str(r.get("grade") or "").strip()
        g_tag = f"[{g_raw}]" if g_raw else ""
        codes = [str(c) for c in (r.get("codes") or [])[:2] if c]
        c_tag = f"({','.join(codes)})" if codes else ""
        picked.append(f"{tl[:5]} {g_tag}{title[:48]}{c_tag}")
        if len(picked) >= limit:
            break
    return picked


def _call_stock_brief_compat(panel: Any, ts: str, *, style_profile: str, now_dt: _dt.datetime | None) -> dict[str, Any]:
    fn = getattr(panel, "get_stock_brief", None)
    if not callable(fn):
        return {}
    try:
        return fn(ts, daily_limit=5, include_news=False, compact=True, sections=["quote", "intraday", "f10"], style_profile=style_profile, now_dt=now_dt)
    except TypeError:
        try:
            return fn(ts, daily_limit=5, include_news=False, style_profile=style_profile)
        except Exception:  # noqa: BLE001
            return {}
    except Exception:  # noqa: BLE001
        return {}


def build_opening_support_card(
    panel: Any, ts_code: str, *, now_dt: _dt.datetime | None = None,
    style_profile: str = "balanced", auction_item: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """构建单只标的开盘后（09:30–09:35+）真实承接五维卡。"""
    ts = normalize_ts_code(ts_code) or str(ts_code or "").strip().upper()
    cur_dt = now_dt or _dt.datetime.now(TZ_SH)
    today_d8 = cur_dt.strftime("%Y%m%d")
    br = _call_stock_brief_compat(panel, ts, style_profile=style_profile, now_dt=cur_dt)
    q = br.get("quote") if isinstance(br.get("quote"), dict) else {}
    st = q.get("stats") if isinstance(q.get("stats"), dict) else {}
    f10 = br.get("f10") if isinstance(br.get("f10"), dict) else {}
    intra = br.get("intraday") if isinstance(br.get("intraday"), dict) else {}
    if not intra and callable(getattr(panel, "_get_optional", None)):
        raw_intra = panel._get_optional(f"/api/p/kline/intraday/{ts}", use_cache=True)
        intra = summarize_intraday_doc(raw_intra, target_d8=today_d8)

    pre_c = _f(q.get("pre_close")) or _f((auction_item or {}).get("pre_close")) or _f(intra.get("pre_close"))
    settled_meta = intra.get("settled_open") if isinstance(intra.get("settled_open"), dict) else {}
    open_px = _f(q.get("open"))
    if (open_px is None or open_px <= 0) and settled_meta.get("is_settled"):
        open_px = _f(settled_meta.get("price"))
    if (open_px is None or open_px <= 0) and isinstance(auction_item, dict) and auction_item.get("is_settled_open"):
        open_px = _f(auction_item.get("open_price"))
    open_amt = _f(q.get("open_amount")) or _f(settled_meta.get("amount")) or (_f(auction_item.get("open_match_amount")) if isinstance(auction_item, dict) else None)
    open_pct = round((open_px / pre_c - 1.0) * 100.0, 2) if (open_px and open_px > 0 and pre_c and pre_c > 0) else None

    last = _f(q.get("last"))
    chg_pct = _f(q.get("change_pct"))
    if chg_pct is None and last is not None and pre_c and pre_c > 0:
        chg_pct = round((last / pre_c - 1.0) * 100.0, 2)
    vs_open = round((last / open_px - 1.0) * 100.0, 2) if (last is not None and open_px and open_px > 0) else None
    holds_open = bool(last >= open_px) if (last is not None and open_px and open_px > 0) else None

    vwap = _f(intra.get("vwap"))
    vs_vwap = round((last / vwap - 1.0) * 100.0, 2) if (last is not None and vwap and vwap > 0) else _f(intra.get("vs_vwap_pct"))
    above_vwap = bool(last >= vwap) if (last is not None and vwap and vwap > 0) else intra.get("above_vwap")

    outer, inner = _f(st.get("outer")), _f(st.get("inner"))
    outer_ratio = round(outer / (outer + inner), 4) if (outer is not None and inner is not None and (outer + inner) > 0) else None
    bids, asks = q.get("bids") or [], q.get("asks") or []
    return {
        "ts_code": ts, "pre_close": pre_c,
        "open_price": open_px, "open_pct": open_pct, "open_amount": open_amt,
        "last": last, "change_pct": chg_pct, "high": _f(q.get("high")), "low": _f(q.get("low")),
        "vs_open_pct": vs_open, "holds_open": holds_open,
        "vwap": vwap, "vs_vwap_pct": vs_vwap, "above_vwap": above_vwap,
        "first_1m_amount": _f(intra.get("first_1m_amount")), "vol_ratio": _f(st.get("vol_ratio")),
        "outer_ratio": outer_ratio, "bid1": bids[0] if bids else None, "ask1": asks[0] if asks else None,
        "main_net_today": _f(f10.get("main_net_today")), "main_ratio_today": _f(f10.get("main_ratio_today")),
        "quote_time": q.get("quote_time"), "fresh": q.get("fresh"), "sector": f10.get("sector"),
    }


def _fmt_level1(lv: Any) -> str:
    if isinstance(lv, dict):
        return f"{lv.get('price')}/{lv.get('vol', lv.get('volume', '-'))}"
    if isinstance(lv, (list, tuple)) and len(lv) >= 2:
        return f"{lv[0]}/{lv[1]}"
    return "-"


def format_opening_support_line(card: dict[str, Any]) -> str:
    ts = card.get("ts_code") or ""
    op, op_pct = card.get("open_price"), card.get("open_pct")
    last, chg, vs_op = card.get("last"), card.get("change_pct"), card.get("vs_open_pct")
    vwap, vs_vw, ab_vw = card.get("vwap"), card.get("vs_vwap_pct"), card.get("above_vwap")
    op_s = f"{op:.2f}({op_pct:+.2f}%)" if (op is not None and op_pct is not None) else (f"{op}" if op is not None else "未定格")
    px_s = f"{last:.2f}({chg:+.2f}%)" if (last is not None and chg is not None) else (f"{last}" if last is not None else "-")
    vs_op_s = f"{vs_op:+.2f}%({'守开盘' if card.get('holds_open') else '破开盘'})" if vs_op is not None else "-"
    vw_s = f"{vwap:.2f}({'水上' if ab_vw else '水下'}{vs_vw:+.2f}%)" if (vwap is not None and vs_vw is not None) else (f"{vwap:.2f}" if vwap is not None else "-")
    or_v = card.get("outer_ratio")
    or_s = f"{or_v * 100:.0f}%" if isinstance(or_v, (int, float)) else "-"
    vr_s = f"{card['vol_ratio']:.2f}x" if isinstance(card.get("vol_ratio"), (int, float)) else "-"
    mn, mr = card.get("main_net_today"), card.get("main_ratio_today")
    mf_s = f"{_fmt_signed_wan(mn)}({mr:+.2f}%)" if (mn is not None and mr is not None) else _fmt_signed_wan(mn)
    return (
        f"  - {ts}: ①真开={op_s}/竞额{_fmt_wan(card.get('open_amount'))} | "
        f"②现价={px_s} 较开盘={vs_op_s} 高/低={card.get('high')}/{card.get('low')} | "
        f"③VWAP={vw_s} | ④首分额={_fmt_wan(card.get('first_1m_amount'))} 量比={vr_s} 外盘比={or_s} 买1/卖1={_fmt_level1(card.get('bid1'))}/{_fmt_level1(card.get('ask1'))} | "
        f"⑤主力净流={mf_s}"
    )


def format_auction_settled_line(it: dict[str, Any]) -> str:
    ts = it.get("ts_code") or ""
    st = str(it.get("open_price_status") or it.get("stage") or "")
    v_px, v_asof = it.get("last_virtual_price"), str(it.get("last_virtual_asof") or "")[-8:]
    v_tag = f"末虚={v_px}@{v_asof}" if v_px is not None else "无试撮"
    if it.get("is_settled_open") and it.get("open_price") is not None:
        op, pct = float(it["open_price"]), it.get("open_open_pct")
        pct_s = f"{float(pct):+.2f}%" if isinstance(pct, (int, float)) else "-"
        lots = it.get("open_match_lots")
        amt = _fmt_wan(_f(it.get("open_match_amount")))
        to_s = f"{it['turnover_float_pct']}%" if it.get("turnover_float_pct") is not None else "-"
        rush = it.get("tail_rush_pct")
        rush_s = f"{float(rush):+.2f}%({v_tag})" if isinstance(rush, (int, float)) else v_tag
        return f"  - {ts}: [已定格·{st}] 真开盘={op:.2f}({pct_s}) 竞价量额={lots if lots is not None else '-'}手/{amt} 换手={to_s} 末秒抢筹={rush_s}"
    lbl = {"OPEN_MATCH_PENDING": "撮合回包在途·禁拿虚拟价顶替", "AUCTION_NO_MATCH": "竞价零成交·待09:30首笔定价", "SUSPENDED_OR_NO_QUOTE": "停牌或无行情"}.get(st, st or "未定格")
    return f"  - {ts}: [{lbl}] 真开盘=None（{v_tag}，昨收={it.get('pre_close') or '-'}）"


def fetch_realtime_breadth_line(panel: Any, *, style_profile: str = "balanced", now_dt: _dt.datetime | None = None) -> str:
    b5 = _call_stock_brief_compat(panel, "880005.SH", style_profile=style_profile, now_dt=now_dt)
    b6 = _call_stock_brief_compat(panel, "880006.SH", style_profile=style_profile, now_dt=now_dt)
    d5 = (b5.get("breadth") or (b5.get("quote") or {}).get("breadth") or {}) if isinstance(b5, dict) else {}
    d6 = (b6.get("breadth") or (b6.get("quote") or {}).get("breadth") or {}) if isinstance(b6, dict) else {}
    if d5.get("up") is None and d6.get("limit_up") is None:
        return ""
    return f"实时宽度(880005/880006): 涨={d5.get('up', '-')} 跌={d5.get('down', '-')} 平={d5.get('flat', '-')} | 涨停={d6.get('limit_up', '-')} 跌停={d6.get('limit_down', '-')}"


def build_morning_wake_context(
    storage: Any, panel: Any, *, seat: dict[str, Any], rule_ids: list[str],
    positions: list[dict[str, Any]], now_dt: _dt.datetime, cli_base: str = "",
    shared_cache: dict[str, Any] | None = None,
) -> dict[str, Any] | None:
    """按命中的早盘脉冲（pulse_0925 / pulse_0931 / 合包）构建内联行与快决指令。"""
    has_925, has_931 = "pulse_0925" in rule_ids, "pulse_0931" in rule_ids
    if not (has_925 or has_931):
        return None
    cache = shared_cache if isinstance(shared_cache, dict) else {}
    aid, style = str(seat.get("agent_id") or ""), str(seat.get("style_profile") or "balanced")
    focus_codes = collect_wake_focus_codes(storage, aid, positions)
    extra_lines: list[str] = []
    inline_pushed: dict[str, list[str]] = {}

    if has_925:
        if "overnight" not in cache:
            cache["overnight"] = fetch_overnight_global_summary(panel)
        if "top_news" not in cache:
            cache["top_news"] = fetch_morning_top_news(panel, limit=5)
        plan = extract_seat_morning_plan(storage, aid)
        extra_lines.append(f"- 隔夜外盘: {cache['overnight']['line']}")
        if plan["headline"]:
            extra_lines.append(f"- 昨夜复盘摘要: {plan['headline']}")
        extra_lines.append(f"- 昨夜预案(tomorrow_calls): {plan['calls_line']}")
        if cache["top_news"]:
            extra_lines.append("- 早间高优快讯Top5: " + " ； ".join(cache["top_news"]))

    auc_cache: dict[str, dict[str, Any]] = cache.setdefault("auction_items", {})
    if focus_codes and callable(getattr(panel, "get_auction_snapshot", None)) and has_925:
        pool_codes = list(dict.fromkeys([*focus_codes, *(cache.get("all_focus_codes") or [])]))
        missing_auc = [c for c in pool_codes if c not in auc_cache]
        if missing_auc:
            try:
                auc_res = panel.get_auction_snapshot(missing_auc, now_dt=now_dt)
                for it in (auc_res.get("items") or []):
                    if isinstance(it, dict) and it.get("ts_code"):
                        auc_cache[str(it["ts_code"])] = it
            except Exception:  # noqa: BLE001
                pass
    auc_by_code = auc_cache

    if has_925 and not has_931:
        if focus_codes:
            extra_lines.append("- 焦点股 09:25 真实开盘定格表（严禁把 09:24:59 前虚拟价当定格价）:")
            for fc in focus_codes:
                if fc in auc_by_code:
                    extra_lines.append(format_auction_settled_line(auc_by_code[fc]))
                    inline_pushed[fc] = ["quote", "auction"]
                else:
                    extra_lines.append(f"  - {fc}: 暂无竞价定格快照")
        directive = (
            "- [早盘第一拍·盘前定标协议] 上方已内联隔夜外盘、昨夜预案、早间快讯与 09:25 真实开盘定格表（免调 resume）。"
            "本拍在 09:25–09:30 静默期消化启动延迟并锁定开盘盯防标的；除确需盘前撤单或预埋限价单（allow_stale_limit=True）外，"
            "【本拍默认免调 record_pass】，输出 ≤60 字盘前观察结论即收束回合，静候 09:31:15 第二拍推送真实承接包后再拍板。"
        )
        return {"mode": "beat1_0925", "lines": extra_lines, "inline_pushed": inline_pushed, "directive": directive, "suppress_focus_quotes": bool(focus_codes)}

    if "rt_breadth" not in cache:
        cache["rt_breadth"] = fetch_realtime_breadth_line(panel, style_profile=style, now_dt=now_dt)
    if cache["rt_breadth"]:
        extra_lines.append(f"- {cache['rt_breadth']}")
    if focus_codes:
        head_tag = "焦点股开盘承接五维卡（首拍晚到已自动合包）" if has_925 else "焦点股 09:31 开盘承接五维卡"
        extra_lines.append(f"- {head_tag}:")
        card_cache: dict[str, dict[str, Any]] = cache.setdefault("support_cards", {})
        missing_fc = [fc for fc in focus_codes if fc not in card_cache]
        if len(missing_fc) > 1:
            with ThreadPoolExecutor(max_workers=min(4, len(missing_fc))) as pool:
                cfuts = {fc: pool.submit(build_opening_support_card, panel, fc, now_dt=now_dt, style_profile=style, auction_item=auc_by_code.get(fc)) for fc in missing_fc}
                for fc, fut in cfuts.items():
                    card_cache[fc] = fut.result()
        elif len(missing_fc) == 1:
            fc0 = missing_fc[0]
            card_cache[fc0] = build_opening_support_card(panel, fc0, now_dt=now_dt, style_profile=style, auction_item=auc_by_code.get(fc0))
        for fc in focus_codes:
            card = card_cache[fc]
            extra_lines.append(format_opening_support_line(card))
            inline_pushed[fc] = ["quote", "intraday", *(["flow"] if card.get("main_net_today") is not None else [])]
    wait_cmd = f"`{cli_base} wait --target-time 09:33:15 --watch-codes {','.join(focus_codes[:3]) or '<代码>'}`" if cli_base else "`arena_client.py wait --target-time 09:33:15`"
    directive = (
        f"- [早盘第二拍·开盘承接拍板协议] 上方已内联开盘后实时宽度、主线与焦点股「开盘承接五维卡」（真开盘价/较开盘偏离/VWAP均线/首分钟量比与外盘比/实时主力净流，免调 resume）。"
        f"请直接基于真实承接执行 place_order / manage_cond_order / record_pass；若恰处突破或破位临界需多看 1~2 分钟承接，"
        f"可调 1 次 {wait_cmd} 零上下文静默等待后在本回合完成最终拍板。本轮最终文字回复严控 ≤ 60 字。"
    )
    return {
        "mode": "coalesced_0925_0931" if has_925 else "beat2_0931",
        "lines": extra_lines, "inline_pushed": inline_pushed, "directive": directive,
        "suppress_focus_quotes": bool(focus_codes),
    }
