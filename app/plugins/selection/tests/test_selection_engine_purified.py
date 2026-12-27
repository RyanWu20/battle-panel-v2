# -*- coding: utf-8 -*-
"""Stage 2 回归测试：selection_engine 退役动能、B2 降级锚点、统一排雷与精选Top30两段式漏斗。"""
from __future__ import annotations

import ast
import datetime as dt
import json
import sqlite3
from pathlib import Path
from typing import List, Tuple

from tools import selection_engine as se
from tools import selection_public_core as pub

ROOT = Path(__file__).resolve().parents[4]


def _make_clean_n_b1_bars(n: int = 150) -> List[Tuple[str, float, float, float, float, float]]:
    start = dt.date(2025, 5, 1)
    dates8: List[str] = []
    cur = start
    while len(dates8) < n:
        if cur.weekday() < 5:
            dates8.append(cur.strftime("%Y%m%d"))
        cur += dt.timedelta(days=1)
    bars: List[Tuple[str, float, float, float, float, float]] = []
    p = 10.0
    for i, d8 in enumerate(dates8):
        if i < n - 20:
            # 自然日常波动（避免零方差导致 ret_z 退化）
            step = 1.014 if (i % 2 == 0) else 0.992
            p = round(p * step, 4)
            op = p * (0.994 if step > 1.0 else 1.004)
            bars.append((d8, op, max(op, p) * 1.005, min(op, p) * 0.995, p, 8.0e6))
        elif i < n - 8:
            # 干净实体放量拉升（零长上影）
            p = round(p * 1.015, 4)
            bars.append((d8, p * 0.990, p * 1.004, p * 0.988, p, 12.0e6))
        elif i < n - 1:
            # 干净缩量回踩
            p = round(p * 0.986, 4)
            bars.append((d8, p * 1.005, p * 1.008, p * 0.995, p, 4.2e6))
        else:
            # 末日缩量小阳转强
            p = round(p * 1.006, 4)
            bars.append((d8, p * 0.996, p * 1.004, p * 0.994, p, 3.6e6))
    return bars


def test_selection_hygiene_is_pure_stdlib_and_open_source_clean() -> None:
    path = ROOT / "tools" / "selection_hygiene.py"
    src = path.read_text(encoding="utf-8")
    assert "buy_signal" not in src and "perfect_chart" not in src
    tree = ast.parse(src, filename=str(path))
    forbidden = {"numpy", "pandas", "eltdx"}
    for node in tree.body:
        if isinstance(node, ast.Import):
            for a in node.names:
                assert a.name.split(".")[0] not in forbidden
        elif isinstance(node, ast.ImportFrom) and node.module:
            assert node.module.split(".")[0] not in forbidden


def test_momentum_retired_from_selection_engine_and_default_eval() -> None:
    assert "动能" not in se.GROUP_ORDER
    assert all(k != "动能" for k, _ in se.SELECTION_GROUPS)
    assert "动能" not in se._CORE_RESONANCE_GROUPS
    bars = _make_clean_n_b1_bars()
    sigs, *_ = pub.eval_stock_last(
        [b[1] for b in bars], [b[2] for b in bars], [b[3] for b in bars],
        [b[4] for b in bars], [b[5] for b in bars], [100.0] * len(bars),
    )
    assert "MOM" not in sigs


