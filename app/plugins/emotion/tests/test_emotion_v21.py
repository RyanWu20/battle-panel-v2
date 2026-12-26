# -*- coding: utf-8 -*-
"""emotion v2.1 专项单测（严格因果 60 日窗口、pm_fade 承接因子、独苗高度保护、冰点禁跳高潮门控）。"""
from __future__ import annotations

import math
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[4]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.plugins.emotion import calc, engine, source  # noqa: E402


def _fmap(factors):
    return {f["key"]: f for f in factors}


def test_v21_schema_and_causal_rolling_helpers_exclude_today():
    """60 日滚动中位数与分位必须严格只看 [i-60, i)，绝不含当日 i。"""
    assert engine.CALIBER_VERSION == "v2.1"
    assert source.CACHE_SCHEMA_VERSION == 4
    assert list(engine.FACTOR_KEYS) == [
        "zt_total", "promotion", "burst", "dt_vs_zt", "pm_fade", "height", "lb2plus",
    ]

    vals = [40.0, 42.0, 44.0, 46.0, 48.0, 9999.0]
    meds = engine.rolling_median_prev(vals, window=60, min_sample=5)
    assert meds[:5] == [None, None, None, None, None]
    assert meds[5] == pytest.approx(44.0)

    pcts = engine.rolling_percentile_prev(vals, window=60)
    assert pcts[:5] == [None, None, None, None, None]
    assert pcts[5] == pytest.approx(1.0)


def test_v21_pm_fade_activation_and_safety_guards():
    """pm_fade = mean - open_mean：检验冷启动锚 -0.35、因果历史锚、小样本(<10)与 PREOPEN 保护。"""
    base_row = {
        "zt_total": 55, "zt_ever": 78, "dt_total": 6, "height": 5, "lb2plus": 12,
        "up_cnt": 2800, "down_cnt": 2100,
        "premium": {"mean": 2.15, "open_mean": 1.15, "base": 45},
    }
    f_def = _fmap(engine.score_factors(
        base_row, zt_threshold=55.0, promotion_rate=0.22, lb_percentile=0.5, promotion_base=45,
    ))
    assert f_def["pm_fade"]["participated"] is True
    assert f_def["pm_fade"]["raw"] == pytest.approx(1.00)
    assert f_def["pm_fade"]["threshold"] == pytest.approx(-0.35)
    assert f_def["pm_fade"]["points"] == pytest.approx(5.40)

    f_dyn = _fmap(engine.score_factors(
        base_row, zt_threshold=55.0, promotion_rate=0.22, lb_percentile=0.5,
        promotion_base=45, fade_threshold=0.50,
    ))
    assert f_dyn["pm_fade"]["points"] == pytest.approx(2.00)

    bad_row = {**base_row, "premium": {"mean": -5.0, "open_mean": 2.0, "base": 50}}
    f_bad = _fmap(engine.score_factors(
        bad_row, zt_threshold=55.0, promotion_rate=0.20, lb_percentile=0.5, promotion_base=50,
    ))
    assert f_bad["pm_fade"]["points"] == pytest.approx(-15.0)

    for edge_prem, kw in (
        ({"mean": 3.0, "open_mean": 1.0, "base": 9}, {}),
        ({"mean": 3.0, "open_mean": None, "base": 30}, {}),
        ({"mean": 3.0, "open_mean": 1.0, "base": 15, "fade_mean": 1.5, "fade_base": 9}, {}),
        (None, {}),
        ({"mean": 2.0, "open_mean": 2.0, "base": 40}, {"is_live": True, "live_phase": "PREOPEN"}),
    ):
        r = {**base_row, "premium": edge_prem}
        fe = _fmap(engine.score_factors(r, zt_threshold=55.0, promotion_rate=0.20, lb_percentile=0.5, **kw))
        assert fe["pm_fade"]["participated"] is False
        assert fe["pm_fade"]["points"] == 0.0
    # summarize_premium 配对同样本 fade_mean（当个别缺 open 时不混入非配对收盘样本）
    sp = calc.summarize_premium([10.0] * 10 + [-8.0], [4.0] * 10, [6.0] * 10)
    assert sp["base"] == 11 and sp["fade_base"] == 10 and sp["fade_mean"] == pytest.approx(6.0)


