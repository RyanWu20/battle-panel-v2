# -*- coding: utf-8 -*-
"""T0 隔离单测：kline 个股确定性先知信号卡（oracle_deck）数学口径、实证门控与 PIT 防未来校验。"""
from __future__ import annotations

from datetime import date, timedelta
from types import SimpleNamespace

from app.plugins.kline import backend as kline_backend
from app.plugins.kline import oracle_deck as od


def _gen_date8(start: date, idx: int) -> str:
    return (start + timedelta(days=idx)).strftime("%Y%m%d")


def test_analyze_oracle_bars_washout_pit_2h_minus_l_and_cyq() -> None:
    start = date(2026, 8, 1)
    bars = []
    # 先走 50 根温和底仓垫高 MA60，再拉升至 H1=20.00，缩量挖坑至 L1=17.60（12% 标准坑），再回升至 19.20
    for i in range(75):
        if i < 45:
            c = 14.0 + i * 0.08
            v, to = 120000.0, 2.6
        elif i < 58:
            c = 17.6 + (i - 45) * 0.20
            v, to = 240000.0, 4.5
        elif i == 58:
            c = 19.90
            bars.append({"t": _gen_date8(start, i), "o": 19.60, "h": 20.00, "l": 19.40, "c": c, "v": 260000.0, "turnover": 4.8})
            continue
        elif i < 68:
            # 缩量挖坑：均量显著 < 0.78x 前期拉升量，最低探 17.60
            c = 19.5 - (i - 58) * 0.19
            v, to = 110000.0, 1.8
        else:
            c = 18.2 + (i - 68) * 0.18
            v, to = 160000.0, 2.9
        bars.append({"t": _gen_date8(start, i), "o": round(c * 0.992, 2), "h": round(c * 1.012, 2), "l": round(c * 0.988, 2), "c": round(c, 2), "v": v, "turnover": to})

    res = od.analyze_oracle_bars(
        bars,
        code="002832.SZ",
        market_info={"date": "2026-10-14", "amv_state": "偏多", "position_cap": 60, "emotion_stage": "主升·涨停72"},
        sector_info={"sector": "服装家纺", "v3_grade": "A", "pct": 1.85, "q60_pct": 68.0, "flow_5d_yi": 4.2},
        score_info={"score": 86.0, "grade": "A", "dna_r3_tox": 0.15},
        ov_info={"inst": {"count": 48, "count_chg": 6, "float_pct": 38.5}, "smart_tags": ["社保养老", "公募×5"]},
        f10_info={"pe_ttm": 16.4, "float_mv": 85e8},
    )
    assert res["ok"] is True
    assert len(res["cards"]) == 6
    by_id = {c["id"]: c for c in res["cards"]}
    assert "2H-L" in by_id["target_odds"]["summary_line"]
    assert "黄金挖坑" in by_id["target_odds"]["summary_line"]
    assert "赔率" in by_id["target_odds"]["badge"]
    assert "获利盘" in by_id["chips_cyq"]["summary_line"]
    assert "社保养老" in by_id["inst_risk"]["summary_line"]


def test_analyze_oracle_bars_bear_bounce_half_midpoint_and_sector_trap() -> None:
    start = date(2026, 7, 1)
    bars = []
    # 持续下跌段：从 H0=30.0 跌至 L0=18.0（-40%），MA20 < MA60 且 MA60 下行，随后小幅反抽至 21.5
    for i in range(80):
        if i < 15:
            c = 29.0
        elif i < 65:
            c = 29.0 - (i - 15) * 0.22
        else:
            c = 18.2 + (i - 65) * 0.22
        h = 30.0 if i == 10 else round(c * 1.01, 2)
        l = 18.0 if i == 64 else round(c * 0.99, 2)
        bars.append({"t": _gen_date8(start, i), "o": round(c, 2), "h": h, "l": l, "c": round(c, 2), "v": 100000.0, "turnover": 2.0})

    res = od.analyze_oracle_bars(
        bars,
        code="600400.SH",
        market_info={"date": "2026-09-18", "amv_state": "空", "position_cap": 20},
        sector_info={"sector": "纺织制造", "v3_grade": "D", "pct": -1.4, "d1": 0.35},
    )
    assert res["ok"] is True
    by_id = {c["id"]: c for c in res["cards"]}
    # H0=30.0, L0=18.0 -> 二分位 = 24.00
    assert "空头反抽二分位 24.00" in by_id["target_odds"]["summary_line"]
    assert "⚠虚正陷阱" == by_id["sector_rank"]["badge"]
    assert "虚正换手陷阱" in by_id["sector_rank"]["summary_line"]


