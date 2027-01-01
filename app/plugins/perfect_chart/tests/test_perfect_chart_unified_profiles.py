# -*- coding: utf-8 -*-
"""阶段 2B-1：perfect_chart_engine 统一 profile / 签名 / 无参兼容契约测试（零真实落盘污染）。"""
from __future__ import annotations

import inspect
import sys
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[4]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools import perfect_chart_engine as pce  # noqa: E402
from tools.perfect_chart.features import STRATEGIES  # noqa: E402


def _synth_df(n_codes: int = 2, n_bars: int = 300) -> pd.DataFrame:
    rng = np.random.default_rng(7)
    d0 = date(2025, 1, 2)
    dates = []
    cur = d0
    while len(dates) < n_bars:
        if cur.weekday() < 5:
            dates.append(cur.strftime("%Y%m%d"))
        cur += timedelta(days=1)
    frames = []
    for i in range(n_codes):
        code = f"60036{i}.SH"
        base = 20.0 + np.cumsum(rng.normal(0.05, 0.3, n_bars))
        close = base + rng.normal(0, 0.1, n_bars)
        frames.append(pd.DataFrame({
            "ts_code": code, "trade_date": dates,
            "open": close - 0.1, "high": close + 0.5, "low": close - 0.5,
            "close": close, "close_raw": close, "vol": rng.uniform(1e6, 2e6, n_bars),
            "float_shares": 1e9, "pit_trusted": True,
        }))
    return pd.concat(frames, ignore_index=True)


def test_unified_signature_and_profile_defaults(tmp_path, monkeypatch):
    sig = inspect.signature(pce.run_engine)
    for name in ("data_dir", "out_dir", "model_dir"):
        assert sig.parameters[name].kind is inspect.Parameter.KEYWORD_ONLY
        assert sig.parameters[name].default is None
    assert "profile" in sig.parameters
    assert (pce.DEFAULT_MODEL_DIR / "calibration_and_twins.json").is_file()
    # 无参默认严格 production；显式 data_dir 未指定 profile 时兼容 portable
    assert pce._resolve_profile(None, None) == "production"
    assert pce._resolve_profile(None, tmp_path) == "portable"
    assert pce._resolve_profile("PORTABLE", None) == "portable"
    with pytest.raises(ValueError):
        pce._resolve_profile("bad", None)
    # load_stock_names 支持无参调用（隔离 monkeypatch DEFAULT_DATA_DIR）
    monkeypatch.setattr(pce, "DEFAULT_DATA_DIR", tmp_path)
    (tmp_path / "stock_names.json").write_text('{"names": {"600366": "测试股"}}', encoding="utf-8")
    assert pce.load_stock_names() == {"600366": "测试股"}
    assert pce.load_stock_names(tmp_path) == {"600366": "测试股"}


def test_production_profile_uses_track_panel_loader_and_snapshot_dir(tmp_path, monkeypatch):
    df = _synth_df(n_codes=2, n_bars=300)
    last_dt = df["trade_date"].max()
    calls = {}

    def fake_loader(start_ymd, end_ymd, ts_codes_arg, legacy_tools):
        calls["start_ymd"] = start_ymd
        calls["end_ymd"] = end_ymd
        calls["ts_codes_arg"] = ts_codes_arg
        return df.copy()

    monkeypatch.setattr(pce, "_load_production_panel", fake_loader)
    out_dir = tmp_path / "out"
    payload = pce.run_engine(
        asof_date="2025-11-28", codes_filter=["600366"],
        write_snapshot=True, out_dir=out_dir, profile="production",
    )
    assert calls["end_ymd"] == "20251128"
    assert calls["ts_codes_arg"] == ["600366.SH"]
    assert isinstance(payload["meta"]["asof"], str) and len(payload["meta"]["asof"]) == 10
    assert set(payload["meta"]["strategies"]) == set(STRATEGIES)
    # codes_filter 非空时即便 write_snapshot=True 也不落盘（与两版原语义一致）
    assert not (out_dir / "latest.json").exists()
    # 非子集 + out_dir 覆盖：快照只写入显式临时 out_dir，不触碰默认生产目录
    p2 = pce.run_engine(asof_date="2025-11-28", write_snapshot=True, out_dir=out_dir, profile="production")
    assert (out_dir / "latest.json").is_file()
    assert (out_dir / "runs" / f"perfect_{p2['meta']['asof']}.json").is_file()
