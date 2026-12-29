# -*- coding: utf-8 -*-
"""eltdx 3.3.2 -> 3.3.11 升级兼容回归单测（quote_time 微秒/跨日格式、tdxstat 冲突隔离、磁盘种子清洗）。"""
from __future__ import annotations

import datetime as dt
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from app.core import contract, live_quotes as LQ, paths, quotes as Q, trade_clock as TC
from app.core.contract import PluginContext, load_manifest
from app.plugins.quotes_tdx import backend as tdx_backend, client as tdx_client, live_helpers as LH, live_hub as TDX_HUB
from tools import live_collector as lc
from tools.data_sources import build_sentiment as bs

ROOT = Path(__file__).resolve().parents[1]


class _FakeCal:
    def __init__(self, days: list[str]) -> None:
        self.days = {dt.date.fromisoformat(d) for d in days}

    def is_trading_day(self, d: dt.date) -> bool:
        return d in self.days

    def get_trading_dates(self, start: str, end: str) -> list[str]:
        s, e = dt.date.fromisoformat(str(start)[:10]), dt.date.fromisoformat(str(end)[:10])
        return [d.isoformat() for d in sorted(self.days) if s <= d <= e]


def test_live_collector_normalizes_eltdx_3311_datetime_time_and_strips_microseconds() -> None:
    snap = SimpleNamespace(
        full_code="sh600519",
        name="贵州茅台",
        last_price=1532.0,
        pre_close_price=1528.0,
        open_price=1530.0,
        total_hand=23101.0,
        amount=3541094656.0,
        quote_time=dt.time(14, 56, 58, 383600),
    )
    parsed = lc._parse_quote_rec(snap)
    assert parsed is not None
    code6, row = parsed
    assert code6 == "600519"
    assert row["quote_time"] == "14:56:58"
    assert "." not in row["quote_time"]

    # 盘中时段：拼接 trade_date + HH:MM:SS（可被 watchdog strptime('%Y-%m-%d %H:%M:%S') 解析）
    full_intra = lc._full_quote_ts(row["quote_time"], "2026-12-29", "AFTERNOON", "2026-12-29 14:57:02")
    assert full_intra == "2026-12-29 14:56:58"
    assert dt.datetime.strptime(full_intra, "%Y-%m-%d %H:%M:%S") == dt.datetime(2026, 12, 29, 14, 56, 58)

    # 盘外 / 盘前 / 早盘停牌票残留昨日下午时刻：严禁超前于采集时刻，统一回退 asof
    assert lc._full_quote_ts("15:14:41", "2026-12-29", "PREOPEN", "2026-12-29 09:10:00") == "2026-12-29 09:10:00"
    assert lc._full_quote_ts("15:14:41", "2026-12-29", "CLOSED", "2026-12-29 16:30:00") == "2026-12-29 16:30:00"
    assert lc._full_quote_ts("14:59:58", "2026-12-29", "MORNING", "2026-12-29 09:35:00") == "2026-12-29 09:35:00"
    assert lc._full_quote_ts("00:00:00", "2026-12-29", "MORNING", "2026-12-29 09:35:00") == "2026-12-29 09:35:00"


