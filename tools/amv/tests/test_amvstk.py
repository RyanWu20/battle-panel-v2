# -*- coding: utf-8 -*-
import math
import sys
from pathlib import Path
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from amv.amvstk import ALGO_VERSION, DD, POWER, YI, compute_series


def test_algo_version():
    assert ALGO_VERSION == "amvstk-20260921"


def test_store_and_engine_import():
    """store_amvstk / amv_engine 依赖 store 的公共符号；上游改名时这里先红。"""
    root = Path(__file__).resolve().parents[3]
    if str(root) not in sys.path:
        sys.path.insert(0, str(root))
    from tools.amv_engine import run_amv_pipeline
    from tools.amv.store_amvstk import build_amvstk_db

    assert callable(run_amv_pipeline) and callable(build_amvstk_db)


def test_first_and_second_bar():
    free, close, amount = 1e8, 10.0, 1e9
    uu = 1.0 - math.exp(-1.0)
    bars = compute_series(["2026-01-02", "2026-01-05"], [close, close], [amount, amount], free)
    assert bars[0].aa == pytest.approx(uu)
    aa1 = uu + DD * (1.0 - uu) * uu
    assert bars[1].aa == pytest.approx(aa1)
    assert bars[0].active_mv == pytest.approx((close * free) * (uu ** POWER))


def test_ma10():
    bars = compute_series([f"2026-01-{i+1:02d}" for i in range(12)], [10.0]*12, [1e8]*12, 1e8)
    assert bars[8].ma10 is None
    assert bars[9].ma10 == pytest.approx(sum(b.active_mv for b in bars[:10]) / 10.0)
