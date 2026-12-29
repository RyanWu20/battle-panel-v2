# -*- coding: utf-8 -*-
"""tools/agent_arena/tests/test_morning_wake_and_auction.py · 早盘同会话双拍接力、三级开盘价确权与零上下文短等专项单测。"""
from __future__ import annotations

import datetime as _dt
import io
import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Any

import pytest

from app.plugins.quotes_tdx import f10 as tdx_f10
from app.plugins.sim._helpers import build_open_0930_bar
from tools.agent_arena.auction_ops import build_auction_snapshot
from tools.agent_arena.auth import AuthManager
from tools.agent_arena.panel_client import PanelClient, normalize_ts_code
from tools.agent_arena.service import ArenaService
from tools.agent_arena.storage import ArenaStorage, TZ_SH, atomic_write_json
from tools.agent_arena.validators import ToolTraceRecorder, check_evidence_fingerprint
from tools.agent_arena.wake_context_pack import build_tiered_wake_packet
from tools.agent_arena.wake_loop import run_once


def _load_cli_mod():
    import importlib.util

    script = Path(__file__).resolve().parents[3] / "examples" / "agent_skills" / "agent-arena" / "scripts" / "arena_client.py"
    spec = importlib.util.spec_from_file_location("arena_client_morning_test", script)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class _MockAuctionPanel:
    """可控路由 Mock Panel，用于测试三级开盘价确权、微轮询、早盘双拍与开盘承接五维卡。"""

    def __init__(self) -> None:
        self.routes: dict[str, Any] = {}
        self.calls: list[tuple[str, dict[str, Any] | None, bool]] = []
        self.clear_count = 0
        self._client = self

    def clear_cache(self) -> None:
        self.clear_count += 1

    def request(self, method: str, path: str, params: dict[str, Any] | None = None, headers: dict[str, str] | None = None, timeout: float = 6.0) -> Any:
        _ = (method, headers, timeout)
        doc = self._get_optional(path, params=params, use_cache=False)

        class _Resp:
            status_code = 200

            @staticmethod
            def json() -> Any:
                return doc

        return _Resp()

    def _get_optional(self, path: str, *, params: dict[str, Any] | None = None, use_cache: bool = True, sim_session: str | None = None, cache_tag: str = "") -> dict[str, Any]:
        _ = (sim_session, cache_tag)
        self.calls.append((path, params, use_cache))
        handler = self.routes.get(path)
        if callable(handler):
            return handler(params=params, use_cache=use_cache)
        return dict(handler) if isinstance(handler, dict) else {}

    def get_auction_snapshot(self, ts_codes: list[str], *, date: str = "", sim_session: str | None = None, sim_date: str = "", sim_time: str = "", now_dt: _dt.datetime | None = None, sleep_fn: Any = None) -> dict[str, Any]:
        return build_auction_snapshot(
            self, ts_codes, normalize_code_fn=normalize_ts_code, date=date,
            sim_session=sim_session, sim_date=sim_date, sim_time=sim_time, now_dt=now_dt, sleep_fn=sleep_fn,
        )

    def get_market_overview(self, **_: Any) -> dict[str, Any]:
        return self.routes.get("__market__", {
            "ok": True,
            "latest": {
                "trade_date": "20261229",
                "amv_regime": "多",
                "emotion_score": 64.5,
                "emotion_stage": "回暖",
                "panic_state": "NORMAL",
                "breadth": {"advance": 3420, "decline": 1580, "asof": "2026-12-29 09:31:10"},
            },
        })

    def get_sector_leaders(self, **_: Any) -> dict[str, Any]:
        return self.routes.get("__sectors__", {
            "ok": True,
            "mainline_top": [{"code": "880491", "name": "通信设备", "grade": "A", "pct": 3.25, "leaders": [{"name": "中际旭创", "pct": 5.8}]}],
        })

    def get_news_brief(self, **_: Any) -> dict[str, Any]:
        return {
            "ok": True,
            "news": {
                "items": [
                    {"time_label": "2026-12-29 07:50", "grade": "C", "title": "普通行业动态"},
                    {"time_label": "2026-12-29 08:20", "grade": "A", "title": "算力光模块明年资本开支指引上调", "codes": ["300308.SZ"]},
                ]
            },
        }

    def get_universe_detail(self, sim_uid: str, **_: Any) -> dict[str, Any]:
        return {
            "universe": {"uid": sim_uid, "cash": 420000.0, "realized_pnl": 1200.0, "pending_orders": [], "cond_orders": []},
            "summary": {"equity": 500000.0},
            "positions_list": [
                {"ts_code": "300308.SZ", "name": "中际旭创", "qty": 200, "available_qty": 200, "t1_locked_qty": 0, "avg_cost": 365.0, "last_price": 380.0, "pnl_pct": 4.11, "stop_loss_1r": 352.0}
            ],
        }

    def get_stock_brief(self, ts_code: str, **kwargs: Any) -> dict[str, Any]:
        fn = self.routes.get(f"__brief__:{ts_code}")
        if callable(fn):
            return fn(**kwargs)
        if isinstance(fn, dict):
            return dict(fn)
        return {"ok": True, "ts_code": ts_code, "quote": {"ts_code": ts_code, "last": 10.0, "pre_close": 10.0, "fresh": True}, "latest": {"last": 10.0}}


