# -*- coding: utf-8 -*-
"""P2-2 空间徽章 hints 纯日线同日期校验与 SimReplay 强制重算回归单测。"""
from __future__ import annotations

import datetime as dt
import sqlite3
from types import SimpleNamespace
from typing import Any

from app.plugins.kline import spatial_badge as K_SB
from app.plugins.watchlist import enrich as wl_enrich


def _make_track_ctx(tmp_path: Any, *, replay: bool = False) -> Any:
    db = tmp_path / "track_pool.db"
    conn = sqlite3.connect(str(db))
    conn.execute("CREATE TABLE kline (ts_code TEXT, trade_date TEXT, open REAL, high REAL, low REAL, close REAL, vol REAL, amount REAL)")
    conn.execute("CREATE TABLE factor (ts_code TEXT, trade_date TEXT, qfq_scale REAL, qfq_offset REAL)")
    base = dt.date(2026, 9, 1)
    for i in range(80):
        d8 = (base + dt.timedelta(days=i)).strftime("%Y%m%d")
        conn.execute("INSERT INTO kline VALUES (?,?,?,?,?,?,?,?)", ("600001.SH", d8, 10.0, 10.2, 9.8, 10.0, 1e5, 1e6))
        conn.execute("INSERT INTO factor VALUES (?,?,?,?)", ("600001.SH", d8, 1.0, 0.0))
    conn.commit()
    conn.close()

    class _Ctx:
        quotes = None
        sim = SimpleNamespace(is_replay=(lambda: True)) if replay else None

        @staticmethod
        def db_read(name: str) -> sqlite3.Connection:
            assert name == "track_pool.db"
            return sqlite3.connect(str(db))

        @staticmethod
        def lib(_name: str) -> Any:
            return None

    return _Ctx(), (base + dt.timedelta(days=79)).strftime("%Y%m%d")


def test_spatial_hint_date_mismatch_and_sim_replay_force_recompute(tmp_path: Any, monkeypatch: Any) -> None:
    ctx, last_d8 = _make_track_ctx(tmp_path, replay=False)
    monkeypatch.setattr(K_SB, "_resolve_pit_date_context", lambda *a, **k: ({}, None))
    monkeypatch.setattr(K_SB, "_resolve_causal_state3", lambda *a, **k: "")
    monkeypatch.setattr(K_SB, "eval_stock_last", lambda *a, **k: (["B2"],))
    monkeypatch.setattr(K_SB, "classify_spatial_resonance", lambda *a, **k: {
        "regime": "r", "pair_state": "p", "chip_peak": 0, "lower_rail": 0, "lower_outer": 0, "g4_reason": "",
    })
    monkeypatch.setattr(K_SB, "evaluate_top30_spatial_decision", lambda sp, eligible_strats, **kw: {"elig": list(eligible_strats)})
    K_SB.clear_spatial_badge_cache()

    # 同日期纯日线 hint 生效
    eff1, r1 = K_SB._eval_causal_from_db(ctx, "600001.SH", "", ["B1"], hint_date=last_d8)
    assert eff1 == last_d8 and r1["elig"] == ["B1"]
    # hint 日期滞后于评估截面：拒绝用旧 hint，按 eff_d8 重算
    _, r2 = K_SB._eval_causal_from_db(ctx, "600001.SH", "", ["B1"], hint_date="20260101")
    assert r2["elig"] == ["B2"]

    # SimReplay 下即使外部传入未来日期 hints 也强制重算
    sim_ctx = ctx
    sim_ctx.sim = SimpleNamespace(
        is_replay=lambda: True,
        current=lambda: SimpleNamespace(as_of_date=last_d8, daily_watermark=last_d8, session_id="s1"),
    )
    monkeypatch.setattr(K_SB, "_load_snapshot_index", lambda c: ("", {}))
    K_SB.clear_spatial_badge_cache()
    r_sim = K_SB.build_spatial_badge(sim_ctx, "600001.SH", strats_hint=["B1"], hint_date=last_d8)
    assert r_sim["sim_replay"] is True and r_sim["spatial_resonance"]["elig"] == ["B2"]

    seen_hints: list[Any] = []
    orig_build = K_SB.build_spatial_badge
    def _spy(c: Any, code: str, **kw: Any) -> Any:
        seen_hints.append(kw.get("strats_hint"))
        return orig_build(c, code, **kw)
    monkeypatch.setattr(K_SB, "build_spatial_badge", _spy)
    K_SB.build_spatial_badges_batch(sim_ctx, ["600001.SH"], signal_map={"600001.SH": ["B1"]})
    assert seen_hints and seen_hints[0] is None, "SimReplay 批量回退不得传外部静态 hints"
    K_SB.clear_spatial_badge_cache()


def test_watchlist_daily_hint_entry_ignores_weekly_sigs(tmp_path: Any, monkeypatch: Any) -> None:
    db = tmp_path / "buy_signal.db"
    conn = sqlite3.connect(str(db))
    conn.execute("CREATE TABLE stock_signal (stock TEXT, daily_date TEXT, daily_sigs TEXT, weekly_date TEXT, weekly_sigs TEXT)")
    conn.execute("CREATE TABLE etf_signal (etf TEXT, daily_date TEXT, daily_sigs TEXT)")
    conn.execute("INSERT INTO stock_signal VALUES (?,?,?,?,?)", ("600001.SH", "20261228", "B2", "20261225", "WEEK_B1,周"))
    conn.commit()
    conn.close()

    import contextlib
    class _Store:
        @staticmethod
        @contextlib.contextmanager
        def _db(c: Any, name: str):
            assert name == "buy_signal.db"
            yield sqlite3.connect(str(db))
        _rows = staticmethod(lambda c, sql, p=(): c.execute(sql, p).fetchall())
        _cached = staticmethod(lambda key, build, ttl, persist=False, ctx=None: build())
        _opt = staticmethod(lambda owner, k, default: default)
        DB_TTL_S = 60.0

    monkeypatch.setattr(wl_enrich, "_store", _Store)
    entry = wl_enrich._stock_daily_hint_entry(None, "600001.SH", "600001")
    assert entry["date"] == "20261228" and entry["strats"] == ["B2"], entry
    assert "周" not in str(entry)