def test_build_oracle_deck_replay_pit_truncation_and_hook_registration(monkeypatch) -> None:
    od.clear_oracle_cache()
    hooks = {}

    class DummyCtx:
        sim = SimpleNamespace(
            is_replay=lambda: True,
            current=lambda: SimpleNamespace(mode="replay", session_id="s1", as_of_date="20261010", as_of_time="15:00:00", daily_watermark="20261010", reveal=False),
        )
        quotes = None

        def register_hook(self, name, fn):
            hooks[name] = fn

        def db_read(self, _name):
            raise RuntimeError("no raw db")

        def panel_json(self, _name):
            return {}

    ctx = DummyCtx()
    kline_backend.register(ctx)
    assert "kline.oracle_deck" in hooks

    start = date(2026, 8, 20)
    fake_bars = []
    for i in range(60):
        d8 = _gen_date8(start, i)
        # 20261010 之后故意注入 999.0 未来暴涨价格，验证 PIT 截断绝不泄露
        c = 999.0 if d8 > "20261010" else (10.0 + i * 0.05)
        fake_bars.append({"t": d8, "o": c, "h": c * 1.01, "l": c * 0.99, "c": c, "v": 50000.0, "turnover": 1.5})

    monkeypatch.setattr(od._D, "build_kline", lambda *_a, **_kw: {"code": "603175.SH", "bars": fake_bars, "chips_meta": {}})
    monkeypatch.setattr(od._CM, "float_shares_timeline", lambda *_a, **_kw: ((lambda _d: None), None))
    monkeypatch.setattr(od._DNA, "build_dna", lambda *_a, **_kw: {"r3_tox": 0.12})
    monkeypatch.setattr(od._DNA, "_read_score_latest_index", lambda *_a, **_kw: {"asof": "2026-12-27", "rows": {"603175": {"score": 99, "grade": "S"}}})

    deck = hooks["kline.oracle_deck"]("603175.SH")
    assert deck["ok"] is True
    assert deck["asof"] == "2026-10-10"
    assert deck["close"] < 20.0
    # 未来日期的 score (2026-12-27 > 2026-10-10) 必须被 PIT 拦截不得混入
    inst_card = next(c for c in deck["cards"] if c["id"] == "inst_risk")
    assert "99(S)" not in inst_card["summary_line"]

    # 故障注入 1：score 缺失 meta.asof 时在回放态必须 Fail-Closed 拦截（绝不可 "" <= wm_d8 放行）
    od.clear_oracle_cache()
    monkeypatch.setattr(od._DNA, "_read_score_latest_index", lambda *_a, **_kw: {"asof": None, "rows": {"603175": {"score": 98, "grade": "S"}}})
    deck_no_asof = hooks["kline.oracle_deck"]("603175.SH")
    assert "98(S)" not in next(c for c in deck_no_asof["cards"] if c["id"] == "inst_risk")["summary_line"]

    # 故障注入 2：build_kline 异常回退至 build_bars（字段为 date/open/high/low/close/volume）时，筹码估算不得抛 KeyError
    od.clear_oracle_cache()
    fallback_bars = [
        {"date": _gen_date8(start, i), "open": 10.0 + i * 0.05, "high": 10.2 + i * 0.05, "low": 9.9 + i * 0.05, "close": 10.1 + i * 0.05, "volume": 1000000.0}
        for i in range(45)
    ]
    monkeypatch.setattr(od._D, "build_kline", lambda *_a, **_kw: (_ for _ in ()).throw(RuntimeError("kline down")))
    monkeypatch.setattr(od._D, "build_bars", lambda *_a, **_kw: {"code": "603175.SH", "bars": fallback_bars})
    monkeypatch.setattr(od._CM, "float_shares_timeline", lambda *_a, **_kw: ((lambda _d: 100000000.0), 100000000.0))
    deck_fb = hooks["kline.oracle_deck"]("603175.SH")
    assert deck_fb["ok"] is True
    assert "获利盘" in next(c for c in deck_fb["cards"] if c["id"] == "chips_cyq")["summary_line"]