def test_v21_lone_demon_height_veto_on_broad_selloff():
    """独苗妖股杀跌保护：全市场上涨占比 <25% 时，height >= 4 的正分一律钳至 <= 0.0。"""
    selloff_row = {
        "zt_total": 22, "zt_ever": 45, "dt_total": 68, "height": 7, "lb2plus": 3,
        "up_cnt": 800, "down_cnt": 4200,
    }
    f_veto = _fmap(engine.score_factors(
        selloff_row, zt_threshold=50.0, promotion_rate=0.15, lb_percentile=0.2, promotion_base=30,
    ))
    assert f_veto["height"]["participated"] is True
    assert f_veto["height"]["points"] == 0.0
    assert "全市场上涨占比 <25%，高度不记正分" in f_veto["height"]["note"]

    low_h_row = {**selloff_row, "height": 2}
    f_low = _fmap(engine.score_factors(
        low_h_row, zt_threshold=50.0, promotion_rate=0.15, lb_percentile=0.2, promotion_base=30,
    ))
    assert f_low["height"]["points"] == pytest.approx(-7.0)

    normal_row = {**selloff_row, "up_cnt": 1500, "down_cnt": 3500}
    f_norm = _fmap(engine.score_factors(
        normal_row, zt_threshold=50.0, promotion_rate=0.15, lb_percentile=0.2, promotion_base=30,
    ))
    assert f_norm["height"]["points"] == pytest.approx(7.0)


def test_v21_log_zt_continuous_dt_dynamic_burst_and_series_live_isomorphism():
    """验证对数涨停项、连续净涨跌停比、动态炸板锚，以及 score_series 最后一日与 score_live_point 完全同构。"""
    hist = []
    for i in range(12):
        hist.append({
            "trade_date": f"202611{i + 1:02d}",
            "zt_total": 50 + i * 2,
            "zt_ever": 75 + i * 2,
            "dt_total": 5 + (i % 4),
            "height": 4 + (i % 3),
            "lb2plus": 8 + i,
            "up_cnt": 2600,
            "down_cnt": 2300,
            "premium": {"mean": 1.8 + i * 0.05, "open_mean": 2.0, "base": 40},
        })
    target = {
        "trade_date": "20261125",
        "zt_total": 72, "zt_ever": 90, "dt_total": 8, "height": 5, "lb2plus": 15,
        "up_cnt": 3100, "down_cnt": 1800,
        "premium": {"mean": 2.60, "open_mean": 1.80, "base": 52},
    }
    promos = {r["trade_date"]: {"rate": 0.24, "base": 45} for r in [*hist, target]}
    ser = engine.score_series([*hist, target], promos)
    live_pt = engine.score_live_point(
        target, hist, promotion_rate=0.24, promotion_base=45, live_progress=1.0, live_phase="POST_CLOSE_LIVE",
    )
    assert ser[-1]["score"] == pytest.approx(live_pt["score"])
    assert ser[-1]["zt_threshold"] == pytest.approx(live_pt["zt_threshold"])
    f_ser, f_live = _fmap(ser[-1]["factors"]), _fmap(live_pt["factors"])
    for k in engine.FACTOR_KEYS:
        assert f_ser[k]["points"] == pytest.approx(f_live[k]["points"]), k
    assert f_ser["dt_vs_zt"]["points"] == pytest.approx(round(((72 - 8) / (72 + 8)) * 10.0, 2))
    assert f_ser["zt_total"]["points"] == pytest.approx(
        round(math.log(72.0 / ser[-1]["zt_threshold"]) * 20.0, 2)
    )


def test_infer_stage_blocks_ice_to_climax_direct_jump():
    """infer_stage 门控：昨日为冰点（无论显式 stage=='冰点' 还是原始指标属冰点），次日强修复先归发酵，不直跳高潮。"""
    strong_rebound = {"zt_total": 96, "zt_ever": 115, "dt_total": 3, "height": 5}
    st1, note1 = calc.infer_stage(strong_rebound, {"stage": "冰点", "zt_total": 20, "dt_total": 35, "height": 2})
    assert st1 == "发酵"
    assert "冰点次日强修复，先归发酵" in note1

    st2, note2 = calc.infer_stage(strong_rebound, {"zt_total": 22, "dt_total": 18, "height": 3})
    assert st2 == "发酵"
    assert "冰点次日强修复" in note2

    st3, _ = calc.infer_stage(strong_rebound, {"stage": "发酵", "zt_total": 65, "dt_total": 4, "height": 4})
    assert st3 == "高潮"