def _seed_online_seat(storage: ArenaStorage, aid: str = "xiatian") -> dict[str, Any]:
    auth = AuthManager(storage)
    seat, _ = auth.create_seat(aid, "夏天猫猫", style_profile="balanced")
    seat = storage.mutate_seat(aid, lambda s: s.update({
        "status": "ONLINE",
        "session_epoch": 5,
        "ap_date": "20261229",
        "ap_used_today": 0,
        "wake_transport": "bound_session",
        "bound_session": {"host": "alma", "session_id": f"sess_{aid}", "state": "BOUND", "epoch": 5},
    }))
    adir = storage.agent_dir(aid)
    atomic_write_json(adir / "latest_debrief.json", {"headline": "主线聚焦光模块，严守开盘承接不追虚高", "focus_stocks": ["300308.SZ", "688037.SH"]})
    (adir / "journal.jsonl").write_text(
        json.dumps({
            "trade_date": "2026-12-28",
            "note": "盯 300308 与 688037 竞价定格后首分钟均线承接",
            "tomorrow_calls": [
                {"target_trade_date": "2026-12-29", "symbol": "688037.SH", "playbook_id": "EXPLORE", "planned_action": "BUY", "trigger_cond": {"price_gte": 276.0, "min_vol_ratio": 1.5}, "invalidation_price": 268.0}
            ],
        }, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    return seat


def test_virtual_price_blocked_after_0925_and_three_tier_settled_open() -> None:
    panel = _MockAuctionPanel()
    panel.routes["/api/p/kline/bars/300308.SZ"] = {"bars": [{"date": "20261228", "close": 370.0, "volume": 50000}]}
    panel.routes["/api/f10_brief/300308.SZ"] = {"free_float_shares": 100_000_000}
    virt_pts = [{"t": "09:24:50", "price": 371.0, "matched": 2100}, {"t": "09:24:57", "price": 372.22, "matched": 2356, "unmatched": 120, "un_dir": 1}]

    # 1) 09:24:57 (<09:25:00): CALL_AUCTION -> auction_price 等于虚拟价，但 open_price=None, is_settled_open=False
    panel.routes["/api/p/kline/quote5/300308.SZ"] = {"last": 372.22, "pre_close": 370.0, "open": 0.0, "quote_time": "09:24:57", "asof": "2026-12-29"}
    panel.routes["/api/p/kline/intraday/300308.SZ"] = {"date": "20261229", "pre_close": 370.0, "auction": virt_pts, "settled_open": {"is_settled": False}, "points": []}
    r_pre = panel.get_auction_snapshot(["300308.SZ"], now_dt=_dt.datetime(2026, 12, 29, 9, 24, 57, tzinfo=TZ_SH))
    it_pre = r_pre["items"][0]
    assert it_pre["stage"] == "CALL_AUCTION" and it_pre["open_price_status"] == "UNSETTLED_VIRTUAL"
    assert it_pre["is_settled_open"] is False and it_pre["open_price"] is None
    assert it_pre["last_virtual_price"] == 372.22 and it_pre["auction_price"] == 372.22

    # 2) >=09:25:15 未定格（仅存 09:24:57 虚拟点 + 盘口挂单）：严禁将 372.22 冒充 open_price 或 auction_price
    panel.routes["/api/p/kline/quote5/300308.SZ"] = {
        "last": 370.0, "pre_close": 370.0, "open": 0.0, "open_amount": 0.0,
        "quote_time": "09:25:15", "asof": "2026-12-29", "bids": [{"price": 371.0, "vol": 10}], "asks": [{"price": 373.0, "vol": 10}],
        "stats": {"total_vol": 0},
    }
    r_un = panel.get_auction_snapshot(["300308.SZ"], now_dt=_dt.datetime(2026, 12, 29, 9, 25, 15, tzinfo=TZ_SH))
    it_un = r_un["items"][0]
    assert it_un["stage"] == "AUCTION_NO_MATCH" and it_un["open_price_status"] == "AUCTION_NO_MATCH"
    assert it_un["is_settled_open"] is False
    assert it_un["open_price"] is None and it_un["auction_price"] is None
    assert it_un["last_virtual_price"] == 372.22 and it_un["last_virtual_asof"] == "2026-12-29 09:24:57"

    # 3) Tier 1 (opening_match_today + quote5.open_amount 精确成交额交叉修正 + tail_rush_pct 末秒抢筹)
    panel.routes["/api/p/kline/quote5/300308.SZ"] = {
        "last": 376.40, "pre_close": 370.0, "open": 376.40, "open_amount": 107502100.0,
        "quote_time": "09:25:04", "asof": "2026-12-29", "stats": {"total_vol": 2856},
    }
    panel.routes["/api/p/kline/intraday/300308.SZ"] = {
        "date": "20261229", "pre_close": 370.0, "auction": virt_pts,
        "settled_open": {"is_settled": True, "status": "SETTLED_BY_AUCTION", "price": 376.40, "volume_lots": 2856.0, "amount": 107499840.0, "time": "09:25:00", "source": "eltdx:opening_match"},
        "points": [],
    }
    r_t1 = panel.get_auction_snapshot(["300308.SZ"], now_dt=_dt.datetime(2026, 12, 29, 9, 25, 6, tzinfo=TZ_SH))
    it_t1 = r_t1["items"][0]
    assert it_t1["is_settled_open"] is True and it_t1["stage"] == "AUCTION_SETTLED" and it_t1["open_price_status"] == "SETTLED_BY_AUCTION"
    assert it_t1["open_price"] == 376.40 and it_t1["auction_price"] == 376.40
    assert it_t1["open_match_lots"] == 2856.0 and it_t1["open_match_amount"] == 107502100.0
    assert it_t1["tail_rush_pct"] == 1.12

    # 4) Tier 2 (竞价零成交，09:30:08 连续竞价首笔成交定开盘价 -> SETTLED_FIRST_CONTINUOUS_TRADE)
    panel.routes["/api/p/kline/intraday/300308.SZ"] = {"date": "20261229", "pre_close": 370.0, "auction": [], "settled_open": {"is_settled": False}, "points": []}
    panel.routes["/api/p/kline/quote5/300308.SZ"] = {
        "last": 371.50, "pre_close": 370.0, "open": 371.50, "open_amount": 0.0,
        "quote_time": "09:30:08", "asof": "2026-12-29", "stats": {"total_vol": 15},
    }
    r_t2 = panel.get_auction_snapshot(["300308.SZ"], now_dt=_dt.datetime(2026, 12, 29, 9, 30, 10, tzinfo=TZ_SH))
    it_t2 = r_t2["items"][0]
    assert it_t2["is_settled_open"] is True and it_t2["open_price_status"] == "SETTLED_FIRST_CONTINUOUS_TRADE"
    assert it_t2["open_price"] == 371.50

    # 5) Tier 3 (1m bar volume > 0 兜底 -> SETTLED_FROM_BAR)
    panel.routes["/api/p/kline/quote5/300308.SZ"] = {}
    panel.routes["/api/p/kline/intraday/300308.SZ"] = {
        "date": "20261229", "pre_close": 370.0, "auction": [], "settled_open": {"is_settled": False},
        "points": [{"t": "09:31", "open": 374.80, "close": 375.20, "volume": 18000.0, "amount": 6750000.0}],
    }
    r_t3 = panel.get_auction_snapshot(["300308.SZ"], now_dt=_dt.datetime(2026, 12, 29, 9, 32, 0, tzinfo=TZ_SH))
    assert r_t3["items"][0]["open_price_status"] == "SETTLED_FROM_BAR" and r_t3["items"][0]["open_price"] == 374.80


def test_micro_polling_window_and_zero_volume_suspended_anti_fake() -> None:
    panel = _MockAuctionPanel()
    panel.routes["/api/p/kline/bars/688037.SH"] = {"bars": [{"date": "20261228", "close": 270.0, "volume": 10000}]}
    panel.routes["/api/f10_brief/688037.SH"] = {"free_float_shares": 50_000_000}
    virt = [{"t": "09:24:58", "price": 272.98, "matched": 69}]

    # A. 09:25:03 首查未落盘，第 2 次微轮询（refresh=1 绕过缓存）拿到 opening_match=277.47
    intra_attempts = {"n": 0}

    def _intra_688037(params: dict[str, Any] | None = None, use_cache: bool = True) -> dict[str, Any]:
        _ = (params, use_cache)
        intra_attempts["n"] += 1
        if intra_attempts["n"] < 3:
            return {"date": "20261229", "pre_close": 270.0, "auction": virt, "settled_open": {"is_settled": False}, "points": []}
        return {
            "date": "20261229", "pre_close": 270.0, "auction": virt,
            "settled_open": {"is_settled": True, "status": "SETTLED_BY_AUCTION", "price": 277.47, "volume_lots": 81.0, "amount": 2237800.0, "time": "09:25:00", "source": "eltdx:opening_match"},
            "points": [],
        }

    panel.routes["/api/p/kline/intraday/688037.SH"] = _intra_688037
    panel.routes["/api/p/kline/quote5/688037.SH"] = {"last": 270.0, "pre_close": 270.0, "open": 0.0, "quote_time": "09:24:58", "stats": {"total_vol": 0}}
    sleeps: list[float] = []
    r_ok = panel.get_auction_snapshot(["688037.SH"], now_dt=_dt.datetime(2026, 12, 29, 9, 25, 3, tzinfo=TZ_SH), sleep_fn=sleeps.append)
    it_ok = r_ok["items"][0]
    assert sleeps == [0.8, 0.8] and it_ok["micro_poll_attempts"] == 2
    assert it_ok["is_settled_open"] is True and it_ok["open_price"] == 277.47 and it_ok["tail_rush_pct"] == 1.64
    assert any(p == "/api/p/kline/intraday/688037.SH" and prm == {"refresh": 1} and uc is False for p, prm, uc in panel.calls)

    # B. 09:25:04 连续 2x0.8s 微轮询仍未落盘 -> OPEN_MATCH_PENDING 且 open_price=None, auction_price=None
    panel.routes["/api/p/kline/intraday/688037.SH"] = {"date": "20261229", "pre_close": 270.0, "auction": virt, "settled_open": {"is_settled": False}, "points": []}
    sleeps2: list[float] = []
    r_pend = panel.get_auction_snapshot(["688037.SH"], now_dt=_dt.datetime(2026, 12, 29, 9, 25, 4, tzinfo=TZ_SH), sleep_fn=sleeps2.append)
    it_pend = r_pend["items"][0]
    assert sleeps2 == [0.8, 0.8] and it_pend["stage"] == "OPEN_MATCH_PENDING" and it_pend["open_price_status"] == "OPEN_MATCH_PENDING"
    assert it_pend["open_price"] is None and it_pend["auction_price"] is None and it_pend["last_virtual_price"] == 272.98

    # C. 停牌/零成交样本（000656.SZ）：即使 09:32 首根 1m 与 raw 日线含零量昨收占位柱，也严禁冒充开盘价
    panel.routes["/api/p/kline/bars/000656.SZ"] = {"bars": [{"date": "20261228", "close": 1.85, "volume": 10000}, {"date": "20261229", "open": 1.85, "close": 1.85, "volume": 0.0}]}
    panel.routes["/api/f10_brief/000656.SZ"] = {"free_float_shares": 200_000_000}
    panel.routes["/api/p/kline/quote5/000656.SZ"] = {"last": 1.85, "pre_close": 1.85, "open": 0.0, "open_amount": 0.0, "quote_time": "09:31:00", "bids": [], "asks": [], "stats": {"total_vol": 0}}
    panel.routes["/api/p/kline/intraday/000656.SZ"] = {
        "date": "20261229", "pre_close": 1.85, "auction": [], "settled_open": {"is_settled": False},
        "points": [{"t": "09:31", "open": 1.85, "close": 1.85, "volume": 0.0, "amount": 0.0}],
    }
    r_susp = panel.get_auction_snapshot(["000656.SZ"], now_dt=_dt.datetime(2026, 12, 29, 9, 32, 0, tzinfo=TZ_SH))
    it_susp = r_susp["items"][0]
    assert it_susp["stage"] == "SUSPENDED_OR_NO_QUOTE" and it_susp["is_settled_open"] is False
    assert it_susp["open_price"] is None and it_susp["auction_price"] is None

    # D. sim/_helpers.py::build_open_0930_bar 回放同源防伪：优先 opening_match，拒绝 09:24:57 虚拟价顶替，零量占位柱返回 None
    class _StubMd:
        def __init__(self, auc_rows: list[dict[str, Any]]) -> None:
            self._auc = auc_rows

        def get_auction_series(self, *_: Any, **__: Any) -> list[dict[str, Any]]:
            return list(self._auc)

    bar_real = build_open_0930_bar(
        _StubMd([{"t": "09:24:57", "price": 372.22, "matched": 2356}]),
        {"opening_match": {"price": 376.40, "volume": 2856, "event_kind": "opening_match"}, "intraday_bars": [{"hhmm": 931, "open": 377.0, "volume": 50000}]},
        "300308.SZ", "20261229",
    )
    assert bar_real is not None and bar_real["open"] == 376.40 and bar_real["volume"] == 285600.0
    # 即使无 opening_match、仅有 09:24:57 虚拟价，且分钟线/日线均为零量占位柱，也绝不拿 09:24:57 虚拟价或零量柱冒充开盘价
    bar_zero = build_open_0930_bar(
        _StubMd([{"t": "09:24:57", "price": 372.22, "matched": 2356}]),
        {"intraday_bars": [{"hhmm": 931, "open": 1.85, "volume": 0.0}], "today_bar": {"trade_date": "20261229", "open": 1.85, "volume": 0.0}},
        "000656.SZ", "20261229",
    )
    assert bar_zero is None


def test_f10_flow_cache_intraday_15s_ttl_and_0925_0930_boundary_invalidation(monkeypatch: pytest.MonkeyPatch) -> None:
    tdx_f10._cli._B1_FLOW_CACHE.clear()
    tdx_f10._B1_FLOW_AT.clear()
    assert tdx_f10._flow_clock(_dt.datetime(2026, 12, 29, 9, 31, 0))[2] == 15.0
    assert tdx_f10._flow_clock(_dt.datetime(2026, 12, 29, 9, 26, 0))[2] == 300.0

    flow_vals = iter([100.0, 5600.0])

    class _Rec:
        def __init__(self, v: float) -> None:
            self.main_net = v
            self.main_ratio = 6.5

    class _Resp:
        def __init__(self, v: float) -> None:
            self.records = [_Rec(v)]

    call_cnt = {"n": 0}

    def _fake_call(fn_name: str, key: str) -> Any:
        assert fn_name == "money_flow.daily" and key == "sz300308"
        call_cnt["n"] += 1
        return _Resp(next(flow_vals))

    monkeypatch.setattr(tdx_f10._cli, "call", _fake_call)
    # 09:26:10 首次查询落缓存；09:27:00 未跨界命中缓存；09:30:05 跨过 09:30:00 强制失效重拉最新盘中主力流
    r_pre = tdx_f10.f10_b1_flow("sz300308", now_dt=_dt.datetime(2026, 12, 29, 9, 26, 10))
    r_pre_hit = tdx_f10.f10_b1_flow("sz300308", now_dt=_dt.datetime(2026, 12, 29, 9, 27, 0))
    r_open = tdx_f10.f10_b1_flow("sz300308", now_dt=_dt.datetime(2026, 12, 29, 9, 30, 5))
    assert r_pre["main_net_today"] == 100.0 and r_pre_hit["main_net_today"] == 100.0 and call_cnt["n"] == 2
    assert r_open["main_net_today"] == 5600.0
    tdx_f10._cli._B1_FLOW_CACHE.clear()
    tdx_f10._B1_FLOW_AT.clear()


def _configure_morning_panel(panel: _MockAuctionPanel, *, price_308: float = 381.0, main_net_308: float = 45_600_000.0) -> None:
    for code, px, pct in (("A_IXIC", 19800.0, 1.15), ("A_SPX", 6050.0, 0.72), ("A_SOX", 5320.0, 2.08), ("A_HXC", 7100.0, 0.95), ("CNY0", 13650.0, 0.40)):
        panel.routes[f"/api/p/kline/quote5/{code}"] = {"last": px, "change_pct": pct, "asof": "2026-12-29 06:00"}
    panel.routes["__brief__:880005.SH"] = {"quote_kind": "breadth_index", "breadth": {"up": 3510, "down": 1490, "flat": 120, "total": 5120}}
    panel.routes["__brief__:880006.SH"] = {"quote_kind": "breadth_index", "breadth": {"limit_up": 68, "limit_down": 4}}
    for ts, op, vpx, oamt in (("300308.SZ", 376.40, 372.22, 107502100.0), ("688037.SH", 277.47, 272.98, 2237800.0)):
        cur_last = price_308 if ts == "300308.SZ" else 282.10
        cur_mn = main_net_308 if ts == "300308.SZ" else 12_300_000.0
        panel.routes[f"/api/p/kline/bars/{ts}"] = {"bars": [{"date": "20261228", "close": round(op / 1.017, 2), "volume": 50000}]}
        panel.routes[f"/api/f10_brief/{ts}"] = {"free_float_shares": 100_000_000, "sector": "通信设备", "main_net_today": cur_mn, "main_ratio_today": 8.6}
        panel.routes[f"/api/p/kline/quote5/{ts}"] = {
            "last": cur_last, "pre_close": 370.0 if ts == "300308.SZ" else 270.0,
            "open": op, "open_amount": oamt, "high": cur_last + 2.0, "low": op - 0.5,
            "quote_time": "09:31:12", "asof": "2026-12-29",
            "bids": [{"price": cur_last - 0.05, "vol": 42}], "asks": [{"price": cur_last + 0.05, "vol": 28}],
            "stats": {"total_vol": 12000, "vol_ratio": 2.35, "outer": 7800, "inner": 4200},
        }
        panel.routes[f"/api/p/kline/intraday/{ts}"] = {
            "date": "20261229", "pre_close": 370.0 if ts == "300308.SZ" else 270.0,
            "auction": [{"t": "09:24:57", "price": vpx, "matched": 2356}],
            "settled_open": {"is_settled": True, "status": "SETTLED_BY_AUCTION", "price": op, "volume_lots": 2856.0, "amount": oamt, "time": "09:25:00", "source": "eltdx:opening_match"},
            "points": [
                {"t": "09:30", "close": op, "avg": op, "volume": 0.0, "amount": 0.0},
                {"t": "09:31", "close": cur_last, "avg": round((op + cur_last) / 2.0, 2), "volume": 95000.0, "amount": 36_100_000.0},
            ],
        }
        panel.routes[f"__brief__:{ts}"] = lambda _ts=ts, _op=op, _oamt=oamt, **_: {
            "ok": True, "ts_code": _ts,
            "quote": {
                "ts_code": _ts, "open": _op, "open_amount": _oamt,
                "last": price_308 if _ts == "300308.SZ" else 282.10,
                "pre_close": 370.0 if _ts == "300308.SZ" else 270.0,
                "change_pct": round(((price_308 if _ts == "300308.SZ" else 282.10) / (370.0 if _ts == "300308.SZ" else 270.0) - 1.0) * 100.0, 2),
                "high": (price_308 if _ts == "300308.SZ" else 282.10) + 2.0, "low": _op - 0.5,
                "quote_time": "09:31:12", "fresh": True,
                "bids": [{"price": (price_308 if _ts == "300308.SZ" else 282.10) - 0.05, "vol": 42}],
                "asks": [{"price": (price_308 if _ts == "300308.SZ" else 282.10) + 0.05, "vol": 28}],
                "stats": {"vol_ratio": 2.35, "outer": 7800, "inner": 4200},
            },
            "intraday": {
                "date": "20261229", "vwap": round((_op + (price_308 if _ts == "300308.SZ" else 282.10)) / 2.0, 2),
                "first_1m_amount": 36_100_000.0, "above_vwap": True,
            },
            "f10": {"sector": "通信设备", "main_net_today": main_net_308 if _ts == "300308.SZ" else 12_300_000.0, "main_ratio_today": 8.6},
        }


def test_morning_two_beat_relay_busy_fresh_retry_and_pulse0900_retire(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ARENA_MORNING_PULSE_MODE", "v2")
    storage = ArenaStorage(tmp_path / "arena")
    _seed_online_seat(storage, "xiatian")
    # 即使席位残留旧 pulse_0900 自定义规则，v2 下也静默忽略且不误扣 AP
    storage.save_wake_rules("xiatian", [{"rule_id": "pulse_0900", "type": "schedule_time", "at": "09:00", "enabled": True}])

    panel = _MockAuctionPanel()
    _configure_morning_panel(panel, price_308=378.00, main_net_308=21_000_000.0)
    delivered_packets: list[dict[str, Any]] = []
    busy_state = {"is_busy": False}

    def _deliver(_seat: dict[str, Any], pkt: dict[str, Any]) -> dict[str, Any]:
        if busy_state["is_busy"]:
            return {"transport": "bound_session", "delivered": False, "busy": True, "session_id": "sess_xiatian"}
        delivered_packets.append(pkt)
        return {"transport": "bound_session", "delivered": True, "busy": False, "session_id": "sess_xiatian"}

    # 1) 09:01:00 -> pulse_0900 静默退役不触发
    r_0901 = run_once(storage, panel, now=_dt.datetime(2026, 12, 29, 9, 1, 0, tzinfo=TZ_SH), bound_deliver_fn=_deliver)
    assert r_0901["hits"] == [] and delivered_packets == []

    # 2) 09:25:06 -> 第一拍 pulse_0925 触发（0 AP，内联隔夜外盘、昨夜预案、早间快讯、真竞价定格表、默认免调 record_pass）
    r_b1 = run_once(storage, panel, now=_dt.datetime(2026, 12, 29, 9, 25, 6, tzinfo=TZ_SH), bound_deliver_fn=_deliver)
    assert len(r_b1["hits"]) == 1 and r_b1["hits"][0]["rule_id"] == "pulse_0925" and r_b1["hits"][0]["ap_exempt"] is True
    assert storage.get_seat("xiatian")["ap_used_today"] == 0
    wp1 = delivered_packets[-1] if isinstance(delivered_packets[-1], str) else delivered_packets[-1]["wake_prompt"]
    assert "隔夜外盘:" in wp1 and "纳指(A_IXIC)" in wp1
    assert "昨夜预案(tomorrow_calls):" in wp1 and "688037.SH[EXPLORE] BUY" in wp1
    assert "早间高优快讯Top5:" in wp1 and "算力光模块明年资本开支指引上调" in wp1
    assert "真开盘=376.40" in wp1 and "+1.12%" in wp1
    assert "【本拍默认免调 record_pass】" in wp1

    # 3) 09:31:16 会话仍 busy -> 不写 fired、不扣 AP、不丢拍；15s 后 09:31:31 价格升至 384.50 / 主力净流 +8800万，补发最新鲜快照
    busy_state["is_busy"] = True
    r_busy = run_once(storage, panel, now=_dt.datetime(2026, 12, 29, 9, 31, 16, tzinfo=TZ_SH), bound_deliver_fn=_deliver)
    assert r_busy["hits"] == [] and len(delivered_packets) == 1

    busy_state["is_busy"] = False
    _configure_morning_panel(panel, price_308=384.50, main_net_308=88_000_000.0)
    r_b2 = run_once(storage, panel, now=_dt.datetime(2026, 12, 29, 9, 31, 31, tzinfo=TZ_SH), bound_deliver_fn=_deliver)
    assert len(r_b2["hits"]) == 1 and r_b2["hits"][0]["rule_id"] == "pulse_0931" and r_b2["hits"][0]["ap_exempt"] is True
    assert storage.get_seat("xiatian")["ap_used_today"] == 0
    wp2 = delivered_packets[-1] if isinstance(delivered_packets[-1], str) else delivered_packets[-1]["wake_prompt"]
    assert "实时宽度(880005/880006): 涨=3510" in wp2
    assert "384.50" in wp2 and "+8800万" in wp2 and "VWAP=" in wp2 and "外盘比=" in wp2
    assert "早盘第二拍·开盘承接拍板协议" in wp2


def test_silent_guard_band_coalescing_expiry_and_legacy_rollback(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ARENA_MORNING_PULSE_MODE", "v2")
    storage = ArenaStorage(tmp_path / "arena_guard")
    _seed_online_seat(storage, "xiaoqiao")
    panel = _MockAuctionPanel()
    _configure_morning_panel(panel)
    pkts: list[dict[str, Any]] = []
    deliver_ok = lambda _s, p: (pkts.append(p) or {"transport": "bound_session", "delivered": True, "busy": False, "session_id": "sess_xiaoqiao"})

    # 1) 09:29:30–09:31:14 静默保护带：未发过的 pulse_0925 不再单独抢发
    assert run_once(storage, panel, now=_dt.datetime(2026, 12, 29, 9, 29, 45, tzinfo=TZ_SH), bound_deliver_fn=deliver_ok)["hits"] == []
    assert run_once(storage, panel, now=_dt.datetime(2026, 12, 29, 9, 31, 10, tzinfo=TZ_SH), bound_deliver_fn=deliver_ok)["hits"] == []

    # 2) 09:31:18 自动合包单次派发（coalesced_count=2，同时含昨夜预案/隔夜外盘 + 09:31 开盘承接五维卡）
    r_coal = run_once(storage, panel, now=_dt.datetime(2026, 12, 29, 9, 31, 18, tzinfo=TZ_SH), bound_deliver_fn=deliver_ok)
    assert len(r_coal["hits"]) == 1
    hit = r_coal["hits"][0]
    assert hit["rule_id"] == "pulse_0931" and hit["rule_ids"] == ["pulse_0925", "pulse_0931"] and hit["coalesced_count"] == 2
    wp_c = pkts[-1] if isinstance(pkts[-1], str) else pkts[-1]["wake_prompt"]
    assert "隔夜外盘:" in wp_c and "昨夜预案(tomorrow_calls):" in wp_c and "首拍晚到已自动合包" in wp_c

    # 3) > 09:40:00 过期熔断：新席位 09:41 首次巡检不再伪造早盘脉冲
    _seed_online_seat(storage, "zhixia")
    r_exp = run_once(storage, panel, now=_dt.datetime(2026, 12, 29, 9, 41, 0, tzinfo=TZ_SH), bound_deliver_fn=deliver_ok)
    assert [h for h in r_exp["hits"] if h["agent_id"] == "zhixia"] == []

    # 4) ARENA_MORNING_PULSE_MODE=legacy 秒级回退开关：恢复 09:00 + 09:25，但 auction 真实开盘价修复绝不回退
    monkeypatch.setenv("ARENA_MORNING_PULSE_MODE", "legacy")
    storage_leg = ArenaStorage(tmp_path / "arena_legacy")
    _seed_online_seat(storage_leg, "leg_cat")
    r_leg_0900 = run_once(storage_leg, panel, now=_dt.datetime(2026, 12, 29, 9, 0, 10, tzinfo=TZ_SH), bound_deliver_fn=deliver_ok)
    assert [h["rule_id"] for h in r_leg_0900["hits"]] == ["pulse_0900"]
    r_leg_0931 = run_once(storage_leg, panel, now=_dt.datetime(2026, 12, 29, 9, 31, 20, tzinfo=TZ_SH), bound_deliver_fn=deliver_ok)
    assert "pulse_0931" not in [h["rule_id"] for h in r_leg_0931["hits"]]
    assert panel.get_auction_snapshot(["300308.SZ"], now_dt=_dt.datetime(2026, 12, 29, 9, 26, 0, tzinfo=TZ_SH))["items"][0]["open_price"] == 376.40


def test_wait_until_market_time_5dim_trace_and_cli_zero_context_loop(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    storage = ArenaStorage(tmp_path / "arena_wait")
    auth = AuthManager(storage)
    _, tok = auth.create_seat("wait_cat", "蹲点猫")
    storage.mutate_seat("wait_cat", lambda s: s.update({"status": "ONLINE", "session_epoch": 3}))
    panel = _MockAuctionPanel()
    _configure_morning_panel(panel, price_308=382.00, main_net_308=52_000_000.0)
    tracer = ToolTraceRecorder()
    clock = {"now": _dt.datetime(2026, 12, 29, 9, 32, 35, tzinfo=TZ_SH)}

    def _sleep(sec: float) -> None:
        clock["now"] = clock["now"] + _dt.timedelta(seconds=sec)

    svc = ArenaService(storage, auth, panel, tracer=tracer, now_fn=lambda: clock["now"], sleep_fn=_sleep)

    # 1) 未到点分片：不含“或先行收工”退场诱导
    r1 = svc.wait_until_market_time(tok, target_time="09:33:15", max_wait_sec=20.0, watch_codes=["300308.SZ"])
    assert r1["reached"] is False and "先行收工" not in r1["guidance"]

    # 2) 到点返回完整开盘承接五维卡，且自动记入 ToolTraceRecorder
    r2 = svc.wait_until_market_time(tok, target_time="09:33:15", max_wait_sec=25.0, watch_codes=["300308.SZ"])
    assert r2["reached"] is True and len(r2["watch_quotes"]) == 1
    wq = r2["watch_quotes"][0]
    assert wq["open_price"] == 376.40 and wq["last"] == 382.00 and wq["holds_open"] is True
    assert wq["vwap"] is not None and wq["first_1m_amount"] == 36_100_000.0 and wq["main_net_today"] == 52_000_000.0
    snap_trace = tracer.snapshot("wait_cat", 3)
    assert any("300308.SZ" in (row.get("ts_codes") or []) and {"quote5", "intraday", "flow"} <= set(row.get("sections") or []) for row in snap_trace)

    # 3) PanelClient.get_stock_brief compact=True 保留 quote.open/open_amount、f10.main_net_today 与可选 intraday
    real_pc = PanelClient(base_url="http://127.0.0.1:8810")
    monkeypatch.setattr(real_pc, "_get_optional", panel._get_optional)
    sb = real_pc.get_stock_brief("300308.SZ", compact=True, sections=["quote", "intraday", "flow"], now_dt=clock["now"])
    assert sb["quote"]["open"] == 376.40 and sb["quote"]["open_amount"] == 107502100.0
    assert sb["f10"]["main_net_today"] == 52_000_000.0 and sb["intraday"]["first_1m_amount"] == 36_100_000.0

    # 4) arena_client.py `wait` 子命令与 `call wait_until_market_time` 本地零上下文循环（只输出最终 1 行 JSON，硬上限 95s）
    cli_mod = _load_cli_mod()
    seat_dir = tmp_path / "seat_cli"
    seat_dir.mkdir()
    calls_seen: list[dict[str, Any]] = []

    class _Handler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:  # noqa: N802
            ln = int(self.headers.get("Content-Length", "0"))
            body = json.loads(self.rfile.read(ln).decode("utf-8") or "{}")
            calls_seen.append(body)
            idx = len(calls_seen)
            resp = (
                {"ok": True, "reached": False, "waited_sec": 25.0, "remaining_sec": 15.0, "target_time": body.get("target_time")}
                if idx == 1
                else {"ok": True, "reached": True, "waited_sec": 15.0, "remaining_sec": 0.0, "target_time": body.get("target_time"), "watch_quotes": [wq]}
            )
            raw = json.dumps(resp).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def log_message(self, *_: Any) -> None:
            return

    srv = HTTPServer(("127.0.0.1", 0), _Handler)
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    try:
        base_u = f"http://127.0.0.1:{srv.server_address[1]}"
        (seat_dir / ".arena_secret.json").write_text(json.dumps({"agent_id": "wait_cat", "token": "tok_test", "base_url": base_u}), encoding="utf-8")
        buf = io.StringIO()
        monkeypatch.setattr("sys.stdout", buf)
        rc = cli_mod._cli_main(["--seat-dir", str(seat_dir), "wait", "--target-time", "09:33:15", "--watch-codes", "300308.SZ", "--max-wait", "180"])
        assert rc == 0
        lines = [ln for ln in buf.getvalue().strip().splitlines() if ln.strip()]
        assert len(lines) == 1
        parsed = json.loads(lines[0])
        assert parsed["reached"] is True and parsed["client_wait_slices"] == 2 and parsed["client_total_waited_sec"] == 40.0
        assert calls_seen[0]["max_wait_sec"] <= 25.0
    finally:
        srv.shutdown()
        srv.server_close()


def test_blind_review_regressions_p1_p2(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ARENA_MORNING_PULSE_MODE", "v2")
    storage = ArenaStorage(tmp_path / "arena_br")
    _seed_online_seat(storage, "xiatian")
    _seed_online_seat(storage, "xiaoqiao")
    panel = _MockAuctionPanel()
    _configure_morning_panel(panel, price_308=383.20, main_net_308=64_000_000.0)

    # P1-1 & P1-2: 09:25:06 首席位 HTTP 502 瞬态投递失败(delivered=False, busy=False) -> 绝不误标 fired；
    # 同时多席位共享焦点股通过 batch_codes 批量预热 opening_match，且第二席位直接命中跨席位 morning_shared_cache
    fail_first = {"xiatian_b1_fail": True}
    delivered_by_seat: dict[str, list[dict[str, Any]]] = {"xiatian": [], "xiaoqiao": []}

    def _deliver(seat: dict[str, Any], pkt: dict[str, Any]) -> dict[str, Any]:
        aid = str(seat.get("agent_id") or "")
        if aid == "xiatian" and fail_first["xiatian_b1_fail"]:
            fail_first["xiatian_b1_fail"] = False
            return {"transport": "bound_session", "delivered": False, "busy": False, "reason": "http_502", "session_id": f"sess_{aid}"}
        delivered_by_seat[aid].append(pkt)
        return {"transport": "bound_session", "delivered": True, "busy": False, "session_id": f"sess_{aid}"}

    run_once(storage, panel, now=_dt.datetime(2026, 12, 29, 9, 25, 6, tzinfo=TZ_SH), bound_deliver_fn=_deliver)
    assert len(delivered_by_seat["xiatian"]) == 0 and len(delivered_by_seat["xiaoqiao"]) == 1
    assert any(p == "/api/p/kline/intraday/300308.SZ" and isinstance(pr, dict) and "688037.SH" in str(pr.get("batch_codes") or "") for p, pr, _ in panel.calls)
    intra_308_calls = [1 for p, _, _ in panel.calls if p == "/api/p/kline/intraday/300308.SZ"]
    assert len(intra_308_calls) == 1

    # 09:31:16 重试：xiatian 因首拍未标 fired 自动触发 Beat1+Beat2 合包(coalesced_count=2)，xiaoqiao 正常单发 Beat2(coalesced_count=1)
    panel.calls.clear()
    r2 = run_once(storage, panel, now=_dt.datetime(2026, 12, 29, 9, 31, 16, tzinfo=TZ_SH), bound_deliver_fn=_deliver)
    by_agent = {h["agent_id"]: h for h in r2["hits"]}
    assert by_agent["xiatian"]["coalesced_count"] == 2 and by_agent["xiatian"]["rule_ids"] == ["pulse_0925", "pulse_0931"]
    assert by_agent["xiaoqiao"]["coalesced_count"] == 1 and by_agent["xiaoqiao"]["rule_ids"] == ["pulse_0931"]

    # P2-1: wait_until_market_time 写入 sections=["quote5","intraday","flow"] 后，引用真实量价/主力净流通过校验，但编造未查 PE/ROE 仍被精准拦截
    tracer = ToolTraceRecorder()
    tracer.record("xiatian", 1, tool="wait_until_market_time", ts_codes=["300308.SZ"], sections=["quote5", "intraday", "flow"])
    trace_recs = tracer.snapshot("xiatian", 1)
    ok_flow = check_evidence_fingerprint(
        thesis="开盘站稳 VWAP 379.80 且主力净流入 +6400万，承接有效",
        rejected_candidates=[],
        trace_records=trace_recs,
        ts_code="300308.SZ",
        side="BUY",
    )
    assert ok_flow["hallucinated"] is False and ok_flow["unscouted_symbol"] is False and ok_flow["flags"] == []
    bad_pe = check_evidence_fingerprint(
        thesis="当前 PE 18.5 倍且 ROE 24% 低估买入",
        rejected_candidates=[],
        trace_records=trace_recs,
        ts_code="300308.SZ",
        side="BUY",
    )
    assert bad_pe["hallucinated"] is True and "HALLUCINATED_REASON" in bad_pe["flags"]
    assert any("F10" in d for d in bad_pe["details"])

    # P2-2: 09:25:11.5 启动微轮询，1 次 0.8s sleep 后跨过 09:25:12 -> 立即停止第 2 轮轮询并判定 AUCTION_NO_MATCH（不残留过期 OPEN_MATCH_PENDING）
    sleeps_cross: list[float] = []
    panel.routes["/api/p/kline/quote5/688037.SH"] = {"last": 270.0, "pre_close": 270.0, "open": 0.0, "open_amount": 0.0, "quote_time": "09:24:58", "bids": [{"price": 272.98, "vol": 10}], "asks": [{"price": 272.98, "vol": 10}], "stats": {"total_vol": 0}}
    panel.routes["/api/p/kline/intraday/688037.SH"] = {"date": "20261229", "pre_close": 270.0, "auction": [{"t": "09:24:58", "price": 272.98, "matched": 75}], "settled_open": {"is_settled": False}, "points": []}
    r_cross = panel.get_auction_snapshot(
        ["688037.SH"],
        now_dt=_dt.datetime(2026, 12, 29, 9, 25, 11, 500000, tzinfo=TZ_SH),
        sleep_fn=lambda s: sleeps_cross.append(s),
    )
    it_cross = r_cross["items"][0]
    assert sleeps_cross == [0.8] and it_cross["stage"] == "AUCTION_NO_MATCH" and it_cross["open_price_status"] == "AUCTION_NO_MATCH"

    # P2-3: fit_wake_budget 极端预算裁剪下保留末尾早盘拍板指令(directive)，并剔除被裁掉标的的 inline_pushed 幽灵记录
    seat_obj = storage.get_seat("xiatian")
    many_cards = [f"600{i:03d}.SH: 真开=10.00(+1.0%) 现=10.20 | VWAP=10.10(上) | 首分=1200万 | 主力=+300万" for i in range(18)]
    many_pushed = {f"600{i:03d}.SH": ["quote5", "intraday", "flow"] for i in range(18)}
    pkt_tight = build_tiered_wake_packet(
        seat=seat_obj,
        rules=[{"rule_id": "pulse_0931", "type": "schedule_time", "at": "09:31:15"}],
        summaries=["定时脉冲 09:31:15 到达"],
        target_snapshots=[{"schedule_at": "09:31:15"}],
        market_overview=panel.get_market_overview(),
        sector_doc=None,
        acct_detail={"positions_list": [], "cash": 1_000_000.0, "nav": 1_000_000.0},
        now_dt=_dt.datetime(2026, 12, 29, 9, 31, 16, tzinfo=TZ_SH),
        is_tier_a=True,
        max_tokens=360,
        morning_context={
            "lines": ["- 焦点股 09:31 开盘承接五维卡:"] + [f"  - {c}" for c in many_cards],
            "directive": "- [早盘第二拍·开盘承接拍板协议] 必须保留在唤醒包尾部！",
            "inline_pushed": many_pushed,
            "suppress_focus_quotes": True,
        },
    )
    assert "- [早盘第二拍·开盘承接拍板协议] 必须保留在唤醒包尾部！" in pkt_tight["wake_prompt"]
    assert len(pkt_tight["inline_pushed"]) < 18
    for pushed_code in pkt_tight["inline_pushed"]:
        assert pushed_code in pkt_tight["wake_prompt"]

