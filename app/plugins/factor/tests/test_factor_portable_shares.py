# -*- coding: utf-8 -*-
"""便携库 float_anchor 只有 float_shares 时，因子候选池仍能建起来。"""
from __future__ import annotations

import sqlite3
from pathlib import Path

from app.shared.plugin_kit import load_sibling_module as _load_sibling

_ANCHOR = Path(__file__).resolve().parents[1] / "backend.py"
_store = _load_sibling(_ANCHOR, "app.plugins.factor", "factor", "tensor_store")


def _conn() -> sqlite3.Connection:
    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE TABLE kline (ts_code TEXT, trade_date TEXT, close REAL)")
    conn.execute("INSERT INTO kline VALUES ('000001.SZ', '20261231', 10.0)")
    return conn


def test_portable_float_anchor_without_total_shares_uses_float_shares() -> None:
    conn = _conn()
    conn.execute("CREATE TABLE float_anchor (ts_code TEXT, float_shares REAL, asof TEXT, source TEXT)")
    conn.execute("INSERT INTO float_anchor VALUES ('000001.SZ', 1000000000.0, '20261231', 'tushare')")
    codes, ev_map, _first = _store._load_pit_shares_and_candidates(conn, "20261201", "20261231", {}, 0.0)
    assert codes == ["000001.SZ"]
    assert ev_map["000001.SZ"] == [("19900101", 1000000000.0, 1000000000.0)]


def test_float_anchor_prefers_total_shares_when_column_exists() -> None:
    conn = _conn()
    conn.execute("CREATE TABLE float_anchor (ts_code TEXT, float_shares REAL, total_shares REAL)")
    conn.execute("INSERT INTO float_anchor VALUES ('000001.SZ', 400000000.0, 1000000000.0)")
    codes, ev_map, _first = _store._load_pit_shares_and_candidates(conn, "20261201", "20261231", {}, 0.0)
    assert codes == ["000001.SZ"]
    assert ev_map["000001.SZ"] == [("19900101", 400000000.0, 1000000000.0)]