def test_selection_top30_blocks_dirty_hygiene_and_b2_anchor_only(tmp_path: Path) -> None:
    bars_clean = _make_clean_n_b1_bars()
    data_dir, panel_dir, out_dir = tmp_path / "data", tmp_path / "data" / "panel", tmp_path / "panel_v2"
    panel_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "score").mkdir(parents=True, exist_ok=True)

    # 3 只同样触发 B1 的股票：600001 干净真N进 Top30；600002 带反向重炮30d被踢；600003 带高恶庄毒性被踢
    con = sqlite3.connect(str(data_dir / "track_pool.db"))
    try:
        con.executescript(
            """
            CREATE TABLE kline (ts_code TEXT, trade_date TEXT, open REAL, high REAL, low REAL, close REAL, vol REAL, amount REAL);
            CREATE TABLE float_anchor (code TEXT PRIMARY KEY, float_shares REAL);
            """
        )
        for ts in ("600001.SH", "600002.SH", "600003.SH"):
            con.executemany(
                "INSERT INTO kline VALUES(?,?,?,?,?,?,?,?)",
                [(ts, d8, o, h, l, c, v, c * v) for (d8, o, h, l, c, v) in bars_clean],
            )
            con.execute("INSERT INTO float_anchor VALUES(?, 500000000.0)", (ts.split(".")[0],))
        con.commit()
    finally:
        con.close()

    score_payload = {
        "meta": {"asof": "2025-12-01"},
        "rows": [
            {"code6": "600001", "name": "干净真N", "score": 82.0, "grade": "A", "mainline_grade": "S"},
            {"code6": "600002", "name": "重炮派发", "score": 88.0, "grade": "A", "mainline_grade": "S", "rev_cannon_cool_30d": True},
            {"code6": "600003", "name": "独立恶庄", "score": 86.0, "grade": "A", "mainline_grade": "S", "dna_r3_tox": 0.92},
        ],
    }
    (out_dir / "score" / "latest.json").write_text(json.dumps(score_payload, ensure_ascii=False), encoding="utf-8")

    doc = se.build_selection_snapshot(data_dir, panel_dir, out_dir=out_dir, slot="public_classic", log=lambda _m: None)
    by_g = {g["key"]: g for g in doc["groups"]}
    assert "动能" not in by_g
    t30_codes = [r["code6"] for r in by_g["精选Top30"]["rows"]]
    assert t30_codes == ["600001"], f"Top30 应只保留干净真N 600001，实际: {t30_codes}"
    assert by_g["精选Top30"]["top30_meta"]["stage"] == "stage1_hygiene_x_stage2_mainline"

    # B2 逆风（AMV空/非主线）降级锚点观察；顺风（AMV多 + S主线）自动放行进入 t1 可买
    hyg_ok = {"hygiene_ok": True, "hard_reasons": [], "warn_reasons": [], "hygiene_flags": [], "candle_clean_score": 88.0, "has_bad_wick_5d": False, "overhead_high": False, "has_valid_n_structure": True, "is_tight_box": False, "structure_type": "真N型回踩"}
    ev_b2_bear = se._pack_eval_result(
        dates=[b[0] for b in bars_clean], highs=[b[2] for b in bars_clean], lows=[b[3] for b in bars_clean],
        closes=[b[4] for b in bars_clean], closes_raw=[b[4] for b in bars_clean], vols=[b[5] for b in bars_clean],
        sigs=["B2"], nd_short=50.0, nd_long=80.0, st_now=12.0, j_now=55.0, sig_to_group=se._SIG_TO_GROUP,
        hyg=hyg_ok, amv_state="空", ml_grade="S",
    )
    assert ev_b2_bear["b2_anchor_only"] is True
    assert ev_b2_bear["b2_regime_mode"] == "anchor_watch"
    assert "锚点观察" in ev_b2_bear["zg_buy_hint"]
    assert ev_b2_bear["zg"]["t1"] == []

    ev_b2_bull = se._pack_eval_result(
        dates=[b[0] for b in bars_clean], highs=[b[2] for b in bars_clean], lows=[b[3] for b in bars_clean],
        closes=[b[4] for b in bars_clean], closes_raw=[b[4] for b in bars_clean], vols=[b[5] for b in bars_clean],
        sigs=["B2"], nd_short=50.0, nd_long=80.0, st_now=12.0, j_now=55.0, sig_to_group=se._SIG_TO_GROUP,
        hyg=hyg_ok, amv_state="多", ml_grade="S",
    )
    assert ev_b2_bull["b2_anchor_only"] is False
    assert ev_b2_bull["b2_regime_mode"] == "bull_mainline_buy"
    assert "顺风主线突破" in ev_b2_bull["zg_buy_hint"]
    assert ev_b2_bull["zg"]["t1"] == ["B2"]