def test_pit_fundamentals_enrichment_and_lookahead_shield(monkeypatch) -> None:
    def _fake_db_rows(_ctx, _db, sql, params=()):
        if "fina_mainbz_pit" in sql:
            assert "eff_trade_date<=?" in sql
            lim_dash = str(params[1])
            rows = [
                ("2026-10-31", "未来产线A", 30.0, 50.0), ("2026-10-31", "未来产线B", 25.0, 48.0),
                ("2026-10-31", "未来产线C", 20.0, 45.0), ("2026-10-31", "未来产线D", 15.0, 42.0),
                ("2026-08-27", "电子工艺装备", 95.3, 39.7),
            ]
            return [r for r in rows if r[0] <= lim_dash][:2]
        if "float_anchor" in sql:
            return [(728000000.0,)]
        if "fundamental_extra" in sql:
            return [("20261023", 58.6)] if str(params[1]) >= "20261023" else []
        if "inst_holding_pit" in sql:
            assert "stock_ann_date<?" in sql
            cut = str(params[1])
            # 模拟三季报于 20261022 先披露，而公募全口径持仓于 20261030 才披露（双轨错期）
            rows = [
                ("20260930", "20261022", "20261030", 38.2, 9.5, 99.0, 11.5, 15.3, 4.3, 102.9e8, 56.2e8, 427.9e8),
                ("20260630", "20260827", "20260827", 34.0, 8.1, 95.0, 10.8, 22.1, 18.4, 65.0e8, 50.0e8, 400.0e8),
            ]
            return [r for r in rows if r[1] < cut]
        return []

    monkeypatch.setattr(od._C, "_db_rows", _fake_db_rows)
    # 1) 回放态 asof=20261025：主营 WHERE 下推不受 4 条未来产线挤占；财报取已披露的 26Q3，而买方持仓自动回退上季 34.0%（不丢不穿）；PE 走 PIT static_pe_ttm 而非流通股错除
    pit_rep = od._query_pit_fundamentals(object(), "002371.SZ", "20261025", 500.0, sim_replay=True)
    assert "电子工艺装备" in pit_rep["main_bz"] and "未来产线" not in pit_rep["main_bz"]
    assert pit_rep["fin_line"].startswith("26Q3:")
    assert "买方机构 34.0%" in pit_rep["buyside_line"]
    assert pit_rep["pe_ttm"] == 58.6 and "pb" not in pit_rep

    # 2) 实盘态 asof=20261225：26Q3 与公募 38.2% 全生效，基于总股本算出 PE / PB
    pit_live = od._query_pit_fundamentals(object(), "002371.SZ", "20261225", 493.1, sim_replay=False)
    assert pit_live["fin_line"].startswith("26Q3:")
    assert isinstance(pit_live["pe_ttm"], float) and pit_live["pe_ttm"] > 0
    assert isinstance(pit_live["pb"], float) and pit_live["pb"] > 0
    assert "买方机构 38.2%" in pit_live["buyside_line"]
