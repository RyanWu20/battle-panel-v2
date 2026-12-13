# -*- coding: utf-8 -*-
"""PANEL_V2_REMOTE_LIVE → SelfAiStation /v1/quotes（无真网）。"""

from __future__ import annotations

import json
from unittest import mock

from app.core import remote_live as rl


def test_map_row_and_fetch(monkeypatch):
    monkeypatch.setenv("PANEL_V2_REMOTE_LIVE", "http://127.0.0.1:8765")

    payload = {
        "quotes": {
            "600519.SH": {
                "last": 1542.0,
                "pre_close": 1500.0,
                "pct": 2.8,
                "open": 1510.0,
                "high": 1550.0,
                "low": 1490.0,
                "amount": 1e9,
                "volume_lots": 1e5,
                "source": "tushare_rt",
                "pulled_at": "2026-12-14T10:00:00+08:00",
            }
        }
    }

    def fake_json(url: str, timeout: float = 2.5):
        assert "codes=" in url and "600519.SH" in url
        return payload

    monkeypatch.setattr(rl, "_http_json", fake_json)
    qmap = rl.fetch_quotes_map(["600519.SH"])
    assert qmap["600519.SH"]["price"] == 1542.0
    assert qmap["600519.SH"]["source"] == "tushare_rt"

    snap = rl.live_snapshot_remote(["600519.SH"])
    assert snap["source"] == "selfai:remote"
    assert snap["count"] == 1
    assert snap["quotes"]["600519.SH"]["pct"] == 2.8


def test_live_quotes_map_routes_when_env_set(monkeypatch):
    monkeypatch.setenv("PANEL_V2_REMOTE_LIVE", "http://127.0.0.1:8765")
    monkeypatch.setattr(
        rl,
        "fetch_quotes_map",
        lambda codes: {"000001.SH": {"price": 1.0, "code": "000001.SH"}},
    )
    from app.core import live_quotes as lq

    out = lq.live_quotes_map(["000001.SH"])
    assert out["000001.SH"]["price"] == 1.0