def test_top30_4d_continuous_weights_eliminates_100_cliff_and_enforces_pit() -> None:
    """验证四维连续加权消除 S/A +100 断层：B级净分(73.8)+S级完美图(91.7) 必须排在 A级净分(85.0)+D级完美图(22.0) 之前。"""
    from tools import selection_top30 as t30

    rk_pc_gem = t30.compute_top30_rank_score(
        sc_val=73.8, pc_score=91.7, has_pc_snap=True, ml_g="D",
        state3="空", rs_20d=5.8, structure_type="真N型回踩", eligible_strats=["B1"], rare_badges=[],
    )
    rk_mediocre_a = t30.compute_top30_rank_score(
        sc_val=85.0, pc_score=22.0, has_pc_snap=True, ml_g="D",
        state3="空", rs_20d=0.0, structure_type="真N型回踩", eligible_strats=["B1"], rare_badges=[],
    )
    assert rk_pc_gem > rk_mediocre_a + 5.0, f"四维连续加权未消除 +100 断层: {rk_pc_gem} vs {rk_mediocre_a}"


def test_top30_amv_3state_routing_and_pit_perfect_chart(tmp_path: Path) -> None:
    """验证 AMV 三态路由（空头硬拦 S/A 高位强主线飞刀与死鱼、震荡暂停单针、顺风放行主线）及完美图 PIT 防穿越。"""
    from tools import selection_top30 as t30

    # 1) PIT 防穿越：未来日期的 perfect_chart/latest.json 必须 fail-closed 忽略
    pc_dir = tmp_path / "perfect_chart"
    pc_dir.mkdir(parents=True, exist_ok=True)
    (pc_dir / "latest.json").write_text(
        json.dumps({"meta": {"asof": "2026-12-25"}, "rows": [{"code6": "600001", "best_score": 92.0}]}, ensure_ascii=False),
        encoding="utf-8",
    )
    mp_future, asof_f, ok_f = t30.load_pit_perfect_chart_map(tmp_path, "2026-12-20")
    assert ok_f is False and mp_future == {} and asof_f == ""
    mp_ok, asof_ok, ok_now = t30.load_pit_perfect_chart_map(tmp_path, "2026-12-25")
    assert ok_now is True and "600001" in mp_ok and asof_ok == "2026-12-25"

    # 2) AMV空：硬拦 S/A 高位强主线补跌飞刀与 B2，放行高完美图低位 B1 / 砖形图
    assert t30.filter_top30_strats_by_regime(
        ["单针"], state3="空", breadth_l2=0.06, ml_g="S", sc_val=80.0, pc_score=85.0, has_pc_snap=True, rare_badges=[]
    ) == []
    assert t30.filter_top30_strats_by_regime(
        ["B1"], state3="空", breadth_l2=0.06, ml_g="D", sc_val=78.8, pc_score=88.7, has_pc_snap=True, rare_badges=[]
    ) == ["B1"]
    assert t30.filter_top30_strats_by_regime(
        ["B1"], state3="空", breadth_l2=0.06, ml_g="D", sc_val=86.9, pc_score=24.0, has_pc_snap=True, rare_badges=[]
    ) == []

    # 3) AMV震：暂停普通单针，放行砖形图
    assert t30.filter_top30_strats_by_regime(
        ["单针"], state3="震", breadth_l2=0.35, ml_g="A", sc_val=80.0, pc_score=82.0, has_pc_snap=True, rare_badges=[]
    ) == []
    assert t30.filter_top30_strats_by_regime(
        ["砖形图"], state3="震", breadth_l2=0.35, ml_g="B", sc_val=70.0, pc_score=76.0, has_pc_snap=True, rare_badges=[]
    ) == ["砖形图"]

    # 4) 低波死鱼 / D级 / 硬脏图阻断，杜绝「好看的陷阱」进 Top30
    assert t30.has_blocking_trap_or_dirty({"is_dead_fish": True}, {"best_score": 91.6, "dirty_flags": []}, [], "C") is True
    assert t30.has_blocking_trap_or_dirty({}, {"dirty_flags": ["反向重炮30d冷却"]}, [], "A") is True
    assert t30.has_blocking_trap_or_dirty({}, {"dirty_flags": ["上方重套牢"]}, ["上方重套牢"], "A") is False