def test_live_helpers_and_storage_support_datetime_time_and_microsecond_strings(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    rec_intra = SimpleNamespace(quote_time=dt.time(10, 31, 42, 912300), time_raw=10949551)
    assert LH._extract_quote_time(rec_intra, "2026-12-29 10:31:45", "intraday") == "10:31:42"

    # 盘后 post_close：CategoryQuoteRecord.server_time_raw 可能在 15:32+，必须封口为 15:00:00
    rec_after = SimpleNamespace(quote_time=dt.time(15, 32, 54, 522000), server_time_raw=15329087)
    assert LH._extract_quote_time(rec_after, "2026-12-29 15:33:00", "post_close") == "15:00:00"

    # 停牌或早盘残留昨日尾盘 15:00 时刻（超前于当前轮询时刻）：回退轮询 asof HH:MM:SS
    rec_halted = SimpleNamespace(quote_time=dt.time(0, 0, 0), time_raw=0)
    assert LH._extract_quote_time(rec_halted, "2026-12-29 10:35:12", "intraday") == "10:35:12"
    rec_stale_yday = SimpleNamespace(quote_time=dt.time(15, 0, 0), time_raw=15000000)
    assert LH._extract_quote_time(rec_stale_yday, "2026-12-29 09:35:12", "intraday") == "09:35:12"

    # 磁盘种子预热：即使历史 JSON 残留 HH:MM:SS.ffffff 或完整日期前缀，也必须清洗为 8 位 HH:MM:SS
    out_dir, panel_dir = tmp_path / "panel_v2", tmp_path / "panel"
    out_dir.mkdir()
    panel_dir.mkdir()
    monkeypatch.setattr(paths, "OUT_DIR", out_dir)
    monkeypatch.setattr(paths, "PANEL_DIR", panel_dir)
    monkeypatch.setattr(TC, "_CAL", {"tried": True, "mod": _FakeCal(["2026-12-29"]), "error": None})
    monkeypatch.setattr(TC, "_DEGRADED", {"active": False, "reason": None})
    saved_hooks = dict(contract._HOOKS)
    saved_ctx = tdx_client.get_context()
    tdx_backend.register(PluginContext(load_manifest(ROOT / "app" / "plugins" / "quotes_tdx")))
    TDX_HUB.set_trade_clock(TC)
    Q.reset()
    try:
        monkeypatch.setattr(tdx_client, "call", lambda *a, **kw: None)
        (panel_dir / "intraday.json").write_text(
            json.dumps({
                "meta": {"trade_date": "2026-12-29", "generated_at": "2026-12-29 14:57:00"},
                "market_quotes": [{"code": "000001.SH", "price": 3650.0, "change_pct": 0.5, "quote_time": "14:56:58.383600"}],
            }),
            encoding="utf-8",
        )
        (panel_dir / "watchlist_quotes.json").write_text(
            json.dumps({
                "asof": "2026-12-29 14:57:00",
                "quotes": {"600519.SH": {"price": 1532.0, "pre_close": 1528.0, "change_pct": 0.2618, "quote_time": "2026-12-29 14:56:58.383600"}},
            }),
            encoding="utf-8",
        )
        snap = Q.live_snapshot(allow_fetch=False, now=dt.datetime(2026, 12, 29, 14, 57, 5))
        assert snap["quotes"]["000001.SH"]["quote_time"] == "14:56:58"
        assert snap["quotes"]["600519.SH"]["quote_time"] == "14:56:58"
    finally:
        Q.reset()
        TDX_HUB.set_trade_clock(None)
        tdx_client.set_context(saved_ctx)
        contract._HOOKS.clear()
        contract._HOOKS.update(saved_hooks)


def test_build_sentiment_isolates_v338_tdxstat_conflict_and_stat_scale() -> None:
    # v3.3.6 market_stat 修正后 div=1，旧版 v3.3.2 div=10 均兼容
    assert bs._stat_scale(5585, 5590) == 1
    assert bs._stat_scale(55850, 5590) == 10

    ladder = SimpleNamespace(
        rows=[
            SimpleNamespace(code="000001", limit_status="sealed", ladder_level=3, limit_up_streak_days=2, limit_board_text="3连板", diagnostics=()),
            # v3.3.8 tdxstat.cfg 冲突隔离行：sealed 但 ladder_level / limit_up_streak_days 均置 None，附 diagnostics
            SimpleNamespace(
                code="600519",
                limit_status="sealed",
                ladder_level=None,
                limit_up_streak_days=None,
                limit_board_text=None,
                diagnostics=("conflicting duplicate record in tdxstat.cfg for (1, '600519')",),
            ),
            SimpleNamespace(code="300750", limit_status="opened", ladder_level=None, limit_up_streak_days=None, diagnostics=()),
        ]
    )
    rows, info = bs._pool_items(ladder, {"000001": "平安银行", "600519": "贵州茅台"})
    assert [(r["ticker"], r["continue_day_cnt"]) for r in rows] == [("000001", 3), ("600519", 1)]
    assert info["dropped_not_sealed"] == 1
    assert len(info["conflict_fallback_1b"]) == 1
    assert info["conflict_fallback_1b"][0]["code"] == "600519"

    # 无 diagnostics 的真正异常缺失仍严格拦截，不静默吞错
    bad_ladder = SimpleNamespace(
        rows=[SimpleNamespace(code="600036", limit_status="sealed", ladder_level=None, limit_up_streak_days=None, diagnostics=())]
    )
    with pytest.raises(SystemExit, match="600036 连板数取不到"):
        bs._pool_items(bad_ladder, {})
